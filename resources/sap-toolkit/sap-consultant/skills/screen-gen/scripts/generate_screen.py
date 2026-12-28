#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""generate_screen.py - Generate a classic Dynpro screen + GUI status + titlebar.

ADT CANNOT create Dynpro screens or GUI statuses directly. The proven workaround
is a one-time, RFC-enabled generator function module (default ZND_FM_SCREEN_GEN) that
wraps RPY_DYNPRO_INSERT + RS_CUA_INTERNAL_* . Those FMs require a *dialog context*,
so the ADT classrun channel fails with 400 "Session Timed Out". This module calls
the generator over the SOAP-RFC channel (/sap/bc/soap/rfc), reusing the existing
SAPADTClient session (auth, SSL, sap-client) from the sap-adt skill.

Two entry points share one core:
  - generate_screen(adt, ...) -> structured dict  (importable; no stdout side-effects,
    safe for the stdio MCP server).
  - main()                    -> CLI wrapper that prints + returns an exit code.

NO SETUP STEP. If the generator FM is missing, the first call installs it into
$TMP — already Remote-Enabled, via SAP's own RPY_FUNCTIONMODULE_INSERT — and
retries. The install is announced and needs no transport. auto_install=False refuses it.

The generated names are DYNAMIC, derived from dynpro <n>:
    screen <n>, MODULE status_<n> / user_command_<n>, GUI status STAT<n>, title TIT<n>.
Your program's CALL SCREEN <n> + modules + SET PF-STATUS 'STAT<n>' + SET TITLEBAR
'TIT<n>' MUST use the same number.

Usage (a MAINTAINER tool: this command line opens its own SAP session. An agent
calls the engine's adt_generate_screen, which runs screen_tool.py on the engine's):
    py generate_screen.py --program ZAI_P_LIST --dynpro 0100 \
        --title "Liste" --screen-type DOCKING --transport TRXXXXXX --cwd /path/to/project
"""
import argparse
import re
import sys
from pathlib import Path
from html import unescape
from xml.sax.saxutils import escape

# Default generator FM name. The ABAP itself is NOT shipped under a fixed name —
# bootstrap/ZND_FM_SCREEN_GEN.func.abap is a reference template you install under your
# own name. Override per call via fm_name / --fm-name / env ABAP_SCREEN_GEN_FM.
import os

# The console on a Turkish Windows machine is cp1254. Anything printed that is
# not plain ASCII kills the process there -- including text this file never sees
# in its own source, because a Turkish path or object name arrives through a
# variable. The work is finished by then, so the output lands on disk and the
# consultant still reads a traceback and reports the tool as broken.
# See scripts/test_skill_scripts.py for the three times this was found and
# locally fixed before it was made an invariant.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
DEFAULT_FM_NAME = os.getenv('ABAP_SCREEN_GEN_FM', 'ZND_FM_SCREEN_GEN')
# Screen type FIELDS is served by a SECOND generator FM, not by a branch inside
# the first one. Two reasons, both from the NS4 run on 2026-09-03: the field-pair
# generator must not touch the GUI status (the ALV one creates STAT/TIT, and a
# detail popup re-generated ten times while its layout is tuned must not keep
# rewriting them), and the two take different parameters. The split is an
# implementation detail -- the consultant asks for a screen type.
DEFAULT_FIELDS_FM_NAME = os.getenv('ABAP_SCREEN_FIELDS_FM', 'ZND_FM_SCREEN_FIELDS')
DEFAULT_BUTTON_FM_NAME = os.getenv('ABAP_CUA_BUTTON_FM', 'ZND_FM_ADD_CUA_BUTTON')
RFC_NS = 'urn:sap-com:document:sap:rfc:functions'

# The application-toolbar button code lives in RSMPE_BUT-CODE, domain GUI_BCODE,
# which is CHAR 4. Menu and pfkey function codes are GUI_FUNC and go to 20, so a
# longer code looks fine everywhere else and only the toolbar drops it -- SAP
# truncates silently and the button binds to nothing. Measured on NS4
# 2026-09-03 with 'KALEMLR' (7 chars): status written, button never appeared.
MAX_FCODE_LEN = 4

# The same rule as the engine's guardrails.is_customer_program and screen_tool.is_customer_program,
# restated because this file must also refuse when it is called without them in front of it (the three
# are held equal in test_adt_engine.py). A program is the customer's when it is Z/Y, optionally inside a
# /NAMESPACE/ (/ACME/ZFOO): never because its name starts with a slash, SAP's own namespaces (/UI2/,
# /IWBEP/, /SAPAPO/ ...) do too.
_CUSTOMER_NAME = re.compile(r'^(/[A-Z0-9_]+/)?[ZY][A-Z0-9_]*$')
# The SAPL main program of such a function group. A group's dynpros belong to it, it starts with S
# whatever the group is, and the group decides whose it is.
_FG_MAIN_CUSTOMER = re.compile(r'^(/[A-Z0-9_]+/)?SAPL[ZY][A-Z0-9_]*$')

# What a failed status write on such a program most likely is. The generator FMs write the CUA of a
# function pool under tr_key-obj_type FUGR; a copy installed before that change passes PROG, which
# SAP refuses for a function pool (RS_CUA_INTERNAL_WRITE, TRDIR-SUBC F, message EU 651). The FMs are
# installed per system, so such a copy stays until somebody updates it.
_OLD_FM_HINT = (" On a function group's main program a common cause is a generator FM installed here before the "
                "kit's FMs learned function pools: it passes tr_key-obj_type PROG, which SAP refuses for a "
                "function pool. Update it (adt_generate_screen mode INSTALL with recreate=true) and call "
                "again, or maintain STAT/TIT in SE41.")


_RC_PARTS = re.compile(r'screen\([^)]*\) rc=(-?\d+);\s*status\([^)]*\) rc=(-?\d+);\s*generate rc=(-?\d+)')


def _rc_parts(ev_message):
    """The (screen, status, generate) return codes the generator FM names in EV_MESSAGE; None for a
    version of it that does not."""
    m = _RC_PARTS.search(ev_message or '')
    return tuple(int(g) for g in m.groups()) if m else None


def _customer_program(prog):
    """A program whose screens and GUI status may be written or deleted: Z/Y (optionally inside a
    /NAMESPACE/), or the main program of such a function group. One rule for every guard in this
    file (WRITE, DELETE, LAYOUT, status): the WRITE guard alone knew the function group, so a LAYOUT
    write and the CUA modes on the same program were still refused (found live, 15.12.2026), and
    `startswith('/')` let SAP's own namespaces through (found offline, the same day)."""
    return bool(_CUSTOMER_NAME.match(prog) or _FG_MAIN_CUSTOMER.match(prog))


# ---------------------------------------------------------------------------
# Core (no stdout side-effects — safe to import from the MCP server)
# ---------------------------------------------------------------------------

def _build_envelope(fm_name, params):
    """Build a SOAP-RFC envelope. params: ordered list of (tag, value); empties dropped."""
    body = ''.join(
        f'      <{tag}>{escape(str(value))}</{tag}>\n'
        for tag, value in params
        if value is not None and value != ''
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<soap-env:Envelope xmlns:soap-env="http://schemas.xmlsoap.org/soap/envelope/" '
        f'xmlns:urn="{RFC_NS}">\n'
        '  <soap-env:Header/>\n'
        '  <soap-env:Body>\n'
        f'    <urn:{fm_name}>\n'
        f'{body}'
        f'    </urn:{fm_name}>\n'
        '  </soap-env:Body>\n'
        '</soap-env:Envelope>\n'
    )


def _tag(text, name):
    """Namespace-tolerant single-tag extractor, XML entities resolved.

    Unescaped here rather than at each call site: EV_MESSAGE routinely carries
    quoted values (butcode='0100'), and a message that reaches the consultant as
    butcode=&#39;0100&#39; reads like a defect in the tool.
    """
    m = re.search(rf'<(?:\w+:)?{name}>(.*?)</(?:\w+:)?{name}>', text, re.DOTALL)
    return unescape(m.group(1)).strip() if m else None


def _fault_message(text):
    """Best human-readable SOAP-RFC fault message.

    SAP returns app faults as HTTP 500 with a GENERIC <faultstring> ("Internal Server
    Error") and the real reason in <detail><rfc:Error><message>...</message>. Prefer the
    detail message; fall back to faultstring. Returns (message, type) or (None, None).
    """
    from html import unescape
    detail = _tag(text, 'message')
    fault = _tag(text, 'faultstring')
    rfc_type = _tag(text, 'type')
    raw = detail or fault
    return (unescape(raw).strip() if raw else None, rfc_type)


def _fm_probe():
    """sap-adt's fm_probe (is the function module there, asked without a short dump), or None."""
    try:
        import fm_probe
        return fm_probe
    except ImportError:
        pass
    here = Path(__file__).resolve().parents[2] / "sap-adt" / "scripts"
    if here.is_dir() and str(here) not in sys.path:
        sys.path.append(str(here))
    try:
        import fm_probe
        return fm_probe
    except ImportError:
        return None


def _post_rfc(adt, envelope, language=None):
    """POST a SOAP-RFC envelope on the ADT session. Returns the response.

    /sap/bc/soap/rfc rather than ADT's own channel, and that is not a
    preference: RPY_DYNPRO_INSERT and RS_CUA_INTERNAL_WRITE need a dialog
    context, and from adt_classrun they answer 400 "Session Timed Out". The
    session is borrowed from sap-adt so the auth, SSL and sap-client are the
    ones already established.
    """
    base_url = adt.url.rstrip('/')
    lang = language or getattr(adt, 'language', None) or 'EN'
    url = f"{base_url}/sap/bc/soap/rfc?sap-client={adt.client}&sap-language={lang}"
    headers = {
        'Content-Type': 'text/xml; charset=utf-8',
        'Accept': 'text/xml',
        'SOAPAction': '""',
    }
    timeout = getattr(adt, 'timeout_long', None) or getattr(adt, 'timeout_default', 60)

    def post(data):
        return adt.session.post(url, data=data.encode('utf-8'), headers=headers, timeout=timeout)

    # a missing customer FM is asked about first: calling it would leave a dump in ST22
    m = re.search(r'<urn:([A-Z0-9_/]+)>', envelope)
    probe = _fm_probe()
    if m and probe is not None and probe.missing(
            lambda env: (lambda r: (r.status_code, r.text or ''))(post(env)),
            f"{base_url}|{adt.client}", m.group(1)):
        return probe.MissingResponse(m.group(1))
    return post(envelope)


def _auto_install(adt, fm_name, source_file, description):
    """Install the generator FM on first use. Returns (ok, message)."""
    import sys as _s
    from pathlib import Path as _P
    bs = _P(__file__).resolve().parents[2] / 'screen-gen' / 'scripts'
    if str(bs) not in _s.path:
        _s.path.insert(0, str(bs))
    try:
        from bootstrap_fm import ensure_generator_fm
    except ImportError as exc:
        return False, f"bootstrap helper unavailable (screen-gen skill missing?): {exc}"
    return ensure_generator_fm(adt, fm_name, 'ZND_FG_AUTO_GEN', source_file, description)


def _tier_refusal(what):
    """AXET-TIER-GATE: refuse a write unless .conn_adt says ADT_SAP_TIER=DEV.

    aXet launcher adaptation (2026-09-23). The skill is installed on every system
    the technical consultant opens, QA and PRD included, so the gate lives here at
    write time. The engine's adt_generate_screen calls these functions without
    require_writable, and so does the CLI, so this is the only place that covers
    both. Fails CLOSED: if the guardrails cannot be loaded the tier is unknown and
    the write is refused. Returns None when the write may proceed, else a result dict.
    """
    eng = Path(__file__).resolve().parents[2] / 'sap-adt' / 'scripts'
    if eng.is_dir() and str(eng) not in sys.path:
        sys.path.insert(0, str(eng))
    try:
        from guardrails import require_writable, GuardrailViolation
    except ImportError as exc:
        return {"ok": False, "error": "guardrail_violation", "code": "GR_TIER",
                "message": f"{what} refused — the sap-adt guardrails could not be loaded "
                           f"({exc}), so the system tier cannot be verified. Writes are "
                           f"allowed only on a DEV system."}
    try:
        require_writable(what=what)
    except GuardrailViolation as gv:
        return gv.as_dict()
    return None


def _read_delete_result(out, mode, screen, rc):
    """ok / message of a READ or DELETE from the rc the generator FM answered."""
    out["ok"] = rc == 0
    if rc == 0:
        out["message"] = f"{mode} {screen} complete."
        return
    out["error"] = f"{mode.lower()}_failed"
    why = "no such screen, a lock or the transport" if mode == 'DELETE' else "no such screen or no authorization"
    out["message"] = f"{mode} {screen} failed: SAP answered rc={rc} ({why}?). See EV_MESSAGE."


def generate_screen(adt, program, dynpro='0100', title='Liste', screen_type='DOCKING',
                    cc_name='CC_ALV', mode='WRITE', recreate=False, transport=None,
                    language=None, fm_name=None, auto_install=True, **kwargs):
    """Call the generator FM over SOAP-RFC. Returns a structured dict.

    Args:
        adt: a SAPADTClient (SAPClient().adt_client) — provides .session/.url/.client/.language.
        program: target program (customer Z/Y namespace).
        dynpro: 4-digit screen number; drives all generated names.
        title: titlebar + dynpro description.
        screen_type: 'DOCKING' or 'CONTAINER'.
        cc_name: custom control name for CONTAINER.
        mode: 'WRITE' | 'READ' | 'DELETE'.
        recreate: delete + re-insert before write.
        transport: program's transport (never fabricate).
        language: sap-language for the call (defaults to connection language).
        fm_name: the installed generator FM name (defaults to DEFAULT_FM_NAME /
                 env ABAP_SCREEN_GEN_FM / 'ZND_FM_SCREEN_GEN'). The ABAP is a
                 reference template — install it under whatever name your project uses.

    Returns: {ok, rc, ev_rc, ev_message, http_status, message, error?, transport_warning?}
    """
    fm_name = (fm_name or DEFAULT_FM_NAME).upper()
    prog = (program or '').upper()
    mode = (mode or 'WRITE').upper()
    screen_type = (screen_type or 'DOCKING').upper()

    if screen_type in ('FIELDS', 'LAYOUT'):
        if screen_type == 'LAYOUT' and mode == 'WRITE':
            mode = 'WRITE_FULL'
        return generate_fields(adt, program=program, dynpro=dynpro, title=title,
                               fields=kwargs.get('layout') if screen_type == 'LAYOUT' else kwargs.get('fields'),
                               lines=kwargs.get('lines', 20),
                               columns=kwargs.get('columns', 100),
                               mode=mode, recreate=recreate, transport=transport,
                               language=language,
                               fm_name=kwargs.get('fields_fm_name'),
                               auto_install=auto_install,
                               verify=kwargs.get('verify', True),
                               subscreen=kwargs.get('subscreen', False))

    if mode != 'READ':
        refused = _tier_refusal(f"screen {mode} on {prog}")
        if refused:
            return refused

    # The engine already decided a function group's main program is the customer's and exists;
    # this is the same rule for a call that comes without the engine. DELETE is a write too, and
    # the generator FM has no namespace test of its own (RS_SCRP_DELETE gets the program as it is
    # given): a DELETE of SAPLSPO1 used to be sent from here (measured offline, 15.12.2026).
    if mode in ('WRITE', 'DELETE') and not _customer_program(prog):
        verb = 'delete a screen of' if mode == 'DELETE' else 'generate a screen in'
        return {"ok": False, "error": "guardrail_violation",
                "message": f"Refusing to {verb} non-customer program '{prog}'. "
                           "Target must be in the Z/Y customer namespace, or be the SAPL main "
                           "program of a Z/Y function group."}

    out = {}
    if mode == 'WRITE_FULL' and not transport:
        out["transport_warning"] = ("No transport supplied; will record against the program's "
                                     "open transport if any. Never fabricate a transport — "
                                     "list_transports + ask the user.")

    params = [
        ('IV_PROGRAM', prog),
        ('IV_DYNPRO', dynpro),
        ('IV_TRANSPORT', transport),
        ('IV_TITLE', title),
        ('IV_SCREEN_TYPE', screen_type),
        ('IV_CC_NAME', cc_name),
        ('IV_MODE', mode),
        ('IV_RECREATE', 'X' if recreate else ''),
    ]
    envelope = _build_envelope(fm_name, params)

    try:
        resp = _post_rfc(adt, envelope, language)
    except Exception as exc:
        out.update({"ok": False, "error": "request_failed",
                    "message": f"SOAP-RFC request failed (transport-level): {type(exc).__name__}: {exc}"})
        return out

    text = resp.text or ''
    out["http_status"] = resp.status_code

    fault_msg, _ = _fault_message(text)
    if resp.status_code >= 400 or fault_msg:
        low = (fault_msg or '').lower()
        if 'not found' in low or 'not exist' in low or 'unknown function' in low:
            # First use on this system: install the generator and try once more. It is a
            # per-system developer tool, so the alternative is handing the consultant a
            # setup errand in the middle of their task.
            if auto_install and fm_name == DEFAULT_FM_NAME:
                src = Path(__file__).resolve().parents[1] / 'bootstrap' / f'{fm_name}.func.abap'
                ok, msg = _auto_install(adt, fm_name, src,
                                        'Classic Dynpro screen + GUI status generator (RFC)')
                if ok:
                    retry = generate_screen(
                        adt, program=program, dynpro=dynpro, title=title,
                        screen_type=screen_type, cc_name=cc_name, mode=mode,
                        recreate=recreate, transport=transport, language=language,
                        fm_name=fm_name, auto_install=False)
                    retry["installed"] = msg
                    return retry
                out.update({"ok": False, "error": "fm_not_found",
                            "message": (f"Generator FM '{fm_name}' is missing and the "
                                        f"automatic install failed: {msg}")})
                return out
            out.update({"ok": False, "error": "fm_not_found",
                        "message": (f"Generator FM '{fm_name}' not found on this system: {fault_msg} "
                                    "Run the bootstrap (see SKILL.md), or pass "
                                    "fm_name/--fm-name to target an existing one.")})
            return out
        if resp.status_code == 404 and not fault_msg:
            out.update({"ok": False, "error": "http_error",
                        "message": "SOAP-RFC returned HTTP 404 — the /sap/bc/soap/rfc service path "
                                   "may be inactive (SICF)."})
            return out
        detail = fault_msg or text[:600]
        out.update({"ok": False, "error": "soap_fault" if fault_msg else "http_error",
                    "message": f"SOAP-RFC fault (HTTP {resp.status_code}): {detail}"})
        return out

    ev_rc = _tag(text, 'EV_RC')
    ev_message = _tag(text, 'EV_MESSAGE')
    if ev_rc is None:
        out.update({"ok": False, "error": "bad_response",
                    "message": f"Unexpected SOAP response (no EV_RC): {text[:600]}"})
        return out

    try:
        rc_int = int(ev_rc)
    except (TypeError, ValueError):
        rc_int = -1

    out.update({"rc": rc_int, "ev_rc": ev_rc, "ev_message": ev_message})

    if mode in ('READ', 'DELETE'):
        _read_delete_result(out, mode, f"{prog}/{dynpro}", rc_int)
        if mode == 'DELETE' and rc_int == 0:
            # This FM never looks at sy-subrc after RS_SCRP_DELETE: rc 0 only says the call came back.
            out["message"] = (f"DELETE {prog}/{dynpro} was sent, but not confirmed: this generator does not "
                              "report whether SAP refused it. Check with mode READ that the screen is gone.")
        return out

    # WRITE: rc=0 OK, rc=2 means the screen already existed (idempotent success). EV_RC is the SUM of
    # the screen, status and generate codes the FM names in EV_MESSAGE, so a 2 alone cannot tell "the
    # screen existed" from "the GUI status was refused": read the parts. Found on a function group's
    # main program, where an FM that passed PROG had its status write refused (status rc=2, the sum 2)
    # and the answer said the screen already existed; any other refusal of the status does the same.
    parts = _rc_parts(ev_message)
    if parts and parts[0] in (0, 2) and (parts[1] or parts[2]):
        hint = _OLD_FM_HINT if _FG_MAIN_CUSTOMER.match(prog) else ""
        out.update({"ok": False, "error": "status_not_written", "screen_written": parts[0] == 0,
                    "message": (f"Screen {prog}/{dynpro} {'was written' if parts[0] == 0 else 'already existed'}, "
                                f"but its GUI status STAT{dynpro} and titlebar TIT{dynpro} did not come through "
                                f"(status rc={parts[1]}, generate rc={parts[2]}).{hint}")})
        return out
    if rc_int in (0, 2):
        note = " (screen already existed — idempotent)" if rc_int == 2 else ""
        out["ok"] = True
        out["message"] = (f"Screen {prog}/{dynpro} + STAT{dynpro} + TIT{dynpro} generated{note}. "
                          f"Next: syntax-check + activate the program. It must define CALL SCREEN "
                          f"{dynpro}; MODULE status_{dynpro}; MODULE user_command_{dynpro}; "
                          f"SET PF-STATUS 'STAT{dynpro}'; SET TITLEBAR 'TIT{dynpro}'.")
        return out

    out["ok"] = False
    out["error"] = "generation_failed"
    out["message"] = (f"Generation reported EV_RC={ev_rc}. See EV_MESSAGE and "
                      "SKILL.md > Troubleshooting for the rc breakdown.")
    return out


LAYOUT_MIN_COLS = {'FRAME': 5, 'TEXT': 5, 'RADIO': 5, 'TEMPL': 5, 'CHECK': 4, 'CUST': 6, 'PUSH': 6}


def parse_layout(text):
    """A layout file (one element per line, `;` between columns) -> the FM's IV_FIELDS.

    Kinds: FRAME;name;title;line;col[;len[;height]] | TEXT;name;text;line;col |
    RADIO;name;line;col;group | CHECK;name;line;col | TEMPL;name;line;col;len[;vislen[;I|O]] |
    CUST;name;line;col;height;len | PUSH;name;fcode;text;line;col[;len]
    Blank lines and lines starting with # are ignored. Anything else that does not parse is
    refused HERE, naming the line: the colleague's original skipped such a row in silence.
    Returns (spec, element_count) where element_count excludes custom controls (containers).
    """
    rows, elements = [], 0
    for no, raw in enumerate((text or '').splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if '|' in line:
            raise ValueError(f"line {no}: '|' separates rows and cannot appear inside one: {line}")
        cols = [c.strip() for c in line.split(';')]
        kind = cols[0].upper()
        need = LAYOUT_MIN_COLS.get(kind)
        if need is None:
            raise ValueError(f"line {no}: unknown kind '{cols[0]}' (one of {', '.join(LAYOUT_MIN_COLS)})")
        if len(cols) < need:
            raise ValueError(f"line {no}: {kind} needs at least {need} columns, got {len(cols)}: {line}")
        numeric = {'FRAME': (3, 4), 'TEXT': (3, 4), 'RADIO': (2, 3), 'CHECK': (2, 3), 'TEMPL': (2, 3, 4),
                   'CUST': (2, 3, 4, 5), 'PUSH': (4, 5)}[kind]
        for i in numeric:
            if not cols[i].isdigit():
                raise ValueError(f"line {no}: column {i + 1} of {kind} must be a number, got '{cols[i]}'")
        if kind != 'CUST':
            elements += 1
        rows.append(';'.join([kind] + cols[1:]))
    if not rows:
        raise ValueError("the layout has no elements")
    return '|'.join(rows), elements


def read_screen_fields(adt, program, dynpro='0100', language=None, fm_name=None):
    """READ mode: what is ACTUALLY on the dynpro, from SAP's native table.

    Returns {ok, ext_fields, native_fields, ev_message}. `native_fields` is the
    count from RPY_DYNPRO_READ's fields_list (d021s) -- what the converter wrote
    to disk, not what was submitted to it. That distinction is the whole point:
    RPY_DYNPRO_INSERT can answer rc=0 having written nothing.
    """
    fm = (fm_name or DEFAULT_FIELDS_FM_NAME).upper()
    envelope = _build_envelope(fm, [
        ('IV_PROGRAM', (program or '').upper()),
        ('IV_DYNPRO', dynpro),
        ('IV_MODE', 'READ'),
    ])
    try:
        resp = _post_rfc(adt, envelope, language)
    except Exception as exc:
        return {"ok": False, "error": "request_failed",
                "message": f"{type(exc).__name__}: {exc}"}
    fault, _ = _fault_message(resp.text or '')
    if resp.status_code >= 400 or fault:
        return {"ok": False, "error": "soap_fault",
                "message": fault or f"HTTP {resp.status_code}"}
    msg = _tag(resp.text or '', 'EV_MESSAGE') or ''
    m_ext = re.search(r'ext_fields=(\d+)', msg)
    m_nat = re.search(r'native=(\d+)', msg)
    m_typ = re.search(r'type=(\w?)\s', msg)
    return {"ok": True, "ev_message": msg,
            "type": m_typ.group(1) if m_typ else None,
            "ext_fields": int(m_ext.group(1)) if m_ext else None,
            "native_fields": int(m_nat.group(1)) if m_nat else None}


def generate_fields(adt, program, dynpro='0100', title='Detay', fields=None,
                    lines=20, columns=100, mode='WRITE', recreate=False,
                    transport=None, language=None, fm_name=None,
                    auto_install=True, verify=True, subscreen=False):
    """A free-layout screen on a classic dynpro: one element per row, each with its own line,
    column and length (see parse_layout). Used for the LAYOUT type, and by mode READ/DELETE
    for a FIELDS screen that already exists.

    Companion to generate_screen(), not a replacement. This one builds the field layout and
    does NOT touch the GUI status or titlebar, so the target dynpro's STAT<n>/TIT<n> must
    exist already: run generate_screen() once for the same dynpro number, then rebuild the
    layout with this as often as you like.

    `mode='WRITE'` (the label/value pair screen) is refused: it fixed every line and column.

    `subscreen=True` writes a SUBSCREEN (dynpro type 'I'): empty PBO/PAI, no modules,
    no STAT/TIT needed; the main screen includes it with CALL SUBSCREEN. Sent only
    when asked for, so an FM installed before the flag existed keeps working for
    every other call; the read-back then proves SAP really stored type I.

    `verify=True` re-reads the screen after a successful write and fails if SAP
    kept fewer fields than were sent. RPY_DYNPRO_INSERT reports rc=0 for a screen
    it wrote nothing to -- on NS4 2026-09-03, 24 fields went in, rc was 0, and
    only OKCODE was on the dynpro. Checking is the only way to tell the two
    apart, so it is on by default.

    Returns: {ok, rc, ev_rc, ev_message, http_status, message, verified?, error?}
    """
    fm_name = (fm_name or DEFAULT_FIELDS_FM_NAME).upper()
    prog = (program or '').upper()
    mode = (mode or 'WRITE_FULL').upper()

    if mode != 'READ':
        refused = _tier_refusal(f"field screen {mode} on {prog}")
        if refused:
            return refused

    if mode == 'WRITE':
        # The label/value pair mode fixed every line and column; the generator now takes
        # free-layout rows only and answers it rc=8. Refuse here, the same on every system.
        return {"ok": False, "error": "fields_removed",
                "message": ("A label/value (FIELDS) screen cannot be written any more: the "
                            "generator takes the position of each element from the caller. "
                            "Write it as screen_type LAYOUT (TEXT + TEMPL rows, PUSH for a "
                            "button); READ and DELETE still work.")}

    if mode in ('WRITE_FULL', 'DELETE') and not _customer_program(prog):
        verb = 'delete a screen of' if mode == 'DELETE' else 'generate a screen in'
        return {"ok": False, "error": "guardrail_violation",
                "message": f"Refusing to {verb} non-customer program '{prog}'. "
                           "Target must be in the Z/Y customer namespace, or be the SAPL main "
                           "program of a Z/Y function group."}

    spec, layout_elements = '', 0
    if mode == 'WRITE_FULL':
        try:
            spec, layout_elements = parse_layout(fields)
        except ValueError as exc:
            return {"ok": False, "error": "bad_layout", "message": f"Layout: {exc}"}

    out = {}
    if mode in ('WRITE', 'WRITE_FULL') and not transport:
        out["transport_warning"] = ("No transport supplied; will record against the program's "
                                    "open transport if any. Never fabricate a transport — "
                                    "list_transports + ask the user.")

    envelope = _build_envelope(fm_name, [
        ('IV_PROGRAM', prog),
        ('IV_DYNPRO', dynpro),
        ('IV_TRANSPORT', transport),
        ('IV_TITLE', title),
        ('IV_FIELDS', spec),
        ('IV_LINES', str(lines)),
        ('IV_COLUMNS', str(columns)),
        ('IV_MODE', mode),
        ('IV_RECREATE', 'X' if recreate else ''),
    ] + ([('IV_SUBSCREEN', 'X')] if subscreen and mode == 'WRITE_FULL' else []))

    try:
        resp = _post_rfc(adt, envelope, language)
    except Exception as exc:
        out.update({"ok": False, "error": "request_failed",
                    "message": f"SOAP-RFC request failed (transport-level): {type(exc).__name__}: {exc}"})
        return out

    text = resp.text or ''
    out["http_status"] = resp.status_code
    fault_msg, _ = _fault_message(text)

    if resp.status_code >= 400 or fault_msg:
        low = (fault_msg or '').lower()
        if ('not found' in low or 'not exist' in low or 'unknown function' in low):
            if auto_install and fm_name == DEFAULT_FIELDS_FM_NAME:
                src = Path(__file__).resolve().parents[1] / 'bootstrap' / f'{fm_name}.func.abap'
                ok, msg = _auto_install(adt, fm_name, src,
                                        'Classic Dynpro free-layout generator (RFC)')
                if ok:
                    retry = generate_fields(
                        adt, program=program, dynpro=dynpro, title=title, fields=fields,
                        lines=lines, columns=columns, mode=mode, recreate=recreate,
                        transport=transport, language=language, fm_name=fm_name,
                        auto_install=False, verify=verify, subscreen=subscreen)
                    retry["installed"] = msg
                    return retry
                out.update({"ok": False, "error": "fm_not_found",
                            "message": (f"Generator FM '{fm_name}' is missing and the "
                                        f"automatic install failed: {msg}")})
                return out
            out.update({"ok": False, "error": "fm_not_found",
                        "message": f"Generator FM '{fm_name}' not found on this system: {fault_msg}"})
            return out
        if resp.status_code == 404 and not fault_msg:
            out.update({"ok": False, "error": "http_error",
                        "message": "SOAP-RFC returned HTTP 404 — the /sap/bc/soap/rfc service path "
                                   "may be inactive (SICF)."})
            return out
        out.update({"ok": False, "error": "soap_fault" if fault_msg else "http_error",
                    "message": f"SOAP-RFC fault (HTTP {resp.status_code}): {fault_msg or text[:600]}"})
        return out

    ev_rc = _tag(text, 'EV_RC')
    ev_message = _tag(text, 'EV_MESSAGE')
    if ev_rc is None:
        out.update({"ok": False, "error": "bad_response",
                    "message": f"Unexpected SOAP response (no EV_RC): {text[:600]}"})
        return out
    try:
        rc_int = int(ev_rc)
    except (TypeError, ValueError):
        rc_int = -1
    out.update({"rc": rc_int, "ev_rc": ev_rc, "ev_message": ev_message})

    if mode in ('READ', 'DELETE'):
        _read_delete_result(out, mode, f"{prog}/{dynpro}", rc_int)
        return out

    if rc_int not in (0, 2):
        out.update({"ok": False, "error": "generation_failed",
                    "message": f"Generation reported EV_RC={ev_rc}. See EV_MESSAGE."})
        return out

    # One native field per element row (custom controls are containers, not fields).
    # OKCODE comes on top, hence >= below.
    expected = layout_elements
    if not verify:
        out["ok"] = True
        out["message"] = (f"{layout_elements} layout element(s) written to {prog}/{dynpro} "
                          f"(rc={rc_int}, NOT verified).")
        return out

    check = read_screen_fields(adt, prog, dynpro, language=language, fm_name=fm_name)
    native = check.get("native_fields")
    out["verified"] = check
    if not check.get("ok") or native is None:
        out["ok"] = True
        out["message"] = (f"{layout_elements} layout element(s) written to {prog}/{dynpro} "
                          f"(rc={rc_int}), but the read-back check could not run: "
                          f"{check.get('message', 'no field count in EV_MESSAGE')}. "
                          f"Confirm in SE51 before relying on it.")
        return out

    # OKCODE is on every dynpro and is not one of ours, hence >= rather than ==.
    if native < expected:
        out.update({"ok": False, "error": "fields_dropped",
                    "message": (
                        f"RPY_DYNPRO_INSERT answered rc={rc_int} but the screen holds "
                        f"{native} native field(s), not the {expected} sent "
                        f"({layout_elements} layout elements). Fields were dropped silently.\n"
                        f"The usual cause is the root container: every elementary "
                        f"field must bind to an entry in the CONTAINERS table, and "
                        f"without the type='SCREEN' name='SCREEN' row the converter "
                        f"skips them all without an error. Check that row is still "
                        f"in {fm_name}.")})
        return out

    if subscreen and check.get("type") != 'I':
        out.update({"ok": False, "error": "not_a_subscreen",
                    "message": (
                        f"Asked for a subscreen, but {prog}/{dynpro} reads back as type "
                        f"'{check.get('type') or '?'}'. The installed {fm_name} predates "
                        f"IV_SUBSCREEN and ignored it: update it with bootstrap_fm.py "
                        f"(same command as the install), then run this again.")})
        return out

    if subscreen:
        out["ok"] = True
        out["message"] = (
            f"Subscreen {prog}/{dynpro} written with {layout_elements} layout element(s), verified: "
            f"type I, {native} native field(s). No GUI status needed; include it in the "
            f"main screen's flow logic with CALL SUBSCREEN <area> INCLUDING sy-repid "
            f"'{dynpro}' (PBO) and CALL SUBSCREEN <area> (PAI).")
        return out

    out["ok"] = True
    what = f"{layout_elements} layout element(s)"
    out["message"] = (
        f"{what} on {prog}/{dynpro}, verified: {native} native "
        f"field(s) read back. GUI status untouched — STAT{dynpro}/TIT{dynpro} must "
        f"already exist (generate_screen for the same dynpro). The program must "
        f"declare each bound name as a GLOBAL variable, and CALL SCREEN must live in "
        f"the PROGRAM, never in a class pool.")
    return out


def add_toolbar_button(adt, program, status, fcode, text='Detay', icon='@1F@',
                       butcode=None, devclass=None, transport=None, language=None,
                       fm_name=None, auto_install=True, modal=None, mode='WRITE',
                       but_group=None):
    """Add ONE application-toolbar push button to an existing GUI status.

    FETCH the CUA, add the function, register it, WRITE, GENERATE. The status has
    to exist already — generate_screen() makes STAT<n>/TIT<n>; this only adds to
    them. Idempotent: a code already in the CUA returns rc=2 and rewrites nothing.

    Three things make a button that never appears, all silent, all found live on
    NS4 2026-09-03 and all handled in the FM:
      * a function code longer than 4 characters (see MAX_FCODE_LEN);
      * a status whose RSMPE_STA-BUTCODE is empty — the toolbar group. The
        clean-toolbar pass in ZND_FM_SCREEN_GEN deliberately clears it, so a
        screen from this very skill starts with no group and no button can show
        whatever the BUT table says. The FM assigns one when it finds none;
      * a code missing from ACT, the active-function list. The kernel treats it
        as invalid: no toolbar button, and runtime 00256 "select a valid
        function" if it is triggered anyway.

    Returns: {ok, rc, ev_rc, ev_message, http_status, message, error?}
    """
    fm_name = (fm_name or DEFAULT_BUTTON_FM_NAME).upper()
    prog = (program or '').upper()
    code = (fcode or '').strip().upper()
    status = (status or '').strip().upper()

    if (mode or 'WRITE').upper() != 'READ':
        refused = _tier_refusal(f"GUI status {(mode or 'WRITE').upper()} on {prog}")
        if refused:
            return refused
    if not _customer_program(prog):
        return {"ok": False, "error": "guardrail_violation",
                "message": f"Refusing to modify the GUI status of non-customer program '{prog}'."}
    if not status:
        return {"ok": False, "error": "bad_args",
                "message": "status is required (e.g. STAT0100) — this adds to an existing status."}
    if not code and (mode or 'WRITE').upper() == 'WRITE':
        return {"ok": False, "error": "bad_args", "message": "fcode is required."}
    # READ and GENERATE do not add anything, so the length rule is a WRITE rule.
    if (mode or 'WRITE').upper() == 'WRITE' and len(code) > MAX_FCODE_LEN:
        # Refused here rather than in ABAP too, so the reason arrives before the
        # round trip and names the fix.
        return {"ok": False, "error": "fcode_too_long",
                "message": (f"Function code '{code}' is {len(code)} characters; the "
                            f"application-toolbar code (RSMPE_BUT-CODE, domain "
                            f"GUI_BCODE) is CHAR {MAX_FCODE_LEN}. SAP truncates a "
                            f"longer one without complaining and the button binds to "
                            f"nothing. Use at most {MAX_FCODE_LEN} characters — "
                            f"'{code[:MAX_FCODE_LEN]}' would do.")}

    out = {}
    mode = (mode or 'WRITE').upper()
    if mode == 'WRITE' and not transport:
        out["transport_warning"] = ("No transport supplied; the CUA change records against "
                                    "the program's open transport if any. Never fabricate one.")

    envelope = _build_envelope(fm_name, [
        ('IV_PROGRAM', prog),
        ('IV_STATUS', status),
        # READ and GENERATE name no function, but IV_FCODE is not optional in the FM.
        ('IV_FCODE', code or 'X'),
        ('IV_FUN_TEXT', text),
        ('IV_ICON_ID', icon),
        ('IV_BUTCODE', butcode),
        ('IV_DEVCLASS', devclass),
        ('IV_MODE', (mode or 'WRITE').upper()),
        # RSMPE_STA-MODAL: '-' leave alone (default), 'N' normal dynpro status,
        # 'D' modal dialog box. 'N' rather than a space because a lone space does
        # not survive an XML element reliably. Never defaulted to a value: a
        # status whose screen really is a popup must stay 'D', and only the
        # caller knows which it is.
        ('IV_MODAL', '-' if modal is None else str(modal).upper()),
        # Which RSMPE_STA field names the BUT group. See the FM header: the
        # dictionary allows either reading and the ALV donor carries the same
        # value in both, so this is settled by testing on a system, not by
        # reading DD03L.
        ('IV_BUT_GROUP', (but_group or 'BUTCODE').upper()),
    ])

    try:
        resp = _post_rfc(adt, envelope, language)
    except Exception as exc:
        out.update({"ok": False, "error": "request_failed",
                    "message": f"SOAP-RFC request failed (transport-level): {type(exc).__name__}: {exc}"})
        return out

    text_body = resp.text or ''
    out["http_status"] = resp.status_code
    fault_msg, _ = _fault_message(text_body)

    if resp.status_code >= 400 or fault_msg:
        low = (fault_msg or '').lower()
        if 'not found' in low or 'not exist' in low or 'unknown function' in low:
            if auto_install and fm_name == DEFAULT_BUTTON_FM_NAME:
                src = Path(__file__).resolve().parents[1] / 'bootstrap' / f'{fm_name}.func.abap'
                ok, msg = _auto_install(adt, fm_name, src,
                                        'CUA application-toolbar button adder (RFC)')
                if ok:
                    retry = add_toolbar_button(
                        adt, program=program, status=status, fcode=fcode, text=text,
                        icon=icon, butcode=butcode, devclass=devclass,
                        transport=transport, language=language, fm_name=fm_name,
                        auto_install=False, modal=modal, mode=mode,
                        but_group=but_group)
                    retry["installed"] = msg
                    return retry
                out.update({"ok": False, "error": "fm_not_found",
                            "message": (f"Generator FM '{fm_name}' is missing and the "
                                        f"automatic install failed: {msg}")})
                return out
            out.update({"ok": False, "error": "fm_not_found",
                        "message": f"Generator FM '{fm_name}' not found on this system: {fault_msg}"})
            return out
        out.update({"ok": False, "error": "soap_fault" if fault_msg else "http_error",
                    "message": f"SOAP-RFC fault (HTTP {resp.status_code}): {fault_msg or text_body[:600]}"})
        return out

    ev_rc = _tag(text_body, 'EV_RC')
    ev_message = _tag(text_body, 'EV_MESSAGE')
    if ev_rc is None:
        out.update({"ok": False, "error": "bad_response",
                    "message": f"Unexpected SOAP response (no EV_RC): {text_body[:600]}"})
        return out
    try:
        rc_int = int(ev_rc)
    except (TypeError, ValueError):
        rc_int = -1
    out.update({"rc": rc_int, "ev_rc": ev_rc, "ev_message": ev_message})

    # The FM's own codes: 2 idempotent, 90 fcode too long, 91 status not found,
    # 10+subrc a WRITE failure. Named here so the caller is not left with a bare
    # number and the log line to interpret it from.
    if rc_int in (0, 2):
        out["ok"] = True
        if mode == 'READ':
            out["message"] = f"CUA of {prog}/{status} read — see ev_message."
        elif mode == 'GENERATE':
            out["message"] = f"{prog}'s CUA regenerated (rc={rc_int})."
        else:
            out["message"] = (
                f"'{code}' {'already wired on' if rc_int == 2 else 'added to'} {prog}/{status}"
                f"{'' if rc_int == 2 else f' ({text})'}. The program must handle it: "
                f"read sy-ucomm / the OK_CODE field in MODULE user_command_<dynpro> and "
                f"branch on '{code}'. A button SAP renders and the program ignores looks "
                f"identical to a broken one.")
        return out

    reason = {90: "function code longer than 4 characters",
              91: f"status {status} does not exist in {prog}'s CUA — generate it first "
                  f"(generate_screen --screen-type DOCKING for the same dynpro)"}.get(rc_int)
    if rc_int >= 10:
        reason = reason or f"RS_CUA_INTERNAL_WRITE failed (subrc {rc_int - 10})"
    hint = _OLD_FM_HINT if rc_int >= 10 and _FG_MAIN_CUSTOMER.match(prog) else ""
    out.update({"ok": False, "error": "button_failed",
                "message": f"EV_RC={ev_rc}" + (f" — {reason}." if reason else ".") + hint})
    return out


# ---------------------------------------------------------------------------
# CLI wrapper
# ---------------------------------------------------------------------------

def main():
    # ASCII-safe stdout/stderr on Windows consoles (cp1252)
    if sys.platform == 'win32':
        import io
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

    # Reuse the sap-adt skill engine (sibling skill).
    sap_adt_scripts = Path(__file__).resolve().parents[2] / 'sap-adt' / 'scripts'
    if sap_adt_scripts.is_dir():
        sys.path.insert(0, str(sap_adt_scripts))
    try:
        from sap_adt_lib import set_explicit_working_dir
        from sap_client import SAPClient
    except ImportError as exc:
        print("[FAIL] Could not import the sap-adt engine.")
        print(f"[ERROR] {type(exc).__name__}: {exc}")
        print(f"[INFO] Expected sap-adt scripts at: {sap_adt_scripts}")
        return 1

    parser = argparse.ArgumentParser(
        description='Generate a classic Dynpro screen + GUI status via SOAP-RFC (generator FM).'
    )
    parser.add_argument('--program', required=True,
                        help='Target program (e.g., ZAI_P_LIST). Must be a customer (Z/Y) program.')
    parser.add_argument('--dynpro', default='0100',
                        help='Screen number, 4 digits (default 0100). Everything is named after this.')
    parser.add_argument('--title', default='Liste',
                        help='Titlebar + dynpro description (default "Liste").')
    parser.add_argument('--screen-type', default='DOCKING',
                        choices=['DOCKING', 'CONTAINER', 'FIELDS', 'LAYOUT'],
                        help='DOCKING (no container), CONTAINER (one custom control) or '
                             'LAYOUT (a free layout from --layout-file). FIELDS can only be '
                             'read or deleted. Default DOCKING.')
    parser.add_argument('--cc-name', default='CC_ALV',
                        help='Custom control name for CONTAINER type (default CC_ALV).')
    parser.add_argument('--layout-file',
                        help='LAYOUT type: a free-layout screen, one element per line '
                             '(FRAME/TEXT/RADIO/CHECK/TEMPL/CUST/PUSH; see SKILL.md).')
    parser.add_argument('--subscreen', action='store_true',
                        help='LAYOUT type: write a SUBSCREEN (type I, no modules, no GUI '
                             'status) for a tabstrip or subscreen area of a main screen.')
    parser.add_argument('--lines', type=int, default=20,
                        help='LAYOUT type: screen height in rows (default 20).')
    parser.add_argument('--columns', type=int, default=100,
                        help='LAYOUT type: screen width in columns (default 100).')
    parser.add_argument('--no-verify', action='store_true',
                        help='LAYOUT type: skip the read-back check. Not advised — '
                             'RPY_DYNPRO_INSERT answers rc=0 for a screen it wrote nothing to.')
    parser.add_argument('--fields-fm-name', default=None,
                        help=f'Installed free-layout generator FM name (default '
                             f'{DEFAULT_FIELDS_FM_NAME}; or env ABAP_SCREEN_FIELDS_FM).')
    parser.add_argument('--add-button', metavar='FCODE',
                        help='Instead of generating a screen: add one application-toolbar '
                             f'button with this function code to --status. Max '
                             f'{MAX_FCODE_LEN} characters (RSMPE_BUT-CODE is CHAR '
                             f'{MAX_FCODE_LEN}; a longer one is truncated silently).')
    parser.add_argument('--status', help='GUI status to add the button to (e.g. STAT0100). '
                                         'Defaults to STAT<dynpro>.')
    parser.add_argument('--button-text', default='Detay', help='Button label (default "Detay").')
    parser.add_argument('--button-icon', default='@1F@', help='Icon id (default @1F@).')
    parser.add_argument('--button-code', default=None,
                        help='Toolbar group (RSMPE_STA-BUTCODE). Assigned automatically when '
                             'the status has none — only set this to join an existing group.')
    parser.add_argument('--button-fm-name', default=None,
                        help=f'Installed button FM name (default {DEFAULT_BUTTON_FM_NAME}; '
                             'or env ABAP_CUA_BUTTON_FM).')
    parser.add_argument('--modal', choices=['N', 'D'], default=None,
                        help='Set the status type (RSMPE_STA-MODAL): N normal dynpro status, '
                             'D modal dialog box. Left alone when not given. A D status draws '
                             'no application toolbar at all, so a button on one is invisible '
                             'however correct the CUA is — but a status whose screen really is '
                             'a popup (CALL SCREEN n STARTING AT) must stay D.')
    parser.add_argument('--button-mode', default='WRITE', choices=['WRITE', 'READ', 'GENERATE'],
                        help='WRITE add the button (default) / READ dump the CUA tables a '
                             'visible button depends on / GENERATE re-run RS_CUA_GENERATE only.')
    parser.add_argument('--mode', default='WRITE', choices=['WRITE', 'READ', 'DELETE'],
                        help='WRITE (generate, default) / READ (inspect) / DELETE.')
    parser.add_argument('--recreate', action='store_true',
                        help="Delete + re-insert the screen (apply flow/container/status changes).")
    parser.add_argument('--transport',
                        help='Transport request the program belongs to (NEVER fabricate - ask the user).')
    parser.add_argument('--language',
                        help='sap-language for the call (defaults to the connection language; use TR if '
                             'donor GUI texts must be Turkish - see SKILL.md).')
    parser.add_argument('--fm-name', default=None,
                        help=f'Installed generator FM name (default {DEFAULT_FM_NAME}; or env '
                             'ABAP_SCREEN_GEN_FM). The bundled ABAP is a template - install under any name.')
    parser.add_argument('--cwd', help='Working directory containing .conn_adt')
    args = parser.parse_args()

    if args.cwd:
        set_explicit_working_dir(args.cwd)

    # READ and GENERATE change nothing, so the transport warning is noise on them.
    _writes = (args.mode == 'WRITE'
               and (not args.add_button or args.button_mode == 'WRITE'))
    if _writes and not args.transport:
        print("[WARNING] No --transport given. The screen/status will record against the program's")
        print("[WARNING] current transport if one is open. NEVER fabricate a transport number.")
        print("[INFO] Run list_transports.py --modifiable-only (sap-adt skill) and ASK the user first.")

    # The engine's write gate, before the session opens. GENERATE re-runs the CUA
    # generation, which the engine's own screen tool counts as a write (STATUS_GENERATE).
    _changes = (args.button_mode in ('WRITE', 'GENERATE') if args.add_button
                else args.mode in ('WRITE', 'DELETE'))
    if _changes:
        import guardrails
        refused = guardrails.write_refusal(what=f"screen generation on {args.program}",
                                           conn_dir=args.cwd)
        if refused:
            print(refused)
            return guardrails.WRITE_REFUSED_EXIT

    try:
        client = SAPClient()
        adt = client.adt_client
    except Exception as exc:
        print("[FAIL] Could not establish SAP connection.")
        print(f"[ERROR] {type(exc).__name__}: {exc}")
        print("[INFO] Check .conn_adt and run run_check_logon.py (sap-adt skill).")
        return 1

    if args.add_button:
        result = add_toolbar_button(
            adt, program=args.program, status=(args.status or f'STAT{args.dynpro}'),
            fcode=args.add_button, text=args.button_text, icon=args.button_icon,
            butcode=args.button_code, transport=args.transport,
            language=args.language, fm_name=args.button_fm_name,
            modal=args.modal, mode=args.button_mode)
        if result.get("installed"):
            print(f"[INFO] {result['installed']}")
        if result.get("transport_warning"):
            print(f"[WARNING] {result['transport_warning']}")
        if result.get("ev_message"):
            print(f"[INFO] EV_MESSAGE= {result['ev_message']}")
        print(("[OK] " if result.get("ok") else "[FAIL] ") + str(result.get("message", "")))
        return 0 if result.get("ok") else 1

    layout_text = None
    if args.screen_type == 'LAYOUT' and args.mode == 'WRITE':
        if not args.layout_file:
            print("[FAIL] --screen-type LAYOUT needs --layout-file.")
            return 1
        layout_text = Path(args.layout_file).read_text(encoding='utf-8')

    if args.screen_type == 'FIELDS' and args.mode == 'WRITE':
        print("[FAIL] --screen-type FIELDS cannot be written any more (it fixed every line and "
              "column). Use --screen-type LAYOUT --layout-file <file>.")
        return 1

    result = generate_screen(
        adt, program=args.program, dynpro=args.dynpro, title=args.title,
        screen_type=args.screen_type, cc_name=args.cc_name, mode=args.mode,
        recreate=args.recreate, transport=args.transport, language=args.language,
        fm_name=args.fm_name,
        lines=args.lines, columns=args.columns, verify=not args.no_verify,
        fields_fm_name=args.fields_fm_name, subscreen=args.subscreen, layout=layout_text,
    )

    if result.get("installed"):
        print(f"[INSTALLED] {result['installed']}")
        print("[INFO] A generator function module was written to this SAP system "
              "($TMP, local, no transport). Remove it with SE37 if unwanted.")
    if 'ev_rc' in result:
        print(f"[INFO] EV_RC     = {result.get('ev_rc')}")
        print(f"[INFO] EV_MESSAGE= {result.get('ev_message')}")

    if result.get('ok'):
        print(f"[OK] {result.get('message', 'Done.')}")
        return 0

    print(f"[FAIL] {result.get('message', 'Operation failed.')}")
    if result.get('code') == 'GR_TIER':
        print("[INFO] Screen writes are allowed only on a DEV system (ADT_SAP_TIER in .conn_adt).")
    elif result.get('error') == 'guardrail_violation':
        print("[INFO] Target program must be in the Z/Y customer namespace.")
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
