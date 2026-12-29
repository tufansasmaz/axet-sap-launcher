#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cust_data.py - customizing and maintenance-table entries through ZND_FM_CUST_DATA, without SM30.

    # read (read-only): rows matching every given field
    py cust_data.py read --cwd . --table T512W --field MOLGA=47 --field LGART=/101

    # one row; without --yes every check runs (check tables as SM30 makes them, the client's
    # SCC4 setting, the request) and nothing is written
    py cust_data.py ins --cwd . --table T569V --transport NS4K900441 \
        --field ABKRS=TR --field VWSAZ=01 --field PABRJ=2025 --field PABRP=12 [--yes]
    py cust_data.py upd --cwd . --table ZKQKC21 --transport NS4K900441 --field CODE=HR01 --field TEXT=New [--yes]
    py cust_data.py del --cwd . --table ZKQKC21 --transport NS4K900441 --field CODE=HR01 [--yes]

    # undo one write from the backup it left
    py cust_data.py restore --cwd . --backup tmp/backups/CUST_T569V_ins_20261127_120000.txt \
        --transport NS4K900441 [--yes]

Every key field is given, a blank one as FIELD= ; the client field never. Tables: transparent,
delivery class C, E or G (A only for Z/Y); HR master and payroll data (PA*, PB*, PCL*, HRP*,
HRT*, HRPY*) go through hr-test-data instead; basis tables are refused. A write is put on the
consultant's TASK under the given customizing request (W; K too for a cross-client table), the
task created when missing, and the key proven from E071K before the commit. The request is
the consultant's: ask, never create one.

DEV only: the sap-adt engine's write gate is asked first (exit 3). The row before a write is
saved under tmp/backups/ and the row after is read back: [VERIFIED] or [MISMATCH].

Exit: 0 ok, 1 failed, 2 nothing written (check mode, or --yes missing), 3 refused by the write gate.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hr_rfc  # noqa: E402

FM = "ZND_FM_CUST_DATA"
SOURCE = Path(__file__).resolve().parent.parent / "bootstrap" / "ZND_FM_CUST_DATA.func.abap"
DESCRIPTION = "Customizing table entries for HR role (RFC)"
TABLE_RE = re.compile(r"^[A-Z/][A-Z0-9_/]{0,29}$")
FIELD_RE = re.compile(r"^[A-Z/][A-Z0-9_/]{0,29}$")
TRKORR_RE = re.compile(r"^[A-Z0-9]{3}K[0-9]{6}$")
UNDO = {"INS": "DEL", "DEL": "INS", "UPD": "UPD"}

MESSAGES = {
    "E_ACTION": "Unknown action {0} (READ, INS, UPD, DEL)",
    "E_NOTABLE": "Table {0} does not exist or has no fields",
    "E_TABCLASS": "{0} is not a transparent table ({1})",
    "E_DELIVCLASS": "{0} has delivery class {1}: only customizing (C, E, G) and Z/Y application tables",
    "E_HRDATA": "{0} is HR master, org or payroll data: use hr-test-data (infotype operations)",
    "E_BASIS": "{0} configures the system itself: not written by this role",
    "E_FIELD": "{0} has no field {1}",
    "E_PAIR": "Not FIELD=VALUE: {0}",
    "E_CLIENTFIELD": "{0} is the client field: it is always this client",
    "E_KEYMISSING": "Key field {0} is missing (give a blank one as {0}=)",
    "E_NOFIELDS": "No fields given for {0}",
    "E_VALUE": "Value for {0} does not fit the field: {1}",
    "E_PRODCLIENT": "Client {0} is a production client: nothing written",
    "E_CLIENTLOCKED": "Client {0} allows no customizing changes (SCC4)",
    "E_XCLIENTLOCKED": "Client {0} allows no cross-client customizing changes (SCC4: {1})",
    "E_NOREQ": "{0} is recorded on a request in this client: give --transport (ask the consultant)",
    "E_REQ": "Request {0} does not exist or is not modifiable (status {1})",
    "E_REQTYPE": "Request {0} is type {1}: client-specific customizing needs a customizing request (W)",
    "E_EXISTS": "A row with this key is already in {0}: nothing written",
    "E_NOTFOUND": "No row with this key in {0}",
    "E_CHECKTAB": "{0} = {1} is not in its check table {2}",
    "E_KEYTYPE": "Key field {0} (type {1}, length {2}) cannot be put on a request",
    "E_KEYLONG": "The key of {0} is longer than a request entry holds",
    "E_LOCKED": "{0} is locked: {1}",
    "E_WRITE": "Database write on {0} failed: {1}",
    "E_TASK": "No task of yours under {0}, and none could be created: {1}",
    "E_REQINS": "Request entry on {0} failed: {1}",
    "E_NOTONREQ": "The key of {0} is not on request {1} after the entry: nothing was kept",
    "E_SQL": "SQL error: {0}",
    "OK_READ": "{0}: {1} row(s)",
    "OK_TEST": "Checked, nothing written: {0} on {1} (request needed: {2})",
    "OK_WRITTEN": "Written: {0} on {1}",
    "E_PROGRAM": "{0} is not one of the SAP programs this role may run (RPUCTP00)",
    "E_PARAM": "{0} takes no parameter {1} here",
    "OK_PROGDONE": "{0} ran as a {1} run: {2} list line(s)",
}


# ---- talking to SAP (patched by the tests) ------------------------------------------
def rfc_call(cwd: str, params: dict, write: bool) -> dict:
    return hr_rfc.call(cwd, FM, params, write)


def run(cwd: str, params: dict, write: bool) -> tuple[bool, str, dict]:
    ok, raw, lines, rolled = hr_rfc.answer_raw(rfc_call(cwd, params, write))
    text = hr_rfc.render(raw, MESSAGES, rolled)
    if not ok:
        hr_rfc.missing_hint(cwd, FM, text, SOURCE, DESCRIPTION)
    return ok, text, hr_rfc.parse_table(lines)


def parse_fields(items: list[str]) -> dict:
    out: dict = {}
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"[FAIL] --field needs FIELD=VALUE: {item}")
        k, v = item.split("=", 1)
        k = k.strip().upper()
        if not FIELD_RE.match(k):
            raise SystemExit(f"[FAIL] not a field name: {k}")
        out[k] = v
    return out


def fields_text(pairs: dict) -> str:
    return "\n".join(f"{k}={v}" for k, v in pairs.items())


def show_row(label: str, row: dict | None) -> None:
    if row:
        print(f"  {label}: " + "  ".join(f"{k}={v}" for k, v in row.items() if v.strip()))


def cmd_read(a: argparse.Namespace) -> int:
    ok, text, t = run(a.cwd, {"IV_ACTION": "READ", "IV_TABLE": a.table,
                              "IV_FIELDS": fields_text(parse_fields(a.field)), "IV_MAXROWS": str(a.max)}, False)
    print(("[OK] " if ok else "[FAIL] ") + text)
    if ok:
        print("  key: " + ", ".join(t["key"]))
        for i, row in enumerate(t["rows"], 1):
            show_row(f"[{i}]", row)
    return 0 if ok else 1


def write(cwd: str, table: str, action: str, pairs: dict, transport: str, yes: bool) -> int:
    params = {"IV_ACTION": action, "IV_TABLE": table, "IV_FIELDS": fields_text(pairs),
              "IV_TRANSPORT": transport}
    ok, text, t = run(cwd, {**params, "IV_TEST": "X"}, True)
    if text.startswith("[REFUSED]"):
        print(text)
        return 3
    if not ok:
        print("[FAIL] " + text)
        return 1
    show_row("before", t["old"])
    if action != "DEL":
        show_row("after ", t["new"])
    if not yes:
        print(f"[PLAN] {text}. Add --yes to write it (after the consultant said yes).")
        return 2
    backup = {"table": table, "action": action, "key": t["key"], "old": t["old"], "new": t["new"],
              "transport": transport}
    path = hr_rfc.save_backup(cwd, f"CUST_{table}_{action.lower()}", json.dumps(backup, indent=1),
                              required=bool(t["old"]))
    print(f"[INFO] backup (for restore): {path}")
    planned = t["new"]
    ok, text, t = run(cwd, params, True)
    if not ok:
        print(("" if text.startswith("[REFUSED]") else "[FAIL] ") + text)
        return 3 if text.startswith("[REFUSED]") else 1
    print("[OK] " + text + (f" -- on task {t['req'][0]} of request {t['req'][1]}" if t["req"] else ""))
    return verify(cwd, table, action, pairs, t["key"], planned)


def verify(cwd: str, table: str, action: str, pairs: dict, key: list, planned: dict) -> int:
    """Read the row back and compare it with `planned`, the row SAP's check mode showed: SAP
    writes 5000 as 5000.00, and the typed text made a correct write a MISMATCH."""
    where = {k: pairs.get(k, "") for k in key}
    ok, _, t = run(cwd, {"IV_ACTION": "READ", "IV_TABLE": table, "IV_FIELDS": fields_text(where)}, False)
    if action == "DEL":
        good = ok and not t["rows"]
    else:
        want = {k: (planned or {}).get(k, v).strip() for k, v in pairs.items()}
        good = ok and len(t["rows"]) == 1 and all(t["rows"][0].get(k, "").strip() == v
                                                 for k, v in want.items())
        if good:
            hr_rfc.show_stored(pairs, want)
    print("[VERIFIED] read back from SAP" if good else "[MISMATCH] the row read back is not what was written")
    return 0 if good else 1


def cmd_write(a: argparse.Namespace) -> int:
    if a.transport and not TRKORR_RE.match(a.transport):
        raise SystemExit(f"[FAIL] not a request number: {a.transport}")
    return write(a.cwd, a.table, a.cmd.upper(), parse_fields(a.field), a.transport, a.yes)


def cmd_restore(a: argparse.Namespace) -> int:
    try:
        b = json.loads(Path(a.backup).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"[FAIL] backup {a.backup}: {exc}")
    undo = UNDO.get(b.get("action", ""))
    if not undo:
        raise SystemExit(f"[FAIL] backup {a.backup} names no action")
    row = b["new"] if undo == "DEL" else b["old"]
    if not row:
        raise SystemExit(f"[FAIL] backup {a.backup} holds no row to restore")
    pairs = {k: v for k, v in row.items() if undo != "DEL" or k in b["key"]}
    print(f"[INFO] undo of {b['action']} on {b['table']}: {undo}")
    return write(a.cwd, b["table"], undo, pairs, a.transport or b.get("transport", ""), a.yes)


def cmd_program(a: argparse.Namespace) -> int:
    """SAP's own customizing program (2026-11-30): only RPUCTP00 (payroll periods) for now, run in
    the RFC session with its list returned. Without --yes the program's own test run (nothing
    written); with --yes its update run, which inserts only the periods that are missing."""
    pairs = parse_fields(a.field)
    if a.transport and not TRKORR_RE.match(a.transport):
        raise SystemExit(f"[FAIL] not a request number: {a.transport}")
    ok, raw, body, _rolled = hr_rfc.answer_raw(rfc_call(
        a.cwd, {"IV_ACTION": "PROG_RUN", "IV_TABLE": a.name.upper(), "IV_FIELDS": fields_text(pairs),
                "IV_TEST": "" if a.yes else "X", "IV_TRANSPORT": a.transport}, True))
    text = hr_rfc.render(raw, MESSAGES)
    if not ok:
        print(("" if raw.startswith("[") else "[FAIL] ") + text)
        return 3 if raw.startswith("[REFUSED") else 1
    print("[OK] " + text)
    lines = [ln.split("\t", 1)[1] for ln in (body or "").splitlines() if ln.startswith("LOG\t")]
    path = hr_rfc.save_backup(a.cwd, f"PROG_{a.name.upper()}_{'UPDATE' if a.yes else 'TEST'}", "\n".join(lines))
    print(f"[OK] {len(lines)} list line(s); the whole list: {path}")
    shown = [ln.rstrip() for ln in lines if ln.strip()]
    for ln in (shown[:12] + ["..."] + shown[-12:]) if len(shown) > 24 else shown:
        print("  " + ln)
    if not a.yes:
        print("[PLAN] the program's test run: nothing written. Add --yes after the consultant said yes.")
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):      # a Turkish console is cp1254
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def table_name(text: str) -> str:
        if not TABLE_RE.match(text.strip().upper()):
            raise argparse.ArgumentTypeError(f"not a table name: {text}")
        return text.strip().upper()

    r = sub.add_parser("read", help="rows matching every given field")
    r.add_argument("--cwd", default=".")
    r.add_argument("--table", required=True, type=table_name)
    r.add_argument("--field", action="append", default=[])
    r.add_argument("--max", type=int, default=200)
    r.set_defaults(fn=cmd_read)

    for name in ("ins", "upd", "del"):
        w = sub.add_parser(name, help=f"{name} one row")
        w.add_argument("--cwd", default=".")
        w.add_argument("--table", required=True, type=table_name)
        w.add_argument("--field", action="append", required=True)
        w.add_argument("--transport", default="", help="the consultant's customizing request")
        w.add_argument("--yes", action="store_true")
        w.set_defaults(fn=cmd_write)

    s = sub.add_parser("restore", help="undo one write from its backup")
    s.add_argument("--cwd", default=".")
    s.add_argument("--backup", required=True)
    s.add_argument("--transport", default="")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(fn=cmd_restore)

    g = sub.add_parser("program", help="run SAP's own customizing program (RPUCTP00) in this session")
    g.add_argument("--cwd", default=".")
    g.add_argument("--name", required=True, help="RPUCTP00 (payroll periods)")
    g.add_argument("--field", action="append", default=[],
                   help="RPUCTP00: MOLGA (the country grouping, set for this call only), PERMO, DATMO, BEGDT (YYYYMMDD), ENDYR, TAXYR, PRULE")
    g.add_argument("--transport", default="",
                   help="the consultant's customizing request; an update in a recording client needs it")
    g.add_argument("--yes", action="store_true")
    g.set_defaults(fn=cmd_program)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
