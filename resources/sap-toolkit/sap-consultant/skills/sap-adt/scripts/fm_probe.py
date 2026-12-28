#!/usr/bin/env python3
"""fm_probe.py - ask SAP whether a function module exists before calling it over SOAP-RFC.

/sap/bc/soap/rfc answers a call to a missing function module with a short dump
(CALL_FUNCTION_NOT_FOUND in CL_HTTP_EXT_SOAPHANDLER_RFC). The kit's scripts call their own
Z function modules and install one on first use when SAP says "not found", so every first
use on a system used to leave a dump in ST22 (NR4, 2026-12-16: ZND_FM_FORM_PDF).
RFC_FUNCTION_SEARCH answers the same question with a classic exception (NO_FUNCTION_FOUND),
which the SOAP handler turns into a fault and no dump.

Only customer names are asked (Z, Y, /namespace/); a standard function module is there.
A module found is remembered for the process; a missing one is asked again, because the
caller may install it next. When the probe cannot tell (no answer, refused, an old system),
the caller goes on as before: the check may only ever remove a dump, never block a call.

The caller hands in its own POST, so the probe travels on the caller's session, logon
language and client:
    post(envelope: str) -> (status_code: int, text: str)
    if fm_probe.missing(post, system_key, "ZND_FM_FORM_PDF"):
        return fm_probe.MissingResponse("ZND_FM_FORM_PDF")
"""
from __future__ import annotations

import re
from typing import Callable

RFC_NS = "urn:sap-com:document:sap:rfc:functions"
_CUSTOMER = re.compile(r"^(Z|Y|/[A-Z0-9_]+/)[A-Z0-9_/]*$")
_present: set[tuple[str, str]] = set()


def needs_check(fm: str) -> bool:
    return bool(_CUSTOMER.match((fm or "").upper()))


def envelope(fm: str) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<soap-env:Envelope xmlns:soap-env="http://schemas.xmlsoap.org/soap/envelope/" '
            f'xmlns:urn="{RFC_NS}"><soap-env:Header/><soap-env:Body>'
            f'<urn:RFC_FUNCTION_SEARCH><FUNCNAME>{fm}</FUNCNAME><FUNCTIONS/></urn:RFC_FUNCTION_SEARCH>'
            '</soap-env:Body></soap-env:Envelope>')


def verdict(fm: str, status: int, text: str) -> bool | None:
    """True: it exists. False: SAP says no such module. None: the answer says neither."""
    text = text or ""
    if status < 400 and re.search(rf"<FUNCNAME>{re.escape(fm)}</FUNCNAME>", text):
        return True
    if "NO_FUNCTION_FOUND" in text:
        return False
    return None


def missing(post: Callable[[str], tuple[int, str]], system_key: str, fm: str) -> bool:
    """True only when SAP itself said the module does not exist."""
    fm = (fm or "").upper()
    if not needs_check(fm) or (system_key, fm) in _present:
        return False
    try:
        status, text = post(envelope(fm))
    except Exception:  # noqa: BLE001 - the probe never blocks the real call
        return False
    seen = verdict(fm, status, text)
    if seen:
        _present.add((system_key, fm))
    return seen is False


def fault_text(fm: str) -> str:
    """The words SAP's own fault uses, so every caller's "not found" test still matches."""
    return (f'Function module "{fm.upper()}" not found. (checked with RFC_FUNCTION_SEARCH '
            'before calling it, so no short dump was written)')


def fault_envelope(fm: str) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/">'
            '<SOAP-ENV:Body><SOAP-ENV:Fault><faultcode>SOAP-ENV:Server</faultcode>'
            f'<faultstring>{fault_text(fm)}</faultstring></SOAP-ENV:Fault>'
            '</SOAP-ENV:Body></SOAP-ENV:Envelope>')


class MissingResponse:
    """Stands in for the requests.Response of a call that was not sent."""

    def __init__(self, fm: str):
        self.status_code = 500
        self.text = fault_envelope(fm)
        self.content = self.text.encode("utf-8")
        self.ok = False
        self.headers: dict[str, str] = {"Content-Type": "text/xml; charset=utf-8"}
