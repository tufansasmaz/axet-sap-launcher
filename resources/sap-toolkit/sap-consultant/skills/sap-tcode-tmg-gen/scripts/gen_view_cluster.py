#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_view_cluster.py - read or create a view cluster (SE54, maintained in SM34) through
ZND_FM_VIEW_CLUSTER.

    python gen_view_cluster.py read   --cwd . --vcl ZMM_VC_PLANT
    python gen_view_cluster.py create --cwd . --vcl ZMM_VC_PLANT --text "Plant settings" \
        --object "ZMM_T_PLANT=Plants" --object "ZMM_T_STORE<ZMM_T_PLANT=Storage places" \
        --package ZMM --transport <REQ>

--object is "<object>", "<object><<parent>" or "<object><<<parent>", optionally + "=<text>":
  <object>              a header object (the first one is where SM34 starts)
  <object><<parent>     dependent: its entries belong to ONE selected parent entry
  <object><<<parent>    dependent: its entries may belong to SEVERAL parent entries
Parents come before their children. Every object is a table or view with a generated
maintenance dialog (gen_tmg.py first). A dependent object's key fields are tied to the
parent's key fields of the same name; one that shares none is refused (map it in SE54). The
text is what SM34's navigation shows; without one the table's or view's own text is used.

Only Z/Y clusters are written, and create never overwrites one: changing a cluster is SE54's.
A transportable package needs --transport (ask the user; never invent one).
DEV only: the sap-adt engine's write gate is asked before anything is sent; exit 3 when it refuses.
Exit: 0 ok | 1 refused or SAP error | 2 the FM is not installed | 3 the write gate refused.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from soap_rfc import call_rfc, write_refusal  # noqa: E402

FM = "ZND_FM_VIEW_CLUSTER"
FG = "ZND_FG_VIEW_CLUSTER"
INSTALL = ("python <skills>/screen-gen/scripts/bootstrap_fm.py --fm-name ZND_FM_VIEW_CLUSTER "
           "--fg-name ZND_FG_VIEW_CLUSTER --source-file <skills>/sap-tcode-tmg-gen/bootstrap/"
           "ZND_FM_VIEW_CLUSTER.func.abap --description \"View cluster read/create (RFC)\" --cwd <project>")
OBJECT = re.compile(r"^\s*([A-Za-z0-9_/]{1,30})\s*(?:(<<?)\s*([A-Za-z0-9_/]{1,30})\s*)?(?:=(.*))?$")


def parse_objects(specs: list[str]) -> tuple[list[tuple[str, str, str, str]], str]:
    """--object values -> [(object, parent, dependency R/S/M, text)], or a reason to refuse."""
    seen: list[str] = []
    out = []
    for spec in specs:
        if "|" in spec:
            return [], f"an object entry cannot hold '|': {spec}"
        m = OBJECT.match(spec)
        if not m:
            return [], f'object entry "{spec}" is not "<object>[<parent | <<parent][=text]"'
        obj, rel, parent, text = m.group(1).upper(), m.group(2), (m.group(3) or "").upper(), m.group(4)
        if text and "=" in text:
            return [], f'object entry "{spec}" holds more than one "="'
        if obj in seen:
            return [], f"{obj} is listed twice"
        if rel and parent not in seen:
            return [], f"{obj}: parent {parent} must be listed before it"
        if not out and rel:
            return [], f"the first object ({obj}) is where SM34 starts and cannot have a parent"
        seen.append(obj)
        out.append((obj, parent, {"<": "S", "<<": "M"}.get(rel or "", "R"), (text or "").strip()))
    return out, ""


def refusal(a: argparse.Namespace) -> str:
    """What is refused before any call (the FM refuses the same; this says it sooner)."""
    vcl = a.vcl.upper()
    if len(vcl) > 30:
        return f"view cluster name longer than 30 characters: {vcl}"
    if a.cmd == "read":
        return ""
    if vcl[:1] not in ("Z", "Y"):
        return f"only a Z/Y view cluster is written: {vcl}"
    if not a.text:
        return "create needs --text (the cluster's title)"
    if not a.object:
        return "create needs at least one --object"
    if a.package.upper() != "$TMP" and not a.transport:
        return f"package {a.package} is transportable: pass --transport (ask the user, never invent one)"
    return parse_objects(a.object)[1]


def params_for(a: argparse.Namespace) -> dict:
    entries = []
    for obj, parent, dep, text in parse_objects(a.object or [])[0]:
        rel = {"S": "<", "M": "<<"}.get(dep, "")
        entries.append(obj + (rel + parent if rel else "") + (f"={text}" if text else ""))
    return {"IV_MODE": a.cmd.upper(), "IV_VCL": a.vcl.upper(), "IV_TEXT": a.text or "",
            "IV_OBJECTS": "|".join(entries), "IV_DEVCLASS": a.package.upper(),
            "IV_TRANSPORT": (a.transport or "").upper()}


def show(tree: str) -> None:
    deps: dict[str, list[str]] = {}
    for line in tree.splitlines():
        p = line.split("|")
        if len(p) == 5 and p[0] == "F":
            deps.setdefault(p[1], []).append(f"{p[2]} = {p[3]}-{p[4]}")
    for line in tree.splitlines():
        p = line.split("|")
        if len(p) != 6:
            continue
        _pos, level, obj, parent, dep, text = p
        indent = "  " * max(int(level or 1) - 1, 0)
        how = {"R": "header", "S": f"under one {parent}", "M": f"under several {parent}"}.get(dep, dep)
        print(f"  {indent}{obj}  ({how})  {text}")
        for d in deps.get(obj, []):
            print(f"  {indent}    {d}")


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["read", "create"])
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--vcl", required=True, help="view cluster name (SE54 / SM34)")
    ap.add_argument("--text", default="", help="create: the cluster's title")
    ap.add_argument("--object", action="append",
                    help='"<object>[<parent | <<parent][=text]", repeatable, parents first')
    ap.add_argument("--package", default="$TMP")
    ap.add_argument("--transport", default="")
    a = ap.parse_args()

    why = refusal(a)
    if why:
        print(f"[FAIL] {why}")
        return 1
    if a.cmd != "read":
        refused = write_refusal(a.cwd, "view cluster " + a.vcl.upper())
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
    show(out.get("EV_TREE") or "")
    if ok and a.cmd != "read":
        print(f"[INFO] Maintain it in SM34 ({a.vcl.upper()}); its definition is in SE54 > Edit view cluster.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
