#!/usr/bin/env python3
"""fs_revise.py - put the answers to an FS's open questions INTO the FS, and nothing else.

    py fs_revise.py plan  --fs <FS.docx> --answers <cevaplar.md> --changes <changes.json>
    py fs_revise.py apply --fs <FS.docx> --answers <cevaplar.md> --changes <changes.json> --author "Ad Soyad"

The answers sheet is `fsr.py answers`'s (first cell the item, last cell the answer). The changes are
written by the agent, one per place an answer belongs:

    [{"item": "NOTIFICATION.5", "find": "Mail alıcısı satış ofisinin sorumlusudur.", "how": "replace",
      "text": "Mail alıcısı satış ofisinin sorumlusudur; bulunamazsa satış müdürüne gider."},
     {"item": "G2",  "find": "BR-003", "how": "row", "cells": ["BR-004", "...", "..."]},
     {"item": "G2",  "find": "[Açık Konu] Yedek alıcı", "how": "drop"},
     {"item": "E1.3", "skip": "iş birimi sonra cevaplayacak"}]

how: replace (the found words become `text`) | after (a new paragraph below, same style; inside the
same cell in a table) | row (a new table row below the found row) | drop (remove an open-item line: a
paragraph that STARTS with its tag; the whole table row only when its other cells hold nothing but a
number, or with `"whole_row": true`).
`find` is copied from one paragraph of the document and must be in it once; `"nth": 2` picks among several.

Refused, before anything is written: an answered item no change handles, a change for an item nobody
answered, text not found, two changes on the same words, a change in a line another one drops, and a
value in the new text (a number, a technical name, an all-capitals word, a quoted text) that is
neither in the answers nor in the FS -- an answer goes in as given, never completed.
apply copies the previous version to work/edited/<time>/ first, changes the .docx in place with its
own formatting, does the same in the .md beside it, adds a row to the change history, and sets an
approved document back to draft. Exit: 0 ok | 1 refused | 2 io.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
TAG = re.compile(r"\[\s*(Varsayım|Açık Konu|Bağımlılık|Netleştirilmesi Gereken Nokta|Öneri|"
                 r"Assumption|Open Item|Dependency|To Confirm|Suggestion)\b", re.I)
# What an invented value looks like. FR-/BR-/TC- numbers are the document's own counting.
VALUE = re.compile(r"(?<![\w-])(?:\d[\d.,:/]*\d|\d|[A-Z][A-Z0-9_]*[0-9_/][A-Z0-9_/]*)(?![\w-])")
CAPITALS = re.compile(r"(?<![\w-])[A-ZÇĞİÖŞÜ]{3,}(?![\w-])")
QUOTED = re.compile(r"[\"“”„«]([^\"“”„«»]{2,})[\"“”»]")
OWN_NUMBER = re.compile(r"\b(?:FR|BR|TC)-\d+\b")
# What a row may hold beside its open item and still be nothing but that item: dashes, and in the
# FIRST cell its number (3, 3.1, AK-04, BR-004). 5000 or VA01 is content.
COUNTER = re.compile(r"[-–—]?|\d{1,2}(?:\.\d{1,2})*\.?|[A-ZÇĞİÖŞÜ]{1,4}-\d+")
NOTHING = re.compile(r"[-–—]?")
LEAD = " \u00a0*_`-•·>#0123456789.)("            # what may stand before a tag that starts its line
HOWS = ("replace", "after", "row", "drop")
CLOSED = re.compile(r"##\s+(Kapananlar|Closed)\b", re.I)      # fsr_answers.py writes this heading
DRAFT = {"onaylı": "Taslak", "approved": "Draft"}


class Refused(Exception):
    """One or more reasons the revision must not be written."""


def one(s: str) -> str:
    return " ".join(str(s or "").split())


def tagged(text: str) -> bool:
    """The line IS an open item: its tag comes first, not somewhere behind a rule."""
    return bool(TAG.match(text.lstrip(LEAD)))


def answers_of(text: str) -> dict[str, str]:
    """{item: answer} of the sheet's filled rows, without the section of closed ones. The answer is the
    last column; a `|` typed inside it is part of the answer, and a row that is short has none."""
    out, rows, width = {}, [], 0
    for ln in text.splitlines():
        if CLOSED.match(ln):
            break
        if not ln.strip().startswith("|"):
            continue
        inner = ln.strip()[1:]
        inner = inner[:-1] if inner.endswith("|") and not inner.endswith("\\|") else inner
        cells = [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", inner)]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            if rows:
                width = len(rows.pop())          # the header row
            continue
        if width and len(cells) > width:
            cells = [*cells[:width - 1], " / ".join(c for c in cells[width - 1:] if c)]
        elif len(cells) < width:
            continue
        rows.append(cells)
    for cells in rows:
        if len(cells) >= 2 and cells[0].strip("` ") and cells[-1]:
            out[cells[0].strip("` ")] = cells[-1]
    return out


def check_changes(changes: list[dict[str, Any]], answers: dict[str, str], fs_text: str) -> list[str]:
    """Every reason these changes would lose an answer or write something nobody said."""
    bad = []
    if not answers:
        bad.append("no answer in the sheet: nothing to write")
    handled = {str(c.get("item")) for c in changes}
    for item in answers:
        if item not in handled:
            bad.append(f"{item}: answered, but no change writes it (or say why with \"skip\")")
    source = one(f"{' '.join(answers.values())} {fs_text}")
    for n, c in enumerate(changes, 1):
        item, how = str(c.get("item") or "?"), c.get("how")
        where = f"change {n} ({item})"
        if c.get("skip"):
            continue
        if item not in answers:
            bad.append(f"{where}: nobody answered this item")
            continue
        if how not in HOWS:
            bad.append(f"{where}: how must be one of {', '.join(HOWS)}")
            continue
        if not one(c.get("find")):
            bad.append(f"{where}: find is empty")
        new = " ".join(map(str, c.get("cells") or [])) if how == "row" else str(c.get("text") or "")
        if how != "drop" and not new.strip():
            bad.append(f"{where}: no {'cells' if how == 'row' else 'text'}")
        if "\n" in new.strip():
            bad.append(f"{where}: one paragraph per change (the new text has a line break)")
        own = OWN_NUMBER.sub(" ", new)
        for text in sorted(set(map(one, QUOTED.findall(own)))):
            if text not in source:
                bad.append(f"{where}: the quoted text \"{text}\" is neither in the answers nor in the FS: ask, do not complete")
        for value in sorted({*VALUE.findall(own), *CAPITALS.findall(own)} - {"SAP"}):
            if not re.search(rf"(?<![\w]){re.escape(value)}(?![\w])", source):
                bad.append(f"{where}: \"{value}\" is neither in the answers nor in the FS: ask, do not complete")
    return bad


def locate(raw: str, find: str, skip: str = "") -> list[tuple[int, int]]:
    """(start, end) of `find` in `raw`, whitespace folded; `skip` characters (Markdown marks) ignored."""
    text, index, blank = [], [], True
    for i, ch in enumerate(raw):
        if ch in skip:
            continue
        if ch.isspace() or ch == "\u00a0":
            if not blank:
                text.append(" ")
                index.append(i)
            blank = True
            continue
        text.append(ch)
        index.append(i)
        blank = False
    want, joined, out, at = one("".join(c for c in find if c not in skip)), "".join(text), [], 0
    while want and (at := joined.find(want, at)) >= 0:
        out.append((index[at], index[at + len(want) - 1] + 1))
        at += len(want)
    return out


# --------------------------------------------------------------------------- Word

class WordDoc:
    def __init__(self, path: Path) -> None:
        from docx import Document
        self.doc = Document(str(path))
        self.body = self.doc.element.body

    def paragraphs(self) -> list[Any]:
        out = []
        for p in self.body.iter(f"{W}p"):
            if any(a.tag == FALLBACK for a in p.iterancestors()):
                continue
            style = p.find(f"{W}pPr/{W}pStyle")
            if style is None or not style.get(f"{W}val", "").upper().startswith("TOC"):
                out.append(p)
        return out

    @staticmethod
    def segments(p: Any) -> list[tuple[Any, str]]:
        """(w:t element, its text) in order; a tab or a break is a space nobody writes into."""
        out = []
        for el in p.iter(f"{W}t", f"{W}tab", f"{W}br"):
            owner = next((a for a in el.iterancestors(f"{W}p")), None)
            if owner is not p or any(a.tag == FALLBACK for a in el.iterancestors()):
                continue
            if el.tag == f"{W}t":
                out.append((el, el.text or ""))
            elif el.getparent().tag == f"{W}r":
                out.append((None, " "))
        return out

    def text(self, p: Any) -> str:
        return "".join(t for _, t in self.segments(p))

    def row_of(self, p: Any) -> Any:
        return next(p.iterancestors(f"{W}tr"), None)

    def context(self, p: Any) -> str:
        row = self.row_of(p)
        return one(self.text(p)) if row is None else " | ".join(self.cells(row))

    def cell_of(self, p: Any) -> tuple[list[Any], list[tuple[int, str]]]:
        """(the paragraphs of p's cell that carry text, the row's other cells with their column)."""
        mine = next(p.iterancestors(f"{W}tc"))
        return ([q for q in mine.iter(f"{W}p") if one(self.text(q))],
                [(i, one(" ".join(self.text(q) for q in tc.iter(f"{W}p"))))
                 for i, tc in enumerate(self.row_of(p).iterchildren(f"{W}tc")) if tc is not mine])

    def is_heading(self, p: Any) -> bool:
        ppr = p.find(f"{W}pPr")
        if ppr is None:
            return False
        style = ppr.find(f"{W}pStyle")
        by_id = {st.style_id: st.name for st in self.doc.styles} if style is not None else {}
        name = by_id.get(style.get(f"{W}val"), "") or "" if style is not None else ""
        return ppr.find(f"{W}outlineLvl") is not None or bool(re.match(r"(heading|title|başlık)", name, re.I))

    def places(self, find: str) -> list[tuple[Any, int, int]]:
        return [(p, a, b) for p in self.paragraphs() for a, b in locate(self.text(p), find)]

    def replace(self, p: Any, start: int, end: int, text: str) -> None:
        at, written = 0, False
        for el, t in self.segments(p):
            a, b = max(start - at, 0), min(end - at, len(t))
            if el is not None and a < b:
                el.text = t[:a] + ("" if written else text) + t[b:]
                el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                written = True
            at += len(t)

    def set_text(self, p: Any, text: str) -> None:
        """One run with the paragraph's first formatting, carrying `text`."""
        first = next((r for r in p.iter(f"{W}r")), None)
        rpr = copy.deepcopy(first.find(f"{W}rPr")) if first is not None and first.find(f"{W}rPr") is not None else None
        for child in list(p):
            if child.tag != f"{W}pPr":
                p.remove(child)
        run = p.makeelement(f"{W}r", {})
        if rpr is not None:
            run.append(rpr)
        t = run.makeelement(f"{W}t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
        t.text = text
        run.append(t)
        p.append(run)

    @staticmethod
    def _own_ids(el: Any) -> Any:
        """A copied paragraph or row must not carry the original's paragraph ids or revision marks."""
        for x in el.iter():
            for name in [n for n in x.attrib if n.endswith(("}paraId", "}textId"))]:
                del x.attrib[name]
        for trpr in el.iter(f"{W}trPr"):
            for x in [c for c in trpr if c.tag in (f"{W}ins", f"{W}del", f"{W}tblHeader")]:
                trpr.remove(x)
        return el

    def after(self, p: Any, text: str) -> Any:
        if self.is_heading(p):
            raise Refused(f"\"{one(self.text(p))[:80]}\" is a heading: a paragraph after it would be one too. "
                          f"Find the paragraph below it")
        new = self._own_ids(copy.deepcopy(p))
        self.set_text(new, text)
        for sect in p.findall(f"{W}pPr/{W}sectPr"):        # the section ends after the new paragraph now
            sect.getparent().remove(sect)
        p.addnext(new)
        return new

    def row_anchor(self, p: Any) -> Any:
        row = self.row_of(p)
        if row is None:
            raise Refused("the found text is not in a table")
        return row

    def row(self, row: Any, cells: list[str]) -> Any:
        tcs = list(row.iterchildren(f"{W}tc"))
        if len(tcs) != len(cells):
            raise Refused(f"the table has {len(tcs)} columns, the change gives {len(cells)}")
        if next(row.iter(f"{W}vMerge"), None) is not None:
            raise Refused("the row has vertically merged cells: add this row by hand in Word")
        new = self._own_ids(copy.deepcopy(row))
        for tc, value in zip(new.iterchildren(f"{W}tc"), cells):
            first = next(tc.iterchildren(f"{W}p"), None)
            if first is None:
                raise Refused("a cell of the row has no plain paragraph: add this row by hand in Word")
            self.set_text(first, str(value))
            for extra in [c for c in tc if c is not first and c.tag != f"{W}tcPr"]:
                tc.remove(extra)
        row.addnext(new)
        return new

    def drop(self, p: Any, whole_row: bool) -> None:
        row = self.row_of(p)
        if row is not None and (whole_row or len(self.cell_of(p)[0]) < 2):
            row.getparent().remove(row)
        else:
            p.getparent().remove(p)

    def undroppable(self, p: Any) -> str:
        if p.find(f"{W}pPr/{W}sectPr") is not None:
            return "a section of the document ends in this paragraph: remove the line by hand in Word"
        if any(next(p.iter(f"{W}{t}"), None) is not None for t in ("drawing", "pict", "object")):
            return "the paragraph holds a picture or an attachment: remove the line by hand in Word"
        if any(next(p.iter(f"{W}{t}"), None) is not None for t in ("br", "cr")):
            return (f"the paragraph goes on after a line break: \"{one(self.text(p))[:160]}\" -> take the open item "
                    f"out with replace")
        return ""

    def tables(self) -> list[tuple[list[str], list[Any]]]:
        """(header cells, body rows) of every table."""
        out = []
        for tbl in self.body.iter(f"{W}tbl"):
            rows = list(tbl.iterchildren(f"{W}tr"))
            if rows:
                out.append((self.cells(rows[0]), rows))
        return out

    def cells(self, row: Any) -> list[str]:
        return [one(" ".join(self.text(p) for p in tc.iter(f"{W}p"))) for tc in row.iterchildren(f"{W}tc")]

    def set_cell(self, row: Any, i: int, value: str) -> None:
        p = next(q for q in list(row.iterchildren(f"{W}tc"))[i].iter(f"{W}p") if one(self.text(q)))
        self.replace(p, 0, len(self.text(p)), value)

    def bytes(self) -> bytes:
        buf = io.BytesIO()
        self.doc.save(buf)
        return buf.getvalue()


# --------------------------------------------------------------------------- Markdown

class Part:
    """What a paragraph is in Word: one line, or one <br> part of one table cell."""

    def __init__(self, text: str, line: "Line") -> None:
        self.text, self.line = text, line


class Line:
    def __init__(self, raw: str) -> None:
        self.raw = raw
        self.is_row = raw.lstrip().startswith("|")
        self.is_rule = bool(re.fullmatch(r"\s*\|[\s:|-]+\|?\s*", raw))
        cells = re.split(r"(?<!\\)\|", raw.strip().strip("|")) if self.is_row else [raw]
        self.cells = [[Part(x.strip() if self.is_row else x, self)
                       for x in (re.split(r"<br\s*/?>", c) if self.is_row else [c])] for c in cells]

    def render(self) -> None:
        """Only a line that was changed is written anew."""
        if self.is_row:
            indent = self.raw[:len(self.raw) - len(self.raw.lstrip())]
            self.raw = indent + "| " + " | ".join("<br>".join(p.text for p in c) for c in self.cells) + " |"
        else:
            self.raw = self.cells[0][0].text


class MarkdownDoc:
    MARKS = "*`"

    def __init__(self, path: Path) -> None:
        raw = path.read_bytes().decode("utf-8-sig")
        self.nl = "\r\n" if "\r\n" in raw else "\n"
        self.lines = [Line(ln) for ln in raw.splitlines()]

    @staticmethod
    def _cell(text: str) -> str:
        return re.sub(r"(?<!\\)\|", r"\\|", text)

    def text(self, p: Part) -> str:
        return p.text

    def row_of(self, p: Part) -> Line | None:
        return p.line if p.line.is_row else None

    def context(self, p: Part) -> str:
        return " | ".join(self.cells(p.line)) if p.line.is_row else one(p.text)

    def cell_of(self, p: Part) -> tuple[list[Part], list[tuple[int, str]]]:
        mine = next(c for c in p.line.cells if any(q is p for q in c))
        return ([q for q in mine if one(q.text)],
                [(i, one(" ".join(q.text for q in c)).strip("*` ")) for i, c in enumerate(p.line.cells) if c is not mine])

    def places(self, find: str) -> list[tuple[Any, int, int]]:
        return [(p, a, b) for ln in self.lines if not ln.is_rule for c in ln.cells for p in c
                for a, b in locate(p.text, find, self.MARKS)]

    def replace(self, p: Part, start: int, end: int, text: str) -> None:
        p.text = p.text[:start] + (self._cell(text) if p.line.is_row else text) + p.text[end:]
        p.line.render()

    def after(self, p: Part, text: str) -> Part:
        if p.line.is_row:
            cell = next(c for c in p.line.cells if any(q is p for q in c))
            new = Part(self._cell(text), p.line)
            cell.insert(next(i for i, q in enumerate(cell) if q is p) + 1, new)
            p.line.render()
            return new
        if p.text.lstrip().startswith("#"):
            raise Refused(f"\"{one(p.text)[:80]}\" is a heading: find the paragraph below it")
        bullet = re.match(r"\s*(?:[-*+]|\d+[.)])\s+", p.text)        # a list line gets a list line, as in Word
        new_line = Line((bullet[0] if bullet else "") + text)
        at = self.lines.index(p.line) + 1
        self.lines[at:at] = [new_line] if bullet else [Line(""), new_line]
        return new_line.cells[0][0]

    def row_anchor(self, p: Part) -> Line:
        if not p.line.is_row:
            raise Refused("the found text is not in a table")
        return p.line

    def row(self, row: Line, cells: list[str]) -> Line:
        if len(row.cells) != len(cells):
            raise Refused(f"the table has {len(row.cells)} columns, the change gives {len(cells)}")
        at = self.lines.index(row) + 1
        if at < len(self.lines) and self.lines[at].is_rule:         # below the header: below its rule
            at += 1
        new = Line("| " + " | ".join(self._cell(str(c)) for c in cells) + " |")
        self.lines.insert(at, new)
        return new

    def drop(self, p: Part, whole_row: bool) -> None:
        if p.line.is_row and not whole_row and len(self.cell_of(p)[0]) > 1:
            cell = next(c for c in p.line.cells if any(q is p for q in c))
            cell[:] = [q for q in cell if q is not p]
            p.line.render()
        else:
            self.lines.remove(p.line)

    def undroppable(self, p: Part) -> str:
        if p.line.is_row:
            return ""
        at = self.lines.index(p.line) + 1
        below = self.lines[at].raw.strip() if at < len(self.lines) else ""
        goes_on = below and not tagged(below) and not re.match(r"(?:[-*+|#>]|\d+[.)]\s|<!--|```)", below)
        if goes_on or re.search(r"<br\s*/?>", p.text):
            return f"the paragraph goes on after a line break: \"{one(p.text + ' ' + below)[:160]}\""
        return ""

    def cells(self, row: Line) -> list[str]:
        return [one(" ".join(p.text for p in c).replace("\\|", "|")).strip("*` ") for c in row.cells]

    def tables(self) -> list[tuple[list[str], list[Any]]]:
        out: list[tuple[list[str], list[Any]]] = []
        rows: list[Any] = []
        for ln in [*self.lines, Line("")]:
            if ln.is_row:
                rows += [] if ln.is_rule else [ln]
            elif rows:
                out.append((self.cells(rows[0]), rows))
                rows = []
        return out

    def set_cell(self, row: Line, i: int, value: str) -> None:
        row.cells[i] = [Part(self._cell(value), row)]
        row.render()

    def bytes(self) -> bytes:
        return (self.nl.join(ln.raw for ln in self.lines) + self.nl).encode("utf-8")


# --------------------------------------------------------------------------- the revision

def low(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def next_version(v: str) -> str:
    m = re.search(r"(\d+)(?!.*\d)", v)
    return v[:m.start()] + str(int(m.group(1)) + 1).zfill(len(m.group(1))) + v[m.end():] if m else v


def _why_not_drop(doc: Any, c: dict[str, Any], p: Any) -> str:
    if not tagged(doc.text(p)):
        return (f"drop removes only a line that starts with an open-item tag: \"{one(doc.text(p))[:120]}\" "
                f"(take a tag out of a sentence with replace)")
    if doc.undroppable(p):
        return doc.undroppable(p)
    if doc.row_of(p) is not None and not c.get("whole_row"):
        same_cell, others = doc.cell_of(p)
        if len(same_cell) < 2 and any(not (COUNTER if i == 0 else NOTHING).fullmatch(o) for i, o in others):
            return (f"the whole table row would go with it: \"{doc.context(p)[:160]}\" -> \"whole_row\": true if "
                    f"that is meant, or replace the open item")
    return ""


def _clashes(doc: Any, found: list[tuple[dict[str, Any], Any, int, int, str]]) -> list[str]:
    """Changes that would undo each other."""
    bad = []
    for i, (c, p, a, b, where) in enumerate(found):
        for c2, p2, a2, b2, where2 in found[i + 1:]:
            if c["how"] == c2["how"] == "replace" and p is p2 and a < b2 and a2 < b:
                bad.append(f"{where2}: rewrites the same words as {where}: write both answers in ONE change "
                           f"(the other item gets \"skip\": \"with {c.get('item')}\")")
    for c, p, _a, _b, where in found:
        if c["how"] != "drop":
            continue
        row = doc.row_of(p)
        goes = row is not None and (c.get("whole_row") or len(doc.cell_of(p)[0]) < 2)
        for c2, p2, _a2, _b2, where2 in found:
            if c2 is c:
                continue
            hit = (doc.row_of(p2) is row and c2["how"] != "row") if goes else (p2 is p and c2["how"] in ("replace", "drop"))
            if hit:
                bad.append(f"{where2}: writes into the line {where} removes")
    return bad


def apply_changes(doc: Any, changes: list[dict[str, Any]], counts: dict[int, int] | None = None
                  ) -> tuple[list[tuple[str, str, str, str]], dict[int, int]]:
    """Apply to the document in memory; ([(item, how, before, after)], {change: places found}). Raises
    Refused with every reason. `counts` is the first document's: where "nth" picks one of several, the
    second document must have as many, or the same number would name another place."""
    found, bad, seen = [], [], {}
    for n, c in enumerate(changes, 1):
        if c.get("skip"):
            continue
        where = f"change {n} ({c.get('item')})"
        places = doc.places(str(c["find"]))
        nth = c.get("nth")
        seen[n] = len(places)
        if not places:
            bad.append(f"{where}: not in the document: \"{one(c['find'])[:120]}\"")
        elif nth is None and len(places) > 1:
            listed = "; ".join(f"{i}: {doc.context(p)[:90]}" for i, (p, _a, _b) in enumerate(places[:6], 1))
            bad.append(f"{where}: {len(places)} places, say which with \"nth\" -> {listed}")
        elif nth is not None and not 1 <= int(nth) <= len(places):
            bad.append(f"{where}: nth {nth}, but there are {len(places)} places")
        elif nth is not None and counts and counts.get(n) != len(places):
            bad.append(f"{where}: {len(places)} places here, {counts.get(n)} in the Word file")
        else:
            p, a, b = places[int(nth or 1) - 1]
            why = _why_not_drop(doc, c, p) if c["how"] == "drop" else ""
            if why:
                bad.append(f"{where}: {why}")
            else:
                found.append((c, p, a, b, where))
    bad += _clashes(doc, found)
    if bad:
        raise Refused("\n".join(bad))
    done, last = [], {}
    # Replaces first, the later position of a paragraph before the earlier, so offsets stay true.
    # Then rows and paragraphs, each below the one inserted before it at the same place; drops last.
    order = {"replace": 0, "row": 1, "after": 1, "drop": 2}
    for c, p, a, b, where in sorted(found, key=lambda x: (order[x[0]["how"]], -x[2] if x[0]["how"] == "replace" else 0)):
        how, before = c["how"], doc.context(p)
        try:
            if how == "replace":
                doc.replace(p, a, b, str(c["text"]).strip())
                after = doc.context(p)
            elif how == "after":
                last[id(p)] = doc.after(last.get(id(p), p), str(c["text"]).strip())
                after = str(c["text"])
            elif how == "row":
                anchor = doc.row_anchor(p)
                last[id(anchor)] = doc.row(last.get(id(anchor), anchor), [str(x) for x in c["cells"]])
                after = " | ".join(map(str, c["cells"]))
            else:
                row = doc.row_of(p)
                before = before if row is not None and (c.get("whole_row") or len(doc.cell_of(p)[0]) < 2) else one(doc.text(p))
                doc.drop(p, bool(c.get("whole_row")))
                after = ""
        except Refused as exc:
            raise Refused(f"{where}: {exc}") from None
        done.append((str(c["item"]), how, before, after))
    return done, seen


def _history_table(doc: Any) -> tuple[dict[str, int | None], list[Any]] | None:
    """The change history: a version, a description, and a date or a person. An interface table with a
    version column is not one."""
    best = None
    for head, rows in doc.tables():
        names = [low(h) for h in head]
        col = lambda *w: next((i for i, h in enumerate(names) if any(x in h for x in w)), None)  # noqa: E731
        cols = {"version": col("sürüm", "versiyon", "version", "revizyon no", "rev."),
                "what": col("açıklama", "description", "değişiklik", "change"),
                "date": col("tarih", "date"), "who": col("yazan", "author", "hazırlayan", "revize", "prepared")}
        filled = [r for r in rows[1:] if any(doc.cells(r))]
        if cols["version"] is None or cols["what"] is None or not filled:
            continue
        points = (cols["date"] is not None) + (cols["who"] is not None)
        last = doc.cells(filled[-1])
        if not points or len(last) != len(head) or not re.search(r"\d", last[cols["version"]]):
            continue
        if best is None or points > best[0]:
            best = (points, {**cols, "english": "description" in names[cols["what"]] or "change" in names[cols["what"]]}, filled)
    return best[1:] if best else None


def history(doc: Any, author: str, note: str, today: dt.date) -> str:
    """Add the change-history row; what was added, or '' when the document has no such table."""
    table = _history_table(doc)
    if not table:
        return ""
    col, filled = table
    last = doc.cells(filled[-1])
    cells = [""] * len(last)
    cells[col["version"]] = next_version(last[col["version"]])
    if col["date"] is not None:
        dotted = re.search(r"\d\.\d\d?\.\d{4}", last[col["date"]])
        cells[col["date"]] = today.strftime("%d.%m.%Y" if dotted else "%Y-%m-%d")
    if col["who"] is not None:
        cells[col["who"]] = author
    cells[col["what"]] = note or ("Answers to the open questions added" if col["english"] else "Açık soruların cevapları işlendi")
    try:
        doc.row(filled[-1], cells)
    except Refused:
        return ""
    return " | ".join(cells)


def back_to_draft(doc: Any) -> str:
    """An approved document that changed is a draft again."""
    for _head, rows in doc.tables():
        for row in rows:
            cells = doc.cells(row)
            if len(cells) == 2 and low(cells[0]).strip() in ("durum", "status") and low(cells[1]).strip() in DRAFT:
                new = DRAFT[low(cells[1]).strip()]
                doc.set_cell(row, 1, new)
                return f"{cells[1]} -> {new}"
    return ""


def revise(path: Path, changes: list[dict[str, Any]], author: str, note: str, counts: dict[int, int] | None = None
           ) -> tuple[bytes, list, list[str], dict[int, int]]:
    doc = MarkdownDoc(path) if path.suffix.lower() == ".md" else WordDoc(path)
    done, seen = apply_changes(doc, changes, counts)
    said = []
    if done:
        row = history(doc, author, note, dt.date.today())
        said.append(f"change history: {row}" if row else "no change-history table found: add the revision row by hand")
        status = back_to_draft(doc)
        if status:
            said.append(f"status: {status} (the change needs approval again)")
    return doc.bytes(), done, said, seen


def write_all(files: list[tuple[Path, bytes]], keep: Any) -> list[tuple[Path, Path]]:
    """All of them or none: a file open in Word is found before the first write, and a write that
    fails puts the others back."""
    for path, _new in files:
        with open(path, "r+b"):
            pass
    before = [(path, path.read_bytes(), keep(path)) for path, _new in files]
    try:
        for path, new in files:
            path.write_bytes(new)
    except OSError:
        for path, old, _kept in before:
            path.write_bytes(old)
        raise
    return [(path, kept) for path, _old, kept in before]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["plan", "apply"])
    ap.add_argument("--fs", required=True, help=".docx (its .md sibling follows) or .md")
    ap.add_argument("--answers", required=True, help="the answers sheet (fsr.py answers)")
    ap.add_argument("--changes", required=True, help="changes.json")
    ap.add_argument("--author", default="", help="who revises: a person's name (apply)")
    ap.add_argument("--note", default="", help="text of the change-history row")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import doc_guard  # noqa: E402
    import doc_text  # noqa: E402
    import docs_layout  # noqa: E402
    fs = Path(a.fs)
    if fs.suffix.lower() not in (".docx", ".md"):
        print("[FAIL] --fs must be a .docx or a .md (an old .doc: save it as .docx in Word first)")
        return 1
    try:
        answers = answers_of(Path(a.answers).read_text(encoding="utf-8-sig"))
        raw = json.loads(Path(a.changes).read_text(encoding="utf-8-sig"))
        changes = raw if isinstance(raw, list) else raw["changes"]
        bad = check_changes(changes, answers, doc_text.read_text(fs))
        doc_guard.check_text("\n".join(str(c.get("text") or " ".join(map(str, c.get("cells") or []))) for c in changes)
                             + f"\n{a.author}\n{a.note}", "the changes")
        if a.cmd == "apply" and not a.author.strip():
            bad.append("--author: the change history needs the person's name")
        if bad:
            raise Refused("\n".join(bad))
        data, done, said, seen = revise(fs, changes, a.author, a.note)
        sibling = fs.with_suffix(".md") if fs.suffix.lower() == ".docx" else None
        other = None
        if sibling and sibling.is_file():
            try:
                other = revise(sibling, changes, a.author, a.note, seen)[0]
            except Refused as exc:
                said.append(f"{sibling.name} was NOT changed, it reads differently from the Word file: "
                            f"{str(exc).splitlines()[0]}")
        if fs.suffix.lower() == ".md" and fs.with_suffix(".docx").is_file():
            said.append(f"{fs.with_suffix('.docx').name} beside it is NOT changed: give the .docx as --fs, or build it again")
    except (Refused, doc_guard.DocGuardError) as exc:
        for line in str(exc).splitlines():
            print(f"[FAIL] {line}")
        print("[FAIL] nothing was written")
        return 1
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"[FAIL] {type(exc).__name__}: {exc}")
        return 2
    for item, how, before, after in done:
        print(f"[{item}] {how}\n    - {before[:400]}\n    + {after[:400] or '(removed)'}")
    for c in changes:
        if c.get("skip"):
            print(f"[{c.get('item')}] left open: {c['skip']}")
    for s in said:
        print(f"[NOTE] {s}")
    if a.cmd == "plan":
        print(f"[PLAN] {len(done)} change(s); nothing written. Show them, then apply on a yes.")
        return 0
    if not done:
        print("[OK] every item is left open; nothing was written")
        return 0
    try:
        files = [(p, new) for p, new in ((fs, data), (sibling, other)) if p and new is not None]
        for path, kept in write_all(files, docs_layout.keep_copy):
            docs_layout.written(path)
            print(f"[OK] {path} (previous version: {kept})")
    except OSError as exc:
        print(f"[FAIL] {exc}: nothing was changed. Close the file in Word and run again")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
