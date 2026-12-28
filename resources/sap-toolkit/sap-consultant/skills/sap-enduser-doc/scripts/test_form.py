#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_form.py - one test run (tests.json) written into the CUSTOMER's own test form (.docx/.dotx).

    py test_form.py fill  --run work/tests.json --template <form.docx> --out <Test_X.docx> [--lang tr|en]
    py test_form.py check --template <form.docx>     # the placeholders a form carries, writes nothing
    py test_form.py fill --guide --run work/guide.json --template <form.docx> --out <X.docx>
    py test_form.py form --key user_guide_template   # FIRST: does the brief name a form, is it here?

--guide (2026-11-25, sap-enduser-doc): a project whose user guide IS its test form (the brief's
`user_guide_template:`) gets the same form filled from a guide file: cases and steps
as the guide describes them, nothing run. Each step's screenshot sits in its instruction cell,
under the text, at the cell's width. The result and
accept/reject columns stay empty for
the customer to fill, so no status is asked for or written, and an empty actual result is not
a warning. Screenshots must still exist on disk.

Used by test_report.py render --template; shared by abap-unit-test and process-test (the same
file in both skills, a test holds the copies equal). The kit's own document (test_report.py with
office-docx) stays the default; a project whose customer insists on its own form names it in the
brief (`test_template:`), and only the PAPER changes: the cases, the steps, the statuses and the
evidence are the same run file, checked the same way before anything is written.

A form becomes a template once, by hand, by putting placeholders where the values go. The page,
the header with its logo, the footer and every style stay the customer's.

  {{run.<key>}}      any top-level value of tests.json (title, jira, module, tcodes, date ...)
  {{case.<key>}}     a value of the case (id, ref, kind, description, precondition, expected,
                     actual, status, document); {{case.no}} its 1-based number,
                     {{case.status_label}} its status in the document's language
  {{step.<key>}}     a value of the step (no, action, input, tcode, expected, actual, status);
                     {{step.status_label}}, and {{step.shot}} the step's screenshot
  {{data.<key>}}     a value of one test_data entry (id, what, document, how, approved_by)
  {{approver.<key>}} a value of one approvers entry (role, name)

  {{#cases}} ... {{/cases}}   two paragraphs of their own: what lies between (paragraphs and
                              tables) is written once per case, in order
  a table row with {{step.}}  is written once per step of its case
  a table row with {{data.}}  once per test_data entry; with {{approver.}} once per approver

A placeholder whose value is missing is left empty and named on the console; a placeholder that
is not one of the forms above is refused (a typo would otherwise print nothing, silently).
Exit: 0 ok | 1 refused | 2 io.
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import re
import sys
import zipfile
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

PH = re.compile(r"\{\{\s*([#/]?)([a-z_]+)(?:\.([a-z_]+))?\s*\}\}")
SCOPES = ("run", "case", "step", "data", "approver")
ROW_SCOPES = {"step": "steps", "data": "test_data", "approver": "approvers"}
SHOT_WIDTH_CM = 9.0         # a picture's width when its cell's width is unknown
SHOT_MAX_HEIGHT_CM = 8.0    # a tall picture is capped so its step's row fits one landscape page


BRIEF_ASSETS = (".axet-code/brief-assets", ".claude/brief-assets")   # where the installer puts a brief's assets/


def resolve_template(path: Path) -> Path:
    """The form the brief names; the project's own copy first, else the one the brief ships.

    The brief names a path in the project (docs/_Project/Templates/<form>.docx), kept there by the
    project's SharePoint store -- which a consultant's machine may not sync, and then the guide
    had no form (2026-11-26). A brief that carries the form ships it as assets/<form>.tmpl
    (.tmpl: SharePoint rewrites a .docx); the installer copies it to <folder>/.axet-code/brief-assets/.
    A project copy wins, so a newer form the customer sends needs no kit release."""
    if path.is_file():
        return path
    starts = [Path.cwd(), *Path.cwd().parents, *path.parents]
    seen: set[Path] = set()
    for d in starts:
        if d in seen:
            continue
        seen.add(d)
        for host in BRIEF_ASSETS:
            cands = [d / host / (path.name + ".tmpl")]
            if (d / ".ntt-project.yaml").is_file():   # the project root: its system folders (dev/)
                cands += sorted(d.glob(f"*/{host}/{path.name}.tmpl"))
            for cand in cands:
                if cand.is_file():
                    return cand
    return path


def open_template(path: Path):
    """A python-docx Document from a .docx or .dotx (a .dotx differs only in its content type)."""
    from docx import Document
    raw = path.read_bytes()
    if path.suffix.lower() == ".dotx":
        src, out = zipfile.ZipFile(io.BytesIO(raw)), io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for item in src.infolist():
                data = src.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    data = data.replace(b"template.main+xml", b"document.main+xml")
                z.writestr(item, data)
        raw = out.getvalue()
    return Document(io.BytesIO(raw))


# ------------------------------------------------------------------ placeholders ----
def placeholders(doc) -> list[str]:
    """Every placeholder in the body, the headers and the footers, as written."""
    found = []
    for p in _all_paragraphs(doc):
        found += [m.group(0) for m in PH.finditer(p.text)]
    return found


def bad_placeholders(names: list[str]) -> list[str]:
    bad = []
    for raw in names:
        m = PH.fullmatch(raw)
        mark, scope, key = m.group(1), m.group(2), m.group(3)
        if mark:
            if scope != "cases" or key:
                bad.append(raw)
        elif scope not in SCOPES or not key:
            bad.append(raw)
    return sorted(set(bad))


def _all_paragraphs(doc):
    yield from _paragraphs_in(doc.element.body)
    for s in doc.sections:
        for part in (s.header, s.first_page_header, s.even_page_header,
                     s.footer, s.first_page_footer, s.even_page_footer):
            if part is not None and not part.is_linked_to_previous:
                yield from _paragraphs_in(part._element)


def _paragraphs_in(element, parent=None):
    """`parent` gives a paragraph its part, which a picture needs (the body or a header)."""
    from docx.text.paragraph import Paragraph
    for p in element.iter(_qn("w:p")):
        yield Paragraph(p, parent)


def _qn(tag: str) -> str:
    from docx.oxml.ns import qn
    return qn(tag)


# ------------------------------------------------------------------ values ----
def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return ", ".join(_text(x) for x in v)
    if isinstance(v, dict):
        return ", ".join(f"{k}: {_text(x)}" for k, x in v.items())
    return str(v)


class Ctx:
    """The values one paragraph can see: the run, and the case / step / row it sits in."""

    def __init__(self, run: dict, words: dict, base: Path, missing: set, parent=None):
        self.run, self.words, self.base, self.missing, self.parent = run, words, base, missing, parent
        self.scopes: dict[str, dict] = {"run": run}

    def child(self, **scopes) -> "Ctx":
        c = Ctx(self.run, self.words, self.base, self.missing, self.parent)
        c.scopes = {**self.scopes, **scopes}
        return c

    def value(self, scope: str, key: str) -> str:
        item = self.scopes.get(scope)
        if item is None:
            self.missing.add(f"{{{{{scope}.{key}}}}} (outside its block)")
            return ""
        if key == "status_label":
            st = str(item.get("status", ""))
            return self.words.get(st, st)
        v = item.get(key)
        if v in (None, ""):
            self.missing.add(f"{{{{{scope}.{key}}}}}")
            return ""
        return _text(v)


def _fill_paragraph(p, ctx: Ctx) -> None:
    """Replace the placeholders of one paragraph; {{step.shot}} becomes the picture."""
    text = "".join(r.text for r in p.runs)
    if "{{" not in text:
        return
    shot = None
    if re.search(r"\{\{\s*step\.shot\s*\}\}", text):
        step = ctx.scopes.get("step") or {}
        shot = step.get("shot")
        text = re.sub(r"\{\{\s*step\.shot\s*\}\}", "", text)
    new = PH.sub(lambda m: "" if m.group(1) else ctx.value(m.group(2), m.group(3) or ""), text)
    runs = p.runs
    if runs:
        runs[0].text = new
        for r in runs[1:]:
            r.text = ""
    elif new:
        p.add_run(new)
    if shot:
        _add_shot(p, shot, bool(new.strip()), ctx)


def _add_shot(p, shot: str, has_text: bool, ctx: Ctx) -> None:
    """The step's screenshot in the step's own cell, under its instruction.

    2026-11-26: a full-width row under the step was tried for a customer form and the customer
    asked for the manual's shape -- the picture in the instruction cell -- because the tester
    adds the actual result's picture to the same row. The picture takes the cell's width."""
    from docx.shared import Cm
    path = ctx.base / shot
    if not path.is_file():
        ctx.missing.add(f"screenshot {shot} (not on disk)")
        return
    from docx.image.image import Image
    width_cm = _cell_width_cm(p._p) or SHOT_WIDTH_CM
    # A tall picture is capped so its row, which may not split, fits a page. The size is read by
    # python-docx itself: the cap once read it through Pillow, which no kit requirement installs,
    # and without it the cap was skipped in silence (a user guide's pictures cut off, 2026-12-07).
    img = Image.from_file(str(path))
    w, h = img.px_width, img.px_height
    if w and width_cm * h / w > SHOT_MAX_HEIGHT_CM:
        width_cm = SHOT_MAX_HEIGHT_CM * w / h
    if has_text:   # a paragraph of its own under the instruction
        new_p = copy.deepcopy(p._p)
        for child in list(new_p):
            if child.tag != _qn("w:pPr"):
                new_p.remove(child)
        p._p.addnext(new_p)
        p = _paragraph(new_p, p._parent)
    _no_exact_line(p._p)
    p.add_run().add_picture(str(path), width=Cm(width_cm))


def _no_exact_line(p_el) -> None:
    """An exact line spacing shows a picture one line high: the picture's paragraph drops it."""
    sp = p_el.find(_qn("w:pPr") + "/" + _qn("w:spacing"))
    if sp is not None and sp.get(_qn("w:lineRule")) == "exact":
        for att in ("w:line", "w:lineRule"):
            sp.attrib.pop(_qn(att), None)


def _cell_width_cm(el) -> float | None:
    """The width of the table cell holding el, less its padding; None outside a cell."""
    tc = el
    while tc is not None and tc.tag != _qn("w:tc"):
        tc = tc.getparent()
    if tc is None:
        return None
    w = tc.find(_qn("w:tcPr") + "/" + _qn("w:tcW"))
    if w is None or w.get(_qn("w:type"), "dxa") != "dxa" or not (w.get(_qn("w:w")) or "").isdigit():
        return None
    return max(int(w.get(_qn("w:w"))) / 567.0 - 0.4, 3.0)   # twips -> cm




def _fill_element(el, ctx: Ctx) -> None:
    """Fill a paragraph or a table element: rows that repeat first, then every paragraph."""
    if el.tag == _qn("w:tbl"):
        _repeat_rows(el, ctx)
    for p in _paragraphs_in(el, ctx.parent) if el.tag != _qn("w:p") else [_paragraph(el, ctx.parent)]:
        _fill_paragraph(p, ctx)


def _paragraph(el, parent=None):
    from docx.text.paragraph import Paragraph
    return Paragraph(el, parent)


def _repeat_rows(tbl, ctx: Ctx) -> None:
    """A row that names {{step.}}, {{data.}} or {{approver.}} is written once per item."""
    for tr in list(tbl.iter(_qn("w:tr"))):
        text = "".join(t.text or "" for t in tr.iter(_qn("w:t")))
        scope = next((s for s in ROW_SCOPES if re.search(r"\{\{\s*" + s + r"\.", text)), None)
        if not scope:
            continue
        holder = ctx.scopes.get("case") if scope == "step" else ctx.run
        items = (holder or {}).get(ROW_SCOPES[scope]) or []
        parent = tr.getparent()
        for item in items:
            clone = copy.deepcopy(tr)
            # A row the form fixed at an exact height cut the screenshot and the text off at the
            # bottom (a customer form, 2026-11-25): a filled row grows with what it holds.
            for h in clone.iter(_qn("w:trHeight")):
                if h.get(_qn("w:hRule")) == "exact":
                    h.set(_qn("w:hRule"), "atLeast")
            tr.addprevious(clone)
            sub = ctx.child(**{scope: item})
            for p in _paragraphs_in(clone, ctx.parent):
                _fill_paragraph(p, sub)
            if scope == "step" and item.get("shot"):
                _cant_split(clone)   # the instruction and its picture on one page
        parent.remove(tr)


def _cant_split(tr) -> None:
    """Word moves the whole row to the next page rather than splitting it."""
    trpr = tr.find(_qn("w:trPr"))
    if trpr is None:
        trpr = tr.makeelement(_qn("w:trPr"), {})
        tr.insert(1 if tr.find(_qn("w:tblPrEx")) is not None else 0, trpr)
    if trpr.find(_qn("w:cantSplit")) is None:
        trpr.insert(0, trpr.makeelement(_qn("w:cantSplit"), {}))


def fill(run: dict, base: Path, template: Path, out: Path, words: dict) -> list[str]:
    """Write the run into the template; returns what was left empty (for the console)."""
    doc = open_template(template)
    bad = bad_placeholders(placeholders(doc))
    if bad:
        raise ValueError("unknown placeholders in the template: " + ", ".join(bad))
    missing: set = set()
    root = Ctx(run, words, base, missing, doc._body)
    body = doc.element.body
    children = list(body)
    start = next((i for i, el in enumerate(children) if _marker(el) == "#cases"), None)
    end = next((i for i, el in enumerate(children) if _marker(el) == "/cases"), None)
    if (start is None) != (end is None) or (start is not None and end < start):
        raise ValueError("{{#cases}} and {{/cases}} must both be there, in that order, each a paragraph of its own")
    if start is not None:
        block = children[start + 1:end]
        anchor = children[end]
        for n, case in enumerate(run.get("cases") or [], 1):
            cctx = root.child(case={**case, "no": n})
            for el in block:
                clone = copy.deepcopy(el)
                anchor.addprevious(clone)
                _fill_element(clone, cctx)
        for el in [children[start], *block, anchor]:
            body.remove(el)
    for el in list(body):
        if el.tag in (_qn("w:p"), _qn("w:tbl")):
            _fill_element(el, root)
    for s in doc.sections:
        for part in (s.header, s.first_page_header, s.even_page_header,
                     s.footer, s.first_page_footer, s.even_page_footer):
            if part is not None and not part.is_linked_to_previous:
                hctx = Ctx(run, words, base, missing, part)
                for p in _paragraphs_in(part._element, part):
                    _fill_paragraph(p, hctx)
    out.parent.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from doc_guard import save_checked   # no tool or AI name in a document; a ValueError, said as [FAIL]
    save_checked(doc, out)
    return sorted(missing)


def _marker(el) -> str | None:
    if el.tag != _qn("w:p"):
        return None
    text = "".join(t.text or "" for t in el.iter(_qn("w:t"))).strip()
    m = PH.fullmatch(text)
    return (m.group(1) + m.group(2)) if m and m.group(1) else None


BRIEF_FILES = ("CLAUDE.md", "AGENTS.md")


def brief_form(key: str, start: Path) -> tuple[str, Path | None]:
    """(the brief's value for key, the form's path from the project root) -- ("", None) when no
    brief up from start names one. The root is the folder with .ntt-project.yaml above dev/qa/prod,
    else the folder whose CLAUDE.md is the brief."""
    brief_dir = value = None
    for d in [start, *start.parents]:
        for name in BRIEF_FILES:
            f = d / name
            if not f.is_file():
                continue
            head = f.read_text(encoding="utf-8", errors="replace")
            if head.startswith("---"):
                block = head.split("---", 2)[1] if head.count("---") >= 2 else ""
                m = re.search(rf"(?m)^{re.escape(key)}:\s*(.+?)\s*$", block)
                if m:
                    brief_dir, value = d, m.group(1).strip().strip('"').strip("'")
                    break
        if value:
            break
    if not value:
        return "", None
    root = next((d for d in [brief_dir, *brief_dir.parents] if (d / ".ntt-project.yaml").is_file()), brief_dir)
    return value, root / value


def form_preflight(key: str) -> int:
    """Asked FIRST, before any analysis or capture (2026-11-26: the question came after 20 minutes
    of work). 0: no customer form, or the form is here; 2: the brief names one and it is nowhere."""
    value, path = brief_form(key, Path.cwd())
    if path is None:
        print(f"[OK] the brief names no {key}: the kit's own document is written")
        return 0
    found = resolve_template(path)
    if found.is_file():
        where = "the project's copy" if found == path else "the copy the brief ships"
        print(f"[OK] customer form ({where}): {found}")
        print(f"     pass --template \"{path}\" when filling")
        return 0
    print(f"[FAIL] the brief names {key}: {value}, and it is not on this machine ({path}).")
    print("       Ask NOW, before any work: put the form there / write the kit's own document / stop.")
    return 2


def main(argv: list[str]) -> int:
    if argv[:1] == ["form"]:
        fp = argparse.ArgumentParser(prog="test_form.py form")
        fp.add_argument("form")
        fp.add_argument("--key", default="user_guide_template", choices=["user_guide_template", "test_template"])
        return form_preflight(fp.parse_args(argv).key)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fill", "check"])
    ap.add_argument("--template", required=True)
    ap.add_argument("--run")
    ap.add_argument("--out")
    ap.add_argument("--lang", choices=["tr", "en"])
    ap.add_argument("--guide", action="store_true",
                    help="a user guide in the form: no statuses, the result columns left empty")
    a = ap.parse_args(argv)
    tpl = resolve_template(Path(a.template))
    if not tpl.is_file():
        print(f"[FAIL] template not found: {tpl} (neither in the project nor shipped with the brief)")
        return 2
    if tpl != Path(a.template):
        print(f"[INFO] the project has no copy of the form; using the one the brief ships: {tpl}")
    try:
        doc = open_template(tpl)
    except Exception as exc:  # noqa: BLE001 -- a file python-docx cannot open is a refusal, said plainly
        print(f"[FAIL] cannot open the template as Word: {exc}")
        return 2
    names = placeholders(doc)
    bad = bad_placeholders(names)
    if a.cmd == "check":
        print("placeholders: " + (", ".join(sorted(set(names))) or "none"))
        if bad:
            print("[FAIL] unknown: " + ", ".join(bad))
            return 1
        return 0
    if not a.run or not a.out:
        print("[FAIL] fill needs --run and --out")
        return 2
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_report as tr  # noqa: E402 -- the same folder; check, words and crops are its
    run_path = Path(a.run)
    run = tr.load(run_path)
    if a.guide:
        run, problems = guide_run(run, run_path.parent)
    else:
        problems = tr.check_run(run, run_path.parent)
    if problems:
        print(("[FAIL] the guide file is not complete:\n  " if a.guide else
               "[FAIL] the run file says more than was tested:\n  ") + "\n  ".join(problems))
        return 1
    lang = a.lang or run.get("lang") or "tr"
    try:
        left = fill(tr.trim_shots(run, run_path.parent), run_path.parent, tpl, Path(a.out),
                    {} if a.guide else tr.WORDS[lang])
    except ValueError as exc:
        print(f"[FAIL] {exc}")
        return 1
    if a.guide:   # the customer fills these on paper
        left = [m for m in left if ".actual}}" not in m]
    print(f"[OK] {a.out}")
    for m in left:
        print(f"[WARN] left empty: {m}")
    return 0


def guide_run(run: dict, base: Path) -> tuple[dict, list[str]]:
    """A guide file as the form needs it: statuses and results blank, every screenshot on disk."""
    bad: list[str] = []
    cases = run.get("cases") or []
    if not cases:
        bad.append("no cases: a guide in this form is its scenarios")
    out = {**run, "cases": []}
    for c in cases:
        steps = []
        for st in c.get("steps") or []:
            if not str(st.get("action", "")).strip():
                bad.append(f"{c.get('id', '?')} step {st.get('no', '?')}: no instruction")
            shot = st.get("shot")
            if shot and not (base / shot).is_file():
                bad.append(f"{c.get('id', '?')} step {st.get('no', '?')}: screenshot not found: {shot}")
            steps.append({**st, "status": "", "actual": ""})
        # 2026-11-25: a made-up filter gave an empty result and "uydurma" reached the customer.
        if re.search(r"(?i)uydurma|made.?up|dummy", json.dumps(c, ensure_ascii=False)):
            bad.append(f"{c.get('id', '?')}: says 'uydurma'/made-up: a guide shows real values that return data")
        if not steps:
            bad.append(f"{c.get('id', '?')}: no steps")
        out["cases"].append({**c, "status": "", "actual": "", "steps": steps})
    for d in run.get("test_data") or []:
        if re.search(r"(?i)uydurma|made.?up|dummy", json.dumps(d, ensure_ascii=False)):
            bad.append(f"test_data {d.get('what', '?')}: says 'uydurma'/made-up: show the values the pictures show")
    return out, bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
