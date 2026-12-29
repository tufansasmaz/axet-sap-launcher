#!/usr/bin/env python3
"""Format ABAP source the way ATC's pretty-print check expects, before it is sent.

ATC compares a source with what the pretty printer makes of it under the check's settings,
keywords upper and identifiers lower being the usual pair. SAP's own pretty printer
(POST /sap/bc/adt/abapsource/prettyprinter, Eclipse's Shift+F1) upper-cases keywords but
leaves an identifier in whatever case it was written: `LV_X` stays `LV_X` and ATC still
reports it. Measured on a customer DEV (2026-12-12): 57 of 76 P2 findings in agent-written
code were pretty-print, case, ABAP Doc placement and doubled blank lines (an older writer
turned CRLF into two line ends, which also cut every ABAP Doc comment off its declaration).

`format_for_atc` therefore:
  1. brings line ends to LF and drops blank lines above line 1,
  2. lower-cases everything outside literals, comments and pragmas -- only when the user's
     pretty printer style is keywordUpper, so that step 3 restores the keywords,
  3. runs SAP's pretty printer under the user's settings,
  4. collapses runs of blank lines to one and removes blank lines between an ABAP Doc
     comment ("!) and the declaration it documents,
  5. keeps exactly one final newline.

It never changes behaviour: the result is compared with the input with all whitespace removed
and case folded outside literals (`layout_only`); any other difference and the input is
returned unchanged with the reason. Native SQL (EXEC SQL ... ENDEXEC) and AMDP method bodies
(METHOD ... BY DATABASE ...) are not lower-cased: their text is the database's.

This module is pure apart from the `adt` object handed in (pretty_print(), and the settings
request through _request_with_csrf_retry): atc-solver's pretty_print.py imports the helpers
from here, so there is one implementation.
"""
from __future__ import annotations

import re

# Styles ADT names in .../prettyprinter/settings. Only keywordUpper says "identifiers are not
# keywords": with it, lower-casing first and printing after leaves keywords upper and the rest
# lower, which is what ATC's check compares against.
LOWERCASE_STYLES = {"keywordUpper"}

_LITERAL = re.compile(r"'(?:[^']|'')*'|`(?:[^`]|``)*`|\|(?:[^|\\]|\\.)*\|")


def normalize_newlines(text: str) -> str:
    """The endpoint answers with CR+CRLF line ends, an old writer stored CR CR LF; all to LF."""
    return text.replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")


def strip_leading_blank_lines(text: str) -> str:
    """No empty line above the first line (an include's *&--- header must be line 1)."""
    return re.sub(r"\A(?:[ \t]*\n)+", "", text)


def _fold(code: str) -> str:
    return re.sub(r"\s+", "", code).upper()


def _template(lit: str) -> str:
    """A string template's text kept exactly, its { embedded expressions } folded like code:
    the printer lower-cases `{ IV_ID }` to `{ iv_id }` (NS4, 2026-12-12)."""
    if not lit.startswith("|"):
        return lit
    return re.sub(r"(?<!\\)\{[^{}]*\}", lambda m: _fold(m.group(0)), lit)


def _shape(source: str) -> str:
    """Source with whitespace removed and case folded -- literals kept exactly."""
    out, pos = [], 0
    for m in _LITERAL.finditer(source):
        out.append(re.sub(r"\s+", "", source[pos:m.start()]).upper())
        out.append(_template(m.group(0)))
        pos = m.end()
    out.append(re.sub(r"\s+", "", source[pos:]).upper())
    return "".join(out)


def layout_only(before: str, after: str) -> bool:
    """True when the two differ in whitespace, line breaks and case outside literals only."""
    return _shape(normalize_newlines(before)) == _shape(normalize_newlines(after))


# ----------------------------------------------------------------- lower-casing ----
_EXEC_START = re.compile(r"^\s*EXEC\s+SQL\b", re.I)
_EXEC_END = re.compile(r"\bENDEXEC\b", re.I)
_AMDP_START = re.compile(r"^\s*METHOD\s+\S+\s+BY\s+DATABASE\b", re.I)
_METHOD_END = re.compile(r"^\s*ENDMETHOD\b", re.I)


def _lower_code(line: str) -> str:
    """One line with its code part lower-cased: literals, the comment after `"` and pragmas
    (##NAME) keep their case."""
    out, i, n = [], 0, len(line)
    while i < n:
        ch = line[i]
        if ch == '"':
            out.append(line[i:])          # a comment (ABAP Doc too) runs to the line end
            break
        if ch in "'`|":
            j = i + 1
            while j < n:
                if line[j] == "\\" and ch == "|":
                    j += 2
                    continue
                if line[j] == ch:
                    if ch != "|" and j + 1 < n and line[j + 1] == ch:   # '' or `` inside
                        j += 2
                        continue
                    break
                j += 1
            out.append(line[i:j + 1])
            i = j + 1
            continue
        if ch == "#" and line.startswith("##", i):
            m = re.match(r"##\w+(\[[^\]]*\])*", line[i:])
            out.append(m.group(0))
            i += len(m.group(0))
            continue
        out.append(ch.lower())
        i += 1
    return "".join(out)


def lowercase_identifiers(source: str) -> str:
    """Everything outside literals, comments and pragmas in lower case, line by line.

    A string template that spans lines (rare) is left as it is from its line on: the line
    lexer cannot see where it ends, and an unchanged line is always safe."""
    out, skip = [], None
    for line in source.split("\n"):
        if skip == "exec":
            out.append(line)
            if _EXEC_END.search(line.split('"', 1)[0]):
                skip = None
            continue
        if skip == "amdp":
            out.append(line)
            if _METHOD_END.match(line):
                skip = None
            continue
        if line.startswith("*"):
            out.append(line)
            continue
        if _EXEC_START.match(line):
            out.append(line)
            skip = None if _EXEC_END.search(line.split('"', 1)[0]) else "exec"
            continue
        if _AMDP_START.match(line):
            out.append(line)
            skip = "amdp"
            continue
        if line.count("|") % 2 and "|" in line.split('"', 1)[0]:
            out.append(line)               # a template opened here and closed further down
            continue
        out.append(_lower_code(line))
    return "\n".join(out)


# --------------------------------------------------------------- blank lines ----
_DOC = re.compile(r'^\s*"!')


def tidy_blank_lines(source: str) -> str:
    """Runs of blank lines become one; no blank line inside an ABAP Doc block or between it
    and the declaration below it (a detached "! comment documents nothing and ATC says so)."""
    lines = source.split("\n")
    out: list[str] = []
    for i, line in enumerate(lines):
        if not line.strip():
            if not out or not out[-1].strip():
                continue                         # a second blank line in a row
            if _DOC.match(out[-1]):
                continue                         # never between "! and what follows
            out.append("")
            continue
        out.append(line.rstrip())
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out)


def read_style(adt) -> dict:
    """The logged-on user's pretty printer settings ({indentation, style}), {} if unreadable."""
    try:
        resp = adt._request_with_csrf_retry(
            "get", f"{adt.url}/sap/bc/adt/abapsource/prettyprinter/settings",
            headers=adt._get_headers("application/*", "application/*"))
    except Exception:  # noqa: BLE001  # audit: empty-ok the settings only pick the style; formatting goes on without them
        return {}
    if getattr(resp, "status_code", 0) != 200:
        return {}
    found = {}
    for key in ("indentation", "style"):
        m = re.search(rf'{key}="([^"]*)"', resp.text or "")
        if m:
            found[key] = m.group(1)
    return found


def format_for_atc(adt, source: str, settings: dict | None = None) -> dict:
    """{text, changed, steps, settings, note?}: `text` is what to send.

    `adt` needs pretty_print(url, source); `settings` from read_style() (read here when None).
    When SAP's printer does not answer, only the local, case-free steps (line ends, blank
    lines) are applied: lower-casing without the printer would leave keywords lower."""
    original = source
    text = strip_leading_blank_lines(normalize_newlines(source))
    steps = []
    settings = read_style(adt) if settings is None else settings
    style = settings.get("style", "")
    note = ""
    try:
        lowered = lowercase_identifiers(text) if style in LOWERCASE_STYLES else text
        printed = normalize_newlines(adt.pretty_print("", lowered))
        if style in LOWERCASE_STYLES:
            steps.append("identifiers lower-cased")
        steps.append(f"pretty printer ({style or 'user settings'})")
        text = strip_leading_blank_lines(printed)
    except Exception as exc:  # noqa: BLE001 -- say what SAP answered, send the tidy text
        note = f"SAP's pretty printer did not answer ({str(exc)[:160]}); only blank lines were tidied"
    tidy = tidy_blank_lines(text)
    if tidy != text.rstrip("\n"):
        steps.append("blank lines tidied")
    text = tidy + "\n"
    if not layout_only(original, text):
        return {"text": original, "changed": False, "steps": [], "settings": settings,
                "note": "the formatted source differed in more than layout and case outside "
                        "literals; it was NOT used and the source went as written"}
    out = {"text": text, "changed": normalize_newlines(original) != text, "steps": steps,
           "settings": settings}
    if note:
        out["note"] = note
    return out
