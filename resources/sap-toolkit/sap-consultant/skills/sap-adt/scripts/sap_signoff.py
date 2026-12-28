#!/usr/bin/env python3
"""sap_signoff.py - one sign-in per script run, and a sign-off when the run ends.

Every request that signs in with user and password opens a login session on the SAP side
(SECURITY_CONTEXT, cookie SAP_SESSIONID_<SID>_<client>) that lives for 30 minutes. The kit's
scripts signed in anew for every call, the engine for every SQL, and never signed off. Measured on S25, 2026-12-26: 138 such
sessions of one user after 18 minutes of work; from then on SAP gave a new program no session
cookie, and every lock, push and FM install of a NEW process answered 400 "Session not found",
while reads and a process that already had its session went on. It cleared itself as they ran out.

    keep(url, user, client, response, verify)   after a call: remember the session it opened
    cookies(url, user, client)                  for the next call of this process
    at exit: each session remembered here is signed off (/sap/public/bc/icf/logoff)

Only sessions this process opened with user and password are signed off, never a SAML / SSO one:
there the cookie is the person's own sign-in. A failed sign-off is silent; SAP ends it in time.
Standard library and `requests` only.
"""
from __future__ import annotations

import atexit

LOGOFF = "/sap/public/bc/icf/logoff"
_open: dict[tuple[str, str, str], dict] = {}
_http = None


def _key(url: str, user: str, client: str) -> tuple[str, str, str]:
    return (url or "").rstrip("/"), (user or "").upper(), client or ""


def has_session(names) -> bool:
    return any(str(n).lower().startswith("sap_sessionid") for n in names)


def cookies(url: str, user: str, client: str) -> dict:
    return dict((_open.get(_key(url, user, client)) or {}).get("cookies") or {})


def keep(url: str, user: str, client: str, response, verify=True) -> None:
    """Remember the login session a response opened. Never raises: a call must not fail on this."""
    try:
        got = {c.name: c.value for c in response.cookies}
    except (AttributeError, TypeError):
        return
    if has_session(got):
        old = _open.get(_key(url, user, client))
        if old and any(old["cookies"].get(k) not in (None, v) for k, v in got.items() if has_session([k])):
            sign_off(old, _key(url, user, client))      # SAP opened a second one: end the first
        _open[_key(url, user, client)] = {"cookies": got, "verify": verify}


def _get(url: str, **kw):
    """GET on a connection of its own that stays open between sign-offs, and keeps no cookie."""
    global _http
    import requests
    if _http is None:
        _http = requests.Session()
    try:
        return _http.get(url, **kw)
    finally:
        _http.cookies.clear()


def sign_off(rec: dict, key: tuple[str, str, str], timeout: int = 5) -> int:
    try:
        return _get(key[0] + LOGOFF, params={"sap-client": key[2]} if key[2] else None,
                    cookies=rec["cookies"], verify=rec["verify"], timeout=timeout,
                    allow_redirects=False).status_code
    except Exception:  # noqa: BLE001 -- SAP ends it by itself
        return 0


def sign_off_all() -> int:
    n = 0
    while _open:
        key, rec = _open.popitem()
        n += bool(sign_off(rec, key))
    return n


def at_exit(client) -> None:
    """Sign off an engine client (SAPADTClient) of a one-run script; the ADT server closes its own."""
    def end() -> None:
        try:
            if getattr(getattr(client, "_auth_provider", None), "auth_type", "") == "saml":
                return
            jar = {c.name: c.value for c in client.session.cookies}
            if has_session(jar):
                sign_off({"cookies": jar, "verify": client.session.verify}, _key(client.url, "", client.client))
        except Exception:  # noqa: BLE001
            pass
    atexit.register(end)


atexit.register(sign_off_all)
