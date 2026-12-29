#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""seed_table.py - write TEST rows into a Z/Y customizing table via ZND_FM_TABLE_SEED.

Rows somebody will use (codes, texts, settings) go through table_rows.py, which checks them and
puts them on the request.

    python seed_table.py --cwd . --table ZPM_T_MP_MATKL --rows "MATKL=J36060000|MATKL=J36060100"

Test data only (on no request). --delete-first empties the table in this client, whoever
made the rows: it needs --yes, after the person saw what is in it (table_rows.py read).

DEV only: the sap-adt engine's write gate (read-only flag, tier from .conn_adt or the
workspace risk) is asked before anything is sent; exit 3 when it refuses.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from soap_rfc import call_rfc, write_refusal  # noqa: E402


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--table", required=True)
    ap.add_argument(
        "--rows", required=True, help="FIELD=VALUE;FIELD=VALUE|FIELD=VALUE;..."
    )
    ap.add_argument("--delete-first", action="store_true", help="empty the table in this client first (needs --yes)")
    ap.add_argument("--yes", action="store_true", help="the person said yes to emptying the table")
    args = ap.parse_args()
    refused = write_refusal(args.cwd, "table seed " + args.table.upper())
    if refused:
        print(refused)
        return 3
    if args.delete_first and not args.yes:
        print(f"[PLAN] --delete-first deletes EVERY row of {args.table.upper()} in this client, without a "
              "backup. Nothing was sent. Show the person the rows (table_rows.py read), and add --yes after "
              "their yes. A few wrong rows: table_rows.py delete, which keeps a backup.")
        return 2
    res = call_rfc(
        args.cwd,
        "ZND_FM_TABLE_SEED",
        {
            "IV_TABLE": args.table.upper(),
            "IV_ROWS": args.rows,
            "IV_DELETE_FIRST": "X" if args.delete_first else "",
        },
    )
    if not res["ok"]:
        print(f"[FAIL] HTTP {res['http']}: {res['fault']}")
        return 1
    ok = res["out"].get("EV_OK") == "X"
    print(f"[{'OK' if ok else 'FAIL'}] {res['out'].get('EV_MESSAGE')}")
    if ok:
        print("[INFO] test rows: on no request, not checked against check tables. Real ones: table_rows.py")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
