#!/usr/bin/env python3
"""Will this transport import? The dependency half of a transport review (gate G6).

The six gates say whether the code in a request is good. They do not say whether QA can
import it. An import fails (return code 8), or the code dumps there, when the request uses
a Z object that is in $TMP and so never travels, or that sits in another request nobody has
released yet. This script finds those before the request is released, and says which open
requests have to go first.

It never talks to SAP itself. Each step writes the adt_sql arguments into a file, prints the
adt_call.py command that fetches the answer, and the next step reads the answers:

    py transport_deps.py plan  --cwd . --transport ABCK900001
        -> objects of the request and of every task under it (E071 joined to E070)
    py transport_deps.py refs  --cwd . --transport ABCK900001
        -> the sources to fetch first; then the Z/Y names they use, and three lookups:
           their package (TADIR), the open requests they are in (E071/E070), and the
           inactive objects (adt_inactive_objects)
    py transport_deps.py check --cwd . --transport ABCK900001 [--json]
        -> findings and the release order

What it reports:
  blocker  a Z/Y object the request uses lives in $TMP: it never reaches QA
  blocker  an object of the request is not active: what is imported is the old version
  major    a Z/Y object the request uses is also in another open request: if this code needs
           what changed there, release that one first or together (the object may already be
           in QA in an older version; whether the new one is needed is the developer's call)
  note     names the request uses that TADIR does not know (a local type, a generated
           name): they could not be checked, and are listed, never passed

The names come from the source text, so this is a floor like where-used: a dynamic call
(`CALL FUNCTION lv_fm`, `SUBMIT (lv_prog)`) or a name built at runtime is not seen.

Files live in .axet-code/tmp/abap-code-checker/deps/<request>/ (adt_call.py writes only under
.axet-code/tmp/). Exit: 0 nothing found, 1 findings, 2 usage or an answer missing, 4 fetch
what was printed, then run the same step again.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

SCRATCH = Path(".axet-code") / "tmp" / "abap-code-checker" / "deps"
# The object types whose source is read for names (adt_get_source takes the TADIR code).
# A class's whole text (local classes too) is read with include "all". Every other type is
# not read: `refs` and `check` name those objects.
CODE_TYPES = ("PROG", "CLAS", "INTF", "DDLS")
# Parts of a class recorded on their own (a changed method): they stand for the class.
CLASS_PARTS = ("METH", "CINC", "CLSD", "CPUB", "CPRI", "CPRO", "CDEF", "CMAC")
CLASS_LEN = 30               # E071 pads the class name to this before the part's own name
OPEN = ("D", "L")            # E070-TRSTATUS: modifiable, modifiable and protected
OPEN_BATCH = 40              # names per open-request query: each one adds a LIKE to its WHERE
MAX_ROWS = 2000              # rows asked for per lookup; an answer that fills it is said to be cut
MAX_NAMES = 150              # one IN list; a request that uses more is checked in part, and says so
REQUEST = re.compile(r"^[A-Z0-9]{3}K\d{6}$")
# A customer name: Z or Y, at least three characters, not a component of something else.
NAME = re.compile(r"(?<![\w\-~>/])[ZY][A-Z0-9_]{2,}(?![\w])")
QUOTED_CALL = re.compile(r"\b(?:CALL\s+FUNCTION|SUBMIT|CALL\s+TRANSACTION)\s+'([ZY][A-Z0-9_/]+)'")


def adt_call() -> str:
    """The sap-adt skill's adt_call.py beside this skill, else the placeholder SKILL.md names."""
    here = Path(__file__).resolve().parents[2] / "sap-adt" / "scripts" / "adt_call.py"
    return f'py "{here}"' if here.is_file() else "py <ADT>/adt_call.py"


def folder(cwd: Path, request: str) -> Path:
    return cwd / SCRATCH / request


def rel(cwd: Path, p: Path) -> str:
    return p.relative_to(cwd).as_posix()


def write_args(cwd: Path, request: str, stem: str, args: dict) -> tuple[str, str]:
    d = folder(cwd, request)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{stem}.args.json").write_text(json.dumps(args, indent=1), encoding="utf-8")
    return rel(cwd, d / f"{stem}.args.json"), rel(cwd, d / f"{stem}.json")


def read_answer(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def rows(answer: dict) -> list[dict]:
    """adt_sql's {columns, rows} as one dict per row, upper-case keys."""
    cols = [str(c).upper().split("~")[-1] for c in answer.get("columns", [])]
    return [dict(zip(cols, r)) for r in answer.get("rows", []) if isinstance(r, list)]


def quote(names) -> str:
    return ", ".join("'" + n.replace("'", "") + "'" for n in names)


def class_of(obj_name: str) -> str:
    """The class of a class part's E071 name: 'ZCL_X   ...   METHOD' (METH), 'ZCL_X=====CCIMP' (CINC)."""
    return re.split(r"[\s=]", str(obj_name)[:CLASS_LEN], maxsplit=1)[0]


def open_batches(names: list[str]) -> list[tuple[str, list[str]]]:
    """(answer file stem, names) of each open-request query: open, open2, ..."""
    part = names[:MAX_NAMES]
    return [("open" if i == 0 else f"open{i // OPEN_BATCH + 1}", part[i:i + OPEN_BATCH])
            for i in range(0, len(part), OPEN_BATCH)]


def open_query(names: list[str]) -> str:
    """The open requests that hold these names, whole or as a part of a class. A colleague's
    changed method is LIMU METH 'ZCL_X<blanks>METHOD', which the plain name never equals
    (2026-12-23). 'ZCL_X%' also finds ZCL_XY: `analyse` drops it. Not 'ZCL_X %': SAP refuses
    many statements with a blank in such a literal ("Only one SELECT statement is allowed", NS4)."""
    likes = [n + "%" for n in names]
    return ("SELECT E071~TRKORR, E071~OBJECT, E071~OBJ_NAME, E070~STRKORR, E070~AS4USER, "
            "E070~TRSTATUS FROM E071 INNER JOIN E070 ON E070~TRKORR = E071~TRKORR "
            f"WHERE E070~TRSTATUS IN ({quote(OPEN)}) AND ( E071~OBJ_NAME IN ({quote(names)}) "
            f"OR ( E071~PGMID = 'LIMU' AND E071~OBJECT IN ({quote(CLASS_PARTS)}) AND ( "
            + " OR ".join(f"E071~OBJ_NAME LIKE {quote([p])}" for p in likes) + " ) ) )")


# ------------------------------------------------------------------ plan ----
def cmd_plan(cwd: Path, request: str) -> int:
    args_file, answer = write_args(cwd, request, "objects", {
        "query": "SELECT E071~TRKORR, E071~PGMID, E071~OBJECT, E071~OBJ_NAME, E070~STRKORR "
                 "FROM E071 INNER JOIN E070 ON E070~TRKORR = E071~TRKORR "
                 f"WHERE E070~TRKORR = '{request}' OR E070~STRKORR = '{request}'",
        "max_rows": 2000})
    print("Fetch the objects of the request and its tasks, then run `refs`:")
    print(f"  {adt_call()} --out {answer} adt_sql @{args_file}")
    return 4


def request_objects(cwd: Path, request: str) -> list[dict] | None:
    """The request's objects as R3TR rows; a changed method or class part counts as its class."""
    a = read_answer(folder(cwd, request) / "objects.json")
    if a is None or a.get("ok") is False:
        return None
    out = []
    for r in rows(a):
        if r.get("PGMID") == "R3TR":
            out.append(r)
        elif r.get("PGMID") == "LIMU" and r.get("OBJECT") in CLASS_PARTS:
            out.append(dict(r, PGMID="R3TR", OBJECT="CLAS", OBJ_NAME=class_of(r["OBJ_NAME"])))
        elif r.get("PGMID") == "LIMU" and r.get("OBJECT") == "FUNC":
            out.append(dict(r, PGMID="R3TR", OBJECT="FUNC"))
    return out


def unread_objects(cwd: Path, request: str) -> dict[str, list[str]]:
    """{type: names} of the request's objects whose source is not read for names: function
    groups and modules, tables, and single parts such as a program's text (LIMU REPS)."""
    out: dict[str, set[str]] = {}
    for r in rows(read_answer(folder(cwd, request) / "objects.json") or {}):
        kind = r.get("OBJECT")
        read = CODE_TYPES if r.get("PGMID") == "R3TR" else CLASS_PARTS
        if r.get("PGMID") in ("R3TR", "LIMU") and kind not in read:
            out.setdefault(str(kind), set()).add(" ".join(str(r["OBJ_NAME"]).split()))
    return {t: sorted(n) for t, n in sorted(out.items())}


def unread_note(unread: dict[str, list[str]]) -> str:
    return (f"{sum(len(n) for n in unread.values())} object(s) in the request were not read for "
            "names, so what they use is not checked: "
            + "; ".join(f"{t} " + ", ".join(n[:10]) + (" ..." if len(n) > 10 else "")
                        for t, n in unread.items()))


# ------------------------------------------------------------------ refs ----
def source_path(cwd: Path, request: str, name: str) -> Path:
    return folder(cwd, request) / "src" / (name.replace("/", "#") + ".abap")


def names_in(source: str) -> set[str]:
    """The Z/Y names a source uses: identifiers outside comments and literals, and the
    quoted name of a CALL FUNCTION / SUBMIT / CALL TRANSACTION."""
    found: set[str] = set()
    for line in source.splitlines():
        if line.lstrip().startswith("*"):
            continue
        code = line.upper()
        found.update(QUOTED_CALL.findall(code))
        code = re.sub(r"'[^']*'|`[^`]*`|\|[^|]*\|", "''", code)     # literals and templates
        code = code.split('"', 1)[0]                                 # a trailing comment
        found.update(NAME.findall(code))
    return found


def cmd_refs(cwd: Path, request: str) -> int:
    objs = request_objects(cwd, request)
    if objs is None:
        print("NOT CHECKED  objects.json is missing or an error: run `plan` and its command first.")
        return 2
    own = {r["OBJ_NAME"] for r in objs}
    code = sorted({(r["OBJECT"], r["OBJ_NAME"]) for r in objs if r.get("OBJECT") in CODE_TYPES})
    missing = [(t, n) for t, n in code if not source_path(cwd, request, n).is_file()]
    if missing:
        print(f"Fetch the source of {len(missing)} object(s), then run `refs` again:")
        for t, n in missing:
            out = rel(cwd, source_path(cwd, request, n))
            args = {"name": n, "object_type": t}
            if t == "CLAS":
                args["include"] = "all"
            print(f"  {adt_call()} --out {out} adt_get_source '{json.dumps(args)}'")
        source_path(cwd, request, "x").parent.mkdir(parents=True, exist_ok=True)
        return 4
    used: set[str] = set()
    for t, n in code:
        used |= names_in(source_path(cwd, request, n).read_text(encoding="utf-8", errors="replace"))
    used -= own
    names = sorted(used)
    unread = unread_objects(cwd, request)
    if unread:
        print("note: " + unread_note(unread))
    (folder(cwd, request) / "names.json").write_text(
        json.dumps({"names": names, "cut": len(names) > MAX_NAMES}, indent=1), encoding="utf-8")
    if not names:
        print("The request's sources use no Z/Y object outside the request. Run `check`.")
        return 0
    part = names[:MAX_NAMES]
    lookups = [
        write_args(cwd, request, "tadir", {
            "query": "SELECT PGMID, OBJECT, OBJ_NAME, DEVCLASS FROM TADIR "
                     f"WHERE PGMID = 'R3TR' AND OBJ_NAME IN ({quote(part)})",
            "max_rows": MAX_ROWS}),
        *(write_args(cwd, request, stem, {"query": open_query(batch), "max_rows": MAX_ROWS})
          for stem, batch in open_batches(names)),
    ]
    inactive = rel(cwd, folder(cwd, request) / "inactive.json")
    print(f"The sources use {len(names)} Z/Y name(s) outside the request"
          + (f"; the first {MAX_NAMES} are looked up" if len(names) > MAX_NAMES else "")
          + f". Fetch the {len(lookups) + 1} answers, then run `check`:")
    for args_file, answer in lookups:
        print(f"  {adt_call()} --out {answer} adt_sql @{args_file}")
    print(f"  {adt_call()} --out {inactive} adt_inactive_objects " + "'{\"all_users\": true}'")
    return 4


# ----------------------------------------------------------------- check ----
def analyse(objs: list[dict], names: list[str], tadir: list[dict], open_rows: list[dict],
            inactive: list[dict], request: str) -> dict:
    own_reqs = {request} | {r["TRKORR"] for r in objs}
    own_names = {r["OBJ_NAME"] for r in objs}
    findings: list[dict] = []
    package = {r["OBJ_NAME"]: r.get("DEVCLASS") or "" for r in tadir}
    for n in names:
        if package.get(n, "").startswith("$"):
            findings.append({"severity": "blocker", "kind": "tmp", "object": n,
                             "what": f"{n} is in {package[n]}: it is never transported, so QA "
                                     f"imports code that uses an object it does not have",
                             "fix": f"move {n} to the development package and into a request"})
    first: dict[str, dict] = {}
    for r in open_rows:
        parent = r.get("STRKORR") or r.get("TRKORR")
        name = class_of(r["OBJ_NAME"]) if r.get("OBJECT") in CLASS_PARTS else r.get("OBJ_NAME")
        if r.get("TRKORR") in own_reqs or parent in own_reqs or name not in names:
            continue
        f = first.setdefault(parent, {"request": parent, "owner": r.get("AS4USER") or "",
                                      "objects": set()})
        f["objects"].add(name)
    for req, f in sorted(first.items()):
        objs_txt = ", ".join(sorted(f["objects"]))
        findings.append({"severity": "major", "kind": "open", "object": objs_txt, "request": req,
                         "what": f"{objs_txt} is also in open request {req} ({f['owner']}): "
                                 f"if this request needs what changed there, QA gets the caller "
                                 f"before the version it needs",
                         "fix": f"ask {f['owner'] or 'the owner'} what {req} changes; if this "
                                f"code needs it, release {req} first or together with {request}"})
    # DWINACTIV has a row per part of an object (CPUB, METH, ...): one finding per object.
    for n in sorted({str(o.get("name", "")).upper() for o in inactive}):
        if n and n in own_names:
            findings.append({"severity": "blocker", "kind": "inactive", "object": n,
                             "what": f"{n} is not active: the request carries its last active "
                                     f"version, not the one being tested",
                             "fix": f"activate {n} (adt_activate) before the release"})
    unknown = sorted(set(names) - set(package))
    order = [{"request": r, "owner": f["owner"], "objects": sorted(f["objects"])}
             for r, f in sorted(first.items())]
    return {"request": request, "objects": len(own_names), "names": len(names),
            "findings": findings, "release_first": order, "unchecked": unknown}


def cmd_check(cwd: Path, request: str, as_json: bool) -> int:
    d = folder(cwd, request)
    objs = request_objects(cwd, request)
    names_file = read_answer(d / "names.json")
    if objs is None or names_file is None:
        print("NOT CHECKED  run `plan` and `refs` first, with the commands they print.")
        return 2
    names = names_file.get("names", [])
    answers = {}
    open_stems = [stem for stem, _ in open_batches(names)]
    for stem in ("tadir", *open_stems, "inactive") if names else ("inactive",):
        a = read_answer(d / f"{stem}.json")
        if a is None or a.get("ok") is False:
            print(f"NOT CHECKED  {stem}.json is missing or an error: run the command `refs` "
                  f"printed for it. A lookup that did not run is never a pass.")
            return 2
        answers[stem] = a
    res = analyse(objs, names, rows(answers.get("tadir", {})),
                  [r for stem in open_stems for r in rows(answers[stem])],
                  answers["inactive"].get("objects", []), request)
    res["cut"] = bool(names_file.get("cut"))
    res["unread_function_modules"] = sorted({r["OBJ_NAME"] for r in objs if r.get("OBJECT") == "FUNC"})
    res["unread"] = unread_objects(cwd, request)
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(f"{request}: {res['objects']} object(s), {res['names']} Z/Y name(s) used outside it.")
        for f in res["findings"]:
            print(f"  {f['severity'].upper():8} {f['what']}\n           -> {f['fix']}")
        if res["release_first"]:
            print("If this code needs their changes, release first: " + ", ".join(
                f"{o['request']} ({o['owner']})" for o in res["release_first"]) + f", then {request}.")
        if res["unchecked"]:
            print(f"  note     {len(res['unchecked'])} name(s) TADIR does not know, not checked: "
                  + ", ".join(res["unchecked"][:15]) + (" ..." if len(res["unchecked"]) > 15 else ""))
        if res["cut"]:
            print(f"  note     only the first {MAX_NAMES} names were looked up")
        full = [stem for stem in answers if stem != "inactive" and len(rows(answers[stem])) >= MAX_ROWS]
        if full:
            print(f"  note     {', '.join(full)}: the answer stopped at {MAX_ROWS} rows, more may exist")
        if res["unread"]:
            print("  note     " + unread_note(res["unread"]))
        if not res["findings"]:
            print("No dependency found that stops the import. A floor: dynamic calls are not seen"
                  + (", and the objects named above were not read." if res["unread"] else "."))
    return 1 if res["findings"] else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=["plan", "refs", "check"])
    ap.add_argument("--transport", required=True, help="the request (not a task)")
    ap.add_argument("--cwd", default=".", help="the project folder")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    request = a.transport.strip().upper()
    if not REQUEST.match(request):
        print(f"NOT CHECKED  {a.transport!r} is not a request number (like ABCK900001)")
        return 2
    cwd = Path(a.cwd).resolve()
    if a.step == "plan":
        return cmd_plan(cwd, request)
    if a.step == "refs":
        return cmd_refs(cwd, request)
    return cmd_check(cwd, request, a.json)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
