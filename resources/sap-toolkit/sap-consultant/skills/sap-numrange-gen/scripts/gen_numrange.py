#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_numrange.py - number range objects (SNRO) through ZND_FM_NUMRANGE_GEN, without SAP GUI.

    # read (read-only): the object, its texts, its intervals, its package
    python gen_numrange.py read --cwd . --name ZND_NRDEMO

    # what a create would send, and whether the object already exists (writes nothing)
    python gen_numrange.py plan --cwd . --name ZND_NRDEMO --domain NUMC10 \
        --short "Demo number" --long "Demo document number" --from 0000000001 --to 0999999999

    # create (needs --yes): object + text + first interval, then read back
    python gen_numrange.py create --cwd . --name ZND_NRDEMO --domain NUMC10 \
        --short "Demo number" --long "Demo document number" --from 0000000001 --to 0999999999 \
        --package '$TMP' --yes

    # one more interval on an existing object (needs --yes; the state before is saved)
    python gen_numrange.py add-interval --cwd . --name ZND_NRDEMO --range 02 \
        --from 1000000000 --to 1999999999 --yes

Z/Y objects only. A transportable --package needs --transport (ask the user, never invent
one). Intervals (NRIV) are client-dependent and are not put on a request. DEV only: the
sap-adt engine's write gate (read-only flag, tier from .conn_adt or the workspace risk) is
asked before anything is sent; exit 3 when it refuses.

Exit: 0 ok, 1 failed, 2 nothing sent (plan, or --yes missing), 3 refused by the write gate.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rfc_link  # noqa: E402

FM = "ZND_FM_NUMRANGE_GEN"
NAME_RE = re.compile(r"^[ZY][A-Z0-9_]{0,9}$")       # TNRO-OBJECT is CHAR 10
DOMAIN_RE = re.compile(r"^[A-Z0-9_/]{1,30}$")
RANGE_RE = re.compile(r"^[0-9A-Z]{2}$")             # NRIV-NRRANGENR is CHAR 2
NUM_RE = re.compile(r"^[0-9A-Z]{1,20}$")            # NRIV-FROMNUMBER/TONUMBER is CHAR 20
TRKORR_RE = re.compile(r"^[A-Z0-9]{3}K[0-9]{6}$")


def _fix(text: str) -> str:
    return (text or "").strip()


def problems(a: argparse.Namespace) -> list[str]:
    """Everything that can be checked without SAP. An empty list means the call may go."""
    out: list[str] = []
    name = _fix(a.name).upper()
    if not NAME_RE.match(name):
        out.append(f"--name {a.name!r}: a number range object is Z/Y plus up to 9 characters (A-Z, 0-9, _)")
    if a.cmd == "read":
        return out

    if a.cmd == "create":
        if not a.domain or not DOMAIN_RE.match(a.domain.upper()):
            out.append("--domain: the domain that gives the number length (NUMC10, ...) is required")
        short, long_ = _fix(a.short), _fix(a.long)
        if not short or len(short) > 20:
            out.append(f"--short: 1..20 characters (is {len(short)})")
        if not long_ or len(long_) > 60:
            out.append(f"--long: 1..60 characters (is {len(long_)})")
        if not (0 < a.percentage <= 100):
            out.append("--percentage: above 0, at most 100")
        if not (0 <= a.buffer <= 99_999_999):
            out.append("--buffer: 0 (no buffering) .. 99999999 numbers")
        if a.langu and len(a.langu) != 1:
            out.append("--langu: one character, the internal language key (E, T, D ...)")
        pkg = _fix(a.package).upper()
        if pkg != "$TMP" and not a.transport:
            out.append(f"package {pkg} is transportable: pass --transport (ask the user; never invent one)")
        if a.transport and not TRKORR_RE.match(a.transport.upper()):
            out.append(f"--transport {a.transport!r} is not a request number (SIDK123456)")

    has_interval = a.cmd == "add-interval" or bool(a.from_ or a.to)
    if has_interval:
        if not (a.from_ and a.to):
            out.append("an interval needs both --from and --to")
        else:
            f, t = a.from_.upper(), a.to.upper()
            if not NUM_RE.match(f) or not NUM_RE.match(t):
                out.append("--from/--to: 1..20 characters, digits or capital letters")
            elif len(f) != len(t):
                out.append(f"--from ({len(f)}) and --to ({len(t)}) differ in length: pad both to the domain length")
            elif f > t:
                out.append(f"--from {f} is above --to {t}")
        if not RANGE_RE.match((a.range or "").upper()):
            out.append("--range: two characters, 01..99 (XX for an external-only range)")
        if a.toyear and not (len(a.toyear) == 4 and a.toyear.isdigit() and a.toyear != "0000"):
            out.append(f"--toyear {a.toyear!r}: the interval's year, four digits (2026)")
        if a.cmd == "create" and a.year_dependent and not a.toyear:
            out.append("--year-dependent: an interval needs its year, --toyear 2026")
        if a.cmd == "create" and a.toyear and not a.year_dependent:
            out.append("--toyear is for a year-dependent object: add --year-dependent, or drop --toyear")
    return out


def build_params(a: argparse.Namespace, action: str) -> dict[str, str]:
    p: dict[str, str] = {"IV_ACTION": action, "IV_OBJECT": _fix(a.name).upper()}
    if action == "READ":
        return p
    if action == "CREATE":
        p.update({
            "IV_DOMLEN": a.domain.upper(),
            "IV_LANGU": (a.langu or "").upper(),
            "IV_TXTSHORT": _fix(a.short),
            "IV_TXT": _fix(a.long),
            "IV_PERCENTAGE": f"{a.percentage:.1f}",
            "IV_BUFFER": "X" if a.buffer else "",
            "IV_NOIVBUFFER": f"{a.buffer:08d}" if a.buffer else "",
            "IV_YEARIND": "X" if a.year_dependent else "",
            "IV_DEVCLASS": _fix(a.package).upper(),
            "IV_TRANSPORT": (a.transport or "").upper(),
        })
    if a.from_ and a.to:
        p.update({
            "IV_NRRANGENR": (a.range or "01").upper(),
            "IV_FROM": a.from_.upper(),
            "IV_TO": a.to.upper(),
            "IV_EXTERNAL": "X" if a.external else "",
            "IV_TOYEAR": a.toyear or "",
        })
    return p


# ---- talking to SAP (patched by the tests) --------------------------------------
def rfc_call(cwd: str, params: dict[str, str], write: bool) -> dict:
    return rfc_link.soap_rfc().call_rfc(cwd, FM, params, write=write)


def write_gate(cwd: str, what: str) -> str | None:
    return rfc_link.soap_rfc().write_refusal(cwd, what)


def answer(res: dict) -> tuple[bool, str, str]:
    """(ok, message, lines) of one FM call, the message already in words."""
    ok, raw, lines, rolled = answer_raw(res)
    return ok, render(raw, rolled), lines


# The FM returns a code and arguments (CODE|arg|arg), never a sentence: it carries no
# translatable literal (ATC ZZNDBS_ATC). The words are here.
MESSAGES = {
    "E_NS": "Number range object {0} is outside the customer namespace (Z/Y)",
    "E_NOEXIST": "Number range object {0} does not exist",
    "E_EXISTS": "Number range object {0} already exists: nothing written",
    "E_ACTION": "Unknown action {0} (READ, CREATE, ADD_INTERVAL)",
    "E_IVBOTH": "An interval needs both iv_from and iv_to",
    "E_IVORDER": "Interval {0} - {1}: from is above to",
    "E_TOYEAR": "Number range object {0} is year-dependent: the interval needs its year (--toyear)",
    "E_NOTYEAR": "Number range object {0} is not year-dependent: an interval has no year ({1})",
    "E_AUTH_NUMBER": "No authorization S_NUMBER (NROBJ {0}, ACTVT 02)",
    "E_AUTH_DEVELOP": "No authorization S_DEVELOP (NROB {0}, package {1}, ACTVT 01)",
    "E_NODOM": "iv_domlen (the domain that gives the number length) is required",
    "E_DOMAIN": "Domain {0} does not exist or is not active",
    "E_DOMTYPE": "Domain {0} is {1}: a number range domain is NUMC or CHAR",
    "E_DOMLEN": "Domain {0} is {1} long: a number range holds at most 20",
    "E_TOLEN": "Upper bound {0} is longer than the domain ({1})",
    "E_NOTEXT": "iv_txtshort and iv_txt (the object text) are required",
    "E_BUFFER": "A buffer size needs iv_buffer = X (main memory)",
    "E_PKG": "Package {0} does not exist",
    "E_NOREQ": "Package {0} is transportable: a request is required (ask the user)",
    "E_REQ": "Request {0} does not exist or is not modifiable",
    "E_LOCKED": "Number range object {0} is locked by another user",
    "E_OBJCHK": "Object check ({0}): {1}",
    "E_TADIR": "Object directory entry failed: {0}",
    "E_REQINS": "Request entry failed: {0}",
    "E_NOTONREQ": "R3TR NROB {0} is not on request {1} after the request entry: nothing was kept",
    "E_SAVE": "Object save failed (subrc {0}): {1}",
    "E_IVINIT": "Interval init failed (subrc {0}): {1}",
    "E_IVREFUSED": "Interval {0} {1} - {2} refused: message {3} ({4}-{5}, line {6})",
    "E_IVSAVE": "Interval save failed (subrc {0}): {1}",
    "OK_READ": "Number range object {0} read",
    "OK_CREATED": "Number range object {0} created",
    "OK_INTERVAL": "Interval {0} added to {1}",
}
ROLLED_BACK = " (rolled back, nothing was kept)"


def code_of(raw: str) -> str:
    return (raw or "").split("|", 1)[0].strip()


def render(raw: str, rolled: bool = False) -> str:
    """A CODE|arg|arg message in words; anything else (a transport fault, [REFUSED]) as it is."""
    code = code_of(raw)
    text = raw or ""
    if code in MESSAGES:
        args = (raw.split("|")[1:]) if raw else []
        need = max([int(m) for m in re.findall(r"\{(\d+)\}", MESSAGES[code])] + [-1]) + 1
        args = [x.strip() for x in args]
        if code == "E_OBJCHK" and len(args) > 2:      # a message text may hold a bar
            args = [args[0], "|".join(args[1:])]
        args += [""] * (need - len(args))
        text = MESSAGES[code].format(*args)
    return text + (ROLLED_BACK if rolled else "")


def answer_raw(res: dict) -> tuple[bool, str, str, bool]:
    """(ok, raw message, lines, rolled back) of one FM call, or the transport failure as the message."""
    if res.get("refused"):
        return False, res.get("fault") or "[REFUSED]", "", False
    if not res.get("ok"):
        return False, f"HTTP {res.get('http')}: {res.get('fault') or 'no response'}", "", False
    out = res.get("out", {})
    return (out.get("EV_OK") == "X", out.get("EV_MESSAGE", ""), out.get("EV_LINES", ""),
            out.get("EV_ROLLED_BACK") == "X")


def parse_read(lines: str) -> dict:
    """OBJ|object|domain|percentage|buffer|noivbuffer|yearind, TXT|langu|short|long,
    IV|sub|range|toyear|from|to|level|external, PKG|package, REQ|task|request."""
    d: dict = {"obj": None, "txt": [], "iv": [], "pkg": "", "req": set()}
    for raw in (lines or "").splitlines():
        f = raw.split("|")
        if f[0] == "OBJ" and len(f) >= 7:
            d["obj"] = {"object": f[1], "domain": f[2].strip(), "percentage": f[3].strip(),
                        "buffer": f[4].strip(), "noivbuffer": f[5].strip(), "yearind": f[6].strip()}
        elif f[0] == "TXT" and len(f) >= 4:
            d["txt"].append({"langu": f[1], "short": f[2].strip(), "long": "|".join(f[3:]).strip()})
        elif f[0] == "IV" and len(f) >= 8:
            d["iv"].append({"sub": f[1].strip(), "range": f[2].strip(), "toyear": f[3],
                            "from": f[4].strip(), "to": f[5].strip(), "level": f[6].strip(),
                            "external": f[7].strip()})
        elif f[0] == "PKG" and len(f) >= 2:
            d["pkg"] = f[1].strip()
        elif f[0] == "REQ" and len(f) >= 2:
            d["req"].update(x.strip().upper() for x in f[1:] if x.strip())
    return d


def mismatches(a: argparse.Namespace, got: dict) -> list[str]:
    """What the system does not hold of what was asked for. Empty = [VERIFIED]."""
    bad: list[str] = []
    if a.cmd == "create":
        o = got.get("obj")
        if not o:
            return ["the object is not there"]
        if o["domain"] != a.domain.upper():
            bad.append(f"domain {o['domain']!r} instead of {a.domain.upper()!r}")
        if not any(t["short"] == _fix(a.short) and t["long"] == _fix(a.long) for t in got["txt"]):
            bad.append("the text is not there")
        if got["pkg"] != _fix(a.package).upper():
            bad.append(f"package {got['pkg']!r} instead of {_fix(a.package).upper()!r}")
        # 2026-11-26: OK and a package, but on no request -- the object would never leave DEV.
        if _fix(a.package).upper() != "$TMP" and (a.transport or "").upper() not in got.get("req", set()):
            bad.append(f"R3TR NROB is not on request {(a.transport or '').upper()}")
    if a.from_ and a.to:
        want = ((a.range or "01").upper(), a.from_.upper(), a.to.upper(), "X" if a.external else "",
                a.toyear or "0000")
        have = {(i["range"], i["from"], i["to"], i["external"], i["toyear"].strip() or "0000") for i in got["iv"]}
        if want not in have:
            year = "" if want[4] == "0000" else f" year {want[4]}"
            bad.append(f"interval {want[0]}{year} {want[1]}-{want[2]} is not there")
    return bad


def _save_backup(cwd: str, name: str, lines: str) -> str | None:
    d = Path(cwd) / "tmp" / "backups"
    try:
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"NUMRANGE_{name}_{time.strftime('%Y%m%d_%H%M%S')}.txt"
        f.write_text(lines or "", encoding="utf-8")
        return str(f)
    except OSError:
        return None


def _missing_hint(cwd: str, message: str) -> None:
    if FM in message or "HTTP 500" in message or "HTTP 404" in message:
        print(f"[INFO] {FM} may be missing on this system. It writes one function module to $TMP "
              f"(group {rfc_link.FG_NAME}, local, no transport): tell the user, then run\n  "
              f"{rfc_link.bootstrap_command(cwd)}")


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--cwd", default=".")
        p.add_argument("--name", required=True, help="number range object, Z/Y, up to 10 characters")

    def interval_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--range", default="01", help="interval number, two characters (default 01)")
        p.add_argument("--from", dest="from_", default="", help="first number, padded to the domain length")
        p.add_argument("--to", default="", help="last number, same length")
        p.add_argument("--external", action="store_true", help="external numbering interval")
        p.add_argument("--toyear", default="", help="the interval's year, for a year-dependent object (2026)")

    def create_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--domain", default="", help="domain that gives the length (NUMC10 ...)")
        p.add_argument("--short", default="", help="short text, up to 20")
        p.add_argument("--long", default="", help="text, up to 60")
        p.add_argument("--langu", default="", help="text language, one character; default the logon language")
        p.add_argument("--percentage", type=float, default=10.0, help="warning at this %% used (default 10)")
        p.add_argument("--buffer", type=int, default=0, help="numbers buffered in main memory (default 0 = none)")
        p.add_argument("--year-dependent", action="store_true")
        p.add_argument("--package", default="$TMP")
        p.add_argument("--transport", default="")

    p_read = sub.add_parser("read", help="read-only")
    common(p_read)
    p_plan = sub.add_parser("plan", help="what a create would send; writes nothing")
    common(p_plan); create_args(p_plan); interval_args(p_plan)
    p_create = sub.add_parser("create", help="object + text (+ first interval); needs --yes")
    common(p_create); create_args(p_create); interval_args(p_create)
    p_create.add_argument("--yes", action="store_true")
    p_add = sub.add_parser("add-interval", help="one more interval on an existing object; needs --yes")
    common(p_add); interval_args(p_add)
    p_add.add_argument("--yes", action="store_true")

    a = ap.parse_args(argv)
    name = _fix(a.name).upper()

    if a.cmd == "plan":
        a.cmd = "create"          # the same checks as a create
        planning = True
    else:
        planning = False

    bad = problems(a)
    if bad:
        for b in bad:
            print(f"[FAIL] {b}")
        return 1

    # A command that will write asks the gate FIRST, before even the read: on a QA/PRD
    # connection or with the read-only flag nothing at all is sent.
    if not planning and a.cmd in ("create", "add-interval") and a.yes:
        refused = write_gate(a.cwd, f"number range object {name}")
        if refused:
            print(refused)
            return 3

    if a.cmd == "read":
        ok, raw, lines, _ = answer_raw(rfc_call(a.cwd, build_params(a, "READ"), write=False))
        print(f"[{'OK' if ok else 'FAIL'}] {render(raw)}")
        if ok:
            print(lines)
            got = parse_read(lines)
            if got.get("obj"):
                print(f"[INFO] year-dependent: {'yes' if got['obj']['yearind'] else 'no'}")
            for i in got["iv"]:
                year = i["toyear"].strip()
                print(f"[INTERVAL] {i['range']} year {year if year and year != '0000' else '-'} "
                      f"{i['from']} - {i['to']}{' external' if i['external'] else ''}")
        else:
            _missing_hint(a.cwd, raw)
        return 0 if ok else 1

    # what is there now (a read; also tells a missing FM before anything is written)
    ok, raw, before, _ = answer_raw(rfc_call(a.cwd, build_params(a, "READ"), write=False))
    exists = ok
    if not ok and code_of(raw) != "E_NOEXIST":
        print(f"[FAIL] cannot read {name}: {render(raw)}")
        _missing_hint(a.cwd, raw)
        return 1
    action = "CREATE" if a.cmd == "create" else "ADD_INTERVAL"
    if a.cmd == "create" and exists:
        print(f"[FAIL] {name} already exists: nothing written. This skill does not change an object.")
        print(before)
        return 1
    if a.cmd == "add-interval" and not exists:
        print(f"[FAIL] {name} does not exist: use create.")
        return 1
    if a.cmd == "add-interval":
        yearly = bool((parse_read(before).get("obj") or {}).get("yearind"))
        if yearly and not a.toyear:
            print(f"[FAIL] {name} is year-dependent: give the interval's year, --toyear 2026. Nothing sent.")
            return 1
        if a.toyear and not yearly:
            print(f"[FAIL] {name} is not year-dependent: an interval has no year, drop --toyear. Nothing sent.")
            return 1

    params = build_params(a, action)
    print(f"[PLAN] {action} {name}")
    for k, v in params.items():
        if v not in ("", None) and k != "IV_ACTION":
            print(f"        {k} = {v}")
    if planning or not a.yes:
        print("[PLAN] nothing sent." + ("" if planning else " Add --yes to write."))
        return 2

    if a.cmd == "add-interval":
        saved = _save_backup(a.cwd, name, before)
        if not saved:
            print("[FAIL] the backup of the state before could not be written: nothing written to SAP.")
            return 1
        print(f"[BACKUP] {saved}")

    ok, msg, _ = answer(rfc_call(a.cwd, params, write=True))
    if msg.startswith("[REFUSED]"):
        print(msg)
        return 3
    print(f"[{'OK' if ok else 'FAIL'}] {msg}")
    if not ok:
        return 1

    ok, msg, lines = answer(rfc_call(a.cwd, build_params(a, "READ"), write=False))
    if not ok:
        print(f"[FAIL] written, but the read-back failed: {msg}")
        return 1
    miss = mismatches(a, parse_read(lines))
    if miss:
        print("[FAIL] the system does not hold what was written: " + "; ".join(miss))
        print(lines)
        return 1
    print(lines)
    print(f"[VERIFIED] {name}: read back from TNRO/TNROT/NRIV"
          + ("" if a.cmd != "create" or _fix(a.package).upper() == "$TMP" else f" and E071 ({a.transport.upper()})")
          + (" (intervals are client-dependent and not on a request)" if a.from_ else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
