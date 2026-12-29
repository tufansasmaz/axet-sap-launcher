#!/usr/bin/env python3
"""Measure an FS or a TS against its page budget, and lint the rules that keep it short.

    py spec_length.py scope --type Report --objects 3
    py spec_length.py check <doc.md> --kind ts --rendered <doc.docx> --type Report --objects 3 [--fs <fs.md>]
    py spec_length.py check <doc.md> --kind fs --rendered <doc.docx> --scope simple

Why (Kit-4, 2026-11-19): a very simple report's TS ran to 15-20 pages and the skill said "a
merged TS is ~35 pages". The budget lives in ONE place, ../references/SPEC_LENGTH.md, and this
script reads its two tables at run time -- a number changed there changes the check here.

Pages are counted on the RENDERED file, and the output says how:
  word      a .docx, Word on this machine: opened read-only and invisibly, nothing saved
  pdf       a .pdf: its page count
  estimate  no Word, no PDF: a line model of the Markdown, calibrated on Word renders
Over budget is exit 1 with the longest sections listed. Nothing is cut here.

The lint (exit 1 on a defect): every left-out template section is on the one closing
"Kapsam disi bolumler:" / "Out of scope sections:" line and no mandatory section is left out;
no section is "closed in one sentence"; a TS does not copy FS requirement/rule sentences
(--fs) and cites FR-/BR- numbers; generic boilerplate paragraphs are reported (warning).

Standard library only (pypdf is used for a PDF when installed). Output is ASCII.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
BUDGET_MD = SKILL / "references" / "SPEC_LENGTH.md"
TEMPLATES = {
    "ts": SKILL / "references" / "TS_TEMPLATE.md",
    "fs": SKILL.parent / "fs-generator" / "references" / "FS_TEMPLATE.md",
}
SCOPES = ("simple", "medium", "complex")
OUT_OF_SCOPE = ("kapsam disi bolumler", "out of scope sections")

# --- page model for the estimate, one per office-docx density, fitted 2026-11-19 to Word page
# counts of the Kit-4 samples (docs/specs/2026-11-19-kit4). `spec` (what FS and TS render with):
# six documents, worst error 1.7 pages (low, on 18); `default` (the house style): nine documents, mean 9 %.
# Few documents, so it is an estimate and says so; re-fit when a style changes. One page holds
# `page` body lines of PROSE_COLS characters; a table row costs its wrapped lines + `row`.
MODELS = {
    "spec": {"page": 52, "code": 2.5, "picture": 10, "row": 0.0},
    "default": {"page": 34, "code": 1.2, "picture": 20, "row": 0.35},
}
PROSE_COLS = 98
HEADING_LINES = {1: 3.0, 2: 2.6, 3: 2.0, 4: 1.6}
FIRST_PAGE_LINES = 14        # the title block on page one
TOC_MIN_HEADINGS = 8         # office-docx --toc auto: a contents list from eight headings up
PAGE_LINES = CODE_LINE = PICTURE_LINES = ROW_EXTRA = 0.0


def use_density(name: str) -> None:
    """Set the estimate's page model to the density the document was rendered with."""
    global PAGE_LINES, CODE_LINE, PICTURE_LINES, ROW_EXTRA
    m = MODELS[name]
    PAGE_LINES, CODE_LINE, PICTURE_LINES, ROW_EXTRA = m["page"], m["code"], m["picture"], m["row"]


use_density("spec")


def asc(s: str) -> str:
    """ASCII for the cp1252 console: Turkish letters folded, anything else '?'."""
    for a, b in (("ı", "i"), ("İ", "I"), ("ş", "s"), ("Ş", "S"), ("ğ", "g"), ("Ğ", "G"),
                 ("ü", "u"), ("Ü", "U"), ("ö", "o"), ("Ö", "O"), ("ç", "c"), ("Ç", "C"),
                 ("—", "-"), ("–", "-"), ("·", "/"), ("§", "S"), ("’", "'"), ("“", '"'), ("”", '"')):
        s = s.replace(a, b)
    return s.encode("ascii", "replace").decode("ascii")


def fold(s: str) -> str:
    return asc(s).lower()


# ------------------------------------------------------------------ the budget file
def _table_after(text: str, anchor: str) -> list[list[str]]:
    part = text.split(anchor, 1)
    if len(part) < 2:
        raise SystemExit(f"ERROR: {BUDGET_MD.name} has no '{anchor}' table")
    rows = []
    for line in part[1].lstrip().splitlines():
        if not line.startswith("|"):
            break
        if re.fullmatch(r"\|[\s\-:|]+\|", line.strip()):
            continue
        rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows[1:]


def load_budget(path: Path = BUDGET_MD) -> tuple[dict, dict, dict]:
    """(scope table {type: {scope: (lo, hi)}}, budget {scope: {ts, fs}}, mandatory {ts|fs: [tokens]})."""
    if not path.is_file():
        raise SystemExit(f"ERROR: the budget file is missing: {path}")
    text = path.read_text(encoding="utf-8")
    scope: dict = {}
    for row in _table_after(text, "<!-- spec-length:scope -->"):
        wtype, cells = row[0].lower(), row[1:4]
        ranges = {}
        for name, cell in zip(SCOPES, cells):
            m = re.fullmatch(r"(\d+)(?:-(\d+)|(\+))", cell)
            if m:
                ranges[name] = (int(m.group(1)), int(m.group(2)) if m.group(2) else 10 ** 6)
        scope[wtype] = ranges
    budget = {r[0].lower(): {"ts": int(r[1]), "fs": int(r[2])}
              for r in _table_after(text, "<!-- spec-length:budget -->")}
    mandatory = {}
    m = re.search(r"\| Document \| Always written \|\n\|[-|]+\|\n((?:\|.*\n?)+)", text)
    if m:
        for line in m.group(1).splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 2:
                mandatory[cells[0].lower()] = [t.strip() for t in cells[1].split("·")]
    return scope, budget, mandatory


def scope_of(types: list[str], objects: int, table: dict) -> str:
    """The rule in SPEC_LENGTH.md: per type by object count; two or more types -> one step up."""
    found = []
    for t in types:
        ranges = table.get(t.lower())
        if ranges is None:
            raise SystemExit(f"ERROR: unknown WRICEF type '{t}'. Known: {sorted(table)}")
        hit = next((s for s in SCOPES if s in ranges and ranges[s][0] <= objects <= ranges[s][1]), None)
        if hit is None:          # below the type's first range (an interface with 0 objects): its lowest scope
            hit = next(s for s in SCOPES if s in ranges)
        found.append(SCOPES.index(hit))
    idx = max(found) + (1 if len(set(t.lower() for t in types)) > 1 else 0)
    return SCOPES[min(idx, len(SCOPES) - 1)]


# ------------------------------------------------------------------ Markdown structure
COMMENT = re.compile(r"<!--.*?-->", re.S)
HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
NUM = re.compile(r"^(\d+(?:\.\d+)*[a-z]?)\.?\s+(.*)$")


def sections(md: str) -> list[dict]:
    """Every heading with its body lines (code fences respected)."""
    out = [{"level": 0, "title": "(before the first heading)", "num": None, "body": []}]
    fence = False
    for line in COMMENT.sub("", md).splitlines():
        if line.strip().startswith("```"):
            fence = not fence
        m = None if fence else HEAD.match(line)
        if m:
            title = m.group(2)
            n = NUM.match(title)
            out.append({"level": len(m.group(1)), "title": title, "num": n.group(1) if n else None, "body": []})
        else:
            out[-1]["body"].append(line)
    return out


def template_numbers(path: Path) -> dict:
    """{number: title} of a template's numbered level-2/3 headings."""
    if not path.is_file():
        return {}
    got = {}
    for s in sections(path.read_text(encoding="utf-8")):
        if s["num"] and s["level"] in (2, 3):
            got[s["num"]] = NUM.match(s["title"]).group(2)
    return got


# ------------------------------------------------------------------ the estimate
def _wrap(text: str, cols: int) -> int:
    t = text.strip()
    return max(1, -(-len(t) // cols)) if t else 0


def body_lines(body: list[str]) -> float:
    n, blank, fence, mermaid = 0.0, 0, False, False
    for line in body:
        s = line.strip()
        if s.startswith("```"):
            if not fence:
                fence, mermaid = True, s[3:].strip().lower() == "mermaid"
                if mermaid:
                    n += PICTURE_LINES
            else:
                fence = False
            continue
        if fence:
            n += 0 if mermaid else CODE_LINE
            continue
        if not s:
            blank += 1
            n += 0.4 if blank == 1 else 0
            continue
        blank = 0
        if s.startswith("!["):
            n += PICTURE_LINES
        elif re.fullmatch(r"\|[\s\-:|]+\|", s):
            continue
        elif s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            longest = max(len(c) for c in cells) if cells else 0
            # office-docx sizes columns by content: the longest cell gets most of the width
            share = max(len(c) for c in cells) / max(1, sum(len(c) for c in cells))
            cols = max(14, int(PROSE_COLS * 0.92 * max(share, 1 / max(1, len(cells)))))
            n += max(1, -(-longest // cols)) + ROW_EXTRA
        else:
            n += _wrap(re.sub(r"^([-*]|\d+\.)\s+", "", s), PROSE_COLS - (4 if re.match(r"^([-*]|\d+\.)\s", s) else 0))
    return n


def section_lines(s: dict) -> float:
    return HEADING_LINES.get(s["level"], 0) + body_lines(s["body"])


def estimate_pages(md: str) -> float:
    secs = sections(md)
    lines = FIRST_PAGE_LINES + sum(section_lines(s) for s in secs)
    toc = sum(1 for s in secs if s["level"] in (2, 3)) >= TOC_MIN_HEADINGS
    return lines / PAGE_LINES + (1 if toc else 0)


# ------------------------------------------------------------------ counting rendered pages
def word_pages(path: Path) -> int | None:
    """Word's own page count, read-only and invisible; None off Windows, without Word, on failure."""
    if os.name != "nt" or os.environ.get("NTT_DOCX_NO_WORD"):
        return None
    ps = ("$ErrorActionPreference='Stop';$w=New-Object -ComObject Word.Application;"
          "$w.Visible=$false;$w.DisplayAlerts=0;"
          "try{$d=$w.Documents.Open($env:NTT_SPEC_PATH,$false,$true,$false);$d.Repaginate();"
          "$n=$d.ComputeStatistics(2);$d.Close(0)}finally{$w.Quit()};[Console]::Out.Write($n)")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           env={**os.environ, "NTT_SPEC_PATH": str(path.resolve())},
                           capture_output=True, timeout=240)
        out = r.stdout.decode("ascii", "replace").strip()
        return int(out) if r.returncode == 0 and out.isdigit() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def pdf_pages(path: Path) -> int | None:
    try:
        from pypdf import PdfReader
        return len(PdfReader(str(path)).pages)
    except ImportError:
        data = path.read_bytes()
        n = len(re.findall(rb"/Type\s*/Page[^s]", data))
        return n or None
    except Exception:  # noqa: BLE001 -- a broken PDF falls back to the estimate, said so
        return None


def count_pages(md: str, rendered: Path | None) -> tuple[float, str]:
    if rendered is not None:
        if not rendered.is_file():
            raise SystemExit(f"ERROR: rendered file not found: {rendered}")
        if rendered.suffix.lower() == ".docx":
            n = word_pages(rendered)
            if n is not None:
                return float(n), "word"
        elif rendered.suffix.lower() == ".pdf":
            n = pdf_pages(rendered)
            if n is not None:
                return float(n), "pdf"
    return round(estimate_pages(md), 1), "estimate"


# ------------------------------------------------------------------ the lint
CLOSED_ONE_LINE = re.compile(
    r"(yoktur|bulunmamaktad|bulunmuyor|kapsam d[ıi][sş][ıi]|uygulanmaz|gerek(mez|miyor)|ihtiya[cç] yok"
    r"|not applicable|n/a|there is no|does not apply|not required|no .{0,30} (is|are) (needed|required))", re.I)

BOILERPLATE = [
    (r"standart (sap )?(yetki|rol) (konsepti|yap)", "generic authorisation sentence"),
    (r"standard (sap )?(authori[sz]ation|role) concept", "generic authorisation sentence"),
    (r"(uygulama g[uü]nl[uü][gğ][uü]|application log|slg1).{0,60}(loglan|kaydedil|logged|written)", "generic logging sentence"),
    (r"performans.{0,40}(optimize edil|g[oö]z [oö]n[uü]nde bulundurul|dikkate al)", "generic performance sentence"),
    (r"performance.{0,40}(will be optimi[sz]ed|is taken into account|best practices)", "generic performance sentence"),
    (r"(ntt|kurumsal) (isimlendirme|adland[ıi]rma) standard", "generic naming-standard sentence"),
    (r"follows? the (ntt|corporate) naming standard", "generic naming-standard sentence"),
    (r"(clean code|temiz kod) (prensip|ilke|principle)", "generic clean-code sentence"),
]

ID = re.compile(r"\b(FR|BR)-\d{2,4}\b")


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(re.sub(r"`[^`]*`", " ", s)))


def fs_rule_texts(fs_md: str) -> dict:
    """{FR-001: text} from the FS's requirement and rule tables (first cell an FR-/BR- id)."""
    got = {}
    for line in fs_md.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) >= 2 and re.fullmatch(r"(FR|BR)-\d{2,4}", cells[0]):
            got[cells[0]] = cells[1]
    return got


def copied_rules(ts_md: str, rules: dict, n: int = 8) -> list[str]:
    ts = " ".join(_words(COMMENT.sub("", ts_md)))
    hits = []
    for rid, text in rules.items():
        w = _words(text)
        if len(w) < n:
            continue
        if any(" ".join(w[i:i + n]) in ts for i in range(len(w) - n + 1)):
            hits.append(rid)
    return hits


def _num_key(num: str) -> list[tuple[int, str]]:
    """'2.1a' -> [(2, ''), (1, 'a')]: section numbers sort as numbers, a letter after its digit."""
    out = []
    for part in num.split("."):
        m = re.fullmatch(r"(\d+)([a-z]?)", part)
        out.append((int(m.group(1)), m.group(2)) if m else (10 ** 6, part))
    return out


def lint(md: str, kind: str, template: Path | None, mandatory: dict, fs_md: str | None) -> tuple[list, list]:
    fails, warns = [], []
    secs = sections(md)
    body_text = COMMENT.sub("", md)
    oos_lines = [l for l in body_text.splitlines()
                 if any(fold(l).strip().lstrip("*_ ").startswith(p) for p in OUT_OF_SCOPE)]
    if len(oos_lines) > 1:
        fails.append("more than one out-of-scope line: write ONE")
    oos = oos_lines[0] if oos_lines else ""
    listed = set(re.findall(r"(?<![\d.])(\d+(?:\.\d+)*[a-z]?)(?=[\s.:,/]|$)", oos.split(":", 1)[-1])) if oos else set()

    present = {s["num"] for s in secs if s["num"]}
    tmpl = template_numbers(template) if template else {}
    if tmpl:
        missing = sorted(set(tmpl) - present, key=_num_key)
        # a missing parent covers its children: "2.1a" is not asked for when 2.1 is in the document and 2.1a is not
        not_listed = [m for m in missing if m not in listed and not any(m.startswith(l + ".") for l in listed)]
        if not_listed:
            fails.append("left out but not on the out-of-scope line: "
                         + ", ".join(f"{m} {tmpl[m]}" for m in not_listed[:8]))
        both = sorted(listed & present)
        if both:
            fails.append("on the out-of-scope line AND written: " + ", ".join(both))
        must = mandatory.get(kind, [])
        must_nums = {re.match(r"(\d+(?:\.\d+)*)", t).group(1) for t in must if re.match(r"\d", t)}
        gone = sorted(n for n in must_nums if n in tmpl and n not in present)
        if gone:
            fails.append("mandatory section left out: " + ", ".join(f"{n} {tmpl[n]}" for n in gone))
        if oos and not missing:
            warns.append("an out-of-scope line although nothing is left out")
    elif template is not None:
        warns.append(f"template not found ({template}): the out-of-scope check was not run")

    for s in secs:
        words = sum(len(l.split()) for l in s["body"] if l.strip())
        has_table = any(l.strip().startswith("|") for l in s["body"])
        if s["num"] and 0 < words <= 20 and not has_table and CLOSED_ONE_LINE.search(" ".join(s["body"])):
            fails.append(f"section {s['num']} is closed in one sentence: leave it out and put it on the out-of-scope line")

    for pat, what in BOILERPLATE:
        m = re.search(pat, body_text, re.I)
        if m:
            warns.append(f"boilerplate ({what}): '{asc(m.group(0))[:60]}'")

    if kind == "ts":
        cited = {m.group(0) for m in ID.finditer(body_text)}
        if fs_md is not None:
            rules = fs_rule_texts(fs_md)
            if rules and not cited:
                fails.append("the FS has FR/BR numbers and the TS cites none of them")
            copied = copied_rules(md, rules)
            if copied:
                fails.append("FS text copied into the TS (cite the number instead): " + ", ".join(copied[:10]))
        elif not cited:
            warns.append("no FR-/BR- reference in the TS (pass --fs to check against the FS)")
    return fails, warns


# ------------------------------------------------------------------ commands
def cmd_scope(a) -> int:
    table, budget, _ = load_budget()
    types = [t.strip() for t in a.type.split(",") if t.strip()]
    sc = scope_of(types, a.objects, table)
    print(f"scope      {sc}  ({'+'.join(types)}, {a.objects} objects)")
    print(f"budget     TS {budget[sc]['ts']} pages / FS {budget[sc]['fs']} pages")
    return 0


def cmd_check(a) -> int:
    table, budget, mandatory = load_budget()
    md_path = Path(a.md)
    md = md_path.read_text(encoding="utf-8")
    if a.scope:
        sc, why = a.scope, "given"
    elif a.type and a.objects is not None:
        types = [t.strip() for t in a.type.split(",") if t.strip()]
        sc, why = scope_of(types, a.objects, table), f"{'+'.join(types)}, {a.objects} objects"
    else:
        raise SystemExit("ERROR: give --scope, or --type and --objects")
    limit = budget[sc][a.kind]
    use_density(a.density)
    pages, how = count_pages(md, Path(a.rendered) if a.rendered else None)
    template = Path(a.template) if a.template else (None if a.no_template else TEMPLATES[a.kind])
    fs_md = Path(a.fs).read_text(encoding="utf-8") if a.fs else None
    fails, warns = lint(md, a.kind, template, mandatory, fs_md)

    print(asc(str(md_path)))
    print(f"  scope      {sc} ({why})")
    print(f"  pages      {pages:g} / {limit}  (counted by: {how})")
    over = pages > limit
    if over or a.verbose:
        # the sections an author shortens: every level-3 section with its deeper children,
        # and a level-2 section's own text above its first level-3 child
        totals, cur = [], None
        for s in sections(md):
            if s["level"] in (2, 3) or cur is None:
                cur = [s["title"], section_lines(s)]
                totals.append(cur)
            else:
                cur[1] += section_lines(s)
        whole = sum(t[1] for t in totals) or 1
        print("  longest sections:" if over else "  sections:")
        for title, w in sorted(totals, key=lambda t: -t[1])[: (5 if over else len(totals))]:
            print(f"    {100 * w / whole:5.1f}%  ~{w / PAGE_LINES:4.1f} p  {asc(title)[:70]}")
    for w in warns:
        print(f"  WARN  {w}")
    for f in fails:
        print(f"  FAIL  {asc(f)}")
    if over:
        print(f"  FAIL  {pages:g} pages, budget {limit} for a {sc} {a.kind.upper()}: shorten the sections above"
              " (nothing was cut automatically)")
    if a.json:
        print(json.dumps({"scope": sc, "pages": pages, "counted_by": how, "budget": limit,
                          "over": over, "fails": [asc(f) for f in fails], "warnings": [asc(w) for w in warns]}))
    ok = not over and not fails
    print("  OK" if ok else f"  {len(fails) + (1 if over else 0)} problem(s)")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scope", help="the scope and page budget for a WRICEF type and object count")
    s.add_argument("--type", required=True, help="WRICEF type; two types comma-separated")
    s.add_argument("--objects", type=int, required=True)
    c = sub.add_parser("check", help="count the rendered pages against the budget and lint the Markdown")
    c.add_argument("md", help="the document's Markdown (merged TS, or the FS)")
    c.add_argument("--kind", required=True, choices=("ts", "fs"))
    c.add_argument("--rendered", help="the rendered .docx or .pdf")
    c.add_argument("--scope", choices=SCOPES)
    c.add_argument("--type")
    c.add_argument("--objects", type=int)
    c.add_argument("--fs", help="the FS Markdown, to check the TS does not copy it")
    c.add_argument("--template", help="a customer template (doc_template:) in Markdown, instead of the kit's")
    c.add_argument("--no-template", action="store_true", help="customer template not in Markdown: skip the section check")
    c.add_argument("--verbose", action="store_true")
    c.add_argument("--density", choices=sorted(MODELS), default="spec",
                   help="the office-docx density the document was rendered with (FS/TS: spec); used by the estimate")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    return cmd_scope(a) if a.cmd == "scope" else cmd_check(a)


if __name__ == "__main__":
    sys.exit(main())
