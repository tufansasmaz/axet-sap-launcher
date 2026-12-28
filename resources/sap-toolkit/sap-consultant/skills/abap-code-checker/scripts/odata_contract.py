#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Does this Gateway OData service keep the Fiori RFC contract? The check before delivery.

    py odata_contract.py --cwd . --service ZX_SRV [--path /sap/opu/odata/sap/ZX_SRV] [--json]

Run the same command until it prints the report. Each run either lists the adt_call.py
commands that fetch what it still needs (exit 4) or writes the report (exit 0 or 1). It never
talks to SAP itself: the answers are files under .axet-code/tmp/abap-code-checker/odata/<service>/
and adt_call.py writes them, so every SAP call stays visible in the agent's permission log.

Three rounds of answers:
  1. the service's $metadata and its registration (/IWBEP/I_MGW_SRH: which DPC_EXT class)
  2. the DPC_EXT source, and per entity set four GET requests: $top=2 with $inlinecount,
     $top=1&$skip=1, /$count, a filter that matches nothing, a filter on a property that
     does not exist
  3. the interface (FUPARAREF) of every customer function module the DPC_EXT calls, and which
     of its parameter types are table types (DD40L)

What it reports (blocker and major fail the check, exit 1):
  blocker  $metadata does not answer: there is no service to check
  major    the running service: $top or $skip ignored, an unstable order between pages, no or
           a wrong $inlinecount/$count, a filter that matches nothing returns rows, a list read
           or a bad filter answered with a 5xx, an error answer with no message text
  major    the RFCs: a customer function module without a BAPIRET2 return table, more than one
           result table behind one call, a single record wrapped in a table for CREATE/UPDATE
  major    the DPC_EXT source: R028-R030 of abap_rules.py (RETURN never reaches the app, a
           business error sent as a 500, an exception without a message)
  note     what could not be checked, and the tests only a person in the app can run; those are
           listed every time, never counted as passed

Answers come from DEV. On a QA/PRD connection adt_odata asks for acknowledge_risk and an
approval, because an entity set returns business data; $metadata is never gated.

Exit: 0 nothing blocks, 1 findings, 2 usage or an unreadable answer, 4 fetch what was printed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote as urlquote

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abap_rules  # noqa: E402

SCRATCH = Path(".axet-code") / "tmp" / "abap-code-checker" / "odata"
MAX_SETS = 12                     # entity sets probed; the rest are listed as not checked
RETURN_TYPES = {"BAPIRET2", "BAPIRET2_T", "BAPIRET2_TAB", "BAPIRETTAB", "BAPIRET2_TT",
                "BAPIRET1", "BAPIRETURN", "BAPIRETURN1", "BAPIRET2_T_TAB"}
NO_MATCH = "~KIT~"                # a filter value no real row carries
GHOST = "ZzKitNoSuchProperty"
CUSTOMER_FM = re.compile(r"CALL\s+FUNCTION\s+'((?:Z|Y|/[A-Z0-9_]+/)[A-Z0-9_/]*)'", re.I)
DPC_RULES = ("R028", "R029", "R030")
PROBES = ("top", "skip", "count", "nomatch", "ghost")

PERSON_TESTS = (
    "A create or update that SAP answers with a warning: the app shows it once (sap-message "
    "header -> MessageManager), and the save still happens.",
    "An E message on one input field: the app marks THAT field (RETURN carries PARAMETER/FIELD, "
    "or the message container's target).",
    "A user without the authorisation: a clear 403 message, never an empty list that looks like "
    "'no data'.",
    "Two users change the same record: the second gets a 412 (ETag/version), not a silent "
    "overwrite.",
    "$batch changeset with one failing operation: nothing of the changeset is saved (one LUW).",
    "The same create sent twice (a retry after a timeout): no second document.",
    "Leading zeros, empty dates and time zones survive a read-change-save round trip.",
    "A deep create (header + items) only where they must be saved together; otherwise two "
    "entity sets and $expand for reading.",
)


# --------------------------------------------------------------- files ----
def folder(cwd: Path, service: str) -> Path:
    return cwd / SCRATCH / service.replace("/", "#")


def rel(cwd: Path, p: Path) -> str:
    return p.relative_to(cwd).as_posix()


def adt_call() -> str:
    here = Path(__file__).resolve().parents[2] / "sap-adt" / "scripts" / "adt_call.py"
    return f'py "{here}"' if here.is_file() else "py <ADT>/adt_call.py"


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def rows(answer) -> list[dict]:
    if not isinstance(answer, dict):
        return []
    cols = [str(c).upper().split("~")[-1] for c in answer.get("columns", [])]
    return [dict(zip(cols, r)) for r in answer.get("rows", []) if isinstance(r, list)]


def sqlq(names) -> str:
    return ", ".join("'" + str(n).replace("'", "") + "'" for n in names)


class Fetch:
    """The commands still to run; each writes its arguments file once."""

    def __init__(self, cwd: Path, d: Path):
        self.cwd, self.d, self.lines = cwd, d, []

    def need(self, stem: str, tool: str, args: dict, text: bool = False) -> None:
        out = self.d / (f"{stem}.abap" if text else f"{stem}.json")
        if out.is_file():
            return
        self.d.mkdir(parents=True, exist_ok=True)
        af = self.d / f"{stem}.args.json"
        af.write_text(json.dumps(args, indent=1), encoding="utf-8")
        self.lines.append(f"  {adt_call()} --out {rel(self.cwd, out)} {tool} @{rel(self.cwd, af)}")


# ------------------------------------------------------------ metadata ----
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attr(el, name: str) -> str | None:
    for k, v in el.attrib.items():
        if _local(k) == name:
            return v
    return None


def parse_metadata(xml_text: str) -> dict:
    """{types: {name: {keys, props: {name: {type, maxlen, filterable}}}}, sets: [...]}"""
    root = ET.fromstring(xml_text)
    types, sets = {}, []
    for el in root.iter():
        tag = _local(el.tag)
        if tag == "EntityType":
            keys = [_attr(p, "Name") for k in el if _local(k.tag) == "Key" for p in k]
            props = {}
            for p in el:
                if _local(p.tag) == "Property":
                    ml = _attr(p, "MaxLength")
                    props[_attr(p, "Name")] = {
                        "type": _attr(p, "Type") or "",
                        "maxlen": int(ml) if ml and ml.isdigit() else None,
                        "filterable": (_attr(p, "filterable") or "true") != "false"}
            types[_attr(el, "Name")] = {"keys": keys, "props": props}
        elif tag == "EntitySet":
            sets.append({"name": _attr(el, "Name"),
                         "type": (_attr(el, "EntityType") or "").rsplit(".", 1)[-1],
                         "addressable": (_attr(el, "addressable") or "true") != "false",
                         "pageable": (_attr(el, "pageable") or "true") != "false",
                         "countable": (_attr(el, "countable") or "true") != "false"})
    return {"types": types, "sets": sets}


def nomatch_filter(etype: dict) -> str | None:
    """A filter on a filterable string property with a value no row has, or None."""
    props = etype.get("props", {})
    order = [n for n in props if n not in etype.get("keys", [])] + list(etype.get("keys", []))
    for n in order:
        p = props[n]
        if p["type"] == "Edm.String" and p["filterable"]:
            val = NO_MATCH[:p["maxlen"]] if p["maxlen"] else NO_MATCH
            return f"{n} eq '{val}'"
    return None


def probe_paths(base: str, es: dict, etype: dict) -> dict[str, str]:
    """The GETs for one set. $top=2 always (a probe never reads a whole table); $skip and the
    counts only where the set does not declare them off (sap:pageable / sap:countable)."""
    q = lambda s: urlquote(s, safe="$=&'(),")   # noqa: E731
    root = f"{base}/{es['name']}"
    out = {"top": f"{root}?$top=2" + ("&$inlinecount=allpages" if es["countable"] else ""),
           "ghost": f"{root}?$top=1&$filter=" + q(f"{GHOST} eq 'x'")}
    if es["pageable"]:
        out["skip"] = f"{root}?$top=1&$skip=1"
    if es["countable"]:
        out["count"] = f"{root}/$count"
    f = nomatch_filter(etype)
    if f:
        out["nomatch"] = f"{root}?$top=5&$filter=" + q(f)
    return out


# ---------------------------------------------------------- the rounds ----
def plan(cwd: Path, service: str, base: str, d: Path) -> tuple[Fetch, dict]:
    """Everything needed, in rounds; what is present is read into `got`. The service and its
    DPC_EXT are two branches: a service that does not answer still has its code checked."""
    f, got = Fetch(cwd, d), {}
    f.need("meta", "adt_odata", {"path": f"{base}/$metadata", "accept": "application/xml"})
    f.need("srh", "adt_sql", {
        "query": "SELECT technical_name, version, external_name, class_name FROM /iwbep/i_mgw_srh "
                 f"WHERE technical_name = '{service}' OR external_name = '{service}'",
        "max_rows": 20})
    meta, srh = read_json(d / "meta.json"), read_json(d / "srh.json")
    if meta is not None:
        got["meta_answer"] = meta
        if meta.get("ok") and meta.get("http_ok"):
            try:
                got["meta"] = parse_metadata(meta.get("body") or "")
            except ET.ParseError as exc:
                got["meta_error"] = str(exc)
    if "meta" in got:
        # sap:addressable="false" is SEGW's default for a set first meant for navigation;
        # Gateway still answers a direct GET (measured NS4 2026-12-18): every set is probed.
        sets = list(got["meta"]["sets"])
        got["sets"], got["skipped_sets"] = sets[:MAX_SETS], sets[MAX_SETS:]
        for es in got["sets"]:
            etype = got["meta"]["types"].get(es["type"], {})
            for kind, path in probe_paths(base, es, etype).items():
                f.need(f"set_{es['name']}_{kind}", "adt_odata", {"path": path})
    if srh is None:
        return f, got
    got["srh"] = rows(srh)
    classes = sorted({r.get("CLASS_NAME") for r in got["srh"] if r.get("CLASS_NAME")})
    got["dpc"] = classes[0] if classes else None
    if not got["dpc"]:
        return f, got
    f.need("dpc_main", "adt_get_source", {"name": got["dpc"], "object_type": "class"}, text=True)
    f.need("dpc_local", "adt_get_source", {"name": got["dpc"], "object_type": "class",
                                           "include": "all"}, text=True)
    if not (d / "dpc_main.abap").is_file():
        return f, got
    src = "\n".join(filter(None, (read_text(d / "dpc_main.abap"), read_text(d / "dpc_local.abap"))))
    got["dpc_source"] = src
    got["calls"] = fm_calls(src)
    fms = sorted(got["calls"])
    if fms:
        f.need("fm_params", "adt_sql", {
            "query": "SELECT funcname, parameter, paramtype, structure, optional FROM fupararef "
                     f"WHERE funcname IN ({sqlq(fms)}) AND r3state = 'A'", "max_rows": 2000})
        f.need("fm_tabtypes", "adt_sql", {
            "query": "SELECT typename, rowtype FROM dd40l WHERE as4local = 'A' AND typename IN "
                     f"( SELECT structure FROM fupararef WHERE funcname IN ({sqlq(fms)}) )",
            "max_rows": 2000})
    return f, got


def fm_calls(source: str) -> dict[str, set[str]]:
    """customer function module -> the DPC_EXT methods that call it."""
    stmts = abap_rules.statements(source)
    method, out = "", {}
    for s in stmts:
        if s.word == "METHOD":
            method = s.bare.split()[1].lower() if len(s.bare.split()) > 1 else ""
        m = CUSTOMER_FM.search(s.code)
        if m:
            out.setdefault(m.group(1).upper(), set()).add(method)
    return out


# ------------------------------------------------------------- findings ----
def v2_rows(answer: dict) -> tuple[list, str | None] | None:
    try:
        d = json.loads(answer.get("body") or "")["d"]
    except (ValueError, KeyError, TypeError):
        return None
    res = d.get("results", d) if isinstance(d, dict) else d
    return (res if isinstance(res, list) else [res]), (d.get("__count") if isinstance(d, dict) else None)


def row_key(r: dict) -> str:
    meta = r.get("__metadata") if isinstance(r, dict) else None
    return (meta or {}).get("uri") or json.dumps(r, sort_keys=True, default=str)


def error_text(answer: dict) -> str:
    try:
        e = json.loads(answer.get("body") or "")["error"]["message"]
        return (e.get("value") if isinstance(e, dict) else str(e)) or ""
    except (ValueError, KeyError, TypeError):
        body = answer.get("body") or ""
        m = re.search(r"<message[^>]*>([^<]+)</message>", body)
        return m.group(1) if m else ""


def check_set(d: Path, es: dict) -> list[tuple[str, str]]:
    """(severity, text) for one entity set from its probe answers."""
    out, name = [], es["name"]
    a = {k: read_json(d / f"set_{name}_{k}.json") for k in PROBES}
    top = a["top"]
    if not top:
        return [("note", f"{name}: no answer to the list read")]
    if not top.get("ok"):
        return [("note", f"{name}: not read ({top.get('error') or top.get('message')})")]
    st = top.get("status", 0)
    if st == 501 or (st >= 400 and "not implemented" in error_text(top).lower()):
        return [("note", f"{name}: no list read (GET_ENTITYSET not implemented); read by key or "
                         "navigation only")]
    if st == 403:
        return [("note", f"{name}: 403, the checking user may not read it")]
    if st >= 500:
        return [("major", f"{name}: the list read answers {st}: {error_text(top)[:160]}")]
    if st >= 400:
        return [("note", f"{name}: the list read answers {st} ({error_text(top)[:120]}); a set that "
                         "needs a filter must say which, in the message")]
    if not es["pageable"]:
        out.append(("note", f"{name}: declares sap:pageable=\"false\": a list on it reads every row "
                            "at once. A report's main table pages ($top/$skip, count first)"))
    got = v2_rows(top)
    if got is None:
        return [("note", f"{name}: the answer is not OData V2 JSON; paging not checked")]
    first, count = got
    if es["pageable"] and len(first) > 2:
        out.append(("major", f"{name}: $top=2 returned {len(first)} rows: the DPC_EXT ignores $top "
                             "(io_tech_request_context->get_top( ), or the RFC's IV_TOP)"))
    skip = a["skip"]
    if es["pageable"] and skip and skip.get("ok") and skip.get("http_ok") and len(first) == 2:
        sr = v2_rows(skip)
        if sr and sr[0]:
            if row_key(sr[0][0]) == row_key(first[0]):
                out.append(("major", f"{name}: $skip=1 starts with the same row as $skip=0: the "
                                     "DPC_EXT ignores $skip"))
            elif row_key(sr[0][0]) != row_key(first[1]):
                out.append(("major", f"{name}: page 2 does not continue page 1: no stable sort "
                                     "before $skip/$top (rows repeat or go missing while scrolling)"))
    if es["countable"]:
        if count is None:
            out.append(("major", f"{name}: $inlinecount=allpages gives no __count: the list shows "
                                 "no total and growing stops (set es_response_context-inlinecount, "
                                 "count BEFORE $skip/$top)"))
        else:
            try:
                n = int(count)
            except ValueError:
                n = -1
            if n < len(first):
                out.append(("major", f"{name}: __count {count} is smaller than the {len(first)} rows "
                                     "returned: the count is taken after paging"))
            c = a["count"]
            if c and c.get("ok") and c.get("http_ok"):
                body = (c.get("body") or "").strip()
                if body.isdigit() and n >= 0 and int(body) != n:
                    out.append(("major", f"{name}: /$count says {body}, __count says {n}"))
            elif c and c.get("ok") and c.get("status", 0) >= 500:
                out.append(("major", f"{name}: /$count answers {c.get('status')}"))
    nm = a["nomatch"]
    if nm and nm.get("ok"):
        if nm.get("http_ok"):
            nr = v2_rows(nm)
            if nr and nr[0]:
                out.append(("major", f"{name}: a filter no row can match returned {len(nr[0])} "
                                     "row(s): the DPC_EXT ignores $filter (map it to the RFC's "
                                     "range in SEGW, or read get_filter( )->get_filter_select_options( ))"))
        elif nm.get("status", 0) >= 500:
            out.append(("major", f"{name}: a valid filter answers {nm.get('status')}: "
                                 f"{error_text(nm)[:160]}"))
    elif not nm:
        out.append(("note", f"{name}: no filterable string property, $filter not checked"))
    gh = a["ghost"]
    if gh and gh.get("ok"):
        if gh.get("status", 0) >= 500:
            out.append(("major", f"{name}: a filter on an unknown property answers "
                                 f"{gh.get('status')}, not a 4xx"))
        elif gh.get("status", 0) >= 400 and not error_text(gh):
            out.append(("major", f"{name}: the error answer carries no message text"))
    return out


def check_fms(calls: dict, params: list[dict], tabtypes: set[str]) -> list[tuple[str, str]]:
    out = []
    by_fm: dict[str, list[dict]] = {}
    for p in params:
        by_fm.setdefault(str(p.get("FUNCNAME") or "").upper(), []).append(p)
    for fm in sorted(calls):
        methods = sorted(calls[fm])
        where = ", ".join(methods) or "the DPC_EXT"
        ps = by_fm.get(fm)
        if not ps:
            out.append(("note", f"{fm}: no interface found (not active, or not a function module)"))
            continue

        def struct(p):
            return str(p.get("STRUCTURE") or "").upper()

        def is_return(p):
            return struct(p) in RETURN_TYPES or "RETURN" in str(p.get("PARAMETER") or "").upper()

        def is_table(p):
            return p.get("PARAMTYPE") == "T" or struct(p) in tabtypes

        rets = [p for p in ps if p.get("PARAMTYPE") in ("E", "T", "C") and is_return(p)]
        if not rets:
            out.append(("major", f"{fm} (called in {where}): no return table. Add EXPORTING "
                                 "ET_RETURN TYPE BAPIRET2_T; adding an exporting parameter does "
                                 "not break existing callers"))
        results = [p for p in ps if p.get("PARAMTYPE") in ("E", "T") and is_table(p) and not is_return(p)]
        if len(results) > 1 and any(m.endswith("_get_entityset") for m in methods):
            names = ", ".join(str(p.get("PARAMETER")).upper() for p in results)
            out.append(("major", f"{fm} (called in {where}): {len(results)} result tables "
                                 f"({names}) behind one list read. One list is one table (+ a "
                                 "total count); an independent table is its own entity set, "
                                 "header+items is navigation with $expand. Keep it only with a "
                                 "written, measured reason"))
        flat = [m for m in methods if m.endswith(("_create_entity", "_update_entity"))]
        inputs = [p for p in ps if p.get("PARAMTYPE") in ("I", "C", "T") and is_table(p) and not is_return(p)]
        if flat and inputs:
            names = ", ".join(str(p.get("PARAMETER")).upper() for p in inputs)
            out.append(("major", f"{fm} (called in {', '.join(flat)}): a single record goes in as a "
                                 f"table ({names}). A flat create/update takes IS_INPUT (a "
                                 "structure); a table input forces a deep create the screen does "
                                 "not need"))
    return out


def check_dpc_source(src: str) -> list[tuple[str, str]]:
    """One finding per rule, with every line it fired on."""
    hits: dict[tuple[str, str], list[int]] = {}
    for rule, _sev, s, detail in abap_rules.check_text(src):
        if rule in DPC_RULES:
            hits.setdefault((rule, detail), []).append(s.first)
    return [("major", f"{rule} {abap_rules.RULES[rule][1]}: {detail} "
                      f"(line{'s' if len(ls) > 1 else ''} {', '.join(map(str, ls))}). "
                      f"Fix: {abap_rules.RULES[rule][2]}")
            for (rule, detail), ls in sorted(hits.items())]


# --------------------------------------------------------------- report ----
def report(service: str, base: str, got: dict, d: Path) -> tuple[list, list]:
    findings: list[tuple[str, str, str]] = []      # (area, severity, text)
    notes: list[str] = []
    meta = got.get("meta_answer") or {}
    if "meta" not in got:
        st = meta.get("status")
        why = got.get("meta_error") or meta.get("message") or f"HTTP {st}"
        hint = {404: " -- not activated on this system (/IWFND/MAINT_SERVICE), or another "
                     "path: pass --path",
                403: " -- the checking user lacks S_SERVICE for it"}.get(st, "")
        findings.append(("service", "blocker", f"{base}/$metadata does not answer: {why}{hint}"))
    if not got.get("dpc"):
        notes.append(f"{service} is not in /IWBEP/I_MGW_SRH: the DPC_EXT and its RFCs were not "
                     "checked (a hub system, or a different technical name: pass --service)")
    for es in got.get("sets", []):
        for sev, text in check_set(d, es):
            (findings.append(("service", sev, text)) if sev != "note" else notes.append(text))
    for es in got.get("skipped_sets", []):
        notes.append(f"{es['name']}: not probed (more than {MAX_SETS} entity sets)")
    if got.get("dpc_source") is not None:
        for sev, text in check_dpc_source(got["dpc_source"]):
            findings.append(("dpc_ext", sev, text))
    calls = got.get("calls") or {}
    if calls:
        params = rows(read_json(d / "fm_params.json"))
        tabtypes = {str(r.get("TYPENAME") or "").upper() for r in rows(read_json(d / "fm_tabtypes.json"))}
        for sev, text in check_fms(calls, params, tabtypes):
            (findings.append(("rfc", sev, text)) if sev != "note" else notes.append(text))
    elif got.get("dpc_source") is not None:
        notes.append("the DPC_EXT calls no customer function module: the RFC checks did not apply")
    return findings, notes


def render(service: str, base: str, got: dict, findings, notes) -> str:
    fail = [f for f in findings if f[1] in ("blocker", "major")]
    lines = [f"# Fiori RFC contract: {service}", "",
             f"Service path: `{base}`  ",
             f"DPC_EXT: `{got.get('dpc') or '-'}`  ",
             f"Entity sets probed: {len(got.get('sets', []))}  ",
             f"Verdict: **{'FAIL' if fail else 'PASS'}** ({len(fail)} finding(s) to fix)", ""]
    for area, title in (("service", "The running service"), ("rfc", "The function modules"),
                        ("dpc_ext", "The DPC_EXT source")):
        part = [f for f in findings if f[0] == area]
        if part:
            lines += [f"## {title}", ""] + [f"- {sev.upper()}: {text}" for _a, sev, text in part] + [""]
    if notes:
        lines += ["## Not checked", ""] + [f"- {n}" for n in notes] + [""]
    lines += ["## Tests only a person in the app can run", "",
              "The kit sends no write request and cannot see the screen. Run these in the app "
              "before handing over; they are not counted as passed.", ""]
    lines += [f"- [ ] {t}" for t in PERSON_TESTS]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--service", required=True, help="technical or external service name")
    ap.add_argument("--path", default="", help="service root if not /sap/opu/odata/sap/<service>")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    service = a.service.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_/]{1,40}", service):
        print("usage: --service takes a service name like ZX_SRV")
        return 2
    base = (a.path or f"/sap/opu/odata/sap/{service}").rstrip("/")
    if base.startswith("/sap/opu/odata4/"):
        print("NOT CHECKED  an OData V4 service: this check reads V2 (SEGW) services only.")
        return 2
    cwd = Path(a.cwd).resolve()
    d = folder(cwd, service)
    f, got = plan(cwd, service, base, d)
    if f.lines:
        print(f"Fetch {len(f.lines)} answer(s), then run this command again:")
        print("\n".join(f.lines))
        return 4
    findings, notes = report(service, base, got, d)
    text = render(service, base, got, findings, notes)
    (d / "REPORT.md").write_text(text, encoding="utf-8")
    if a.json:
        print(json.dumps({"service": service, "findings": [
            {"area": x, "severity": s, "text": t} for x, s, t in findings], "notes": notes},
            indent=1))
    else:
        print(text.encode("ascii", "replace").decode("ascii"))
        print(f"Report: {rel(cwd, d / 'REPORT.md')}")
    return 1 if any(s in ("blocker", "major") for _x, s, _t in findings) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
