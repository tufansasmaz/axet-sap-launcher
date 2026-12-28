#!/usr/bin/env python3
"""A table's technical settings (buffering) through ADT -- the resource Eclipse's "Technical
Table Settings" editor uses (2026-12-10, S25 discovery):

    /sap/bc/adt/ddic/db/settings/{table}{?corrNr,lockHandle,version,accessMode,_action}
    type TABL/DTT, content application/vnd.sap.adt.table.settings.v2+xml

A DDL push does not carry buffering (measured: pushed, SAP accepted it, buffering stayed off),
so it is set here: GET the document, LOCK (with corrNr when the table is transportable), PUT it
back with only <ts:buffering> changed, UNLOCK, activate. CTS records the change in the request
as Eclipse would (a LIMU TABT row). Moved here from atc-solver's table_buffer_set.py on
2026-12-12 so the engine can buffer a new customizing table itself (adt_push, delivery class
C/G); table_buffer_set.py imports these.
"""
from __future__ import annotations

import re

SETTINGS_URI = "/sap/bc/adt/ddic/db/settings/"
SETTINGS_CT = "application/vnd.sap.adt.table.settings.v2+xml"
LOCK_ACCEPT = ("application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result;q=0.8, "
               "application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result2;q=0.9")
# Domain fixed values measured from DD07T (2026-11-05): BUFALLOW N/X/A, PUFFERUNG
# blank/X/G/P. 'E' and a blank BUFALLOW do not exist.
EXPECTED = {
    "FULL":   {"bufallow": "X", "pufferung": "X"},
    "SINGLE": {"bufallow": "X", "pufferung": "P"},
    "NONE":   {"bufallow": "N", "pufferung": ""},
}
MODE_TEXT = {"FULL": "fully buffered", "SINGLE": "single records", "NONE": "buffering not allowed"}


def expected_for(buffering: str) -> dict:
    if buffering.startswith("GENERIC:"):
        return {"bufallow": "X", "pufferung": "G"}
    return EXPECTED[buffering]


def buffering_xml(buffering: str, key_fields: str) -> str:
    """The <ts:buffering> element of the settings document for one mode.

    allowed / type carry DD09L's BUFALLOW / PUFFERUNG values unchanged (measured: the
    GET of a table with BUFALLOW N answers <ts:allowed>N</ts:allowed><ts:type/>)."""
    want = expected_for(buffering)
    if buffering.startswith("GENERIC:"):
        key_fields = buffering.split(":", 1)[1]
    typ = f"<ts:type>{want['pufferung']}</ts:type>" if want["pufferung"] else "<ts:type/>"
    return (f"<ts:buffering><ts:allowed>{want['bufallow']}</ts:allowed>{typ}"
            f"<ts:areaKeyFields>{key_fields}</ts:areaKeyFields></ts:buffering>")


def with_buffering(doc: str, buffering: str) -> str | None:
    """The settings document with only <ts:buffering> replaced; None if it has none."""
    m = re.search(r"<ts:buffering>.*?</ts:buffering>|<ts:buffering/>", doc, re.S)
    if not m:
        return None
    k = re.search(r"<ts:areaKeyFields>(\d+)</ts:areaKeyFields>", m.group(0))
    return doc[:m.start()] + buffering_xml(buffering, k.group(1) if k else "0") + doc[m.end():]


def lock_result(text: str) -> dict:
    def get(tag_name: str) -> str:
        m = re.search(rf"<{tag_name}>(.*?)</{tag_name}>", text or "", re.S)
        return m.group(1).strip() if m else ""
    return {"handle": get("LOCK_HANDLE"), "corrnr": get("CORRNR"), "is_local": get("IS_LOCAL")}


def lock_conflict(lock: dict, transport: str) -> str:
    """'' when CTS took the lock under the request asked for (or under its task)."""
    got = lock.get("corrnr", "")
    if not transport or not got or got == transport:
        return ""
    return got  # the caller asks E070 whether it is a task of `transport`


def adt_write(adt, table: str, buffering: str, transport: str, task_of=None) -> dict:
    """GET -> LOCK -> PUT -> UNLOCK -> activate the table's technical settings.

    task_of(corrnr) -> parent request, used only when the lock names another number."""
    uri = SETTINGS_URI + table.lower()
    url = adt.url + uri
    base = {"sap-client": adt.client}
    if not getattr(adt, "csrf_token", None):
        adt.fetch_csrf_token()
    hdr = {"X-sap-adt-sessiontype": "stateful", "x-csrf-token": adt.csrf_token}
    try:
        r = adt.session.get(url, params=base, headers={**hdr, "Accept": SETTINGS_CT})
    except Exception as exc:  # noqa: BLE001 -- say what failed
        return {"ok": False, "error": "request_failed", "message": f"{type(exc).__name__}: {exc}"}
    if r.status_code == 404:
        return {"ok": False, "error": "not_found",
                "message": f"{table}: ADT has no technical settings for it (does the table exist?)"}
    if r.status_code != 200:
        return {"ok": False, "error": "read_failed", "message": f"HTTP {r.status_code}: {r.text[:300]}"}
    doc = with_buffering(r.text, buffering)
    if doc is None:
        return {"ok": False, "error": "bad_document",
                "message": "the settings document has no <ts:buffering>; nothing was written"}
    lp = {**base, "_action": "LOCK", "accessMode": "MODIFY"}
    if transport:
        lp["corrNr"] = transport
    lr = adt.session.post(url, params=lp, headers={**hdr, "Accept": LOCK_ACCEPT})
    lock = lock_result(lr.text)
    if lr.status_code != 200 or not lock["handle"]:
        return {"ok": False, "error": "lock_failed",
                "message": f"HTTP {lr.status_code}: {re.sub(r'<[^>]+>', ' ', lr.text or '')[:300].strip()}"}
    out = {"ok": False, "transport": lock["corrnr"]}
    try:
        other = lock_conflict(lock, transport)
        if other and (task_of is None or task_of(other) != transport):
            out.update(error="other_request",
                       message=f"CTS locked {table} under {other}, not {transport}: the table is "
                               f"already in that request. Nothing was written; ask the consultant.")
            return out
        if not transport and lock["is_local"] != "X":
            out.update(error="transport_required",
                       message=f"CTS says {table} is transportable but no --transport was given; "
                               f"nothing was written.")
            return out
        pp = {**base, "lockHandle": lock["handle"]}
        if transport:
            pp["corrNr"] = transport
        pr = adt.session.put(url, params=pp, data=doc.encode("utf-8"),
                             headers={**hdr, "Content-Type": SETTINGS_CT + "; charset=utf-8",
                                      "Accept": SETTINGS_CT})
        if pr.status_code not in (200, 204):
            out.update(error="write_failed",
                       message=f"HTTP {pr.status_code}: {re.sub(r'<[^>]+>', ' ', pr.text or '')[:300].strip()}")
            return out
    finally:
        ur = adt.session.post(url, params={**base, "_action": "UNLOCK", "lockHandle": lock["handle"]},
                              headers=hdr)
        if ur.status_code not in (200, 204):
            out["unlock"] = f"UNLOCK answered HTTP {ur.status_code}: the lock may still be held (SM12)"
    act = adt.activate_object(table, uri)
    if not act.get("success"):
        errs = "; ".join(str(e.get("message")) for e in act.get("errors") or []) or act.get("response", "")[:300]
        out.update(error="activate_failed",
                   message=f"written but NOT active: {errs} -- activate the table in SE11/ADT")
        return out
    out.update(ok=True, message=f"{table} buffering set to {buffering} and activated"
                                + (f", recorded in {lock['corrnr'] or transport}" if transport else " ($TMP)"))
    return out
