#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check activity blocks against the countable rules before they are shown.

    py activity_check.py blocks.md [--program ZNAME ...] [--limit 175 --prefix 20] [--json]

blocks.md holds `**Blok N**` headings, each followed by its paragraph (blank lines and a
trailing note on the heading line are fine). Per block it counts the paragraph against the
budget (limit - prefix) and refuses:

  - a paragraph over the budget
  - punctuation other than . and , (arrows, ; : ! ? brackets, dashes between words)
  - empty adjectives, "aktive edildi", test / mock narrative, storytelling connectors
  - standard form plumbing FMs (FP_JOB_OPEN, SSF_*, ...)
  - the program's own name (--program, repeatable)
  - any Z/Y object name (ZMM_T_RATES, ZCL_..., YSD001, ZZBRAND): say the kind, "Z'li tablo"
  - more than two structure names in the whole text
  - a "kontrol edildi" / "gözden geçirildi" sentence that names nothing
  - a block where fewer than half of the sentences carry an anchor

An anchor, as this script can see it: a standard name in capitals of 3+ characters (VBAK,
KNA1, T005T, BAPI_PO_CREATE1), a name with an underscore or a digit, a quoted value ('MG'),
a named single field ("Toplam tutar alanı"; "Toplam alanları" names nothing), a custom
object by its kind ("Z'li oran tablosu", "bakım ekranı") or a counted thing ("3 tablo").
Write field names in capitals (PARVW, QMTXT) so they count. Whether a name is REAL is not
something this script can know: the text must come from source that was read.

More than 25 characters under the budget (under 130 with the defaults) is reported as a
note, not a failure: a short block is right when the code holds no more.

Limit and prefix: the arguments, else the project's activity_state.py config, else 175/20.
Exit: 0 every block passes, 1 a rule is broken, 2 no block could be read.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import activity_state  # noqa: E402

BAND_MARGIN = 25          # aim for the last 25 characters of the budget: 130-155 with 175/20
HEADING = re.compile(r"^\s*(?:>\s*)?\*\*\s*Blok\s+(\d+)\s*\*\*")

BANNED = [
    (r"\bkapsamlı\w*", "empty adjective"),
    (r"\bdetaylı\w*", "empty adjective"),
    (r"\buçtan uca\b", "empty adjective"),
    (r"\btüm senaryolar", "empty phrase"),
    (r"\bgöz önünde bulundurularak\b", "empty phrase"),
    (r"\bgözetilerek\b", "empty phrase"),
    (r"\baktive edil\w*|\baktifleştiril\w*", "activation is not work content"),
    (r"\bmock\w*", "test / mock narrative"),
    (r"\bönizleme\w*", "test / mock narrative"),
    (r"\bdeneme amaçlı\b", "test / mock narrative"),
    (r"\bile test edildi\b", "test / mock narrative"),
    (r"\bönce\b", "storytelling connector"),
    (r"\bsonra\b", "storytelling connector"),
    (r"\bardından\b", "storytelling connector"),
    (r"\bdaha sonra\b", "storytelling connector"),
]
PLUMBING = re.compile(r"\b(FP_JOB_OPEN|FP_JOB_CLOSE|FP_FUNCTION_MODULE_NAME|SSF_\w+|CONVERT_OTF|"
                      r"OPEN_FORM|WRITE_FORM|CLOSE_FORM)\b", re.I)
PUNCT = re.compile(r"->|→|←|=>|[;:!?()\[\]{}…]|\s[-–—]\s|[–—]")
STRUCTURE = re.compile(r"\b[A-Z0-9/]+_[SE]_[A-Z0-9_]+\b", re.I)
VAGUE_CHECK = re.compile(r"\bkontrol edil\w*|\bgözden geçiril\w*", re.I)
NOT_ANCHORS = {"SAP", "ABAP", "TR", "TRY", "EN", "OK"}
CAPS = re.compile(r"(?<![\w'])([A-Z][A-Z0-9_/]{2,})(?:'[a-zçğıöşü]+)?(?![\w])")
UNDERSCORE_OR_DIGIT = re.compile(r"\b(?=[\w/]*[A-Za-z])(?=[\w/]*[_0-9])[\w/]{3,}\b")
QUOTED = re.compile(r"'[^']+'|`[^`]+`")
# "Toplam tutar alanı" names one field; "Toplam alanları" names nothing (the vague case the
# style forbids), so only a singular field with two words before it counts.
FIELD_WORD = re.compile(r"\b\w+\s+\w+\s+alanı\b", re.I)
# A customer object's name: Z..., or Y with a digit or underscore (a capital Y word like YAPI
# is Turkish). Case-sensitive: "Z'li" is the way to say it and is not a name.
CUSTOM_NAME = re.compile(r"(?<![\w/'])(?:Z[A-Z0-9_/]{2,}|Y[A-Z0-9]*[_0-9][A-Z0-9_/]*"
                         # in lower case only with an underscore or digit: "zaman" is a word
                         r"|(?i:[zy][a-z0-9]*[_0-9][a-z0-9_/]*))(?![\w/])")
# The kind instead of the name, and a number the code shows: both are things a reader checks.
CUSTOM_KIND = re.compile(r"\b[ZY]'l[iı]\s+\w+|\bbakım\s+ekran\w*|\bbakım\s+görünüm\w*", re.I)
COUNTED = re.compile(r"\b\d+\s+[a-zçğıöşü]{3,}", re.I)


def blocks(text: str) -> list[tuple[int, str]]:
    """(number, paragraph) per block; the paragraph's lines joined by single spaces."""
    out: list[tuple[int, list[str]]] = []
    for line in text.splitlines():
        m = HEADING.match(line)
        if m:
            out.append((int(m.group(1)), []))
            continue
        body = re.sub(r"^\s*>\s?", "", line).strip()
        if out and body:
            out[-1][1].append(body)
    return [(n, re.sub(r"\s+", " ", " ".join(lines)).strip()) for n, lines in out]


def sentences(paragraph: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=\.)\s+", paragraph) if s.strip()]


def anchors(sentence: str) -> list[str]:
    custom = {m.group(0) for m in CUSTOM_NAME.finditer(sentence)}
    found = [m.group(1) for m in CAPS.finditer(sentence)
             if m.group(1) not in NOT_ANCHORS and m.group(1) not in custom]
    found += [m.group(0) for m in UNDERSCORE_OR_DIGIT.finditer(sentence) if m.group(0) not in custom]
    found += [m.group(0) for m in QUOTED.finditer(sentence)]
    found += [m.group(0) for m in FIELD_WORD.finditer(sentence)]
    found += [m.group(0) for m in CUSTOM_KIND.finditer(sentence)]
    found += [m.group(0) for m in COUNTED.finditer(sentence)]
    return found


def check_block(n: int, paragraph: str, budget: int, programs: list[str]) -> dict:
    problems: list[str] = []
    notes: list[str] = []
    length = len(paragraph)
    if length > budget:
        problems.append(f"{length} characters, over the budget of {budget}: drop whole sentences, "
                        f"the ones without an anchor first")
    elif length < budget - BAND_MARGIN:
        notes.append(f"{length} characters, under {budget - BAND_MARGIN}: look in the source for one more "
                     f"real step; when there is none, the short block is right")
    for m in PUNCT.finditer(paragraph):
        problems.append(f"punctuation {m.group(0).strip()!r}: only . and , are allowed")
    low = paragraph.lower()
    for pattern, why in BANNED:
        m = re.search(pattern, low)
        if m:
            problems.append(f"{m.group(0)!r}: {why}")
    for m in PLUMBING.finditer(paragraph):
        problems.append(f"{m.group(0)}: standard form plumbing, say the outcome instead")
    for name in programs:
        if name and re.search(rf"(?<![\w/]){re.escape(name)}(?![\w/])", paragraph, re.I):
            problems.append(f"{name}: the program's own name is not written")
    named = {n.upper() for n in programs if n}
    for name in sorted({m.group(0) for m in CUSTOM_NAME.finditer(paragraph)} - named):
        problems.append(f"{name}: a custom object is said by its kind, not its name "
                        f"(\"Z'li tablo\", \"Z'li log tablosu\", \"bakım ekranı\")")
    sents = sentences(paragraph)
    anchored = [s for s in sents if anchors(s)]
    for s in sents:
        if VAGUE_CHECK.search(s) and not anchors(s):
            problems.append(f"'{s}': says it was checked but not what")
    if sents and len(anchored) * 2 < len(sents):
        problems.append(f"{len(anchored)} of {len(sents)} sentences carry an anchor: at least half must")
    return {"block": n, "length": length, "budget": budget, "sentences": len(sents),
            "anchored": len(anchored), "problems": problems, "notes": notes}


def check_text(text: str, limit: int, prefix: int, programs: list[str]) -> dict:
    found = blocks(text)
    budget = limit - prefix
    rows = [check_block(n, p, budget, programs) for n, p in found]
    structures = sorted({m.group(0).upper() for _, p in found for m in STRUCTURE.finditer(p)})
    overall = []
    if len(structures) > 2:
        overall.append(f"{len(structures)} structure names ({', '.join(structures)}): at most 2 in the "
                       f"whole text, prefer 'header ve kalem yapısı'")
    numbers = [n for n, _ in found]
    if numbers and numbers != list(range(1, len(numbers) + 1)):
        overall.append(f"blocks are numbered {numbers}: expected 1..{len(numbers)} in order")
    return {"limit": limit, "prefix": prefix, "blocks": rows, "overall": overall,
            "ok": bool(rows) and not overall and not any(r["problems"] for r in rows)}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("file")
    ap.add_argument("--program", action="append", default=[], help="a program name that must not appear")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--prefix", type=int)
    ap.add_argument("--cwd", default=".", help="project folder, for its settings (default: here)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    s = activity_state.settings(Path(args.cwd))
    limit = args.limit if args.limit is not None else s["limit"]
    prefix = args.prefix if args.prefix is not None else s["prefix"]
    try:
        text = Path(args.file).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"NOT CHECKED  {args.file}: cannot read ({exc.strerror or exc})")
        return 2
    if not 0 <= prefix < limit:
        print(f"NOT CHECKED  prefix {prefix} must be below the limit {limit}")
        return 2
    res = check_text(text, limit, prefix, args.program)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        if not res["blocks"]:
            print(f"NOT CHECKED  {args.file}: no '**Blok N**' heading found")
        for r in res["blocks"]:
            total = r["length"] + prefix
            verdict = "OK" if not r["problems"] else "FAIL"
            print(f"Blok {r['block']}  {verdict}  (paragraph {r['length']} + prefix {prefix} = "
                  f"{total}/{limit}), {r['anchored']}/{r['sentences']} sentences anchored")
            for p in r["problems"]:
                print(f"    - {p}")
            for note in r["notes"]:
                print(f"    note: {note}")
        for p in res["overall"]:
            print(f"ALL  FAIL  {p}")
    if not res["blocks"]:
        return 2
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
