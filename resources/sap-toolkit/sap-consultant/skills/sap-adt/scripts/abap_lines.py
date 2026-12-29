"""Wrap ABAP source lines longer than SAP's 255-character limit before a push.

A source-based save refuses any line over 255 characters, and the agent's usual
reaction to "write exactly this source" plus that refusal was to stop (comparison
2026-11-11, scenario E3). ABAP lets a statement continue on the next line between any
two tokens, so a long line is split at a space that is outside every literal and
before any end-of-line comment. Nothing inside '...', `...` or |...| is ever touched;
a line that has no such space is left alone and reported, never cut mid-token.

    new_source, wrapped, unwrappable = wrap_long_lines(source)
"""
from __future__ import annotations

LIMIT = 255


def _break_points(line: str, commas: bool = False) -> tuple[list[int], int]:
    """Indexes of spaces where the line may be split, and where a "-comment starts (-1 if none).

    commas: SQL may also break right after a comma outside a literal (`IN ('A','B')` has no
    space at all). Not for ABAP source, where the comma-colon chain has its own rules."""
    points: list[int] = []
    quote = ""          # "'", "`" or "|" while inside a literal / string template
    depth = 0           # { } nesting inside a string template
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if quote == "|" and ch == "\\" and i + 1 < len(line):
                i += 2
                continue
            if quote == "|" and ch == "{":
                depth += 1
            elif quote == "|" and ch == "}" and depth:
                depth -= 1
            elif ch == quote and depth == 0:
                # '' and `` are escaped quotes inside their literal
                if quote in "'`" and i + 1 < len(line) and line[i + 1] == quote:
                    i += 2
                    continue
                quote = ""
        elif ch in "'`|":
            quote = ch
        elif ch == '"':
            return points, i
        elif ch == " ":
            points.append(i)
        elif commas and ch == ",":
            points.append(i + 1)
        i += 1
    return points, -1


def _split_comment(prefix: str, text: str, mark: str, limit: int) -> list[str]:
    """A comment too long for one line becomes several, each starting with `mark`."""
    width = max(1, limit - len(prefix) - len(mark))
    return [prefix + mark + text[k:k + width] for k in range(0, len(text), width)] or [prefix + mark]


def _wrap_one(line: str, limit: int, commas: bool = False) -> list[str] | None:
    if line.lstrip().startswith("*"):
        return _split_comment("", line.lstrip()[1:], "*", limit)
    indent = line[: len(line) - len(line.lstrip())]
    cont = indent + "  "
    out: list[str] = []
    rest = line
    for _ in range(len(line)):           # hard bound: every pass shortens `rest`
        if len(rest) <= limit:
            out.append(rest)
            return out
        lead = len(rest) - len(rest.lstrip())
        if rest.lstrip().startswith('"'):
            out.extend(_split_comment(rest[:lead], rest.lstrip()[1:], '"', limit))
            return out
        points, comment = _break_points(rest, commas)
        if comment > lead:
            head = rest[:comment].rstrip()
            if len(head) <= limit and head.strip():
                # Code fits: the comment moves to its own line(s).
                out.append(head)
                rest = cont + rest[comment:]
                continue
        usable = [p for p in points if lead < p <= limit]
        if not usable:
            return None
        cut = usable[-1]
        out.append(rest[:cut].rstrip())
        rest = cont + rest[cut:].lstrip()
    return None


def wrap_long_lines(source: str, limit: int = LIMIT, commas: bool = False) -> tuple[str, int, list[int]]:
    """Return (source, lines wrapped, 1-based numbers of lines that could not be wrapped)."""
    nl = "\r\n" if "\r\n" in source else "\n"
    lines = source.split(nl)
    out: list[str] = []
    wrapped = 0
    stuck: list[int] = []
    for no, line in enumerate(lines, 1):
        if len(line) <= limit:
            out.append(line)
            continue
        pieces = _wrap_one(line, limit, commas)
        if pieces is None:
            stuck.append(no)
            out.append(line)
        else:
            wrapped += 1
            out.extend(pieces)
    return nl.join(out), wrapped, stuck


def _crlf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\n", "\r\n") if "\n" in text else text


def wrap_sql(query: str, limit: int = LIMIT) -> str:
    """A freestyle SQL statement with no line over the limit.

    SAP's data preview cuts every line of the statement at 255 characters
    (CL_ADT_DP_FREESTYLE_RES) and then answers with whatever the cut left:
    "Unknown column name "OB"", "Literals across more than one line are not allowed".
    Measured on NS4, 2026-11-19: a 322-character line fails, the same statement
    with our own line breaks works.
    Raises ValueError when a line cannot be broken (one literal or token over the limit).
    A comma outside a literal is a break point too (2026-11-25: `IN ('A','B',...)` written
    without spaces was refused as "a single literal ... longer than a line").
    A statement of several lines goes out with CRLF: SAP_BASIS 7.51 ends a line only there, so
    with LF the whole statement is one line and is cut at 255 (reported by mcp-abap-adt 26.4.0;
    NS4 takes both). A query of one short line is returned as it is.
    """
    if all(len(line) <= limit for line in query.splitlines()):
        return _crlf(query)
    wrapped, _n, stuck = wrap_long_lines(query, limit, commas=True)
    if stuck:
        raise ValueError(
            f"SQL line {stuck[0]} is over {limit} characters and has no place to break "
            "(a single literal or name is longer than a line); shorten it")
    return _crlf(wrapped)
