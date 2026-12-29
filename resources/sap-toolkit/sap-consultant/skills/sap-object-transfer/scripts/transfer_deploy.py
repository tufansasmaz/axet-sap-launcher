#!/usr/bin/env python3
"""Deploy a transformed plan onto the target system, and record what happened.

Stage 3 of a cross-system object transfer. Every SAP write goes through the
PERSISTENT MCP session over its local HTTP transport -- never a one-shot script.
That is the house rule, and a transfer is exactly the workload it protects: dozens
of writes in a row is where stranded locks and ghost transports come from.

It uses the project's own session, whose port and token are on record
(transfer_session.py); `adt_call.py --ensure-server` starts it.

    py transfer_deploy.py --plan .transfer/zrea/plan.yaml
       [--only ZKIB_GDP_LOG,ZKIB_GDP_LOG_RPT] [--dry-run]
       [--overwrite NAME ...] [--overwrite-all]

Before the first write every source object is read off the target and compared
with what this run would send (deploy_check.py): an object the target already
holds is skipped, and one the target holds in a version this plan did not send
stops the run until a person says it may be overwritten (--overwrite NAME).

Writes runs/<UTC>.yaml next to the plan. Exit 0 = every attempted object landed.
Exit 1 = at least one failed (the run file names which and at which step).
Exit 3 = the target differs from what this plan sent; nothing was written.
ASCII output only (cp1252 console).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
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
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parents[1] / "sap-adt" / "scripts"))

from transfer_session import START_HINT, session_address  # noqa: E402
from transfer_types import kit_type_for  # noqa: E402
import deploy_check as dc  # noqa: E402

# Types whose definition IS its text and whose generic create path does not exist:
# make an empty shell, then let the push carry the real definition. Everything
# else is created directly by adt_create.
SHELL_FIRST = {"TABL", "STRU", "BDEF", "SRVD", "DDLS"}

try:
    import yaml
except ImportError:
    sys.exit("[FAIL] PyYAML is required:  py -m pip install pyyaml")


class Session:
    """The persistent MCP session, over its documented local HTTP transport."""

    def __init__(self, port: int, token: str):
        self.base = "http://127.0.0.1:%d" % port
        self.token = token

    def call(self, tool: str, **kwargs) -> dict:
        req = urllib.request.Request(
            "%s/tool/%s" % (self.base, tool),
            data=json.dumps(kwargs).encode("utf-8"),
            headers={"Authorization": "Bearer " + self.token,
                     "Content-Type": "application/json"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return {"ok": False, "error": "HTTP %s" % e.code,
                    "detail": e.read().decode("utf-8", "replace")[:400]}
        except Exception as e:
            return {"ok": False, "error": str(e)[:300]}

    def health(self) -> dict:
        req = urllib.request.Request(self.base + "/health",
                                     headers={"Authorization": "Bearer " + self.token})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))


def log(m: str = "") -> None:
    print(m, flush=True)


NO_DESCRIPTION = ("no description for this object in out/descriptions.json - the source "
                  "had none or the plan predates 2026-12-14; write `description:` on the "
                  "row in plan.yaml and re-run transfer_rename.py")


def describe(text: str) -> str:
    """@EndUserText.label from a DDL-style payload, or ''."""
    for line in text.splitlines()[:12]:
        if "@EndUserText.label" in line and "'" in line:
            got = line.split("'")[1].strip()
            if got:
                return got[:60]
    return ""


def description_for(descriptions: dict, base: Path, code: str, name: str) -> str:
    """The object's description: the source's (renamed), else its DDL label.

    Never a made-up text. A placeholder naming the source object is what the
    deploy wrote until 2026-12-14, and it carried the source system's names into
    the target where nothing scans for them.
    """
    got = str(descriptions.get("%s/%s" % (code, name), "")).strip()
    if got:
        return got[:60]
    for f in sorted((base / "out" / code).glob(name + ".*")):
        got = describe(f.read_text(encoding="utf-8"))
        if got:
            return got
    return ""


def set_descriptions(s, objs: list[dict], descriptions: dict, base: Path,
                     transport: str, results: list[dict]) -> int:
    """--descriptions-only: write each selected object's description onto the target.

    For objects a run has already created -- the DAD -> NR4 pilot objects carry
    "Migrated from <source name>". Function modules go with their group. Returns
    the number of failures; every row lands in `results`.
    """
    failed = 0
    for o in objs:
        name, code = str(o["to"]).upper(), o["type"]
        items = [(name, code, kit_type_for(code), "",
                  description_for(descriptions, base, code, name))]
        for fm in ((o.get("opts") or {}).get("function_modules") or []):
            fm_to = str(fm.get("to", "")).upper()
            items.append((fm_to, "FUNC", "function", name,
                          str(descriptions.get("FUNC/%s" % fm_to, "")).strip()))
        for target, tcode, kt, group, desc in items:
            row = {"to": target, "type": tcode, "step": "describe"}
            if not kt or not desc:
                row.update(status="error",
                           message=NO_DESCRIPTION if kt else "no ADT document for %s" % tcode)
                failed += 1
                log("  %-28s FAIL  %s" % (target, "no description" if kt else "type not addressable"))
            else:
                res = s.call("adt_set_description", name=target, object_type=kt,
                             description=desc, function_group=group, transport=transport)
                if ok(res):
                    row["status"] = "success"
                    log("  %-28s ok    %s" % (target, desc[:40]))
                else:
                    row.update(status="error", message=why(res))
                    failed += 1
                    log("  %-28s FAIL  %s" % (target, why(res)[:60]))
            results.append(row)
    return failed


def is_bare_shell(session, name: str, kit_type: str) -> bool:
    """Is the object on the target still SAP's freshly generated empty shell?

    A shell created by adt_create_ddic_shell has exactly one field, and it is the
    generated client placeholder:

        define table zkib_gdp_log {
          key client : abap.clnt not null;
        }

    Nothing hand-written looks like that -- a real customer table names its client
    column `mandt` and has other fields. So this is a safe, re-checkable signal
    that there is no data behind the field the pre-push guard is protecting.

    Anything unreadable or unexpected answers False. Refusing to ack costs a
    blocked push and a human decision; acking wrongly costs a dropped column.
    """
    try:
        res = session.call("adt_get_source", name=name, object_type=kit_type)
    except Exception:
        return False
    src = ""
    if isinstance(res, dict):
        src = res.get("source") or res.get("content") or ""
    if not src or "{" not in src:
        return False
    body = src[src.index("{") + 1:src.rindex("}")] if "}" in src else ""
    fields = [ln.strip() for ln in body.splitlines()
              if ln.strip() and ":" in ln and not ln.strip().startswith("//")]
    return (len(fields) == 1
            and re.match(r"^key\s+client\s*:\s*abap\.clnt\b", fields[0], re.I) is not None)


def explicit_v_includes(source: str, group: str) -> list[str]:
    """Uncommented `INCLUDE L<group>Vnn` lines in a group's main program.

    SAP binds an update or RFC module's generated Vnn wrapper itself. On NR4 (BASIS
    756, 2026-12-15) the main program also carried an explicit INCLUDE of V01 that
    no kit write put there, so the wrapper's FORM came in twice and the group would
    not activate ("A FORM already exists with the name ..."). Not seen on NS4 (816).
    """
    pat = re.compile(r"^\s*INCLUDE\s+L%sV\d\d\b" % re.escape(group.upper()), re.I)
    return [ln.strip() for ln in (source or "").splitlines()
            if not ln.lstrip().startswith("*") and pat.match(ln)]


VALUE_HELP = re.compile(r"\s+with\s+value\s+help\s+(/?[\w/]+)(?:\s+where\s[^;]*)?;", re.I)
MISSING_SHLP = re.compile(r"search help\s+(/?[\w/]+)\s+(?:not active|does not exist|is not active)", re.I)


def strip_value_helps(source: str, names: set[str]) -> tuple[str, list[str]]:
    """The table source with the `with value help X ...;` clauses of the given search
    helps taken out, and the names it removed.

    A search help whose selection method is the table that uses it (DAD -> NR4,
    2026-12-15: ZPP_009_T_WROOM / ZPP_009_SH_ROOM_ASSIGMENT) cannot go first: it needs
    the table, and the table does not activate without it ("Search help ... not
    active"). The table goes without the clause, the search help is made on it, and
    the full definition is written afterwards."""
    removed = []

    def cut(m):
        if m.group(1).upper() in names:
            removed.append(m.group(1).upper())
            return ";"
        return m.group(0)
    return VALUE_HELP.sub(cut, source), removed


def write_function_group(s, group: str, incs: tuple[str, list[str]], fms: list,
                         base: Path, descriptions: dict, transport: str,
                         results: list, skip: set | None = None,
                         on_landed=None) -> int:
    """Write one group's includes and modules, then activate them together.

    Returns the number of rows that failed. A module whose push landed but whose
    own activation failed is retried in the group's joint activation, and counts
    as written when that passes.
    """
    failed = 0
    skip = skip or set()
    landed = on_landed or (lambda key, path: None)
    src_group, inc_names = incs
    members = [{"name": group, "object_type": "functiongroup"}]
    for inc in inc_names:
        inc_to = "L" + group + inc[len("L" + src_group):]
        fsrc = base / "out" / "FINC" / (inc_to + ".src")
        row = {"to": inc_to, "type": "FINC"}
        if not fsrc.is_file():
            row.update(status="error", step="read",
                       message="transformed include source missing at %s" % fsrc.name)
            results.append(row); failed += 1
            log("  %-28s FAIL  include source missing" % inc_to)
            continue
        if "FINC/" + inc_to in skip:
            row.update(status="skipped", step="compare", reason="already on target")
            results.append(row)
            log("  %-28s SKIP  already on target" % inc_to)
            continue
        res = s.call("adt_write_function_group_include", name=inc_to, function_group=group,
                     source_file=str(fsrc), transport=transport)
        if ok(res):
            row.update(status="success", step="write")
            landed("FINC/" + inc_to, fsrc)
            members.append({"name": inc_to, "object_type": "include", "function_group": group})
            log("  %-28s ok    include %s" % (inc_to, res.get("message", "written")
                                               if isinstance(res, dict) else "written"))
        else:
            row.update(status="error", step="write", message=why(res))
            failed += 1
            log("  %-28s FAIL  %s" % (inc_to, why(res)[:60]))
        results.append(row)
    if len(members) > 1:
        act = s.call("adt_activate", objects=members)
        log("  %-28s %s" % (group, "ok    group + includes active" if ok(act)
                            else "..    not active yet (%s), retried with the modules"
                            % why(act)[:80]))

    retry = []
    for fm in fms:
        fm_to = str(fm.get("to", "")).upper()
        fsrc = base / "out" / "FUNC" / (fm_to + ".src")
        frow = {"to": fm_to, "type": "FUNC"}
        if not fsrc.is_file():
            frow.update(status="error", step="read",
                        message="transformed module source missing at %s" % fsrc.name)
            results.append(frow); failed += 1
            log("  %-28s FAIL  module source missing" % fm_to)
            continue
        if "FUNC/" + fm_to in skip:
            frow.update(status="skipped", step="compare", reason="already on target")
            results.append(frow)
            log("  %-28s SKIP  already on target" % fm_to)
            continue
        if not descriptions.get("FUNC/%s" % fm_to):
            frow.update(status="error", step="describe", message=NO_DESCRIPTION)
            results.append(frow); failed += 1
            log("  %-28s FAIL  no description (reports/descriptions.md)" % fm_to)
            continue
        fres = s.call("adt_write_function_module", name=fm_to,
                      function_group=group, source_file=str(fsrc),
                      description=descriptions.get("FUNC/%s" % fm_to, ""),
                      transport=transport,
                      # rfc / update travel with the module; normal sends nothing.
                      **({"processing_type": fm["processing"],
                          "update_task_kind": fm.get("update_kind", "")}
                         if fm.get("processing") else {}))
        if ok(fres):
            frow.update(status="success", step="activate")
            landed("FUNC/" + fm_to, fsrc)
            log("  %-28s ok    module created + source pushed" % fm_to)
        else:
            frow.update(status="error", step="write", message=why(fres))
            failed += 1
            log("  %-28s FAIL  %s" % (fm_to, why(fres)[:60]))
            if isinstance(fres, dict) and fres.get("error") == "fm_write_failed":
                retry.append((frow, fsrc))   # pushed, not activated
        results.append(frow)
        members.append({"name": fm_to, "object_type": "function", "function_group": group})

    if retry:
        act = s.call("adt_activate", objects=members)
        if ok(act):
            for frow, fsrc in retry:
                frow.update(status="success", step="activate", message="")
                landed("FUNC/" + frow["to"], fsrc)
                failed -= 1
            log("  %-28s ok    group, includes and modules active together" % group)
        else:
            # The reason goes on every module row: it is what blocks them, and the
            # run file is the only record (c12: "not active yet" said nothing).
            for frow, _ in retry:
                frow["message"] = "joint activation: %s | %s" % (why(act), frow.get("message", ""))
            log("  %-28s FAIL  joint activation: %s" % (group, why(act)[:60]))

    # A warning, not a failure: the kit did not write the line and cannot remove it
    # (the main program is SAP's); a person comments it out and activates.
    if any(fm.get("processing") in ("update", "rfc") for fm in fms):
        got = s.call("adt_get_source", name=group, object_type="functiongroup")
        found = explicit_v_includes(got.get("source", "") if isinstance(got, dict) else "",
                                    group)
        if found:
            msg = ("main program SAPL%s binds its generated wrapper explicitly (%s); SAP "
                   "binds it too, so its FORM exists twice and the group will not "
                   "activate. Comment the line out in SE80/SE37 and activate the group."
                   % (group, "; ".join(found)))
            results.append({"to": group, "type": "FUGR", "status": "warning",
                            "step": "check", "message": msg})
            log("  %-28s WARN  explicit %s in the main program" % (group, found[0]))
    return failed


def ok(res: dict) -> bool:
    """The tools return {ok: ...} or a bare result; treat an absent flag as fine."""
    if not isinstance(res, dict):
        return True
    if "ok" in res:
        return bool(res["ok"])
    return "error" not in res and "error_type" not in res


def why(res: dict) -> str:
    """Everything a human needs to act, in one string.

    The `log` tail is included deliberately. An earlier version reported only the
    short error code ("create_shell_failed") and the engine's own log -- which
    named the actual HTTP status and SAP message -- was discarded. The failure was
    then unreproducible from the run file, which is the one artifact that is
    supposed to survive. A run record that drops the diagnostic is not a record.
    """
    if not isinstance(res, dict):
        return ""
    # Generous caps on purpose. The terminal line slices this down to ~70 chars;
    # the run FILE keeps all of it, and a file has no reason to be terse. The
    # engine's log is where the HTTP status and the SAP message live.
    parts = []
    for k in ("error", "error_type", "hint", "detail"):
        if res.get(k):
            parts.append("%s=%s" % (k, str(res[k])[:300]))
    for k in ("message", "log"):
        if res.get(k):
            parts.append("%s=%s" % (k, str(res[k])[-2000:]))
    return " | ".join(parts) if parts else json.dumps(res)[:500]


def was_there(row: dict, name: str, what: str) -> None:
    """The create met an object of that name on the target: the row says so instead of
    "created". A warning, never an error: a re-run meets the objects of its own first run."""
    row.update(status="warning", step="create",
               message="%s was already on the target: %s" % (name, what))


# Built from parameters or XML, not from a source text: nothing to compare.
NOT_COMPARED = {"DOMA", "DTEL", "TTYP", "MSAG", "SRVB"}


def compare_items(objs: list[dict], base: Path) -> tuple[list[dict], list[str]]:
    """The source objects a run would write: (items, names not compared).

    An item is {key, name, code, kit_type, group, path}. A function group's
    includes and modules are items of their own; the group itself is a container.
    """
    items, not_compared = [], []
    for o in objs:
        name, code = str(o["to"]).upper(), str(o["type"]).upper()
        opts = o.get("opts") or {}
        if code == "FUGR":
            src_group = str(o.get("from", "")).upper()
            for inc in (opts.get("includes") or []):
                inc = str(inc).upper()
                inc_to = "L" + name + inc[len("L" + src_group):]
                items.append({"key": "FINC/" + inc_to, "name": inc_to, "code": "FINC",
                              "kit_type": "include", "group": "",
                              "path": base / "out" / "FINC" / (inc_to + ".src")})
            for fm in (opts.get("function_modules") or []):
                fm_to = str(fm.get("to", "")).upper()
                items.append({"key": "FUNC/" + fm_to, "name": fm_to, "code": "FUNC",
                              "kit_type": "function", "group": name,
                              "path": base / "out" / "FUNC" / (fm_to + ".src")})
            continue
        kt = kit_type_for(code)
        if code in NOT_COMPARED or not kt:
            not_compared.append("%s:%s" % (code, name))
            continue
        items.append({"key": "%s/%s" % (code, name), "name": name, "code": code,
                      "kit_type": kt, "group": "",
                      "path": base / "out" / code / (name + ".src")})
    return items, not_compared


def compare_with_target(s, items: list[dict], record: dict) -> None:
    """Read each item off the target and set its verdict and detail in place."""
    for it in items:
        if not it["path"].is_file():
            it.update(verdict="", detail="payload missing")   # the write reports it
            continue
        sent = it["path"].read_text(encoding="utf-8")
        target, err = dc.read_target(s, it["name"], it["kit_type"], it["group"])
        it["verdict"] = dc.classify(sent, target, dc.recorded_sha(record, it["key"]), err)
        it["detail"] = err if err else dc.summary(sent, target)


def report_comparison(items: list[dict], not_compared: list[str],
                      overrides: set[str], overwrite_all: bool) -> list[dict]:
    """Print the verdicts; return the items that stop the run."""
    counts: dict[str, int] = {}
    for it in items:
        if it.get("verdict"):
            counts[it["verdict"]] = counts.get(it["verdict"], 0) + 1
    log("  compared with the target: %s" % (", ".join(
        "%d %s" % (n, v) for v, n in sorted(counts.items())) or "nothing"))
    if not_compared:
        log("  not compared (no source text): %s" % ", ".join(not_compared))
    stops = []
    for it in items:
        v = it.get("verdict")
        if v == dc.SAME:
            log("  %-28s same  already on target - will be skipped" % it["name"])
        elif v == dc.LAYOUT:
            log("  %-28s blank only blank lines differ - will be written" % it["name"])
        elif v == dc.TEMPLATE:
            log("  %-28s tmpl  the target holds only SAP's generated skeleton - "
                "will be written" % it["name"])
        elif v == dc.OURS:
            log("  %-28s ours  the target holds what this plan sent last time" % it["name"])
        elif v in dc.STOP:
            allowed = dc.overridden(it["key"], it["name"], overrides, overwrite_all)
            why_ = {dc.CHANGED: "changed on the target since this plan sent it",
                    dc.NO_RECORD: "differs from the target and this plan never sent it",
                    dc.UNREADABLE: "the target could not be read"}[v]
            log("  %-28s %s  %s%s" % (it["name"], "OVER" if allowed else "STOP", why_,
                                     " (--overwrite given)" if allowed else ""))
            if it.get("detail"):
                log("  %-28s       %s" % ("", it["detail"]))
            if not allowed:
                stops.append(it)
    return stops


def select_only(objs: list[dict], only: list[str]) -> list[dict]:
    """--only NAME or TYPE:NAME. A bare name two rows share stops the run.

    DAD -> NR4, 2026-12-15: --only ZPH_PP052TUNPACK picked the table AND the
    function group SE54 had named after it, and an empty group was created on
    the target. A name now has to point at one row, or carry its type.
    """
    picked, ambiguous = [], []
    for spec in only:
        typ, _, name = spec.rpartition(":") if ":" in spec else ("", "", spec)
        rows = [o for o in objs if str(o["to"]).upper() == name
                and (not typ or str(o["type"]).upper() == typ)]
        if not typ and len(rows) > 1:
            ambiguous.append("%s (%s)" % (name, ", ".join(
                "%s:%s" % (o["type"], name) for o in rows)))
            continue
        picked += [o for o in rows if o not in picked]
    if ambiguous:
        sys.exit("[FAIL] --only names more than one row: %s\n"
                 "  Give the type, e.g. --only TABL:NAME. Nothing was written."
                 % "; ".join(ambiguous))
    return picked


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True)
    # Both optional: the project's recorded session is used (transfer_session.py).
    ap.add_argument("--port", type=int, help="only for a session started by hand")
    ap.add_argument("--token", help="only for a session started by hand (or ABAP_HTTP_TOKEN)")
    ap.add_argument("--only", default="", help="comma-separated TARGET names, TYPE:NAME where two rows share one (thin slice)")
    ap.add_argument("--dry-run", action="store_true",
                    help="resolve and print the sequence; call no write tool")
    ap.add_argument("--overwrite", action="append", default=[], metavar="NAME",
                    help="write this object although the target holds a version "
                         "this plan did not send (NAME or TYPE:NAME, repeatable). "
                         "Only after the person has seen the difference and agreed.")
    ap.add_argument("--overwrite-all", action="store_true",
                    help="as --overwrite, for every object the comparison stops")
    ap.add_argument("--descriptions-only", action="store_true",
                    help="only set each selected object's description from "
                         "out/descriptions.json (objects already on the target)")
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    port, token = session_address(plan_path, args.port, args.token, writes=True)
    base = plan_path.parent
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    # A row extract marked `blocked` names an object that already exists on the
    # target. rename refuses such a plan; a deploy run straight after a hand edit
    # must refuse it too, before the first write.
    blocked = [str(o.get("to")) for o in (plan.get("objects") or []) if o.get("blocked")]
    if blocked:
        print("[BLOCKED] %d row(s) marked blocked (already on the target): %s"
              % (len(blocked), ", ".join(blocked[:10])))
        sys.exit(2)
    target = plan.get("target") or {}
    only = [n.strip().upper() for n in args.only.split(",") if n.strip()]
    # Written by transfer_rename.py: each object's SOURCE description with the
    # names renamed. Until 2026-12-14 the deploy wrote "Migrated from <source
    # name>" instead, on every object it created.
    desc_file = base / "out" / "descriptions.json"
    if not desc_file.is_file():
        sys.exit("[FAIL] out/descriptions.json is missing. Re-run transfer_extract.py "
                 "and transfer_rename.py: the deploy takes each description from "
                 "the source and never invents one.")
    descriptions = json.loads(desc_file.read_text(encoding="utf-8"))

    log("=" * 66)
    log("DEPLOY  %s" % plan_path.name)
    log("=" * 66)

    s = Session(port, token)
    try:
        h = s.health()
    except Exception as e:
        sys.exit("[FAIL] no MCP session on port %d (%s). %s" % (port, str(e)[:120], START_HINT))
    log("  session  %d tools, auth=%s" % (h.get("tool_count", 0), h.get("auth")))

    # --- landscape guard -----------------------------------------------------
    # The plan RECORDS which system it was built against. Re-checking it here is
    # the whole reason that field exists: a plan aimed at one system, executed
    # against another, is the failure this project already met once (the engine's
    # connection switch silently kept the previous system's credentials).
    logon = s.call("adt_logon")
    connected = str(logon.get("url") or logon.get("sap_url") or "").rstrip("/")
    expected = str(target.get("system") or "").rstrip("/")
    if expected and connected and expected != connected:
        sys.exit("[FAIL] wrong system.\n  plan targets : %s\n  connected to : %s\n"
                 "  Nothing was written." % (expected, connected))
    log("  target   %s%s" % (connected or "(unreported)",
                             "  [matches the plan]" if expected and connected else ""))

    transport = target.get("transport") or ""
    package = target.get("package") or ""
    if not transport or not package:
        sys.exit("[FAIL] plan has no target transport/package. Both are a human's "
                 "decision (Critical Rule 2) -- fill them in and re-run.")

    objs = [o for o in (plan.get("objects") or [])
            if o.get("select") and (o.get("via") or plan.get("defaults", {}).get("via")) == "adt"]
    if only:
        objs = select_only(objs, only)
    objs.sort(key=lambda o: o.get("order", 50))
    if not objs:
        sys.exit("[FAIL] nothing selected to deploy (check --only spelling).")

    log("  package  %s   transport %s" % (package, transport))
    log("  objects  %d" % len(objs))
    log()

    results, failed, to_publish, to_write_fms = [], 0, [], []
    group_includes: dict[str, tuple[str, list[str]]] = {}
    to_activate_together: list[tuple[dict, dict, Path]] = []

    # --- the target's current source vs what this run would send -------------
    # Before any write: out/ is not always where the target's source came from
    # (later runs, hand fixes, another plan). See deploy_check.py.
    verdicts: dict[str, str] = {}
    if not args.descriptions_only:
        overrides = {n.strip().upper() for v in args.overwrite for n in v.split(",")
                     if n.strip()}
        items, not_compared = compare_items(objs, base)
        compare_with_target(s, items, dc.load_record(base))
        verdicts = {it["key"]: it.get("verdict", "") for it in items}
        stops = report_comparison(items, not_compared, overrides, args.overwrite_all)
        log()
        if stops and not args.dry_run:
            log("[STOP] %d object(s) on the target differ from what this plan sent: %s"
                % (len(stops), ", ".join(it["name"] for it in stops[:15])))
            log("  Nothing was written. Show the person the differences above; only on")
            log("  their yes re-run with --overwrite NAME for each (or --overwrite-all).")
            sys.exit(3)

    def landed(key: str, path: Path) -> None:
        try:
            dc.remember(base, key, path.read_text(encoding="utf-8"), connected)
        except OSError as exc:
            log("  %-28s ..  could not record what was sent (%s)" % (key, str(exc)[:60]))

    if args.dry_run:
        for o in objs:
            kt = kit_type_for(o["type"])
            log("  %-5s %-5s %-28s  kit_type=%s%s"
                % (o.get("order"), o["type"], o["to"], kt,
                   "   [NO CREATE PATH]" if not kt else ""))
        log()
        log("  dry run - no write tool was called.")
        return

    pin = s.call("adt_set_transport", transport=transport)
    log("  pinned   %s  %s" % (transport, "ok" if ok(pin) else "FAILED: " + why(pin)))
    log()

    if args.descriptions_only:
        failed += set_descriptions(s, objs, descriptions, base, transport, results)

    for o in ([] if args.descriptions_only else objs):
        name, code = str(o["to"]).upper(), o["type"]
        kit_type = kit_type_for(code)
        row = {"to": name, "type": code}
        opts = o.get("opts") or {}
        # A row may name its own package: exit includes and BAdI classes of a
        # delivery go to the project's hook package while the rest of the run
        # goes to the target package (NR4, ZPP_000 -> ZPH_PP000 / ZPH_PP046).
        pkg = str(o.get("package") or package).upper()
        if pkg != package.upper():
            row["package"] = pkg
        desc = description_for(descriptions, base, code, name)
        if not desc:
            row.update(status="error", step="describe", message=NO_DESCRIPTION)
            results.append(row); failed += 1
            log("  %-28s FAIL  no description (reports/descriptions.md)" % name)
            continue

        # --- message class: create the shell, then write the texts -------------
        # Two steps because SAP silently DROPS messages passed to the create. The
        # texts come from the plan, read off the source at extract time.
        if code == "MSAG":
            res = s.call("adt_message_class", name=name, action="create",
                         description=desc,
                         package=pkg, transport=transport)
            if not ok(res) and "exist" not in why(res).lower():
                row.update(status="error", step="create", message=why(res))
                results.append(row); failed += 1
                log("  %-28s FAIL  create: %s" % (name, why(res)[:70]))
                continue
            existed = not ok(res) or bool(res.get("existed"))
            msgs = opts.get("messages") or []
            if msgs:
                res = s.call("adt_message_class", name=name, action="write",
                             messages=msgs, transport=transport)
                if not ok(res):
                    # The ADT REST layer for message classes has a known
                    # ETag/enqueue defect: it mistakes its OWN lock for someone
                    # else's, so a class this run created seconds ago answers
                    # "user X is currently editing". Measured on NS4 2026-08-11
                    # against a brand-new object, from a fresh process, after a
                    # server restart and an explicit stateless request -- and
                    # documented as a self-collision in the NTT ARC-1 playbook.
                    #
                    # There is nothing to retry. Retrying is the trap: it burns
                    # time and leaves more locks. Name the object and the remedy.
                    detail = why(res)
                    if "currently editing" in detail:
                        row.update(status="error", step="write",
                                   message="ADT self-collision on the message-class "
                                           "lock. The texts did NOT land. Clear the "
                                           "lock for %s in SM12 (or open and close it "
                                           "in SE91), then re-run -- do not retry in "
                                           "a loop. | %s" % (name, detail))
                        log("  %-28s FAIL  message-class lock (SM12 needed for %s)"
                            % (name, name))
                    else:
                        row.update(status="error", step="write", message=detail)
                        log("  %-28s FAIL  write texts: %s" % (name, detail[:70]))
                    results.append(row); failed += 1
                    continue
            row.update(status="success", step="write")
            results.append(row)
            if existed:
                was_there(row, name, "the plan's %d message(s) were written over its own "
                                     "numbers" % len(msgs) if msgs else "nothing was written into it")
                log("  %-28s WARN  already on the target; %d message(s) written into it"
                    % (name, len(msgs)))
                continue
            log("  %-28s ok    created + %d message(s)" % (name, len(msgs)))
            continue

        # --- function group: a container, created before anything it holds -----
        if code == "FUGR":
            res = s.call("adt_create_function_group", name=name, package=pkg,
                         description=desc,
                         transport=transport)
            if not ok(res):
                row.update(status="error", step="create", message=why(res))
                results.append(row); failed += 1
                log("  %-28s FAIL  create: %s" % (name, why(res)[:70]))
                continue
            row.update(status="success", step="create")
            results.append(row)
            if res.get("existed"):
                was_there(row, name, "the plan's includes and modules are written into it")
                log("  %-28s WARN  function group already on the target" % name)
            else:
                log("  %-28s ok    function group created" % name)

            # The modules come with the group -- they are not plan rows and there
            # is nothing else that would carry them. They are WRITTEN LATER: a
            # module body is ordinary ABAP and may call a CDS view, a class or a
            # table that deploys after its group (measured: the group is tier 8,
            # the views it selects from are tier 10, so writing the module here
            # fails activation every time). Queued for an end-of-run pass, the
            # same shape as the publish gate.
            for fm in (opts.get("function_modules") or []):
                to_write_fms.append((name, fm))
            if opts.get("includes"):
                group_includes[name] = (str(o["from"]).upper(),
                                        [str(i).upper() for i in opts["includes"]])
            continue

        if False:  # pragma: no cover - superseded by the end-of-run FM pass
            for fm in ():
                fm_to = str(fm.get("to", "")).upper()
                fsrc = base / "out" / "FUNC" / (fm_to + ".src")
                frow = {"to": fm_to, "type": "FUNC"}
                if not fsrc.is_file():
                    frow.update(status="error", step="read",
                                message="transformed module source missing at %s"
                                        % fsrc.name)
                    results.append(frow); failed += 1
                    log("    %-26s FAIL  module source missing" % fm_to)
                    continue
                fres = s.call("adt_write_function_module", name=fm_to,
                              function_group=name, source_file=str(fsrc),
                              description=descriptions.get("FUNC/%s" % fm_to, ""),
                              transport=transport)
                if ok(fres):
                    frow.update(status="success", step="activate")
                    log("    %-26s ok    module created + source pushed" % fm_to)
                else:
                    frow.update(status="error", step="write", message=why(fres))
                    failed += 1
                    log("    %-26s FAIL  %s" % (fm_to, why(fres)[:60]))
                results.append(frow)
            continue

        # --- parameter-built DDIC: the object IS its metadata ------------------
        # No source to push, and adt_create answers "Unsupported object type" for
        # all three. The parameters were read off the source object at extract
        # time and carried in the plan, so nothing is guessed here.
        if code in ("DOMA", "DTEL", "TTYP"):
            spec = {
                "DOMA": ("adt_create_domain",
                         lambda: {"datatype": opts.get("datatype", "CHAR"),
                                  "length": int(opts.get("length") or 10),
                                  "decimals": int(opts.get("decimals") or 0),
                                  "output_length": int(opts.get("output_length") or 0),
                                  "lowercase": str(opts.get("lowercase", "")).lower() == "true",
                                  # Already {'value','text'} as extracted (see
                                  # transfer_extract.py raw_opts/DOMA) -- the
                                  # shape adt_create_domain's fixed_values wants.
                                  # Omitted entirely (not []) when the source had
                                  # none, so a domain with no value range is not
                                  # mistaken for one whose range failed to carry.
                                  **({"fixed_values": opts["fixed_values"]}
                                     if opts.get("fixed_values") else {})}),
                "DTEL": ("adt_create_data_element",
                         lambda: {"domain_name": opts.get("domain", ""),
                                  "short_label": opts.get("short_label", ""),
                                  "medium_label": opts.get("medium_label", ""),
                                  "long_label": opts.get("long_label", ""),
                                  "heading_label": opts.get("heading_label", "")}),
                "TTYP": ("adt_create_table_type",
                         lambda: {"row_type": opts.get("row_type", ""),
                                  "access_type": opts.get("access_type", "standard"),
                                  "key_kind": opts.get("key_kind", "nonUnique"),
                                  "key_definition": opts.get("key_definition", "standard"),
                                  "key_components": list(opts.get("key_components") or [])}),
            }[code]
            tool, params = spec[0], spec[1]()
            missing = [k for k in ("domain_name", "row_type") if k in params and not params[k]]
            if missing:
                row.update(status="error", step="create",
                           message="plan is missing %s for this %s - re-run extract"
                                   % (", ".join(missing), code))
                results.append(row); failed += 1
                log("  %-28s FAIL  plan missing %s" % (name, ", ".join(missing)))
                continue
            res = s.call(tool, name=name, package=pkg,
                         description=desc,
                         transport=transport, **params)
            if not ok(res) and "exist" not in why(res).lower():
                row.update(status="error", step="create", message=why(res))
                results.append(row); failed += 1
                log("  %-28s FAIL  create: %s" % (name, why(res)[:70]))
                continue
            act = s.call("adt_activate", name=name, object_type=kit_type)
            row.update(status="success" if ok(act) else "error",
                       step="activate", **({} if ok(act) else {"message": why(act)}))
            if not ok(act):
                failed += 1
                log("  %-28s FAIL  activate: %s" % (name, why(act)[:60]))
            elif not ok(res) or res.get("existed"):
                # The engine leaves a domain as it is and rewrites the other two.
                left = not ok(res) or code == "DOMA"
                was_there(row, name, "left as it is, NOT compared with the plan - check it in "
                          "SE11" if left else "its content was rewritten from the plan")
                log("  %-28s WARN  already on the target, %s"
                    % (name, "left as it is - not compared with the plan" if left
                       else "content rewritten"))
            else:
                log("  %-28s ok    created + activated" % name)
            results.append(row)
            continue

        # --- service binding: create from the SOURCE's own triple --------------
        # Publishing is NOT done here. It is a gate at the end of the run, because
        # "Service Definition ... not yet active" is the normal answer while the
        # rest of the RAP stack is still activating.
        if code == "SRVB":
            binding = opts.get("binding") or {}
            sd = opts.get("service_definition") or ""
            if not sd:
                row.update(status="error", step="create",
                           message="plan carries no service_definition for this "
                                   "binding; re-run extract or fill it in")
                results.append(row); failed += 1
                log("  %-28s FAIL  no service_definition in the plan" % name)
                continue
            res = s.call("adt_create_service_binding", name=name, package=pkg,
                         description=desc,
                         service_definition=sd,
                         binding_version=binding.get("version", "V4"),
                         binding_category=binding.get("category", "0"),
                         contract=binding.get("contract", ""),
                         transport=transport)
            if not ok(res):
                row.update(status="error", step="create", message=why(res))
                results.append(row); failed += 1
                log("  %-28s FAIL  create: %s" % (name, why(res)[:70]))
                continue
            # Activation is not optional and not implied by create: the publish job
            # answers "Service Binding ... does not exist" for an inactive binding
            # that is plainly there. Measured on NS4 2026-08-11.
            act = s.call("adt_activate", name=name, object_type="servicebinding")
            if not ok(act):
                row.update(status="error", step="activate", message=why(act))
                results.append(row); failed += 1
                log("  %-28s FAIL  activate: %s" % (name, why(act)[:70]))
                continue
            row.update(status="success", step="activate")
            results.append(row)
            to_publish.append((name, binding.get("version", "V4")))
            log("  %-28s ok    binding created + activated -> %s (publish pending)"
                % (name, sd))
            continue

        if not kit_type:
            row.update(status="skipped", step="create",
                       reason="no create path in the engine for %s yet" % code)
            results.append(row)
            log("  %-28s SKIP  no engine create path for %s" % (name, code))
            continue

        src = base / "out" / code / (name + (".xml" if code in ("DOMA", "DTEL", "TTYP",
                                                               "MSAG", "SRVB") else ".src"))
        if not src.is_file():
            row.update(status="error", step="read",
                       message="transformed payload missing at %s" % src.name)
            results.append(row)
            failed += 1
            log("  %-28s FAIL  transformed payload missing" % name)
            continue

        text = src.read_text(encoding="utf-8")

        if verdicts.get("%s/%s" % (code, name)) == dc.SAME:
            row.update(status="skipped", step="compare", reason="already on target")
            results.append(row)
            log("  %-28s SKIP  already on target" % name)
            continue

        # Tables and structures are "blue source" objects on a modern S/4 system:
        # the definition is DDL text, so they need an empty SHELL first and the real
        # definition arrives with the push. adt_create cannot make one -- it answers
        # "Unsupported object type: TABL/DT", because its table path builds an
        # object from a field list rather than reproducing one from its own source.
        if code in SHELL_FIRST:
            res = s.call("adt_create_ddic_shell", name=name, object_type=kit_type,
                         package=pkg, description=desc, transport=transport)
        else:
            res = s.call("adt_create", object_type=kit_type, name=name, package=pkg,
                         description=desc, transport=transport)
        created = ok(res) or "exist" in why(res).lower()
        if not created:
            row.update(status="error", step="create", message=why(res))
            results.append(row)
            failed += 1
            log("  %-28s FAIL  create: %s" % (name, why(res)[:70]))
            continue

        # adt_push is atomic: lock -> PUT -> activate -> unlock, inside this one
        # session. That atomicity is why the write goes through MCP at all.
        res = s.call("adt_push", name=name, object_type=kit_type,
                     source_file=str(src), transport=transport)

        # The pre-push guard refuses to drop fields, and it is right to: dropping a
        # column destroys its data. It fires here for a reason that is not data
        # loss at all -- a table shell is born holding SAP's generated placeholder,
        # and the real definition replaces it:
        #
        #     define table zkib_gdp_log { key client : abap.clnt not null; }
        #
        # The ack is therefore allowed only against exactly that shape, checked on
        # the TARGET at this moment. An earlier version keyed off "did this run
        # create it", which broke on the case that matters most: a first attempt
        # that fails leaves a shell behind, and every retry then reads as
        # pre-existing and can never proceed. State is re-checkable; history is not.
        if not ok(res):
            dropped = re.search(r"fields DROPPED:\s*([^.]+)\.", why(res))
            if dropped and is_bare_shell(s, name, kit_type):
                fields = ",".join(f.strip() for f in dropped.group(1).split(","))
                log("  %-28s ..  target is an empty shell; acking the generated "
                    "placeholder (%s)" % (name, fields))
                res = s.call("adt_push", name=name, object_type=kit_type,
                             source_file=str(src), transport=transport,
                             ack_drop=fields)

        # A value help that is not on the target yet: the table goes without it, the
        # rest of the run goes on, and the row says what is left (see strip_value_helps).
        without_vh = []
        sent = src
        if not ok(res) and code in ("TABL", "STRU"):
            missing = {m.upper() for m in MISSING_SHLP.findall(why(res))}
            stripped, without_vh = strip_value_helps(text, missing)
            if without_vh:
                alt = src.with_name(src.stem + ".without-value-help.src")
                alt.write_bytes(stripped.encode("utf-8"))
                log("  %-28s ..  search help %s not on the target: writing the table "
                    "without its value help first" % (name, ", ".join(without_vh)))
                res = s.call("adt_push", name=name, object_type=kit_type,
                             source_file=str(alt), transport=transport)
                dropped = re.search(r"fields DROPPED:\s*([^.]+)\.", why(res))
                if not ok(res) and dropped and is_bare_shell(s, name, kit_type):
                    res = s.call("adt_push", name=name, object_type=kit_type,
                                 source_file=str(alt), transport=transport,
                                 ack_drop=",".join(f.strip() for f in dropped.group(1).split(",")))
                if not ok(res):
                    without_vh = []
                else:
                    sent = alt


        if not ok(res):
            row.update(status="error", step="push", message=why(res))
            results.append(row)
            failed += 1
            log("  %-28s FAIL  push: %s" % (name, why(res)[:70]))
            # The source landed and only its own activation failed. A report and
            # its includes check against each other: an include has no main
            # program of its own, and a report whose include is still inactive
            # does not compile -- so one at a time, whichever goes first fails.
            # Activated together at the end of the run (DAD -> NR4, 2026-12-15).
            if code in ("PROG", "INCL") and isinstance(res, dict) \
                    and res.get("source_uploaded") and res.get("activated") is False:
                to_activate_together.append((row, {"name": name, "object_type": kit_type},
                                             sent))
            continue

        landed("%s/%s" % (code, name), sent)

        # An object that was already on the target keeps the text it had -- on the
        # DAD -> NR4 pilot, "Migrated from <source name>" -- and adt_create answers
        # ok for it (NS4, 2026-12-14), so "did it exist" cannot be told from the
        # create. The engine compares first and writes only a different text.
        dres = s.call("adt_set_description", name=name, object_type=kit_type,
                      description=desc, transport=transport)
        if not ok(dres):
            log("  %-28s ..  description not updated: %s" % (name, why(dres)[:60]))
        if without_vh:
            row.update(status="warning", step="value-help",
                       message="active WITHOUT the value help of %s: create the search "
                               "help on this table (sap-classic-objects shlp-create, or "
                               "SE11), then re-run with --only %s:%s to write the full "
                               "definition" % (", ".join(without_vh), code, name))
            results.append(row)
            log("  %-28s WARN  active without value help %s - create it, then "
                "--only %s:%s" % (name, ", ".join(without_vh), code, name))
            continue
        row.update(status="success", step="activate")
        results.append(row)
        log("  %-28s ok    created + pushed + activated" % name)

    # --- reports and includes that only activate together ---------------------
    if to_activate_together:
        log()
        log("  reports and includes activated together (%d)" % len(to_activate_together))
        act = s.call("adt_activate", objects=[m for _, m, _ in to_activate_together])
        if ok(act):
            for row, m, sent in to_activate_together:
                row.update(status="success", step="activate", message="")
                landed("%s/%s" % (row["type"], m["name"]), sent)
                failed -= 1
                log("  %-28s ok    active (activated with its report/includes)" % m["name"])
        else:
            log("  %-28s FAIL  joint activation: %s" % ("", why(act)[:70]))

    # --- function-group pass ---------------------------------------------------
    # After everything else, for the reason above: a module body can reference any
    # object in the transfer, and its group is created early. Per group: its
    # includes first (TOP holds the global data, F01 the forms the modules call),
    # then the modules, then ONE activation of the group with all of them -- a
    # module activated on its own checks against an include that is not active
    # yet and stops on "... is unknown" (DAD -> NR4, 2026-12-15).
    if to_write_fms or group_includes:
        log()
        log("  function groups (%d include(s), %d module(s))"
            % (sum(len(v[1]) for v in group_includes.values()), len(to_write_fms)))
        order = list(dict.fromkeys([g for g in group_includes] + [g for g, _ in to_write_fms]))
        for group in order:
            failed += write_function_group(
                s, group, group_includes.get(group, ("", [])),
                [fm for g, fm in to_write_fms if g == group],
                base, descriptions, transport, results,
                skip={k for k, v in verdicts.items() if v == dc.SAME},
                on_landed=landed)

    # --- publish gate ---------------------------------------------------------
    # Last, and separately. A binding that activates but is never published looks
    # complete in every object list while its OData service does not exist -- found
    # live on this very system. `verified_published` is read back off the object,
    # so the run records the fact rather than the claim.
    if to_publish:
        log()
        log("  publish gate (%d binding(s))" % len(to_publish))
        for bname, bver in to_publish:
            res = s.call("adt_publish_service_binding", name=bname,
                         odata_version=bver)
            verified = res.get("verified_published") if isinstance(res, dict) else None
            row = {"to": bname, "type": "SRVB", "step": "publish"}
            if verified is True:
                row["status"] = "success"
                log("  %-28s ok    published (verified on the object)" % bname)
            else:
                row["status"] = "error"
                row["message"] = why(res) + " | verified_published=%s" % verified
                failed += 1
                log("  %-28s FAIL  publish: %s"
                    % (bname, (res.get("short_text") or why(res))[:60]))
            results.append(row)

    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    runs = base / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    run_file = runs / (stamp + ".yaml")
    plan_sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    lines = [
        "# Written by transfer_deploy.py. OUTCOME, not intent -- the plan is never",
        "# rewritten by a run.",
        "version: 1",
        "",
        "run:",
        "  plan: %s" % plan_path.name,
        "  plan_sha: %s" % plan_sha,
        "  finished: %s" % stamp,
        "",
        "target: {system: \"%s\", package: %s, transport: %s}"
        % (connected, package, transport),
        "",
        "results:",
    ]
    for r in results:
        # Block style, and the message as a literal block scalar. Flow style
        # collapsed multi-line engine logs into an unreadable single line and then
        # truncated them -- losing exactly the detail a failed run exists to keep.
        lines.append("  - to: %s" % r["to"])
        lines.append("    type: %s" % r["type"])
        lines.append("    status: %s" % r["status"])
        if r.get("package"):
            lines.append("    package: %s" % r["package"])
        if r.get("step"):
            lines.append("    step: %s" % r["step"])
        if r.get("reason"):
            lines.append("    reason: \"%s\"" % str(r["reason"]).replace('"', "'"))
        if r.get("message"):
            lines.append("    message: |")
            for ml in str(r["message"]).splitlines() or [""]:
                lines.append("      " + ml.rstrip())
    lines += ["", "summary:",
              "  attempted: %d" % len(results),
              "  success: %d" % sum(1 for r in results if r["status"] == "success"),
              "  error: %d" % sum(1 for r in results if r["status"] == "error"),
              "  skipped: %d" % sum(1 for r in results if r["status"] == "skipped"),
              "  warning: %d" % sum(1 for r in results if r["status"] == "warning"), ""]
    run_file.write_text("\n".join(lines), encoding="utf-8")

    log()
    log("  run      %s" % run_file)
    log("  NEXT: reconcile against the target - a run that claims success is")
    log("        evidence, not proof.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
