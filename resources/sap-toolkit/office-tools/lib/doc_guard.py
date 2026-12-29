#!/usr/bin/env python3
"""No tool or AI name, and no internal setting of the kit, in a document it generates.

A document the kit writes goes to a customer. On 2026-12-01 a TS reached a consultant with
"aXet.code (ts-generator)" as the author of its first revision: the model had filled the field
itself, no template carried the words. A sentence in a SKILL.md does not stop that; this does.

    from doc_guard import save_checked, check_text, DocGuardError
    save_checked(doc, out_path)            # python-docx / python-pptx / openpyxl object: refused before
                                           # anything is written when the saved file would carry a term
    check_text(md_text, "input.md")        # a text that becomes a document (office-pdf)
    py doc_guard.py <file.docx|.pptx|.xlsx|.md> ...   exit 1 and the hits, 0 when clean

What is read: the text a reader sees (body, tables, headers, footers, footnotes, comments, slides,
notes, cells), each paragraph joined across its runs, so "aX" + "et" in two runs is still found.
The kit's Clean Core profile names (s4-legacy ...) are refused the same way since 2026-12-28, when
"Clean Core profili s4-legacy olarak uygulanir" was reported from an FS&TS; clean-core's PROFILES.md
has the sentence to write instead.
Not read: file properties (office-docx keeps its source stamp there).

A document that must name one of these on purpose (an FS about a Claude integration) is written
with DOC_GUARD_ALLOW=<term>[,<term>...] in the environment: a deliberate act, never a default.

The master is plugins/office-tools/lib/doc_guard.py; scripts/sync_doc_guard.py writes the skill
names block below and copies the file into every skill outside office-tools that writes a document
(a skill reaches aXet.code as loose files and cannot import another plugin's lib).
Standard library only.
"""
from __future__ import annotations

import html
import io
import os
import re
import sys
import zipfile
from pathlib import Path

ALLOW_ENV = "DOC_GUARD_ALLOW"

# Case-insensitive, whole words. aXet.flows is a product a customer document may integrate with;
# aXet.code and the agent around it are the tool.
TERMS = (
    r"aXet(?!\.flows)",
    r"Claude",
    r"Anthropic",
    r"ChatGPT",
    r"OpenAI",
    r"GPT[- ]?\d+(?:\.\d+)?",
    r"LLM",
    r"(?:yapay zek[aâ]|AI)\s+(?:tarafından|ile)\s+(?:üretil|oluşturul|hazırlan|yazıl)\w*",
    r"(?:AI|LLM)[- ]generated",
    r"generated\s+(?:by|with)\s+(?:AI|an?\s+AI|a\s+language\s+model)",
    r"bu\s+(?:belge|doküman|döküman)\s+otomatik\s+(?:olarak\s+)?(?:üretil|oluşturul|hazırlan)\w*",
    r"S/?4[_\u2010-\u2015-]+(?:strict|balanced|legacy)(?!\s+sistem|\s+system)",
)

# Case-sensitive, whole names: every skill of the kit whose name has a hyphen (a one-word name such
# as "jira" is a word, not a tool). Written by scripts/sync_doc_guard.py from plugins/*/skills/*.
# --- SKILL NAMES (generated) ---
SKILL_NAMES: tuple[str, ...] = (
    "abap-code-checker",
    "abap-code-review",
    "abap-json-architect",
    "abap-unit-test",
    "abapgit-adt",
    "abapgit-bridge",
    "abapgit-deploy",
    "abapgit-export-zip",
    "abapgit-howto",
    "abapgit-import-status-zip",
    "abapgit-tools",
    "abapgit-workflow",
    "activity-generator",
    "adobe-gen",
    "as-built-doc",
    "atc-remediation",
    "atc-solver",
    "auth-build",
    "auth-discovery",
    "auth-gap-analysis",
    "auth-plus",
    "automation-pilot-pack",
    "axet-code",
    "axet-flows",
    "basis-ops-pack",
    "bbp-creator",
    "cap-dev-pack",
    "celonis-ocpm-builder",
    "clean-core",
    "conversion-scope",
    "datasphere-skill-pack",
    "designer-ai",
    "dev-memory",
    "fast-scan-question-generator",
    "fiori-mockup",
    "fs-generator",
    "fs-readiness",
    "hardcode-scan",
    "hr-config",
    "hr-diagnose",
    "hr-test-data",
    "library-match",
    "meeting-notes-organizer",
    "ntt-atc",
    "ntt-s4",
    "ntt-skill-setup",
    "office-docx",
    "office-excel-read",
    "office-excel-report",
    "office-excel-transform",
    "office-manual",
    "office-pdf",
    "office-pptx",
    "office-tools",
    "process-test",
    "project-store",
    "sap-adt",
    "sap-adt-mcp",
    "sap-adt-readonly",
    "sap-adt-router-bridge",
    "sap-badi-impl-gen",
    "sap-bapi-variant-reader",
    "sap-bw",
    "sap-classic-objects",
    "sap-consultant",
    "sap-cr-handover",
    "sap-cr-scope",
    "sap-datasphere",
    "sap-docs",
    "sap-ecosystem",
    "sap-enduser-doc",
    "sap-incident",
    "sap-lock-release",
    "sap-numrange-gen",
    "sap-object-transfer",
    "sap-proxy-gen",
    "sap-sac",
    "sap-specs",
    "sap-tcode-tmg-gen",
    "sap-translate-gen",
    "sapgui-screenshots",
    "sapgui-scriptter",
    "screen-gen",
    "screen-gen-patch",
    "screen-mockup",
    "session-recovery",
    "sf-hcm-integration",
    "spec-reviewer",
    "test-scenarios",
    "tr-payroll",
    "ts-generator",
    "ui5-dev-pack",
)
# --- END SKILL NAMES ---

_PARA_END = re.compile(r"</(?:w:p|a:p|si|x:si)>")
_TEXT = re.compile(r"<(w:t|a:t|t)(?:\s[^>]*)?>(.*?)</\1>", re.S)
_PARTS = re.compile(r"^(?:word/(?:document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml"
                    r"|ppt/(?:slides/slide|notesSlides/notesSlide)\d+\.xml"
                    r"|xl/(?:sharedStrings|worksheets/sheet\d+)\.xml)$")


class DocGuardError(ValueError):
    """The document would carry a tool or AI name. .hits = [(term, where, snippet)]."""

    def __init__(self, hits: list[tuple[str, str, str]]):
        self.hits = hits
        lines = [f"  '{t}' in {w}: ...{s}..." for t, w, s in hits[:20]]
        more = f"\n  ... and {len(hits) - 20} more" if len(hits) > 20 else ""
        super().__init__(
            "REFUSED: the document names a tool, AI or an internal setting of the kit. A customer document must "
            "not; write the person or leave the field for a person, and for a Clean Core profile name write "
            "what it means (clean-core PROFILES.md has the sentence).\n" + "\n".join(lines) + more +
            f"\nOn purpose (the document is about that product)? {ALLOW_ENV}=<term> in the environment.")


def _allowed() -> set[str]:
    return {a.strip().casefold() for a in os.environ.get(ALLOW_ENV, "").split(",") if a.strip()}


def _patterns():
    for t in TERMS:
        yield re.compile(r"(?<![\w.-])" + t + r"(?![\w-])", re.I)
    for n in SKILL_NAMES:
        yield re.compile(r"(?<![\w-])" + re.escape(n) + r"(?![\w-])")


def find(text: str, where: str = "text") -> list[tuple[str, str, str]]:
    """Every tool or AI name in text: (matched term, where, snippet around it)."""
    allow = _allowed()
    hits = []
    for pat in _patterns():
        for m in pat.finditer(text):
            if m.group(0).casefold() in allow:
                continue
            a, b = max(m.start() - 30, 0), min(m.end() + 30, len(text))
            hits.append((m.group(0), where, " ".join(text[a:b].split())))
    return hits


def check_text(text: str, where: str = "text") -> None:
    hits = find(text, where)
    if hits:
        raise DocGuardError(hits)


def package_text(data: bytes) -> list[tuple[str, str]]:
    """(part name, its visible text, one paragraph per line) for a .docx/.pptx/.xlsx package."""
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in sorted(z.namelist()):
            if not _PARTS.match(name):
                continue
            xml = z.read(name).decode("utf-8", errors="replace")
            paras = ["".join(html.unescape(m.group(2)) for m in _TEXT.finditer(chunk))
                     for chunk in _PARA_END.split(xml)]
            out.append((name, "\n".join(p for p in paras if p)))
    return out


def find_in_package(data: bytes) -> list[tuple[str, str, str]]:
    hits = []
    for name, text in package_text(data):
        hits += find(text, name)
    return hits


def save_checked(obj, path) -> None:
    """obj.save(path), but only when what it would save names no tool or AI; nothing is written otherwise."""
    buf = io.BytesIO()
    obj.save(buf)
    data = buf.getvalue()
    hits = find_in_package(data)
    if hits:
        raise DocGuardError(hits)
    Path(path).write_bytes(data)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.split("\n\n")[0])
        return 2
    bad = 0
    for arg in argv:
        p = Path(arg)
        raw = p.read_bytes()
        hits = find_in_package(raw) if raw[:2] == b"PK" else find(raw.decode("utf-8", "replace"), p.name)
        for t, w, s in hits:
            print(f"{p.name}: '{t}' in {w}: ...{s}...")
        bad += bool(hits)
    return 1 if bad else 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main(sys.argv[1:]))
