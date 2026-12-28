#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_report.py - one test run (tests.json + screenshots) -> the house test document (.md, .docx).

    py test_report.py check  --run work/tests.json             # validate only, writes nothing
    py test_report.py render --run work/tests.json --out "docs/Test/<Module>/<development>/Test_ZSD_RAPOR.docx" [--lang tr|en]

Shared by abap-unit-test and process-test (the same file in both skills; a test holds the two
copies equal). The run file is the format in references/TEST_CASES.md: test cases with an ID,
the FS/TS reference, the expected result, and what happened -- unit results from adt_unit_test,
process steps with the screenshot of each. One file, so a technical and a process run of the
same development can be merged into one document by case ID.

What the check refuses, because each makes a test document that says more than was tested:
  - a case or step whose status is not PASSED / FAILED / BLOCKED / NOT RUN
  - a PASSED case with no expected result (passed against what?)
  - a PASSED case with no evidence at all (no unit result, no step, no screenshot)
  - a screenshot that is not on disk
  - a case marked PASSED while one of its steps FAILED
  - test data created for the test without its document number or without who approved it
    in chat, and a case pointing at test data that is not listed
The document itself is written by office-docx's build_docx.py (the house Word theme), found
next to this skill when installed, or given with --build-docx. Exit: 0 ok | 1 refused | 2 io.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

STATUSES = ("PASSED", "FAILED", "BLOCKED", "NOT RUN")

# The fixed words of the document. They are a COPY of the master
# (plugins/office-tools/lib/doc_language.json, table "test", render.eyebrow.test);
# scripts/test_doc_language.py holds this dict equal to it. Change the master, not this.
WORDS = {
    "tr": {
        "title": "Test Dokümanı", "control": "Doküman Kontrolü", "scope": "Test Kapsamı",
        "env": "Test Ortamı", "cases": "Test Vakaları", "unit": "Teknik Test Sonuçları",
        "process": "Süreç Testi Adımları ve Kanıtlar", "findings": "Bulgular", "conclusion": "Değerlendirme",
        "approval": "Onay", "id": "Vaka No", "ref": "Referans", "desc": "Açıklama",
        "expected": "Beklenen Sonuç", "actual": "Gerçekleşen Sonuç", "status": "Durum",
        "evidence": "Kanıt", "step": "Adım", "action": "İşlem", "input": "Girilen Değer",
        "unit_method": "Test Sınıfı / Yöntem", "coverage": "Kapsam", "system": "Sistem",
        "client": "İstemci", "object": "Nesne", "transport": "Transport", "tester": "Test Eden",
        "date": "Tarih", "name": "Ad Soyad", "role": "Rol", "signature": "İmza",
        "PASSED": "GEÇTİ", "FAILED": "KALDI", "BLOCKED": "ENGELLENDİ", "NOT RUN": "ÇALIŞTIRILMADI",
        "document": "Oluşturulan belge", "total": "Toplam",
        "test_data": "Test Verisi", "precondition": "Ön Koşul", "doc_no": "Belge No",
        "how": "Nasıl Oluşturuldu", "approved_by": "Onaylayan", "used_by": "Kullanan Vakalar",
        "created": "Testte oluşturuldu", "existing": "Var olan",
        "no_test": "Testi Olmayan Gereksinimler", "requirement": "Gereksinim",
        "eyebrow": "Test Dokümanı",
    },
    "en": {
        "title": "Test Document", "control": "Document Control", "scope": "Test Scope",
        "env": "Test Environment", "cases": "Test Cases", "unit": "Technical Test Results",
        "process": "Process Test Steps and Evidence", "findings": "Findings", "conclusion": "Assessment",
        "approval": "Approval", "id": "Case ID", "ref": "Reference", "desc": "Description",
        "expected": "Expected Result", "actual": "Actual Result", "status": "Status",
        "evidence": "Evidence", "step": "Step", "action": "Action", "input": "Input",
        "unit_method": "Test Class / Method", "coverage": "Coverage", "system": "System",
        "client": "Client", "object": "Object", "transport": "Transport", "tester": "Tested By",
        "date": "Date", "name": "Name", "role": "Role", "signature": "Signature",
        "PASSED": "PASSED", "FAILED": "FAILED", "BLOCKED": "BLOCKED", "NOT RUN": "NOT RUN",
        "document": "Document created", "total": "Total",
        "test_data": "Test Data", "precondition": "Precondition", "doc_no": "Document No",
        "how": "How Created", "approved_by": "Approved By", "used_by": "Used By Cases",
        "created": "Created for the test", "existing": "Existing",
        "no_test": "Requirements Without a Test", "requirement": "Requirement",
        "eyebrow": "Test Document",
    },
}
CLASSIFICATION = {"tr": "Gizli — Müşteriye Özel", "en": "Confidential — Customer Restricted"}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check_run(run: dict, base: Path) -> list[str]:
    """Every reason the run would make a document that claims more than was tested."""
    bad: list[str] = []
    cases = run.get("cases") or []
    if not cases:
        bad.append("no test cases")
    seen = set()
    for c in cases:
        cid = c.get("id") or "?"
        if cid in seen:
            bad.append(f"{cid}: duplicate case ID")
        seen.add(cid)
        st = c.get("status", "NOT RUN")
        if st not in STATUSES:
            bad.append(f"{cid}: status '{st}' is not one of {', '.join(STATUSES)}")
        steps = c.get("steps") or []
        for s in steps:
            sst = s.get("status", "NOT RUN")
            if sst not in STATUSES:
                bad.append(f"{cid} step {s.get('no', '?')}: status '{sst}' unknown")
            shot = s.get("shot")
            if shot and not (base / shot).is_file():
                bad.append(f"{cid} step {s.get('no', '?')}: screenshot not found: {shot}")
        if st == "PASSED":
            if not (c.get("expected") or "").strip():
                bad.append(f"{cid}: PASSED with no expected result")
            if not any(str(x.get("actual") or "").strip() for x in (c, *steps)):
                bad.append(f"{cid}: PASSED with no actual result")
            has_unit = bool(c.get("unit"))
            has_steps = any(s.get("status") == "PASSED" for s in steps)
            if not (has_unit or has_steps or c.get("evidence")):
                bad.append(f"{cid}: PASSED with no evidence (no unit result, no passed step)")
            if any(s.get("status") == "FAILED" for s in steps):
                bad.append(f"{cid}: PASSED while one of its steps FAILED")
    # Test data: what each case stood on. A document the test CREATED is a write the
    # person approved in chat -- the record says who and the number, so it can be found
    # and reversed. One that already existed needs its number only.
    td_ids = set()
    for t in run.get("test_data") or []:
        tid = t.get("id") or "?"
        td_ids.add(tid)
        if not str(t.get("document", "")).strip():
            bad.append(f"{tid}: test data without a document number")
        if t.get("created_by_test") and not str(t.get("approved_by", "")).strip():
            bad.append(f"{tid}: created for the test but no approved_by (who said yes in chat?)")
    for c in cases:
        for ref in c.get("test_data") or []:
            if ref not in td_ids:
                bad.append(f"{c.get('id', '?')}: uses test data {ref}, which is not listed")
    return bad


def doubts(run: dict) -> list[str]:
    """What does not refuse the document but does not fit its status words either."""
    out = []
    cases = run.get("cases") or []
    for c in cases:
        left = [str(s.get("no", "?")) for s in c.get("steps") or [] if s.get("status", "NOT RUN") in ("BLOCKED", "NOT RUN")]
        if c.get("status") == "PASSED" and left:
            out.append(f"{c.get('id', '?')}: PASSED, but step {', '.join(left)} was not run")
    unit = run.get("unit_run") or {}
    try:
        broken = int(unit.get("failed") or 0) + int(unit.get("errors") or 0)
    except (TypeError, ValueError):
        broken = 0
    if broken and not any(c.get("status") == "FAILED" for c in cases if c.get("unit")):
        out.append(f"unit_run has {broken} failed test(s), but no unit case is FAILED")
    return out


def untested(run: dict) -> list[str]:
    """FR/BR numbers of the FS that no case cites (only a run started with test_seed.py has them)."""
    if not run.get("requirements"):
        return []
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_seed  # noqa: E402
    return test_seed.without_test(run)


def _cell(v) -> str:
    return str(v if v is not None else "").replace("|", "\\|").replace("\n", " ").strip() or "—"


def render_md(run: dict, lang: str) -> str:
    w = WORDS[lang]
    cases = run.get("cases") or []
    out = [f"# {run.get('title') or w['title']}", ""]
    out += [f"## {w['control']}", "", f"| | |", "|---|---|"]
    for key, label in (("system", "system"), ("client", "client"), ("object", "object"),
                       ("transport", "transport"), ("tested_by", "tester"), ("date", "date")):
        if run.get(key):
            out.append(f"| {w[label]} | {_cell(run[key])} |")
    out.append("")
    if run.get("scope"):
        out += [f"## {w['scope']}", "", run["scope"].strip(), ""]

    tdata = run.get("test_data") or []
    if tdata:
        out += [f"## {w['test_data']}", "",
                f"| {w['id']} | {w['desc']} | {w['doc_no']} | {w['how']} | {w['approved_by']} | {w['used_by']} |",
                "|---|---|---|---|---|---|"]
        for t in tdata:
            used = ", ".join(c.get("id", "") for c in cases if t.get("id") in (c.get("test_data") or []))
            origin = w["created"] if t.get("created_by_test") else w["existing"]
            out.append(f"| {_cell(t.get('id'))} | {_cell(t.get('what'))} | {_cell(t.get('document'))} | "
                       f"{_cell(t.get('how') or origin)} | {_cell(t.get('approved_by'))} | {_cell(used)} |")
        out.append("")

    counts = {s: sum(1 for c in cases if c.get("status", "NOT RUN") == s) for s in STATUSES}
    out += [f"## {w['cases']}", "",
            f"| {w['id']} | {w['ref']} | {w['desc']} | {w['expected']} | {w['actual']} | {w['status']} |",
            "|---|---|---|---|---|---|"]
    for c in cases:
        out.append(f"| {_cell(c.get('id'))} | {_cell(c.get('ref'))} | {_cell(c.get('description'))} | "
                   f"{_cell(c.get('expected'))} | {_cell(c.get('actual'))} | {w[c.get('status', 'NOT RUN')]} |")
    out += ["", f"**{w['total']}:** {len(cases)} — " +
            " · ".join(f"{w[s]} {n}" for s, n in counts.items() if n), ""]

    missing = untested(run)
    if missing:
        out += [f"## {w['no_test']}", "", f"| {w['ref']} | {w['requirement']} |", "|---|---|"]
        out += [f"| {n} | {_cell(run['requirements'][n])} |" for n in missing] + [""]

    unit = run.get("unit_run")
    unit_cases = [c for c in cases if c.get("unit")]
    if unit or unit_cases:
        out += [f"## {w['unit']}", ""]
        if unit:
            out += [f"| {w['object']} | {w['PASSED']} | {w['FAILED']} | {w['coverage']} |", "|---|---|---|---|",
                    f"| {_cell(unit.get('object'))} | {_cell(unit.get('passed'))} | "
                    f"{_cell((unit.get('failed') or 0) + (unit.get('errors') or 0))} | {_cell(unit.get('coverage'))} |", ""]
        if unit_cases:
            out += [f"| {w['id']} | {w['unit_method']} | {w['status']} |", "|---|---|---|"]
            for c in unit_cases:
                u = c["unit"]
                out.append(f"| {_cell(c.get('id'))} | {_cell(u.get('class'))} → {_cell(u.get('method'))} | "
                           f"{w[c.get('status', 'NOT RUN')]} |")
            out.append("")
        for a in (unit or {}).get("alerts") or []:
            out.append(f"- {_cell(a.get('title') or a.get('message'))}")
        out.append("")

    proc = [c for c in cases if c.get("steps")]
    if proc:
        out += [f"## {w['process']}", ""]
        for c in proc:
            out += [f"### {c.get('id')} — {c.get('description', '')}".rstrip(" —"), ""]
            if c.get("precondition"):
                out += [f"**{w['precondition']}:** {c['precondition']}"
                        + (f" ({', '.join(c['test_data'])})" if c.get("test_data") else ""), ""]
            if c.get("document"):
                out += [f"**{w['document']}:** {c['document']}", ""]
            out += [f"| {w['step']} | {w['action']} | {w['input']} | {w['expected']} | {w['actual']} | {w['status']} |",
                    "|---|---|---|---|---|---|"]
            for s in c["steps"]:
                out.append(f"| {_cell(s.get('no'))} | {_cell(s.get('action'))} | {_cell(s.get('input'))} | "
                           f"{_cell(s.get('expected'))} | {_cell(s.get('actual'))} | {w[s.get('status', 'NOT RUN')]} |")
            out.append("")
            for s in c["steps"]:
                if s.get("shot"):
                    out += [f"**{w['step']} {s.get('no')}** — {s.get('action', '')}", "",
                            f"![{w['step']} {s.get('no')}]({s['shot']})", ""]

    if run.get("findings"):
        out += [f"## {w['findings']}", ""] + [f"- {f}" for f in run["findings"]] + [""]
    if run.get("conclusion"):
        out += [f"## {w['conclusion']}", "", run["conclusion"].strip(), ""]
    out += [f"## {w['approval']}", "", f"| {w['role']} | {w['name']} | {w['date']} | {w['signature']} |",
            "|---|---|---|---|"]
    for a in run.get("approvers") or [{}, {}]:
        out.append(f"| {_cell(a.get('role'))} | {_cell(a.get('name'))} | | |")
    return "\n".join(out).rstrip() + "\n"


def trim_shots(run: dict, base: Path) -> dict:
    """A copy of the run whose screenshots are cropped to what is on screen.

    A WebGUI shot is the whole 1440x900 window; a report output fills its top tenth, and
    on the page the values came out too small to read (NS4, 2026-11-16). The crop keeps
    everything that differs from the background colour of the lower right corner, plus a
    margin, so the SAP header stays and the empty canvas goes. The originals are not
    touched (evidence); the crops go to <run folder>/_doc/. Without Pillow the originals
    are used as they are.
    """
    try:
        from PIL import Image
    except ImportError:
        return run
    out_dir = base / "_doc"
    out_dir.mkdir(exist_ok=True)
    new = json.loads(json.dumps(run))
    for c in new.get("cases") or []:
        for s in c.get("steps") or []:
            if not s.get("shot"):
                continue
            im = Image.open(base / s["shot"]).convert("RGB")
            cut = content_bottom(im)
            if cut:
                im = im.crop((0, 0, content_right(im, cut), cut))
            dst = out_dir / Path(s["shot"]).name
            im.save(dst)
            s["shot"] = f"_doc/{dst.name}"
    return new


def content_right(im, bottom: int) -> int:
    """Right edge of what is on the screen below the header, never narrower than half.

    The header bar spans the window (system and client sit at its far right; the
    document's control table carries them), the fields and the list sit on the left.
    """
    w, h = im.size
    top = int(h * 0.10)
    if bottom <= top:
        return w
    small = im.convert("L").crop((0, top, w, bottom)).resize((max(1, w // 8), max(1, (bottom - top) // 8)))
    sw, sh = small.size
    px = small.load()
    right = 0
    for y in range(sh):
        row = [px[x, y] for x in range(sw)]
        bgv = max(set(row), key=row.count)
        for x in range(sw - 1, -1, -1):
            if abs(row[x] - bgv) > 12:
                right = max(right, x)
                break
    return min(w, max(w // 2, (right + 6) * 8))


def content_bottom(im) -> int | None:
    """Where the screen's content ends: the first long run of empty rows below the header.

    A row is empty when almost all of it is one colour. The footer bar (the WebGUI
    'Execute' button) sits below such a run and is dropped with it -- it is not evidence.
    None when there is no such run (a full list): the shot is kept whole.
    """
    small = im.convert("L").resize((max(1, im.size[0] // 8), max(1, im.size[1] // 8)))
    w, h = small.size
    px = small.load()
    empty = []
    for y in range(h):
        row = [px[x, y] for x in range(w)]
        top = max(set(row), key=row.count)
        empty.append(sum(1 for v in row if abs(v - top) > 12) <= max(1, w // 400))
    start, run_len = int(h * 0.12), 0
    for y in range(start, h):
        run_len = run_len + 1 if empty[y] else 0
        if run_len >= int(h * 0.12):
            first = y - run_len + 1
            return min(im.size[1], (first + 3) * 8)
    return None


def find_build_docx(given: str | None) -> Path | None:
    here = Path(__file__).resolve()
    candidates = [Path(given)] if given else []
    candidates += [here.parents[2] / "office-docx" / "scripts" / "build_docx.py",          # installed, flat
                   here.parents[4] / "office-tools" / "skills" / "office-docx" / "scripts" / "build_docx.py"]  # repo
    return next((c for c in candidates if c.is_file()), None)


def say_kept(kept: Path | None) -> None:
    if kept:
        print(f"[NOTE] the document was edited after the last render; that version is kept: {kept}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "render"])
    ap.add_argument("--run", required=True, help="tests.json (paths of screenshots relative to it)")
    ap.add_argument("--out", help="render: the .docx to write (the .md goes beside it)")
    ap.add_argument("--lang", choices=["tr", "en"], help="default: the run's lang, else tr")
    ap.add_argument("--build-docx", help="path of office-docx's build_docx.py, if not found by itself")
    ap.add_argument("--template", help="render: the customer's own test form (.docx/.dotx with placeholders, "
                                       "brief: test_template:) instead of the house document; see test_form.py")
    a = ap.parse_args(argv)

    path = Path(a.run)
    try:
        run = load(path)
    except (OSError, ValueError) as exc:
        print(f"[FAIL] cannot read {path}: {exc}")
        return 2
    bad = check_run(run, path.parent)
    for b in bad:
        print(f"[FAIL] {b}")
    if bad:
        print(f"[FAIL] {len(bad)} problem(s): the document would claim more than was tested. Fix tests.json.")
        return 1
    print(f"[OK] {len(run['cases'])} case(s) consistent")
    for n in untested(run):
        print(f"[WARN] no test for {n}: {run['requirements'][n]}")
    for d in doubts(run):
        print(f"[WARN] {d}")
    if a.cmd == "check":
        return 0
    if not a.out:
        print("[FAIL] render needs --out <file.docx>")
        return 1
    lang = a.lang or run.get("lang") or "tr"
    out = Path(a.out)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import docs_layout  # noqa: E402
    if a.template:
        # The customer's own form (brief: test_template:). Same run, same check above; only the
        # paper is theirs. test_form.py sits beside this file in both skills.
        import test_form  # noqa: E402
        tpl = test_form.resolve_template(Path(a.template))
        if not tpl.is_file():
            print(f"[FAIL] template not found: {tpl} (neither in the project nor shipped with the brief)")
            return 2
        if tpl != Path(a.template):
            print(f"[INFO] the project has no copy of the form; using the one the brief ships: {tpl}")
        kept = docs_layout.keep_edited(out)
        try:
            left = test_form.fill(trim_shots(run, path.parent), path.parent, tpl, out, WORDS[lang])
        except ValueError as exc:
            print(f"[FAIL] {exc}")
            return 1
        docs_layout.written(out)
        say_kept(kept)
        for m in left:
            print(f"[WARN] left empty: {m}")
        print(f"[OK] {out} ({out.stat().st_size} bytes), on the customer's form {tpl.name}")
        return 0
    md = out.with_suffix(".md")
    # The markdown sits next to tests.json so the screenshot paths stay relative to it.
    md_src = path.parent / md.name
    md_src.write_text(render_md(trim_shots(run, path.parent), lang), encoding="utf-8")
    bd = find_build_docx(a.build_docx)
    if not bd:
        print(f"[WARN] office-docx not found; markdown written to {md_src}. Run build_docx.py on it "
              f"with --eyebrow \"{WORDS[lang]['eyebrow']}\" --lang {lang}.")
        return 2
    cmd = [sys.executable, str(bd), "--input", str(md_src), "--output", str(out),
           "--eyebrow", WORDS[lang]["eyebrow"], "--classification", CLASSIFICATION[lang], "--lang", lang, "--force"]
    kept = docs_layout.keep_edited(out)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    sys.stdout.write(r.stdout[-1500:])
    if r.returncode != 0 or not out.is_file():
        print(f"[FAIL] build_docx exit {r.returncode}: {r.stderr[-800:]}")
        return 2
    docs_layout.written(out)
    say_kept(kept)
    print(f"[OK] {out} ({out.stat().st_size} bytes); source {md_src}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
