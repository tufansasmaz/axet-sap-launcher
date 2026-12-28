#!/usr/bin/env python3
"""test_seed.py - the test cases written in an FS or a TS -> tests.json, and what no case covers.

    py test_seed.py --doc "<FS.docx>" [--doc "<TS.docx>"] --run work/<task>/tests.json

Reads the document's own scenario table (columns No / Senaryo / FR / BR / Beklenen Sonuç, or the
English ones) and its requirement and rule tables (FR-001, BR-001 ...). Each scenario becomes a
case with status NOT RUN; every requirement goes into `requirements`, so `test_report.py check`
and the document can say which one has no test. Nothing is invented: a scenario without an
expected result comes in empty and is named here.

Run again after the document changed: cases already in tests.json are never overwritten (they may
carry results), new scenarios are added, and a case whose text differs from the document's is
named. Shared by abap-unit-test and process-test (the same file; a test holds the copies equal).
Exit: 0 ok | 1 no scenario table in the document (the requirements are still written) | 2 io.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

REQ = re.compile(r"\b((?:FR|BR)-\d{1,4}[A-Za-z]?)\b")
RANGE = re.compile(r"\b(FR|BR)-(\d{1,4})\s*(?:…|\.{2,3}|–|—|-|ile|to)\s*(?:\1-(\d{1,4})|(\d{3,4}))\b")
CASE_ID = re.compile(r"^[A-Z]{1,4}-?\d{1,4}[A-Za-z]?$")
MAX_RANGE = 200


def _low(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower().replace("ı", "i").strip()


def _split(line: str) -> list[str]:
    cells = re.split(r"(?<!\\)\|", line.strip().strip("|"))
    return [re.sub(r"[*`]", "", c.replace("\\|", "|")).strip() for c in cells]


def tables(text: str) -> list[tuple[str, list[list[str]]]]:
    """Every pipe table with the heading above it: [(heading, rows)]."""
    out: list[tuple[str, list[list[str]]]] = []
    heading, rows = "", []
    for line in [*text.splitlines(), ""]:
        if line.lstrip().startswith("|"):
            cells = _split(line)
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                rows.append(cells)
            continue
        if rows:
            out.append((heading, rows))
            rows = []
        if line.startswith("#"):
            heading = line.lstrip("# ").strip()
    return out


def refs(text: str) -> list[str]:
    """FR/BR numbers in a cell, ranges written out: 'FR-001…FR-003, BR-002'."""
    found = REQ.findall(text)
    for kind, a, b, bare in RANGE.findall(text):
        lo, hi = int(a), int(b or bare)
        if lo < hi <= lo + MAX_RANGE:
            found += [f"{kind}-{n:0{len(a)}d}" for n in range(lo, hi + 1)]
    return sorted(set(found))


def _column(head: list[str], *words: str) -> int | None:
    return next((i for i, h in enumerate(head) if any(w in _low(h) for w in words)), None)


def _placeholder(cell: str) -> bool:
    return not cell or bool(re.fullmatch(r"\[[^\]]*\]", cell))


def read_document(text: str) -> tuple[list[dict], dict[str, str]]:
    """(scenarios, requirements) of one document's text."""
    cases: list[dict] = []
    reqs: dict[str, str] = {}
    for heading, rows in tables(text):
        head = rows[0]
        expected = _column(head, "beklenen", "expected")
        scenario = _column(head, "senaryo", "scenario")
        if expected is not None and scenario is not None:
            ref = next((i for i, h in enumerate(head) if re.search(r"\b(FR|BR)\b", h)), None)
            for row in rows[1:]:
                cell = lambda i: row[i] if i is not None and i < len(row) else ""  # noqa: E731
                if _placeholder(cell(scenario)):
                    continue
                cid = cell(0) if CASE_ID.match(cell(0)) else ""
                cases.append({"id": cid, "ref": ", ".join(refs(cell(ref) or " ".join(row))),
                              "description": cell(scenario),
                              "expected": "" if _placeholder(cell(expected)) else cell(expected),
                              "section": heading})
            continue
        # A requirement is DEFINED where its number is the row's first cell; elsewhere it is cited.
        for row in rows[1:]:
            if REQ.fullmatch(row[0]) and len(row) > 1 and not _placeholder(row[1]):
                reqs.setdefault(row[0], row[1])
    return cases, reqs


def _free(cid: str, label: str, by_id: dict[str, dict]) -> str:
    """The number itself, `TS-TC-001` when another document has it, else the next one nobody uses."""
    if cid not in by_id:
        return cid
    if not by_id[cid].get("source", "").startswith(label) and f"{label}-{cid}" not in by_id:
        return f"{label}-{cid}"
    used = [int(m[1]) for k in by_id if (m := re.search(r"TC-(\d+)$", str(k)))]
    return f"TC-{max(used, default=0) + 1:03d}"


def _known(c: dict, label: str, mine: list[dict], used: set[int], said: set[str], by_id: dict[str, dict]) -> dict | None:
    """The case this scenario already is. Its sentence decides, not its number: a scenario inserted
    above renumbers the ones below. Same number and other words is the same case reworded only when
    its old words are gone from the document."""
    names = (c["id"], f"{label}-{c['id']}") if c["id"] else ()
    same = [m for m in mine if id(m) not in used and m.get("description") == c["description"]]
    if same:
        return next((m for m in same if m["id"] in names), same[0])
    other = by_id.get(c["id"]) if c["id"] else None
    if other and other.get("description") == c["description"]:
        return other
    return next((m for m in mine if id(m) not in used and m["id"] in names and m.get("description") not in said), None)


def merge(run: dict, docs: list[tuple[str, list[dict], dict[str, str]]]) -> tuple[dict, list[str]]:
    """tests.json with the documents' scenarios added. Never changes a case that is there."""
    cases = [dict(c) for c in run.get("cases") or []]
    reqs = dict(run.get("requirements") or {})
    notes: list[str] = []
    by_id = {c.get("id"): c for c in cases}
    for label, found, doc_reqs in docs:
        for number, text in doc_reqs.items():
            reqs.setdefault(number, text)
        mine = [c for c in cases if c.get("source", "").startswith(label)]
        said, used = {c["description"] for c in found}, set()
        for n, c in enumerate(found, 1):
            have = _known(c, label, mine, used, said, by_id)
            cid = have["id"] if have else _free(c["id"] or f"TC-{n:03d}", label, by_id)
            if c["id"] and cid not in (c["id"], f"{label}-{c['id']}"):
                notes.append(f"{cid}: the {label} calls this scenario {c['id']} now: {c['description']}")
            if have:
                used.add(id(have))
                if (have.get("description"), have.get("expected")) != (c["description"], c["expected"]):
                    notes.append(f"{cid}: {label} says it differently now, the case was left as it is: "
                                 f"{c['description']} -> {c['expected']}")
                continue
            new = {"id": cid, "ref": c["ref"] or label, "description": c["description"], "expected": c["expected"],
                   "actual": "", "status": "NOT RUN", "source": f"{label} {c['section']}".strip()}
            if not c["expected"]:
                notes.append(f"{cid}: no expected result in the {label}; write it before the case runs")
            cases.append(new)
            by_id[cid] = new
        notes += [f"{m['id']}: its scenario is no longer in the {label} as it was written: "
                  f"{m.get('description')}. Same test in new words, or a test to retire?"
                  for m in mine if id(m) not in used and m.get("description") not in said]
    return {**run, "cases": cases, **({"requirements": reqs} if reqs else {})}, notes


def without_test(run: dict) -> list[str]:
    """Requirement and rule numbers no case cites, in order."""
    cited = {r for c in run.get("cases") or [] for r in refs(str(c.get("ref", "")))}
    return [n for n in sorted(run.get("requirements") or {}) if n not in cited]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", action="append", required=True, help="the FS, and the TS if there is one (repeat)")
    ap.add_argument("--run", required=True, help="tests.json to create or add to")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import doc_text  # noqa: E402
    path = Path(a.run)
    docs, names = [], []
    try:
        run = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        for d in a.doc:
            text = doc_text.body_of(doc_text.read_text(d))
            label = "TS" if re.search(r"(?<![A-Za-z])TS(?![A-Za-z])", Path(d).stem) else "FS"
            if label in names:
                label = Path(d).stem[:12]
            names.append(label)
            docs.append((label, *read_document(text)))
    except (OSError, ValueError) as exc:
        print(f"[FAIL] {exc}")
        return 2
    before = len(run.get("cases") or [])
    run, notes = merge(run, docs)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for label, found, reqs in docs:
        print(f"[OK] {label}: {len(found)} scenario(s), {len(reqs)} requirement(s) and rule(s)")
    for n in notes:
        print(f"[NOTE] {n}")
    for number in without_test(run):
        print(f"[NO TEST] {number}: {run['requirements'][number]}")
    print(f"[OK] {path}: {len(run['cases'])} case(s), {len(run['cases']) - before} new")
    if not any(found for _, found, _ in docs):
        print("[FAIL] no scenario table (Senaryo / Beklenen Sonuç) found: propose the cases and have them confirmed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
