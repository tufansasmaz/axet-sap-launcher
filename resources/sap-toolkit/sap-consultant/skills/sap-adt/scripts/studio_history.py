"""AXET Studio's time machine: the source of an ABAP object before and after each write.

The tool wrapper in adt_mcp_server.py calls before() ahead of a source-writing tool and
after() once the tool succeeded. Each pair becomes ONE plain JSON file in the project's
`.axet-code/studio-history/`: when, which tool, which object, the source before and after.
Studio lists them, shows the difference and offers "back to this version" -- which is an
ordinary write again, through the approval gate like any other.

Three rules, each the reason this module is small:

* It writes only into an EXISTING `.axet-code/studio-history` folder (Studio creates it for
  its projects), so a server started anywhere else leaves nothing behind and costs nothing.
  ADT_STUDIO_HISTORY=<folder> points elsewhere, ADT_STUDIO_HISTORY=off records nothing.
* It never blocks or changes a write. Every failure here (a read that fails, a full disk) is
  swallowed: the snapshot is a convenience, the write is the job.
* It reads with the server's own adt_get_source, two reads per write (before and after), so
  the "after" is what SAP holds, not what the agent meant to send.

The files hold customer source on the consultant's own machine, in the same project folder
as aXet's sessions; nothing leaves it.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

# tool -> how to read the object back with adt_get_source (fixed keyword arguments, and which
# of the tool's own arguments carry over)
TOOLS = {
    "adt_push": ({}, ("name", "object_type")),
    "adt_edit_source": ({}, ("name", "object_type")),
    "adt_edit_method": ({"object_type": "class"}, ("name",)),
    "adt_write_class_include": ({"object_type": "class"}, ("name", "include")),
    "adt_write_function_module": ({"object_type": "function"}, ("name", "function_group")),
}
_ABAP = {"class", "clas", "program", "prog", "report", "include", "incl", "interface", "intf",
         "function", "func", "function_module", "fugr", "function_group"}
_KEEP = 500          # newest files kept; older ones go, so the folder never grows without end


def folder() -> Path | None:
    env = os.environ.get("ADT_STUDIO_HISTORY", "").strip()
    if env.lower() == "off":
        return None
    if env:
        p = Path(env)
        return p if p.is_dir() else None
    p = Path.cwd() / ".axet-code" / "studio-history"
    return p if p.is_dir() else None


def _target(name: str, bound: dict) -> dict | None:
    spec = TOOLS.get(name)
    if spec is None:
        return None
    fixed, carry = spec
    kw = dict(fixed)
    for k in carry:
        v = bound.get(k)
        if v not in (None, ""):
            kw[k] = v
    if not kw.get("name"):
        return None
    kw["name"] = str(kw["name"]).strip().upper()   # ABAP names are upper case; the file is named by it too
    # An agent writes ADT's own type too (PROG/P, CLAS/OC, PROG/I): the part before the slash
    # names it, except an include and a function module. Until 2026-12-25 such a write left no version.
    raw = str(kw.get("object_type") or "class").strip().lower()
    kind = {"prog/i": "include", "fugr/ff": "function"}.get(raw, raw.split("/")[0])
    kind = {"prog": "program", "clas": "class", "intf": "interface"}.get(kind, kind)
    if kind not in _ABAP:
        return None          # CDS, DDIC, BDEF: not source Studio can put back this way
    kw["object_type"] = kind
    return kw


def _text(result) -> str | None:
    if isinstance(result, dict) and result.get("ok", True) and isinstance(result.get("source"), str) \
            and not result.get("filtered"):
        return result["source"]
    return None


def before(name: str, bound: dict, read) -> dict | None:
    """Context for after(), or None when this call is not snapshotted. Never raises."""
    try:
        where = folder()
        kw = _target(name, bound or {}) if where is not None else None
        if kw is None:
            return None
        try:
            src = _text(read(**kw))
        except Exception:
            src = None       # a new object has no source yet: "before" is empty
        return {"folder": str(where), "tool": name, "kw": kw, "before": src or "",
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    except Exception:
        return None


def after(ctx: dict | None, read) -> Path | None:
    """Writes the snapshot file; returns its path, or None. Never raises."""
    if not ctx:
        return None
    try:
        try:
            src = _text(read(**ctx["kw"]))
        except Exception:
            src = None
        if src is None or src == ctx["before"]:
            return None      # unreadable, or nothing changed: no entry to go back to
        kw = ctx["kw"]
        obj = str(kw.get("name", "")).upper()
        entry = {"version": 1, "ts": ctx["ts"], "tool": ctx["tool"], "object": obj,
                 "type": str(kw.get("object_type", "")).lower(),
                 "include": kw.get("include", ""), "function_group": str(kw.get("function_group", "")).upper(),
                 "before": ctx["before"], "after": src}
        safe = re.sub(r"[^A-Z0-9_]+", "_", obj)[:60] or "OBJECT"
        where = Path(ctx["folder"])
        path = where / f"{ctx['ts'].replace(':', '').replace('-', '')}_{safe}_{int(time.time() * 1000) % 100000:05d}.json"
        path.write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
        files = sorted(where.glob("*.json"))
        for old in files[:-_KEEP]:
            try:
                old.unlink()
            except OSError:
                pass
        return path
    except Exception:
        return None
