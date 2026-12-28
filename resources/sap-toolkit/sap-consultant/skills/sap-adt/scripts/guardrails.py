#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bypass-free safety guardrails for SAP ADT write operations.

These turn skill *instructions* ("only work in Z/Y namespace", "never delete
standard objects", "transport required") into actual CODE checks the agent
cannot skip. Each guard raises GuardrailViolation; callers run them BEFORE any
HTTP request.

Adapted from the TRAKYA_DOKUM MCP server's ADR-0005/0010 guardrails, simplified
for the engine's single-.conn_adt model: the read-only guard is the ADT_READONLY
environment variable plus the tier (ADT_SAP_TIER in .conn_adt, else the workspace
risk in .ntt-profile.yaml). Which tools write is decided in write_gate.py.
"""
from __future__ import annotations

import os
import re
from urllib.parse import unquote
import sys
from pathlib import Path


class GuardrailViolation(Exception):
    """Raised when a write/safety rule is violated, before any HTTP call."""

    def __init__(self, code: str, message: str, **context):
        self.code = code
        self.context = context
        super().__init__(f"[{code}] {message}")

    def as_dict(self) -> dict:
        return {
            "ok": False,
            "error": "guardrail_violation",
            "code": self.code,
            "message": str(self),
            "context": self.context,
        }


# Customer namespace: Z / Y prefix, optionally inside a /NAMESPACE/ wrapper
# (e.g. ZAI_CL_FOO, YBAR, /ACME/ZBAZ).
_CUSTOMER_PREFIX = re.compile(r"^(/[A-Za-z0-9_]+/)?[ZY][A-Za-z0-9_]*$", re.IGNORECASE)

# A project's own namespaces (2026-12-10, the NTT library system NP4): there the ABAP
# developer maintains /ITETR/, /NDFIN/ and /ITTR/ objects whose names do not start with
# Z or Y. The exception is the PROJECT's, written into its central brief (`namespaces:`);
# the installer gives it only to the role and workspace the catalog allows, as
#   ADT_EXTRA_NAMESPACES = "SID|https://host:port|client|/NS1/,/NS2/"
# and it holds only while this connection IS that system. The same namespaces are
# installed in customer systems (the library is delivered there), so a .conn_adt pointed
# anywhere else must find them shut again.
EXTRA_NAMESPACES_VAR = "ADT_EXTRA_NAMESPACES"
_NAMESPACE = re.compile(r"^/[A-Z0-9_]{1,8}/$")


def _host_port(url: str) -> str:
    return (url or "").split("://", 1)[-1].split("/", 1)[0].lower()


def extra_namespaces(conn=None) -> tuple:
    """(the namespaces this connection may write besides Z/Y, why none) -- ([], "") when no
    exception was installed; ([], reason) when one was and does not hold here."""
    raw = os.getenv(EXTRA_NAMESPACES_VAR, "").strip()
    if not raw:
        return [], ""
    parts = raw.split("|")
    if len(parts) != 4:
        return [], f"{EXTRA_NAMESPACES_VAR} is malformed"
    sid, url, client, listed = (x.strip() for x in parts)
    names = [n.strip().upper() for n in listed.split(",") if n.strip()]
    if not names or not all(_NAMESPACE.match(n) for n in names):
        return [], f"{EXTRA_NAMESPACES_VAR} names no valid /NAMESPACE/"
    have_url = _conn_value_with_source("ADT_SAP_URL", conn)[0] or ""
    have_client = (_conn_value_with_source("ADT_SAP_CLIENT", conn)[0] or "").strip()
    if _host_port(have_url) != _host_port(url) or have_client != client:
        return [], (f"the {', '.join(names)} exception is for {sid} ({_host_port(url)}, client "
                    f"{client}) and this connection is another system")
    return names, ""


# A name in its ADT URL spelling: %2fITETR%2fEHO_X, any case. Only this shape is decoded,
# so a value that merely contains a percent sign is left alone.
_ENCODED_NAME = re.compile(r"^(%2f[A-Za-z0-9_]{1,8}%2f)[A-Za-z0-9_]*$", re.IGNORECASE)


def plain_name(name: str) -> str:
    """/ITETR/EHO_X for %2fitetr%2feho_x -- the one form every check compares. The namespace
    upper-cased; the rest as given (callers upper-case names already). Not encoded: unchanged."""
    if not isinstance(name, str):
        return name
    s = name.strip()
    if not _ENCODED_NAME.match(s):
        return name
    return unquote(s).upper()


def _in_extra_namespace(name: str, names) -> bool:
    up = plain_name(name or "").upper()
    return any(up.startswith(n) and len(up) > len(n) for n in names)


def is_customer_object(name: str, conn=None) -> bool:
    """True if name may be written: the customer namespace (Z/Y, optionally /NSP/-wrapped),
    or a namespace this project's exception opens on this very system (`conn`: the .conn_adt
    to compare it with; None is the engine's own)."""
    if not name:
        return False
    name = plain_name(name)
    if _CUSTOMER_PREFIX.match(name):
        return True
    return _in_extra_namespace(name, extra_namespaces(conn)[0])


# The main program of a function group is SAPL<group> (/NS/SAPL<group> in a namespace). It is the
# program a dynpro of the group belongs to, so it is what a screen write names -- and it
# starts with S, whatever the group is. 2026-12-15: the namespace guard refused every screen of
# a customer function group (SAPLZ...) for that alone.
_FG_MAIN_PROGRAM = re.compile(r"^(?P<ns>/[A-Z0-9_]{1,8}/)?SAPL(?P<grp>[A-Z0-9_]+)$")


def function_group_of_main_program(name: str):
    """The function group a SAPL<group> main program belongs to, else None. Name only: it says
    nothing about whether the group exists or is the customer's (is_customer_program)."""
    m = _FG_MAIN_PROGRAM.match(plain_name(name or "").strip().upper())
    return f"{m.group('ns') or ''}{m.group('grp')}" if m else None


def is_customer_program(name: str, conn=None) -> bool:
    """True if a screen or GUI status of this program may be written: a customer-namespace
    program, or the SAPL main program of a customer-namespace function group. SAPLSXXX,
    SAPMV45A and the like stay refused: the group name decides, never the SAPL prefix."""
    if is_customer_object(name, conn):
        return True
    group = function_group_of_main_program(name)
    return bool(group) and is_customer_object(group, conn)


def require_customer_program(name: str, *, what: str = "program", conn=None) -> None:
    """require_customer_namespace for a program a dynpro belongs to (see is_customer_program)."""
    if not name:
        raise GuardrailViolation("GR_NAMESPACE", f"{what} name must not be empty")
    name = plain_name(name)
    if not is_customer_program(name, conn):
        raise GuardrailViolation(
            "GR_NAMESPACE",
            f"Refusing to create/modify a standard object: {what} '{name}' must start "
            f"with Z or Y (customer namespace), or be the SAPL main program of a Z/Y "
            f"function group{_extra_refusal_note(name, conn)}.",
            name=name,
        )


def _extra_refusal_note(name: str, conn=None) -> str:
    """Why an exception that names this namespace does not hold here, for the refusal."""
    raw = os.getenv(EXTRA_NAMESPACES_VAR, "")
    listed = [n.strip().upper() for n in raw.split("|")[-1].split(",")] if raw else []
    why = extra_namespaces(conn)[1]
    return f" ({why})" if why and _in_extra_namespace(name, listed) else ""


# A lock object's name always starts with E (SAP's rule), so the customer's own is EZ.../EY...,
# or /NSP/E... in a namespace. Measured on NS4 2026-12-16: create accepted EZKQ_LOCKTST, delete
# refused it as a standard object, so a consultant could make one and never remove it. Only the
# lock-object type gets this reading; an "EZ..." program or class is still SAP's.
_LOCK_TYPES = {"lockobject", "lock object", "enqu", "enqu/dl", "dlock"}
_LOCK_NAME = re.compile(r"^(/[A-Za-z0-9_]+/)?E(.+)$", re.IGNORECASE)


def is_lock_object_type(object_type) -> bool:
    return str(object_type or "").strip().lower() in _LOCK_TYPES


def is_customer_lock_object(name: str) -> bool:
    """True for a lock object of the customer: E + a customer name (EZ..., /NSP/EZ...)."""
    m = _LOCK_NAME.match(plain_name(name or ""))
    return bool(m) and is_customer_object((m.group(1) or "") + m.group(2))


def _is_customer(name: str, object_type=None) -> bool:
    if object_type is not None and is_lock_object_type(object_type):
        return is_customer_lock_object(name)
    return is_customer_object(name)


def require_customer_namespace(name: str, *, what: str = "object", object_type=None) -> None:
    """Reject create/modify of SAP standard objects — customer (Z/Y) namespace only.

    `object_type` defaults to `what`, which every caller passes the type in."""
    if not name:
        raise GuardrailViolation("GR_NAMESPACE", f"{what} name must not be empty")
    name = plain_name(name)
    kind = what if object_type is None else object_type
    if not _is_customer(name, kind):
        start = "EZ or EY" if is_lock_object_type(kind) else "Z or Y"
        raise GuardrailViolation(
            "GR_NAMESPACE",
            f"Refusing to create/modify a standard object: {what} '{name}' must start "
            f"with {start} (customer namespace){_extra_refusal_note(name)}.",
            name=name,
        )


def reject_standard_delete(name: str, object_type=None) -> None:
    """Reject deletion of any object not in the customer (Z/Y) namespace."""
    name = plain_name(name or "")
    if not _is_customer(name, object_type):
        raise GuardrailViolation(
            "GR_NAMESPACE",
            f"Refusing to DELETE a standard object: '{name}' is not in the Z/Y "
            f"customer namespace{_extra_refusal_note(name)}.",
            name=name,
        )


def require_transport(transport, *, what: str = "operation") -> None:
    """Require a non-empty transport. Never assume one."""
    if not transport or not str(transport).strip():
        raise GuardrailViolation(
            "GR_TRANSPORT",
            f"A transport is required for {what} — run list_transports.py "
            f"--modifiable-only and confirm the transport with the user.",
        )


_TRUE = ("true", "1", "yes")


def is_readonly(conn_dir=None) -> bool:
    """Read-only mode is opt-in via ADT_READONLY=true|1|yes (default: writable).

    With conn_dir (a script outside the MCP server, see write_refusal) an
    ADT_READONLY line in that folder's .conn_adt counts too: the engine gets the
    same effect from sap_adt_lib loading .conn_adt into the environment at import.
    """
    if os.getenv("ADT_READONLY", "").strip().lower() in _TRUE:
        return True
    if conn_dir is None:
        return False
    value = _conn_value_with_source("ADT_READONLY", _conn_in(conn_dir))[0]
    return (value or "").strip().lower() in _TRUE


# --- Tier-based write guard (ported from TRAKYA_DOKUM ADR-0010, v1.4.7) ----------
# Landscape tier names → canonical DEV/QA/PRD. Only DEV permits mutations.
_TIER_ALIASES = {
    "DEVELOPMENT": "DEV", "DEV": "DEV", "SANDBOX": "DEV", "SBX": "DEV",
    "QUALITY": "QA", "QA": "QA", "QAS": "QA", "TEST": "QA",
    "INTEGRATION": "QA", "STAGING": "QA", "TRAINING": "QA",
    "PRODUCTION": "PRD", "PRD": "PRD", "PROD": "PRD", "P": "PRD",
}
_WRITABLE_TIERS = frozenset({"DEV"})


def _conn_file():
    try:
        from sap_adt_lib import find_conn_file  # local import: avoid load-time cycle
        return find_conn_file()
    except Exception:
        return None


def _conn_in(conn_dir):
    """The .conn_adt a caller named by its folder (it may not exist)."""
    from pathlib import Path
    return Path(conn_dir) / ".conn_adt"


def _conn_value_with_source(key: str, conn=None):
    """(value, source) for KEY from .conn_adt (authoritative), else env, else (None, "").

    conn: that .conn_adt path; None means the engine's own discovery (sap_adt_lib).

    The LAST filled line of a key wins, as it does for the engine (python-dotenv): a file
    with a DEV block and a QA block under it connected to QA while the first line's tier
    said DEV, and writes went through (2026-12-22).
    """
    try:
        p = conn if conn is not None else _conn_file()
        if p and p.exists():
            found = None
            for line in p.read_text(encoding="utf-8-sig").splitlines():
                name, eq, v = line.strip().partition("=")
                if eq and name.removeprefix("export ").strip() == key and v.strip():
                    found = v.strip()
            if found:
                return found, f".conn_adt {key}"
    except Exception:
        pass
    v = os.getenv(key)
    return (v, f"environment {key}") if v else (None, "")


def _conn_value(key: str):
    """Read a single KEY=value line from .conn_adt (authoritative), else env, else None.

    .conn_adt is the source of truth: an env var can be stale (a prior dotenv load),
    so a fresh read of the file each call lets a tier switch take effect mid-session.
    """
    return _conn_value_with_source(key)[0]


# The installer's workspace risk (.ntt-profile.yaml, `workspace:` / `  risk:`) -> tier.
# Read only when .conn_adt names no ADT_SAP_TIER: a QA workspace whose connection file
# was written without the line used to be treated as DEV (2026-11-20).
PROFILE_NAME = ".ntt-profile.yaml"
_RISK_TIERS = {
    "customer-production": "PRD", "customer-qa": "QA",
    "customer-dev": "DEV", "internal-dev": "DEV", "sandbox": "DEV",
}


def profile_risk(path) -> str | None:
    """`workspace: risk:` from an installer pin file, else a top-level `risk:`, else None.

    The installer writes a constrained format (ntt_setup.write_pin) and reads it back
    with a line parser, not PyYAML; this is the same approach, stdlib only.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    in_workspace, ws_risk, top_risk = False, None, None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        key, _, val = raw.strip().partition(":")
        key, val = key.strip(), val.strip().strip("'\"")
        if raw[:1] not in (" ", "\t"):
            in_workspace = key == "workspace" and not val
            if key == "risk" and val:
                top_risk = val
        elif in_workspace and key == "risk" and val:
            ws_risk = val
    return ws_risk or top_risk


def tier_and_source(conn_dir=None) -> tuple:
    """(tier, source): the active tier and what decided it.

    1. ADT_SAP_TIER in .conn_adt -- always wins. From the environment it wins too, except
       that a writable tier there never opens a workspace the installer marked read-only:
       the variable may be what an earlier folder's .conn_adt loaded (2026-12-22).
    2. The workspace risk in .ntt-profile.yaml next to .conn_adt
       (customer-qa -> QA, customer-production -> PRD, *-dev / sandbox -> DEV;
       a risk this table does not know counts as QA -- fail closed).
    3. Nothing stated anywhere: DEV, so a hand-made single-system folder keeps working.

    conn_dir: read that folder's .conn_adt and .ntt-profile.yaml instead of the
    engine's discovery -- for a script that was handed its project folder (--cwd).
    """
    conn = _conn_in(conn_dir) if conn_dir is not None else None
    raw, source = _conn_value_with_source("ADT_SAP_TIER", conn)
    stated = (_TIER_ALIASES.get(raw.strip().upper(), raw.strip().upper()), source) if raw else None
    if stated and (source.startswith(".conn_adt") or stated[0] not in _WRITABLE_TIERS):
        return stated
    if conn is None:
        conn = _conn_file()
    if conn is not None:
        pin = conn.parent / PROFILE_NAME
        risk = profile_risk(pin) if pin.is_file() else None
        if risk:
            tier = _RISK_TIERS.get(risk.lower())
            where = f"{PROFILE_NAME} workspace risk: {risk}"
            if not tier:
                tier, where = "QA", f"{where} (unknown risk, treated as QA)"
            if not stated or tier not in _WRITABLE_TIERS:
                return tier, where
    if stated:
        return stated
    return "DEV", "default (no ADT_SAP_TIER in .conn_adt, no workspace risk)"


def get_active_tier() -> str:
    """Active system tier (DEV/QA/PRD); see tier_and_source() for the order."""
    return tier_and_source()[0]


def require_writable_tier(*, what: str = "mutation", conn_dir=None) -> None:
    """Refuse create/push/activate/delete unless the active tier is DEV.
    "Safety is not memory, it is code" — tier is read from disk, not remembered.
    """
    t, source = tier_and_source(conn_dir)
    if t not in _WRITABLE_TIERS:
        if source.startswith(PROFILE_NAME):
            way_out = ("Write from the project's DEV system folder; this workspace is "
                       "not one.")
        else:
            way_out = ("Set ADT_SAP_TIER=DEV in .conn_adt only if this really is a dev "
                       "system, or switch connection.")
        raise GuardrailViolation(
            "GR_TIER",
            f"{what} refused — active system tier={t} (read-only), decided by "
            f"{source}. Mutations (create/push/activate/delete) are allowed only on "
            f"DEV. {way_out}",
            tier=t, tier_source=source,
        )


def require_writable(*, what: str = "mutation", conn_dir=None) -> None:
    """Block mutations when the system is read-only — both the explicit ADT_READONLY
    flag AND the graded tier guard (QA/PRD from .conn_adt or the workspace risk).
    write_gate.refusal() calls it before every WRITE tool's body (the central gate in
    adt_mcp_server's tool wrapper); the per-tool calls remain as defence in depth.
    conn_dir: decide for that project folder's .conn_adt (see write_refusal).
    """
    if is_readonly(conn_dir):
        raise GuardrailViolation(
            "GR_READONLY",
            f"{what} refused — ADT_READONLY is set (system marked read-only). "
            f"Unset ADT_READONLY to allow writes, or switch to a DEV .conn_adt.",
        )
    require_writable_tier(what=what, conn_dir=conn_dir)


# --- The same gate for skill scripts that open their own SAP session -------------
# adobe-gen, screen-gen, screen-gen-patch, sap-tcode-tmg-gen, sap-badi-impl-gen,
# sap-classic-objects, sap-lock-release, sap-translate-gen, atc-solver and the router
# bridge's adt_write.py call SAP without the MCP server, so the central gate in
# write_gate.py never sees them. Until 2026-11-20 most of them checked a Z/Y name or
# the read-only flag at most, and a QA .conn_adt let them write. They import THIS
# module from the sap-adt skill next to them (the installer caches the whole
# sap-consultant plugin, so the sibling is always there) and ask write_refusal()
# before anything is sent; scripts/test_write_gate_scripts.py holds every one to it.
WRITE_REFUSED_EXIT = 3   # the exit code of a script whose write the gate refused


def write_refusal(*, what: str, conn_dir=None) -> str | None:
    """None when this write may go; otherwise ONE ASCII line saying why not.

    The rule is require_writable's (ADT_READONLY, then the tier: ADT_SAP_TIER in
    .conn_adt, else the workspace risk in .ntt-profile.yaml; only DEV writes).
    conn_dir is the project folder the script was given (--cwd); pass it, so the
    answer cannot come from whatever folder the engine's search lands on.
    """
    try:
        require_writable(what=what, conn_dir=conn_dir)
    except GuardrailViolation as gv:
        text = f"[REFUSED] {gv} Nothing was sent to SAP."
        return text.replace("—", "-").encode("ascii", "replace").decode("ascii")
    return _studio_refusal(what, conn_dir)


_STUDIO_YES: set = set()   # the project folders a person said yes for, in this process


def _studio_refusal(what: str, conn_dir=None) -> str | None:
    """The person's yes in AXET Studio for a skill script's own write (approval_gate.py, 2026-12-25).

    A script runs one command and comes here again before each of its RFC calls, so one yes
    covers this process -- for that project folder only. Whatever goes wrong is a no. While no
    Studio has the project open, and no Studio run calls, nothing is asked and nothing changes."""
    where = str(Path(conn_dir or os.getenv("ADT_CWD") or os.getcwd()).resolve())
    if where in _STUDIO_YES:
        return None
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import approval_gate
        if not approval_gate.concerns(conn_dir):
            return None              # not remembered: Studio may open while this process runs
        no = approval_gate.ask("kit_script", {"description": what}, conn_dir)
    except Exception as exc:  # noqa: BLE001 -- a gate that cannot ask is no yes
        no = {"message": f"AXET Studio's approval could not be asked ({type(exc).__name__}). Nothing was sent to SAP."}
    if no is None:
        _STUDIO_YES.add(where)
        return None
    return f"[REFUSED] {no['message']}".encode("ascii", "replace").decode("ascii")


def require_binding_current(client, *, what: str = "operation") -> None:
    """Refuse if the live persistent session is bound to a DIFFERENT host than
    .conn_adt now points to (TRAKYA binding-drift backstop).

    the ADT session is long-lived: if the user edits .conn_adt to a new system
    without restarting the MCP, the cached client is still bound to the OLD host —
    so a "DEV" write would actually hit the previous system. Best-effort: never
    blocks when either side is unknown.
    """
    try:
        bound = (getattr(getattr(client, "adt_client", None), "url", "") or "").rstrip("/").lower()
        configured = (_conn_value("ADT_SAP_URL") or "").rstrip("/").lower()
    except Exception:
        return
    if bound and configured and bound != configured:
        raise GuardrailViolation(
            "GR_BINDING_DRIFT",
            f"{what} refused — the running session is bound to {bound} but .conn_adt now "
            f"points to {configured}. Reload the MCP so it rebinds before writing — "
            f"otherwise this write would hit the old host.",
            bound=bound, configured=configured,
        )


# --- PII / KVKK data guard (ported from TRAKYA_DOKUM ADR-0011, v1.4.7) -----------
# Active ONLY on QA/PRD; DEV is exempt. Gates reads of personal/sensitive tables.
_AFFIRMATIVE = {"yes", "approve", "approved", "proceed", "confirm", "confirmed",
                "onay", "onaylıyorum", "evet", "kabul"}
_SENSITIVE_TABLE = re.compile(
    r"^(KNA1|KNB1|KNVK|LFA1|LFB1|ADRC|ADR6|ADCP|"
    r"BUT0\w*|BUT1\w*|BP\w*|"
    r"PA\d{4}|HRP\d+|PB\w*|T5\w*|"
    r"PAYR|REGUH|REGUP|BNKA|TIBAN|"
    r"BSEG|BKPF|ACDOCA|VBAK|VBAP|LIKP|LIPS|VBRK|VBRP|"
    r"DFKKBPTAXNUM|.*TAXNUM.*|.*STCD\d*.*|.*TCKN.*|.*VKN.*"
    r")$",
    re.IGNORECASE,
)


def is_sensitive_table(table) -> bool:
    return bool(table and _SENSITIVE_TABLE.match(str(table).strip()))


def require_data_access(table, *, acknowledge_risk: bool = False,
                        approval_text=None, what: str = "table read") -> None:
    """Gate sensitive-table reads on QA/PRD behind an explicit affirmative ack.
    DEV is exempt. Vague text ("try", "fetch") is NOT affirmative.
    """
    if get_active_tier() == "DEV":
        return
    if not is_sensitive_table(table):
        return
    if acknowledge_risk and approval_text and str(approval_text).strip().lower() in _AFFIRMATIVE:
        return
    raise GuardrailViolation(
        "GR_PII",
        f"{what} refused — '{table}' is a sensitive/PII table and this is a non-DEV "
        f"system. To proceed (KVKK): pass acknowledge_risk=true AND approval_text with an "
        f"affirmative word ('approve'/'proceed'/'onay'). Vague intent is not enough.",
        table=str(table),
    )


# --- Pre-push deterministic validators (ported from TRAKYA validators, v1.4.7) ---
_METHODS_START = re.compile(r"^\s*(CLASS-METHODS|METHODS)\b", re.IGNORECASE)
_TYPE_C_LEN = re.compile(r"\bTYPE\s+c\s+LENGTH\s+\d+", re.IGNORECASE)
_METHOD_IMPL = re.compile(r"^\s*METHOD\s+\w", re.IGNORECASE)


def scan_method_param_type_c(source: str):
    """Find `TYPE c LENGTH n` inside METHODS declarations (not bodies/TYPES).

    In a source-based class this makes the save fail with a LINE-NUMBER-LESS HTTP 400
    (ResourceScanDuringSaveFailure) — hours of blind bisecting. Catch it pre-PUT.
    Returns list of (line_no, text). `TYPE string` or a DDIC element is the fix.
    """
    hits, in_decl = [], False
    for i, raw in enumerate((source or "").splitlines(), 1):
        line = raw.split('"', 1)[0]  # strip line comment
        if _METHOD_IMPL.match(line):
            in_decl = False
            continue
        if _METHODS_START.match(line):
            in_decl = True
        if in_decl and _TYPE_C_LEN.search(line):
            hits.append((i, raw.strip()))
        if in_decl and line.rstrip().endswith("."):
            in_decl = False
    return hits


_DDIC_FIELD_RE = re.compile(
    # field name : FULL type spec up to ; or end-of-line. Capturing the whole spec
    # (not just the leading token) lets us detect inline-builtin retypes like
    # abap.char(50) -> abap.char(80), not only DTEL-named retypes.
    r"^\s*(?:key\s+)?([a-z][a-z0-9_]*)\s*:\s*([^;\n{}]+)",
    re.IGNORECASE | re.MULTILINE)
_DDIC_TABLE_RE = re.compile(r"define\s+table\s+([a-z][a-z0-9_]*)", re.IGNORECASE)
_DDIC_NON_FIELD = {"define", "table", "with", "include"}


def parse_ddic_fields(text: str) -> dict:
    """{field_lower: dtel_lower} from a DDIC table DDL source."""
    out = {}
    for fld, dtel in _DDIC_FIELD_RE.findall(text or ""):
        if fld.lower() in _DDIC_NON_FIELD:
            continue
        # normalize the type spec: lowercase, collapse inner whitespace
        out[fld.lower()] = " ".join(dtel.split()).lower()
    return out


def diff_ddic_fields(live_text: str, new_text: str):
    """Compare live vs new DDIC source → (dropped, type_changed, added).
    dropped:[field]; type_changed:[(field,old_dtel,new_dtel)]; added:[field]."""
    live, new = parse_ddic_fields(live_text), parse_ddic_fields(new_text)
    dropped = [f for f in live if f not in new]
    type_changed = [(f, live[f], new[f]) for f in live if f in new and live[f] != new[f]]
    added = [f for f in new if f not in live]
    return dropped, type_changed, added
