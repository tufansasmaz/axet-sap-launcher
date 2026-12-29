#!/usr/bin/env python3
"""Compare what a deploy is about to send with what the target holds now.

Part of stage 3 (transfer_deploy.py). out/ is not always where the target's
current source came from: a later run, a hand fix in SE80, or a deploy from
another plan can all have changed an object since this plan last wrote it
(DAD -> NR4, 2026-12-16: objects deployed by later _cNN runs and by hand sat
beside out/ files that would have overwritten them). Before anything is
written, each source object is read off the target and put in one class:

    new        not on the target                     -> deploy
    same       the target already holds this text    -> skip ("already on target")
    layout     only blank lines differ               -> deploy (no one's change is lost)
    template   the target holds only SAP's generated skeleton -> deploy
    ours       the target holds what THIS plan sent last time -> deploy
    changed    the target differs from what this plan sent last time -> STOP
    no-record  the target differs and this plan never sent it      -> STOP
    unreadable the target could not be read          -> STOP

A STOP object is deployed only with --overwrite <NAME> (or --overwrite-all),
given after the person has seen the difference and said yes.

Texts are compared normalised: LF line ends, trailing blanks dropped, blank
lines ignored. The blank-line rule is deliberate: sources extracted before
fd3bb2bf carry a blank line after every line, and that damage is not a change
anyone made. Such an object is `layout`, not `same`: it is written, because
writing it is exactly how a repaired out/ (transfer_normalize.py) reaches the
target, and nothing but blank lines is replaced.

What this plan sent is recorded per object in runs/deployed.json, after each
object lands -- never before, so a failed write never reads as "ours".
"""
from __future__ import annotations

import datetime
import difflib
import hashlib
import json
from pathlib import Path

NEW, SAME, LAYOUT, TEMPLATE, OURS, CHANGED, NO_RECORD, UNREADABLE = (
    "new", "same", "layout", "template", "ours", "changed", "no-record", "unreadable")
DEPLOY = {NEW, LAYOUT, TEMPLATE, OURS}
STOP = {CHANGED, NO_RECORD, UNREADABLE}

RECORD_NAME = "deployed.json"


def lines_of(text: str) -> list[str]:
    """The lines that count: LF, trailing blanks dropped, blank lines left out."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return [ln.rstrip() for ln in text.split("\n") if ln.strip()]


def exact_lines(text: str) -> list[str]:
    """LF and trailing blanks only: blank lines still count."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return [ln.rstrip() for ln in text.rstrip("\n").split("\n")]


def digest(text: str) -> str:
    return hashlib.sha256("\n".join(lines_of(text)).encode("utf-8")).hexdigest()


# What SAP writes into an object it has just created, statement by statement.
# A failed first attempt leaves exactly this behind (NS4, 2026-12-16: a report
# whose push did not activate kept SAP's header comment and its REPORT line),
# and a retry must not stop on it as if a person had written it.
_SKELETON = (
    r"(report|program|function-pool)\s+[\w/]+(\s+message-id\s+[\w/]+)?",
    r"class\s+[\w/]+\s+definition(\s+(public|final|create\s+(public|protected|private)))*",
    r"class\s+[\w/]+\s+implementation",
    r"(public|protected|private)\s+section",
    r"endclass",
    r"interface\s+[\w/]+(\s+public)?",
    r"endinterface",
    r"define\s+(table|structure)\s+[\w/]+\s*\{\s*(key\s+client\s*:\s*abap\.clnt(\s+not\s+null)?\s*;)?\s*\}",
)


def is_template(text: str) -> bool:
    """Does `text` hold nothing but what SAP generates for a new object?"""
    import re
    code = []
    for ln in (text or "").replace("\r\n", "\n").split("\n"):
        body = ln.split('"', 1)[0].rstrip()
        if not body.strip() or body.lstrip().startswith("*") or ln.startswith("*"):
            continue
        if body.lstrip().startswith("@"):          # DDL annotations of a shell
            continue
        code.append(body.strip())
    joined = " ".join(code)
    stmts = [st.strip().lower() for st in re.split(r"\.(?=\s|$)", joined) if st.strip()]
    if not stmts:
        return True
    pats = [re.compile(r"^" + p + r"$", re.I) for p in _SKELETON]
    return all(any(p.match(re.sub(r"\s+", " ", st)) for p in pats) for st in stmts)


def classify(sent: str, target: str | None, recorded: str | None,
             read_error: str = "") -> str:
    if read_error:
        return UNREADABLE
    if target is None:
        return NEW
    have = digest(target)
    if have == digest(sent):
        return SAME if exact_lines(target) == exact_lines(sent) else LAYOUT
    if recorded and have == recorded:
        return OURS
    if is_template(target):
        return TEMPLATE
    return CHANGED if recorded else NO_RECORD


def summary(sent: str, target: str | None) -> str:
    """'+a -b, first difference at line n: <target line>' (normalised lines)."""
    if target is None:
        return ""
    want, have = lines_of(sent), lines_of(target)
    added = removed = 0
    first = None
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, have, want,
                                                       autojunk=False).get_opcodes():
        if op == "equal":
            continue
        removed += i2 - i1
        added += j2 - j1
        if first is None:
            first = (i1 + 1, have[i1] if i1 < len(have) else "(end of target)")
    if first is None:
        return "no difference"
    shown = first[1].strip()
    if len(shown) > 70:
        shown = shown[:67] + "..."
    return ("target has %d line(s) this run would remove and lacks %d it would add; "
            "first difference at target line %d: %s" % (removed, added, first[0], shown))


def read_target(session, name: str, kit_type: str, function_group: str = ""):
    """(text or None, error) -- None with no error means: not on the target."""
    kwargs = {"name": name, "object_type": kit_type}
    if function_group:
        kwargs["function_group"] = function_group
    try:
        res = session.call("adt_get_source", **kwargs)
    except Exception as exc:                       # the session itself failed
        return None, str(exc)[:200]
    if not isinstance(res, dict):
        return None, "unexpected answer"
    if res.get("ok") is not False and isinstance(res.get("source"), str):
        return res["source"], ""
    err = str(res.get("error") or "")
    msg = str(res.get("message") or "")
    if err == "not_found" or "404" in msg or "does not exist" in msg.lower():
        return None, ""
    return None, (err + ": " + msg).strip(": ")[:200] or "read failed"


# --- the record of what this plan sent -------------------------------------------

def record_path(base: Path) -> Path:
    return base / "runs" / RECORD_NAME


def load_record(base: Path) -> dict:
    p = record_path(base)
    if not p.is_file():
        return {}
    try:
        got = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def remember(base: Path, key: str, sent: str, target_system: str = "") -> None:
    """Record that `sent` landed for `key`. Call only after the write succeeded."""
    rec = load_record(base)
    rec[key] = {"sha": digest(sent),
                "at": datetime.datetime.now(datetime.timezone.utc)
                .strftime("%Y-%m-%dT%H:%M:%SZ"),
                **({"system": target_system} if target_system else {})}
    p = record_path(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(json.dumps(rec, indent=1, sort_keys=True).encode("utf-8"))
    tmp.replace(p)


def recorded_sha(record: dict, key: str) -> str | None:
    got = record.get(key)
    return got.get("sha") if isinstance(got, dict) else None


# --- overrides ---------------------------------------------------------------------

def overridden(key: str, name: str, overrides: set[str], all_: bool) -> bool:
    """--overwrite takes NAME or TYPE:NAME (TYPE/NAME also accepted)."""
    if all_:
        return True
    typ = key.split("/", 1)[0]
    return name.upper() in overrides or ("%s:%s" % (typ, name)).upper() in overrides \
        or key.upper() in overrides
