#!/usr/bin/env python3
"""
render_pdf.py — Render a single Functional Specification markdown file to a branded PDF
via the office-pdf skill.

Usage:
    python render_pdf.py <fs_markdown_file> [output_pdf] [title]

Arguments:
    fs_markdown_file  The FS markdown to render.
    output_pdf        Optional: output PDF path (defaults to the .md path with .pdf suffix).
    title             Optional: PDF title (default: the document's own leading `# ...` line).

Examples:
    python render_pdf.py "docs/PP007 SAP-1234 MRP/FS/PP007-FS.md"
    python render_pdf.py "docs/PP007 SAP-1234 MRP/FS/PP007-FS.md" "docs/PP007 SAP-1234 MRP/FS/PP007-FS.pdf" "PP007 - Fonksiyonel Spesifikasyon"

It resolves office-pdf's md_to_pdf.py automatically for this repo's layout:
  - real repo clone:  <repo>/office-tools/skills/office-pdf/scripts/md_to_pdf.py
  - installed sibling: .axet-code/skills/office-pdf/scripts/md_to_pdf.py
Override with the OFFICE_PDF_SCRIPT environment variable.
"""

import os
import sys
import subprocess

# The console on a Turkish Windows machine is cp1254. Anything printed that is
# not plain ASCII kills the process there -- including text this file never sees
# in its own source, because a Turkish path or object name arrives through a
# variable. The work is finished by then, so the output lands on disk and the
# consultant still reads a traceback and reports the tool as broken.
# See scripts/test_skill_scripts.py for the three times this was found and
# locally fixed before it was made an invariant.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

_HERE = os.path.dirname(os.path.abspath(__file__))


def _office_pdf_candidates():
    """Candidate locations for office-pdf's md_to_pdf.py, most-specific first."""
    rel = os.path.join("office-pdf", "scripts", "md_to_pdf.py")
    cands = [
        # Repo clone / NTT cache: sap-specs/skills/fs-generator/scripts -> repo root -> office-tools/...
        os.path.normpath(os.path.join(
            _HERE, "..", "..", "..", "..",
            "office-tools", "skills", "office-pdf", "scripts", "md_to_pdf.py")),
        # Installed as sibling skill: .axet-code/skills/fs-generator/scripts -> .axet-code/skills/office-pdf
        os.path.normpath(os.path.join(_HERE, "..", "..", rel)),
        # Legacy NTT marketplace layouts (backward compatibility)
        r"C:\workspace\ntt-claude-marketplace\plugins\office-tools\skills\office-pdf\scripts\md_to_pdf.py",
        os.path.expanduser("~/axet-marketplaces/ntt/plugins/office-tools/skills/office-pdf/scripts/md_to_pdf.py"),
        os.path.expanduser("~/.axet-marketplaces/ntt/plugins/office-tools/skills/office-pdf/scripts/md_to_pdf.py"),
    ]
    env = os.environ.get("OFFICE_PDF_SCRIPT")
    if env:
        cands.insert(0, env)
    return cands


def find_office_pdf_script():
    """Find the office-pdf script in known locations."""
    for path in _office_pdf_candidates():
        if os.path.exists(path):
            return path
    return None


# The words this script hands the renderer, per document language (--lang tr|en, default tr).
# The master is plugins/office-tools/lib/doc_language.json ("render"); scripts/test_doc_language.py
# holds this table equal to it.
LANG = {
    "tr": {"eyebrow": "FONKSİYONEL SPESİFİKASYON", "classification": "Gizli — Müşteriye Özel"},
    "en": {"eyebrow": "FUNCTIONAL SPECIFICATION", "classification": "Confidential — Customer Restricted"},
}


def take_lang(argv):
    """Remove `--lang X` from argv (the positional arguments stay as they were) and return X."""
    lang = "tr"
    if "--lang" in argv:
        i = argv.index("--lang")
        if i + 1 >= len(argv) or argv[i + 1] not in LANG:
            print("ERROR: --lang takes tr or en")
            sys.exit(2)
        lang = argv[i + 1]
        del argv[i:i + 2]
    return lang


def create_pdf(md_path, pdf_path, title, lang="tr"):
    """Convert the markdown to PDF using office-pdf."""
    script = find_office_pdf_script()

    if not script:
        print("[pdf] ERROR: office-pdf script (md_to_pdf.py) not found in any known location")
        print("[pdf] Tried:")
        for p in _office_pdf_candidates():
            print(f"  - {p}")
        print("[pdf] Install the office-pdf skill in this project, or set OFFICE_PDF_SCRIPT.")
        return False

    print(f"[pdf] Using: {script}")
    print(f"[pdf] Converting to PDF...")

    cmd = [
        sys.executable,
        script,
        "--input", md_path,
        "--output", pdf_path,
        "--eyebrow", LANG[lang]["eyebrow"],
        "--classification", LANG[lang]["classification"],
        "--lang", lang,
        "--force",
    ]
    # No title given: office-pdf takes the document's own `# ...` line, which
    # names the WRICEF and the development -- better than a file stem.
    if title:
        cmd += ["--title", title]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    if result.returncode != 0:
        print(f"[pdf] ERROR: {result.stderr}")
        return False

    if result.stdout:
        print(result.stdout.strip())

    if os.path.exists(pdf_path):
        size_kb = os.path.getsize(pdf_path) / 1024
        print(f"[pdf] SUCCESS: {pdf_path} ({size_kb:.1f} KB)")
        return True
    else:
        print("[pdf] ERROR: PDF file was not created")
        return False


def main():
    lang = take_lang(sys.argv)
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    md_path = sys.argv[1]

    if not os.path.isfile(md_path):
        print(f"[error] File not found: {md_path}")
        sys.exit(1)

    if len(sys.argv) >= 3:
        pdf_path = sys.argv[2]
    else:
        base, _ = os.path.splitext(md_path)
        pdf_path = base + ".pdf"

    if len(sys.argv) >= 4:
        title = sys.argv[3]
    else:
        title = ""

    print("=" * 60)
    print("FS-GENERATOR — PDF Renderer")
    print(f"Input:  {md_path}")
    print(f"Output: {pdf_path}")
    print("=" * 60)

    success = create_pdf(md_path, pdf_path, title, lang)

    print()
    print("=" * 60)
    if success:
        print(f"DONE! PDF: {pdf_path}")
    else:
        print("FAILED: PDF was not created")
    print("=" * 60)

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
