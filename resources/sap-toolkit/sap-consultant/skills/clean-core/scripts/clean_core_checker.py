#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ABAP Cloud Clean Core Checker

Answers "may this SAP object be used at this Clean Core level, on this SAP
product and release?" for a list of standard SAP objects.

Data source: the kit's INDEX (scripts/data/release.db, see release_index.py),
a projection of SAP's official Cloudification Repository
(github.com/SAP/abap-atc-cr-cv-s4hc, Apache-2.0) at one pinned commit, every
release list and the classification file, bundled with the kit and refreshed on
the release cycle. There is no other source and no network (2026-11-19): the
public endpoint the checker used to ask disappeared, and the small snapshot
that stood in for it went with it. When the index file is
missing or unreadable the kit install is incomplete; the run says so in plain
words and verifies nothing.

Every answer is one of three verdicts:

    allowed       the repository puts the object at or below the target level
    not_allowed   the repository puts it above the target level
    not_verified  the repository has no entry for this object on this target,
                  or the index is not there to ask

`verified` is True only for an answer SAP's repository gave, through the index,
for exactly the requested target. Unknown is never allowed. Until 2026-09-28 an
offline path called every object outside a short forbidden list "ALLOWED (Level
A)" -- EKKO and SAP_WAPI_* included -- and never said it had run offline.

When the release list and the classification file disagree about an object
(notToBeReleased = C there, classicAPI = B here), both answers are reported
with their file and the stricter one decides the verdict and the decision.

Exit code: 0 every object verified, 3 at least one not verified (the report is
still complete), 2 the request itself is wrong (target, usage, a release the
index has no list for).

`alternative NAME` (2026-11-18) answers "what replaces this BAPI / FM / class":
the successors SAP names for it first (labelled sap_named), then successors SAP
names for OTHER function modules of the same function group (labelled
inferred: a lead, never SAP's statement about this object), and an object the
repository has no entry for is unknown -- never allowed. The idea of reading a
sibling's successor out of the function group is Dogukan's sap-api-distill.

    py clean_core_checker.py MARA BSEG CL_GUI_ALV_GRID
    py clean_core_checker.py MARA,EKKO --system-type private_cloud --s4core 108 --sp 3
    py clean_core_checker.py MARA --system-type private_cloud --version 2023_3 --level B --json
    py clean_core_checker.py MARA,EKKO --profile s4-balanced --s4core 109 --sp 1 --json
    py clean_core_checker.py --from-source .tmp/zcl_x.abap --profile s4-balanced --json
    py clean_core_checker.py alternative BAPI_GOODSMVT_CREATE --json

--from-source reads the standard objects a saved ABAP or CDS source refers to
STATICALLY (tables after FROM/JOIN in a SELECT, CDS sources and associations,
CALL FUNCTION 'X', CL_/CX_/IF_ classes and interfaces) and checks them like names
given on the line. Dynamic references (FROM (lv_tab), CALL FUNCTION lv_fm) are not
seen, so an empty list is "nothing static found", never "nothing used". The idea
of reading FROM/JOIN out of the source comes from Ozgur Yilmaz's axet-template
(MIT, check_released_objects.py); the code here is our own.

A project's Clean Core PROFILE (the brief's `clean_core:` line; the table is
references/PROFILES.md and PROFILES below, held equal by the tests) turns the
object's level into what the project does with it: `decision` is free, reason,
approval, note, forbidden, no_new, blocked or not_measured. The index answers
with the object's own level and the decision is made here, so every level, C
and D included, can be asked for.
"""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# The console on a Turkish Windows machine is cp1254. Anything printed that is
# not plain ASCII kills the process there -- including text this file never sees
# in its own source, because a path or an OS error text arrives through a
# variable. See scripts/test_skill_scripts.py for why this is an invariant.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alternative  # noqa: E402  (same folder; stdlib only)
import hub_search  # noqa: E402
import release_index  # noqa: E402

# The index to answer from; tests point it elsewhere. None = release_index's
# default (scripts/data/release.db, or the CLEAN_CORE_INDEX override).
INDEX_DB: Optional[Path] = None
# The hub catalog `search` reads; None = hub_search's default (data/hub.db, or CLEAN_CORE_HUB).
HUB_DB: Optional[Path] = None
# An index older than this still answers, and the run says it is due a refresh.
INDEX_STALE_DAYS = 120

EXIT_ALL_VERIFIED = 0
EXIT_USAGE = 2
EXIT_NOT_VERIFIED = 3

SYSTEM_TYPES = ("public_cloud", "btp", "private_cloud", "on_premise")
LEVELS = ("A", "B", "C", "D")
DEFAULT_TARGET = {"system_type": "public_cloud", "version": "latest", "level": "A"}

# S4CORE software component release -> the S/4HANA release year the
# Cloudification Repository files its PCE lists under. There is no 2024.
S4CORE_RELEASES = {"107": "2022", "108": "2023", "109": "2025"}

# What a project does with an object at each level -- the machine form of
# references/PROFILES.md (the tests hold the two equal). One profile per brief,
# on its `clean_core:` line. Decisions:
#   free        use it
#   reason      use it, with a written reason in the document
#   approval    an exception: written reason AND the project lead's approval
#   note        use it; it is listed (with its successor when SAP names one)
#   forbidden   do not use
#   no_new      no new use; what already exists is carried and listed
#   blocked     nobody answered for this object: do not use until verified
#   unverified  nobody answered for this object: may be used, listed as unverified
# `C+` is a level C object SAP names a successor for, `C` one without.
# `unknown` is an object SAP's repository has no entry for on this target.
# `classic_ext` (BAdI, user exit, explicit enhancement) and `modification`
# (incl. implicit enhancement) are techniques, not objects: nothing here can
# measure them, the documents apply them.
PROFILES = {
    "public": {
        "title": "S/4HANA Cloud Public Edition", "systems": ("public_cloud", "btp"),
        "A": "free", "B": "forbidden", "C+": "forbidden", "C": "forbidden", "D": "forbidden",
        "unknown": "blocked", "classic_ext": "forbidden", "modification": "forbidden",
    },
    "s4-strict": {
        "title": "S/4HANA Private Cloud / on-premise, cloud-ready", "systems": ("private_cloud", "on_premise"),
        "A": "free", "B": "reason", "C+": "forbidden", "C": "approval", "D": "forbidden",
        "unknown": "blocked", "classic_ext": "reason", "modification": "forbidden",
    },
    "s4-balanced": {
        "title": "S/4HANA Private Cloud / on-premise, classic APIs accepted", "systems": ("private_cloud", "on_premise"),
        "A": "free", "B": "free", "C+": "reason", "C": "note", "D": "forbidden",
        "unknown": "unverified", "classic_ext": "free", "modification": "forbidden",
    },
    "s4-legacy": {
        "title": "S/4HANA Private Cloud / on-premise, converted or brownfield", "systems": ("private_cloud", "on_premise"),
        "A": "free", "B": "free", "C+": "note", "C": "note", "D": "no_new",
        "unknown": "unverified", "classic_ext": "free", "modification": "no_new",
    },
    "ecc": {
        "title": "SAP ECC (no release list exists; nothing is measured)", "systems": (),
        "A": "not_measured", "B": "not_measured", "C+": "not_measured", "C": "not_measured",
        "D": "not_measured", "unknown": "not_measured", "classic_ext": "free",
        "modification": "forbidden",
    },
}
DECISIONS = ("free", "reason", "approval", "note", "forbidden", "no_new", "blocked",
             "unverified", "not_measured")
# The three-valued verdict every caller already reads, from the decision.
_VERDICT_OF = {"free": "allowed", "reason": "allowed", "approval": "allowed", "note": "allowed",
               "forbidden": "not_allowed", "no_new": "not_allowed",
               "blocked": "not_verified", "unverified": "not_verified",
               "not_measured": "not_verified"}
DECISION_LABEL = {
    "free": "ALLOWED", "reason": "ALLOWED WITH A WRITTEN REASON",
    "approval": "EXCEPTION -- reason and project lead approval", "note": "ALLOWED, LISTED",
    "forbidden": "NOT ALLOWED", "no_new": "NOT ALLOWED IN NEW CODE (existing use is carried and listed)",
    "blocked": "NOT VERIFIED -- do not use until verified",
    "unverified": "NOT VERIFIED -- may be used, listed as unverified",
    "not_measured": "NOT MEASURED",
}


def profile_decision(profile: str, level: str, has_successor: bool) -> str:
    """What `profile` does with an object SAP puts at `level` ('' = no entry)."""
    p = PROFILES[profile]
    if level not in LEVELS:
        return p["unknown"]
    if level == "C":
        return p["C+"] if has_successor else p["C"]
    return p[level]


class TargetError(ValueError):
    """The request names a target (or objects) that cannot be answered as asked."""


# --------------------------------------------------------------------- target
def resolve_target(system_type: Optional[str] = None, version: Optional[str] = None,
                   level: Optional[str] = None, s4core: Optional[str] = None,
                   sp: Optional[str] = None, profile: Optional[str] = None) -> Dict[str, Any]:
    """Validate and complete a target. Nothing unknown is let through: a
    release-status answer for a target nobody asked about is worse than none."""
    explicit = any(v is not None for v in (system_type, version, level, s4core, sp, profile))
    prof = None
    if profile is not None:
        prof = str(profile).strip().lower()
        if prof not in PROFILES:
            raise TargetError(f"unknown Clean Core profile '{profile}'; use one of: {', '.join(PROFILES)}")
        if level is not None:
            raise TargetError("give either --profile or --level, not both: the profile decides "
                              "what each level means for the project")
        systems = PROFILES[prof]["systems"]
        if not systems:                                   # ecc: nothing to ask anyone
            if any(v is not None for v in (system_type, version, s4core, sp)):
                raise TargetError(f"profile '{prof}' is not measured against a release list; "
                                  "give no --system-type / --version / --s4core with it")
            return {"system_type": "ecc", "version": "-", "level": "-", "is_default": False,
                    "profile": prof}
        if system_type is None:
            system_type = systems[0]
        elif system_type.strip().lower() not in systems:
            raise TargetError(f"profile '{prof}' is for {' / '.join(systems)}, not for "
                              f"'{system_type}'; the brief's product and its clean_core line disagree")
        # The highest level the profile does anything but forbid: what the run is "at".
        level = max((lv for lv in LEVELS
                     if any(PROFILES[prof][k] not in ("forbidden", "no_new")
                            for k in ((lv, "C+") if lv == "C" else (lv,)))), default="A")
    st = (system_type or DEFAULT_TARGET["system_type"]).strip().lower()
    if st not in SYSTEM_TYPES:
        raise TargetError(f"unknown system type '{system_type}'; use one of: {', '.join(SYSTEM_TYPES)}")
    lv = (level or DEFAULT_TARGET["level"]).strip().upper()
    if lv not in LEVELS:
        raise TargetError(f"unknown Clean Core level '{level}'; use one of: {', '.join(LEVELS)}")

    if s4core is not None or sp is not None:
        if version is not None:
            raise TargetError("give either --version or --s4core/--sp, not both")
        if s4core is None or sp is None:
            raise TargetError("--s4core needs --sp (the system's S4CORE support package, "
                              "System > Status); the release lists differ per feature pack")
        year = S4CORE_RELEASES.get(str(s4core).strip())
        if not year:
            raise TargetError(f"S4CORE {s4core} has no release list in SAP's repository; "
                              f"known: {', '.join(f'{k} (S/4HANA {v})' for k, v in S4CORE_RELEASES.items())}")
        if not str(sp).strip().isdigit():
            raise TargetError(f"--sp must be a number, got '{sp}'")
        n = int(str(sp).strip())
        version = year if (year == "2022" and n == 0) else f"{year}_{n}"

    ver = (version or DEFAULT_TARGET["version"]).strip()
    if ver != "latest":
        if st in ("public_cloud", "btp"):
            raise TargetError(f"{st} has one current release list; --version / --s4core apply "
                              "to private_cloud and on_premise only")
        if not re.fullmatch(r"\d{4}(_\d+)?", ver):
            raise TargetError(f"version '{ver}' is not a release the repository files lists under; "
                              "use 'latest' or a form like 2023_3 (S/4HANA 2023 FPS03)")
    return {"system_type": st, "version": ver, "level": lv, "is_default": not explicit,
            "profile": prof}


def describe_target(t: Dict[str, Any]) -> str:
    if t.get("profile"):
        if t["system_type"] == "ecc":
            return f"profile {t['profile']} (not measured)"
        return f"{t['system_type']} / {t['version']} / profile {t['profile']}"
    return f"{t['system_type']} / {t['version']} / level {t['level']}"


# ------------------------------------------------------------------- the check
# ---------------------------------------------------------------- --from-source
_CDS_FILE = re.compile(r"\bdefine\s+(?:root\s+)?(?:view|table\s+function|custom\s+entity|"
                       r"abstract\s+entity|transient\s+view)\b", re.I)
_NAME = r"(/?[A-Za-z][\w/]*)"
_SQL_FROM = re.compile(r"\b(?:FROM|JOIN)\s+(?!@|\()" + _NAME, re.I)
_CDS_ASSOC = re.compile(r"\b(?:association|composition)\b[^;{}]*?\b(?:to|of)\s+(?:parent\s+)?"
                        r"(?:many\s+|one\s+)?" + _NAME, re.I)
_CALL_FUNCTION = re.compile(r"\bCALL\s+FUNCTION\s+'([^']+)'", re.I)
_CLASS_REF = re.compile(r"\b((?:CL|CX|IF)_\w+)\s*(?:=>|\()", re.I)
_TYPE_REF = re.compile(r"\bTYPE\s+REF\s+TO\s+((?:CL|CX|IF)_\w+)", re.I)
_NEW_OBJ = re.compile(r"\bNEW\s+((?:CL|CX)_\w+)\s*\(", re.I)
# a FROM that is not a database source: CDS keyword or a value list
_NOT_A_SOURCE = {"SELECT", "VALUES", "DUAL"}
NOT_READ = ("dynamic references (FROM (lv_tab), CALL FUNCTION lv_fm) and direct writes to a table (UPDATE, INSERT, "
            "MODIFY, DELETE) are not read; abap-code-checker finds the writes (rule R014)")


def _blank_literals(line: str, keep: bool = False) -> str:
    """ABAP code of one line with comments removed and, unless keep, the inside of
    '...', `...` and |...| literals blanked (lengths kept)."""
    if line.lstrip().startswith("*"):
        return ""
    out, quote = [], ""
    for ch in line:
        if quote:
            if ch == quote:
                quote = ""
                out.append(ch)
            else:
                out.append(ch if keep else " ")
            continue
        if ch == '"':
            break
        if ch in "'`|":
            quote = ch
        out.append(ch)
    return "".join(out)


def _is_standard(name: str) -> bool:
    n = name.upper()
    return bool(n) and n[0] not in "ZY" and not n.startswith(("LCL_", "LIF_", "LCX_", "LTC_"))


def names_from_source(text: str) -> List[str]:
    """Standard object names a saved ABAP or CDS source refers to statically, in order."""
    found: List[str] = []

    def add(name: str) -> None:
        n = name.strip().upper().rstrip(".,;")
        if n and _is_standard(n) and n not in _NOT_A_SOURCE and n not in found:
            found.append(n)

    if _CDS_FILE.search(text):
        code = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        code = "\n".join(line.split("//", 1)[0] for line in code.splitlines())
        for rx in (_SQL_FROM, _CDS_ASSOC):
            for m in rx.finditer(code):
                add(m.group(1))
        return found
    # ABAP: function module names live inside literals, so read them first
    for line in text.splitlines():
        for m in _CALL_FUNCTION.finditer(_blank_literals(line, keep=True)):
            add(m.group(1))
    code = "\n".join(_blank_literals(line) for line in text.splitlines())
    for statement in code.split("."):
        if re.search(r"\bSELECT\b", statement, re.I):
            for m in _SQL_FROM.finditer(statement):
                add(m.group(1))
    for rx in (_CLASS_REF, _TYPE_REF, _NEW_OBJ):
        for m in rx.finditer(code):
            add(m.group(1))
    return found


def split_names(object_names: List[str]) -> List[str]:
    """Commas and spaces both separate names; order kept, duplicates dropped."""
    names: List[str] = []
    for chunk in object_names:
        for part in re.split(r"[,\s]+", str(chunk)):
            part = part.strip().upper()
            if part and part not in names:
                names.append(part)
    return names


def _entry(name: str, verdict: str, verified: bool, source: str, *, object_type: str = "",
           level: str = "", state: str = "", successors: Optional[List[Dict[str, str]]] = None,
           note: str = "", decision: str = "",
           answers: Optional[List[Dict[str, str]]] = None, conflict: bool = False) -> Dict[str, Any]:
    e = {
        "object": name, "verdict": verdict, "verified": verified, "source": source,
        "object_type": object_type, "level": level, "state": state,
        "successors": successors or [], "note": note,
    }
    if answers:                        # each file that holds the object, with its level
        e["answers"] = answers
        e["conflict"] = conflict
    if decision:                       # only a run with --profile carries one
        e["decision"] = decision
    return e


NO_ENTRY = "SAP's repository has no entry for this object on this target"


def _notes(hit: Dict[str, Any], name: str) -> str:
    notes = []
    if hit["conflict"]:
        said = ", ".join(f"{a['file']}: {a['state']} ({a['level']})" for a in hit["answers"])
        notes.append(f"the files disagree -- {said}; the stricter ({hit['level']}) decides")
    elif hit.get("released_and_classic"):
        notes.append("released, and classicAPI in the classification: no conflict -- a released "
                     "object is usable in classic ABAP too, so it is level A")
    elif hit["missing"] and hit["origin"] == "classification":
        notes.append(f"not in {hit['missing'][0]}; level from {hit['answers'][0]['file']}")
    if hit["successor_concept"]:
        notes.append(f"SAP names a successor concept: {hit['successor_concept']}")
    if hit["also"]:
        notes.append(f"the name is also {', '.join(hit['also'])}; strictest shown, "
                     f"pass TYPE:{name} to choose")
    return "; ".join(notes)


def _from_index(names: List[str], target: Dict[str, Any],
                ix: "release_index.ReleaseIndex") -> List[Dict[str, Any]]:
    """One entry per name, in order; a name the repository has no entry for is
    not verified, with the profile's decision for "unknown"."""
    profile = target.get("profile")
    unknown = PROFILES[profile]["unknown"] if profile else ""
    out = []
    for name in names:
        hit = ix.lookup(name, target["system_type"], target["version"])
        if hit is None:
            out.append(_entry(name, "not_verified", False, "index", decision=unknown, note=NO_ENTRY))
            continue
        common = dict(object_type=hit["object_type"], level=hit["level"], state=hit["state"],
                      successors=hit["successors"], note=_notes(hit, name), answers=hit["answers"],
                      conflict=hit["conflict"])
        lvl = hit["level"]
        if profile:
            d = profile_decision(profile, lvl, bool(hit["successors"]))
            out.append(_entry(name, _VERDICT_OF[d], True, "index", decision=d, **common))
        else:
            out.append(_entry(name, "allowed" if lvl <= target["level"] else "not_allowed",
                              True, "index", **common))
    return out


def _index_text(meta: Dict[str, str]) -> str:
    return (f"index -- SAP Cloudification Repository @ {meta['commit'][:12]} "
            f"({meta['commit_date'][:10]}), bundled with the kit")


def _index_age_warning(meta: Dict[str, str]) -> str:
    try:
        age = (datetime.date.today() - datetime.date.fromisoformat(meta["commit_date"][:10])).days
    except (KeyError, ValueError):
        return ""
    if age <= INDEX_STALE_DAYS:
        return ""
    return (f"The local index is {age} days old (SAP commit {meta['commit_date'][:10]}); "
            "it still answers, and a kit refresh is due.")


def index_missing_text(why: str) -> str:
    return (f"NO INDEX -- the clean-core release index could not be read ({why}). The kit "
            "installation is incomplete: update the kit (the launcher's update, or run the "
            "kit setup again). Nothing was verified.")


def _answer(names: List[str], target: Dict[str, Any],
            today: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any], str]:
    """The index answers every name, or -- when it cannot be read -- none of them."""
    ix, why = release_index.open_index(INDEX_DB)
    if ix is None:
        unknown = PROFILES[target["profile"]]["unknown"] if target.get("profile") else ""
        results = [_entry(n, "not_verified", False, "none", decision=unknown,
                          note="not checked: the release index is missing") for n in names]
        return results, {"mode": "none", "endpoint": "", "date": today, "error": why,
                         "text": index_missing_text(why)}, ""
    try:
        meta = ix.meta
        if ix.position(target["system_type"], target["version"]) is None:
            raise TargetError(
                f"SAP's repository has no {target['system_type']} list for version "
                f"'{target['version']}' in this kit (it has: latest, {', '.join(ix.versions())}). "
                "Pick the highest one not above the system's support package.")
        results = _from_index(names, target, ix)
    finally:
        ix.close()
    return results, {"mode": "index", "endpoint": "", "date": meta["commit_date"][:10], "index": meta,
                     "text": _index_text(meta)}, _index_age_warning(meta)


def check_compliance(object_names: List[str], system_type: Optional[str] = None,
                     version: Optional[str] = None, level: Optional[str] = None,
                     s4core: Optional[str] = None, sp: Optional[str] = None,
                     profile: Optional[str] = None) -> Dict[str, Any]:
    """Check a list of standard SAP objects against one target.

    Raises TargetError for a request that cannot be answered as asked. Every
    requested object appears in `results`, in the order given. With `profile`
    each result also carries `decision` (see PROFILES)."""
    names = split_names(object_names)
    if not names:
        raise TargetError("no object names given")
    target = resolve_target(system_type, version, level, s4core, sp, profile)
    today = datetime.date.today().isoformat()
    if target["system_type"] == "ecc":
        # No release list exists for ECC, so nobody is asked and nothing is claimed.
        results = [_entry(n, "not_verified", False, "none", decision="not_measured",
                          note="Clean Core release status is not measured on ECC") for n in names]
        return {
            "source": {"mode": "none", "endpoint": "", "date": today,
                       "text": "none -- SAP publishes no release list for ECC; nothing was asked"},
            "target": {"system_type": "ecc", "version": "-", "level": "-", "profile": target["profile"]},
            "target_is_default": False, "all_verified": False, "exit_code": EXIT_ALL_VERIFIED,
            "profile": _profile_block(target["profile"]),
            "counts": {"allowed": 0, "not_allowed": 0, "not_verified": len(names),
                       "total": len(names), "verified": 0},
            "warnings": [], "results": results,
        }
    results, source, index_warning = _answer(names, target, today)

    counts = {k: sum(1 for r in results if r["verdict"] == k)
              for k in ("allowed", "not_allowed", "not_verified")}
    counts["total"] = len(results)
    counts["verified"] = sum(1 for r in results if r["verified"])
    warnings = [index_warning] if index_warning else []
    if target["is_default"]:
        warnings.append(
            "No target given: answered for S/4HANA Cloud Public Edition (public_cloud / latest / "
            "level A). This does NOT hold for a Private Cloud or on-premise project -- pass its "
            "product and release, e.g. --system-type private_cloud --s4core 108 --sp 3.")
    all_verified = counts["verified"] == counts["total"]
    shown = {k: target[k] for k in ("system_type", "version", "level")}
    extra = {}
    if target.get("profile"):
        shown["profile"] = target["profile"]
        extra["profile"] = _profile_block(target["profile"])
        if any(r.get("decision") == "blocked" for r in results):
            warnings.append(f"Profile {target['profile']}: an object nobody answered for is not "
                            "used until it is verified (in the system's released-objects list).")
    return {
        **extra,
        "source": source,
        "target": shown,
        "target_is_default": target["is_default"],
        "all_verified": all_verified,
        "exit_code": EXIT_ALL_VERIFIED if all_verified else EXIT_NOT_VERIFIED,
        "counts": counts,
        "warnings": warnings,
        "results": results,
    }


def _profile_block(name: str) -> Dict[str, Any]:
    p = PROFILES[name]
    return {"name": name, "title": p["title"],
            "rules": {k: p[k] for k in ("A", "B", "C+", "C", "D", "unknown", "classic_ext", "modification")}}


def get_object_details(object_name: str, **target: Any) -> Dict[str, Any]:
    """One object's entry (see check_compliance), with the run's source and target."""
    run = check_compliance([object_name], **target)
    return dict(run["results"][0], source_text=run["source"]["text"], target=run["target"])


def get_successor(object_name: str, **target: Any) -> Optional[Dict[str, Any]]:
    """The first successor the repository names, with whether that came from a
    verified answer. None when there is none."""
    entry = get_object_details(object_name, **target)
    if not entry["successors"]:
        return None
    return dict(entry["successors"][0], verified=entry["verified"], source=entry["source"])


# ------------------------------------------------------------------------ CLI
LABEL = {"allowed": "ALLOWED", "not_allowed": "NOT ALLOWED", "not_verified": "NOT VERIFIED"}


def render_text(run: Dict[str, Any]) -> str:
    lines = ["Clean Core check", "=" * 60,
             f"Source: {run['source']['text']}",
             f"Target: {describe_target(run['target'])}"]
    for w in run["warnings"]:
        lines.append(f"WARNING: {w}")
    c = run["counts"]
    lines.append(f"Objects: {c['total']} -- allowed {c['allowed']}, not allowed {c['not_allowed']}, "
                 f"not verified {c['not_verified']}; verified {c['verified']}/{c['total']}")
    if run["source"].get("error"):
        lines.append("Nothing below is verified. Do not put any of it into a document.")
    lines.append("")
    if run.get("profile"):
        ru = run["profile"]["rules"]
        lines.insert(4, f"Profile: {run['profile']['name']} -- {run['profile']['title']}")
        lines.insert(5, "  objects: " + ", ".join(f"{k} {ru[k]}" for k in ("A", "B", "C+", "C", "D", "unknown"))
                     + f"; classic enhancement {ru['classic_ext']}, modification {ru['modification']}")
    for r in run["results"]:
        label = DECISION_LABEL[r["decision"]] if r.get("decision") else LABEL[r["verdict"]]
        if r["verdict"] != "not_verified" and not r["verified"]:
            label += ", unverified"
        facts = ", ".join(x for x in (r["object_type"], f"level {r['level']}" if r["level"] else "",
                                       r["state"]) if x)
        lines.append(f"  {r['object']}: {label}" + (f" ({facts})" if facts else "") + f" [{r['source']}]")
        if r["note"]:
            lines.append(f"    {r['note']}")
        if len(r.get("answers") or []) > 1:
            for a in r["answers"]:
                lines.append(f"    {a['kind']} ({a['file']}): {a['state']}, level {a['level']}")
        if r["successors"]:
            names = [s["object"] for s in r["successors"]]
            shown = names if len(run["results"]) == 1 else names[:3]
            more = f" ... and {len(names) - len(shown)} more" if len(names) > len(shown) else ""
            lines.append(f"    Successors: {', '.join(shown)}{more}")
    lines.append("")
    if run["target"].get("system_type") == "ecc":
        lines.append("Exit code: 0 = nothing to verify on this profile.")
    else:
        lines.append("Exit code: 0 = all verified, 3 = at least one NOT verified.")
    return "\n".join(lines)


def _search_cli(words: str, args: argparse.Namespace) -> int:
    """`search "<words>"`: keyword candidates from the bundled hub catalog."""
    if not words.strip() or args.limit < 1:
        print("error: search takes some words and a --limit of at least 1", file=sys.stderr)
        return EXIT_USAGE
    out = hub_search.search(words, args.hub_type, args.limit, HUB_DB)
    out["words"] = words
    out["exit_code"] = EXIT_ALL_VERIFIED if out["results"] else EXIT_NOT_VERIFIED
    print(json.dumps(out, indent=1) if args.json else hub_search.render(words, out))
    return out["exit_code"]


def _alternative_cli(names: List[str], args: argparse.Namespace) -> int:
    """`alternative NAME`: SAP-named successors, sibling candidates, or unknown."""
    if len(names) != 1:
        print("error: alternative takes exactly one object name", file=sys.stderr)
        return EXIT_USAGE
    kw = dict(system_type=args.system_type, version=args.version, level=args.level,
              s4core=args.s4core, sp=args.sp, profile=args.profile)
    explicit = any(v is not None for v in kw.values())
    try:
        target = resolve_target(**kw)
    except TargetError as e:
        print(json.dumps({"error": str(e), "exit_code": EXIT_USAGE}, indent=1) if args.json
              else f"error: {e}", file=sys.stdout if args.json else sys.stderr)
        return EXIT_USAGE

    def check(name: str) -> Dict[str, Any]:
        run = check_compliance([name], **kw)
        r = run["results"][0]
        label = DECISION_LABEL[r["decision"]] if r.get("decision") else LABEL[r["verdict"]]
        if r["verdict"] != "not_verified" and not r["verified"]:
            label += ", unverified"
        return dict(r, label=label, target_text=describe_target(run["target"]),
                    source_text=run["source"]["text"])

    targets = ([(target["system_type"], target["version"])]
               if explicit and target["system_type"] != "ecc" else None)
    try:
        out = alternative.run(names[0], targets, INDEX_DB, check, include_check=explicit,
                              words=args.words or "", hub_db=HUB_DB)
    except TargetError as e:   # a release the index has no list for
        print(json.dumps({"error": str(e), "exit_code": EXIT_USAGE}, indent=1) if args.json
              else f"error: {e}", file=sys.stdout if args.json else sys.stderr)
        return EXIT_USAGE
    print(json.dumps(out, indent=1) if args.json else alternative.render(out))
    return out["exit_code"]


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(
        prog="clean_core_checker.py",
        description="Is this standard SAP object allowed at this Clean Core level, on this "
                    "product and release? Every object asked for is answered: allowed, not "
                    "allowed, or not verified.")
    p.add_argument("objects", nargs="*", help="standard SAP object names; commas also separate")
    p.add_argument("--system-type", choices=SYSTEM_TYPES,
                   help="target product (default public_cloud)")
    p.add_argument("--version", help="release list for private_cloud / on_premise, e.g. 2023_3 "
                                     "(S/4HANA 2023 FPS03); default latest")
    p.add_argument("--s4core", help="S4CORE release instead of --version (107, 108, 109)")
    p.add_argument("--sp", help="S4CORE support package, with --s4core")
    p.add_argument("--level", choices=LEVELS, help="highest acceptable Clean Core level (default A)")
    p.add_argument("--profile", choices=tuple(PROFILES),
                   help="the project's Clean Core profile (the brief's clean_core line); "
                        "decides what each level means, instead of --level")
    p.add_argument("--list-profiles", action="store_true",
                   help="print the profile table as JSON and exit")
    p.add_argument("--json", action="store_true", help="print the whole result as JSON")
    p.add_argument("--type", choices=tuple(hub_search.TYPES), dest="hub_type",
                   help="search: only APIs, CDS views or BAdIs")
    p.add_argument("--limit", type=int, default=10, help="search: at most this many rows (default 10)")
    p.add_argument("--words", help="alternative: business words to search the hub catalog with "
                                   "when SAP names no successor")
    p.add_argument("--from-source", action="append", default=[], metavar="FILE",
                   help="also check the standard objects this saved ABAP/CDS source refers to "
                        "statically (repeatable)")
    args = p.parse_args(argv)

    if args.list_profiles:
        print(json.dumps({n: _profile_block(n) for n in PROFILES}, indent=1))
        return EXIT_ALL_VERIFIED

    objects = list(args.objects)
    # `compliance MARA,BSEG` is how ts-generator spelled a batch call; the word
    # was never a subcommand and used to be checked as an object name.
    if objects and objects[0].lower() == "compliance":
        objects = objects[1:]
    if objects and objects[0].lower() == "search":
        return _search_cli(" ".join(objects[1:]), args)
    if objects and objects[0].lower() == "alternative":
        return _alternative_cli(split_names(objects[1:]), args)
    from_source: Dict[str, List[str]] = {}
    for path in args.from_source:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                from_source[path] = names_from_source(fh.read())
        except OSError as e:
            print(f"error: cannot read {path}: {e.strerror or e}", file=sys.stderr)
            return EXIT_USAGE
        objects += [n for n in from_source[path] if n not in objects]
    if args.from_source and not objects:
        note = "no static reference to a standard object found in " + ", ".join(args.from_source) + " -- " + NOT_READ
        print(json.dumps({"from_source": from_source, "note": note}, indent=1)
              if args.json else note)
        return EXIT_ALL_VERIFIED
    if not objects:
        p.print_usage()
        print("error: give at least one object name", file=sys.stderr)
        return EXIT_USAGE

    try:
        run = check_compliance(objects, args.system_type, args.version, args.level,
                               args.s4core, args.sp, args.profile)
    except TargetError as e:
        if args.json:
            print(json.dumps({"error": str(e), "exit_code": EXIT_USAGE}, indent=1))
        else:
            print(f"error: {e}", file=sys.stderr)
        return EXIT_USAGE

    if from_source:
        run["from_source"] = from_source
    text = render_text(run)
    if from_source and not args.json:
        text = "\n".join(f"Read from {f}: {', '.join(n) or '(no static reference)'}"
                         for f, n in from_source.items()) + f"\nNote: {NOT_READ}\n" + text
    print(json.dumps(run, indent=1) if args.json else text)
    return run["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
