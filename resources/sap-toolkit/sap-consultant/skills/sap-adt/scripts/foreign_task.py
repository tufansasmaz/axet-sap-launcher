#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A write into an object that sits in another user's open request (P18, 2026-12-23).

Ordinary CTS: a lead opens one request, every developer works in a task of their own
under it. A consultant without such a task cannot lock the object: SAP answers the lock
with IS_LINK_UP='X' and the engine refuses, correctly, with the owner's name -- and the
consultant then had to ask the lead to "add a user" in SE09 or open the task in SE09 by
hand, which is what adt_add_transport_task does when SAP allows it.

So before a write the engine asks here first, and before the person is asked for a yes
(2026-12-25, the user: "her seferinde transport sormasin, objenin transportunu kendi
bulsun"):

  plan()         which request this write goes to, read from E071/E070 only:
                 - SAP HOLDS the object (E071-LOCKFLAG) in one open request (D/L), anybody's:
                   that one, with the logon user's open task in it, or with the note that one
                   will be opened. An entry that is only listed, and a transport of copies,
                   hold nothing and never decide (2026-12-26);
                 - another request was named and SAP holds the object in its own: refused
                   (`locked_in_request`), because SAP takes no other request for it;
                 - that request is one SAP opened by itself, or its title cannot be read: refused
                   (`ghost_request`), as SAPClient._find_existing_transport does; only a person
                   who names that very number writes there (2026-12-26);
                 - held in several, or the lookup failed: the person is asked, with the reason;
                 - held in none: the named or pinned request, else the person is asked, with
                   their own open requests as choices. A request is never opened here.
  ensure_task()  the logon user's task under a request: an existing modifiable one is
                 reused, else SAP is asked to open one (SE09 "Add User") and the new task
                 is read back from E070 before anything is written. SAP decides who may
                 (the owner, or S_TRANSPRT); a refusal comes back with SAP's own text and
                 "ask the owner to add you in SE09" -- never a workaround.

plan() writes nothing, so a "no" in the approval window leaves nothing in SAP: the task is
opened by the write itself, after the yes. One case still needs add_task=True: a request of
someone else that only the caller names (the object is in no request). SAP says nothing
about that number, so the agent has to have it from the person.

`read(sql) -> rows` and `add(request, user)` are the caller's: this file sends nothing.
PENDING remembers, in this process only, the request and owner of each plan that opens a
task (by object), so the approval window can say whose request it is; display only, never
a yes. Stdlib only; ASCII output.
"""
from __future__ import annotations

import re

_REQ = re.compile(r"^[A-Z0-9]{3}K\d{6}$")
PENDING: dict = {}      # object -> {"request", "owner"}, from needs_task answers (display only)


def _q(s: str) -> str:
    return str(s or "").replace("'", "''").strip().upper()


def _mod(status) -> bool:
    return str(status or "").strip().upper() in ("D", "L")


def request_of(read, trkorr: str):
    """(request, owner, status) of a request or of a task's request; None when unknown."""
    t = _q(trkorr)
    if not _REQ.match(t):
        return None
    rows = read(f"SELECT trkorr, trstatus, as4user, strkorr FROM e070 WHERE trkorr = '{t}'") or []
    if not rows:
        return None
    _, status, owner, parent = (list(rows[0]) + [""] * 4)[:4]
    if (parent or "").strip():
        return request_of(read, parent)
    return t, str(owner or "").strip().upper(), str(status or "").strip().upper()


def tasks_of(read, request: str) -> list:
    rows = read(f"SELECT trkorr, as4user, trstatus, trfunction FROM e070 WHERE strkorr = '{_q(request)}'") or []
    return [{"task": r[0], "owner": str(r[1] or "").strip().upper(), "status": r[2], "type": r[3]}
            for r in rows if r]


def my_task(read, request: str, me: str) -> str:
    me = _q(me)
    for t in tasks_of(read, request):
        if t["owner"] == me and _mod(t["status"]):
            return t["task"]
    return ""


def open_requests(read, names, type_code: str = "") -> list:
    """The modifiable requests that hold the object: [(request, owner, locked)]. `names`: the
    object, and what may hold it as a whole (a function module's group)."""
    found = {}
    for name, code in [(_q(n), "FUGR" if i else _q(type_code)) for i, n in enumerate(names) if _q(n)]:
        rows = read(
            "SELECT E071~TRKORR, E070~STRKORR, E070~AS4USER, E071~PGMID, E071~OBJECT, E071~LOCKFLAG, "
            "E070~TRFUNCTION "
            "FROM E071 JOIN E070 ON E071~TRKORR = E070~TRKORR "
            f"WHERE E071~OBJ_NAME = '{name}' AND E070~TRSTATUS IN ( 'D', 'L' )") or []
        for r in rows:
            flag = str(r[5] or "").strip() if len(r) > 5 else "X"
            r = list(r) + [""] * 7
            if _q(r[6]) == "T":
                continue          # a transport of copies: a list for another system, it holds nothing
            if code and _q(r[3]) == "R3TR" and _q(r[4]) != code:
                continue          # another type's object of the same name
            k = _q(r[1]) or _q(r[0])
            # CTS locks an object in the request that recorded it; an entry without the flag was
            # only added to a list and does not keep the object out of another request
            found[k] = found.get(k, False) or bool(flag)
    out = []
    for k, locked in found.items():
        req = request_of(read, k)
        if req and _mod(req[2]) and req[0] not in [o[0] for o in out]:
            out.append((req[0], req[1], locked))
    return out


def title_of(read, request: str) -> str:
    """The request's title in any language, '' when it has none or cannot be read. SAP's own title
    for a generated request wins over a translation next to it."""
    from ghost_title import is_ghost_title
    try:
        rows = read(f"SELECT as4text FROM e07t WHERE trkorr = '{_q(request)}'") or []
    except Exception:  # noqa: BLE001 -- unknown is '', and the caller refuses
        return ""
    texts = [str(r[0] or "").strip() for r in rows if r]
    return next((t for t in texts if is_ghost_title(t)), next((t for t in texts if t), ""))


def ghost_answer(obj: str, request: str, title: str, named: str = "") -> dict:
    """The object sits in a request SAP generated, or in one whose title nobody can read."""
    what = (f"a request SAP opened by itself ('{title}')" if title
            else "a request whose title could not be read, so it may be one SAP opened by itself")
    return {"ok": False, "success": False, "error": "ghost_request", "error_type": "GhostRequest",
            "object": obj, "request": request, "gate": "transport", "sent": False,
            "message": (f"{obj} is recorded in {request}, {what}"
                        + (f", not in {named}" if named else "") + ". Nothing was written."),
            "fix": (f"tell the person. In SE09 they take {obj} out of {request} (or move it to the request they "
                    f"want: Utilities -> Reassign), then repeat the call with transport=<that request>; "
                    f"adt_check_scatter shows the entries. Only if they say {request} itself is theirs: repeat "
                    f"with transport={request}.")}


def own_requests(read, me: str) -> list:
    """The user's open requests, newest first: the choices when the object is in none."""
    from ghost_title import is_ghost_title
    rows = read("SELECT trkorr FROM e070 WHERE as4user = '%s' AND strkorr = '' AND trfunction = 'K' "
                "AND trstatus IN ( 'D', 'L' )" % _q(me)) or []
    out = []
    for t in sorted((_q(r[0]) for r in rows if r), reverse=True)[:8]:
        text = title_of(read, t)
        if not is_ghost_title(text):
            out.append({"request": t, "description": text})
    return out


def _ask(reason: str, obj: str, message: str, **more) -> dict:
    return {"ok": False, "success": False, "error": "ask_transport", "error_type": "NoTransportResolved",
            "reason": reason, "object": obj, "message": message + " Nothing was written.",
            "fix": ("ask the person once which request to use (offer `choices`, and any other number they "
                    "want to type), then repeat the call with transport=<that number>. For other objects of "
                    "the same package in this job use the same answer. Never pick or create one yourself."),
            "gate": "transport", "sent": False, **more}


def plan(read, names, type_code: str, me: str, named: str = "", pinned: str = "", title=None) -> dict:
    """{"request", "owner", "task", "opens_task", "source"} of this write, or {"refusal": answer}.
    title(request): its text, for a system that keeps E07T from SQL; else title_of reads it."""
    from ghost_title import is_ghost_title
    me, obj = _q(me), _q(names[0])
    title = title or (lambda r: title_of(read, r))
    try:
        held = open_requests(read, names, type_code)
        want = request_of(read, named) if _q(named) else None
        if want and not _mod(want[2]):
            return {"refusal": _ask("released", obj, f"{want[0]} is already released.", choices=own_requests(read, me))}
        same = [h for h in held if want and h[0] == want[0]]
        locked = [h for h in held if h[2]]
        if _q(named) and not same and locked:
            h = locked[0]
            text = title(h[0])
            if is_ghost_title(text):
                return {"refusal": ghost_answer(obj, h[0], text, _q(named))}
            return {"refusal": {
                "ok": False, "success": False, "error": "locked_in_request", "object": obj, "request": h[0],
                "owner": h[1], "named": _q(named), "gate": "transport", "sent": False,
                "message": (f"SAP holds {obj} in {h[0]} (owner {h[1]}) until that request is released, so it "
                            f"cannot be written to {_q(named)}. Nothing was written."),
                "fix": (f"tell the person so. To write to {h[0]}, repeat the call without transport. Moving the "
                        f"object to another request is theirs to do (SE03).")}}
        if any(h[2] for h in same) or not _q(named) and len(locked) == 1:
            req, owner = (same or locked)[0][:2]
            source = "object"
            text = "" if same else title(req)
            if not same and (not text or is_ghost_title(text)):
                return {"refusal": ghost_answer(obj, req, text)}
        elif not _q(named) and locked:
            return {"refusal": _ask("several", obj, f"{obj} is in more than one open request.",
                                    choices=[{"request": h[0], "owner": h[1]} for h in locked
                                             if not is_ghost_title(title(h[0]))])}
        else:
            t = want or (request_of(read, pinned) if _q(pinned) else None)
            if not t and _q(named):
                return {"request": _q(named), "owner": "", "task": "", "opens_task": False, "source": "named"}
            if not t or not _mod(t[2]):
                return {"refusal": _ask("not_recorded", obj, f"{obj} is in no open request yet.",
                                        choices=own_requests(read, me))}
            req, owner, source = t[0], t[1], "named" if want else "pinned"
        task = my_task(read, req, me)
    except Exception as exc:  # noqa: BLE001 -- SAP's own reason goes to the person
        if _q(named) or _q(pinned):
            return {}             # as before: the lock's own refusal still stands behind it
        return {"refusal": _ask("lookup_failed", obj, f"The request of {obj} could not be read: {str(exc)[:200]}.")}
    opens = bool(me) and owner != me and not task
    if opens:
        PENDING[obj] = {"request": req, "owner": owner}
    return {"request": req, "owner": owner, "task": task, "opens_task": opens, "source": source}


def needs_task_answer(h: dict) -> dict:
    """A request of someone else that only the caller names: nothing written, and the one way on."""
    return {"ok": False, "success": False, "error": "needs_task", "error_type": "NeedsTask",
            "needs_task": dict(h), "sent": False,
            "message": (f"{h['request']} is a request of {h['owner']}, and you have no task in it. "
                        f"Nothing was written."),
            "fix": (f"only if the person named {h['request']} for {h['object']}: retry the same call with "
                    f"add_task=True, which opens a task for them there and writes. Otherwise ask them "
                    f"which request to use. Do not choose another request yourself.")}


def ensure_task(read, add, request: str, me: str, owner: str = "") -> dict:
    """The logon user's modifiable task under `request`: reused, or opened and verified in E070."""
    req, me = _q(request), _q(me)
    before = tasks_of(read, req)
    mine = [t for t in before if t["owner"] == me and _mod(t["status"])]
    if mine:
        return {"ok": True, "transport": req, "user": me, "task": mine[0]["task"], "created": False,
                "tasks": before}
    try:
        add(req, me)
    except Exception as exc:  # noqa: BLE001 -- SAP's own words go back to the person
        who = owner or "the request owner"
        return {"ok": False, "error": "task_refused", "transport": req, "user": me,
                "message": (f"SAP did not open a task for {me} under {req}: {str(exc)[:300]} "
                            f"Ask {who} to add you to {req} in SE09.")}
    after = tasks_of(read, req)
    known = {t["task"] for t in before}
    new = [t for t in after if t["task"] not in known and t["owner"] == me]
    if not new:
        return {"ok": False, "error": "not_verified", "transport": req, "user": me, "tasks": after,
                "message": "SAP accepted the call but no new task for the user is in E070; check SE09."}
    return {"ok": True, "transport": req, "user": me, "task": new[0]["task"], "created": True, "tasks": after}
