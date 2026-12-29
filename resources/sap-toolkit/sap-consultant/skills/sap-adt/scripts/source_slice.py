#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pure-Python source-slicing helpers for adt_get_source's optional `grep` and
`method` read filters.

Text in, text out — no SAP/network/third-party imports here (stdlib `re` only),
so this module is trivially unit-testable in isolation and safe to import from
adt_mcp_server without touching the live session or the source-drift baseline.
"""
from __future__ import annotations

import re
from typing import Optional


def grep_source(text: str, pattern: str, context: int = 3) -> str:
    """Return only the lines of `text` matching regex `pattern`, plus `context`
    lines of surrounding context per match, each prefixed with its 1-based line
    number ("<n>: <line>"). Overlapping/adjacent context windows are merged so
    no source line is duplicated in the output.

    Returns "" if `text`/`pattern` is empty or there are no matches.
    Raises re.error if `pattern` is not a valid regex (caller's job to report
    that cleanly — this function stays pure).
    """
    if not text or not pattern:
        return ""
    lines = text.splitlines()
    n = len(lines)
    rx = re.compile(pattern)
    match_idxs = [i for i, line in enumerate(lines) if rx.search(line)]
    if not match_idxs:
        return ""

    windows: list[list[int]] = []
    for i in match_idxs:
        start = max(0, i - context)
        end = min(n - 1, i + context)
        if windows and start <= windows[-1][1] + 1:
            windows[-1][1] = max(windows[-1][1], end)
        else:
            windows.append([start, end])

    out_lines = []
    for start, end in windows:
        for i in range(start, end + 1):
            out_lines.append(f"{i + 1}: {lines[i]}")
    return "\n".join(out_lines)


def extract_method(text: str, name: str) -> Optional[str]:
    """Extract a single unit's source from `text` by name.

    - Class method: the `METHODS`/`CLASS-METHODS <name> ...` declaration
      line(s) (best-effort, up to its terminating period), if found, followed
      by the full `METHOD <name>. ... ENDMETHOD.` implementation block.
    - Report subroutine: the `FORM <name> ... ENDFORM.` block.

    Each returned line is prefixed with its 1-based line number, matching
    `grep_source`'s convention. Matching is case-insensitive (ABAP keywords
    and identifiers are case-insensitive). Returns None if no matching unit
    (METHOD...ENDMETHOD or FORM...ENDFORM) is found for `name`.
    """
    if not text or not name:
        return None
    lines = text.splitlines()
    for kind in ('method', 'form'):
        opener = _opener_re(kind, name)
        start = next((i for i, line in enumerate(lines) if opener.search(_code_only(line))), None)
        if start is None:
            continue
        end = _unit_end(lines, start, kind)
        # No terminator: show what is there to the end of the source rather than nothing.
        last = end[0] if end else len(lines) - 1
        block = "\n".join(f"{i + 1}: {lines[i]}" for i in range(start, last + 1))
        decl = _find_methods_declaration(lines, name) if kind == 'method' else None
        return f"{decl}\n\n{block}" if decl else block
    return None


def _find_methods_declaration(lines: list[str], name: str) -> Optional[str]:
    """Best-effort lookup of a `METHODS`/`CLASS-METHODS <name>` declaration,
    which may span multiple lines (multi-line signature) up to its
    terminating period. Returns numbered declaration text, or None if not
    found within a reasonable scan window.
    """
    name_esc = re.escape(name)
    decl_start_re = re.compile(rf'^\s*(CLASS-)?METHODS\s+{name_esc}\b', re.IGNORECASE)
    for i, line in enumerate(lines):
        if decl_start_re.search(line):
            end_idx = i
            for j in range(i, min(i + 40, len(lines))):
                end_idx = j
                if '.' in _code_only(lines[j]):
                    break
            return "\n".join(f"{k + 1}: {lines[k]}" for k in range(i, end_idx + 1))
    return None


def has_implementation_body(text: str) -> bool:
    """Does this source actually implement anything, or is it just a shell?

    Used to decide whether returning `source/main` alone is an honest answer for
    a class. It is a measurement of the bytes SAP returned, not a guess about the
    object: a RAP behaviour pool's main is a generated shell whose every handler
    lives in the `implementations` include, and answering "here is the source"
    with that shell is how a reader concludes the class is empty.

    Comments are stripped first so that a commented-out METHOD does not count.
    """
    stripped = re.sub(r'^\s*\*.*$', '', text, flags=re.M)      # full-line comments
    stripped = re.sub(r'".*$', '', stripped, flags=re.M)       # trailing comments
    return bool(re.search(r'^\s*(METHOD|FORM)\s+[\w~/]', stripped,
                          re.IGNORECASE | re.MULTILINE))


# A name ends at its period, at the end of its line, or (AMDP) before BY DATABASE PROCEDURE.
# FORM and MODULE names may hold a hyphen, so \b would let `get` match `get-data`.
_UNIT_RES = {
    'method': (r'METHOD\s+{n}(?=\s*\.|\s*$|\s+BY\b)', 'ENDMETHOD'),
    'form': (r'FORM\s+{n}(?![\w-])', 'ENDFORM'),
    'module': (r'MODULE\s+{n}(?![\w-])', 'ENDMODULE'),
}
_ANY_NAME = r'[\w/~-]+'


def _opener_re(kind: str, name: str = '') -> "re.Pattern[str]":
    """The statement that opens one unit: the named one, or any of that kind."""
    return re.compile(r'^\s*' + _UNIT_RES[kind][0].format(n=re.escape(name) if name else _ANY_NAME),
                      re.IGNORECASE)


def _code_only(line: str) -> str:
    """The line with its comment, literals and string templates blanked out, same length."""
    if line.startswith('*'):
        return ' ' * len(line)
    out, quote, i = [], '', 0
    while i < len(line):
        ch = line[i]
        if quote:
            if quote == '|' and ch == '\\':
                out.append('  ')
                i += 2
                continue
            if ch == quote:
                quote = ''
            out.append(' ')
        elif ch in "'`|":
            quote = ch
            out.append(' ')
        elif ch == '"':
            break
        else:
            out.append(ch)
        i += 1
    return ''.join(out)[:len(line)].ljust(len(line))


def _unit_end(lines: list[str], start: int, kind: str) -> Optional[tuple[int, bool]]:
    """(line of the unit's END... statement, does that line carry more code after it).

    None when it never ends: the source stops, or another unit of the kind (or ENDCLASS)
    comes first. The statement may stand on the opener's own line (`METHOD a. x = 1.
    ENDMETHOD.`) or behind another one; looking only at the start of the FOLLOWING lines
    took the neighbour's ENDMETHOD, and an edit then replaced both units (2026-12-22).
    """
    end_re = re.compile(r'(?:^|\.)\s*' + _UNIT_RES[kind][1] + r'\s*\.', re.IGNORECASE)
    stop_re = re.compile(_opener_re(kind).pattern + r'|^\s*ENDCLASS\s*\.', re.IGNORECASE)
    for j in range(start, len(lines)):
        code = _code_only(lines[j])
        if j > start and stop_re.search(code):
            return None
        m = end_re.search(code)
        if m:
            return j, bool(code[m.end():].strip())
    return None


def find_units(text: str, name: str, kind: str = 'method',
               class_name: str = '') -> list[tuple[int, int, str]]:
    """Every `METHOD name.`...`ENDMETHOD.` (or FORM / MODULE) block in `text`.

    Returns [(start_line, end_line, owning_class)] as 0-based indexes into
    text.splitlines(), so a caller can tell one block from another when local
    classes repeat a method name; class_name= keeps only the blocks inside
    `CLASS class_name IMPLEMENTATION`. Comment lines never match (the keyword
    must open the line). A block with no terminator is not returned, and neither is
    one that shares a line: whole on one line, or with more code behind its END. The
    caller replaces whole lines and keeps the first and the last, so it cannot edit those.
    """
    start_re = _opener_re(kind, name)
    impl_re = re.compile(r'^\s*CLASS\s+([\w/]+)\s+IMPLEMENTATION\b', re.IGNORECASE)
    endclass_re = re.compile(r'^\s*ENDCLASS\s*\.', re.IGNORECASE)
    lines = text.splitlines()
    out, current_class, i = [], '', 0
    while i < len(lines):
        code = _code_only(lines[i])
        m = impl_re.search(code)
        if m:
            current_class = m.group(1).upper()
        elif endclass_re.search(code):
            current_class = ''
        elif start_re.search(code):
            end = _unit_end(lines, i, kind)
            if end is not None:
                last, shares_line = end
                if last > i and not shares_line and (not class_name or current_class == class_name.upper()):
                    out.append((i, last, current_class))
                i = last
        i += 1
    return out


def new_unit_block(lines: list[str], start: int, end: int, body: str, name: str,
                   kind: str = 'method') -> tuple[str, str]:
    """(the block to put in place of lines start..end, why it is refused).

    `body` is the statements alone, or the whole unit. Statements get the old opening statement,
    all of its lines (a FORM's USING, an AMDP method's options), and the old END line. A whole unit
    must be this one, once, with its own END and no code before or after it: another name would
    leave the class without the method, a second unit would be written beside its twin.
    """
    kw, closer = kind.upper(), _UNIT_RES[kind][1]
    new = body.replace('\r\n', '\n').strip('\n')
    rows = new.split('\n')
    code = [_code_only(r) for r in rows]
    used = [i for i, c in enumerate(code) if c.strip()]
    if used and re.match(rf'\s*{kw}\s', code[used[0]] + ' ', re.IGNORECASE):
        units = find_units(new, name, kind)
        if not units:
            return '', (f'the block given is not {kw} {name.upper()} ... {closer}: it has another name, or no '
                        f'{closer} on a line of its own')
        if len(units) > 1 or (units[0][0], units[0][1]) != (used[0], used[-1]):
            return '', f'the block given holds more than {kw} {name.upper()}; send that one unit only'
        return new, ''
    if any(re.search(rf'(?:^|\.)\s*{closer}\s*\.', c, re.IGNORECASE) for c in code):
        return '', (f'the text given has an {closer} but does not start with {kw} {name.upper()}; send the '
                    f'statements alone, or the whole unit')
    opener = lines[start]
    indent = opener[:len(opener) - len(opener.lstrip())]
    header = []
    for ln in lines[start:end]:
        dot = _code_only(ln).find('.')
        if dot < 0:
            header.append(ln)
            continue
        # code behind the opening statement belongs to the old body
        header.append(ln[:dot + 1] if _code_only(ln)[dot + 1:].strip() else ln)
        break
    inner = [(indent + '  ' + r) if r.strip() and not r.startswith(indent + ' ') else r for r in rows]
    last = lines[end]
    if not re.match(rf'\s*{closer}\s*\.', _code_only(last), re.IGNORECASE):
        last = f'{indent}{closer}.'      # what stood before the END on its line belongs to the old body
    return '\n'.join(header + inner + [last]), ''


def replace_lines(text: str, start: int, end: int, new_block: str) -> str:
    """Replace lines start..end (0-based, inclusive) with new_block, keeping the
    text's own line ending (CRLF stays CRLF)."""
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines(keepends=True)
    tail = lines[end][len(lines[end].rstrip('\r\n')):] or nl
    block = nl.join(new_block.replace('\r\n', '\n').rstrip('\n').split('\n')) + tail
    return ''.join(lines[:start]) + block + ''.join(lines[end + 1:])


def _layout_key(line: str) -> str:
    """A line as compared when layout is ignored: no trailing space, and case folded
    unless it holds a literal or a string template (where case is content)."""
    s = line.rstrip()
    return s.strip() if any(q in s for q in ("'", "`", "|")) else s.strip().casefold()


def source_diff(old: str, new: str, context: int = 3, ignore_layout: bool = True,
                labels: tuple = ("before", "after")) -> tuple[list[str], int, int]:
    """Unified diff of two ABAP sources -> (lines, added, removed).

    ignore_layout drops blank lines and compares lines by _layout_key, so what SAP's
    templates and the pretty printer change (empty lines, keyword case, indentation)
    is not reported as a change; the lines shown are the real ones.
    """
    import difflib
    a, b = old.splitlines(), new.splitlines()
    if ignore_layout:
        a = [x for x in a if x.strip()]
        b = [x for x in b if x.strip()]
        ka, kb = [_layout_key(x) for x in a], [_layout_key(x) for x in b]
    else:
        ka, kb = a, b
    out, added, removed = [], 0, 0
    for group in difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_grouped_opcodes(context):
        if not out:
            out += [f"--- {labels[0]}", f"+++ {labels[1]}"]
        i1, i2, j1, j2 = group[0][1], group[-1][2], group[0][3], group[-1][4]
        out.append(f"@@ -{i1 + 1},{i2 - i1} +{j1 + 1},{j2 - j1} @@")
        for tag, x1, x2, y1, y2 in group:
            if tag == "equal":
                out += [" " + ln for ln in b[y1:y2]]
                continue
            out += ["-" + ln for ln in a[x1:x2]]
            out += ["+" + ln for ln in b[y1:y2]]
            removed += x2 - x1
            added += y2 - y1
    return out, added, removed
