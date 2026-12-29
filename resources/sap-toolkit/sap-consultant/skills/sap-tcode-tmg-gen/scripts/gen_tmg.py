#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_tmg.py - generate a table maintenance dialog (SE11/SE54 TMG) via ZND_FM_TMG_GEN.

--table is a table or a maintenance view (class C). The FM refuses a view SE54 would refuse
(SV 265: the text table's language field in the view) before it drives SE54.

    python gen_tmg.py --cwd . --table ZPM_T_MP_DEF --fugr ZFG_PM_MP_SET --package ZPM \
        --transport XXXK926117 --liste 0002

Rules the generator cannot guess (ask the user):
  * the function group must already exist (adt_create_function_group, same package)
  * --liste is the list screen number; a second table in the SAME group needs the next free
    number (0002), otherwise the first table's screen is overwritten
  * a transportable package needs --transport. The popups of a transportable run (request
    selection) were NOT verified on this system: pass --pre/--post steps if the result names
    a screen it stopped at (format PROG;DYNPRO;FIELD=VALUE;...;OKCODE|...)

DEV only: the sap-adt engine's write gate (read-only flag, tier from .conn_adt or the
workspace risk) is asked before anything is sent; exit 3 when it refuses.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from soap_rfc import call_rfc, write_refusal  # noqa: E402

FM = "ZND_FM_TMG_GEN"
CONFIRM_POPUP = "SAPLSPO1;0300;YES"
ODIR_POPUP = "SAPLSTRD;0100;KO007-L_DEVCLASS={pkg};/00"
REQUEST_POPUP = "SAPLSTRD;0300;KO008-TRKORR={tr};/00"
ODIR_REPEATS = 8
# One package popup + one request popup per generated object (TOBJ, SVIM, ...).
# Extra pairs are harmless: the batch input ends after the save.
TRANSPORT_PAIRS = 3


def build_post(package: str, extra: str, transport: str = "") -> str:
    """Popup answers after GENE.

    Local ($TMP): the package popup, repeated. Transportable: the package is NOT put on
    SE54's own screen. `TVDIR-DEVCLASS` is not an input field on every release (NS4,
    2026-11-11: "TVDIR-DEVCLASS is not an input field", the run stops before anything
    is generated). The package and the request are given in the object-directory and
    request popups instead, one pair per object. This was measured to work on NS4.
    """
    if transport and package.upper() != "$TMP":
        # Measured on NS4: three package popups come before the first request popup on
        # a fresh table, then package/request pairs. The order shifts once SE54 has
        # created the TOBJ entry, which is why main() retries a mismatching run.
        odir, req = ODIR_POPUP.format(pkg=package), REQUEST_POPUP.format(tr=transport)
        steps = [odir, odir, odir] + [req, odir] * TRANSPORT_PAIRS + [req]
    else:
        steps = [ODIR_POPUP.format(pkg=package)] * ODIR_REPEATS
    return "|".join(steps + ([extra] if extra else []))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--table", required=True, help="table or maintenance view (class C)")
    ap.add_argument("--fugr", required=True)
    ap.add_argument("--package", default="$TMP")
    ap.add_argument("--transport", default="")
    ap.add_argument("--authgrp", default="&NC&")
    ap.add_argument("--liste", default="0001")
    ap.add_argument("--two-step", action="store_true")
    ap.add_argument(
        "--pre", default="", help="extra popup steps before the detail screen"
    )
    ap.add_argument("--post", default="", help="extra popup steps after GENE")
    ap.add_argument(
        "--reset",
        action="store_true",
        help="existing TMG: regenerate the overview screen after a table field change",
    )
    args = ap.parse_args()

    if args.package.upper() != "$TMP" and not args.transport:
        print(
            f"[FAIL] package {args.package} is transportable: pass --transport (ask the user)."
        )
        return 1
    package = args.package.upper()
    transport = args.transport.upper()
    params = {
        "IV_TABLE": args.table.upper(),
        "IV_FUGR": args.fugr.upper(),
        # Always '$TMP' towards the FM: a real package there makes it type into
        # TVDIR-DEVCLASS, which some releases do not offer. The real package and
        # request travel in the popups (build_post).
        "IV_DEVCLASS": "$TMP",
        "IV_AUTHGRP": args.authgrp,
        "IV_MTYPE": "2" if args.two_step else "1",
        "IV_LISTE": args.liste,
        "IV_PRE": "|".join(filter(None, [CONFIRM_POPUP, args.pre])),
        "IV_POST": build_post(package, args.post, transport),
    }
    if args.reset:
        # verified flow: 0120 =RESE > 1240 RES_DYNPRO > 1243 LISTSCR, no confirm/corr popups
        params.update({"IV_ACTION": "RESET", "IV_PRE": args.pre, "IV_POST": args.post})
    # SE54's popup order depends on what earlier runs already created (the TOBJ entry
    # appears after a first, partly failed run), and batch input cannot branch. A run
    # that stopped on a popup mismatch is retried with the same answers; measured on
    # NS4 2026-11-11, the second run then generates. Anything else is not retried.
    refused = write_refusal(args.cwd, "table maintenance generator " + args.table.upper())
    if refused:
        print(refused)
        return 3
    for attempt in range(1, MAX_ATTEMPTS + 1):
        res = call_rfc(args.cwd, FM, params, timeout=300)
        if not res["ok"]:
            print(f"[FAIL] HTTP {res['http']}: {res['fault'] or 'no response'}")
            return 1
        ok = res["out"].get("EV_OK") == "X"
        message = res["out"].get("EV_MESSAGE") or ""
        if ok or not popup_mismatch(message) or attempt == MAX_ATTEMPTS:
            break
        print(f"[INFO] attempt {attempt}: SE54 asked the popups in another order, retrying")
    print(f"[{'OK' if ok else 'FAIL'}] {message}")
    if ok:
        note = sm30_note(args.cwd, args.table.upper())
        if note:
            print(note)
    return 0 if ok else 1


def table_flags(cwd: str, table: str) -> dict:
    """DD02L of the table through the project's read-only SQL; {} when it cannot be read."""
    sys.path.append(str(Path(__file__).resolve().parent))
    import hr_rfc
    try:
        res = hr_rfc.sql(cwd, "SELECT mainflag, contflag, tabclass FROM dd02l "
                              f"WHERE tabname = '{table}' AND as4local = 'A'", 1)
    except Exception:  # noqa: BLE001 -- a note, never a reason to fail a dialog that is generated
        return {}
    return (res.get("rows") or [{}])[0] if res.get("ok") else {}


def sm30_note(cwd: str, table: str) -> str:
    """SE54 generates a dialog SM30 will not open: say it now (SV 792, measured on S25 2026-12-26)."""
    f = table_flags(cwd, table) if re.fullmatch(r"[A-Z0-9_]{1,30}", table) else {}
    if f.get("TABCLASS") != "TRANSP":
        return ""
    out = []
    if f.get("MAINFLAG") != "X":
        out.append("SM30 will not open it (SV 792): set @AbapCatalog.dataMaintenance : #ALLOWED and push the "
                   "table again. Leave it only when it is maintained inside a view cluster (SM34).")
    if f.get("CONTFLAG") == "A":
        out.append("Delivery class A: its rows go on no request. A maintenance table is class C.")
    return "\n".join(f"[WARN] {table}: {x}" for x in out)


MAX_ATTEMPTS = 3


def popup_mismatch(message: str) -> bool:
    """True when the batch input stopped on a request/package popup it had no answer for."""
    return "No batch input data found for dynpro SAPLSTRD" in message


if __name__ == "__main__":
    raise SystemExit(main())
