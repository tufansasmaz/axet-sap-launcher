#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_area_menu.py - read, create or extend an area menu (SE43) through ZND_FM_AREA_MENU.

    python gen_area_menu.py read   --cwd . --menu ZMM_MENU
    python gen_area_menu.py create --cwd . --menu ZMM_MENU --text "MM custom transactions" \
        --item "Reports:ZMM_STOCK" --item "Reports>Details:ZMM_STOCK_DET" --item "Settings:ZMM_SET" \
        --package ZMM --transport <REQ>
    python gen_area_menu.py add    --cwd . --menu ZMM_MENU --item "Settings:ZMM_SET2" \
        --package ZMM --transport <REQ>

--item is "<folder>><folder>:<TCODE>": folders separated by '>', created as needed and found
again by their text; "<folder>:" is a folder alone, ":<TCODE>" a transaction right under the
menu. A transaction already in that folder is skipped; every transaction must exist. A
transaction node takes its text from the transaction (TSTCT). Nothing is deleted or moved: that
is SE43. Only Z/Y menus are written; create never overwrites a menu (use add).

A transportable package needs --transport (ask the user; never invent one). An existing menu
stays in the package it is in, whatever --package says, and add keeps its title in every
language (--text is create's only: a rename is SE43's).
DEV only: the sap-adt engine's write gate is asked before anything is sent; exit 3 when it refuses.
Exit: 0 ok | 1 refused or SAP error | 2 the FM is not installed | 3 the write gate refused |
      4 saved, but its entries are not in the request (the message says what to add in SE09).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from soap_rfc import call_rfc, write_refusal  # noqa: E402

FM = "ZND_FM_AREA_MENU"
FG = "ZND_FG_AREA_MENU"
INSTALL = ("python <skills>/screen-gen/scripts/bootstrap_fm.py --fm-name ZND_FM_AREA_MENU "
           "--fg-name ZND_FG_AREA_MENU --source-file <skills>/sap-tcode-tmg-gen/bootstrap/"
           "ZND_FM_AREA_MENU.func.abap --description \"Area menu read/create/add (RFC)\" --cwd <project>")


def refusal(a: argparse.Namespace) -> str:
    """What is refused before any call (the FM refuses the same; this says it sooner)."""
    menu = a.menu.upper()
    if len(menu) > 30:
        return f"area menu name longer than 30 characters: {menu}"
    if a.cmd == "read":
        return ""
    if menu[:1] not in ("Z", "Y"):
        return f"only a Z/Y area menu is written: {menu}"
    if a.package.upper() != "$TMP" and not a.transport:
        return f"package {a.package} is transportable: pass --transport (ask the user, never invent one)"
    if a.cmd == "add" and not a.item:
        return "add needs at least one --item"
    if a.cmd == "add" and a.text:
        return "add does not rename the menu: drop --text (a new title is SE43's)"
    for it in a.item or []:
        if "|" in it:
            return f"an item cannot hold '|': {it}"
        if it.count(":") > 1:
            return f'item "{it}" holds more than one ":" - a folder name cannot contain ":"'
        path, _, code = it.partition(":")
        if not path.strip(" >") and not code.strip():
            return f'item "{it}" names no folder and no transaction'
    return ""


def params_for(a: argparse.Namespace) -> dict:
    return {"IV_MODE": a.cmd.upper(), "IV_MENU": a.menu.upper(), "IV_TEXT": a.text or "",
            "IV_ITEMS": "|".join(a.item or []), "IV_DEVCLASS": a.package.upper(),
            "IV_TRANSPORT": (a.transport or "").upper()}


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["read", "create", "add"])
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--menu", required=True, help="area menu name (SE43)")
    ap.add_argument("--text", default="", help="create: the menu's title")
    ap.add_argument("--item", action="append", help='"<folder>><folder>:<TCODE>", repeatable')
    ap.add_argument("--package", default="$TMP")
    ap.add_argument("--transport", default="")
    a = ap.parse_args()

    why = refusal(a)
    if why:
        print(f"[FAIL] {why}")
        return 1
    if a.cmd != "read":
        refused = write_refusal(a.cwd, "area menu " + a.menu.upper())
        if refused:
            print(refused)
            return 3
    res = call_rfc(a.cwd, FM, params_for(a), write=a.cmd != "read")
    if not res["ok"]:
        fault = (res.get("fault") or "").lower()
        if any(k in fault for k in ("not found", "not exist", "unknown function")):
            print(f"[FAIL] {FM} is not installed on this system. Install it once ($TMP, tell the user):")
            print("  " + INSTALL)
            return 2
        print(f"[FAIL] HTTP {res['http']}: {res.get('fault') or 'no response'}")
        return 1
    out = res["out"]
    rc = out.get("EV_RC", "0") or "0"
    ok = rc == "0"
    print(f"[{'OK' if ok else 'WARN' if rc == '4' else 'FAIL'}] {out.get('EV_MESSAGE', '')}")
    for line in (out.get("EV_TREE") or "").splitlines():
        parts = line.split("|")
        if len(parts) == 4:
            level, kind, text, tcode = parts
            indent = "  " * max(int(level or 1) - 1, 0)
            print(f"  {indent}{text}" + (f"  [{tcode}]" if kind == "T" else ""))
    if ok and a.cmd != "read":
        print("[INFO] Check it in SE43 (display), or open it from SAP Easy Access > Other menu.")
    return 0 if ok else 4 if rc == "4" and a.cmd != "read" else 1


if __name__ == "__main__":
    raise SystemExit(main())
