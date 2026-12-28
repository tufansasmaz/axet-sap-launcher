#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dev-memory: a developer's card of one development -- render it, check it, keep it fresh, use it.

    py memory.py render   <card folder>/dev-memory.json            page + text + index terms
    py memory.py check    <card json> --src <kaynak dir> --evidence <nesneler.json> [--allow ZX ...]
    py memory.py stamp    <card json> --src <kaynak dir> [--revisions revs.json]
    py memory.py stale    <card json> --src <fresh kaynak dir>
    py memory.py feedback <card json> "mail gitmedi" [--json]
    py memory.py refresh  <card json> [--questions 3]

render   writes dev-memory.html (one self-contained page: Card, Story, Deep), dev-memory.md (the
         same as text) and .index-terms.txt (what docs/00-index.html searches) beside the JSON.
         Nothing is fetched, at render or when the page is opened.
check    the card against what was read from the system: every Z/Y name is in the evidence, every
         line reference is where the card says. Exit 2 = something could not be checked, never a pass.
stamp    records a fingerprint of each object's source as read for the card (d['versions']).
stale    compares a fresh read with the stamp: exit 4 and the changed objects when the code moved.
feedback maps a complaint to a step: where to look, the breakpoint, three likely causes. Reads only.
refresh  the two-minute reminder, and up to three questions from the revision guide.

Exit: 0 ok | 1 findings (nothing written by render) | 2 not readable / not checked | 3 no step
matches the complaint | 4 stale. Standard library only.
"""
from __future__ import annotations

import argparse
import html
import json
import sys
import time
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import memory_card as MC  # noqa: E402
import memory_check as CK  # noqa: E402

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "assets" / "dev-memory.html"


def to_html(d: dict) -> str:
    page = TEMPLATE.read_text(encoding="utf-8")
    # The data rides in a <script type="application/json">: a "</" inside it would end the
    # script early, so it is written "<\/", which JSON reads back as the same text.
    data = json.dumps(d, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "\\u003c!--")
    title = html.escape(" · ".join(x for x in (d.get("dev") or d.get("scope"), d.get("title")) if x) or "dev-memory")
    return (page.replace("__DM_LANG__", "en" if d.get("lang") == "en" else "tr")
                .replace("__DM_TITLE__", title).replace("__DM_DATA__", data))


def _load(path: str) -> dict | None:
    try:
        return MC.load(Path(path))
    except (OSError, ValueError) as exc:
        print(f"NOT READ: {path}: {exc}")
        return None


def cmd_render(a) -> int:
    d = _load(a.card)
    if d is None:
        return 2
    findings = MC.validate(d)
    if findings:
        for f in findings:
            print(f"FINDING  {f}")
        print(f"\n{len(findings)} finding(s); nothing written. Fix the JSON and run again.")
        return 1
    out = Path(a.out_dir) if a.out_dir else Path(a.card).parent
    out.mkdir(parents=True, exist_ok=True)
    (out / MC.FILES["md"]).write_text(MC.to_markdown(d), encoding="utf-8")
    (out / MC.FILES["html"]).write_text(to_html(d), encoding="utf-8")
    (out / MC.FILES["terms"]).write_text(MC.index_terms(d), encoding="utf-8")
    print(f"OK: {out / MC.FILES['html']} written (and {MC.FILES['md']}, {MC.FILES['terms']}). "
          f"Card {MC.card_chars(d.get('card') or {})}/{MC.BUDGET['card_total']} characters. Now run `check`.")
    return 0


def cmd_check(a) -> int:
    d = _load(a.card)
    if d is None:
        return 2
    findings = MC.validate(d)
    allowed = {x.strip().upper() for x in a.allow if x.strip()}
    names_checked = bool(a.evidence or a.allow)
    for ev in a.evidence:
        try:
            allowed |= CK.evidence_names(Path(ev))
        except (OSError, ValueError) as exc:
            print(f"NOT CHECKED: cannot read evidence {ev}: {exc}")
            return 2
    if names_checked:
        findings += CK.check_names(d, allowed)
    files = CK.source_files(Path(a.src)) if a.src else {}
    line_findings, verified = CK.check_lines(d, files) if a.src else ([], 0)
    findings += line_findings
    for f in findings:
        print(f"FINDING  {f}")
    if findings:
        print(f"\n{len(findings)} finding(s). A name must be one the system gave; a line must be where the "
              f"source has it. Fix the card, render, check again.")
        return 1
    missing = [w for w, ok in (("object names (give --evidence)", names_checked),
                               ("line references (give --src, the folder the sources were saved to)", bool(a.src))) if not ok]
    if missing:
        print("Structure ok. NOT CHECKED: " + "; ".join(missing) + ".")
        return 2
    print(f"OK: structure, every Z/Y name in the evidence, {verified} line reference(s) verified against the source.")
    return 0


def cmd_stamp(a) -> int:
    d = _load(a.card)
    if d is None:
        return 2
    files = CK.source_files(Path(a.src))
    revs = {}
    if a.revisions:
        try:
            raw = json.loads(Path(a.revisions).read_text(encoding="utf-8-sig"))
            revs = {str(k).upper(): v for k, v in raw.items()} if isinstance(raw, dict) else {}
        except (OSError, ValueError) as exc:
            print(f"NOT READ: {a.revisions}: {exc}")
            return 2
    done = CK.stamp(d, files, a.date or time.strftime("%Y-%m-%d"), revs)
    objects = [str(o.get("name", "")).upper() for o in MC.lst((d.get("deep") or {}).get("objects")) if isinstance(o, dict)]
    without = [o for o in objects if o not in done]
    MC.save(Path(a.card), d)
    print(f"stamped {len(done)} object(s): {', '.join(done) or '-'}")
    if without:
        print(f"no source saved for: {', '.join(without)} -- a change there will not be noticed (tables and "
              f"objects without source are fine; a class or program is not)")
    return 0 if done else 2


def cmd_stale(a) -> int:
    d = _load(a.card)
    if d is None:
        return 2
    if not d.get("versions"):
        print("NOT CHECKED: the card has no recorded versions (run `stamp` when the card is made).")
        return 2
    changed, same, unchecked = CK.stale(d, CK.source_files(Path(a.src)))
    for n in changed:
        rec = d["versions"][n]
        print(f"STALE  {n} changed since the card (read {rec.get('read', '?')}) -- offer to update the card")
    for n in unchecked:
        print(f"NOT CHECKED  {n}: no fresh source saved")
    if changed:
        return 4
    if not same:
        return 2
    print(f"fresh: {len(same)} object(s) unchanged since the card" + (f"; {len(unchecked)} not checked" if unchecked else ""))
    return 2 if unchecked else 0


def cmd_feedback(a) -> int:
    d = _load(a.card)
    if d is None:
        return 2
    tr = d.get("lang") != "en"
    if a.json:
        ranked = CK.feedback(d, a.complaint)
        print(json.dumps([{"step": r["step"], "score": r["score"], "title": r["s"].get("title"),
                           "object": r["s"].get("object"), "line": r["s"].get("line")} for r in ranked],
                         ensure_ascii=False, indent=1))
        return 0 if ranked and ranked[0]["score"] >= CK.MIN_SCORE else 3
    text, code = CK.feedback_text(d, a.complaint, tr)
    print(text, end="")
    return code


def cmd_refresh(a) -> int:
    d = _load(a.card)
    if d is None:
        return 2
    print(CK.refresh_text(d, a.questions, d.get("lang") != "en"), end="")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="dev-memory: the card of one development.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("render")
    p.add_argument("card")
    p.add_argument("--out-dir")
    p = sub.add_parser("check")
    p.add_argument("card")
    p.add_argument("--src", help="folder the sources were saved to (<NAME>.abap)")
    p.add_argument("--evidence", nargs="*", default=[],
                   help="nesneler.json (one or more): the object lists read from the system")
    p.add_argument("--allow", nargs="*", default=[], help="extra names that are fine (the package)")
    p = sub.add_parser("stamp")
    p.add_argument("card")
    p.add_argument("--src", required=True)
    p.add_argument("--revisions", help='{"ZCL_X": "<adt_revisions id>"} -- optional')
    p.add_argument("--date")
    p = sub.add_parser("stale")
    p.add_argument("card")
    p.add_argument("--src", required=True, help="folder with a FRESH read of the sources")
    p = sub.add_parser("feedback")
    p.add_argument("card")
    p.add_argument("complaint")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("refresh")
    p.add_argument("card")
    p.add_argument("--questions", type=int, default=0)
    a = ap.parse_args(argv)
    return {"render": cmd_render, "check": cmd_check, "stamp": cmd_stamp, "stale": cmd_stale,
            "feedback": cmd_feedback, "refresh": cmd_refresh}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
