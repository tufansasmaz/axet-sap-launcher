#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only access to clean-core's bundled release index (data/release.db).

The index is a projection of SAP's Cloudification Repository
(github.com/SAP/abap-atc-cr-cv-s4hc, Apache-2.0) at one pinned commit, built by
the maintainer script scripts/sync_clean_core_index.py in the kit's repository
and refreshed on the release cycle. It is the checker's only source: nothing
here writes, and nothing here reaches a network.

The level of an object on a target (2026-11-19):

  * the target's release list: released -> A, deprecated -> D, notToBeReleased
    and every other state -> C;
  * on private_cloud / on_premise also the release-independent classification
    file: classicAPI -> B, noAPI -> D;
  * when both hold the object and really disagree -- one says it is not an API
    (notToBeReleased, noAPI, deprecated), the other that it is (notToBeReleased
    C vs classicAPI B) -- both answers are reported with their file and the
    STRICTER one decides;
  * released (A) in the release list with classicAPI (B) in the classification
    is no disagreement: a released object is usable in classic ABAP too, so it
    is A, and both answers are still reported;
    when only one holds it, that one answers and the other is reported missing;
  * an object neither holds has no entry: unknown, never allowed.

A name that exists as more than one object type (CHAR10 is a DTEL and a DOMA)
is answered with the strictest of them, and the note names the others; pass
TYPE:NAME to choose.

Set CLEAN_CORE_INDEX to the path of another release.db to use it instead (one
project pinned to an older or newer copy); a path that does not exist is a
missing index, which is how the tests reach that path.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DATA = Path(__file__).resolve().parent / "data"
DEFAULT_DB = DATA / "release.db"
SCHEMA = "1"

# SAP's states and the Clean Core level each one is (CLEAN_CORE_LEVELS.md); any
# state not named here is C -- not an API, never cleared by default.
STATE_TO_LEVEL = {"released": "A", "deprecated": "D", "classicAPI": "B", "stable": "C",
                  "notToBeReleased": "C", "notToBeReleasedStable": "C", "noAPI": "D"}
DEFAULT_LEVEL = "C"
CLASSIFICATION_FILE = "objectClassifications_SAP.json"


def level_of(state: str) -> str:
    return STATE_TO_LEVEL.get(state, DEFAULT_LEVEL)


def db_path() -> Path:
    override = os.environ.get("CLEAN_CORE_INDEX", "").strip()
    return Path(override) if override else DEFAULT_DB


def _released_and_classic(answers: List[Dict[str, Any]]) -> bool:
    """A release list says `released` and the classification says `classicAPI`.
    Both say "this is an API": a released object is usable in classic ABAP too."""
    states = {(a["kind"], a["state"]) for a in answers}
    return ("release list", "released") in states and ("classification", "classicAPI") in states


def _decide(answers: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], bool]:
    """(the answer that decides, whether the files really disagree).

    released vs classicAPI is no disagreement: the release list's A stands. Any
    other pair of levels is one -- a file saying not-an-API (notToBeReleased,
    noAPI, deprecated) against one saying it is an API -- and the stricter
    decides; at the same level the release list leads."""
    if _released_and_classic(answers):
        return next(a for a in answers if a["kind"] == "release list"), False
    decisive = max(answers, key=lambda a: (a["level"], a["kind"] == "release list"))
    return decisive, len({a["level"] for a in answers}) > 1


class IndexUnavailable(Exception):
    """The index file is missing, unreadable or of another schema."""


class ReleaseIndex:
    def __init__(self, path: Path) -> None:
        self.path = path
        if not path.is_file():
            raise IndexUnavailable(f"no index at {path.name}")
        try:
            self.con = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
            self.info = dict(self.con.execute("SELECT k, v FROM info"))
            self.strs = dict(self.con.execute("SELECT id, s FROM str"))
            self.targets = self.con.execute(
                "SELECT system_type, version, line, ord, file FROM target").fetchall()
        except sqlite3.Error as e:
            raise IndexUnavailable(f"index unreadable ({type(e).__name__})")
        if self.info.get("schema") != SCHEMA:
            raise IndexUnavailable(f"index schema {self.info.get('schema')} is not {SCHEMA}")
        self.meta = self._meta()

    def _meta(self) -> Dict[str, Any]:
        meta_file = self.path.parent / "_meta.json"
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        return {"commit": self.info.get("commit", ""), "commit_date": self.info.get("commit_date", ""),
                "source": self.info.get("source", ""), "built": meta.get("built", "")}

    def close(self) -> None:
        self.con.close()

    # ---------------------------------------------------------------- targets
    def versions(self) -> List[str]:
        return [v for st, v, _, _, _ in self.targets if st == "private_cloud" and v != "latest"]

    def position(self, system_type: str, version: str) -> Optional[Tuple[int, int, str]]:
        """(line, ord, file) of a target's release list, or None when the index has none."""
        st = "private_cloud" if system_type == "on_premise" else system_type
        for t_st, t_ver, line, ord_, fname in self.targets:
            if t_st == st and t_ver == version:
                return line, ord_, fname
        return None

    # ---------------------------------------------------------------- objects
    def _objects(self, name: str) -> List[Tuple[int, str, Optional[str], Optional[str]]]:
        otype = ""
        if ":" in name:
            otype, name = (x.strip().upper() for x in name.split(":", 1))
        rows = self.con.execute("SELECT id, type, grp, comp FROM obj WHERE name = ?", (name.upper(),))
        out = [(oid, self.strs[t], self.strs.get(g), self.strs.get(c)) for oid, t, g, c in rows]
        return [o for o in out if not otype or o[1] == otype]

    def _successors(self, sset: Optional[int]) -> Tuple[List[Dict[str, str]], str]:
        if not sset:
            return [], ""
        concept = self.con.execute("SELECT concept FROM succset WHERE id = ?", (sset,)).fetchone()
        rows = self.con.execute(
            "SELECT o.name, o.type FROM succ s JOIN obj o ON o.id = s.obj WHERE s.sset = ? ORDER BY s.pos",
            (sset,)).fetchall()
        return ([{"object": n, "object_type": self.strs[t]} for n, t in rows],
                self.strs.get(concept[0], "") if concept else "")

    def _answers(self, oid: int, pos: Tuple[int, int, str], classified: bool) -> List[Dict[str, Any]]:
        """Every file's answer for one object: the release list, then (private
        cloud / on-premise) the classification. Each with its file and level."""
        out = []
        line, ord_, fname = pos
        row = self.con.execute("SELECT state, succ FROM rel WHERE obj = ? AND line = ? AND t0 <= ? "
                               "AND t1 >= ?", (oid, line, ord_, ord_)).fetchone()
        if row:
            out.append({"file": fname, "kind": "release list", "state": self.strs[row[0]],
                        "level": level_of(self.strs[row[0]]), "sset": row[1]})
        if classified:
            row = self.con.execute("SELECT state, succ FROM cls WHERE obj = ?", (oid,)).fetchone()
            if row:
                out.append({"file": CLASSIFICATION_FILE, "kind": "classification",
                            "state": self.strs[row[0]], "level": level_of(self.strs[row[0]]),
                            "sset": row[1]})
        return out

    def lookup(self, name: str, system_type: str, version: str) -> Optional[Dict[str, Any]]:
        """One object's entry on one target, or None when the repository has none.

        `answers` lists each file that holds the object; `level` and `state` are
        the stricter one's; `conflict` is True when two files give two levels;
        `missing` names the file that was asked and does not hold it."""
        pos = self.position(system_type, version)
        if pos is None:
            return None
        classified = system_type in ("private_cloud", "on_premise")
        found = []
        for oid, otype, grp, comp in self._objects(name):
            answers = self._answers(oid, pos, classified)
            if not answers:
                continue
            decisive, conflict = _decide(answers)
            succ, concepts, seen = [], [], set()
            for a in answers:
                s, c = self._successors(a["sset"])
                for x in s:
                    if x["object"] not in seen:
                        seen.add(x["object"])
                        succ.append(x)
                if c and c not in concepts:
                    concepts.append(c)
            asked = [pos[2]] + ([CLASSIFICATION_FILE] if classified else [])
            held = {a["file"] for a in answers}
            found.append({"object_type": otype, "state": decisive["state"], "level": decisive["level"],
                          "successors": succ, "successor_concept": "; ".join(concepts),
                          "origin": decisive["kind"],
                          "answers": [{k: a[k] for k in ("file", "kind", "state", "level")} for a in answers],
                          "conflict": conflict,
                          "released_and_classic": _released_and_classic(answers),
                          "missing": [f for f in asked if f not in held],
                          "function_group": grp or "", "component": comp or ""})
        if not found:
            return None
        # strictest first: the higher level, and at the same level not-released before released
        found.sort(key=lambda f: (f["level"], f["state"] != "released"), reverse=True)
        best = dict(found[0])
        others = [f"{f['object_type']} (level {f['level']})" for f in found[1:]]
        best["also"] = others
        return best

    # ------------------------------------------------------------ alternative
    def siblings(self, name: str, group: str, targets: List[Tuple[str, str]],
                 exclude: set) -> List[Dict[str, Any]]:
        """Successors SAP names for OTHER function modules of the same function
        group: a lead, never SAP's statement about this object."""
        gid = next((i for i, s in self.strs.items() if s == group), None)
        if gid is None:
            return []
        out: Dict[str, Dict[str, Any]] = {}
        fms = self.con.execute("SELECT id, name FROM obj WHERE grp = ? AND name <> ? ORDER BY name",
                               (gid, name.upper())).fetchall()
        for oid, fm in fms:
            for st, ver in targets:
                ans = self.lookup(f"FUNC:{fm}", st, ver)
                if not ans:
                    continue
                for s in ans["successors"]:
                    if s["object"] in exclude:
                        continue
                    hit = out.setdefault(s["object"], dict(s, via=[], targets=[]))
                    if fm not in hit["via"]:
                        hit["via"].append(fm)
                    label = f"{st} / {ver}"
                    if label not in hit["targets"]:
                        hit["targets"].append(label)
        return list(out.values())


def open_index(path: Optional[Path] = None) -> Tuple[Optional[ReleaseIndex], str]:
    """(index, "") or (None, why it is not used)."""
    try:
        return ReleaseIndex(path or db_path()), ""
    except IndexUnavailable as e:
        return None, str(e)
