#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`clean_core_checker.py alternative NAME`: what replaces a BAPI, FM or class.

Three kinds of answer, and the labels are the point -- they are never merged:

  sap_named   a successor SAP's repository names FOR THIS OBJECT. SAP's statement.
  inferred    a successor SAP names for ANOTHER function module of the same
              function group ("sibling candidate"). A lead to check, never SAP's
              statement about this object.
  unknown     the repository has no entry for the object on any list asked.
              Unknown is not allowed; it is unknown.

The repository names RAP objects (BDEF, CDS); which OData service exposes one is
not in it, so no service name is invented here.

The sibling idea comes from Dogukan's sap-api-distill (bapi_to_api.csv,
`sibling_candidates`); the code is our own.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

import hub_search
import release_index

KEYWORD_LIMIT = 5
DEFAULT_TARGETS = [("public_cloud", "latest"), ("private_cloud", "latest")]
SAP_NAMED = "SAP-named successor"
INFERRED = "sibling candidate -- INFERRED from another FM of the same function group, NOT confirmed by SAP"
ODATA_NOTE = ("SAP's repository names the RAP business object (BDEF / CDS), not the OData service "
              "that exposes it; look for one with `search \"<words>\" --type api` (the bundled hub "
              "catalog: keyword candidates) or in the system's service bindings.")
EXIT_KNOWN, EXIT_UNKNOWN = 0, 3


def _label(st: str, ver: str) -> str:
    return f"{st} / {ver}"


def find(name: str, targets: List[Tuple[str, str]], ix: "release_index.ReleaseIndex") -> Dict[str, Any]:
    """The alternatives the index holds for `name` on `targets`."""
    facts, named, concepts = [], {}, []
    otype = group = component = ""
    for st, ver in targets:
        hit = ix.lookup(name, st, ver)
        if hit is None:
            facts.append({"target": _label(st, ver), "known": False})
            continue
        otype = otype or hit["object_type"]
        group = group or hit["function_group"]
        component = component or hit["component"]
        facts.append({"target": _label(st, ver), "known": True, "object_type": hit["object_type"],
                      "state": hit["state"], "level": hit["level"], "origin": hit["origin"],
                      "answers": hit["answers"], "conflict": hit["conflict"],
                      "missing": hit["missing"], "released_and_classic": hit["released_and_classic"]})
        for s in hit["successors"]:
            row = named.setdefault(s["object"], dict(s, label=SAP_NAMED, targets=[]))
            row["targets"].append(_label(st, ver))
        if hit["successor_concept"] and hit["successor_concept"] not in concepts:
            concepts.append(hit["successor_concept"])
    known = any(f["known"] for f in facts)
    inferred = []
    if otype == "FUNC" and group:
        for s in ix.siblings(name.split(":")[-1], group, targets, set(named)):
            inferred.append(dict(s, label=INFERRED, function_group=group))
    if not known:
        status = "unknown"
    elif named or concepts:
        status = "sap_named"
    elif inferred:
        status = "inferred_only"
    else:
        status = "none_named"
    return {"object": name, "status": status, "known": known, "object_type": otype,
            "function_group": group, "component": component, "facts": facts,
            "sap_named": list(named.values()), "successor_concepts": concepts,
            "inferred": inferred, "note": ODATA_NOTE,
            "exit_code": EXIT_KNOWN if known else EXIT_UNKNOWN}


def run(name: str, targets: Optional[List[Tuple[str, str]]], index_db: Any,
        check: Optional[Callable[[str], Dict[str, Any]]] = None,
        include_check: bool = False, words: str = "", hub_db: Any = None) -> Dict[str, Any]:
    """`find` with its source. Without the index nothing is known: the object is
    unknown and the source says the kit install is incomplete. With `words`, and
    only when SAP names no successor, up to KEYWORD_LIMIT keyword candidates from
    the hub catalog are added -- labelled as such, never as successors."""
    targets = targets or DEFAULT_TARGETS
    ix, why = release_index.open_index(index_db)
    if ix is None:
        return {"object": name, "status": "unknown", "known": False, "object_type": "",
                "function_group": "", "component": "", "facts": [], "sap_named": [],
                "successor_concepts": [], "inferred": [], "note": ODATA_NOTE,
                "exit_code": EXIT_UNKNOWN,
                "source": {"mode": "none", "error": why,
                           "text": (f"NO INDEX -- the clean-core release index could not be read ({why}). "
                                    "The kit installation is incomplete: update the kit. Nothing was "
                                    "looked up.")}}
    try:
        out = find(name, targets, ix)
        meta = ix.meta
    finally:
        ix.close()
    out["source"] = {"mode": "index", "index": meta,
                     "text": (f"index -- SAP Cloudification Repository @ {meta['commit'][:12]} "
                              f"({meta['commit_date'][:10]}), bundled with the kit")}
    if check is not None and include_check:
        out["check"] = check(name)
    _add_keywords(out, words, hub_db)
    return out


def _add_keywords(out: Dict[str, Any], words: str, hub_db: Any) -> None:
    if not words.strip():
        return
    out["keyword_words"] = words
    if out["status"] == "sap_named":
        out["keyword_note"] = "SAP names a successor; the keyword search was not run"
        out["keyword_candidates"] = []
        return
    found = hub_search.search(words, limit=KEYWORD_LIMIT, path=hub_db)
    out["keyword_candidates"] = found["results"]
    out["keyword_note"] = found["error"] and f"hub catalog not available ({found['error']})" or ""


def _keyword_lines(out: Dict[str, Any]) -> List[str]:
    if "keyword_words" not in out:
        return []
    head = f"KEYWORD CANDIDATES for '{out['keyword_words']}' -- the words match; NOT named by SAP, NOT a release status:"
    if out.get("keyword_note"):
        return ["", head, f"  {out['keyword_note']}"]
    rows = [f"  {r['type']} {r['name']}  [{r['state'] or '-'}, {r['match']}]  {r['display'] or ''}"
            for r in out["keyword_candidates"]]
    return ["", head] + (rows or ["  none match"])


def render(out: Dict[str, Any]) -> str:
    head = ", ".join(x for x in (out["object_type"], out["function_group"] and
                                 f"function group {out['function_group']}", out["component"]) if x)
    lines = [f"Alternative for {out['object']}" + (f" ({head})" if head else ""), "=" * 60,
             f"Source: {out['source']['text']}"]
    if out["source"].get("error"):
        lines += ["", f"NOT LOOKED UP -- without the index nothing is known about {out['object']}. "
                      "Unknown is not allowed."]
        return "\n".join(lines)
    if out["status"] == "unknown":
        lines += ["", f"UNKNOWN -- SAP's repository has no entry for {out['object']} on "
                      + (", ".join(f["target"] for f in out["facts"]) or "the lists asked") + ".",
                  "Unknown is not allowed. Verify it in the system (released-objects list) before "
                  "it goes into a document."]
        return "\n".join(lines + _keyword_lines(out))
    if out["facts"]:
        lines.append("")
        lines.append("SAP's repository, per release list:")
        for f in out["facts"]:
            if not f["known"]:
                lines.append(f"  {f['target']}: no entry")
                continue
            lines.append(f"  {f['target']}: level {f['level']}, {f['state']}"
                         + (" -- the files disagree, the stricter decides" if f["conflict"] else "")
                         + (" -- released and classicAPI: no conflict, A" if f.get("released_and_classic") else ""))
            for a in f["answers"]:
                lines.append(f"      {a['kind']} ({a['file']}): {a['state']}, level {a['level']}")
            for m in f["missing"]:
                lines.append(f"      not in {m}")
    lines += ["", "SAP-NAMED successors (SAP's own statement for this object):"]
    lines += [f"  {s['object_type']} {s['object']}  [{', '.join(s['targets'])}]" for s in out["sap_named"]] \
        or ["  none"]
    for c in out["successor_concepts"]:
        lines.append(f"  successor concept: {c}")
    if out["object_type"] == "FUNC":
        lines += ["", f"Sibling candidates -- INFERRED from other FMs of function group "
                      f"{out['function_group'] or '?'}, NOT confirmed by SAP:"]
        lines += [f"  {s['object_type']} {s['object']}  (named for {', '.join(s['via'][:3])}"
                  + (f" +{len(s['via']) - 3}" if len(s["via"]) > 3 else "") + ")"
                  for s in out["inferred"]] or ["  none"]
    if out["status"] == "none_named":
        lines += ["", "SAP names no successor for it: there is no modern option to offer; the object's "
                      "own level decides."]
    lines += _keyword_lines(out)
    if out.get("check"):
        c = out["check"]
        lines += ["", f"This object on {c['target_text']}: " + c["label"]]
    lines += ["", out["note"],
              "Which option the design takes is the consultant's decision (SKILL.md, "
              "'Proposing an alternative')."]
    return "\n".join(lines)
