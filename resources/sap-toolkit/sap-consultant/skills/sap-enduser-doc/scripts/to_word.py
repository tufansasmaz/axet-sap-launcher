#!/usr/bin/env python3
"""document.md -> the user guide as a Word file in the kit's house style (office-docx).

    py scripts/to_word.py work/<TASK>/document.md "<User-Guide folder>/<TCODE> - User Guide.docx" [--lang tr|en] [--force]

Why (2026-11-25): consultants hand user guides over as Word, in the same look as every
other kit document (FS, TS, test document). This skill printed only its own PDF, so the
Word file was made by hand once (QM083, 2026-11-21) and the next guide came out as a PDF
again. This script is that hand work, written down:

- the YAML front-matter goes (the cover shows the title; the metadata table is the PDF's),
  the text before it (the template's usage notes) and every <!-- comment --> go too;
- a ```mermaid block becomes the picture `render.js --diagrams` drew for it
  (<work>/word/diagrams/diagram-<n>.png); without that picture it is an error, never a
  silently missing flow;
- `> [!NOT]` / `[!IPUCU]` / `[!DIKKAT]` become a bold label in the quote;
- office-docx's build_docx.py renders it: eyebrow "Kullanıcı Dokümanı", the classification
  line and the contents, in the document's language.

Exit codes: 0 written, 1 a diagram picture missing or the renderer failed, 2 usage,
3 office-docx not found next to this plugin (incomplete kit install).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
# scripts -> sap-enduser-doc -> skills -> sap-consultant -> plugins
PLUGINS = HERE.parents[4]
BUILD_DOCX = PLUGINS / "office-tools" / "skills" / "office-docx" / "scripts" / "build_docx.py"
LANGUAGE = PLUGINS / "office-tools" / "lib" / "doc_language.json"
FALLBACK = {"eyebrow": {"tr": "Kullanıcı Dokümanı", "en": "User Guide"},
            "classification": {"tr": "Gizli — Müşteriye Özel", "en": "Confidential — Customer Restricted"}}
LABELS = {"tr": {"NOT": "Not", "IPUCU": "İpucu", "DIKKAT": "Dikkat"},
          "en": {"NOT": "Note", "IPUCU": "Tip", "DIKKAT": "Caution"}}


def split_front_matter(raw: str) -> tuple[dict[str, str], str]:
    """The lone '---' lines that open and close the front-matter; anything before the
    opener (the template's usage block) is dropped, like render.js does."""
    lines = raw.replace("\r\n", "\n").split("\n")
    try:
        start = lines.index("---")
        end = lines.index("---", start + 1)
    except ValueError:
        return {}, raw
    meta: dict[str, str] = {}
    for line in lines[start + 1:end]:
        m = re.match(r"^(\w+):\s*(.*)$", line)
        if m:
            meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return meta, "\n".join(lines[end + 1:])


def words(lang: str) -> tuple[str, str]:
    try:
        render = json.loads(LANGUAGE.read_text(encoding="utf-8"))["render"]
        eyebrow = render["eyebrow"].get("userguide", FALLBACK["eyebrow"])[lang]
        return eyebrow, render["classification"][lang]
    except (OSError, ValueError, KeyError):
        return FALLBACK["eyebrow"][lang], FALLBACK["classification"][lang]


def to_word_markdown(raw: str, diagrams: Path, lang: str = "tr") -> tuple[str, str, list[str]]:
    """(title, markdown for build_docx, missing diagram files)."""
    meta, body = split_front_matter(raw)
    title = meta.get("title") or meta.get("transaction") or "Kullanıcı Dokümanı"
    body = re.sub(r"<!--.*?-->\n?", "", body, flags=re.S)
    missing: list[str] = []
    count = 0

    def diagram(_m: re.Match) -> str:
        nonlocal count
        count += 1
        png = diagrams / f"diagram-{count}.png"
        if not png.is_file():
            missing.append(str(png))
        return f"![](word/diagrams/diagram-{count}.png)\n"   # relative to document_word.md

    body = re.sub(r"```mermaid\n.*?```\n?", diagram, body, flags=re.S)
    for key, label in LABELS[lang].items():
        body = re.sub(rf"^>\s*\[!{key}\]\s*$", f"> **{label}:**", body, flags=re.M)
    body = re.sub(r"\n{3,}", "\n\n", body).strip() + "\n"
    return title, f"# {title}\n\n{body}", missing


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("document", help="work/<TASK>/document.md")
    ap.add_argument("output", help="the .docx to write")
    ap.add_argument("--lang", choices=("tr", "en"), default="tr")
    ap.add_argument("--force", action="store_true", help="replace an existing .docx (hand edits are lost)")
    args = ap.parse_args(argv)

    doc = Path(args.document).resolve()
    if not doc.is_file():
        print(f"ERROR: {doc} not found", file=sys.stderr)
        return 2
    if not BUILD_DOCX.is_file():
        print(f"ERROR: office-docx not found at {BUILD_DOCX} -- the kit install is incomplete; "
              "run the kit update.", file=sys.stderr)
        return 3
    word_dir = doc.parent / "word"
    title, md, missing = to_word_markdown(doc.read_text(encoding="utf-8"), word_dir / "diagrams", args.lang)
    if missing:
        print("ERROR: the flow diagram picture is missing; run first:\n"
              f"  node scripts/render.js \"{doc}\" --diagrams \"{word_dir / 'diagrams'}\"\n"
              "missing: " + ", ".join(missing), file=sys.stderr)
        return 1
    word_md = doc.parent / "document_word.md"      # beside document.md: shots/ paths resolve
    word_md.write_text(md, encoding="utf-8")
    eyebrow, classification = words(args.lang)
    out = Path(args.output).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(BUILD_DOCX), "--input", str(word_md), "--output", str(out),
           "--title", title, "--eyebrow", eyebrow, "--classification", classification,
           "--lang", args.lang, "--toc", "on"] + (["--force"] if args.force else [])
    run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = "\n".join((run.stdout + run.stderr).strip().splitlines()[-4:])
    if run.returncode != 0:
        print(f"ERROR: build_docx failed ({run.returncode}):\n{tail}", file=sys.stderr)
        return 1
    print(tail or f"Word written to {out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
