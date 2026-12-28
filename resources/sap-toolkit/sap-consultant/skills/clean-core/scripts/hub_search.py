#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Keyword search over the bundled SAP Business Accelerator Hub catalog (data/hub.db).

The catalog is a projection of the public listing of api.sap.com (APIs, CDS
views, BAdIs), built by the maintainer script scripts/sync_clean_core_hub.py and
refreshed on the release cycle. Read-only, no network.

Every hit is a KEYWORD CANDIDATE: its name or text matches the words. It is not
a successor SAP named for anything, and not a release-status answer for any
project -- the catalog's State (ACTIVE, RELEASED, DEPRECATED...) is the hub's
word, shown as it is. Whether the project may use it is the ordinary check.

Ranking: an artifact whose name IS the words comes first; then FTS5 matches of
all the words (bm25: name weighs most, then display name, then description);
when nothing matches all the words, matches of some of them, labelled so.
Within each of those tiers, deprecated and decommissioned artifacts sort last, and
before relevance a name that looks like an S/4HANA artifact comes first (S4_NAMES:
API_*, OP_API_*, CE_API_*, *_SRV, *_SRV_0001, CE_/OP_*_0001 (OData V4); CDS I_*, C_*,
R_*, A_*, PCE_I_*) -- a
plain, explainable tie-break, so Ariba / Business Network REST APIs that share
the words do not outrank the S/4HANA one. Without FTS5 in
the local sqlite, a plain LIKE search answers instead.

CLEAN_CORE_HUB=<path> points at another copy; a path that does not exist is a
missing catalog.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_DB = Path(__file__).resolve().parent / "data" / "hub.db"
TYPES = {"api": "API", "cds": "CDSVIEW", "badi": "BADI"}
LABEL = ("keyword candidate -- the words match its name or text; NOT a successor SAP named, "
         "NOT a release-status answer")
LATE_STATES = ("DEPRECATED", "DECOMMISSIONED")
COLUMNS = ("type", "name", "display", "subtype", "version", "state", "descr", "modified")
DESCR_MAX = 240
# Names that look like S/4HANA artifacts (GLOB on the upper-cased name).
S4_NAMES = ("API_*", "OP_API_*", "CE_API_*", "*_SRV", "*_SRV_[0-9]*",
            "CE_*_[0-9][0-9][0-9][0-9]", "OP_*_[0-9][0-9][0-9][0-9]",
            "I_*", "C_*", "R_*", "A_*", "PCE_I_*")
S4_FIRST = ("(CASE WHEN " + " OR ".join(f"upper(a.name) GLOB '{g}'" for g in S4_NAMES)
            + " THEN 0 ELSE 1 END)")
LATE = "(a.state IN ('DEPRECATED', 'DECOMMISSIONED'))"


def is_s4_name(name: str) -> bool:
    """The same test in Python, for the report."""
    import fnmatch
    n = name.upper()
    return any(fnmatch.fnmatchcase(n, g) for g in S4_NAMES)


def db_path() -> Path:
    override = os.environ.get("CLEAN_CORE_HUB", "").strip()
    return Path(override) if override else DEFAULT_DB


def open_hub(path: Optional[Path] = None) -> Tuple[Optional[sqlite3.Connection], str]:
    p = path or db_path()
    if not p.is_file():
        return None, f"no hub catalog at {p.name}"
    try:
        con = sqlite3.connect(f"file:{p.resolve().as_posix()}?mode=ro", uri=True)
        con.execute("SELECT count(*) FROM art").fetchone()
        return con, ""
    except sqlite3.Error as e:
        return None, f"hub catalog unreadable ({type(e).__name__})"


def _tokens(words: str) -> List[str]:
    return [t.lower() for t in re.findall(r"[A-Za-z0-9]+", words)]


def _row(r: tuple, match: str) -> Dict[str, Any]:
    d = dict(zip(COLUMNS, r))
    descr = d.pop("descr") or ""
    d["description"] = descr if len(descr) <= DESCR_MAX else descr[:DESCR_MAX - 3].rstrip() + "..."
    d["match"] = match
    d["label"] = LABEL
    return d


def _fts(con: sqlite3.Connection, tokens: List[str], joiner: str, kind: Optional[str],
         limit: int) -> List[tuple]:
    query = f" {joiner} ".join(f'"{t}"*' for t in tokens)
    sql = ("SELECT " + ", ".join(f"a.{c}" for c in COLUMNS) + " FROM art_fts f JOIN art a ON a.id = f.rowid "
           "WHERE art_fts MATCH ?" + (" AND a.type = ?" if kind else "") +
           f" ORDER BY {LATE}, {S4_FIRST}, bm25(art_fts, 10.0, 5.0, 1.0), a.name LIMIT ?")
    return con.execute(sql, [query] + ([kind] if kind else []) + [limit]).fetchall()


def _like(con: sqlite3.Connection, tokens: List[str], kind: Optional[str], limit: int) -> List[tuple]:
    cond = " AND ".join("(lower(a.name || ' ' || coalesce(a.display, '') || ' ' || coalesce(a.descr, '')) "
                        "LIKE ?)" for _ in tokens)
    sql = ("SELECT " + ", ".join(f"a.{c}" for c in COLUMNS) + f" FROM art a WHERE {cond}" +
           (" AND a.type = ?" if kind else "") +
           f" ORDER BY {LATE}, {S4_FIRST}, a.name LIMIT ?")
    return con.execute(sql, [f"%{t}%" for t in tokens] + ([kind] if kind else []) + [limit]).fetchall()


def search(words: str, kind: Optional[str] = None, limit: int = 10,
           path: Optional[Path] = None) -> Dict[str, Any]:
    """{"results": [...], "engine": "fts5"|"like", "error": ""} -- results labelled."""
    con, why = open_hub(path)
    if con is None:
        return {"results": [], "engine": "", "error": why}
    tokens = _tokens(words)
    want = TYPES.get(kind or "", None) if kind else None
    try:
        results: List[Dict[str, Any]] = []
        seen = set()

        def add(rows: List[tuple], match: str) -> None:
            for r in rows:
                key = (r[0], r[1], r[4])
                if key not in seen and len(results) < limit:
                    seen.add(key)
                    results.append(_row(r, match))

        exact = con.execute("SELECT " + ", ".join(f"a.{c}" for c in COLUMNS) +
                            " FROM art a WHERE a.name = ? COLLATE NOCASE" +
                            (" AND a.type = ?" if want else "") + f" ORDER BY {LATE}, {S4_FIRST}, a.name",
                            [words.strip()] + ([want] if want else [])).fetchall()
        add(exact, "exact name")
        engine = "fts5"
        if tokens:
            try:
                add(_fts(con, tokens, "AND", want, limit), "all words")
                if len(results) == len(exact):
                    add(_fts(con, tokens, "OR", want, limit), "some words")
            except sqlite3.OperationalError:     # no FTS5 in this sqlite build
                engine = "like"
                add(_like(con, tokens, want, limit), "all words")
        meta = dict(con.execute("SELECT k, v FROM info"))
    finally:
        con.close()
    return {"results": results, "engine": engine, "error": "", "terms": meta.get("terms", "")}


def render(words: str, out: Dict[str, Any]) -> str:
    lines = [f"Hub catalog search: {words}", "=" * 60]
    if out["error"]:
        lines += [f"NO CATALOG -- the bundled SAP Business Accelerator Hub catalog could not be read "
                  f"({out['error']}). The kit installation is incomplete: update the kit."]
        return "\n".join(lines)
    lines.append("Source: SAP Business Accelerator Hub catalog, bundled with the kit (SAP's terms of use apply)")
    lines.append("Every row is a KEYWORD CANDIDATE: not a successor SAP named, not a release-status "
                 "answer. Check a candidate with the ordinary check before it goes into a document.")
    lines.append("")
    if not out["results"]:
        lines.append("  no artifact matches these words")
    for r in out["results"]:
        kind = r["type"] + (f"/{r['subtype']}" if r.get("subtype") else "")
        lines.append(f"  {r['name']}  [{kind}, {r['state'] or '-'}, {r['match']}]  {r['display'] or ''}")
        if r["description"] and r["description"] != r["display"]:
            lines.append(f"    {r['description']}")
    return "\n".join(lines)
