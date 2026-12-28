#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hr_diagnose.py - find what is inconsistent in HR master data, org assignment and payroll
setup, and why a user cannot see an employee. Reads only (free SQL through the project's ADT
surface); writes nothing anywhere but its report.

    # every check over every employee (or some), findings grouped by check
    py hr_diagnose.py checks --cwd . [--pernr 79 --pernr 85] [--only C1,C3] [--date 20260115]

    # why user U does (not) see employee N: the user's P_ORGIN values against N's IT0001
    py hr_diagnose.py auth --cwd . --user D_ONERO --pernr 79 [--infty 0008]

The checks (each in references/CHECKS.md with what it found on NS4):
  C1 time constraint 1 infotypes (0000 0001 0002 0007 0008): gaps, overlaps, not to 31.12.9999
  C2 an active employee without IT0001, 0002, 0007 or 0008 on the date
  C3 IT0001 without a position while PA-OM integration is on (T77S0 PLOGI ORGA)
  C4 IT0001's position does not exist in OM on the date
  C5 the position has no holder relation (A008) to the employee on the date
  C6 IT0001's org unit is not the position's org unit (A003)
  C7 an employee in a payroll area that has no control record (T569V)
  C8 a payroll area whose control record period lies two months or more behind the date
  C9 an active employee in a payroll area without basic pay (IT0008) on the date
  C10 IT0007's work schedule rule is not defined for the employee's groupings (T508A)
  C11 two full-day absences (IT2001) of one employee overlap
  C12 an absence quota (IT2006) still valid on the date with more deducted than granted

Exit: 0 nothing found, 1 findings, 2 could not read (SQL closed in this workspace, no server).
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hr_rfc  # noqa: E402

TC1 = ("0000", "0001", "0002", "0007", "0008")
MAX_SHOWN = 15
HIGH = "99991231"


class Unreadable(Exception):
    pass


def q(cwd: str, query: str) -> list[dict]:
    res = hr_rfc.sql(cwd, query)
    if not res["ok"]:
        raise Unreadable(res["message"])
    return res["rows"]


def day_after(d: str) -> str:
    if d >= HIGH:
        return d
    return (dt.datetime.strptime(d, "%Y%m%d") + dt.timedelta(days=1)).strftime("%Y%m%d")


def in_list(pernrs: list[str]) -> str:
    return "" if not pernrs else " AND pernr IN (" + ", ".join(f"'{p}'" for p in pernrs) + ")"


# ---- checks ---------------------------------------------------------------------------
def c1_time_constraint(cwd: str, pernrs: list[str], date: str) -> list[str]:
    out = []
    hired = {}
    for r in q(cwd, f"SELECT pernr, MIN( begda ) AS b FROM pa0000 WHERE sprps = ' '{in_list(pernrs)} GROUP BY pernr"):
        hired[r["PERNR"]] = r["B"]
    for infty in TC1:
        rows = q(cwd, f"SELECT pernr, subty, begda, endda FROM pa{infty} WHERE sprps = ' '"
                      f"{in_list(pernrs)} ORDER BY pernr, subty, begda")
        by = defaultdict(list)
        for r in rows:
            by[(r["PERNR"], r["SUBTY"])].append((r["BEGDA"], r["ENDDA"]))
        for (pernr, subty), recs in by.items():
            for (b1, e1), (b2, e2) in zip(recs, recs[1:]):
                if b2 <= e1:
                    out.append(f"{pernr} IT{infty}{('/' + subty) if subty else ''}: overlap "
                               f"{b1}-{e1} and {b2}-{e2}")
                elif b2 != day_after(e1):
                    out.append(f"{pernr} IT{infty}{('/' + subty) if subty else ''}: gap "
                               f"{day_after(e1)}-{(dt.datetime.strptime(b2, '%Y%m%d') - dt.timedelta(days=1)).strftime('%Y%m%d')}")
            # IT0002 starts at the birth date; the others are owed from the hire on
            if infty in ("0001", "0007", "0008") and recs and pernr in hired and recs[0][0] > hired[pernr]:
                out.append(f"{pernr} IT{infty}{('/' + subty) if subty else ''}: starts {recs[0][0]}, "
                           f"hired {hired[pernr]} (the time between has no record)")
            if recs and recs[-1][1] != HIGH:
                out.append(f"{pernr} IT{infty}{('/' + subty) if subty else ''}: ends {recs[-1][1]}, "
                           f"not 31.12.9999 (time constraint 1)")
    return out


def active(cwd: str, pernrs: list[str], date: str) -> set[str]:
    rows = q(cwd, f"SELECT pernr FROM pa0000 WHERE begda <= '{date}' AND endda >= '{date}' "
                  f"AND stat2 = '3'{in_list(pernrs)}")
    return {r["PERNR"] for r in rows}


def paid_areas(cwd: str) -> set[str]:
    """Payroll areas that pay: a period modifier other than 00 (area 99 'no payroll' has 00)."""
    return {r["ABKRS"] for r in q(cwd, "SELECT abkrs, permo FROM t549a") if r["PERMO"] not in ("", "00")}


def c2_missing_core(cwd: str, pernrs: list[str], date: str) -> list[str]:
    """IT0001 and IT0002 for every active employee; IT0007 and IT0008 only for those in an area
    that pays (measured on NS4: 76 employees in area 99, 'no payroll', had no IT0007, correctly)."""
    act = active(cwd, pernrs, date)
    paid = paid_areas(cwd)
    in_paid = {r["PERNR"] for r in it0001(cwd, pernrs, date) if r["ABKRS"] in paid}
    out = []
    for infty in ("0001", "0002", "0007", "0008"):
        rows = q(cwd, f"SELECT DISTINCT pernr FROM pa{infty} WHERE begda <= '{date}' AND endda >= '{date}'"
                      f"{in_list(pernrs)}")
        have = {r["PERNR"] for r in rows}
        owed = act if infty in ("0001", "0002") else act & in_paid
        out += [f"{p}: active on {date} without IT{infty}" for p in sorted(owed - have)]
    return out


def it0001(cwd: str, pernrs: list[str], date: str) -> list[dict]:
    return q(cwd, f"SELECT pernr, plans, orgeh, abkrs, werks, btrtl, persg, persk FROM pa0001 "
                  f"WHERE begda <= '{date}' AND endda >= '{date}'{in_list(pernrs)}")


def om_settings(cwd: str) -> dict:
    rows = q(cwd, "SELECT semid, gsval FROM t77s0 WHERE grpid = 'PLOGI' AND semid IN ('PLOGI','ORGA','PRELI')")
    return {r["SEMID"]: r["GSVAL"] for r in rows}


def c3_to_c6_org(cwd: str, pernrs: list[str], date: str) -> dict[str, list[str]]:
    om = om_settings(cwd)
    plvar, integrated, default = om.get("PLOGI", "01"), om.get("ORGA") == "X", om.get("PRELI", "99999999")
    rows = it0001(cwd, pernrs, date)
    res = {"C3": [], "C4": [], "C5": [], "C6": []}
    if not integrated:
        return res
    with_pos = [r for r in rows if r["PLANS"] not in ("", "00000000", default)]
    for r in rows:
        if r["PLANS"] in ("", "00000000", default):
            res["C3"].append(f"{r['PERNR']}: IT0001 position {r['PLANS'] or 'empty'} on {date} "
                             f"(PA-OM integration is on, default position {default})")
    if not with_pos:
        return res
    objs = q(cwd, f"SELECT objid FROM hrp1000 WHERE plvar = '{plvar}' AND otype = 'S' "
                  f"AND begda <= '{date}' AND endda >= '{date}'")
    existing = {r["OBJID"] for r in objs}
    rel = q(cwd, f"SELECT objid, relat, sclas, sobid FROM hrp1001 WHERE plvar = '{plvar}' AND otype = 'S' "
                 f"AND rsign = 'A' AND relat IN ('008','003') AND begda <= '{date}' AND endda >= '{date}'")
    holders = {(r["OBJID"], r["SOBID"].strip()) for r in rel if r["RELAT"] == "008" and r["SCLAS"] == "P"}
    org_of = {r["OBJID"]: r["SOBID"].strip() for r in rel if r["RELAT"] == "003" and r["SCLAS"] == "O"}
    for r in with_pos:
        p, pos = r["PERNR"], r["PLANS"]
        if pos not in existing:
            other = q(cwd, f"SELECT DISTINCT otype FROM hrp1000 WHERE plvar = '{plvar}' AND objid = '{pos}'")
            kinds = ", ".join(sorted(r["OTYPE"] for r in other))
            res["C4"].append(f"{p}: position {pos} is not an object S in plan version {plvar} on {date}"
                             + (f" (that number is object type {kinds})" if kinds else " (no object with that number)"))
            continue
        if (pos, p) not in holders:
            res["C5"].append(f"{p}: position {pos} has no holder relation A008 to P {p} on {date}")
        if org_of.get(pos) and r["ORGEH"] != org_of[pos]:
            res["C6"].append(f"{p}: IT0001 org unit {r['ORGEH']}, position {pos} belongs to {org_of[pos]} (A003)")
    return res


def c7_c8_c9_payroll(cwd: str, pernrs: list[str], date: str) -> dict[str, list[str]]:
    rows = it0001(cwd, pernrs, date)
    res = {"C7": [], "C8": [], "C9": []}
    paid = paid_areas(cwd)
    rows = [r for r in rows if r["ABKRS"] in paid]          # area 99 'no payroll' owes nothing
    areas = sorted({r["ABKRS"] for r in rows if r["ABKRS"]})
    if not areas:
        return res
    alist = ", ".join(f"'{a}'" for a in areas)
    cr = {r["ABKRS"]: r for r in q(cwd, f"SELECT abkrs, pabrj, pabrp FROM t569v WHERE abkrs IN ({alist})")}
    permo = {r["ABKRS"]: r["PERMO"] for r in q(cwd, f"SELECT abkrs, permo FROM t549a WHERE abkrs IN ({alist})")}
    for r in rows:
        if r["ABKRS"] and r["ABKRS"] not in cr:
            res["C7"].append(f"{r['PERNR']}: payroll area {r['ABKRS']} has no control record (T569V, PA03)")
    limit = (dt.datetime.strptime(date, "%Y%m%d") - dt.timedelta(days=62)).strftime("%Y%m%d")
    for area, row in cr.items():
        per = q(cwd, f"SELECT endda FROM t549q WHERE permo = '{permo.get(area, '')}' "
                     f"AND pabrj = '{row['PABRJ']}' AND pabrp = '{row['PABRP']}'")
        end = per[0]["ENDDA"] if per else ""
        if end and end < limit:
            res["C8"].append(f"payroll area {area}: control record at {row['PABRJ']}/{row['PABRP']} "
                             f"(ends {end}), two months or more behind {date}")
    act = active(cwd, pernrs, date)
    basic = {r["PERNR"] for r in q(cwd, f"SELECT DISTINCT pernr FROM pa0008 WHERE begda <= '{date}' "
                                        f"AND endda >= '{date}'{in_list(pernrs)}")}
    for r in rows:
        if r["ABKRS"] and r["PERNR"] in act and r["PERNR"] not in basic:
            res["C9"].append(f"{r['PERNR']}: active in payroll area {r['ABKRS']} without IT0008 on {date}")
    return res


def c10_c12_time(cwd: str, pernrs: list[str], date: str) -> dict[str, list[str]]:
    """Time management (2026-11-30): the work schedule rule each active employee's IT0007 names
    exists for his groupings; full-day absences do not overlap; no quota is overdrawn."""
    res = {"C10": [], "C11": [], "C12": []}
    act = active(cwd, pernrs, date)
    org = {r["PERNR"]: r for r in it0001(cwd, pernrs, date)}
    p7 = q(cwd, f"SELECT pernr, schkz FROM pa0007 WHERE begda <= '{date}' AND endda >= '{date}' "
                f"AND sprps = ' '{in_list(pernrs)}")
    subareas = {(r["WERKS"], r["BTRTL"]): r for r in q(cwd, "SELECT werks, btrtl, mofid, mosid FROM t001p")}
    zeity = {(r["PERSG"], r["PERSK"]): r["ZEITY"] for r in q(cwd, "SELECT persg, persk, zeity FROM t503")}
    rules = {(r["ZEITY"], r["MOFID"], r["MOSID"], r["SCHKZ"]) for r in
             q(cwd, f"SELECT zeity, mofid, mosid, schkz FROM t508a WHERE endda >= '{date}'")}
    for r in p7:
        o = org.get(r["PERNR"])
        if r["PERNR"] not in act or not o or not r["SCHKZ"]:
            continue
        sub = subareas.get((o["WERKS"], o.get("BTRTL", "")))
        z = zeity.get((o["PERSG"], o["PERSK"]), "")
        if sub and (z, sub["MOFID"], sub["MOSID"], r["SCHKZ"]) not in rules:
            res["C10"].append(f"{r['PERNR']}: rule {r['SCHKZ']} is not in T508A for ZEITY {z} / MOFID "
                              f"{sub['MOFID']} / MOSID {sub['MOSID']} on {date}")
    absn = q(cwd, f"SELECT pernr, subty, begda, endda FROM pa2001 WHERE sprps = ' ' AND alldf = 'X'"
                  f"{in_list(pernrs)} ORDER BY pernr, begda")
    by = defaultdict(list)
    for r in absn:
        by[r["PERNR"]].append(r)
    for pernr, rs in by.items():
        for a, b in zip(rs, rs[1:]):
            if b["BEGDA"] <= a["ENDDA"]:
                res["C11"].append(f"{pernr}: absence {a['SUBTY']} {a['BEGDA']}-{a['ENDDA']} overlaps "
                                  f"{b['SUBTY']} {b['BEGDA']}-{b['ENDDA']}")
    for r in q(cwd, f"SELECT pernr, ktart, begda, endda, anzhl, kverb FROM pa2006 "
                    f"WHERE pa2006~kverb > pa2006~anzhl AND endda >= '{date}'{in_list(pernrs)}"):
        res["C12"].append(f"{r['PERNR']}: quota {r['KTART']} {r['BEGDA']}-{r['ENDDA']} grants {r['ANZHL']}, "
                          f"{r['KVERB']} deducted")
    return res


INFO = {"C3", "C8"}          # a state worth knowing, not an error by itself
TITLES = {
    "C1": "time constraint 1 infotypes: gaps, overlaps, not to 31.12.9999",
    "C2": "active employee without a core infotype",
    "C3": "IT0001 without a position (PA-OM integration on)",
    "C4": "position not in OM",
    "C5": "position without holder relation A008",
    "C6": "IT0001 org unit differs from the position's (A003)",
    "C7": "payroll area without control record",
    "C8": "control record far behind the date",
    "C9": "active in a payroll area without basic pay",
    "C10": "work schedule rule not defined for the employee's groupings",
    "C11": "full-day absences that overlap",
    "C12": "absence quota with more deducted than granted",
}


def cmd_checks(a: argparse.Namespace) -> int:
    pernrs = [p.zfill(8) for p in a.pernr or []]
    only = {x.strip().upper() for x in (a.only or "").split(",") if x.strip()}
    found: dict[str, list[str]] = {}
    try:
        if not only or "C1" in only:
            found["C1"] = c1_time_constraint(a.cwd, pernrs, a.date)
        if not only or "C2" in only:
            found["C2"] = c2_missing_core(a.cwd, pernrs, a.date)
        if not only or only & {"C3", "C4", "C5", "C6"}:
            found.update(c3_to_c6_org(a.cwd, pernrs, a.date))
        if not only or only & {"C7", "C8", "C9"}:
            found.update(c7_c8_c9_payroll(a.cwd, pernrs, a.date))
        if not only or only & {"C10", "C11", "C12"}:
            found.update(c10_c12_time(a.cwd, pernrs, a.date))
    except Unreadable as exc:
        print(f"[FAIL] could not read: {exc}")
        return 2
    total = 0
    for cid in sorted(found, key=lambda c: int(c[1:])):
        if only and cid not in only:
            continue
        items = found[cid]
        total += 0 if cid in INFO else len(items)
        mark = "[OK]  " if not items else ("[INFO] " if cid in INFO else "[FOUND]")
        print(f"{mark} {cid} {TITLES[cid]}: {len(items)}")
        for line in items[:MAX_SHOWN]:
            print(f"        {line}")
        if len(items) > MAX_SHOWN:
            print(f"        ... {len(items) - MAX_SHOWN} more")
    print(f"[SUMMARY] {total} finding(s) on {a.date} (information lines not counted)"
          + (f" for {len(pernrs)} employee(s)" if pernrs else ""))
    return 1 if total else 0


# ---- authorization --------------------------------------------------------------------
def matches(value: str, rules: list[tuple[str, str]]) -> bool:
    """One field against its authorization values: '*', a value, a trailing '*', LOW..HIGH."""
    for low, high in rules:
        if low == "*" or low == value:
            return True
        if low.endswith("*") and value.startswith(low[:-1]):
            return True
        if high and low <= value <= high:
            return True
    return False


def user_profiles(cwd: str, user: str) -> set[str]:
    """The user's profiles, composite profiles opened (UST04 -> UST10C). Role-generated profiles
    are in UST04 too, so this is what the system checks, roles or not. Measured on NS4: the
    test user had no role and SAP_ALL as a profile, and a role-only reading said "no access"."""
    seen = {r["PROFILE"] for r in q(cwd, f"SELECT profile FROM ust04 WHERE bname = '{user}'")}
    todo = set(seen)
    for _ in range(6):
        if not todo:
            break
        rows = q(cwd, "SELECT subprof FROM ust10c WHERE aktps = 'A' AND profn IN ("
                      + ", ".join(f"'{x}'" for x in sorted(todo)) + ")")
        todo = {r["SUBPROF"] for r in rows} - seen
        seen |= todo
    return seen


def cmd_auth(a: argparse.Namespace) -> int:
    user, pernr = a.user.upper(), a.pernr.zfill(8)
    try:
        org = it0001(a.cwd, [pernr], a.date)
        profiles = user_profiles(a.cwd, user)
        auths = q(a.cwd, "SELECT profn, auth FROM ust10s WHERE aktps = 'A' AND objct = 'P_ORGIN' AND profn IN ("
                         + ", ".join(f"'{x}'" for x in sorted(profiles)) + ")") if profiles else []
        values = q(a.cwd, "SELECT auth, field, von, bis FROM ust12 WHERE aktps = 'A' AND objct = 'P_ORGIN' AND auth IN ("
                          + ", ".join(f"'{x['AUTH']}'" for x in auths) + ")") if auths else []
        roles = q(a.cwd, f"SELECT agr_name FROM agr_users WHERE uname = '{user}' "
                         f"AND from_dat <= '{a.date}' AND to_dat >= '{a.date}'")
        struct = q(a.cwd, f"SELECT profl FROM t77ua WHERE uname = '{user}'")
        sw = q(a.cwd, "SELECT semid, gsval FROM t77s0 WHERE grpid = 'AUTSW' AND semid IN ('ORGIN','ORGPD','INCON')")
    except Unreadable as exc:
        print(f"[FAIL] could not read: {exc}")
        return 2
    if not org:
        print(f"[FAIL] employee {pernr} has no IT0001 on {a.date}")
        return 2
    e = org[0]
    print(f"employee {pernr} on {a.date}: personnel area {e['WERKS']}, group {e['PERSG']}, subgroup {e['PERSK']}")
    print(f"user {user}: {len({r['AGR_NAME'] for r in roles})} role(s) valid, {len(profiles)} profile(s) "
          f"(composites opened), {len(auths)} P_ORGIN authorization(s)")
    switches = {r["SEMID"]: r["GSVAL"] for r in sw}
    print(f"authorization switches (T77S0 AUTSW): {switches or 'not read'}; structural profiles: "
          f"{[r['PROFL'] for r in struct] or 'none'}")
    if "SAP_ALL" in profiles:
        print(f"[OK] {user} has SAP_ALL: every authorization check passes, P_ORGIN included")
        return 0
    by_auth = defaultdict(lambda: defaultdict(list))
    for v in values:
        by_auth[v["AUTH"]][v["FIELD"]].append((v["VON"], v["BIS"]))
    want = {"PERSA": e["WERKS"], "PERSG": e["PERSG"], "PERSK": e["PERSK"], "INFTY": a.infty, "AUTHC": "R"}
    granted = []
    for auth, fields in by_auth.items():
        missing = [f"{f}={v}" for f, v in want.items() if not matches(v, fields.get(f, []))]
        if missing:
            print(f"  {auth}: does not cover {', '.join(missing)}")
        else:
            granted.append(auth)
    if granted:
        print(f"[OK] P_ORGIN read access to IT{a.infty} of {pernr} through {', '.join(granted)}")
        if switches.get("ORGPD", "0") not in ("0", ""):
            print("[INFO] structural authorization is on (ORGPD): the employee must also be in the user's "
                  "structural profile; this script does not walk evaluation paths")
        return 0
    print(f"[FOUND] no authorization of {user} grants P_ORGIN read access to IT{a.infty} for this employee"
          + ("" if auths else " (the user has no P_ORGIN at all)"))
    return 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):      # a Turkish console is cp1254
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    today = dt.date.today().strftime("%Y%m%d")
    c = sub.add_parser("checks", help="the consistency checks")
    c.add_argument("--cwd", default=".")
    c.add_argument("--pernr", action="append", default=[])
    c.add_argument("--only", default="")
    c.add_argument("--date", default=today)
    c.set_defaults(fn=cmd_checks)
    u = sub.add_parser("auth", help="P_ORGIN of a user against an employee")
    u.add_argument("--cwd", default=".")
    u.add_argument("--user", required=True)
    u.add_argument("--pernr", required=True)
    u.add_argument("--infty", default="0001")
    u.add_argument("--date", default=today)
    u.set_defaults(fn=cmd_auth)
    a = ap.parse_args(argv)
    if not (len(a.date) == 8 and a.date.isdigit()):
        raise SystemExit("[FAIL] --date is YYYYMMDD")
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
