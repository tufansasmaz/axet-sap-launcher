#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hr_errors.py - explain an HR error and propose what to do: recognise it from the known-errors
catalog (references/ERRORS.json), read the system to tell its causes apart, and print the cause
that holds with numbered proposals (customizing, data, development, question). Reads only; a
proposal that changes something is carried out by hr-config / hr-test-data after a yes.

    py hr_errors.py explain --cwd . --message "RP 136" [--vars TR]
    py hr_errors.py explain --cwd . --text "No entry in table T549S for key 47 00 01 2026 01 01"
    py hr_errors.py explain --cwd . --log tmp/backups/PAYSIM_00000079_<ts>.txt
    py hr_errors.py list                                   # the errors the catalog knows

An error the catalog does not know is printed with SAP's own message and long text and appended
to <project>/work/hr/unknown_errors.jsonl: the list a person turns into new catalog entries.
The code decides which cause holds (from the checks); the model only explains the result.

Exit: 0 explained, 1 not in the catalog (logged), 2 could not read, 3 usage.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hr_rfc  # noqa: E402

CATALOG = json.loads((HERE.parent / "references" / "ERRORS.json").read_text(encoding="utf-8"))["errors"]
UNKNOWN_LOG = Path("work") / "hr" / "unknown_errors.jsonl"
MSG_ID = re.compile(r"^(?:[EWIASX]\s+)?([A-Z0-9_/]+?)[\s/:-]*(\d{3})$")
LOG_LINE = re.compile(r"No entry in table|No rule in key|has a formal error|not allowed for this country|"
                      r"Schema attributes not found|STOP:|not permitted|could not be mapped|is missing in|"
                      r"Selected personnel numbers\s+0$|"
                      r"^(Error entry|Note) no\. \d+ ")   # a time evaluation's error table entry (RPTIME00)
# A time evaluation entry ends with the hours it is about ("Note no. 44 Core time violation 1,7500"):
# one explanation per kind of entry, not one per value.
TIME_ENTRY = re.compile(r"^((?:Error entry|Note) no\. \d+ .*?)\s+[\d.,]+-?$")
EMPTY_TABLE = re.compile(r"^No entry in table(\s+[\d. -]+)?$")
WHEN = re.compile(r"^\s*(\w+)\s*(==|>)\s*0\s*$")
SHOWN_ROWS = 5


class Unreadable(Exception):
    pass


def lit(v: str) -> str:
    return "'" + str(v).replace("'", "''") + "'"


def q(cwd: str, query: str) -> list[dict]:
    res = hr_rfc.sql(cwd, query)
    if not res["ok"]:
        raise Unreadable(res["message"])
    return res["rows"]


def msg_id(raw: str) -> str | None:
    m = MSG_ID.match(raw.strip().upper())
    return (m.group(1) + m.group(2)) if m else None


def fill_vars(text: str, values: list[str]) -> str:
    """SAP's & placeholders: &1..&4 by number, a bare & in order."""
    for i, v in enumerate(values, 1):
        text = text.replace(f"&{i}", v)
    for v in values:
        text = text.replace("&", v, 1)
    return text


def message_texts(cwd: str, mid: str) -> tuple[str, list[str]]:
    """(short text, long text lines) of a message class+number, English first."""
    m = re.match(r"^(.+?)(\d{3})$", mid)
    cls, num = m.group(1), m.group(2)
    short = ""
    for lang in ("E", "T"):
        rows = q(cwd, f"SELECT text FROM t100 WHERE sprsl = {lit(lang)} AND arbgb = {lit(cls)} AND msgnr = {lit(num)}")
        if rows:
            short = rows[0]["TEXT"]
            break
    long_lines: list[str] = []
    for lang in ("E", "T"):
        rows = q(cwd, f"SELECT dokversion, line, doktext FROM doktl WHERE id = 'NA' AND object = {lit(cls + num)} "
                      f"AND langu = {lit(lang)}")
        if rows:
            last = max(r["DOKVERSION"] for r in rows)
            long_lines = [readable(r["DOKTEXT"]) for r in sorted(rows, key=lambda r: r["LINE"])
                          if r["DOKVERSION"] == last]
            break
    return short, long_lines


DOC_MARKS = {"&CAUSE&": "Cause:", "&SYSTEM_RESPONSE&": "System response:", "&WHAT_TO_DO&": "What to do:",
             "&SYS_ADMIN&": "System administration:", "&ERROR_ANALYSIS&": "Error analysis:"}


def readable(line: str) -> str:
    """SAP's long-text markup in words: section marks, &V1& -> &1."""
    for mark, word in DOC_MARKS.items():
        line = line.replace(mark, word)
    return re.sub(r"&V(\d)&", r"&\1", line)


def match(entry: dict, text: str, mid: str | None) -> dict | None:
    """The values an entry reads from the text, or None when the entry is not this error."""
    by_id = bool(mid) and mid in entry.get("msg", [])
    for pat in entry.get("text", []):
        m = re.search(pat, text or "")
        if m:
            vals = {k: v for k, v in m.groupdict().items() if v is not None}
            for name, sub in (entry.get("parse") or {}).items():
                sm = re.fullmatch(sub, vals.get(name, ""))
                if sm:
                    vals.update(sm.groupdict())
            return vals
    return {} if by_id else None


def placeholders(s: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", s))


def run_checks(cwd: str, entry: dict, vals: dict) -> dict[str, dict]:
    out = {}
    for chk in entry.get("checks", []):
        need = placeholders(chk["sql"]) - set(vals)
        if need:
            out[chk["id"]] = {"run": False, "missing": sorted(need), "rows": []}
            continue
        query = re.sub(r"\{(\w+)\}", lambda m: lit(vals[m.group(1)]), chk["sql"])
        out[chk["id"]] = {"run": True, "rows": q(cwd, query), "sql": query}
    return out


def holds(when: str, checks: dict[str, dict]) -> bool | None:
    """True / False, or None when a check it needs did not run. `a == 0 and b > 0` joins two."""
    if when.strip() == "always":
        return True
    if " and " in when:
        parts = [holds(w, checks) for w in when.split(" and ")]
        return None if None in parts else all(parts)
    m = WHEN.match(when)
    if not m or m.group(1) not in checks:
        return None
    c = checks[m.group(1)]
    if not c["run"]:
        return None
    n = len(c["rows"])
    return n == 0 if m.group(2) == "==" else n > 0


def fill(s: str, vals: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: vals.get(m.group(1), m.group(0)), s)


def explain(cwd: str, text: str, mid: str | None) -> dict:
    """{entry, values, checks, causes: [{cause, fixes}], undecided} or {entry: None}."""
    for entry in CATALOG:
        vals = match(entry, text, mid)
        if vals is None:
            continue
        checks = run_checks(cwd, entry, vals)
        picked, undecided = [], []
        for cause in entry["causes"]:
            h = holds(cause["when"], checks)
            if h:
                picked.append(cause)
            elif h is None:
                undecided.append(cause)
        return {"entry": entry, "values": vals, "checks": checks,
                "causes": picked or undecided, "decided": bool(picked)}
    return {"entry": None}


def show(res: dict, text: str) -> None:
    e, vals = res["entry"], res["values"]
    print(f"[KNOWN] {e['id']}: {fill(e['means'], vals)}")
    print(f"        seen: {e['where']}")
    if text:
        print(f"        error: {text}")
    for cid, c in res["checks"].items():
        if not c["run"]:
            print(f"  check {cid}: not run, the error does not carry {', '.join(c['missing'])}")
            continue
        rows = c["rows"]
        print(f"  check {cid}: {len(rows)} row(s)" + (": " if rows else ""))
        for r in rows[:SHOWN_ROWS]:
            print("    " + "  ".join(f"{k}={v}" for k, v in r.items()))
        if len(rows) > SHOWN_ROWS:
            print(f"    ... {len(rows) - SHOWN_ROWS} more")
    if not res["decided"]:
        print("[UNDECIDED] a check could not run; every possible cause follows")
    n = 0
    for cause in res["causes"]:
        print(f"[CAUSE] {fill(cause['cause'], vals)}")
        for fx in cause["fixes"]:
            n += 1
            print(f"  {n}. ({fx['kind']}) {fill(fx['text'], vals)}")
            if fx.get("cmd"):
                print(f"     {fill(fx['cmd'], vals)}")


def log_unknown(cwd: str, record: dict) -> Path:
    path = Path(cwd) / UNKNOWN_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), **record}, ensure_ascii=False) + "\n")
    return path


def errors_in_log(path: Path) -> list[str]:
    lines, seen = [], set()
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = raw.strip(" |\t")
        s = re.sub(r"\s{2,}", " ", s)
        # A table printed empty reads "No entry in table" (with dates in a time log): not an error.
        if EMPTY_TABLE.match(s):
            continue
        s = TIME_ENTRY.sub(lambda m: m.group(1), s)
        if LOG_LINE.search(s) and s not in seen:
            seen.add(s)
            lines.append(s)
    return lines


def cmd_explain(a) -> int:
    inputs: list[tuple[str, str | None]] = []
    if a.message:
        mid = msg_id(a.message)
        if not mid:
            print(f"[FAIL] '{a.message}' is not a message id (class and number, e.g. RP 136)")
            return 3
        short, long_lines = message_texts(a.cwd, mid)
        inputs.append((fill_vars(short, a.vars or []) if short else "", mid))
    if a.text:
        inputs.append((a.text, msg_id(a.text)))
    if a.log:
        found = errors_in_log(Path(a.log) if Path(a.log).is_absolute() else Path(a.cwd) / a.log)
        if not found:
            print("[OK] no error line the catalog knows how to read was found in the log")
        inputs += [(t, None) for t in found]
    if not inputs:
        print("[FAIL] give --message, --text or --log")
        return 3
    unknown = 0
    for text, mid in inputs:
        res = explain(a.cwd, text, mid)
        if res["entry"]:
            show(res, text)
            print()
            continue
        unknown += 1
        short, long_lines = message_texts(a.cwd, mid) if mid else ("", [])
        print(f"[UNKNOWN] not in the kit's catalog: {text or mid}")
        if short:
            print(f"  SAP's text: {fill_vars(short, a.vars or [])}")
        for ln in long_lines[:20]:
            print(f"  | {ln}")
        path = log_unknown(a.cwd, {"message": mid or "", "text": text})
        print(f"  logged to {path} -- no proposal from the kit; the HR consultant decides, and the entry "
              f"can become a catalog case")
        print()
    return 1 if unknown else 0


def cmd_list(_a) -> int:
    for e in CATALOG:
        ids = ", ".join(e.get("msg") or []) or "text"
        print(f"{e['id']:<32} {ids:<34} {e['where']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Explain an HR error and propose what to do (reads only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("explain")
    ex.add_argument("--cwd", default=".")
    ex.add_argument("--message", help="message class and number, e.g. 'RP 136'")
    ex.add_argument("--vars", nargs="*", help="the message's variables (&1, &2, ...)")
    ex.add_argument("--text", help="the error text as the screen, job log or payroll log shows it")
    ex.add_argument("--log", help="a payroll simulation log (hr-test-data simulate): every error line in it")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    try:
        return {"explain": cmd_explain, "list": cmd_list}[a.cmd](a)
    except Unreadable as e:
        print(f"[FAIL] could not read: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
