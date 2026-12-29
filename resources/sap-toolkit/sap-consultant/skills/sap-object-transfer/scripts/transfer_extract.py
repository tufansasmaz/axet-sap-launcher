#!/usr/bin/env python3
"""Read a package off the SOURCE system and write a transfer plan.

Stage 1 of a cross-system object transfer. Read-only against SAP: it lists a
package, reads each object's payload to discover which other customer objects it
references, orders the result by deploy tier and dependency, proposes target
names from a prefix rule, and writes plan.yaml for a human to review.

It proposes. It never transfers anything.

    py transfer_extract.py --source .transfer/source --package ZREA_DENEME \\
       --to-package ZCMTEST --prefix-from ZREA_ --prefix-to ZKIB_ \\
       --transport NS4K900135 --out .transfer/zrea/plan.yaml
    # optional: --target . also probes which names already exist on the target

Exit 0 = a plan was written. ASCII output only (cp1252 console).
"""
from __future__ import annotations

import argparse
import fnmatch
import contextlib
import html
import io
import re
import sys
from pathlib import Path

# The console on a Turkish Windows machine is cp1254. Anything printed that is
# not plain ASCII kills the process there -- including text this file never sees
# in its own source, because a Turkish path or object name arrives through a
# variable. The work is finished by then, so the output lands on disk and the
# consultant still reads a traceback and reports the tool as broken.
# See scripts/test_skill_scripts.py for the three times this was found and
# locally fixed before it was made an invariant.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

_HERE = Path(__file__).resolve().parent
# The ADT engine lives in the sap-adt skill, two levels over. Same plugin, so the
# two always ship and version together -- the reason this skill sits inside
# sap-consultant rather than in a plugin of its own.
_ENGINE = _HERE.parents[1] / "sap-adt" / "scripts"
if not _ENGINE.is_dir():
    sys.exit("[FAIL] ADT engine not found at %s" % _ENGINE)
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_ENGINE))

from name_map import NameMap, NameMapError  # noqa: E402
from transfer_types import (GENERATED_TADIR, NOT_VIA_ADT,  # noqa: E402
                            SOURCE_BEARING, TADIR_TYPE_MAP, code_for, namespace_of, same_namespace,
                            object_uri, order_of, too_long)

# A customer object name. Deliberately loose: this feeds a PROPOSAL that a human
# reviews, so a false positive costs a glance and a false negative costs a missing
# dependency. Three chars minimum keeps bare "Z" noise out.
ZREF = re.compile(r"\b[ZY][A-Z0-9_]{2,29}\b")

# Rows asked for from TADIR; a package that fills it is said to be cut (see main).
TADIR_ROWS = 500

def log(msg: str = "") -> None:
    print(msg, flush=True)


@contextlib.contextmanager
def quiet():
    """Swallow the engine's own console output.

    list_package_contents() and search_objects() print a formatted report each
    time they run -- fine when a human called one of them, unreadable when this
    script calls search 29 times in a row. Only stdout is captured; anything the
    engine raises still surfaces.
    """
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        yield buf


def connect(conn_dir: str):
    """One SAPClient for one system. Call again after switching directories."""
    import sap_adt_lib as L
    L.set_explicit_working_dir(str(Path(conn_dir).resolve()))
    from sap_client import SAPClient
    c = SAPClient()
    return c, L.ADT_SAP_URL, L.ADT_SAP_CLIENT


def read_payload(client, code: str, name: str, listing_uri: str = "") -> str:
    """Object payload as text. Source for source-bearing types, XML otherwise.

    The URI is BUILT from the type, not taken from the package listing: the
    listing hands back search uris that do not serve content, and an empty read
    is indistinguishable from an object with no dependencies. The listing uri is
    kept as a last resort so an unmapped type degrades to 'try something'.

    Both source/main and the bare path are tried in either order, because the
    source/XML split is a rule of thumb and a type that answers the other way
    should still be read.
    """
    adt = client.adt_client
    base = object_uri(code, name)
    candidates = []
    if base:
        candidates = ([base + "/source/main", base] if code in SOURCE_BEARING
                      else [base, base + "/source/main"])
    if listing_uri:
        candidates += [listing_uri + "/source/main", listing_uri]
    for p in candidates:
        try:
            r = adt.session.get(adt.url + p, timeout=90)
        except Exception:
            continue
        if r.status_code != 200:
            continue
        if r.text:
            return r.text
        if code in SOURCE_BEARING and p.endswith("/source/main"):
            # An object whose source is empty (an include nobody filled) answers 200
            # with no body. Falling through to the bare path returned its metadata
            # XML instead, and deploy pushed that XML as the include's source (DAD
            # include, 2026-12-16). One newline keeps it a found, empty object.
            return "\n"
    return ""


def raw_opts(code: str, text: str) -> dict:
    """Type-specific facts read off the SOURCE object, before name mapping.

    Collected here rather than at deploy time because this is where the source
    system is connected. A deploy that had to reach back across systems for a
    binding's OData version would need both connections live at once, which is
    exactly the shape this design avoids.
    """
    if not text:
        return {}
    if code == "SRVB":
        out = {}
        b = re.search(r'<srvb:binding\s([^>]*)>', text)
        if b:
            attrs = b.group(1)
            for key, attr in (("version", "srvb:version"),
                              ("category", "srvb:category"),
                              ("type", "srvb:type")):
                m = re.search(r'%s="([^"]*)"' % re.escape(attr), attrs)
                if m:
                    out.setdefault("binding", {})[key] = m.group(1)
        # contract sits on the ROOT element, and only on systems that store it.
        c = re.search(r'<srvb:serviceBinding[^>]*\ssrvb:contract="([^"]*)"', text)
        if c:
            out.setdefault("binding", {})["contract"] = c.group(1)
        sd = re.search(r'<srvb:serviceDefinition[^>]*adtcore:name="([^"]*)"', text)
        if sd:
            out["_service_definition_src"] = sd.group(1).upper()
        return out
    # DOMA / DTEL / TTYP are not source-bearing: the object IS its XML, and it is
    # created from PARAMETERS. Element names read off live objects (NR4,
    # 2026-08-11) rather than assumed -- `doma:datatype` is lower-case d,
    # `doma:length` occurs twice (type information first, then output), and a data
    # element's domain lives in `dtel:typeName`, not in anything called "domain".
    if code == "DOMA":
        def one(tag):
            m = re.search(r"<doma:%s>([^<]*)</doma:%s>" % (tag, tag), text)
            return m.group(1).strip() if m else ""
        # <doma:length> occurs TWICE -- type information first, then output
        # information -- so the output width has to be read from inside its own
        # block. Copying it matters: it is the screen width, and a domain whose
        # owner widened it by hand comes back truncating values if it is derived
        # instead of carried.
        oi = re.search(r"<doma:outputInformation>(.*?)</doma:outputInformation>",
                       text, re.S)
        out_len = ""
        if oi:
            m = re.search(r"<doma:length>([^<]*)</doma:length>", oi.group(1))
            if m:
                out_len = str(int(m.group(1) or 0))
        out = {"datatype": one("datatype"),
               "length": str(int(one("length") or 0)),
               "decimals": str(int(one("decimals") or 0)),
               "output_length": out_len,
               "lowercase": one("lowercase") or "false"}
        # Fixed values (the domain's value range / F4 list) live in their own
        # block and were NOT read here until 2026-10-17 -- a domain transferred
        # through this skill lost every fixed value silently: the create on the
        # target succeeded, activated clean, and came back as a domain with no
        # value range at all. Nothing in the deploy step failed, because nothing
        # was ever asked to carry them -- `raw_opts` simply never looked.
        # adt_create_domain's `fixed_values` parameter wants [{'value','text'}],
        # the same shape built here -- NOT the {'low','high','description'} shape
        # a bare domain-content READ returns elsewhere, which is exactly the
        # second, different trap `_normalised_fixed_values` in sap-adt exists for.
        fix_values = []
        for m in re.finditer(r"<doma:fixValue>(.*?)</doma:fixValue>", text, re.S):
            block = m.group(1)
            low_m = re.search(r"<doma:low>([^<]*)</doma:low>", block)
            text_m = re.search(r"<doma:text>([^<]*)</doma:text>", block)
            value = (low_m.group(1).strip() if low_m else "")
            if not value:
                continue
            fix_values.append({"value": value,
                               "text": (text_m.group(1).strip() if text_m else value)})
        if fix_values:
            out["fixed_values"] = fix_values
        return {k: v for k, v in out.items() if v != ""}
    if code == "DTEL":
        def one(tag):
            m = re.search(r"<dtel:%s>([^<]*)</dtel:%s>" % (tag, tag), text)
            return m.group(1).strip() if m else ""
        kind, dtype = one("typeKind"), one("dataType")
        length, dec = one("dataTypeLength"), one("dataTypeDecimals")
        domain = one("typeName")
        if kind == "predefinedAbapType" and not domain and dtype in ("CHAR", "NUMC") \
                and length.isdigit() and not int(dec or 0):
            # A data element on a built-in type has no domain, and the engine
            # creates a data element on a domain. SAP's own CHAR<n>/NUMC<n>
            # domains are the same type (/IBP/ETS_TIMEPROFILE_ID: NUMC 10).
            domain = "%s%d" % (dtype, int(length))
        elif kind == "predefinedAbapType" and not domain and dtype in STANDARD_DOMAIN:
            # The same for the types SAP has one domain of, each read on NS4
            # (DD01L, 2026-12-15) to be that type at that length: STRING is STRG 0,
            # INT1 is INT1 3. DAD -> NR4 stopped on "plan is missing domain_name"
            # for ZPP_031 E_LTEXT (STRING) and ZPP_034 E_DAY (INT1). XSTRING is NOT
            # one: SAP's domain of that name is CHAR 1024; RAWSTRING is the type.
            want_len = STANDARD_DOMAIN[dtype][1]
            if want_len is None or (length.isdigit() and int(length) == want_len):
                domain = STANDARD_DOMAIN[dtype][0]
        out = {"domain": domain, "type_kind": kind,
               "builtin": ("%s %d" % (dtype, int(length))) if kind == "predefinedAbapType"
               and length.isdigit() else "",
               "short_label": one("shortFieldLabel"),
               "medium_label": one("mediumFieldLabel"),
               "long_label": one("longFieldLabel"),
               "heading_label": one("headingFieldLabel")}
        return {k: v for k, v in out.items() if v}
    if code == "TTYP":
        def one(tag):
            m = re.search(r"<ttyp:%s>([^<]*)</ttyp:%s>" % (tag, tag), text)
            return m.group(1).strip() if m else ""
        out = {"row_type": one("typeName"), "access_type": one("accessType") or "standard",
               "key_kind": one("kind") or "nonUnique"}
        # The primary key's definition and fields travel too: without them a
        # sorted or hashed type lands with the standard key (DAD -> NR4, 2026-12-15).
        pk = re.search(r"<ttyp:primaryKey\b.*?</ttyp:primaryKey>", text, flags=re.S)
        if pk:
            d = re.search(r"<ttyp:definition>([^<]*)</ttyp:definition>", pk.group(0))
            kd = re.search(r"<ttyp:kind>([^<]*)</ttyp:kind>", pk.group(0))
            out["key_definition"] = d.group(1).strip() if d else ""
            out["key_kind"] = (kd.group(1).strip() if kd else "") or out["key_kind"]
            comps = re.findall(r'<ttyp:component\s+ttyp:name="([^"]*)"', pk.group(0))
            if comps:
                out["key_components"] = [c.upper() for c in comps]
        return {k: v for k, v in out.items() if v}
    if code == "MSAG":
        # The attribute is XML: "&amp;1" is the text "&1". Kept escaped, the engine
        # escaped it again and SAP stored "&amp;1" (DAD -> NR4, 2026-12-15): the
        # placeholder broke, and a 73-character text grew past T100's 73 and the
        # whole class was refused with "deserializing in ST_ADT_MESSAGE_CLASS".
        msgs = re.findall(r'mc:msgno="(\d+)"\s+mc:msgtext="([^"]*)"', text)
        if msgs:
            return {"messages": [{"number": n, "text": html.unescape(t)} for n, t in msgs]}
        # An empty message class is legitimate and must still travel: the shell
        # carries the namespace other objects raise messages into.
        return {"messages": []}
    return {}


def function_modules(client, group: str) -> list[str] | None:
    """Hand-written function modules in a group, from TFDIR. None when the list could not
    be read, which is not "no modules" (2026-12-23).

    Function modules are NOT TADIR objects -- they are addressed under their
    group and never appear in a package listing, which is why they can never be
    plan rows of their own. The group carries them.

    Generated modules are excluded by the customer-namespace rule: SE54 table
    maintenance leaves TABLEFRAME_<grp> and TABLEPROC_<grp> in every maintained
    group, and those are regenerated on the target by SE54, not copied. They also
    fail the Z/Y guardrail, so carrying them would only produce noise.
    """
    q = ("SELECT FUNCNAME FROM TFDIR WHERE PNAME = 'SAPL%s'" % group.upper())
    try:
        with quiet():
            res = client.run_sql_query(q, max_rows=5000)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(res, dict) or res.get("error"):
        return None
    out = []
    for row in res.get("data", []):
        fm = (row[0] or "").strip().upper()
        if fm and fm[:1] in ("Z", "Y"):
            out.append(fm)
    return sorted(out)


# A group's own includes that a transfer must NOT carry: one per module (Unn, and
# SAP's $nn shadow of it) is written by the module itself, UXX lists the modules,
# SAP is the main program's frame, Vnn is the function library's wrapper for an
# update module -- generated, editor-locked "by SAP*" (EU522), and created on the
# target when the module arrives with processing type update (DAD -> NR4,
# 2026-12-15: a written V01 never persisted and every module stopped on it). Everything else -- TOP above all, then F01, O01,
# I01, a D01 of local classes -- holds code the modules need and is nowhere else.
GROUP_INCLUDE_SKIP = re.compile(r"^(?:U\d\d|V\d\d|UXX|SAP|\$.*)$")


def group_includes(client, group: str) -> list[str]:
    """The includes of a function group to carry, TOP first (DAD -> NR4, 2026-12-15:
    without them every module that read the group's global data stopped on
    "... is unknown")."""
    pre = "L" + group.upper()
    q = "SELECT NAME FROM TRDIR WHERE NAME LIKE '%s%%'" % pre.replace("'", "''")
    try:
        with quiet():
            res = client.run_sql_query(q, max_rows=500)
    except Exception as exc:
        sys.exit("[FAIL] could not list the includes of function group %s (TRDIR): %s"
                 % (group, str(exc)[:200]))
    if not isinstance(res, dict) or res.get("error"):
        sys.exit("[FAIL] could not list the includes of function group %s (TRDIR): %s"
                 % (group, str((res or {}).get("error") if isinstance(res, dict) else res)[:200]))
    names = set()
    for row in res.get("data", []):
        n = (row[0] or "").strip().upper()
        # LIKE treats '_' as a wildcard: keep only names that really start so.
        if n.startswith(pre) and not GROUP_INCLUDE_SKIP.match(n[len(pre):]):
            names.add(n)
    return sorted(names, key=lambda n: (n != pre + "TOP", n))


def read_group_include_source(client, group: str, include: str) -> str:
    adt = client.adt_client
    url = ("/sap/bc/adt/functions/groups/%s/includes/%s/source/main"
           % (group.lower(), include.lower()))
    try:
        r = adt.session.get(adt.url + url, timeout=90)
        return r.text if r.status_code == 200 else ""
    except Exception:
        return ""


def read_fm_processing(client, group: str, fm: str) -> dict:
    """{'processing': 'rfc'|'update', 'update_kind': ...} or {} for a normal module."""
    adt = client.adt_client
    url = "/sap/bc/adt/functions/groups/%s/fmodules/%s" % (group.lower(), fm.lower())
    try:
        r = adt.session.get(adt.url + url, timeout=90)
    except Exception as exc:
        sys.exit("[FAIL] could not read module %s: %s" % (fm, str(exc)[:200]))
    if r.status_code != 200:
        sys.exit("[FAIL] could not read module %s (HTTP %s); its processing type "
                 "would be lost. Nothing was written." % (fm, r.status_code))
    p = re.search(r'fmodule:processingType="([^"]*)"', r.text)
    k = re.search(r'fmodule:updateTaskKind="([^"]*)"', r.text)
    if not p or p.group(1) == "normal":
        return {}
    return {"processing": p.group(1), **({"update_kind": k.group(1)} if k else {})}


def read_fm_source(client, group: str, fm: str) -> str:
    adt = client.adt_client
    url = ("/sap/bc/adt/functions/groups/%s/fmodules/%s/source/main"
           % (group.lower(), fm.lower()))
    try:
        r = adt.session.get(adt.url + url, timeout=90)
        return r.text if r.status_code == 200 else ""
    except Exception:
        return ""


def resolve_tabl(client, name: str) -> str:
    """TADIR says TABL for a transparent table AND for a structure.

    They land in the same deploy tier but not the same write path, so guessing
    would silently create one as the other. Ask ADT which endpoint answers.
    """
    adt = client.adt_client
    for path, code in (("ddic/tables", "TABL"), ("ddic/structures", "STRU")):
        try:
            r = adt.session.get("%s/sap/bc/adt/%s/%s" % (adt.url, path, name.lower()),
                                timeout=60)
            if r.status_code == 200:
                return code
        except Exception:
            continue
    return "TABL"


def propose(name: str, pfrom: str, pto: str, nm=None) -> tuple[str, str]:
    """Proposed target name + a note when the proposal needs a human decision.

    With a project name map, the map decides (exact name, then the longest
    prefix) and the single prefix pair is not consulted."""
    up = name.upper()
    if nm is not None:
        t = nm.target(up)
        if t:
            return t, ""
        return up, "not covered by the name map - name kept, confirm this"
    if not pfrom:
        return up, ""
    if not up.startswith(pfrom.upper()):
        return up, "does not match the source prefix - name kept, confirm this"
    return pto.upper() + up[len(pfrom):], ""


def topo_within_tier(items: list[dict]) -> list[dict]:
    """Depth-first order inside one tier, honouring `needs` edges.

    Cross-tier edges are ignored on purpose -- the tier numbers already express
    them. Only same-tier dependencies (STRU including STRU, CLAS using CLAS) need
    this. A cycle is broken rather than followed; the plan flags it for a human.
    """
    by_name = {i["from"].upper(): i for i in items}
    seen, stack, out = set(), set(), []

    def visit(o: dict) -> None:
        key = o["from"].upper()
        if key in seen or key in stack:
            return
        stack.add(key)
        for dep in o.get("needs", []):
            d = by_name.get(dep.upper())
            if d is not None:
                visit(d)
        stack.discard(key)
        seen.add(key)
        out.append(o)

    for o in items:
        visit(o)
    return out


def ensure_order(objs: list[dict]) -> list[dict]:
    """Give a deploy tier to any row that does not have one yet.

    The tier a row gets here is its ordinary type tier -- `order_of` returns 50
    for a type it does not know, which is what every untransferable type is, so
    they land last. That is the right place for them: they are not deployed at
    all, and burying an open item in the middle of the plan hides it.

    A function-group include would want its parent's tier, but `parent_fugr` is
    discovered inside the payload loop and a row that never entered the loop has
    no parent to inherit from. It is not a real case -- an INCL is read over ADT
    -- and 50 is the honest answer for a row nothing could classify.
    """
    for o in objs:
        o.setdefault("order", order_of(o["type"], o.get("parent_fugr")))
    return objs


def sort_plan(objs: list[dict]) -> list[dict]:
    tiers: dict[float, list[dict]] = {}
    for o in objs:
        tiers.setdefault(o["order"], []).append(o)
    result = []
    for tier in sorted(tiers):
        result.extend(topo_within_tier(tiers[tier]))
    return result


DESCRIPTION = re.compile(r'adtcore:description="([^"]*)"')


def description_of(xml: str) -> str:
    """The object's own short text: the first adtcore:description in its document."""
    m = DESCRIPTION.search(xml or "")
    return html.unescape(m.group(1)).strip() if m else ""


MAX_OBJECTS = 200
# An R3TR object name: letters, digits, underscore, an optional /NAMESPACE/.
OBJECT_NAME = re.compile(r"^(?:/[A-Z0-9_]{1,10}/)?[A-Z][A-Z0-9_]{0,39}$")


def read_description(client, code: str, name: str, group: str = "") -> str:
    """Short description of one source object, in the connection's logon language.

    Read from the object's own ADT document, not from TRDIRT/TFTIT/DD02T...: one
    request for every type ADT serves, and the same field the deploy writes back.
    Until 2026-12-14 nothing read it, and the deploy wrote "Migrated from <source
    name>" on every object -- the description lost and the source name carried
    into the target system, where no residue scan looks (DAD -> NR4 pilot).
    """
    adt = client.adt_client
    if group:
        uri = "/sap/bc/adt/functions/groups/%s/fmodules/%s" % (group.lower(), name.lower())
    else:
        uri = object_uri(code, name)
    if not uri:
        return ""
    try:
        r = adt.session.get(adt.url + uri, timeout=90)
        return description_of(r.text) if r.status_code == 200 else ""
    except Exception:
        return ""


def yaml_str(s: str) -> str:
    """Quote only when YAML would otherwise mis-read it.

    Number- and boolean-looking values are quoted too. A service binding's
    category is the STRING "0"; unquoted, YAML hands back the integer 0 and it
    reaches SAP as a different value than the source object had.
    """
    if s == "" or re.search(r"[:#\-{}\[\],&*?|>'\"%@`]", s) or s.strip() != s:
        return '"%s"' % s.replace('\\', '\\\\').replace('"', '\\"')
    if re.fullmatch(r"[+-]?\d+(\.\d+)?|true|false|yes|no|on|off|null|~",
                    s, re.IGNORECASE):
        return '"%s"' % s
    return s


def write_plan(path: Path, meta: dict, objs: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    L = []
    L.append("# Generated by transfer_extract.py -- INTENT, not outcome.")
    L.append("# Review the names, deselect what should not travel, then run the")
    L.append("# transfer. Outcomes land in runs/<UTC>.yaml and never touch this file.")
    L.append("version: 1")
    L.append("")
    L.append("transfer:")
    L.append("  name: %s" % yaml_str(meta["name"]))
    L.append("  created: %s" % meta["created"])
    L.append("  reason: %s" % yaml_str(meta["reason"]))
    L.append("")
    L.append("# Pointers only -- credentials stay in .conn_adt. `system`/`client` are a")
    L.append("# RECORD of what the connection reported at extract time; every later run")
    L.append("# re-checks them and stops if it has reached a different system.")
    L.append("source:")
    L.append("  conn: %s" % yaml_str(meta["source_conn"]))
    L.append("  system: %s" % yaml_str(meta["source_system"]))
    L.append("  client: %s" % yaml_str(meta["source_client"]))
    L.append("  package: %s" % yaml_str(meta["source_package"]))
    L.append("")
    L.append("target:")
    L.append("  conn: %s" % yaml_str(meta["target_conn"]))
    L.append("  system: %s" % yaml_str(meta["target_system"]))
    L.append("  client: %s" % yaml_str(meta["target_client"]))
    L.append("  package: %s" % yaml_str(meta["to_package"]))
    L.append("  transport: %s" % yaml_str(meta["transport"]))
    L.append("")
    L.append("naming:")
    L.append("  catalog: %s" % yaml_str(meta["catalog"]))
    L.append("  rule:")
    L.append("    prefix: {from: %s, to: %s}" % (yaml_str(meta["prefix_from"]),
                                                 yaml_str(meta["prefix_to"])))
    if meta.get("name_map"):
        # The project's one name source. Rename reads the FILE, so a name added
        # there after this extract still reaches every plan.
        L.append("  map: %s" % yaml_str(meta["name_map"]))
    L.append("")
    L.append("defaults:")
    L.append("  via: adt")
    L.append("")
    L.append("# `order` and `needs` are generated: deploy tier, then a topological sort")
    L.append("# inside the tier. Written out so the sequence is reviewable.")
    L.append("objects:")
    for o in objs:
        L.append("  - type: %s" % o["type"])
        L.append("    from: %s" % yaml_str(o["from"]))
        L.append("    to:   %s" % yaml_str(o["to"]))
        if o.get("description"):
            L.append("    description: %s" % yaml_str(o["description"]))
        # Only when it differs from `defaults: via: adt`. Written high on the row
        # rather than after the notes: it is the field that decides whether this
        # object travels at all, and a reviewer scanning the plan should not have
        # to reach the note to find that out.
        if o.get("via") and o["via"] != "adt":
            L.append("    via:  %s" % yaml_str(o["via"]))
        if o.get("blocked"):
            L.append("    blocked: %s" % yaml_str(o["blocked"]))
        L.append("    order: %s" % (int(o["order"]) if float(o["order"]).is_integer()
                                    else o["order"]))
        if o.get("needs"):
            L.append("    needs: [%s]" % ", ".join(sorted(o["needs"])))
        if o.get("parent_fugr"):
            L.append("    parent_fugr: %s" % o["parent_fugr"])
        if o.get("payload"):
            L.append("    payload: %s" % yaml_str(o["payload"]))
        if o.get("from_package"):
            L.append("    from_package: %s" % yaml_str(o["from_package"]))
        if o.get("package"):
            L.append("    package: %s" % yaml_str(o["package"]))
        L.append("    select: %s" % ("true" if o["select"] else "false"))
        if "exists_on_target" in o:
            L.append("    exists_on_target: %s" % ("true" if o["exists_on_target"] else "false"))
        if o.get("opts"):
            L.append("    opts:")
            for k, v in sorted(o["opts"].items()):
                if k == "function_modules":
                    L.append("      function_modules:")
                    for fm in v:
                        L.append("        - {from: %s, to: %s%s%s}"
                                 % (yaml_str(fm["from"]), yaml_str(fm["to"]),
                                    (", description: %s" % yaml_str(fm["description"]))
                                    if fm.get("description") else "",
                                    "".join(", %s: %s" % (k, yaml_str(fm[k]))
                                            for k in ("processing", "update_kind")
                                            if fm.get(k))))
                elif k == "messages":
                    L.append("      messages:")
                    for m in v:
                        L.append("        - {number: \"%s\", text: %s}"
                                 % (m["number"], yaml_str(m["text"])))
                elif k == "fixed_values":
                    # A domain's value range -- another list-of-dicts, same shape
                    # trap as function_modules/messages above: the generic `else`
                    # branch below stringifies anything that is not one of these
                    # named cases, so a plain list of {'value','text'} dicts fell
                    # through it, got written as the Python repr string
                    # "[{'value': '1', 'text': '...'}]", and came back from
                    # yaml.safe_load() at deploy time as THAT STRING rather than a
                    # list -- indistinguishable from "no fixed values" to the
                    # DOMA deploy spec in transfer_deploy.py, which only forwards
                    # opts.get("fixed_values") when it is truthy and never
                    # validated its type. The domain created clean, activated
                    # clean, and simply had no value range -- no error anywhere
                    # named this. See raw_opts()'s DOMA branch above for the read
                    # side of the same 2026-10-17 fix.
                    L.append("      fixed_values:")
                    for fv in v:
                        L.append("        - {value: %s, text: %s}"
                                 % (yaml_str(fv["value"]), yaml_str(fv["text"])))
                elif k in ("key_components", "includes"):
                    # A list of names: the generic branch would write its repr.
                    L.append("      %s: [%s]" % (k, ", ".join(yaml_str(c) for c in v)))
                elif isinstance(v, dict):
                    L.append("      %s: {%s}" % (k, ", ".join(
                        "%s: %s" % (kk, yaml_str(str(vv))) for kk, vv in sorted(v.items()))))
                else:
                    L.append("      %s: %s" % (k, yaml_str(str(v))))
        if o.get("note"):
            L.append("    note: %s" % yaml_str(o["note"]))
        L.append("")
    path.write_text("\n".join(L), encoding="utf-8")


KEY_USER_PREFIX = "ZZ1_"


def not_ours(o: dict, tmg_groups: set[str]) -> str:
    """Why a row must not travel through ADT, or '' when it may.

    Three kinds came out of one package on 2026-12-14 (DAD ZPP_000), each
    selected and routed `via: adt`:
      - ZZ1_ objects (67 rows: views, structures, domains, data elements,
        classes). Key-user extensibility generates them from Custom Fields and
        Custom Logic; copied as plain objects they lose the registration that
        makes them work, and the app on the target makes them again.
      - table-maintenance function groups (TABLEFRAME_<group> inside). SE54
        generates them; the copy would be a frozen dialog for a table that may
        not match. The kit's sap-tcode-tmg-gen regenerates them on the target.
      - SAP's customer-exit function groups (XCCA, XCSA): a package that holds
        exit includes lists them, and they are SAP's objects, not ours.
    """
    name, code = o["from"].upper(), o["type"]
    if name.startswith(KEY_USER_PREFIX):
        return ("key-user extension (ZZ1_): recreate it on the target with the "
                "Custom Fields / Custom Logic app; ADT cannot carry its registration")
    if code == "FUGR" and name in tmg_groups:
        return ("table-maintenance function group (SE54 frame inside): regenerate it on "
                "the target with sap-tcode-tmg-gen / SE54, do not copy it")
    if code == "FUGR" and not name.startswith(("Z", "Y", "/")):
        return ("SAP function group (customer-exit group %s) - SAP's object, "
                "already on the target; not part of this delivery" % name)
    return ""


TMG_BATCH = 50


def table_maintenance_groups(client, groups: list[str]) -> set[str]:
    """Function groups that hold an SE54 dialog: a TABLEFRAME_ or VIEWFRAME_ module.

    Read by the group's main program (TFDIR-PNAME = SAPL<group>, 40 characters),
    never by building the module's name: TABLEFRAME_<group> passes FUNCNAME's 30
    for a group name over 19, SAP refused the whole query, and the old code read
    the refusal as "no maintenance groups" (DAD ZPP_006, 2026-12-15: three groups
    carried). A maintenance-VIEW group holds VIEWFRAME_<view> only (ZPP_008_V_MATKL).
    A failed query stops the extract: a silent empty answer selects every group.
    """
    wanted = sorted({g.upper() for g in groups})
    found: set[str] = set()
    for i in range(0, len(wanted), TMG_BATCH):
        part = wanted[i:i + TMG_BATCH]
        progs = ", ".join("'SAPL%s'" % g for g in part)
        query = ("SELECT PNAME FROM TFDIR WHERE PNAME IN (%s) AND "
                 "( FUNCNAME LIKE 'TABLEFRAME_%%' OR FUNCNAME LIKE 'VIEWFRAME_%%' )" % progs)
        try:
            with quiet():
                res = client.run_sql_query(query, max_rows=5000)
        except Exception as exc:
            sys.exit("[FAIL] could not tell table-maintenance groups apart (TFDIR): %s\n"
                     "  Nothing was written. Without this check every SE54 group would "
                     "be selected for copying." % str(exc)[:200])
        if not isinstance(res, dict) or res.get("error"):
            sys.exit("[FAIL] could not tell table-maintenance groups apart (TFDIR): %s"
                     % str((res or {}).get("error") if isinstance(res, dict) else res)[:200])
        found |= {str(r[0]).strip().upper()[len("SAPL"):]
                  for r in res.get("data") or [] if r and str(r[0]).strip().upper().startswith("SAPL")}
    return found


def deferred_row(obj_type: str, obj_name: str) -> dict:
    """Rule 6: a plan row for an object ADT cannot carry. It STAYS in the plan,
    routed `via: request`, so the inventory never looks complete when it is not.
    A type NOT_VIA_ADT knows gets its reason and its alternative; one it does
    not (TOBJ, the table-maintenance object, was the first found in the field)
    must say nobody has assessed it rather than borrow the wording of a
    decision never taken."""
    return {
        "type": obj_type, "from": obj_name, "uri": "", "select": False,
        "via": "request",
        "note": NOT_VIA_ADT.get(
            obj_type,
            "TADIR type %s is not classified by this tool: it was NOT "
            "transferred and NOT assessed - decide by hand" % obj_type),
    }


def write_payload(path, text: str) -> None:
    """Write a source as SAP's lines with LF endings, byte for byte.

    ADT answers with CRLF. Path.write_text on Windows turns every \\n into \\r\\n, so a
    CRLF source landed as CR CR LF, and rename's universal-newline read made each of
    those two line breaks: every line came out followed by a blank one (DAD zpp_007,
    2026-12-15: a 14-line group main program arrived as 28).
    """
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    path.write_bytes(text.encode("utf-8"))


CUSTOMER_NAME = re.compile(r"^(?:[ZY]|/[A-Z0-9_]+/)")

# ADT's built-in type of a data element -> (SAP's domain of exactly that type, its
# length or None when the type has none). Read on NS4, DD01L, 2026-12-15.
STANDARD_DOMAIN = {
    "STRING": ("STRING", None), "RAWSTRING": ("RAWSTRING", None),
    "INT1": ("INT1", 3), "INT2": ("INT2", 5), "INT4": ("INT4", 10),
    "DATS": ("DATS", 8), "TIMS": ("TIMS", 6), "DATN": ("DATN", 8), "TIMN": ("TIMN", 6),
    "FLTP": ("FLTP", 16), "UTCLONG": ("UTCL", 27),
    "DECFLOAT16": ("D16N", 16), "DECFLOAT34": ("D34N", 34),
}


def dtel_domains(client, objs: list) -> dict:
    """Customer domains of the carried data elements that the plan does not hold, {domain: dtel}.

    A data element taken with --also-object comes without its domain when the domain
    sits in yet another package (DAD -> NR4, 2026-12-15: ZQM_011_E_STATUS came,
    ZQM_011_D_STATUS did not, and the element could not be created). A failed read
    stops the extract rather than leaving the plan quietly short.
    """
    dtels = sorted({o["from"] for o in objs if o["type"] == "DTEL"})
    have = {o["from"] for o in objs if o["type"] == "DOMA"}
    found = {}
    for i in range(0, len(dtels), 40):
        chunk = ",".join("'%s'" % n for n in dtels[i:i + 40])
        try:
            with quiet():
                res = client.run_sql_query(
                    "SELECT ROLLNAME, DOMNAME FROM DD04L WHERE ROLLNAME IN (%s) "
                    "AND AS4LOCAL = 'A'" % chunk, max_rows=2000)
        except Exception as exc:  # noqa: BLE001
            sys.exit("[FAIL] domains of the carried data elements could not be read "
                     "from DD04L: %s. Nothing was written." % exc)
        for r in (res or {}).get("data") or []:
            dtel, dom = str(r[0] or "").strip().upper(), str(r[1] or "").strip().upper()
            if dom and CUSTOMER_NAME.match(dom) and dom not in have:
                found.setdefault(dom, dtel)
    return found


def value_help_shlps(client, objs: list) -> dict:
    """Customer search helps the carried tables and data elements use, {name: user}.

    A field's value help (DD35L) and a data element's (DD04L) are references the
    package listing never shows: the search help sits in another package, rename
    lists it in external.md, and the table then will not activate on the target
    ("Search help ZQM_007_SH_ARBPL not active", DAD -> NR4, 2026-12-15). A failed
    read stops the extract rather than leaving the plan quietly short.
    """
    tabs = sorted({o["from"] for o in objs if o["type"] in ("TABL", "STRU")})
    dtels = sorted({o["from"] for o in objs if o["type"] == "DTEL"})
    found = {}
    for table, key, names in (("DD35L", "TABNAME", tabs), ("DD04L", "ROLLNAME", dtels)):
        for i in range(0, len(names), 40):
            chunk = ",".join("'%s'" % n for n in names[i:i + 40])
            try:
                with quiet():
                    res = client.run_sql_query(
                        "SELECT %s, SHLPNAME FROM %s WHERE %s IN (%s) AND AS4LOCAL = 'A'"
                        % (key, table, key, chunk), max_rows=2000)
            except Exception as exc:  # noqa: BLE001 -- stop, never a short plan
                sys.exit("[FAIL] value helps of the carried objects could not be read "
                         "from %s: %s. Nothing was written." % (table, exc))
            for r in (res or {}).get("data") or []:
                user, shlp = str(r[0] or "").strip().upper(), str(r[1] or "").strip().upper()
                if shlp and CUSTOMER_NAME.match(shlp):
                    found.setdefault(shlp, user)
    return found


def also_object_rows(client, obj_name: str) -> list:
    """The plan rows for one --also-object name, [] when TADIR has no R3TR entry.

    One row per type this tool can carry: a table and its SE54 maintenance group
    share a name, and taking one type dropped the table (DAD ZQM_007_T_HP,
    2026-12-15: the FUGR came, the TABL never did, and a report stopped on
    "... is not declared"). The maintenance group then goes the way every such
    group goes (via: request).

    TADIR can hold the same name under more than one type: a CDS view
    (DDLS) has a generated STOB row of the same name, and the order SAP returns
    them in is not defined. Taking the first row picked the STOB about half the
    time and dropped the view (measured on ZPP_020_DDL_CHR, 2026-08-24). So every
    candidate is read and a type this tool can carry wins over one it cannot.

    A name whose only types ADT cannot carry is not dropped either: it enters the
    plan as `via: request`, exactly as the package listing does (Rule 6). Dropping
    it to a console line left the SQL view under a transferred CDS view
    unrenamed and unlisted, while residue.md read clean (ZPP_020_V_CHR)."""
    with quiet():
        res = client.run_sql_query(
            "SELECT OBJECT, DEVCLASS FROM TADIR WHERE PGMID = 'R3TR' "
            "AND OBJ_NAME = '%s'" % obj_name, max_rows=10)
    cands = [(str(r[0] or "").strip().upper(), str(r[1] or "").strip())
             for r in ((res or {}).get("data") or [])]
    cands = [c for c in cands if c[0]]
    if not cands:
        return []
    rows, codes = [], set()
    for obj_type, owner in cands:
        if obj_type in GENERATED_TADIR:
            continue
        code = (resolve_tabl(client, obj_name) if obj_type == "TABL"
                else TADIR_TYPE_MAP.get(obj_type))
        if code and code not in codes:
            codes.add(code)
            rows.append({"type": code, "from": obj_name, "uri": "", "select": True,
                         "from_package": owner,
                         "note": "pulled in from package %s - outside this transfer's "
                                 "package but referenced by it" % owner})
    if rows:
        return rows
    real = [c for c in cands if c[0] not in GENERATED_TADIR] or cands
    obj_type, owner = real[0]
    row = deferred_row(obj_type, obj_name)
    row["from_package"] = owner
    return [row]


def on_target(client, name: str, code: str) -> bool | None:
    """Does the target hold this name for this type? None when the search failed, which
    is not "no": the deploy would then write into an object nobody was told about."""
    try:
        with quiet():
            hits = client.search_objects(name, max_results=10) or []
    except Exception:  # noqa: BLE001
        return None
    return any((h.get("name") or "").upper() == name
               and same_namespace(code, h.get("type") or "") for h in hits)


def note_unchecked(o: dict, what: str, block: bool) -> bool:
    """Mark a row whose name could not be looked up on the target, and take it out of the run:
    overwriting must be opted into, and here nobody knows whether it would. A row that does
    not travel (via: request, deselected) writes nothing there, so it is left alone."""
    if not o.get("select"):
        return False
    o["note"] = ((o.get("note", "") + "; ") if o.get("note") else "") + (
        "%s: NOT CHECKED whether it is already on the target (the search failed)" % what)
    if block:
        o.setdefault("blocked", "not checked - the target search failed, run extract again")
    else:
        o["select"] = False
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="dir holding the SOURCE .conn_adt")
    ap.add_argument("--package", required=True, help="source package to read")
    ap.add_argument("--target", help="dir holding the TARGET .conn_adt (enables the exists probe)")
    ap.add_argument("--to-package", default="", help="target package")
    ap.add_argument("--transport", default="", help="target transport (confirmed by a human)")
    ap.add_argument("--prefix-from", default="", help="source name prefix, e.g. ZREA_")
    ap.add_argument("--prefix-to", default="", help="target name prefix, e.g. ZKIB_")
    ap.add_argument("--catalog", default="standard", help="naming catalog: standard | library")
    ap.add_argument("--name-map", default="",
                    help="project name map (naming-map.yaml): prefixes + exact names "
                         "for every package of a project; replaces --prefix-from/-to")
    ap.add_argument("--on-exists", choices=("deselect", "block"), default="deselect",
                    help="with --target: a target name that already exists is "
                         "deselected (default) or BLOCKS the transfer (a shared "
                         "system where the name belongs to someone else)")
    ap.add_argument("--name", default="", help="transfer slug (default: the package)")
    ap.add_argument("--reason", default="", help="why this transfer exists")
    ap.add_argument("--created", required=True, help="YYYY-MM-DD (no clock in scripts)")
    ap.add_argument("--out", required=True, help="path to write plan.yaml")
    ap.add_argument("--also-object", default="",
                    help="comma-separated objects to pull in from OUTSIDE the "
                         "package (a type another package owns but this code needs)")
    ap.add_argument("--max-objects", type=int, default=None,
                    help="cut the plan to this many rows (default: stop when a package "
                         "holds more than %d, rather than cut it silently)" % MAX_OBJECTS)
    ap.add_argument("--package-of", action="append", default=[],
                    metavar="PKG:NAME[,NAME*]",
                    help="send these SOURCE names (wildcards allowed) to another "
                         "target package, e.g. the project's hook package; repeatable")
    args = ap.parse_args()
    nm = None
    if args.name_map:
        try:
            nm = NameMap.load(args.name_map)
        except NameMapError as exc:
            sys.exit("[FAIL] %s" % exc)

    log("=" * 66)
    log("EXTRACT  package %s" % args.package.upper())
    log("=" * 66)

    client, url, sap_client = connect(args.source)
    log("  source   %s  client=%s" % (url, sap_client))

    with quiet():
        items = client.list_package_contents(args.package.upper()) or []
    log("  listed   %d entries (ADT)" % len(items))

    objs, skipped = [], []
    for it in items:
        code = code_for(it.get("type", ""))
        if code is None:
            skipped.append("%s (%s)" % (it.get("name"), it.get("type")))
            continue
        objs.append({"type": code, "from": (it.get("name") or "").upper(),
                     "uri": it.get("uri", ""), "select": True})

    # The ADT listing is not an inventory -- it silently omits live objects (see
    # GENERATED_TADIR in transfer_types.py for the measurement). TADIR is the
    # registry, so anything it knows and the listing missed gets added here.
    # Keyed by SAP namespace, not by name alone: number range object ZPP_004 sits
    # next to message class ZPP_004 (DAD, 2026-12-14) and was dropped as "already
    # listed" because the listing held the message class.
    from_adt = {(namespace_of(o["type"]), o["from"]) for o in objs}
    recovered, deferred = [], []
    with quiet():
        tadir = client.run_sql_query(
            "SELECT OBJECT, OBJ_NAME FROM TADIR WHERE PGMID = 'R3TR' "
            "AND DEVCLASS = '%s'" % args.package.upper(), max_rows=TADIR_ROWS)
    if len((tadir or {}).get("data") or []) >= TADIR_ROWS:
        log("  [WARN] TADIR was read only up to %d entries: this package holds at least that "
            "many, and an object after them is missing here unless ADT listed it. Compare "
            "the plan with SE80 and add what is missing with --also-object." % TADIR_ROWS)
    for obj_type, obj_name in ((tadir or {}).get("data") or []):
        obj_type, obj_name = obj_type.strip().upper(), obj_name.strip().upper()
        if obj_type in GENERATED_TADIR or (namespace_of(obj_type), obj_name) in from_adt:
            continue
        if obj_type == "TABL":
            code = resolve_tabl(client, obj_name)
        else:
            code = TADIR_TYPE_MAP.get(obj_type)
        if not code:
            # Rule 6: an object ADT cannot carry STAYS in the plan, routed
            # `via: request`. Dropping it to a console line -- which is all this
            # did until 2026-08-13 -- makes the inventory look COMPLETE when it
            # is not. Measured on ZGNL_PP_001: the plan said 13 of 13 landed
            # while transaction ZGNLPP001 and the table-maintenance dialog
            # ZGNL_PP_001_T_DPS never left the source, and the only trace was a
            # line in a scrollback nobody keeps.
            #
            # Both ends of the pipeline were already built for this row and only
            # this one was missing: transfer_deploy.py skips anything whose `via`
            # is not `adt`, and transfer_reconcile.py already collects
            # request/manual rows into its "deferred" table as open items.
            objs.append(deferred_row(obj_type, obj_name))
            deferred.append("%s %s" % (obj_type, obj_name))
            continue
        objs.append({"type": code, "from": obj_name, "uri": "", "select": True,
                     "note": "not returned by the ADT package listing; "
                             "recovered from TADIR"})
        recovered.append("%s %s" % (code, obj_name))
    if recovered:
        log("  recovered %d object(s) TADIR knows and ADT did not list: %s"
            % (len(recovered), ", ".join(recovered[:6])))
    if deferred:
        log("  %d object(s) ADT cannot carry -> kept in the plan as 'via: request': "
            "%s" % (len(deferred), ", ".join(deferred[:6])))

    # Objects the package does NOT own but this code cannot activate without.
    # A package is never self-contained: a function module's signature types, a
    # shared structure, a central domain all live somewhere else, and residue.md
    # names them precisely. Rather than splitting one delivery into two plans --
    # which splits the review and the run record with it -- they are pulled into
    # this one, renamed by the same rule and ordered by the same tiers.
    wanted_extra = [n.strip().upper() for n in args.also_object.split(",") if n.strip()]
    bad = [n for n in wanted_extra if not OBJECT_NAME.match(n)]
    if bad:
        # A path pasted in front of a name went into TADIR's SQL as it was and
        # SAP answered HTTP 400 (DAD, 2026-12-15).
        sys.exit("[FAIL] --also-object takes object names, comma-separated; not "
                 "an object name: %s" % ", ".join(repr(b) for b in bad))
    have = {(o["type"], o["from"]) for o in objs}
    for obj_name in wanted_extra:
        found = also_object_rows(client, obj_name)
        if not found:
            log("  [WARN] --also-object %s is not in TADIR on the source - skipped"
                % obj_name)
            continue
        for row in found:
            if (row["type"], obj_name) in have:
                continue
            objs.append(row)
            if row.get("via"):
                log("  [WARN] --also-object %s is a %s, which ADT cannot carry - in the "
                    "plan as via: request" % (obj_name, row["type"]))
            else:
                log("  pulled in %s %s (owned by %s)"
                    % (row["type"], obj_name, row["from_package"]))

    # A data element's domain in another package: without it the element cannot
    # be created. One the name map already covers is on the target, and stays.
    have = {(o["type"], o["from"]) for o in objs}
    for dom, user in sorted(dtel_domains(client, objs).items()):
        if nm is not None and nm.target(dom):
            continue
        for row in also_object_rows(client, dom):
            if (row["type"], dom) in have:
                continue
            row["note"] = "domain of %s; %s" % (user, row.get("note", ""))
            objs.append(row)
            log("  pulled in %s %s (domain of %s, owned by %s)"
                % (row["type"], dom, user, row.get("from_package", "?")))

    # A search help is a reference no listing shows; without it the table that
    # uses it does not activate on the target.
    have = {(o["type"], o["from"]) for o in objs}
    for shlp, user in sorted(value_help_shlps(client, objs).items()):
        if ("SHLP", shlp) in have:
            continue
        for row in also_object_rows(client, shlp):
            if (row["type"], shlp) in have:
                continue
            row["note"] = "value help of %s; %s" % (user, row.get("note", ""))
            objs.append(row)
            log("  [WARN] search help %s (value help of %s) - in the plan as "
                "via: request: ADT cannot write it" % (shlp, user))

    # Dedupe: the listing can report the same object under more than one entry.
    seen, unique = set(), []
    for o in objs:
        key = (o["type"], o["from"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(o)
    # ZPP_000 (DAD, 2026-12-15) held 207 objects and the default cut it to 200
    # without a word: 11 of the 14 objects pulled in with --also-object were gone.
    if args.max_objects is None and len(unique) > MAX_OBJECTS:
        sys.exit("[FAIL] %d objects, more than %d: nothing was cut. Re-run with "
                 "--max-objects %d to take them all, or a smaller number to cut "
                 "on purpose." % (len(unique), MAX_OBJECTS, len(unique)))
    if args.max_objects is not None and len(unique) > args.max_objects:
        # A name asked for with --also-object is never the one cut: the person
        # named it. NS4 2026-12-15: --max-objects 400 dropped the one data
        # element the run was about.
        asked = set(wanted_extra)
        unique = [o for o in unique if o["from"] in asked] + \
                 [o for o in unique if o["from"] not in asked]
        cut = unique[args.max_objects:]
        log("  [WARN] --max-objects %d cut %d object(s): %s%s"
            % (args.max_objects, len(cut), ", ".join(o["from"] for o in cut[:8]),
               " ..." if len(cut) > 8 else ""))
        unique = unique[:args.max_objects]
    objs = unique

    for spec in args.package_of:
        pkg, _, names = spec.partition(":")
        pats = [n.strip().upper() for n in names.split(",") if n.strip()]
        if not pkg.strip() or not pats:
            sys.exit("[FAIL] --package-of needs PKG:NAME[,NAME*], got %r" % spec)
        for o in objs:
            if any(fnmatch.fnmatchcase(o["from"].upper(), pt) for pt in pats):
                o["package"] = pkg.strip().upper()

    tmg = table_maintenance_groups(client, [o["from"] for o in objs if o["type"] == "FUGR"])
    held = []
    for o in objs:
        why = not_ours(o, tmg)
        if why and (o.get("via") or "adt") == "adt":
            o.update(select=False, via="request",
                     note=((o.get("note", "") + "; ") if o.get("note") else "") + why)
            held.append(o["from"])
    if held:
        log("  %d row(s) not carried by ADT (key-user, table maintenance, SAP exit "
            "groups) -> via: request, deselected: %s%s"
            % (len(held), ", ".join(held[:6]), " ..." if len(held) > 6 else ""))
    log("  usable   %d plan rows  (%d generated/unreadable entries skipped)"
        % (len(objs), len(skipped)))

    names = {o["from"] for o in objs}
    # Payloads are SAVED, not just scanned. The read is already paid for by the
    # dependency scan, and writing it out is what lets the rename stage run with
    # no SAP connection at all -- which in turn makes the transform reviewable and
    # re-runnable without touching the source system again.
    payload_dir = Path(args.out).parent / "payload"
    behavior_pools: set[str] = set()
    short_groups = []
    log()
    log("  reading payloads for dependency edges...")
    for o in objs:
        # A `via: request` row has no ADT endpoint by definition. Reading one
        # 404s, and the miss-handler below would then overwrite its note with
        # "stale entry; deselected" -- turning a deliberate open item into an
        # apparent dead registry row, which is the opposite of what it is.
        if (o.get("via") or "adt") != "adt":
            continue
        text = read_payload(client, o["type"], o["from"], o.get("uri", ""))
        if text:
            ext = ".src" if o["type"] in SOURCE_BEARING else ".xml"
            f = payload_dir / o["type"] / (o["from"].replace("/", "%2F") + ext)
            f.parent.mkdir(parents=True, exist_ok=True)
            write_payload(f, text)
            o["payload"] = str(f.relative_to(Path(args.out).parent)).replace("\\", "/")
        o["_raw_opts"] = raw_opts(o["type"], text)
        if text:
            o["description"] = read_description(client, o["type"], o["from"])
            # SAP's own text wins; the project's is only for an empty one.
            if not o["description"] and nm is not None and nm.description(o["from"]):
                o["description"] = nm.description(o["from"])
                o["note"] = ((o.get("note", "") + "; ") if o.get("note") else "") + \
                    "description from the name map: SAP holds none"
        if o["type"] == "FUGR":
            for inc in group_includes(client, o["from"]):
                isrc = read_group_include_source(client, o["from"], inc)
                if not isrc:
                    sys.exit("[FAIL] include %s of %s could not be read; the group "
                             "would arrive without it. Nothing was written." % (inc, o["from"]))
                f = payload_dir / "FINC" / (inc + ".src")
                f.parent.mkdir(parents=True, exist_ok=True)
                write_payload(f, isrc)
                o.setdefault("_incs", []).append(inc)
            fms = function_modules(client, o["from"])
            unread = [] if fms is not None else ["its module list (TFDIR)"]
            for fm in fms or []:
                fsrc = read_fm_source(client, o["from"], fm)
                if not fsrc:
                    unread.append(fm)
                    continue
                f = payload_dir / "FUNC" / (fm + ".src")
                f.parent.mkdir(parents=True, exist_ok=True)
                write_payload(f, fsrc)
                o.setdefault("_fms", []).append(fm)
                o.setdefault("_fm_proc", {})[fm] = read_fm_processing(client, o["from"], fm)
                o.setdefault("_fm_desc", {})[fm] = read_description(
                    client, "FUNC", fm, group=o["from"]) or (
                    nm.description(fm) if nm is not None else "")
            if unread:
                # The group would arrive without them and nothing would say so. The row
                # stays and is left out, so one module does not stop a whole package.
                o["select"] = False
                o["note"] = ((o.get("note", "") + "; ") if o.get("note") else "") + (
                    "could not be read: %s - group left out. Run extract again, or set "
                    "select: true to send it without them" % ", ".join(unread))
                short_groups.append("%s (%s)" % (o["from"], ", ".join(unread)))
        refs = {r.upper() for r in ZREF.findall(text.upper())} if text else set()
        o["needs"] = sorted((refs & names) - {o["from"]})
        if not text:
            # The registry names it and ADT will not serve it. Seen three times
            # across two systems on 2026-08-11 (two classes on NR4, one service
            # binding on NS4) -- usually a stale TADIR row for an object that is
            # gone. Deselected rather than flagged, because a transfer cannot
            # carry what it could not read: leaving it selected only moves the
            # failure to the middle of the run.
            o["select"] = False
            o["note"] = ("could not be fetched from ADT (registry lists it, the "
                         "endpoint 404s) - likely a stale entry; deselected")
        # A function-group include names its parent in the FG's own prefix.
        if o["type"] == "INCL" and o["from"].startswith("L"):
            for cand in objs:
                if cand["type"] == "FUGR" and o["from"].startswith("L" + cand["from"]):
                    o["parent_fugr"] = cand["from"]
                    break
        # A behaviour definition names its implementing class in its own source:
        #   managed implementation in class ZBP_REA_I_CC_CALL unique;
        # That class is a RAP behaviour pool and must deploy AFTER the definition,
        # so it is identified from the source rather than from a ZBP_ name guess --
        # the prefix is a convention, the declaration is a fact.
        if o["type"] == "BDEF" and text:
            for cls in re.findall(r"implementation\s+in\s+class\s+([A-Za-z0-9_/]+)",
                                  text, re.I):
                behavior_pools.add(cls.upper())
        o["order"] = order_of(o["type"], o.get("parent_fugr"))

    if short_groups:
        log("  [WARN] function group(s) left out, a module could not be read: %s. Run extract "
            "again; to send a group without it, set select: true on its row."
            % "; ".join(short_groups))

    # Every row must carry a tier before sort_plan groups by it, INCLUDING the
    # ones the loop above skipped. `via: request` rows `continue` past the tier
    # assignment at the end of that body, so an extract of any package holding
    # one -- ENHO, TRAN, TOBJ, SXCI, AQQU/AQSG, AVAS, SUSC -- died with
    # KeyError: 'order' before it ever wrote a plan. Measured on ZPP_000,
    # 2026-08-24: 54 of 179 rows were via: request and none had a tier.
    #
    # Swept here rather than patched into the `continue` because a sweep cannot
    # be bypassed by the next early exit somebody adds to that loop. setdefault,
    # not assignment: rows that already earned a tier keep it.
    ensure_order(objs)

    # Re-tier now that every BDEF has been read: a class is only known to be a
    # behaviour pool after the definition that names it has been parsed, and that
    # may be later in the list than the class itself.
    for o in objs:
        if o["type"] == "CLAS" and o["from"] in behavior_pools:
            o["order"] = order_of("CLAS", behavior_pool=True)
            o["note"] = ((o.get("note", "") + "; ") if o.get("note") else "") + (
                "RAP behaviour pool - deploys after its behaviour definition")
    if behavior_pools:
        log("  behaviour pool(s) re-tiered after their definitions: %s"
            % ", ".join(sorted(behavior_pools)))

    for o in objs:
        proposed, note = propose(o["from"], args.prefix_from, args.prefix_to, nm)
        note = too_long(proposed, o["type"]) or note
        o["to"] = proposed
        if note:
            o["note"] = ((o.get("note", "") + "; ") if o.get("note") else "") + note

    # Names are settled, so cross-object references inside opts can be resolved.
    # A binding that keeps the SOURCE service-definition name activates cleanly on
    # the target and serves the wrong definition -- silent, and only visible to
    # whoever calls the service.
    name_map = {o["from"]: o["to"] for o in objs}

    def ref_target(ref: str) -> str:
        """An object name inside opts: this plan's target, else the name map's,
        else unchanged (SAP standard types stay). The name map step came on
        2026-12-15: DTEL ZPH_PP050_E_YIELD kept ZPP_035_D_YIELD, a domain in
        another package the map covers, and failed to activate on NR4."""
        up = ref.upper()
        if up in name_map:
            return name_map[up]
        return (nm.target(up) if nm is not None else None) or ref

    for o in objs:
        opts = dict(o.pop("_raw_opts", {}) or {})
        # A data element's domain and a table type's row type are OBJECT NAMES. If
        # they travel unmapped, the new object binds to the source system's domain
        # -- which either does not exist on the target or, worse, does and is
        # something else. Names not in this transfer are left alone: STRING and
        # every other SAP standard type is meant to stay as it is.
        for key in ("domain", "row_type"):
            if opts.get(key):
                opts[key] = ref_target(opts[key])
        incs = o.pop("_incs", None)
        if incs:
            # Source names; the target name is L<target group><suffix>, derived
            # where it is needed so an edited group name carries them along.
            opts["includes"] = incs
        fms = o.pop("_fms", None)
        fm_desc = o.pop("_fm_desc", {}) or {}
        fm_proc = o.pop("_fm_proc", {}) or {}
        if fms:
            # The same prefix rule as the objects, because a module keeps its
            # group's family name. Written as from/to pairs so the transform and
            # the deploy both work from one list.
            opts["function_modules"] = [
                {"from": fm, "to": propose(fm, args.prefix_from, args.prefix_to, nm)[0],
                 **({"description": fm_desc[fm]} if fm_desc.get(fm) else {}),
                 **fm_proc.get(fm, {})}
                for fm in fms]
        src_sd = opts.pop("_service_definition_src", None)
        if src_sd:
            opts["service_definition"] = ref_target(src_sd)
            if opts["service_definition"] == src_sd:
                o["note"] = ((o.get("note", "") + "; ") if o.get("note") else "") + (
                    "service definition %s is not in this transfer - the binding "
                    "will point at it by that name on the target" % src_sd)
        if opts:
            o["opts"] = opts

    objs = sort_plan(objs)

    target_system = target_client = ""
    if args.target:
        log()
        log("  probing target for existing names...")
        tclient, turl, tsapclient = connect(args.target)
        target_system, target_client = turl, tsapclient
        log("  target   %s  client=%s" % (turl, tsapclient))
        unchecked = []
        for o in objs:
            exists = on_target(tclient, o["to"], o["type"])
            if exists is None:
                if note_unchecked(o, o["to"], args.on_exists == "block"):
                    unchecked.append(o["to"])
                continue
            o["exists_on_target"] = exists
            # Overwriting an object the target already has must be opted into,
            # never inherited from a default.
            if exists and args.on_exists == "block":
                # On a shared system the name is someone else's object: dropping
                # the row would still map every reference to it. The rename stage
                # refuses while any row says blocked.
                o["blocked"] = "exists"
            elif exists:
                o["select"] = False
        # Function modules ride with their group and are not rows, but their
        # names collide just the same.
        for o in objs:
            for fm in ((o.get("opts") or {}).get("function_modules") or []):
                fm_exists = on_target(tclient, fm["to"], "FUNC")
                if fm_exists is None and note_unchecked(
                        o, "function module " + fm["to"], args.on_exists == "block"):
                    unchecked.append(fm["to"])
                if fm_exists:
                    o["note"] = ((o.get("note", "") + "; ") if o.get("note") else "") + (
                        "function module %s already exists on the target" % fm["to"])
                    if args.on_exists == "block":
                        o["blocked"] = "exists"
        if unchecked:
            log("  [WARN] the target search failed for %d name(s), so it is NOT known whether "
                "they are already there: %s%s. Those rows are left out; run extract again."
                % (len(unchecked), ", ".join(unchecked[:6]), " ..." if len(unchecked) > 6 else ""))

    meta = {
        "name": args.name or args.package.lower(),
        "created": args.created,
        "reason": args.reason or ("extracted from %s" % args.package.upper()),
        "source_conn": args.source, "source_system": url or "",
        "source_client": sap_client or "", "source_package": args.package.upper(),
        "target_conn": args.target or "", "target_system": target_system,
        "target_client": target_client, "to_package": args.to_package.upper(),
        "transport": args.transport, "catalog": args.catalog,
        "prefix_from": args.prefix_from, "prefix_to": args.prefix_to,
        "name_map": str(Path(args.name_map).resolve()) if args.name_map else "",
    }
    out = Path(args.out)
    write_plan(out, meta, objs)

    log()
    log("=" * 66)
    for o in objs:
        # "not selected" is two different facts and an agent summarising this
        # output cannot tell them apart: already on the target (fine, nothing to
        # do) versus ADT cannot carry it (an open item somebody has to move by
        # hand). Say which.
        via = o.get("via") or "adt"
        flag = "" if o["select"] else (
            "  [via: %s - NOT transferred, open item]" % via if via != "adt"
            else "  [not selected]")
        log("  %-5s %-4s %-28s -> %-28s%s"
            % (o["order"], o["type"], o["from"], o["to"], flag))
    # Function modules are NOT rows -- they ride with their group. Printing them
    # is not decoration: a reviewer who reads "20 objects" and approves has not
    # been told about the module travelling alongside, and invisible cargo is the
    # one thing the plan exists to prevent.
    carried = [(o["to"], fm) for o in objs
               for fm in ((o.get("opts") or {}).get("function_modules") or [])]
    if carried:
        log("  %-5s %-4s %s" % ("", "", "-- carried by their group, not rows --"))
        for grp, fm in carried:
            log("  %-5s %-4s %-28s -> %-28s  (in %s)"
                % ("", "FUNC", fm["from"], fm["to"], grp))
    log("=" * 66)
    log("  %d objects%s -> %s"
        % (len(objs),
           (" + %d function module(s)" % len(carried)) if carried else "", out))
    if skipped:
        log("  skipped (not transferable): %s" % ", ".join(skipped[:6]))
    log()
    log("  NEXT: read the plan, fix the names, then transfer. Nothing has moved.")


if __name__ == "__main__":
    main()
