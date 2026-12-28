#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""table_rows.py - REAL rows of a Z/Y customizing table: checked, written, put on the request.

This is the way to fill a maintenance table; its SM30 screen is not typed into. (On 2026-12-26 rows
typed into SM30 landed in the wrong cells, were saved by a run meant as a try, and stood on no
request.) seed_table.py is for test rows only: it checks and records nothing.

    py table_rows.py read   --cwd . --table ZMM_T_TYPE [--field CODE=01]
    py table_rows.py write  --cwd . --table ZMM_T_TYPE --rows work/rows.json --transport <W request>
    py table_rows.py write  ... --yes          # after the person said yes to the list it showed
    py table_rows.py delete --cwd . --table ZMM_T_TYPE --rows work/keys.json --transport <W request> [--yes]
    py table_rows.py undo   --cwd . --backup tmp/backups/<file> [--yes]

--rows: a JSON list of {"FIELD": "value"} objects in the internal format, every key field given, the
client field never. Or --row "FIELD=value" pairs separated by ";" (repeatable) when no value holds one.
A row whose key exists is changed (only the fields given), a new one is added, an equal one is left.

Without --yes every row is checked in SAP and nothing is written: check tables as SM30 makes them,
value lengths, the client's setting (SCC4), the request. The code table comes before its text table:
a text row is refused while its code is not there.

The request: a customizing request (type W), the person's own word, never created here. The key goes
on their task under it and is read back from E071K before the commit. Without --transport the rows
stay in this client only, and the output says so. A request that would not get the rows (delivery
class A, a client closed for transport, an old function module) stops the run before anything is written.

Through ZND_FM_CUST_DATA (bootstrap/, installed once per system into $TMP).
DEV only: the sap-adt engine's write gate is asked first.
Exit: 0 ok, 1 failed, 2 nothing written (--yes missing), 3 refused by the write gate.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# cust_data.py, hr_rfc.py and the function module's source are byte-equal copies of hr-config's: that
# skill ships to the project team only, this one to every team (scripts/test_table_rows.py compares them)
import cust_data  # noqa: E402  (one writer for the kit, not a second one)
import hr_rfc  # noqa: E402

NOT_ON_REQUEST = (
    "[FAIL] {0} would not get these rows, so nothing was written. One of: the table has delivery class A "
    "(application data, never recorded: a maintenance table is class C), this client allows no transport "
    "(SCC4), or ZND_FM_CUST_DATA on this system is older than 2026-12-26 (install it again with "
    "bootstrap_fm.py --force).")
LOCAL_ONLY = ("these rows are on NO request: they stay in this client. If they must reach QA, ask for a "
              "customizing request (type W) and pass --transport (delivery class A rows never travel).")


def load_rows(a: argparse.Namespace) -> list[dict]:
    rows: list[dict] = []
    if a.rows:
        try:
            data = json.loads(Path(a.rows).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"[FAIL] --rows {a.rows}: {exc}")
        if not isinstance(data, list) or not all(isinstance(r, dict) and r for r in data):
            raise SystemExit('[FAIL] --rows holds a JSON list of {"FIELD": "value"} objects')
        rows += data
    for text in a.row or []:
        rows.append(cust_data.parse_fields([x for x in text.split(";") if x.strip()]))
    if not rows:
        raise SystemExit("[FAIL] no rows: give --rows <file.json> or --row \"FIELD=value;FIELD=value\"")
    out = []
    for n, row in enumerate(rows, 1):
        clean = {}
        for k, v in row.items():
            name = str(k).strip().upper()
            if not cust_data.FIELD_RE.match(name):
                raise SystemExit(f"[FAIL] row {n}: not a field name: {k}")
            if isinstance(v, (dict, list, bool)):
                raise SystemExit(f"[FAIL] row {n}: {name} needs a text or a number")
            text = "" if v is None else str(v)
            if re.search(r"[\r\n\t]", text):
                raise SystemExit(f"[FAIL] row {n}: {name} holds a line break or a tab")
            clean[name] = text
        out.append(clean)
    return out


def dev_only(cwd: str) -> str:
    """'' on a DEV system, else the engine's [REFUSED] line. A check writes nothing (IV_TEST), so it
    keeps the DEV rule but does not ask the person in AXET Studio; the write does, once per run."""
    module = hr_rfc.soap_rfc()
    scripts = module._engine_scripts()
    if scripts is not None and str(scripts) not in sys.path:
        sys.path.append(str(scripts))
    try:
        import guardrails
        guardrails.require_writable(what="table rows", conn_dir=Path(cwd))
    except ImportError:
        return module.write_refusal(cwd, "table rows") or ""
    except guardrails.GuardrailViolation as gv:
        return f"[REFUSED] {gv} Nothing was sent to SAP.".encode("ascii", "replace").decode("ascii")
    return ""


def check_call(cwd: str, params: dict) -> dict:
    """The function module in check mode, and only so (patched by the tests)."""
    assert params.get("IV_TEST") == "X"
    return hr_rfc.call(cwd, cust_data.FM, params, False)


def ask(a: argparse.Namespace, action: str, row: dict) -> tuple[bool, str, str, dict]:
    """One checked row, nothing written: (ok, code, words, the parsed lines)."""
    ok, raw, lines, rolled = hr_rfc.answer_raw(check_call(a.cwd, {
        "IV_ACTION": action, "IV_TABLE": a.table, "IV_FIELDS": cust_data.fields_text(row),
        "IV_TRANSPORT": a.transport, "IV_TEST": "X"}))
    text = hr_rfc.render(raw, cust_data.MESSAGES, rolled)
    if not ok:
        hr_rfc.missing_hint(a.cwd, cust_data.FM, text, cust_data.SOURCE, cust_data.DESCRIPTION)
    return ok, hr_rfc.code_of(raw), text, {**hr_rfc.parse_table(lines), "recorded": raw.split("|")[-1].strip() == "X"}


def plan(a: argparse.Namespace, rows: list[dict]) -> tuple[int, list[tuple[str, dict]]]:
    """Every row checked. (exit code when it must stop, else -1; the rows to write with their action)."""
    todo: list[tuple[str, dict]] = []
    seen: dict[tuple, int] = {}
    bad = equal = 0
    recorded = True
    for n, row in enumerate(rows, 1):
        action = "DEL" if a.cmd == "delete" else "INS"
        ok, code, text, t = ask(a, action, row)
        if not ok and code == "E_EXISTS":
            action = "UPD"
            ok, code, text, t = ask(a, action, row)
        if not ok:
            bad += 1
            print(f"[{n}] STOP  {text}")
            if not code.startswith("E_") or code in ("E_NOTABLE", "E_TABCLASS", "E_DELIVCLASS", "E_NOREQ", "E_REQ",
                                                     "E_REQTYPE", "E_PRODCLIENT", "E_CLIENTLOCKED", "E_XCLIENTLOCKED"):
                break                       # the same answer for every row
            continue
        key = tuple(row.get(k, "") for k in t["key"])
        if key in seen:
            bad += 1
            print(f"[{n}] STOP  the same key as row {seen[key]}")
            continue
        seen[key] = n
        old, new = t["old"] or {}, t["new"] or {}
        if action == "UPD" and all(old.get(k) == new.get(k) for k in row):
            equal += 1
            print(f"[{n}] same    " + shown(new))
            continue
        recorded = recorded and t["recorded"]
        print(f"[{n}] " + {"INS": "add     ", "UPD": "change  ", "DEL": "delete  "}[action]
              + (changed(old, new) if action == "UPD" else shown(old if action == "DEL" else new)))
        todo.append((action, row))
    if bad:
        print(f"[FAIL] {bad} row(s) stopped, nothing was written.")
        return 1, []
    if a.transport and todo and not recorded:
        print(NOT_ON_REQUEST.format(a.transport))
        return 1, []
    if not todo:
        print(f"[OK] nothing to write: {equal} row(s) are already so.")
        return 0, []
    return -1, todo


def shown(row: dict) -> str:
    return "  ".join(f"{k}={v}" for k, v in row.items() if v.strip())


def changed(old: dict, new: dict) -> str:
    diff = [f"{k}: {old.get(k, '').strip() or '(empty)'} -> {v.strip() or '(empty)'}"
            for k, v in new.items() if old.get(k) != v]
    return "  ".join([*(f"{k}={v}" for k, v in list(new.items())[:1]), *diff])


def cmd_write(a: argparse.Namespace) -> int:
    if a.transport and not cust_data.TRKORR_RE.match(a.transport):
        raise SystemExit(f"[FAIL] not a request number: {a.transport}")
    rows = load_rows(a)
    refused = dev_only(a.cwd)
    if not refused and a.yes:               # asked once, before anything is sent, with the table named
        refused = hr_rfc.soap_rfc().write_refusal(a.cwd, f"{a.cmd} {len(rows)} row(s) of table {a.table}"
                                                  + (f" on {a.transport}" if a.transport else ", on no request"))
    if refused:
        print(refused)
        return 3
    code, todo = plan(a, rows)
    if code >= 0:
        return code
    where = f"on the person's task under request {a.transport} (opened when missing)" if a.transport else LOCAL_ONLY
    if not a.yes:
        print(f"[PLAN] {len(todo)} row(s) of {a.table}, {where}\n"
              "       Nothing was written. Show this list, and add --yes after the person's yes.")
        return 2
    done, task = 0, ""
    for action, row in todo:
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            rc = cust_data.write(a.cwd, a.table, action, row, a.transport, True)
        text = log.getvalue()
        if rc != 0:
            print(text.rstrip())
            print(f"[FAIL] stopped at row {done + 1} of {len(todo)}: {done} written before it, "
                  f"{len(todo) - done - 1} not tried. The rows written stay; undo takes them back one by one.")
            return rc
        done += 1
        m = re.search(r"on task (\S+) of request (\S+)", text)
        task = f"task {m.group(1)} of request {m.group(2)}" if m else task
    if a.transport and not task:
        print(f"[FAIL] {done} row(s) written and read back, but SAP named no task: check {a.transport} in SE09.")
        return 1
    print(f"[OK] {done} row(s) of {a.table} written and read back, " + (f"on {task}." if task else LOCAL_ONLY))
    print("[INFO] a backup per row for undo: tmp/backups/")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def z_table(text: str) -> str:
        name = text.strip().upper()
        if not re.match(r"^[ZY][A-Z0-9_]{0,29}$", name):
            raise argparse.ArgumentTypeError(f"{text}: only a Z/Y table (SAP's own customizing is the consultant's, hr-config)")
        return name

    r = sub.add_parser("read", help="the rows as they are")
    r.add_argument("--cwd", default=".")
    r.add_argument("--table", required=True, type=z_table)
    r.add_argument("--field", action="append", default=[])
    r.add_argument("--max", type=int, default=200)
    r.set_defaults(fn=cust_data.cmd_read)
    for name in ("write", "delete"):
        w = sub.add_parser(name, help=f"{name} rows; without --yes only checked")
        w.add_argument("--cwd", default=".")
        w.add_argument("--table", required=True, type=z_table)
        w.add_argument("--rows", default="", help="JSON list of objects")
        w.add_argument("--row", action="append", help='"FIELD=value;FIELD=value" (repeatable)')
        w.add_argument("--transport", default="", type=lambda x: x.strip().upper(), help="the person's customizing request (type W)")
        w.add_argument("--yes", action="store_true", help="write, after the person's yes")
        w.set_defaults(fn=cmd_write)
    u = sub.add_parser("undo", help="take one written row back from its backup")
    u.add_argument("--cwd", default=".")
    u.add_argument("--backup", required=True)
    u.add_argument("--transport", default="")
    u.add_argument("--yes", action="store_true")
    u.set_defaults(fn=cust_data.cmd_restore)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
