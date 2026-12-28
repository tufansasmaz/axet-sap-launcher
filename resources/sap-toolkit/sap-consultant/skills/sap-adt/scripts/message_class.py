#!/usr/bin/env python3
"""Message class (MSAG) rows: read them with SAP's flags, send them back unchanged.

SAP keeps two flags per message: `mc:selfexplainatory` (no long text needed) and
`mc:documented` (it has one). An update that sends selfexplainatory="true" for a message with a
long text deletes that text. The kit re-sends every message of the class on each write, so the
flags read from SAP have to travel back with the texts.

Behaviour after ARC-1 v1.13.0, #1434 and #1467 (MIT, Copyright (c) 2025-2026 Alice Vinogradova
and contributors, Copyright (c) 2026 Marian Zeis), which measured it on SAP_BASIS 754.
Text in, text out: no SAP access here.
"""
from __future__ import annotations

import re
from html import escape, unescape

FLAGS = ("selfexplainatory", "documented")
_NEW = {"selfexplainatory": "true", "documented": "false"}
_ROW = re.compile(r'<mc:messages\b((?:[^>"]|"[^"]*")*)>')
_ATTR = re.compile(r'\bmc:(\w+)="([^"]*)"')


def _number(value: object) -> str:
    return str(value if value is not None else "").zfill(3)


def parse(body: str) -> list[dict]:
    """The messages of a GET answer. A flag SAP does not send is None, never a guess.

    A row without a text (SAP lists 000 that way) is left out."""
    rows = []
    for m in _ROW.finditer(body or ""):
        attrs = dict(_ATTR.findall(m.group(1)))
        if "msgno" in attrs and "msgtext" in attrs:
            rows.append({"number": attrs["msgno"], "text": unescape(attrs["msgtext"]),
                         **{f: attrs.get(f) for f in FLAGS}})
    return rows


def merge(stored: list[dict], changes: list[dict], replace: bool = False) -> list[dict]:
    """The rows to send: `changes` over `stored` (only `changes` with replace), by number.

    A message that exists keeps its flags; a new one is self-explanatory without a long text."""
    flags = {_number(m["number"]): {f: m.get(f) for f in FLAGS} for m in stored}
    texts = {} if replace else {_number(m["number"]): m["text"] for m in stored}
    texts = {**texts, **{_number(m.get("number")): str(m.get("text", "")) for m in changes}}
    return [{"number": n, "text": t, **flags.get(n, _NEW)} for n, t in sorted(texts.items())]


def conflicts(rows: list[dict]) -> list[str]:
    """Numbers marked self-explanatory AND documented: sending them can delete the long text."""
    return [r["number"] for r in rows if all(r.get(f) == "true" for f in FLAGS)]


def lost_long_texts(sent: list[dict], after: list[dict]) -> list[str]:
    """Numbers that had a long text when sent and are read back without one."""
    now = {m["number"]: m.get("documented") for m in after}
    return [r["number"] for r in sent if r.get("documented") == "true" and now.get(r["number"]) != "true"]


def rows_xml(messages: list[dict] | None) -> str:
    """The <mc:messages> rows of a write; a flag that is None is not sent."""
    out = ""
    for m in messages or []:
        flags = "".join(f' mc:{f}="{escape(str(v), quote=True)}"'
                        for f in FLAGS if (v := m.get(f, _NEW[f])) is not None)
        out += (f'\n  <mc:messages mc:msgno="{escape(_number(m.get("number")), quote=True)}"'
                f' mc:msgtext="{escape(str(m.get("text", "")), quote=True)}"{flags}/>')
    return out
