#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SAP ADT MCP server for sap-consultant — typed tool layer over the same sap_adt_lib/sap_client
engine the CLI scripts use.

WHY THIS EXISTS (two wins the CLI scripts can't give):
  1. Persistent session / lock reuse. A CLI script is a fresh process per call:
     new HTTP session, new CSRF, new lock — a retry re-locks and can orphan the
     previous lock into a ghost transport. This server is long-lived and keeps ONE
     SAPClient (its requests.Session, sap-contextid cookie, CSRF token, and any
     lock handle) alive across tool calls. SAP sees one continuous stateful session,
     so lock -> push -> activate -> unlock share context and retries reuse it.
  2. Native typed tools + clean result objects. Every tool returns a structured dict
     ({ok, ...} / {ok: false, error, message}) instead of stdout the agent must parse.

Run standalone:   python adt_mcp_server.py
Registered as a Claude Code plugin MCP server via plugins/sap-consultant/.mcp.json.

Config: resolves .conn_adt from ADT_CWD env (or the launch cwd). Guardrails
(guardrails.py) and ADT_READONLY apply exactly as in the CLI path.
"""
from __future__ import annotations

import contextlib
import functools
import io
import json
import os
import re
import sys
from pathlib import Path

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

# scripts/ dir (this file's dir) on path so sap_client / sap_adt_lib / guardrails import.
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# CRITICAL (stdio MCP): sys.stdout IS the JSON-RPC channel. sap_client/sap_doctor
# call print() liberally — those bytes would corrupt the protocol. And redirecting
# sys.stdout per-call (the old approach) RACES FastMCP's response write and HANGS
# the call until the client disconnects. Fix: route ALL print() to stderr
# process-wide and NEVER touch sys.stdout. (Confirmed: the tool functions return in
# ~2s when called directly; only the global-stdout-redirect path hung.)
import builtins as _builtins
_orig_print = _builtins.print
def _stderr_print(*args, **kwargs):
    kwargs.setdefault("file", sys.stderr)
    return _orig_print(*args, **kwargs)
_builtins.print = _stderr_print

from mcp.server.fastmcp import FastMCP


def _forbid_unknown_tool_arguments():
    """Make the stdio MCP path REFUSE an argument no tool declares.

    FastMCP builds a pydantic model per tool from its signature, and pydantic's
    default is `extra='ignore'`. So an argument the tool does not have is dropped
    without a word: on 2026-08-20 `adt_push(create_if_missing=True)` was accepted
    twice and did nothing, and `adt_capabilities` answered `ok` to two invented
    arguments (run 3, COMPARISON3 finding 3). A *missing required* argument is
    caught; an *extra* one was not. That is the same silent divergence between what
    was asked and what was done that this engine was repaired for.

    The engine's own HTTP transport never had the problem — it calls the function
    directly, so Python raises TypeError and the bridge answers `bad_args`. Only
    the stdio path needed this.

    Reaches into a FastMCP internal, so it fails *soft*: if the class moves on a
    version bump the server still starts — a consultant mid-task is not helped by an
    import crash — and the warning says what protection was lost. CI cannot catch
    that drift for us (it installs neither `mcp` nor `pydantic`); what CI does check
    is that this function still exists and still asks for `extra='forbid'`.
    `adt_capabilities` reports the flag, so the answer is one call away on a real
    machine.
    """
    try:
        from pydantic import ConfigDict
        from mcp.server.fastmcp.utilities.func_metadata import ArgModelBase
    except Exception as exc:                      # pragma: no cover - version drift
        sys.__stderr__.write(
            f"[sap-adt] WARNING: cannot reach FastMCP's argument model "
            f"({type(exc).__name__}); unknown tool arguments will be silently "
            f"ignored on the stdio path. See COMPARISON3 finding 3.\n")
        return False
    cfg = dict(getattr(ArgModelBase, "model_config", {}) or {})
    cfg["extra"] = "forbid"
    ArgModelBase.model_config = ConfigDict(**cfg)
    return True


_UNKNOWN_ARGS_REFUSED = _forbid_unknown_tool_arguments()

mcp = FastMCP(
    name="sap-consultant-sap-adt",
    instructions=(
        "SAP ABAP Development Tools (ADT) over a persistent session. Work only in the "
        "Z/Y customer namespace (package ZAI by default). ALWAYS confirm a transport with "
        "the user (adt_list_transports) before any write. Guardrails refuse standard-object "
        "writes/deletes; set ADT_READONLY=true to make a QA/PRD connection read-only."
    ),
)

# --- failure honesty --------------------------------------------------------
# FastMCP sets isError ONLY when a tool raises. A tool that returns
# {"ok": False} therefore reaches the client indistinguishable from a success,
# and the client here is an agent. Measured on a live NS4 run before this
# wrapper existed: 64 calls, 64 reported ok, 26 of them failed -- including a
# package create that 409'd and two deletes that did nothing. Anything reading
# the MCP error flag carried on as if the writes had landed.
#
# DIAGNOSIS.md S4 prescribes the fix for one tool (replace the substring
# success-flip with a read-back). This is the same fix applied at the boundary
# instead of per tool: wrapping mcp.tool once leaves all 49 existing
# `"ok": False` return sites untouched, so no tool has to change and none can
# be forgotten. The payload is preserved verbatim in the raised message, so a
# caller that used to read the dict loses nothing -- FastMCP renders it as
# `Error executing tool <name>: {...}`, and the JSON starts at the first brace.
class ToolFailure(Exception):
    """Raised so FastMCP marks the response isError; carries the full payload."""


def _is_failure(result) -> bool:
    """True when a tool's own payload says the operation did not succeed.

    `ok` is authoritative when present: it is this layer's own verdict, set after
    the tool has had its say about idempotent no-ops and URL-less creates, while
    `success` is the raw flag from the library underneath. Where they disagree
    the later judgement is the right one -- an existing package is a success even
    though the create call that found it returned success=False.

    `deleted` is deliberately not consulted: a delete preview legitimately
    returns deleted=False alongside ok=True.
    """
    if not isinstance(result, dict):
        return False
    if "ok" in result:
        return result["ok"] is False
    return result.get("success") is False


def _create_failure(log: str) -> dict:
    """A create that returned False, reported by its cause rather than its banner.

    The three creator wrappers each answered with `log[-900:]`, and the tail of a
    captured stdout is not the reason: a create that fails early prints its
    banner and little else, so the caller got
    "====== Creating ABAP Class: X ====== Package: ZOO001 ..." -- their own
    request echoed back, cause nowhere. Measured on NS4 2026-09-03.

    _salvage_error already knows how to lift a [FAIL]/[ERROR] block out of a
    prose log. Reuse it, and keep the log alongside instead of in place of the
    message.
    """
    salvaged = _salvage_error({"log": log})
    return {"ok": False, "error": "create_failed",
            "message": (salvaged.get("message") or salvaged.get("error")
                        or "creator returned False without stating a reason"),
            "log": (log or "")[-900:]}


def _salvage_error(result: dict) -> dict:
    """Fill an empty `error` from the prose log of a failed call.

    push_object can return success=False with error="" while its log holds the
    only statement of the cause -- live example, a table whose dependencies were
    inactive:

        [FAIL] Activation failed
               Activation was cancelled.
               Nametab for table ZCM901_T_PRCEXC cannot be generated

    A caller reading `error` got an empty string. Both machine-readable channels
    were then uninformative in the same call, which is the pair this wrapper
    exists to close. Additive: never overwrites an error the tool did set.
    """
    if result.get("error") or result.get("message"):
        return result
    log = result.get("log")
    if not isinstance(log, str):
        return result
    lines, block = log.splitlines(), []
    for i, line in enumerate(lines):
        if "[FAIL]" in line or "[ERROR]" in line:
            marker = line.strip()
            block = [marker.split("]", 1)[1].strip() or marker]
            indent = len(line) - len(line.lstrip())
            for nxt in lines[i + 1:]:
                if not nxt.strip():
                    break
                if len(nxt) - len(nxt.lstrip()) <= indent:
                    break
                block.append(nxt.strip())
            break
    if block:
        result["error"] = " / ".join(block)
        result.setdefault("error_source", "log")
    return result


_fastmcp_tool = mcp.tool


def _trace(line):
    """Write a trace line to the REAL stderr, flushed.

    Not print() and not sys.stderr: this module replaces print at import, and
    under mcp.run() sys.stderr is not necessarily the fd the parent captures --
    the first version of this trace produced exactly one line and lost the rest.
    sys.__stderr__ with an explicit flush is the one channel that survives.
    """
    try:
        sys.__stderr__.write("[SESSION] " + line + "\n")
        sys.__stderr__.flush()
    except Exception:
        pass


def _session_fingerprint():
    """Which SAP session is this call actually using?

    The engine's central claim is that ONE session spans every tool call - its
    cookies, CSRF token and lock handles included. In-process that holds; through
    the MCP server, consecutive calls behave like different editors (SAP answers
    "User X is currently editing" to a write following its own create). This
    reports the cookies that would show it, so the claim can be measured instead
    of argued about. See PROPOSAL.md addendum 2.

    Reads the module global rather than calling _get_client(), so tracing never
    triggers a logon by itself.
    """
    try:
        if _client is None:
            return "no client yet"
        jar = getattr(getattr(_client, "adt_client", None), "session", None)
        if jar is None:
            return "no session"
        bits = [f"{c.name}={(c.value or '')[:24]}" for c in jar.cookies
                if "contextid" in c.name.lower() or "sessionid" in c.name.lower()]
        return "; ".join(sorted(bits)) or "no session cookie"
    except Exception as exc:  # never let tracing break a tool call
        return f"unreadable ({exc})"


_SESSION_TRACE = os.environ.get("ADT_SESSION_TRACE", "").strip().lower() in (
    "1", "true", "yes")


import write_gate as _write_gate  # noqa: E402  (the ONE place that says which tools write)
from approval_gate import ASKS as _APPROVAL_ASKS  # noqa: E402


def _package_delivery_unit(package: str):
    """write_gate.package_delivery_unit through this server's session; None also when SAP could
    not be asked (no logon, a lockdown, an SQL failure). The caller matched the name against
    [A-Za-z0-9_/$], so it is safe in the SELECT."""
    try:
        client = _get_client()
        with _quiet():
            return _write_gate.package_delivery_unit(client.run_sql_query, package)
    except Exception:  # noqa: BLE001 -- the tool body will meet the same failure and say so
        return None


def _fm_lookup_sql(sql: str, max_rows: int):
    """The code rules' R022 asks SAP whether a function module is class-based; through this
    server's session, quietly. A failure is None to the gate, which then fires as before."""
    client = _get_client()
    with _quiet():
        return client.run_sql_query(sql, max_rows)


if hasattr(_write_gate, "set_fm_lookup"):
    _write_gate.set_fm_lookup(_fm_lookup_sql)


def _resolve_create_transport(fn, args, kwargs):
    """A creating tool called without a transport in a package that records changes: use the
    pinned session transport, or refuse before anything is sent. See write_gate.CREATE_TOOLS.
    Returns (args, kwargs, note): the call to make, and one line for its answer when the
    package could not be looked up (the create then goes out unchecked), else ''."""
    decide = getattr(_write_gate, "create_transport_decision", None)
    if decide is None:
        return args, kwargs, ""
    pinned = getattr(_client, "session_transport", None) or ""
    action, what = decide(fn.__name__, fn, args, kwargs, pinned, _package_delivery_unit)
    if action == "pin":
        return (*_write_gate.with_transport(fn, args, kwargs, what), "")
    if action == "refuse":
        raise ToolFailure(json.dumps(what, ensure_ascii=False, default=str))
    return args, kwargs, what if action == "unchecked" else ""


def _studio_read(**kw):
    """The snapshot's read leaves the drift guard as it was: a read the agent never saw must not
    become the text push_object compares with, or a colleague's change is overwritten (2026-12-26)."""
    held = getattr(_client, "_source_baselines", None)
    kept = dict(held) if isinstance(held, dict) else None
    try:
        return adt_get_source(**kw)
    except Exception:
        return None
    finally:
        if kept is not None:
            held.clear()
            held.update(kept)


def _studio_snapshot_before(fn, args, kwargs):
    try:
        import studio_history
        if fn.__name__ not in studio_history.TOOLS or studio_history.folder() is None:
            return None
        bound = _write_gate._bound_arguments(fn, args, kwargs) or {}
        return studio_history.before(fn.__name__, bound, _studio_read)
    except Exception:
        return None


def _studio_snapshot_after(snap):
    try:
        import studio_history
        studio_history.after(snap, _studio_read)
    except Exception:
        pass


def _tool_reporting_failures(*d_args, **d_kwargs):
    decorate = _fastmcp_tool(*d_args, **d_kwargs)

    def register(fn):
        @functools.wraps(fn)  # keeps __doc__/__wrapped__ so FastMCP still
        def guarded(*args, **kwargs):  # derives the schema from the real signature
            # THE WRITE GATE. Every tool call -- stdio MCP and the HTTP bridge alike,
            # since both call this wrapped function -- is asked here, before its body
            # runs, whether it would change SAP on a read-only connection (ADT_READONLY,
            # or a QA/PRD tier). The refusal is an ordinary failure payload, so it
            # takes the same road as any other below. See write_gate.py for why the
            # per-tool checks were not enough (16 of 34 write tools had none).
            # First, one spelling per name: %2fitetr%2fx becomes /ITETR/X, so the gate,
            # the namespace check and every URL builder see the same object.
            args, kwargs = _write_gate.plain_name_args(fn, args, kwargs)
            # What else can stop a write comes before refusal(), whose last step is the person's yes
            # in AXET Studio: nobody is asked about a call that cannot go, and the window shows
            # the request just resolved (2026-12-26). A call refusal() stops anyway skips this.
            refused, unchecked, moved = None, "", _connection_moved()
            go_on = getattr(_write_gate, "may_go_on", None)
            if go_on is None or go_on(fn.__name__, fn, args, kwargs):
                if moved and _write_gate.writes(fn.__name__, fn, args, kwargs):
                    refused = {"ok": False, "error": "guardrail_violation", "code": "GR_BINDING_DRIFT",
                               "tool": fn.__name__, "gate": "central", "sent": False,
                               "message": f"{fn.__name__} refused: {moved}"}
                else:
                    # A creating tool with no transport in a package that records changes would leave
                    # the choice to SAP, which opens a request of its own: pin or refuse, here, once.
                    args, kwargs, unchecked = _resolve_create_transport(fn, args, kwargs)
            if refused is None:
                refused = _write_gate.refusal(fn.__name__, fn, args, kwargs)
            task = None
            if refused is None:   # after the yes: the person's own task for a new object, where they have none yet
                refused, task = _task_for_new(fn, args, kwargs)
            if refused is not None:
                raise ToolFailure(json.dumps(refused, ensure_ascii=False, default=str))
            # ADT_SESSION_TRACE=1 prints the SAP session identity around every tool
            # call, to stderr (stdout is the MCP protocol channel). Off by default:
            # it is a diagnostic for the question in PROPOSAL.md addendum 2, not
            # something a consultant needs in their log.
            if _SESSION_TRACE:
                _trace(f"-> {fn.__name__}: {_session_fingerprint()}")
            # AXET Studio's time machine (studio_history.py): the object's source before a
            # source write, kept with the source after it once the write succeeded. Only into
            # an existing .axet-code/studio-history folder; it never blocks or changes a call.
            snap = _studio_snapshot_before(fn, args, kwargs)
            try:
                result = fn(*args, **kwargs)
            finally:
                if _SESSION_TRACE:
                    _trace(f"<- {fn.__name__}: {_session_fingerprint()}")
                _session_bookkeeping()
            # A failed create is exactly when the unchecked line matters: say it either way.
            if unchecked and isinstance(result, dict):
                result = {**result, "transport_check": unchecked}
            if task and isinstance(result, dict):   # also of a failed create: the task is there now
                result = {**result, "task_added": task}
            if _is_failure(result):
                result = _salvage_error(result)
                raise ToolFailure(json.dumps(result, ensure_ascii=False, default=str))
            if moved and isinstance(result, dict):  # an answer, but from the system before
                result = {**result, "connection_changed": moved}
            # The rules' warnings reach the agent that wrote the code, not only the log.
            if isinstance(result, dict):
                warned = _write_gate.code_rules_warnings(fn.__name__, fn, args, kwargs)
                if warned:
                    result = {**result, "code_rule_warnings": warned}
                # A person's yes to break a rule goes to the project's documents, not the code.
                excepted = _write_gate.record_rule_exceptions(fn.__name__, fn, args, kwargs)
                if excepted:
                    result = {**result, "rule_exceptions_recorded": excepted}
                if hasattr(_write_gate, "fiori_contract_hint"):
                    hint = _write_gate.fiori_contract_hint(fn.__name__, fn, args, kwargs)
                    if hint:
                        result = {**result, "fiori_contract": hint}
            if snap is not None:
                _studio_snapshot_after(snap)
            return result

        return decorate(guarded)

    return register


mcp.tool = _tool_reporting_failures

# --- persistent client: the heart of win #1 ---------------------------------
_client = None

# What .conn_adt said when _client was built: {"file": path, "ADT_SAP_URL": .., "ADT_SAP_CLIENT": ..}.
_BOUND_TO: dict = {}
_BINDING_KEYS = ("ADT_SAP_URL", "ADT_SAP_CLIENT")


def _conn_binding() -> dict:
    """The system .conn_adt names NOW ({} when it cannot be read)."""
    try:
        import guardrails
        import sap_adt_lib
        path = getattr(sap_adt_lib, "conn_path", None)
        if not path or not Path(path).is_file():
            return {}
        return {"file": str(path),
                **{k: guardrails._conn_value_with_source(k, Path(path))[0] or "" for k in _BINDING_KEYS}}
    except Exception:  # noqa: BLE001 -- best effort: unknown never blocks
        return {}


def _connection_moved() -> str:
    """Why this server no longer speaks to the system .conn_adt names, or "".

    The client is built once and lives as long as the server, while the tier is read fresh
    from the file: after an edit, a client still bound to the old system was judged by the
    new file's tier. Only adt_push asked (guardrails.require_binding_current); activate,
    delete and every create went to the old system (2026-12-22). Compared with what the
    same file said when the client was built, so no spelling of the URL can look like a move.
    """
    if _client is None or not _BOUND_TO:
        return ""
    now = _conn_binding()
    if not now or now["file"] != _BOUND_TO["file"]:
        return ""
    changed = [f"{k} {_BOUND_TO[k] or '(empty)'} -> {now[k] or '(empty)'}"
               for k in _BINDING_KEYS if now[k] != _BOUND_TO[k]]
    if not changed:
        return ""
    return (".conn_adt changed after this server connected (" + "; ".join(changed) + "), so it "
            "still speaks to the OLD system. Ask the consultant, then restart it: "
            "py <SCRIPTS_DIR>/adt_call.py --restart (or reload the MCP server).")


# --- auth-failure circuit breaker (v1.4.x) -----------------------------------
# A bad-credential .conn_adt otherwise lets an agent loop retry logins forever,
# burning SAP's login/fails_to_user_lock attempts (typically 5) and LOCKING the
# account. Once ANY tool call surfaces a real auth failure (401/403), latch it
# process-wide: every subsequent _get_client() call (i.e. every SAP-touching
# tool except ping/adt_doctor, which never call it, and adt_logon, which passes
# bypass_auth_latch=True to attempt one recovery probe) short-circuits with
# error_type=AuthLockdown instead of hitting SAP again. Single-user stdio
# server — a plain module dict is enough, no locks/threads needed.
_AUTH_LATCH = {"failed": False, "detail": ""}


class _AuthLockdownError(Exception):
    """Raised by _get_client() while the auth latch is set (see _AUTH_LATCH)."""
    pass


def _get_client(bypass_auth_latch: bool = False):
    """Lazily build ONE SAPClient and keep it for the server's lifetime.

    This single instance carries the requests.Session (connection pool +
    sap-contextid cookie), the CSRF token, and any active lock handle across
    every tool call — which is exactly what removes the re-lock / orphaned-lock
    ghost-transport class the per-process CLI suffers from.

    bypass_auth_latch: adt_logon passes True so it can attempt ONE recovery
    probe even while the auth latch is set (see _AUTH_LATCH) — every other
    caller is refused before it ever touches SAP.
    """
    global _client
    if _AUTH_LATCH["failed"] and not bypass_auth_latch:
        raise _AuthLockdownError(
            f"SAP auth is latched after a prior authentication failure "
            f"({_AUTH_LATCH['detail']}) — refusing further SAP calls to avoid tripping "
            f"login/fails_to_user_lock (SAP account lockout, typically 5 attempts)."
        )
    if _client is None:
        cwd = os.getenv("ADT_CWD")
        if cwd:
            from sap_adt_lib import set_explicit_working_dir
            set_explicit_working_dir(cwd)
        from sap_client import SAPClient
        _client = SAPClient()
        _BOUND_TO.clear()
        _BOUND_TO.update(_conn_binding())
        _close_leftover_sessions()
    return _client


# --- leftover SAP sessions ----------------------------------------------------
# A killed server leaves its stateful ADT context open on SAP, and every lock in it,
# until SAP's timeout: the next session is told the user is "currently editing" their
# own object. So each process writes down the context it holds (after every tool call,
# only when it changed), and the first client of a later process closes the contexts
# of dead processes of the same user and system. See adt_sessions.py for what was
# measured and what the record holds.
_SESSION_STATE = {"key": None, "leftovers": None}


def _project_dir():
    try:
        import sap_adt_lib
        d = getattr(sap_adt_lib, "_explicit_working_dir", None)
        if d:
            return Path(d)
        cp = getattr(sap_adt_lib, "conn_path", None)
        return Path(cp).parent if cp else None
    except Exception:
        return None


def _session_bookkeeping() -> None:
    """Record (or forget) the stateful context this process holds. Never raises."""
    try:
        if _client is None:
            return
        import adt_sessions
        a = _client.adt_client
        cookies = adt_sessions.session_cookies(a.session.cookies)
        key = tuple((c["name"], c["value"]) for c in cookies)
        if key == _SESSION_STATE["key"]:
            return
        proj = _project_dir()
        if proj is None:
            return
        if cookies:
            adt_sessions.write_record(proj, os.getpid(), a.url, a.user, a.client, cookies)
        else:
            adt_sessions.remove_record(proj, os.getpid())
        _SESSION_STATE["key"] = key
    except Exception:  # noqa: BLE001 - bookkeeping must never fail a tool call
        pass


def _close_leftover_sessions() -> dict:
    """Close the contexts dead processes of this user left on this system."""
    try:
        import adt_sessions
        a = _client.adt_client
        proj = _project_dir()
        if proj is None:
            return {}
        report = adt_sessions.close_leftovers(proj, os.getpid(), a.url, a.user, a.client,
                                              verify=a.session.verify)
    except Exception as exc:  # noqa: BLE001
        report = {"error": str(exc)[:200]}
    _SESSION_STATE["leftovers"] = report
    return report


def _close_own_session() -> None:
    """On a clean exit: end this process's context (releasing its locks), drop the record."""
    try:
        if _client is None or _SESSION_STATE["key"] is None:
            return
        import adt_sessions
        a = _client.adt_client
        cookies = adt_sessions.session_cookies(a.session.cookies)
        if cookies:
            adt_sessions.close_context({"url": a.url, "client": a.client, "cookies": cookies},
                                       verify=a.session.verify, timeout=10)
        proj = _project_dir()
        if proj is not None:
            adt_sessions.remove_record(proj, os.getpid())
    except Exception:  # noqa: BLE001
        pass


import atexit as _atexit  # noqa: E402
_atexit.register(_close_own_session)


@contextlib.contextmanager
def _quiet():
    """Capture SAPClient chatter/errors into a buffer by redirecting STDERR.

    print() is globally routed to stderr at import, so redirecting stderr here
    captures the diagnostics/errors for surfacing in the result. Redirecting
    stderr is SAFE — unlike stdout, it is NOT the stdio JSON-RPC channel, so it
    cannot race/hang the protocol response (that was the v1.2.18 bug)."""
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        yield buf


# --- remediation hints (v1.4.x) ----------------------------------------------
# Maps error_type / error / code strings actually produced in this file and in
# sap_client.py's push_object() to a one-line, actionable next step — so an agent
# can self-recover without re-reading SKILL.md. Additive only: never changes what
# error is raised, only enriches the returned dict with result["hint"].
_HINTS = {
    "AuthLockdown": (
        "Fix credentials in .conn_adt, then restart the MCP server to clear the latch."
    ),
    "GhostTransportPrevented": (
        "SAP returned no CORRNR (object is released-owned or transport-less). In SE09 "
        "open a modifiable request and use 'Include Objects', or pin a valid transport "
        "with adt_set_transport, then retry."
    ),
    "GhostRedirectPrevented": (
        "The owning transport is a 'Generated Request for Change Recording' ghost. "
        "Reassign the object to a real request in SE09/SE03, then retry."
    ),
    "NoTransportResolved": (
        "No transport could be resolved. Confirm one with adt_list_transports and pin it "
        "via adt_set_transport, or pass transport= explicitly."
    ),
    "SourceDriftDetected": (
        "The live active source changed since you last read it (another agent may have "
        "edited it). Re-run adt_get_source to rebase, reapply your change, then push."
    ),
    "PrePushValidationFailed": (
        "A pre-push validator blocked the source (e.g. TYPE c LENGTH n in a method "
        "signature). Fix the flagged line and retry."
    ),
    # lock conflicts — SAPLockError covers BOTH an enqueue (SM12) lock and a CTS object
    # lock (E071K, "locked in request"); the exception message names which.
    "locked": (
        "Locked. If it's your own enqueue (SM12) lock, try adt_clear_lock. If the message "
        "mentions a CTS object lock (E071K / 'locked in request'), that is NOT clearable by "
        "adt_clear_lock — use SE03 -> Transport Organizer Tools -> 'Unlock Objects (Expert "
        "Tool)', or release/reassign the owning task."
    ),
    "SAPLockError": (
        "Locked. If it's your own enqueue (SM12) lock, try adt_clear_lock. If the message "
        "mentions a CTS object lock (E071K / 'locked in request'), that is NOT clearable by "
        "adt_clear_lock — use SE03 -> Transport Organizer Tools -> 'Unlock Objects (Expert "
        "Tool)', or release/reassign the owning task."
    ),
    "foreign_lock": (
        "Lock is held by another user — adt_clear_lock refuses to force-release it. "
        "Ask that user to release it, or use SM12 with the right authorization."
    ),
    "not_removed": (
        "The object is still recorded in the transport (in a task, or locked in the "
        "request). Remove it in SE09 (Object List -> delete the entry), or remove it from "
        "the owning task."
    ),
    "already_exists": (
        "Object already exists. Often fine for an idempotent create; if you intended a NEW "
        "object use a different name, or inspect the existing one with adt_get_source / "
        "adt_search first."
    ),
    "SAPObjectExistsError": (
        "Object already exists. Often fine for an idempotent create; if you intended a NEW "
        "object use a different name, or inspect the existing one with adt_get_source / "
        "adt_search first."
    ),
}


def _hint_for(*codes) -> str:
    """First remediation hint matching any of the given error_type/error/code
    strings (checked in order) — "" if none match. Never raises."""
    for c in codes:
        if c and c in _HINTS:
            return _HINTS[c]
    return ""


def _with_hint(result: dict) -> dict:
    """Merge a remediation hint into an error dict, keyed off result['error_type'] /
    ['error'] / ['code'] — only if the call failed and no hint is already set.
    Additive only: never touches ok/error/message."""
    if isinstance(result, dict) and result.get("ok") is False and "hint" not in result:
        h = _hint_for(result.get("error_type"), result.get("error"), result.get("code"))
        if h:
            result["hint"] = h
    return result


def _naming_gate(name: str, object_type: str, *, root_entity: str = "",
                 extends: str = ""):
    """The naming verdict for a create, and the refusal when this system blocks.

    Returns `(verdict, refusal)`. `refusal` is None unless `.conn_adt` sets
    ADT_NAMING=block AND the name is in breach -- in which case the caller
    returns it and creates nothing. Otherwise the verdict rides back in the
    successful result payload and the object is created either way, because a
    non-conforming name is a convention breach and not damage.

    Fail-soft on purpose, and this is the one place it is right to be: a
    convention check bolted onto a write engine must never be the reason a create
    fails. If naming.py cannot be imported or throws, the write proceeds exactly
    as it did before this module existed.
    """
    try:
        import naming
        verdict = naming.check(name, object_type, root_entity=root_entity,
                               extends=extends)
        if verdict.get("conforms") is False and naming.blocking():
            return verdict, {
                "ok": False, "error": "guardrail_violation", "code": "GR_NAMING",
                "message": (f"Name '{verdict['name']}' does not follow the naming "
                            f"standard ({verdict.get('rule', '')}). Expected: "
                            f"{verdict.get('expected')}. This system sets "
                            f"ADT_NAMING=block in .conn_adt."),
                "naming": verdict}
        return verdict, None
    except Exception:
        return None, None


def _with_naming(out: dict, verdict) -> dict:
    """Attach the verdict to a SUCCESSFUL create.

    Not on failure: a create that failed has a more urgent thing to say, and a
    naming warning stacked on an error reads as a second failure.
    """
    if verdict and isinstance(out, dict) and out.get("ok"):
        out["naming"] = verdict
    return out


def _err(exc: Exception) -> dict:
    """Map SAP exceptions to a structured error object."""
    from sap_adt_lib import (
        SAPAuthenticationError, SAPConnectionError, SAPObjectNotFoundError,
        SAPObjectExistsError, SAPLockError, SAPActivationError, SAPValidationError,
        SAPADTError, SAPSessionExpiredError, SAPSessionLostError,
    )
    # v1.4.x: the auth-latch short-circuit (see _get_client/_AUTH_LATCH) never touched
    # SAP, so it gets its own error_type instead of falling through to "unexpected".
    if isinstance(exc, _AuthLockdownError):
        return _with_hint({"ok": False, "error": "auth_lockdown",
                           "error_type": "AuthLockdown", "message": str(exc)})
    mapping = [
        (SAPSessionExpiredError, "saml_expired"),
        (SAPSessionLostError, "session_lost"),
        (SAPAuthenticationError, "auth_failed"),
        (SAPConnectionError, "connection_failed"),
        (SAPObjectNotFoundError, "not_found"),
        (SAPObjectExistsError, "already_exists"),
        (SAPLockError, "locked"),
        (SAPActivationError, "activation_failed"),
        (SAPValidationError, "validation_error"),
        (SAPADTError, "sap_error"),
    ]
    code = "unexpected"
    for cls, c in mapping:
        if isinstance(exc, cls):
            code = c
            break
    out = {"ok": False, "error": code, "message": str(exc)}
    # `message` now carries SAP's own sentence appended to our label, because
    # SAPADTError.__str__ reads response_text (it did not until 2026-09-03, which
    # is why every refusal looked alike). Also expose it on its own key: a caller
    # deciding what to do next should not have to split a string, and the HTTP
    # status is the difference between "fix your SQL" and "ask for the role".
    reason = ""
    try:
        from sap_adt_lib import adt_reason_from_text
        reason = adt_reason_from_text(getattr(exc, "response_text", "") or "")
    except Exception:
        pass
    if reason:
        out["sap_message"] = reason
    if getattr(exc, "status_code", None):
        out["sap_status"] = exc.status_code
    if isinstance(exc, SAPLockError) and getattr(exc, "lock_owner", None):
        out["lock_owner"] = exc.lock_owner
    # v1.4.x: a real auth failure latches the circuit breaker so no further tool call
    # retries a logon and trips SAP's login/fails_to_user_lock (see _AUTH_LATCH).
    if isinstance(exc, SAPAuthenticationError):
        _AUTH_LATCH["failed"] = True
        _AUTH_LATCH["detail"] = str(exc)[:300]
    # v1.3.4: network-drop triage hint — a dropped VPN shows up as a requests-level
    # connection exception; tell the agent the recovery path instead of a bare error.
    # An HTTP status means SAP (or something in front of it) answered: not a VPN drop.
    _n = type(exc).__name__
    if getattr(exc, "status_code", None):
        pass
    elif 'Connection' in _n or _n in ('Timeout', 'ConnectTimeout', 'ReadTimeout',
                                    'SSLError', 'ChunkedEncodingError', 'ProtocolError'):
        out["hint"] = ("Network/VPN drop suspected — reconnect VPN, then retry the call; "
                       "adt_logon re-validates the persistent session.")
        if getattr(exc, "maybe_done", False):   # "retry the call" would make the second one
            out["hint"] = "Check first, as the message says; do not repeat the call before that."
    return _with_hint(out)


# ============================================================================
# Tools
# ============================================================================

# Raw GitHub URL of the published plugin manifest (source of truth for "latest").
_GITHUB_PLUGIN_JSON = (
    "https://raw.githubusercontent.com/global-innovation-lab/"
    "ntt-sap-agent-kit/main/plugins/sap-consultant/.claude-plugin/plugin.json"
)


def _vtuple(v):
    """'1.4.10' -> (1,4,10) for correct numeric comparison; () if unparseable."""
    try:
        return tuple(int(x) for x in str(v).strip().split("."))
    except Exception:
        return ()


def _newest_installed_version():
    """The newest sap-consultant version present in the plugin cache (OFFLINE, authoritative).
    _SCRIPTS_DIR = .../cache/<marketplace>/sap-consultant/<ver>/skills/sap-adt/scripts, so
    parents[3] is the 'sap-consultant' dir whose children are the installed version folders.
    Returns (version_str, vtuple) of the max, or (None, ()). Never raises.

    This is the signal that catches the real-world trap: the MCP process keeps
    running an OLD version while a newer one sits installed in the cache, and an
    agent globbing the cache can load an even older one. No network needed.
    """
    try:
        vroot = _SCRIPTS_DIR.parents[3]
        best, best_t = None, ()
        for child in vroot.iterdir():
            if child.is_dir():
                t = _vtuple(child.name)
                if t and t > best_t:
                    best, best_t = child.name, t
        return best, best_t
    except Exception:
        return None, ()


def _github_latest_version(timeout=3):
    """Best-effort: the latest published sap-consultant version from GitHub. The repo may be
    PRIVATE, so try `gh api` (uses the user's auth) first, then unauthenticated raw
    (works only if public). Returns a version string or None. Never raises, never
    blocks long. Skipped when ABAP_VERSION_CHECK=off."""
    if os.getenv("ABAP_VERSION_CHECK", "").lower() in ("off", "0", "false", "no"):
        return None
    import json as _json
    # 1) gh CLI (private-repo capable, if installed AND authenticated)
    try:
        import subprocess as _sp
        out = _sp.run(
            ["gh", "api", "-H", "Accept: application/vnd.github.raw",
             "repos/global-innovation-lab/ntt-sap-agent-kit/contents/"
             "plugins/sap-consultant/.claude-plugin/plugin.json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout
        )
        if out.returncode == 0 and out.stdout.strip().startswith("{"):
            return _json.loads(out.stdout).get("version")
    except Exception:
        pass
    # 2) unauthenticated raw (only works once the repo is public)
    try:
        import urllib.request as _u
        req = _u.Request(_GITHUB_PLUGIN_JSON, headers={"User-Agent": "adt-version-check"})
        with _u.urlopen(req, timeout=timeout) as r:
            return _json.loads(r.read().decode("utf-8")).get("version")
    except Exception:
        return None


def _plugin_info() -> dict:
    """Report the running plugin version + install path so an agent can verify WHICH
    code is actually loaded. /reload-plugins does not always restart this MCP process,
    so the on-disk version and the running version can drift — this surfaces the truth.
    Also compares against the latest version on GitHub (best-effort) so a stale
    install is caught before it causes ghost-transport / behavior drift.
    """
    info = {"version": "unknown", "install_path": str(_SCRIPTS_DIR)}
    try:
        import json as _json
        pj = _SCRIPTS_DIR.parents[2] / ".claude-plugin" / "plugin.json"
        info["version"] = _json.loads(pj.read_text(encoding="utf-8")).get("version", "unknown")
    except Exception:
        pass

    running_t = _vtuple(info["version"])

    # (1) OFFLINE, authoritative: is a newer version already installed in the cache
    #     that this still-running MCP process has NOT loaded? (the stale-process trap)
    newest, newest_t = _newest_installed_version()
    if newest:
        info["newest_installed"] = newest
        if running_t and newest_t and newest_t > running_t:
            info["stale_process"] = True
            info["update_hint"] = (
                f"This MCP is RUNNING sap-consultant {info['version']} but {newest} is already "
                f"installed in the cache. Restart the MCP/Claude Code to load it. ALWAYS "
                f"resolve the scripts dir from this ping's install_path — never glob the "
                f"cache (it keeps every old version)."
            )

    # (2) BEST-EFFORT network: a newer version published on GitHub (private repo ->
    #     needs gh auth; silently skipped when unavailable). Compare to newest_installed.
    latest = _github_latest_version()
    if latest:
        info["latest_version"] = latest
        base_t = newest_t or running_t
        if base_t and _vtuple(latest) > base_t:
            info["update_available"] = True
            info.setdefault("update_hint",
                f"sap-consultant {latest} is published on GitHub (installed: "
                f"{newest or info['version']}). Run /plugin update "
                f"sap-consultant@ntt-abap-marketplace, then restart the MCP.")
    return info


@mcp.tool()
def ping() -> dict:
    """Sanity check — is the MCP server alive, which .conn_adt is active, and (critically)
    which plugin VERSION/code path is actually running (to detect stale-process drift)?"""
    cwd = os.getenv("ADT_CWD") or str(Path.cwd())
    return {"ok": True, "service": "sap-consultant-sap-adt", "cwd": cwd,
            "readonly": os.getenv("ADT_READONLY", "").lower() in ("true", "1", "yes"),
            **_plugin_info()}


_CAPABILITY_CACHE = {}

# Marks a probe that is an ACTION surface, not a creatable object — asking which
# tool "creates" ATC is a category error, and listing it as a gap would be noise.
_NOT_AN_OBJECT = "-"

# What this ENGINE can create, per probed feature. The probe itself only reads ADT's
# discovery document, which says what the SYSTEM offers; conflating the two is what
# let `service_definition: true` stand on a system where no tool can create one.
#
# Every name here is asserted to be a real tool by scripts/test_adt_engine.py — a map
# that drifts is the same lie in a new place.
_FEATURE_CREATORS = {
    "cds_view": "adt_create_cds_view",
    "access_control": "adt_create_access_control",
    "metadata_extension": "adt_create_metadata_extension",
    "behavior_definition": "adt_create_behavior_definition",
    # A behaviour pool's handler lives in the `implementations` include of an
    # ordinary class: adt_create/adt_push for the shell, then this for the handler.
    "behavior_implementation": "adt_write_class_include",
    "service_definition": "adt_create_service_definition",
    "service_binding": "adt_create_service_binding",
    "type_group": "adt_create_type_group",
    "lock_object": "adt_create_lock_object",
    "table": "adt_create_ddic_shell",
    "transport": "adt_create_transport",
    "abapgit": None,                   # reached through the abapgit-bridge plugin
    "atc": _NOT_AN_OBJECT,
}


@mcp.tool()
def adt_capabilities(refresh: bool = False) -> dict:
    """What this SAP system offers, and separately what THIS ENGINE can build on it.

    Reads the system's own ADT discovery document and reports which collections
    exist. Answers "can this system do X" BEFORE a write fails at it, instead of
    after: `behaviorimplementation` has no collection on NS4 816 at all, and the
    only way to learn that used to be to attempt it and read a 404.

    **Two different questions, and they used to be answered as one.** `features`
    is the system's answer — what ADT declares. It says nothing about whether any
    tool here can create the thing. On 2026-08-20 an agent read
    `service_definition: true`, planned a RAP service around it, and discovered
    mid-build that no tool creates an SRVD (run 3 / COMPARISON3.md).

    Returns {ok, features:{name: bool}, missing:[...], creates_with:{name: tool},
    declared_but_no_creator:[...], warning?}. Read `creates_with` before planning a
    build, and treat `declared_but_no_creator` as "this system has it, bring
    another client". `refresh=True` re-reads; otherwise the first answer of the
    session is reused, because the discovery document is ~400 KB and does not
    change under a running system.
    """
    try:
        if _CAPABILITY_CACHE and not refresh:
            out = dict(_CAPABILITY_CACHE)
            out["cached"] = True
            return out
        client = _get_client()
        adt = client.adt_client
        with _quiet():
            r = adt.session.get(f"{adt.url}/sap/bc/adt/discovery",
                                headers=adt._get_headers('application/atomsvc+xml'),
                                timeout=adt.timeout_default)
        if r.status_code != 200:
            return {"ok": False, "error": "discovery_failed",
                    "message": f"ADT discovery answered HTTP {r.status_code}"}
        doc = r.text
        # Collection paths, not guesses: each is what the engine would POST to.
        probes = {
            "cds_view": "/sap/bc/adt/ddic/ddl/sources",
            "access_control": "/sap/bc/adt/acm/dcl/sources",
            "metadata_extension": "/sap/bc/adt/ddic/ddlx/sources",
            "behavior_definition": "/sap/bc/adt/bo/behaviordefinitions",
            "behavior_implementation": "/sap/bc/adt/behaviorimplementations",
            "service_definition": "/sap/bc/adt/ddic/srvd/sources",
            "service_binding": "/sap/bc/adt/businessservices/bindings",
            "type_group": "/sap/bc/adt/ddic/typegroups",
            "lock_object": "/sap/bc/adt/ddic/lockobjects/sources",
            "table": "/sap/bc/adt/ddic/tables",
            "transport": "/sap/bc/adt/cts/transportrequests",
            "abapgit": "/sap/bc/adt/abapgit",
            "atc": "/sap/bc/adt/atc",
        }
        # PREFIX match, not exact. ATC declares only sub-collections
        # (/atc/approvers, /atc/worklist, ...), so an exact match reported "ATC not
        # available" on a system where adt_atc_check demonstrably works. A capability
        # probe that answers a confident NO for a working feature is worse than none.
        features = {name: (f'href="{path}' in doc) for name, path in probes.items()}
        gaps = sorted(f for f, ok in features.items()
                      if ok and _FEATURE_CREATORS.get(f) is None)
        out = {"ok": True, "features": features,
               "missing": sorted(k for k, v in features.items() if not v),
               "creates_with": {f: t for f, t in _FEATURE_CREATORS.items()
                                if t not in (None, _NOT_AN_OBJECT)},
               "declared_but_no_creator": gaps,
               # False means a FastMCP version bump moved the internal this engine
               # patches, and an argument no tool declares is being dropped in
               # silence again on the stdio path. See _forbid_unknown_tool_arguments.
               "unknown_args_refused": _UNKNOWN_ARGS_REFUSED,
               "source": "ADT discovery document",
               "caveat": (
                   "`features` says what ADT DECLARES on this system — nothing more. It "
                   "is NOT a statement that this engine can build the thing. Read "
                   "`creates_with` for that, and `declared_but_no_creator` for the "
                   "difference. On 2026-08-20 an agent read service_definition:true, "
                   "planned a RAP service around it, and found no tool can create one "
                   "(run 3, COMPARISON3.md). Features reached by other means (gCTS, for "
                   "one) are absent here rather than reported false."),
               "cached": False}
        if gaps:
            out["warning"] = (
                "ADT declares " + ", ".join(gaps) + " but this engine has no tool to "
                "create " + ("them" if len(gaps) > 1 else "it") + ". Build "
                + ("those" if len(gaps) > 1 else "that") +
                " in Eclipse or another client first; everything downstream "
                "(source push, activation, binding, publish) works here.")
        _CAPABILITY_CACHE.clear()
        _CAPABILITY_CACHE.update(out)
        return out
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_doctor(package: str = "ZAI", probe: str = "", object_type: str = "class") -> dict:
    """Layered connection/environment diagnostic (.conn_adt -> auth/VPN/SAML -> package).

    Returns {ok, rc, report} where report is the human-readable layered output.
    """
    try:
        import sap_doctor
        # Capture the report via a temporary print() shim (NOT sys.stdout redirect,
        # which would race the stdio protocol channel and hang).
        lines = []
        prev = _builtins.print
        _builtins.print = lambda *a, **k: lines.append(" ".join(str(x) for x in a))
        try:
            rc = sap_doctor.run(os.getenv("ADT_CWD"), package, probe or None, object_type)
        finally:
            _builtins.print = prev
        # Keep only the final "SAP DOCTOR" report block (drop SAPClient probe chatter).
        rep = lines
        for i in range(len(lines) - 1, -1, -1):
            if "SAP DOCTOR" in lines[i]:
                rep = lines[max(0, i - 1):]
                break
        return {"ok": rc == 0, "rc": rc, "report": "\n".join(rep)}
    except Exception as exc:
        return _err(exc)


def _forget_refused_client() -> None:
    """After a refused logon, let adt_logon read .conn_adt again instead of its old password.

    The client keeps the password it was built with, so "fix .conn_adt, then adt_logon" sent
    the wrong one again and used up another of SAP's logon attempts (2026-12-22). Only while
    the latch is set: a client that works also holds locks and the pinned transport."""
    global _client
    if not _AUTH_LATCH["failed"] or _client is None:
        return
    _client = None
    import sap_adt_lib
    if getattr(sap_adt_lib, "conn_path", None):
        sap_adt_lib.set_explicit_working_dir(str(Path(sap_adt_lib.conn_path).parent))


@mcp.tool()
def adt_logon() -> dict:
    """Verify SAP connection + auth on the persistent session (VPN/credentials/SAML)."""
    try:
        _forget_refused_client()
        client = _get_client(bypass_auth_latch=True)
        with _quiet():
            client.adt_client.fetch_csrf_token()
        a = client.adt_client
        # 2026-11-24: behind SAML, a public /discovery hands out a token without a session,
        # so logon said ok on expired cookies while reads landed on the sign-in page and a
        # restart re-read the same file. Ask something that needs a session. Not an auth
        # failure for the latch: no password is tried, nothing counts toward a lockout.
        # 2026-12-10: Public Cloud too. It was excluded because check_logon has a BTP probe
        # of its own, but this tool never calls check_logon, so on .s4hana.cloud.sap logon
        # said ok on expired cookies while every read came back as the IdP page.
        if a._session_is_restored():
            with _quiet():
                expired = a._saml_session_expired()
            if expired:
                return {"ok": False, "error": "saml_expired", "status_code": expired,
                        "message": a._saml_expired_message(), **_plugin_info()}
        # The first call always works; a session cookie http cannot carry fails the second.
        if a._session_cookie_withheld():
            with _quiet():
                a.fetch_csrf_token(force_refresh=True)
        # v1.4.x: a successful authentication clears the circuit-breaker latch (see
        # _AUTH_LATCH) so normal tool calls resume.
        _AUTH_LATCH["failed"] = False
        _AUTH_LATCH["detail"] = ""
        out = {"ok": True, "url": a.url, "client": a.client, "user": a.user, **_plugin_info()}
        left = _SESSION_STATE.get("leftovers") or {}
        if left.get("closed") or left.get("failed"):
            out["leftover_sessions"] = left
        # Say which tier writes are judged against, and whether the connection file
        # DECLARED it. An undeclared tier is treated as DEV (writable) so older
        # .conn_adt files keep working -- which means a QA/PRD connection without the
        # line is fully writable. Agents used to guess here (refuse, or hunt for files);
        # now the answer is in the result.
        try:
            import guardrails
            raw = guardrails._conn_value("ADT_SAP_TIER")
            out["tier"], source = guardrails.tier_and_source()
            out["tier_declared"] = bool(raw)
            if source.startswith("default"):
                out["tier_warning"] = (
                    "ADT_SAP_TIER is not set in .conn_adt: treated as DEV (writable). "
                    "If this system is QA or PRD, add ADT_SAP_TIER=QA|PRD before any write.")
        except Exception:  # noqa: BLE001 - diagnostics must never fail a logon
            pass
        return out
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_sql(query: str, max_rows: int = 100, acknowledge_risk: bool = False,
            approval_text: str = "") -> dict:
    """Run a read-only ABAP SQL SELECT via ADT data preview. Returns {ok, columns, rows, total_rows}.

    PII/KVKK guard (v1.4.7): on a QA/PRD system (.conn_adt ADT_SAP_TIER), reading a
    sensitive table (KNA1/LFA1/BSEG/PA*/…/TCKN/VKN) is refused unless acknowledge_risk=true
    AND approval_text contains an affirmative word ('approve'/'proceed'/'onay'). DEV is exempt.
    """
    try:
        from guardrails import require_data_access, GuardrailViolation
        import re as _re
        # Extract the first table after FROM/JOIN for the guard (best-effort).
        _m = _re.search(r'\b(?:FROM|JOIN)\s+([A-Za-z_/][A-Za-z0-9_/]*)', query or '', _re.IGNORECASE)
        _table = _m.group(1) if _m else None
        try:
            require_data_access(_table, acknowledge_risk=acknowledge_risk,
                                approval_text=approval_text or None, what="adt_sql read")
        except GuardrailViolation as gv:
            return gv.as_dict()
        client = _get_client()
        with _quiet():
            result = client.run_sql_query(query=query, max_rows=max_rows)
        if not result:
            return {"ok": False, "error": "no_result", "message": "Query returned no result object"}
        return {"ok": True, "columns": result.get("columns", []),
                "rows": result.get("data", []), "total_rows": result.get("total_rows", 0)}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_list_transports(modifiable_only: bool = True) -> dict:
    """List the current user's transports. Use this to pick a transport BEFORE any write."""
    try:
        client = _get_client()
        with _quiet():
            transports = client.list_user_transports()
        items = transports or []
        if modifiable_only:
            items = [t for t in items if str(t.get("status", "")).upper() in ("D", "MODIFIABLE", "")]
        return {"ok": True, "transports": items}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_get_source(name: str, object_type: str = "class", grep: str = "",
                   method: str = "", include: str = "",
                   function_group: str = "") -> dict:
    """Get an object's active source. Returns {ok, name, type, source}, and
    `pending_inactive` when somebody saved a newer version without activating it.

    A CLASS is not one source file. `source/main` holds the global class only;
    local class definitions/implementations, macros and test classes each live in
    their own include. For a RAP behaviour pool (ZBP_*) main is a generated shell
    and the whole handler is in `implementations`.
      include: "definitions" | "implementations" | "macros" | "testclasses",
               or "all" to concatenate them. Classes only.

    A PROGRAM INCLUDE (a report's `INCLUDE zxx_top.` line, TRDIR-SUBC 'I') is its
    own object: adt_get_source(name="ZXX_TOP", object_type="include"). Asked for
    as object_type="program" it 404s as if it did not exist, and `include=` is
    the class parameter above, not this.

    A FUNCTION MODULE needs `function_group` — it has no URI of its own, and the
    group-less form 404s as if the module did not exist. Find the group with
    adt_sql("SELECT pname FROM tfdir WHERE funcname = 'ZFM_NAME'"): it is PNAME
    without the leading 'SAPL'. Writing one goes through adt_write_function_module,
    never adt_push.

    An ENHANCEMENT IMPLEMENTATION (ENHO) is read with object_type="enhancement"
    (read-only). A source-code plugin (implicit/explicit enhancement, HOOK_IMPL)
    returns its ENHANCEMENT ... ENDENHANCEMENT code plus `hooks` (the programs /
    includes it is attached to). A BAdI implementation (BADI_IMPL) has no source of
    its own: the result lists its implementing `classes`; read each one with
    object_type="class". A class/function-group enhancement (CLASENH/FUGRENH)
    returns its code include's newest stored version. Do not read the
    "<ENHNAME>===...E" include with object_type="include": ADT answers 500.
    When `include` is unset and main turns out to have no implementation body,
    the result carries `includes` (a {name: line-count} map) and a `note` saying
    where the code actually is — so an empty-looking class is never reported as
    empty source.

    Optional token-saving read filters (both default to "" — unset means
    byte-for-byte the original full-source behavior):
      grep:   a regex. Only matching lines plus a few lines of context are
              returned, each prefixed with its 1-based line number.
      method: a method/FORM name. Only that unit's source is returned (the
              METHODS declaration + METHOD...ENDMETHOD block for classes, or
              the FORM...ENDFORM block for reports).
    If both are set, `method` is applied first, then `grep` within its output.
    Both apply to whichever source was selected, main or an include.
    When either filter is used the result also carries filtered=True plus
    full_lines/shown_lines so it's obvious the view is partial.
    """
    try:
        from object_types import get_source_url
        client = _get_client()
        is_class = object_type.lower() in ("class", "clas")

        if object_type.strip().lower() in _ENHO_TYPES:
            if include:
                return {"ok": False, "error": "include_not_supported",
                        "message": "`include` applies to classes, not enhancements."}
            return _read_enhancement(client, name, grep, method)

        if include and not is_class:
            return {"ok": False, "error": "include_not_supported",
                    "message": f"`include` applies to classes; {object_type} has "
                               f"no class includes. Drop the argument. A program "
                               f"include is read as its own object: "
                               f"name='<INCLUDE NAME>', object_type='include'."}

        # --- explicit include read -------------------------------------------
        # No source baseline is recorded here: the baseline protects a later push
        # of source/main, and this is not that source.
        if include:
            with _quiet():
                advertised = client.adt_client.list_class_includes(name)
            usable = [e for e in advertised if e["includeType"] != "main"]
            if not usable:
                return {"ok": False, "error": "no_includes",
                        "message": f"{name} advertises no includes (or the class "
                                   f"could not be read)."}
            names = [e["includeType"] for e in usable]
            if include == "all":
                chosen = usable
            else:
                chosen = [e for e in usable if e["includeType"] == include]
                if not chosen:
                    return {"ok": False, "error": "unknown_include",
                            "message": f"{name} does not have include '{include}'. "
                                       f"It advertises: {names}."}
            parts = []
            with _quiet():
                for entry in chosen:
                    body = client.adt_client.get_class_include_source(
                        name, entry["sourceUri"])
                    parts.append(f"*--- {entry['includeType']} ---\n{body}"
                                 if len(chosen) > 1 else body)
            source = "\n".join(parts)
            result = {"ok": True, "name": name, "type": object_type,
                      "include": include, "available_includes": names,
                      "source": source}
            return _apply_read_filters(result, source, grep, method, name,
                                       object_type)

        src_url = get_source_url(name, object_type, function_group or None)
        with _quiet():
            # version='active' (matches this tool's "active source" contract AND the drift
            # check's read, so a dangling inactive version can't false-drift the next push).
            source = client.adt_client.get_object_source(src_url, version='active')
            # v1.4.8: record this read as the session baseline so a later adt_push can
            # detect a concurrent edit (drift) before silently overwriting it.
            # NOTE: this MUST see the full, unfiltered source — always — even when
            # grep/method below narrow what's actually returned to the caller.
            try:
                client.note_source_baseline(src_url, source)
            except Exception:
                pass

        result = {"ok": True, "name": name, "type": object_type, "source": source}
        if _has_newer_saved_version(client, src_url, source):
            result["pending_inactive"] = True
            result["pending_note"] = (
                "This is the ACTIVE source. A newer version is saved but not activated (yours "
                "from a failed activation, or a colleague's). adt_edit_source / adt_edit_method "
                "build on that one; a whole file built on this text and pushed replaces it. Ask "
                "before writing.")

        # A class whose main implements nothing is the case where "here is the
        # source" misleads: the code is in an include and the reader cannot tell.
        # Only then is it worth the extra round trips — every class advertises
        # definitions/implementations/macros whether or not they hold anything,
        # so the advertised list alone would be the same noise on every read.
        if is_class:
            from source_slice import has_implementation_body
            if not has_implementation_body(source):
                with _quiet():
                    sizes = {}
                    for entry in client.adt_client.list_class_includes(name):
                        if entry["includeType"] == "main":
                            continue
                        try:
                            body = client.adt_client.get_class_include_source(
                                name, entry["sourceUri"])
                        except Exception:
                            continue
                        sizes[entry["includeType"]] = len(body.splitlines())
                if sizes:
                    result["includes"] = sizes
                    biggest = max(sizes, key=sizes.get)
                    if sizes[biggest] > 3:
                        result["note"] = (
                            f"main implements nothing; {sizes[biggest]} lines are in "
                            f"the '{biggest}' include. Read it with "
                            f"include='{biggest}'.")

        return _apply_read_filters(result, source, grep, method, name, object_type)
    except Exception as exc:
        out = _err(exc)
        # An include asked for as a program is the 404 agents hit most (2026-12-04):
        # say the one argument that reads it rather than "not found".
        if object_type.lower() in ("program", "prog") and (
                out.get("error") == "not_found" or "404" in str(out.get("message", ""))):
            tip = (f"If {name} is an include (an INCLUDE line of a report), "
                   f"read it with object_type='include'.")
            out["hint"] = f"{out['hint']} {tip}" if out.get("hint") else tip
        return out


def _has_newer_saved_version(client, src_url: str, active: str) -> bool:
    """True when SAP holds a saved, not activated version whose text differs from `active`."""
    try:
        with _quiet():
            latest = client.adt_client.get_object_source(src_url)
    except Exception:  # noqa: BLE001  # audit: empty-ok the read itself worked; this only adds a note
        return False
    return latest.replace("\r\n", "\n").strip() != active.replace("\r\n", "\n").strip()


def _replaced_pending(client, name: str, own_too: bool = False) -> dict:
    """What the push just replaced: a saved, not activated version, kept as a local copy.

    A push of a whole file over this session's own failed activation is the normal repair
    and says nothing; an edit is built on the saved version, so one it still replaced was
    saved after the edit read it, and there it matters too."""
    seen = getattr(getattr(client, "adt_client", None), "replaced_pending", None)
    if not seen or (seen["own"] and not own_too):
        return {}
    copy = _keep_pending(name, seen["text"])
    whose = "your own earlier change, whose activation had failed," if seen["own"] else \
        "a version somebody had saved without activating it"
    return {"replaced_pending": copy or True,
            "warning": f"This write replaced {whose} on {name.upper()}. "
                       + (f"Its text is kept in {copy}. " if copy else "Its text could not be kept. ")
                       + "Tell the user, and compare the two before going on."}


def _keep_pending(name: str, text: str) -> str:
    """A local copy of a saved, not activated version; its path, or "" when it cannot be written."""
    import time
    try:
        folder = Path.cwd() / "tmp" / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        stem = name.strip().upper().replace("/", "#")
        path = folder / f"{stem}_not-activated_{time.strftime('%Y%m%d-%H%M%S')}.abap"
        path.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
        return str(path)
    except OSError:
        return ""


# --- edits over a saved, not activated version -------------------------------
# adt_edit_source / adt_edit_method used to build on the ACTIVE source, so an edit after one
# whose activation had failed dropped the first one (2026-12-23). They build on the saved
# version now, and every answer says so: it may be a colleague's unfinished work.
def _saved_version(name: str, object_type: str) -> str:
    from object_types import get_source_url
    with _quiet():
        return _get_client().adt_client.get_object_source(get_source_url(name, object_type))


def _pending_users(adt, name: str) -> set:
    """Who holds the saved, not activated version (DWINACTIV); empty when it cannot be read."""
    key = name.strip().upper()
    try:
        rows = adt._table_rows("SELECT obj_name, uname FROM dwinactiv WHERE obj_name LIKE '%s%%'"
                               % key.replace("'", "''"), 2000)
    except Exception:  # noqa: BLE001 -- unknown is asked about, never assumed to be ours
        return set()
    # A class part is 'ZCL_X   METHOD' or 'ZCL_X=====CCIMP'.
    return {r.get("UNAME", "").upper() for r in rows
            if r.get("OBJ_NAME", "").split("=")[0].split(" ")[0].upper() == key} - {""}


def _pending_base(name: str, object_type: str, agreed: bool) -> tuple[str, str, dict | None]:
    """(saved text, whose it is, None), or a refusal when it is not this user's.

    The edit activates that text too. Somebody else's unfinished work goes live only when
    the user said so (2026-12-23)."""
    from object_types import get_source_url
    saved = _saved_version(name, object_type)
    adt = _get_client().adt_client
    mine = getattr(adt, "_last_put", {}).get(get_source_url(name, object_type))
    if mine is not None and mine.replace("\r\n", "\n").strip() == saved.replace("\r\n", "\n").strip():
        return saved, "your own earlier change, whose activation had failed", None
    with _quiet():
        users = _pending_users(adt, name)
    if users and users == {str(getattr(adt, "user", "") or "").upper()}:
        return saved, "saved by your own user, not in this session", None
    who = ", ".join(sorted(users)) or "a user SAP did not name"
    if agreed:
        return saved, f"not written by this session: {who}", None
    copy = _keep_pending(name, saved)
    return saved, who, {
        "ok": False, "error": "pending_version", "sent": False, "pending_user": sorted(users),
        "message": f"Nothing was written: {name.upper()} has a version saved by {who} that is not "
                   "activated. An edit is built on it and activates it as well."
                   + (f" Its text is in {copy}." if copy else "")
                   + " Tell the user and ask. Only after a yes, call again with include_pending=true."}


def _line_around(text: str, part: str) -> tuple[str, str]:
    """The nearest text before and after the first `part`, layout and case ignored."""
    at = text.index(part)
    before = [ln for ln in text[:at].splitlines() if ln.strip()]
    after = [ln for ln in text[at + len(part):].splitlines() if ln.strip()]
    return tuple(" ".join(ln.lower().split()) for ln in (before[-1] if before else "", after[0] if after else ""))


def _edit_already_saved(old: str, new: str, active: str, saved: str) -> bool:
    """The same edit sent again after its activation failed: `saved` holds it already.

    Without this an edit that adds lines after `old_string` would add them twice. Layout
    and case are ignored, because the push formats what it sends."""
    old, new, active, saved = (" ".join(t.lower().split()) for t in (old, new, active, saved))
    return bool(new) and new in saved and new not in active and old not in saved.replace(new, " ")


def _saved_version_hint(name: str, saved: str) -> str:
    copy = _keep_pending(name, saved)
    return (f"{name.upper()} has a version that is saved but not activated, and edits are built on "
            "that one, not on the active source adt_get_source returns"
            + (f". Read its text in {copy} and take old_string from there" if copy else "")
            + ". If your change is already in it, call adt_activate instead of editing again.")


def _push_edited_on_saved(name: str, object_type: str, edited: str, transport: str,
                          rule_exceptions: list | None, saved: str, whose: str,
                          add_task: bool = False) -> dict:
    """_push_edited for an edit built on `saved`; the answer, good or bad, says so."""
    adt = _get_client().adt_client
    adt.edit_base = saved
    try:
        res = _push_edited(name, object_type, "", edited, transport, rule_exceptions, add_task)
    except ToolFailure as failed:   # a registered tool raises its failed answer
        res = json.loads(str(failed))
    finally:
        adt.edit_base = None
    said = (f"The edit was built on a version of {name.upper()} that was saved but not activated "
            f"({whose}), so the text holds that version's changes and this edit. ")
    if res.get("error") == "syntax":
        said += "An error above may come from that version, not from the edit. "
    return {**res, "built_on_pending": said + ("Tell the user." if whose.startswith("not") else "")}


_ENHO_TYPES = ("enhancement", "enho", "enho/xhh", "enho/xhb", "enhancementimplementation")


def _read_enhancement(client, name: str, grep: str, method: str) -> dict:
    """Read an enhancement implementation (ENHO). Read-only.

    The tool type comes from ENHHEADER first, and only that type's endpoint is
    called: asking enhoxhh for a BAdI implementation (or enhoxhb for a source
    plugin) answers 500/400 and has dropped the ADT session on S25 (2026-12-11).
    Measured on S25: /sap/bc/adt/enhancements/enhoxhh/<name>/source/main returns
    the plugin code as text/plain; the "<ENHNAME>==...E" include AXET tried
    instead answers 500.
    """
    enh = _q(name.strip().upper())
    head = _sql_rows(client, "SELECT enhtooltype FROM enhheader WHERE enhname = "
                             f"'{enh}' AND version = 'A'", 1)
    if not head:
        return {"ok": False, "error": "not_found",
                "message": f"No active enhancement implementation {enh} in ENHHEADER."}
    tool = head[0].get("ENHTOOLTYPE") or ""
    objs = _sql_rows(client, "SELECT obj_type, obj_name, main_type, main_name FROM enhobj "
                             f"WHERE enhname = '{enh}' AND version = 'A'", 500)
    base = {"name": enh, "type": "enhancement", "enhtooltype": tool}

    if tool == "HOOK_IMPL":
        with _quiet():
            source = client.adt_client.get_object_source(
                f"/sap/bc/adt/enhancements/enhoxhh/{enh.lower()}", version='active')
        hooks = sorted({f"{o['MAIN_TYPE']} {o['MAIN_NAME']}" + (
            f" / {o['OBJ_TYPE']} {o['OBJ_NAME']}" if o["OBJ_NAME"] != o["MAIN_NAME"] else "")
            for o in objs})
        result = {"ok": True, **base, "hooks": hooks, "source": source}
        return _apply_read_filters(result, source, grep, method, enh, "enhancement")

    if tool == "BADI_IMPL":
        classes = sorted({o["OBJ_NAME"] for o in objs if o["OBJ_TYPE"] == "CLAS"})
        impls = _sql_rows(client, "SELECT badi_impl, spotname, active FROM badiimpl_enh "
                                  f"WHERE enhname = '{enh}'", 200)
        return {"ok": True, **base, "source": "", "classes": classes,
                "badi_implementations": impls,
                "spots": sorted({o["OBJ_NAME"] for o in objs if o["OBJ_TYPE"] == "ENHS"}),
                "note": "A BAdI implementation has no source of its own; the code is in "
                        "the implementing classes. Read each with "
                        "adt_get_source(name=<class>, object_type='class')."}

    targets = [f"{o['OBJ_TYPE']} {o['OBJ_NAME']}" for o in objs]
    # CLASENH/FUGRENH have no ADT source endpoint, but their code include
    # (<ENHNAME> padded with '=' to 30, then 'E') answers its versions feed even
    # though reading it directly gives 500. Measured on S25 2026-12-11: the stored
    # version equalled the active code for all 58 HOOK_IMPL checked the same way.
    if tool in ("CLASENH", "FUGRENH") and len(enh) <= 30:
        from object_types import get_object_url
        inc = enh.ljust(30, "=") + "E"
        try:
            with _quiet():
                revs = client.adt_client.get_object_revisions(
                    get_object_url(inc, "include"), include="main")
                source = client.adt_client.get_revision_source(revs[0]["uri"]) if revs else None
        except Exception:
            source = None
        if source is not None:
            result = {"ok": True, **base, "objects": targets, "code_include": inc,
                      "version": revs[0].get("id"), "version_date": revs[0].get("date"),
                      "source": source,
                      "note": "Read from the code include's newest stored version (ADT has "
                              "no direct source endpoint for this enhancement type)."}
            return _apply_read_filters(result, source, grep, method, enh, "enhancement")

    return {"ok": False, "error": "not_readable_via_adt", **base,
            "objects": targets,
            "message": f"{enh} is a {tool} enhancement; ADT has no source endpoint for "
                       f"this type. Report it as 'not read' and have it checked in SE80/SE20."}


def _apply_read_filters(result: dict, source: str, grep: str, method: str,
                        name: str, object_type: str) -> dict:
    """Narrow `result['source']` by method/grep. Unset filters return it untouched.

    Shared by the main-source and include reads so both report `filtered`,
    `full_lines` and `shown_lines` the same way — a partial view must never be
    indistinguishable from a whole one.
    """
    if not grep and not method:
        return result

    import re as _re_mod
    from source_slice import grep_source, extract_method
    full_lines = len(source.splitlines())
    view = source

    def empty(message):
        return {**result, "source": "", "filtered": True,
                "full_lines": full_lines, "shown_lines": 0, "message": message}

    if method:
        extracted = extract_method(view, method)
        if extracted is None:
            return empty(f"Method/form '{method}' not found in {name}.")
        view = extracted

    if grep:
        try:
            view = grep_source(view, grep)
        except _re_mod.error as rex:
            return {"ok": False, "error": "invalid_grep_pattern", "message": str(rex)}
        if not view:
            where = f" in method '{method}'" if method else ""
            return empty(f"No lines matching /{grep}/{where} for {name}.")

    return {**result, "source": view, "filtered": True,
            "full_lines": full_lines, "shown_lines": len(view.splitlines())}


@mcp.tool()
def adt_list_package(package: str = "ZAI") -> dict:
    """List objects in a package. Returns {ok, package, count, objects, subpackages}.

    Only the package's own objects: `subpackages` names the packages under it, whose
    objects need a call each. An "empty" package with subpackages is not empty.

    A package that does not exist is an ERROR, not an empty list -- so this can
    be used as the existence pre-flight before creating one. It used to answer a
    made-up name with hundreds of unrelated objects: an empty listing was treated
    as an endpoint failure and fell through to a name search on `<pkg>*`, `Z_*`
    and the first two letters. An empty package that really exists returns
    count 0.
    """
    try:
        client = _get_client()
        with _quiet():
            contents = client.list_package_contents(package)
            below = sorted(set(getattr(client, "last_subpackages", None) or []))
        out = {"ok": True, "package": package, "count": len(contents or []), "objects": contents or [],
               "subpackages": below[:200]}
        if below:
            out["note"] = (f"{len(below)} package(s) lie under {package.upper()}; their objects are "
                           "not in this list")
        return out
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_where_used(name: str, object_type: str = "class", positions: bool = False,
                   max_objects: int = 20) -> dict:
    """Find the objects that use an object. Returns {ok, count, usages}.

    Each usage: name, type, uri, package, usage (SAP's grade, e.g. gradeDirect).
    positions=True also asks SAP where in each user it is used: every usage then
    carries `positions` [{uri, line, column, code}] for the first `max_objects`
    users (SAP answers ten per request); `positions_skipped` counts the rest.
    Lines are 1-based; for a class the uri names the include the line is in.
    A where-used list counts what SAP indexed, not runtime calls: dynamic calls
    (CALL METHOD (name), dynamic SELECT) are not in it.
    The usageSnippets request is ported from ARC-1 1.10.1 `adt/where-used-native.js`
    (MIT, Copyright (c) 2025-2026 Alice Vinogradova and contributors).
    """
    try:
        client = _get_client()
        with _quiet():
            usages = client.where_used(object_name=name, object_type=object_type) or []
            out = {"ok": True, "count": len(usages), "usages": usages}
            if positions:
                cap = max(1, min(int(max_objects or 20), 100))
                ids = [u["object_identifier"] for u in usages if u.get("object_identifier")]
                found = client.adt_client.usage_snippets(ids[:cap])
                for u in usages:
                    ident = u.get("object_identifier")
                    if ident in found:
                        u["positions"] = found[ident]
                out["positions_skipped"] = max(0, len(ids) - cap)
        return out
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_leftover_sessions(close: bool = True) -> dict:
    """SAP sessions a killed engine process left open in this project, with their locks.

    A closed terminal or a restarted launcher leaves the old process's stateful ADT
    session open on SAP until its timeout, and every lock in it: "User X is currently
    editing ..." about your own object, which adt_clear_lock cannot clear. The engine
    already closes these when it starts; call this when that message appears anyway.
    close=True (default) ends each one, which releases its locks; close=False only lists.
    Only sessions of THIS user on THIS system whose process is gone are touched.
    """
    try:
        import adt_sessions
        client = _get_client()
        a = client.adt_client
        proj = _project_dir()
        if proj is None:
            return {"ok": False, "error": "no_project_dir",
                    "message": "No project folder (.conn_adt) found, so no session records."}
        if close:
            report = adt_sessions.close_leftovers(proj, os.getpid(), a.url, a.user, a.client,
                                                  verify=a.session.verify)
            return {"ok": not report.get("failed") and "error" not in report, **report}
        to_close, stale = adt_sessions.leftovers(proj, os.getpid(), a.url, a.user, a.client)
        return {"ok": True, "leftover": [{"pid": r.get("pid"), "written": r.get("written")}
                                         for r in to_close], "stale_records": len(stale)}
    except Exception as exc:
        return _err(exc)


def _text_parts(object_type: str) -> list:
    import sap_adt_lib as L
    return ["symbols"] if object_type.lower() in ("class", "clas") else list(L.TEXT_ELEMENT_CT)


@mcp.tool()
def adt_text_elements(name: str, object_type: str = "program", part: str = "") -> dict:
    """Read the text elements of a program, function group or class. READ-ONLY.

    Parts: symbols (the TEXT-001 / 'Text'(001) literals), selections (labels of
    PARAMETERS / SELECT-OPTIONS), headings (list and column headings). A class has
    symbols only. Texts are in the logon language. Returns {ok, parts:{part:
    [{key, text, max_length?, ddic_ref?}]}}; ddic_ref=true is a selection text taken
    from the dictionary. Change them with adt_write_text_elements.
    """
    try:
        import sap_adt_lib as L
        a = _get_client().adt_client
        parts = _text_parts(object_type)
        if part and part not in parts:
            return {"ok": False, "error": "bad_part", "message": f"part is one of {parts}"}
        out = {}
        with _quiet():
            for p in ([part] if part else parts):
                out[p] = L.parse_text_elements(a.read_text_elements(object_type, name, p))
        return {"ok": True, "name": name.upper(), "parts": out}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_write_text_elements(name: str, part: str, entries: list, object_type: str = "program",
                            merge: bool = True, transport: str = "") -> dict:
    """Change one part of a program's, function group's or class's text elements.

    entries=[{key, text, max_length?, ddic_ref?}], e.g. symbols [{"key": "001", "text": "Total"}],
    selections [{"key": "P_BUKRS", "text": "Company code"}]; a selection with
    ddic_ref=true takes the field's dictionary label (SE38 "Dictionary ref."), and an
    entry given without it is written as its own text. merge=True (default)
    changes or adds only the keys given and keeps the rest; merge=False replaces the
    part with exactly `entries`. The text pool is locked, saved, unlocked and
    activated; the answer lists the keys added, changed and removed. Texts are saved
    in the logon language. Z/Y objects only, on a writable system; transport= is the
    object's request (taken from its lock when omitted; $TMP needs none).
    """
    try:
        import sap_adt_lib as L
        a = _get_client().adt_client
        parts = _text_parts(object_type)
        from guardrails import require_writable, require_customer_namespace, GuardrailViolation
        try:
            require_writable(what="write text elements")
            require_customer_namespace(name, what=object_type)
        except GuardrailViolation as gv:
            return {"ok": False, "error": "guardrail_violation", "message": str(gv)}
        if not part or part not in parts:
            return {"ok": False, "error": "bad_part", "message": f"write needs part= one of {parts}"}
        new = [{"key": str(e["key"]).strip(), "text": str(e.get("text", "")),
                **({"max_length": int(e["max_length"])} if e.get("max_length") else {}),
                **({"ddic_ref": True} if part == "selections" and e.get("ddic_ref") else {})}
               for e in (entries or []) if str(e.get("key", "")).strip()]
        with _quiet():
            current = L.parse_text_elements(a.read_text_elements(object_type, name, part))
            if merge:
                by_key = {e["key"]: dict(e) for e in current}
                for e in new:
                    old = by_key.get(e["key"], {})
                    if "max_length" not in e and old.get("max_length"):
                        e["max_length"] = max(old["max_length"], len(e["text"]))
                    by_key[e["key"]] = e
                final = list(by_key.values())
            else:
                final = new
            too_long = [e["key"] for e in final
                        if e.get("max_length") and len(e["text"]) > e["max_length"]]
            if too_long:
                return {"ok": False, "error": "text_too_long",
                        "message": f"text longer than its max_length: {too_long}; pass a larger max_length"}
            res = a.write_text_elements(object_type, name, part,
                                        L.render_text_elements(part, final), transport or None)
        before = {e["key"]: e["text"] for e in current}
        after = {e["key"]: e["text"] for e in L.parse_text_elements(res["after"])}
        act = res.get("activation")
        activated = bool(act.get("success", True)) if isinstance(act, dict) else bool(act)
        return {"ok": activated, "name": name.upper(), "part": part,
                "transport": res.get("transport"), "activated": activated,
                "added": sorted(k for k in after if k not in before),
                "changed": sorted(k for k in after if k in before and after[k] != before[k]),
                "removed": sorted(k for k in before if k not in after)}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_set_description(name: str, object_type: str, description: str,
                        function_group: str = "", transport: str = "") -> dict:
    """Change an existing object's short description (the title SE80/Eclipse show).

    For any type with its own ADT document: program, include, class, interface,
    function group, table, structure, data element, domain, table type, CDS view,
    message class ... A program's description is also its selection-screen title.
    The object is locked, its metadata saved with the new text, unlocked and
    activated; the answer gives the old and the new text (an object that already
    has the text is left alone, unchanged=true). At most 60 characters.
    Z/Y objects only, on a writable system; transport= is the object's request
    (taken from its lock when omitted; $TMP needs none).
    """
    try:
        from guardrails import require_writable, require_customer_namespace, GuardrailViolation
        from object_types import get_object_url
        text = (description or "").strip()
        try:
            require_writable(what="change a description")
            require_customer_namespace(name, what=object_type)
        except GuardrailViolation as gv:
            return {"ok": False, "error": "guardrail_violation", "message": str(gv)}
        if not text or len(text) > 60:
            return {"ok": False, "error": "bad_arguments",
                    "message": f"description must be 1-60 characters (got {len(text)})"}
        url = get_object_url(name, object_type, function_group or None)
        with _quiet():
            res = _get_client().adt_client.set_description(url, name, text, transport or None)
        act = res.get("activation")
        activated = bool(act.get("success", True)) if isinstance(act, dict) else bool(act)
        return {"ok": activated and res.get("after") == text, "name": name.upper(),
                "before": res.get("before"), "after": res.get("after"),
                "transport": res.get("transport"), "activated": activated,
                "unchanged": bool(res.get("unchanged"))}
    except Exception as exc:
        return _err(exc)


# E071 object -> (kit object_type, how the object's name is read from OBJ_NAME).
# LIMU rows name a part of a bigger object; the part is reviewed as the whole object.
_TR_SOURCE_TYPES = {
    ("R3TR", "CLAS"): "class", ("R3TR", "INTF"): "interface", ("R3TR", "PROG"): "program",
    ("R3TR", "DDLS"): "cds", ("R3TR", "BDEF"): "bdef", ("R3TR", "DCLS"): "dcls",
    ("LIMU", "METH"): "class", ("LIMU", "CPUB"): "class", ("LIMU", "CPRI"): "class",
    ("LIMU", "CPRO"): "class", ("LIMU", "CINC"): "class", ("LIMU", "CLSD"): "class",
    ("LIMU", "REPS"): "program", ("LIMU", "INTD"): "interface",
}


@mcp.tool()
def adt_transport_diff(transport: str, max_objects: int = 20, context_lines: int = 2,
                       max_chars: int = 30000, ignore_layout: bool = True) -> dict:
    """What a transport request changes in source, object by object. READ-ONLY.

    Reads the request's and its tasks' object list (E071), keeps the objects that have
    source (classes, interfaces, programs, CDS, BDEF, DCL; method and include entries
    count as their class/program) and diffs each:
      - released request: the version SAP stored for THIS request vs the one before it;
      - open request: the active source vs the newest stored version -- the request's
        change, unless something outside it changed the object too (`basis` says which);
      - no stored version: a new object, reported by size.
    Other entries (tables, data elements, customizing keys ...) are listed under
    `not_diffed`. Long diffs are cut at max_chars in total and say so. Needs the SQL
    read the kit uses for E070/E071. Idea from ARC-1 (transport diff, MIT).
    """
    try:
        import re as _re
        from object_types import get_object_url
        from source_slice import source_diff
        tr = (transport or "").strip().upper()
        if not _re.fullmatch(r"[A-Z0-9]{3}K\d{6}", tr):
            return {"ok": False, "error": "bad_arguments", "message": "transport like NS4K900366"}
        client = _get_client()
        a = client.adt_client
        with _quiet():
            head = client.run_sql_query(
                f"SELECT trkorr, trstatus, strkorr FROM e070 WHERE trkorr = '{tr}' OR strkorr = '{tr}'", 200)
            rows = (head or {}).get("data") or []
            if not rows:
                return {"ok": False, "error": "not_found", "message": f"{tr} is not in E070"}
            status = next((r[1] for r in rows if r[0] == tr), "")
            released = status in ("R", "N")
            keys = sorted({r[0] for r in rows})
            in_list = ", ".join(f"'{k}'" for k in keys)
            e071 = client.run_sql_query(
                f"SELECT pgmid, object, obj_name FROM e071 WHERE trkorr IN ({in_list})", 2000)
        objects, not_diffed = {}, []
        for pgmid, obj, name in (e071 or {}).get("data") or []:
            kind = _TR_SOURCE_TYPES.get((pgmid, obj))
            if not kind:
                not_diffed.append(f"{pgmid} {obj} {name}")
                continue
            base = name[:30].rstrip("=").strip() if pgmid == "LIMU" and obj != "REPS" else name.strip()
            objects.setdefault((base.upper(), kind), None)
        out, budget, skipped = [], int(max_chars), []
        for n, (oname, kind) in enumerate(sorted(objects)):
            if n >= int(max_objects):
                skipped.append(oname)
                continue
            entry = {"name": oname, "type": kind}
            try:
                with _quiet():
                    url = get_object_url(oname, kind)
                    revs = a.get_object_revisions(url)
                    feed = a.revision_feed_url(url)
                    mine = [i for i, r in enumerate(revs) if r.get("transport") == tr]
                    if released and mine:
                        i = mine[0]
                        new = a.get_revision_source(revs[i]["uri"])
                        old = a.get_revision_source(revs[i + 1]["uri"]) if i + 1 < len(revs) else ""
                        entry["basis"] = ("this request's version vs the one before it"
                                          if i + 1 < len(revs) else "first version: new object")
                    else:
                        new = a.get_active_include_source(feed)
                        old = a.get_revision_source(revs[0]["uri"]) if revs else ""
                        entry["basis"] = ("active vs the newest stored version" if revs
                                          else "no stored version: new object")
                diff, entry["added"], entry["removed"] = source_diff(
                    old, new, max(0, int(context_lines)), ignore_layout)
                entry["changed"] = bool(diff)
                text = "\n".join(diff)
                if budget > 0:
                    entry["diff"] = text[:budget]
                    entry["truncated"] = len(text) > budget
                    budget -= len(entry["diff"])
                else:
                    entry["truncated"] = bool(text)
            except Exception as exc:  # one unreadable object must not hide the others
                entry["error"] = str(exc)[:200]
            out.append(entry)
        return {"ok": True, "transport": tr, "status": status, "released": released,
                "tasks": [k for k in keys if k != tr], "objects": out,
                "objects_not_read": skipped, "not_diffed": not_diffed[:200]}
    except Exception as exc:
        return _err(exc)


def _sql_rows(client, query: str, max_rows: int) -> list[dict]:
    res = client.run_sql_query(query, max_rows) or {}
    cols = [c.upper() for c in res.get("columns") or []]
    return [{k: (v.strip() if isinstance(v, str) else v) for k, v in zip(cols, row)}
            for row in res.get("data") or []]


def _q(v: str) -> str:
    return str(v or "").replace("'", "''")


_SPOOL_COLS = ("rqident, rqclient, rqowner, rqcretime, rqtitle, rq0name, rq1name, rq2name, "
               "rqdoctype, rqdest, rqpjreq, rqo1name")


def _spool_entry(r: dict) -> dict:
    t = r.get("RQCRETIME") or ""
    return {"number": int(r.get("RQIDENT") or 0), "client": r.get("RQCLIENT"),
            "owner": r.get("RQOWNER"), "title": r.get("RQTITLE"),
            "created": f"{t[0:4]}-{t[4:6]}-{t[6:8]} {t[8:10]}:{t[10:12]}:{t[12:14]}" if len(t) >= 14 else t,
            "kind": r.get("RQDOCTYPE"), "device": r.get("RQDEST"),
            "pages": int(r.get("RQPJREQ") or 0) if str(r.get("RQPJREQ") or "").isdigit() else None,
            "name_parts": [r.get("RQ0NAME"), r.get("RQ1NAME"), r.get("RQ2NAME")],
            "temse": r.get("RQO1NAME")}


@mcp.tool()
def adt_spool_list(owner: str = "", title: str = "", program: str = "", job: str = "",
                   days: int = 7, max_rows: int = 50) -> dict:
    """Spool requests (SP01), newest first -- metadata only, no content. READ-ONLY.

    Filters: owner (user), title (* wildcards), program (the writer, as SP01 shows
    it in the third name part, first 12 characters), job (only spools of that
    background job's steps), days back. Each entry: number, client, owner, title,
    created, kind (LIST, OTF, PDF ...), pages, and the job step that wrote it. Read the
    content with adt_spool_read(number). Ported from vibing-steampunk v2.61.0
    pkg/adt/spool.go (MIT, Copyright (c) 2025-2026 Alice Vinogradova and contributors).
    """
    try:
        import datetime as _dt
        client = _get_client()
        terms = []
        if owner:
            terms.append(f"rqowner = '{_q(owner.upper())}'")
        if title:
            terms.append(f"rqtitle LIKE '{_q(title.replace('*', '%'))}'")
        if program:
            terms.append(f"rq2name = '{_q(program.upper()[:12])}'")
        if days and int(days) > 0:
            since = (_dt.datetime.now() - _dt.timedelta(days=int(days))).strftime("%Y%m%d%H%M%S")
            terms.append(f"rqcretime >= '{since}'")
        with _quiet():
            by_job = {}
            if job:
                for r in _sql_rows(client, "SELECT jobname, jobcount, stepcount, progname, variant, "
                                   f"authcknam, listident FROM tbtcp WHERE jobname = '{_q(job.upper())}' "
                                   "AND listident <> '0000000000'", 2000):
                    by_job[int(r["LISTIDENT"] or 0)] = r
                if not by_job:
                    return {"ok": True, "count": 0, "spools": [],
                            "message": f"No step of job {job.upper()} wrote a spool."}
                terms.append("rqident IN (" + ", ".join(str(n) for n in sorted(by_job)[:500]) + ")")
            q = f"SELECT {_SPOOL_COLS} FROM tsp01"
            if terms:
                q += " WHERE " + " AND ".join(terms)
            q += " ORDER BY rqcretime DESCENDING"
            rows = _sql_rows(client, q, max(1, min(int(max_rows or 50), 500)))
            spools = [_spool_entry(r) for r in rows]
            if spools and not job:
                ids = ", ".join(f"'{s['number']:010d}'" for s in spools)
                for r in _sql_rows(client, "SELECT jobname, jobcount, stepcount, progname, variant, "
                                   f"authcknam, listident FROM tbtcp WHERE listident IN ({ids})",
                                   len(spools) * 2):
                    by_job[int(r["LISTIDENT"] or 0)] = r
        for s in spools:
            j = by_job.get(s["number"])
            if j:
                s["job"] = {"name": j["JOBNAME"], "count": j["JOBCOUNT"], "step": j["STEPCOUNT"],
                            "program": j["PROGNAME"], "variant": j["VARIANT"], "user": j["AUTHCKNAM"]}
            s.pop("temse", None)
        return {"ok": True, "count": len(spools), "logon_client": client.adt_client.client,
                "spools": spools}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_spool_read(number: int, max_lines: int = 500, first_line: int = 1) -> dict:
    """The content of one spool request, decoded to text lines (SP01 display). READ-ONLY.

    A list spool (WRITE output) comes back as lines with their page; colour commands
    are removed, box-drawing characters kept. OTF, PDF and other kinds are reported by
    kind and size, not decoded. max_lines / first_line page through a long list.
    Refused with the reason, never answered with "empty": a spool of another client
    (the content tables are client-dependent; log on to that client), a spool kept in
    a file instead of the database (only XBP over RFC reads it), a single-byte code
    page. Spool content is business data: quote it minimally. Ported from
    vibing-steampunk v2.61.0 (MIT, Copyright (c) 2025-2026 Alice Vinogradova and
    contributors).
    """
    try:
        import temse
        client = _get_client()
        n = int(number)
        with _quiet():
            req = _sql_rows(client, f"SELECT {_SPOOL_COLS} FROM tsp01 WHERE rqident = {n}", 1)
            if not req:
                return {"ok": False, "error": "not_found", "message": f"Spool request {n} does not exist."}
            entry = _spool_entry(req[0])
            logon = str(client.adt_client.client or "")
            if entry["client"] and logon and entry["client"] != logon:
                return {"ok": False, "error": "other_client", "spool": entry,
                        "message": f"Spool {n} belongs to client {entry['client']}; this connection "
                                   f"is logged on to {logon}, and the spool content tables only show "
                                   f"the logon client. Read it from a client-{entry['client']} connection."}
            name = _q(entry["temse"])
            head = _sql_rows(client, "SELECT dname, dtype, drectyp, dcharcod, dstotyp, drows, dsize "
                             f"FROM tst01 WHERE dname = '{name}'", 5)
            if not head:
                return {"ok": False, "error": "no_temse", "spool": entry,
                        "message": f"Spool {n} has no TemSe object {entry['temse']} (deleted?)."}
            h = head[0]
            if h.get("DSTOTYP") and h["DSTOTYP"] != "D":
                return {"ok": False, "error": "stored_in_file", "spool": entry,
                        "message": f"Spool {n} is kept in a file on the application server, not in "
                                   f"the database; only the XBP interface over RFC can read it."}
            blocks = _sql_rows(client, "SELECT dpart, drowno, ddatalen, dcontent FROM tst03 "
                               f"WHERE dname = '{name}' ORDER BY dpart, drowno", 20000)
        if not blocks:
            return {"ok": False, "error": "no_content", "spool": entry,
                    "message": f"TST03 holds no content for {entry['temse']}."}
        data = temse.join_blocks([(b["DPART"], b["DROWNO"], b["DDATALEN"], b["DCONTENT"])
                                  for b in blocks])
        entry.pop("temse", None)
        entry.update({"bytes": len(data), "codepage": h.get("DCHARCOD"), "record_type": h.get("DRECTYP")})
        if (entry.get("kind") or "").upper() != "LIST" and (h.get("DTYPE") or "").upper() != "TEXT":
            return {"ok": True, "spool": entry, "decoded": False,
                    "message": f"A {entry.get('kind')} spool is not a list; its {len(data)} bytes "
                               f"are not decoded here (open it in SP01)."}
        decoded = temse.decode_list(data, h.get("DCHARCOD"))
        lines = [ln for ln in decoded["lines"] if ln.get("control") != temse.PAGE_END]
        start = max(1, int(first_line)) - 1
        page = lines[start:start + max(1, int(max_lines))]
        return {"ok": True, "spool": entry, "decoded": True, "pages": decoded["pages"],
                "line_count": len(lines), "first_line": start + 1,
                "lines": [{"page": ln["page"], "text": ln["text"]} for ln in page],
                "truncated": start + len(page) < len(lines)}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_find_definition(name: str, symbol: str, object_type: str = "class", line: int = 0,
                        occurrence: int = 1, include: str = "",
                        function_group: str = "") -> dict:
    """Where is `symbol`, as used in this object's source, defined? READ-ONLY.

    The same answer as F3 in Eclipse: SAP resolves the name in context (a local
    variable, a parameter, a method of another class, a DDIC type ...). line= is the
    1-based line the symbol is used on (default: its first use; occurrence= picks the
    n-th on that line or in the source). Returns {ok, uri, object, line, column, code}:
    `object` is the defining object's name, `code` the defining line when it is in
    this same source. include= for a class's local include.
    Request shape after ARC-1 1.10.1 adt/codeintel.js (MIT, Copyright (c) 2025-2026
    Alice Vinogradova and contributors).
    """
    try:
        import re as _re
        from urllib.parse import unquote
        from object_types import get_object_url
        read = adt_get_source(name, object_type, include=include) if include else \
            adt_get_source(name, object_type, function_group=function_group)
        source = read.get("source") or ""
        lines = source.splitlines()
        pat = _re.compile(r"(?<![\w/~])" + _re.escape(symbol) + r"(?![\w/])", _re.IGNORECASE)
        hits = [(i + 1, m.start()) for i, ln in enumerate(lines)
                for m in pat.finditer(ln) if not line or i + 1 == int(line)]
        if len(hits) < max(1, int(occurrence)):
            return {"ok": False, "error": "not_found",
                    "message": f"'{symbol}' does not occur{' on line ' + str(line) if line else ''} "
                               f"in {name.upper()}{' ' + include if include else ''}."}
        ln, col = hits[max(1, int(occurrence)) - 1]
        base = get_object_url(name, object_type, function_group or None)
        src_url = f"{base}/includes/{include}" if include else f"{base}/source/main"
        client = _get_client()
        a = client.adt_client
        headers = a._get_headers("application/xml")
        headers["Content-Type"] = "text/plain"
        with _quiet():
            r = a._request_with_csrf_retry(
                "post", f"{a.url}/sap/bc/adt/navigation/target", headers=headers,
                params={"uri": f"{src_url}#start={ln},{col + 1}", "filter": "definition"},
                data=source.encode("utf-8"))
        m = _re.search(r'adtcore:uri="([^"]+)"', r.text or "")
        if r.status_code != 200 or not m:
            return {"ok": False, "error": "no_definition", "status": r.status_code,
                    "message": f"SAP found no definition for '{symbol}' at line {ln}."}
        uri = unquote(m.group(1).replace("&amp;", "&"))
        out = {"ok": True, "symbol": symbol, "used_at": {"line": ln, "column": col + 1},
               "uri": uri}
        path = uri.split("#")[0]
        seg = [p for p in path.split("/") if p]
        stop = next((i for i, p in enumerate(seg) if p in ("source", "includes")), len(seg))
        out["object"] = seg[stop - 1].upper() if stop else ""
        pos = _re.search(r"#start=(\d+),(\d+)", uri)
        if pos:
            out["line"], out["column"] = int(pos.group(1)), int(pos.group(2))
            if path.rstrip("/") == src_url.rstrip("/") and 0 < out["line"] <= len(lines):
                out["code"] = lines[out["line"] - 1].strip()
        return out
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_include_main_programs(name: str) -> dict:
    """Which program(s) or function group an include belongs to. Returns {ok, main_programs}.

    An include is checked, activated and run inside its main program; use this before
    a syntax check or an edit of an include whose owner is not obvious from its name
    (an include can belong to several programs). Read-only.
    """
    try:
        client = _get_client()
        with _quiet():
            mains = client.adt_client.include_main_programs(name)
        return {"ok": True, "include": name.upper(), "main_programs": mains}
    except Exception as exc:
        return _err(exc)


def _deletion_check(client, name: str, object_type: str, function_group: str = ""):
    """SAP's own "can this be deleted?" answer, or {'unavailable': reason}."""
    from object_types import get_object_url
    try:
        url = get_object_url(name, object_type, function_group or None)
        with _quiet():
            res = client.adt_client.deletion_check(url)
        return res if res is not None else {"unavailable": "SAP returned no answer for this object"}
    except Exception as exc:
        return {"unavailable": str(exc)[:300]}


@mcp.tool()
def adt_deletion_check(name: str, object_type: str = "class", function_group: str = "") -> dict:
    """Ask SAP whether an object can be deleted, without deleting anything.

    Returns {ok, deletable, strong_references, weak_references, messages, locked_in}.
    A strong reference (an E message, e.g. "Used by 1 other DDIC object") makes SAP
    refuse the delete; weak ones are users that would break. locked_in names the
    request the object is recorded in. Read-only; adt_delete_object asks it first.
    """
    try:
        res = _deletion_check(_get_client(), name, object_type, function_group)
        if "unavailable" in res:
            return {"ok": False, "error": "deletion_check_unavailable", "message": res["unavailable"]}
        return {"ok": True, **res}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_clear_lock(name: str, object_type: str = "class", transport: str = "",
                   function_group: str = "") -> dict:
    """Clear the current user's stale ENQUEUE lock on an object (SM12-equivalent).

    Does NOT clear CTS object locks ("locked in request") — those need SE03 — but
    it does now REPORT them, which is the whole point. There are two kinds of lock
    and only one of them is this tool's business; answering "Not locked" while the
    object sat recorded in someone's request cost a consultant an afternoon on a
    customer system (2026-08, DS4). So every answer says which locks were looked
    for and what was found.
    """
    try:
        from object_types import get_object_url
        client = _get_client()
        url = get_object_url(name, object_type, function_group or None)
        a = client.adt_client
        with _quiet():
            status = a.is_object_locked(url)
            cts = _cts_lock_report(client, url)
            if status is None:
                # The probe got neither "free" nor "held by X" (a 404, an auth page, a
                # network error). That is not "no lock".
                return {"ok": False, "error": "lock_state_unknown", "cts_lock": cts,
                        "message": f"Could not tell whether {name} is locked: SAP answered the "
                                   f"lock probe with neither a lock nor a refusal. Check the "
                                   f"object exists (adt_search), then retry."}
            if status.get("locked"):
                owner = (status.get("lock_owner") or "").upper()
                if owner and owner not in ((a.user or "").upper(), "UNKNOWN"):
                    return _with_hint({"ok": False, "error": "foreign_lock",
                            "message": f"Lock held by {owner}; use SM12 (won't force-release another user).",
                            "cts_lock": cts})
                # Our own user, in ANOTHER session: this process cannot release it by
                # locking and unlocking. If it is a killed engine's session, closing that
                # session releases it; a SAP GUI window in change mode has to be closed.
                leftovers = _close_leftover_sessions()
                after = a.is_object_locked(url)
                cleared = False
                if after and after.get("locked"):
                    cleared = a.clear_enqueue_lock(url, transport=transport or None)
                    after = a.is_object_locked(url)
                still = bool(after and after.get("locked"))
                # Re-read the CTS side: clearing the ENQUEUE lock does not release
                # a request binding, and a caller who stops here retries into a 409.
                out = {"ok": not still, "enqueue_lock_before": True, "cleared": not still,
                       "owner": owner or None, "cts_lock": _cts_lock_report(client, url)}
                if leftovers.get("closed"):
                    out["leftover_sessions_closed"] = len(leftovers["closed"])
                if still:
                    return _with_hint({**out, "error": "own_lock_in_another_session",
                            "message": (f"{name} is locked by your own user ({owner}) in another "
                                        f"session SAP still keeps open, and it is not one this "
                                        f"project's engine recorded: usually a SAP GUI window with "
                                        f"the object in change mode (SE24/SE38/SE80/SE11) -- close "
                                        f"it. Otherwise delete the lock in SM12 filtered by user, or "
                                        f"wait for SAP's session timeout.")})
                if out["cts_lock"]:
                    out["message"] = (
                        f"ENQUEUE lock cleared, but the object is still recorded in "
                        f"{out['cts_lock']['transport']}. That is a CTS lock and this "
                        f"tool cannot clear it — write to that request, or release it "
                        f"in SE03 -> Transport Organizer Tools -> Unlock Objects.")
                return out
            if cts:
                return {"ok": True, "enqueue_lock_before": False, "cts_lock": cts,
                        "message": (
                            f"No ENQUEUE lock — but this object is NOT free: CTS has it "
                            f"recorded in {cts['transport']}"
                            f"{' (another user: ' + cts['owner'] + ')' if cts['foreign'] else ''}. "
                            f"A 409 here is that binding, not a stale lock. Write to "
                            f"{cts['transport']}, or release it in SE03 -> Transport "
                            f"Organizer Tools -> Unlock Objects.")}
            return {"ok": True, "enqueue_lock_before": False, "cts_lock": None,
                    "message": "No ENQUEUE lock and no CTS request binding; the object is free."}
    except Exception as exc:
        return _err(exc)


def _cts_lock_report(client, object_url):
    """Which transport request currently holds this object, if any.

    Best effort and read-only: the same `cts/transportchecks` call `adt_transport_check`
    makes. Returns {transport, owner, description, foreign} or None. Never raises —
    a failure here must not turn a working clear_lock into an error.
    """
    try:
        with _quiet():
            res = client.adt_client.transport_check(object_url)
    except Exception:
        return None
    if not isinstance(res, dict):
        return None
    for lock in (res.get("locks") or []):
        if lock.get("trkorr"):
            return {"transport": lock["trkorr"],
                    "owner": lock.get("as4user", ""),
                    "description": lock.get("as4text", ""),
                    "foreign": bool(lock.get("foreign"))}
    return None


@mcp.tool()
def adt_set_transport(transport: str = "") -> dict:
    """Pin the session's WORKSTREAM TRANSPORT — all subsequent writes (adt_push,
    adt_delete_object) default to it when no transport is passed. Confirm the number
    with the user FIRST (adt_list_transports). Pass transport="" to clear the pin.

    Held in the MCP process memory only (never on disk), so a new session always
    forces re-confirmation — the 'never reuse a transport from memory' rule, enforced
    structurally. Validation: must exist, be MODIFIABLE (D/L), owned by the logon
    user, and not carry SAP's ghost description.
    """
    try:
        client = _get_client()
        if not transport:
            had = getattr(client, "session_transport", None)
            client.session_transport = None
            return {"ok": True, "pinned": None,
                    "message": f"Session transport cleared (was {had})." if had else "No pin was set."}
        trkorr = transport.strip().upper()
        with _quiet():
            info = client.get_transport_info(trkorr)
        if not info:
            return {"ok": False, "error": "not_found",
                    "message": f"Transport {trkorr} not found/visible. adt_list_transports to see yours."}
        status = (info.get("status") or "").upper()
        owner = (info.get("owner") or "").upper()
        me = (client.adt_client.user or "").upper()
        desc = (info.get("description") or "").strip()
        if status not in ("D", "L", "MODIFIABLE"):
            return {"ok": False, "error": "not_modifiable",
                    "message": f"Transport {trkorr} has status '{status}' — only modifiable (D/L) may be pinned."}
        if owner and me and owner != me:
            return {"ok": False, "error": "foreign_transport",
                    "message": f"Transport {trkorr} belongs to {owner}, not {me} — pin refused."}
        from ghost_title import is_ghost_title
        if is_ghost_title(desc):
            return {"ok": False, "error": "ghost_transport",
                    "message": f"Transport {trkorr} is an auto-generated ghost — pin refused."}
        client.session_transport = trkorr
        return {"ok": True, "pinned": trkorr, "owner": owner, "status": status,
                "description": desc,
                "message": f"Session transport pinned: {trkorr} — writes default to it until cleared."}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_transport_status() -> dict:
    """Show the session's transport situation: the pinned workstream transport (if any)
    with its details, task, and recorded-object count. READ-ONLY orientation call."""
    try:
        client = _get_client()
        pinned = getattr(client, "session_transport", None)
        if not pinned:
            return {"ok": True, "pinned": None,
                    "message": ("No session transport pinned. List the open requests with "
                                "adt_list_transports, confirm the number with the user, then "
                                "pin it with adt_set_transport.")}
        _e = lambda v: str(v or '').replace("'", "''")
        with _quiet():
            try:
                info = client.get_transport_info(pinned)
            except Exception as exc:
                info = {"unread": f"the transport list could not be read: {str(exc)[:200]}"}
            task = None
            objects = []
            try:
                t = client.run_sql_query(
                    f"SELECT trkorr FROM e070 WHERE strkorr = '{_e(pinned)}' AND trfunction = 'S'", 5)
                rows = (t or {}).get('data') or []
                task = rows[0][0] if rows and rows[0] else None
                for tr in filter(None, [pinned, task]):
                    o = client.run_sql_query(
                        f"SELECT pgmid, object, obj_name FROM e071 WHERE trkorr = '{_e(tr)}'", 50)
                    for r in (o or {}).get('data') or []:
                        objects.append({"trkorr": tr, "pgmid": r[0], "type": r[1], "name": r[2]})
            except Exception:
                pass
        return {"ok": True, "pinned": pinned, "details": info or {}, "task": task,
                "object_count": len(objects), "objects": objects[:30]}
    except Exception as exc:
        return _err(exc)


# ------------------------------------------------------- format before sending ----
# ATC compares a source with the pretty printer's result (keywords upper, identifiers lower);
# agent-written code failed that check 57 times on one customer DEV (2026-12-12). Every whole-
# source write of ABAP therefore goes through abap_format.format_for_atc first: SAP's pretty
# printer under the user's settings, identifiers lower-cased where the style is keywordUpper,
# blank lines tidied. Behaviour-neutral by construction -- a result that differs in anything but
# layout and case outside literals is not used. format_source=false or ADT_FORMAT=off skips it.
_PP_SETTINGS: dict = {}
_FORMAT_TYPES = {"class", "clas", "program", "prog", "report", "include", "incl", "interface",
                 "intf", "function", "func", "function_module"}


def _format_text(client, text: str, object_type: str, enabled: bool) -> tuple[str, dict | None]:
    """(text to send, report) -- report None when formatting does not apply."""
    if not enabled or os.environ.get("ADT_FORMAT", "").strip().lower() == "off":
        return text, None
    if str(object_type or "").strip().lower() not in _FORMAT_TYPES:
        return text, None
    import abap_format
    adt = client.adt_client
    with _quiet():
        if not _PP_SETTINGS:
            _PP_SETTINGS.update(abap_format.read_style(adt) or {"style": ""})
        res = abap_format.format_for_atc(adt, text, dict(_PP_SETTINGS))
    report = {"changed": res["changed"], "steps": res["steps"],
              "style": res["settings"].get("style", "") or "unknown"}
    if res.get("note"):
        report["note"] = res["note"]
    return res["text"], report


def _format_file(client, source_file: str, object_type: str, enabled: bool) -> dict | None:
    """Format a source file in place before it is pushed, so the local copy holds what SAP
    gets. Line ends follow the file's own (CRLF stays CRLF)."""
    path = Path(source_file)
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None          # the push reports the unreadable file itself
    text, report = _format_text(client, raw, object_type, enabled)
    if report and report["changed"]:
        crlf = "\r\n" in raw and "\r\r\n" not in raw
        path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    return report


# --------------------------------------------- a new customizing table is buffered ----
# ATC reports "SELECT without WHERE" on a small customizing table read whole -- unless the table
# is buffered, and approvers reject the exemption (customer DEV, 2026-12-12: 5 findings closed by
# buffering alone). A table this session created (adt_create_ddic_shell) whose DDL says delivery
# class C or G is therefore made "buffering allowed, fully buffered" right after its first
# successful push. Only a NEW table: an existing one's buffering is someone's decision. The DDL
# push cannot carry it, so the technical settings are written as Eclipse writes them
# (table_settings.adt_write, the request the push used). table_buffering="none" on adt_push
# keeps it off; "full" / "single" ask for that mode on any table.
_NEW_TABLES: set[str] = set()
_DELIVERY_CLASS = re.compile(r"@AbapCatalog\.deliveryClass\s*:\s*#([A-Z])", re.I)


def _buffering_wanted(name: str, object_type: str, source_file: str, asked: str) -> str:
    """'' or the buffering mode to set after this push."""
    if str(object_type or "").strip().lower() not in ("table", "tabl"):
        return ""
    asked = (asked or "auto").strip().upper()
    if asked in ("FULL", "SINGLE"):
        return asked
    if asked != "AUTO" or name.strip().upper() not in _NEW_TABLES:
        return ""
    try:
        ddl = Path(source_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    m = _DELIVERY_CLASS.search(ddl)
    return "FULL" if m and m.group(1).upper() in ("C", "G") else ""


_DATA_MAINT = re.compile(r"@AbapCatalog\.dataMaintenance\s*:\s*#([A-Z_]+)", re.I)


def _sm30_note(name: str, object_type: str, source_file: str) -> str:
    """'' or why SM30 will not open this table. Said at the push, while the table is still empty.

    Copied annotations are the usual cause (customer DEV, 2026-12-26: #RESTRICTED and class A came
    along from BUSAC, four tables had to be changed again). Measured on S25: with #RESTRICTED the
    maintenance dialog is generated without a word and SM30 then answers SV 792. A note, never a
    refusal: a table maintained only inside a view cluster may be restricted on purpose."""
    if str(object_type or "").strip().lower() not in ("table", "tabl") or name.strip().upper()[:1] not in "ZY":
        return ""
    try:
        ddl = Path(source_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    cls, maint = _DELIVERY_CLASS.search(ddl), _DATA_MAINT.search(ddl)
    cls, maint = (cls.group(1).upper() if cls else ""), (maint.group(1).upper() if maint else "")
    if maint in ("", "ALLOWED") or not (cls in ("C", "G", "E") or name.strip().upper() in _NEW_TABLES):
        return ""
    return (f"dataMaintenance is #{maint}: SM30 will not open {name.strip().upper()} (SV 792), also after its "
            "maintenance dialog is generated. If people maintain it there, push it again with #ALLOWED"
            + ("" if cls in ("C", "G", "E") else " and delivery class #C (class A rows go on no request)")
            + ". A table only programs write is right as it is.")


def _set_buffering(client, name: str, mode: str, transport: str) -> dict:
    import table_settings
    with _quiet():
        try:
            res = table_settings.adt_write(client.adt_client, name.upper(), mode, transport or "",
                                           task_of=lambda n: _parent_request(client, n))
        except Exception as exc:  # noqa: BLE001 -- say it; the table itself is pushed
            res = {"ok": False, "error": "request_failed", "message": f"{type(exc).__name__}: {exc}"}
    out = {"mode": mode, "ok": bool(res.get("ok")), "message": res.get("message", "")}
    if not out["ok"]:
        out["message"] = (f"the table is pushed, but buffering was NOT set ({res.get('error')}: "
                          f"{res.get('message', '')}); set it in SE11 technical settings or with "
                          f"atc-solver's table_buffer_set.py")
    return out


def _parent_request(client, number: str) -> str:
    """The request a task belongs to (E070-STRKORR); '' when it is none or unknown."""
    if not re.fullmatch(r"[A-Z0-9]{3}K[0-9]{6}", number or ""):
        return ""
    res = client.run_sql_query(f"SELECT strkorr FROM e070 WHERE trkorr = '{number}'", 1) or {}
    rows = res.get("data") or []
    return str(rows[0][0]).strip() if rows and rows[0] else ""


def _transport_plan(client, names: list, object_type: str, transport: str) -> dict:
    """Where this write goes (foreign_task.plan, reads only); {} for an object that takes no request."""
    import foreign_task
    from object_types import get_adt_type

    def read(sql):
        with _quiet():
            r = client.run_sql_query(sql, max_rows=100) or {}
        if r.get("data") is None:
            raise RuntimeError(str(r.get("error") or r.get("message") or "no answer from SAP"))
        return r["data"]
    try:
        with _quiet():
            # a function module is where its group is
            if client._is_local_object(*((names[1], "functiongroup") if len(names) > 1 else (names[0], object_type))):
                return {}
    except Exception:  # noqa: BLE001 -- not known to be local: it takes a request
        pass
    try:
        code = get_adt_type(object_type).split("/")[0] if object_type else ""
    except Exception:  # noqa: BLE001 -- unknown type: any type's entry counts
        code = ""

    def title(request):
        text = foreign_task.title_of(read, request)
        if not text and hasattr(client, "_holding_requests"):   # a system that keeps E07T from SQL
            with _quiet():
                text = client._holding_requests(names[-1], "functiongroup" if len(names) > 1 else object_type
                                                ).get(request.upper(), "")
        return text
    return foreign_task.plan(read, names, code, getattr(getattr(client, "adt_client", None), "user", "") or "",
                             transport or "", getattr(client, "session_transport", None) or "", title)


def _plan_names(bound: dict) -> list:
    return [str(bound.get("name") or "")] + [g for g in [str(bound.get("function_group") or "")] if g]


_NEW_TYPES = {      # creating tool -> the object's type, for the look into E071 (adt_create* with object_type say it)
    "adt_create_domain": "domain", "adt_create_data_element": "dataelement", "adt_create_table_type": "tabletype",
    "adt_create_type_group": "typegroup", "adt_create_lock_object": "lockobject",
    "adt_create_function_group": "functiongroup", "adt_create_cds_view": "cds",
    "adt_create_metadata_extension": "metadataextension", "adt_create_access_control": "accesscontrol",
    "adt_create_behavior_definition": "behaviordefinition", "adt_create_service_definition": "servicedefinition",
    "adt_create_service_binding": "servicebinding", "adt_message_class": "messageclass",
    "adt_create_package": "package",
}


def _plan_new(client, name: str, bound: dict) -> dict:
    """foreign_task.plan for an object that is about to be made: always in the request the call names
    ({} when it names none: a local package, or one that could not be looked up). A new object has no
    request of its own to find, so this only says whose the named one is and whether the logon user
    has a task there. The pinned request counts as named by the person (adt_set_transport)."""
    import foreign_task
    named = str(bound.get("transport") or "").strip().upper()
    if not named:
        return {}
    package = str(bound.get(_write_gate.CREATE_TOOLS.get(name) or "") or "").strip()
    obj = str(bound.get("name") or bound.get("form") or bound.get("interface") or "").strip().upper()

    def read(sql):
        with _quiet():
            r = client.run_sql_query(sql, max_rows=100) or {}
        if r.get("data") is None:
            raise RuntimeError(str(r.get("error") or r.get("message") or "no answer from SAP"))
        return r["data"]
    try:
        with _quiet():
            if package and client.package_takes_no_request(package):
                return {}
    except Exception:  # noqa: BLE001 -- not known to be local: it takes a request
        pass
    try:
        from object_types import get_adt_type
        code = get_adt_type(bound.get("object_type") or _NEW_TYPES[name]).split("/")[0]
    except Exception:  # noqa: BLE001 -- unknown type: a namesake of another type must not count
        code = "-"
    plan = foreign_task.plan(read, [obj], code, getattr(getattr(client, "adt_client", None), "user", "") or "", named)
    no = plan.get("refusal")
    if no and no.get("error") == "locked_in_request":
        # "without transport" is the way on for an existing object's source; a create always names one
        no["fix"] = (f"tell the person so. To make it in {no['request']}, repeat the call with "
                     f"transport={no['request']}. Moving the object to another request is theirs to do (SE03).")
    pinned = str(getattr(client, "session_transport", None) or "").strip().upper()
    if plan.get("source") == "named" and pinned and pinned in (named, plan["request"]):
        plan["source"] = "pinned"
    return plan


def _before_making(name: str, bound: dict):
    """_plan_before_asking for a creating tool; keeps the plan that opens a task for _task_for_new."""
    try:
        client = _get_client()
    except Exception:  # noqa: BLE001 -- no connection: the tool says so itself
        return None, None
    plan = _plan_new(client, name, bound)
    if plan.get("refusal"):
        return plan["refusal"], None
    if plan.get("opens_task"):
        if plan["source"] == "named" and not bound.get("add_task"):
            import foreign_task
            return foreign_task.needs_task_answer({
                "request": plan["request"], "owner": plan["owner"],
                "object": str(bound.get("name") or bound.get("form") or bound.get("interface") or "").strip().upper()}), None
        _PLANNED.new = (name, plan["request"])
    return None, plan


def _task_for_new(fn, args, kwargs):
    """After the yes, before a creating tool runs: (refusal or None, task or None). The logon user's
    task is opened in the request the person has just seen, and read back from E070; without it SAP
    refuses the new object (2026-12-26, seen on a customer DEV: a data element, HTTP 409)."""
    seen = getattr(_PLANNED, "new", None)
    _PLANNED.new = None
    if not seen or seen[0] != fn.__name__:
        return None, None
    import foreign_task
    client = _get_client()
    plan = _plan_new(client, fn.__name__, _write_gate._bound_arguments(fn, args, kwargs) or {})      # again: the window may have stood open for minutes
    if plan.get("refusal"):
        return plan["refusal"], None
    if not plan.get("opens_task") or plan["request"] != seen[1]:
        return None, None                      # the task has come meanwhile, or SAP cannot say: SAP decides

    def read(sql):
        with _quiet():
            return (client.run_sql_query(sql, max_rows=100) or {}).get("data") or []
    res = foreign_task.ensure_task(read, lambda req, user: client.adt_client.add_transport_task(req, user),
                                   plan["request"], getattr(client.adt_client, "user", "") or "", plan["owner"])
    h = {"request": plan["request"], "owner": plan["owner"]}
    if not res.get("ok"):
        return {**res, "ok": False, "success": False, "sent": False, "needs_task": h}, None
    return None, {**h, "task": res["task"], "created": res["created"]}


def _plan_before_asking(name: str, bound: dict):
    """write_gate.PLAN: (refusal or None, plan or None), before the person is asked for a yes."""
    if name not in _write_gate.PLAN_TOOLS:
        return _before_making(name, bound)
    kind = {"adt_write_class_include": "class", "adt_edit_method": bound.get("object_type") or "class",
            "adt_write_function_module": "function"}.get(name, bound.get("object_type") or "")
    try:
        client = _get_client()
    except Exception:  # noqa: BLE001 -- no connection: the tool says so itself
        return None, None
    plan = _transport_plan(client, _plan_names(bound), kind, bound.get("transport") or "")
    if plan.get("refusal"):
        return plan["refusal"], None
    if plan.get("opens_task") and plan["source"] == "named" and not bound.get("add_task"):
        import foreign_task
        return foreign_task.needs_task_answer({"request": plan["request"], "owner": plan["owner"],
                                               "object": _plan_names(bound)[0].upper()}), None
    _PLANNED.value = (_plan_names(bound)[0].upper(), plan.get("request") or "")
    return None, plan


import threading as _threading  # noqa: E402
_PLANNED = _threading.local()      # value: (object, request) of the write the person was last asked about; new: (tool, request)
_write_gate.PLAN = _plan_before_asking


def _task_gate(client, name: str, object_type: str, transport: str, add_task: bool, group: str = ""):
    """After the yes: (refusal or None, transport to write to, task or None).

    The plan is read again, because the window may have stood open for minutes: another request
    than the one shown stops the write. Then the logon user's task is opened under the request
    when they have none there (the same SE09 "Add User" call as adt_add_transport_task) and read
    back from E070 before anything is written."""
    import foreign_task
    plan = _transport_plan(client, [name] + ([group] if group else []), object_type, transport)
    if plan.get("refusal"):
        return plan["refusal"], transport, None
    if not plan.get("request"):
        return None, transport, None
    seen = getattr(_PLANNED, "value", None)
    _PLANNED.value = None
    if seen and seen[0] == name.strip().upper() and seen[1] != plan["request"]:
        return {"ok": False, "success": False, "error": "transport_changed", "sent": False,
                "message": (f"{name.upper()} moved to {plan['request']} while the question was open. Nothing "
                            f"was written."),
                "fix": "repeat the call: the person is asked again, with the new request."}, transport, None
    if not plan["opens_task"]:
        return None, plan["request"], None
    h = {"request": plan["request"], "owner": plan["owner"], "object": name.strip().upper()}
    if plan["source"] == "named" and not add_task:
        return foreign_task.needs_task_answer(h), transport, None

    def read(sql):
        with _quiet():
            return (client.run_sql_query(sql, max_rows=100) or {}).get("data") or []
    res = foreign_task.ensure_task(read, lambda req, user: client.adt_client.add_transport_task(req, user),
                                   h["request"], (getattr(client.adt_client, "user", "") or ""), h["owner"])
    if not res.get("ok"):
        out = dict(res)
        out.update(ok=False, success=False, sent=False, needs_task=h)
        return out, transport, None
    return None, h["request"], {"request": h["request"], "owner": h["owner"], "task": res["task"],
                                "created": res["created"]}


@mcp.tool()
def adt_push(name: str, object_type: str, source_file: str, transport: str = "",
             ack_drop: str = "", format_source: bool = True,
             table_buffering: str = "auto", rule_exceptions: list | None = None,
             add_task: bool = False) -> dict:
    """Push (lock -> upload -> activate -> unlock) an object's source to SAP.

    `transport` is optional — resolution chain when omitted: the transport that already
    OWNS the object (ghost-checked) > the session-pinned transport (adt_set_transport) >
    REFUSE with the eligible-request list (error_type=NoTransportResolved). Never
    auto-creates, never guesses.

    Pre-push validators (v1.4.7) refuse before the bytes hit SAP: a class with
    `TYPE c LENGTH n` in a METHODS signature (opaque HTTP 400), and a DDIC table ALTER
    that DROPS/RETYPES a live field (data loss) — name the field(s) in `ack_drop`
    (comma-separated) to consciously permit a drop. Tier/binding guards also apply.

    Guardrails apply (Z/Y namespace, ADT_READONLY, tier). Returns push_object's structured
    result: {success, source_uploaded, activated, version_active, lock_released, corrnr,
    task, addobject_status, ghost_prevented, transport_redirect?, error, error_type, format?}.
    Reuses the persistent session, so a retry does not spawn a fresh lock/ghost.

    ABAP source (class, program, include, interface) is formatted before it is sent, as ATC's
    pretty-print check expects: SAP's pretty printer under the user's settings, identifiers
    lower-case, one blank line at most, ABAP Doc right above its declaration. The file is
    rewritten in place; `format` says what changed. Only layout and case outside literals
    change -- anything else and the source goes as written. format_source=false skips it.

    table_buffering (tables only): "auto" makes a table this session created with
    adt_create_ddic_shell and delivery class C or G "fully buffered" after its first push
    (ATC then does not report reading it whole); "none" leaves buffering off; "full" or
    "single" set that mode on any Z/Y table. `buffering` in the result says what was done.
    `sm30_note`: SM30 will not open the table as defined; fix it while it is empty if people maintain it.

    rule_exceptions: only after the developer said yes in the chat to breaking a kit coding
    rule the gate refused -- [{rule, line, reason, approved_by}], `line` as the refusal gave
    it, approved_by the developer's name. Recorded in docs/_Project/Rule-Exceptions/, never
    in the code; nothing else may go here.

    Which request: leave `transport` out for an object that already sits in an open request,
    yours or a colleague's -- the engine finds it, writes in your task there and opens one if
    you have none (SAP's refusal comes back with its own text). `error: ask_transport` means
    the object is in no request, or in several: ask the person once (`choices`), then pass
    transport=. `error: locked_in_request`: SAP holds the object in another request than the
    one named; say so. `error: needs_task`: the person named a colleague's request for an
    object that is in none -- repeat with add_task=True. Never pick a request yourself.
    """
    buf = None
    try:
        client = _get_client()
        fmt = _format_file(client, source_file, object_type, format_source)
        if getattr(client, "adt_client", None) is not None:
            client.adt_client.replaced_pending = None
        refusal, transport, task = _task_gate(client, name, object_type, transport, add_task)
        if refusal:
            return refusal
        with _quiet() as buf:
            result = client.push_object(object_name=name, object_type=object_type,
                                        transport=transport, source_file=source_file,
                                        ack_drop=ack_drop or None)
        result = dict(result) if isinstance(result, dict) else {"success": bool(result)}
        result["ok"] = bool(result.get("success"))
        result["log"] = buf.getvalue()[-4000:]
        if fmt:
            result["format"] = fmt
        if result.get("source_uploaded"):
            result.update(_replaced_pending(client, name))
        note = _sm30_note(name, object_type, source_file) if result["ok"] else ""
        if note:
            result["sm30_note"] = note
        mode = _buffering_wanted(name, object_type, source_file, table_buffering)
        if mode and result["ok"]:
            used = str(result.get("corrnr") or transport or "").strip()
            result["buffering"] = _set_buffering(client, name, mode, used)
            if result["buffering"]["ok"]:
                _NEW_TABLES.discard(name.strip().upper())
        if task:
            result["task_added"] = task
        return _with_hint(result)
    except Exception as exc:
        out = _err(exc)
        if buf is not None:  # v1.3.4: keep the log on the exception path too
            out["log"] = buf.getvalue()[-3000:]
        return out


@mcp.tool()
def adt_edit_source(name: str, object_type: str, old_string: str, new_string: str,
                    transport: str = "", replace_all: bool = False,
                    include: str = "", rule_exceptions: list | None = None,
                    include_pending: bool = False,
                    add_task: bool = False) -> dict:
    """Change part of an object's source: replace `old_string` with `new_string`, then
    check, push and activate — without sending the whole object.

    `old_string` must occur exactly once (or pass replace_all=true); copy it from
    adt_get_source, indentation included. 0 matches → `not_found`, more than one →
    `ambiguous` with the count: widen old_string until it is unique. The edited source is
    syntax-checked BEFORE anything is written (adt_syntax_check with the unsaved text); a
    syntax error comes back with nothing changed. The write is an ordinary adt_push (or,
    with `include`, adt_write_class_include + activate), so transport resolution, the
    ghost and drift guards and the namespace/tier rules all apply unchanged. When a version
    is saved but not activated, the edit is built on that one and `built_on_pending` says so.
    Somebody else's is refused (`pending_version`): ask the user, then include_pending=true.
    The same old_string with a corrected new_string replaces your edit whose activation failed.

    object_type: class / program / interface / include. include: "testclasses" |
    "implementations" | "definitions" | "macros" for a class's local include. Function
    modules: use adt_write_function_module. Ideas from ARC-1 (edit_method) and
    vibing-steampunk (EditSource), both MIT; the code is the kit's own.

    rule_exceptions: only after the developer said yes in the chat to breaking a kit coding
    rule the gate refused -- [{rule, line, reason, approved_by}], `line` as the refusal gave
    it, approved_by the developer's name. Recorded in docs/_Project/Rule-Exceptions/, never
    in the code; nothing else may go here.
    """
    import tempfile
    if not old_string:
        return {"ok": False, "error": "bad_arguments", "message": "old_string must not be empty"}
    if old_string == new_string:
        return {"ok": False, "error": "bad_arguments", "message": "old_string and new_string are equal"}
    if object_type.lower() in ("function", "func", "fm"):
        return {"ok": False, "error": "unsupported",
                "message": "Function modules: read with adt_get_source(function_group=...), "
                           "write the whole module with adt_write_function_module."}
    if include and object_type.lower() not in ("class", "clas"):
        return {"ok": False, "error": "bad_arguments", "message": "`include` applies to classes"}

    read = adt_get_source(name, object_type, include=include) if include else \
        adt_get_source(name, object_type)
    if not read.get("ok"):
        return read
    from object_types import get_source_url
    source = active = read.get("source") or ""
    saved, whose = None, ""
    if read.get("pending_inactive"):
        try:
            saved, whose, refusal = _pending_base(name, object_type, include_pending)
        except Exception as exc:  # noqa: BLE001 -- building on the active source would drop it
            return _err(exc)
        if refusal:
            return refusal
        source = saved
    again = saved is not None and _edit_already_saved(old_string, new_string, active, saved)
    # The usual repair of an edit whose activation failed is the same old_string with a better
    # new_string: it takes that edit's place. Built on top, both would be in the code.
    adt = _get_client().adt_client
    url = "" if include else get_source_url(name, object_type)
    puts = getattr(adt, "_last_put", {})
    last = getattr(adt, "failed_edits", {}).get(url) or {}
    redo = bool(saved is not None and not again and whose.startswith("your own earlier")
                and last.get("old") == old_string and last.get("put") == puts.get(url))
    if redo:
        source = last["base"]
    # Line endings as SAP gave them; the caller copies text from adt_get_source.
    count = source.count(old_string)
    if count == 0 and not again:
        return {"ok": False, "error": "not_found",
                "message": "old_string is not in the current source. "
                           + (_saved_version_hint(name, saved) if saved is not None else
                              "Re-read it with adt_get_source (grep= narrows it) and copy the exact "
                              "text, indentation included.")}
    if count > 1 and not replace_all and not again:
        return {"ok": False, "error": "ambiguous", "matches": count,
                "message": f"old_string occurs {count} times. Add surrounding lines until it "
                           f"is unique, or pass replace_all=true."}
    if (saved is not None and not again and not redo and not replace_all
            and active.count(old_string) == 1
            and _line_around(active, old_string) != _line_around(saved, old_string)):
        # An earlier edit is right there: this may be a second try at it, and would double it.
        return {"ok": False, "error": "pending_change_here", "sent": False,
                "message": "Nothing was written: the text around old_string is different in the saved "
                           "version. " + _saved_version_hint(name, saved) + " To change that place, put "
                           "the lines around it into old_string as that version has them."}
    edited = source if again else source.replace(old_string, new_string) if replace_all else \
        source.replace(old_string, new_string, 1)
    rules = _write_gate.exceptions_for_whole(new_string, edited, rule_exceptions)
    try:
        res = _push_edited(name, object_type, include, edited, transport, rules, add_task) if saved is None else \
            _push_edited_on_saved(name, object_type, edited, transport, rules, saved, whose, add_task)
    except ToolFailure as failed:   # a registered tool raises its failed answer; this one's wrapper does too
        res = json.loads(str(failed))
    put = getattr(adt, "_last_put", {}).get(url)
    if url and not again:
        kept = {k: v for k, v in getattr(adt, "failed_edits", {}).items() if k != url}
        if not res.get("ok") and put is not None and put != puts.get(url):   # saved, not activated
            kept[url] = {"old": old_string, "base": source, "put": put}
        elif not res.get("ok") and last:                                     # nothing was saved
            kept[url] = last
        adt.failed_edits = kept
    if redo:
        res["built_on_pending"] = ("This edit took the place of your earlier one with the same old_string, "
                                   "whose activation had failed.")
    res["replaced"] = 0 if again else count if replace_all else 1
    if again:
        res["already_saved"] = "That version already held this edit; it was not applied a second time."
    res["chars_sent_by_caller"] = len(old_string) + len(new_string)
    return res


def _push_edited(name: str, object_type: str, include: str, edited: str,
                 transport: str, rule_exceptions: list | None = None,
                 add_task: bool = False) -> dict:
    """Syntax-check an edited source (unsaved), then push it -- the one write path of
    adt_edit_source and adt_edit_method, so both keep every push guard."""
    import tempfile
    tmp = tempfile.NamedTemporaryFile("w", suffix=".abap", delete=False, encoding="utf-8")
    try:
        tmp.write(edited)
        tmp.close()
        if not include:
            check = adt_syntax_check(name, object_type, source_file=tmp.name)
            if check.get("ok") and check.get("valid") is False:
                return {"ok": False, "error": "syntax", "written": False,
                        "errors": check.get("errors", [])[:20],
                        "message": "The edited source does not compile; nothing was written."}
            res = adt_push(name, object_type, tmp.name, transport,
                           rule_exceptions=rule_exceptions or None, add_task=add_task)
            if res.get("source_uploaded") and "replaced_pending" not in res:
                res = {**res, **_replaced_pending(_get_client(), name, own_too=True)}
        else:
            res = adt_write_class_include(name, include, tmp.name, transport,
                                          rule_exceptions=rule_exceptions or None, add_task=add_task)
            if res.get("ok"):
                try:
                    act = adt_activate(name, "class")
                except ToolFailure as failed:   # a registered tool raises its failed answer
                    act = json.loads(str(failed))
                res["activated"] = bool(act.get("ok") and act.get("activated", True))
                if not res["activated"]:
                    res["ok"] = False
                    res["error"] = "activation_failed"
                    res["activation"] = act
                    res["message"] = (
                        f"The {include} include of {name.upper()} IS saved in SAP, inactive; only the "
                        "activation failed: " + str(act.get("message") or act.get("error") or "see activation")
                        + ". Do not send the same edit again: fix what the activation names, then "
                        "adt_activate the class.")
                else:
                    res["message"] = f"{include} include of {name.upper()} edited and the class activated"
        return dict(res)
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


@mcp.tool()
def adt_edit_method(name: str, method: str, body: str, object_type: str = "class",
                    kind: str = "method", class_name: str = "", include: str = "",
                    transport: str = "", rule_exceptions: list | None = None,
                    include_pending: bool = False,
                    add_task: bool = False) -> dict:
    """Replace one METHOD ... ENDMETHOD block (or FORM / MODULE) without sending the
    whole object.

    body: the new statements between `METHOD x.` and `ENDMETHOD.` -- or the whole block
    including those two lines, that one unit only. The rest of the source is untouched. kind: method
    (default), form (a report subroutine), module (a dynpro module). When local classes
    repeat a method name, class_name= picks the `CLASS <class_name> IMPLEMENTATION`;
    ambiguity is refused with the classes found. include= edits a class's local
    include (implementations, testclasses, ...). The new source is syntax-checked
    before anything is written, then pushed like adt_edit_source: every push guard
    applies. A version saved but not activated is what the edit is built on, and
    `built_on_pending` says so; somebody else's needs the user's yes (include_pending=true). Changing a method's SIGNATURE is a declaration change --
    use adt_edit_source on the METHODS line. Idea from ARC-1 (edit_method, MIT).

    rule_exceptions: only after the developer said yes in the chat to breaking a kit coding
    rule the gate refused -- [{rule, line, reason, approved_by}], `line` as the refusal gave
    it, approved_by the developer's name. Recorded in docs/_Project/Rule-Exceptions/, never
    in the code; nothing else may go here.
    """
    from source_slice import find_units, new_unit_block, replace_lines
    kind = (kind or "method").lower()
    if kind not in ("method", "form", "module"):
        return {"ok": False, "error": "bad_arguments", "message": "kind is method, form or module"}
    if not method or not (body or "").strip():
        return {"ok": False, "error": "bad_arguments", "message": "method and body are required"}
    read = adt_get_source(name, object_type, include=include) if include else \
        adt_get_source(name, object_type)
    if not read.get("ok"):
        return read
    source = read.get("source") or ""
    saved = None
    if read.get("pending_inactive"):
        try:
            saved, whose, refusal = _pending_base(name, object_type, include_pending)
        except Exception as exc:  # noqa: BLE001 -- building on the active source would drop it
            return _err(exc)
        if refusal:
            return refusal
        source = saved
    units = find_units(source, method, kind, class_name)
    if not units:
        hint = (" A RAP behaviour pool keeps its handlers in include='implementations'."
                if kind == "method" and not include else "")
        if saved is not None:
            hint += " " + _saved_version_hint(name, saved)
        return {"ok": False, "error": "not_found",
                "message": f"No {kind.upper()} {method} ... END{kind.upper()} block in "
                           f"{name.upper()}{' ' + include if include else ''}"
                           f"{' inside CLASS ' + class_name.upper() if class_name else ''}.{hint}"}
    if len(units) > 1:
        return {"ok": False, "error": "ambiguous",
                "classes": [u[2] or "(outside a class)" for u in units],
                "message": f"{kind.upper()} {method} occurs {len(units)} times; pass class_name="}
    start, end, owner = units[0]
    lines = source.splitlines()
    new, wrong = new_unit_block(lines, start, end, body, method, kind)
    if wrong:
        return {"ok": False, "error": "bad_arguments", "message": f"Nothing was written: {wrong}."}
    old_block = "\n".join(lines[start:end + 1])
    # Saved but not active yet: the same edit again is how its activation is retried.
    if new.strip() == old_block.strip() and saved is None:
        return {"ok": True, "unchanged": True, "message": "The block already has this content."}
    edited = replace_lines(source, start, end, new)
    rules = _write_gate.exceptions_for_whole(body, edited, rule_exceptions)
    res = _push_edited(name, object_type, include, edited, transport, rules, add_task) if saved is None else \
        _push_edited_on_saved(name, object_type, edited, transport, rules, saved, whose, add_task)
    res.update({"block": f"{kind.upper()} {method.upper()}", "class": owner or None,
                "lines_before": end - start + 1, "lines_after": new.count("\n") + 1})
    return res


_DDIC_PROBE = {
    "domain": ("ddic/domains", "application/vnd.sap.adt.domains.v2+xml"),
    "dataelement": ("ddic/dataelements", "application/vnd.sap.adt.dataelements.v2+xml"),
    # NOTE the SINGULAR media type against the PLURAL path. Getting it wrong
    # answers 406, the probe reads that as "absent", and the create then fails
    # with "already exists" on an object the probe had just failed to see.
    "tabletype": ("ddic/tabletypes", "application/vnd.sap.adt.tabletype.v1+xml"),
    # A CDS view that already exists answers the create POST with a bare 400 --
    # no AlreadyExists marker, and the library only special-cases 405 -- so the
    # create reads as a hard failure on a view sitting right there. Probing first
    # is what makes create-or-update idempotent.
    "cds": ("ddic/ddl/sources", "application/vnd.sap.adt.ddlSource+xml"),
}


def _ddic_exists(client, kind: str, name: str) -> bool:
    """Is this DDIC object already on the system?

    Asked BEFORE creating, because these endpoints answer a bare 400 for an
    object that already exists -- no "AlreadyExists" marker, no distinguishable
    status -- and the engine's retry wrapper then reports a connection error for
    something sitting right there. Re-running a partially completed transfer has
    to be cheap and quiet, not a wall of false failures.

    Accept must be the endpoint's own media type; the default answers 406, which
    reads exactly like "missing".
    """
    from object_types import adt_name
    path, ct = _DDIC_PROBE[kind]
    adt = client.adt_client
    try:
        r = adt.session.get(f"{adt.url}/sap/bc/adt/{path}/{adt_name(name)}",
                            headers=adt._get_headers(ct, ct),
                            timeout=adt.timeout_short)
        return r.status_code == 200
    except Exception:
        return False


def _normalised_fixed_values(values) -> list | None:
    """Accept either spelling of a domain's value range and return the library's.

    `sap_adt_lib.create_domain` wants [{'value','text'}]. But a domain READ back
    off SAP comes as [{'low','high','description'}], which is the shape you have
    in hand whenever you are reproducing an existing domain -- the main reason to
    pass these at all. Taking only one spelling would mean every round trip needs
    a manual rename, so both are accepted and `high` is dropped (the library emits
    `<doma:high/>`; single values are the only range this path builds).

    `text` falls back to the value itself rather than to empty, because a fixed
    value with no text shows as a bare code in F4.
    """
    if not values:
        return None
    out = []
    for item in values:
        if not isinstance(item, dict):
            continue
        value = str(item.get("value", item.get("low", ""))).strip()
        if not value:
            continue
        text = item.get("text", item.get("description", "")) or value
        out.append({"value": value, "text": str(text)})
    return out or None


def _ddic_typed(_fn, _label, _kind, **kw) -> dict:
    """Shared shell for the parameter-built DDIC creators.

    The leading parameters are underscored so they cannot collide with the
    creator's own keyword arguments -- `name` appears in both, and a plain
    positional `name` here shadowed it into "got multiple values for argument".
    """
    verdict, refusal = _naming_gate(_label, _kind)
    if refusal:
        return refusal
    buf = None
    try:
        with _quiet() as buf:
            done = _fn(**kw)
        log = buf.getvalue()
        if done:
            return _with_naming({"ok": True, "name": _label.upper(), "type": _kind,
                                 "existed": "already exist" in log.lower(),
                                 "log": log[-500:]}, verdict)
        return _create_failure(log)
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_domain(name: str, package: str, description: str, datatype: str,
                      length: int, decimals: int = 0, lowercase: bool = False,
                      output_length: int = 0, transport: str = "",
                      fixed_values: list | None = None,
                      add_task: bool = False) -> dict:
    """Create a domain (DOMA) from its type parameters.

    adt_create cannot: the generic path answers "Unsupported object type: DOMA/DD".
    A domain is not source-bearing -- the object IS its metadata -- so it is built
    from parameters. When reproducing an existing domain, read datatype/length/
    decimals AND output_length off the source object rather than inventing them.

    output_length is the SCREEN width, not the input length: INT4 is 11, QUAN(15)
    is 19. Leave it 0 to derive it from the type; pass the source object's value
    when copying one, because a domain whose owner widened it by hand will
    otherwise come back narrower and truncate in ALV.

    `fixed_values`: [{"value": "A", "text": "Aktif"}, ...] -- the domain's value
    range, in the login language. A status domain without them has no input check,
    no F4 help and no value texts, so a field built on it is incomplete rather
    than merely plain. `text` defaults to `value` when omitted. Reproducing an
    existing domain: copy its values rather than inventing them, and remember that
    a value range narrowed by hand will silently widen if you leave this empty.
    """
    client = _get_client()
    if _ddic_exists(client, "domain", name):
        return {"ok": True, "name": name.upper(), "type": "domain", "existed": True,
                "message": "domain already exists - left as it is"}
    return _ddic_typed(client.create_domain, name, "domain",
                       name=name, datatype=datatype, length=int(length),
                       description=description, package=package,
                       transport=transport or None, decimals=int(decimals),
                       lowercase=bool(lowercase),
                       fixed_values=_normalised_fixed_values(fixed_values),
                       output_length=int(output_length) or None)


@mcp.tool()
def adt_create_data_element(name: str, package: str, description: str,
                            domain_name: str, short_label: str = "",
                            medium_label: str = "", long_label: str = "",
                            heading_label: str = "", transport: str = "",
                            add_task: bool = False) -> dict:
    """Create a data element (DTEL) on top of a domain.

    adt_create cannot (DTEL/DE is unsupported there). `domain_name` must be the
    domain's name ON THIS system -- a data element pointing at the source
    system's domain either fails to activate or, worse, binds to a same-named
    domain that means something else. SAP standard domains (STRING, CHAR10, …)
    stay as they are.

    The four labels are what users see in every screen and ALV heading; a data
    element created without them looks fine to a developer and empty to everyone.
    """
    client = _get_client()
    # An existing data element still needs its CONTENT written: the shell may be
    # left over from a create whose second step never ran, and that object cannot
    # activate. Skip the create, run the fill.
    if _ddic_exists(client, "dataelement", name):
        buf = None
        try:
            with _quiet() as buf:
                plan = client.resolve_write_transport([(name, "dataelement")], transport or None)
                if plan.get("refusal"):
                    return plan["refusal"]
                filled = client.set_data_element_content(
                    name, domain_name=domain_name, description=description,
                    short_label=short_label, medium_label=medium_label,
                    long_label=long_label, heading_label=heading_label,
                    transport=plan["transport"])
            if filled.get("ok"):
                return {"ok": True, "name": name.upper(), "type": "dataelement",
                        "existed": True, "transport": plan["transport"],
                        "message": "content rewritten on the "
                        "existing object (domain %s)" % filled.get("domain")}
            return {"ok": False, "error": "content_write_failed",
                    "message": str(filled.get("message"))[:900]}
        except Exception as exc:
            out = _err(exc)
            if buf is not None:
                out["log"] = buf.getvalue()[-2000:]
            return out
    return _ddic_typed(client.create_dataelement, name, "dataelement",
                       name=name, domain_name=domain_name, description=description,
                       package=package, transport=transport or None,
                       short_label=short_label or None, medium_label=medium_label or None,
                       long_label=long_label or None, heading_label=heading_label or None)


@mcp.tool()
def adt_create_cds_view(name: str, package: str, description: str,
                        source: str = "", source_file: str = "",
                        transport: str = "",
                        add_task: bool = False) -> dict:
    """Create a CDS view (DDLS) from its DDL source; a table function too.

    adt_create cannot: the generic path answers "Unsupported object type: DDLS/DF".
    This is the CREATE; to change a view that already exists use adt_push with
    object_type="cds", which carries the same source through the lock/activate
    path and its guards.

    Pass the DDL either inline as `source` or as a path in `source_file`
    (resolved like adt_push's, against the working directory). Exactly one.

    On SAP_BASIS 816 and later prefer `define view entity` — it needs no
    @AbapCatalog.sqlViewName and no separate SQL view name to collide with
    anything. The older `define view` form still works and still requires it.

    TWO steps, because ADT needs both: the create POST makes the shell only --
    it accepts a `<ddl:sourceMainArtifact>` in the body and silently drops it, so
    a create alone leaves a view whose source reads back as "" and whose
    activation fails with "The DDIC source code does not contain..." -- and the
    DDL then goes up the normal lock/PUT/activate path, guards included.

    Activation is attempted at the end. A view over INACTIVE dependencies cannot
    generate, so activate the DDIC objects underneath first; `activated: false`
    with the activation log is reported honestly rather than called a success.
    """
    import tempfile
    buf = None
    tmp = None
    try:
        if bool(source) == bool(source_file):
            return {"ok": False, "error": "bad_arguments",
                    "message": "pass exactly one of source / source_file"}
        if source_file:
            ddl_path = Path(source_file).resolve()
            ddl = ddl_path.read_text(encoding="utf-8")
        else:
            ddl = source
            fd, tmp = tempfile.mkstemp(suffix=".ddls.asddls", text=True)
            os.close(fd)
            ddl_path = Path(tmp)
            ddl_path.write_text(ddl, encoding="utf-8")

        client = _get_client()
        existed = _ddic_exists(client, "cds", name)
        log = ""
        if not existed:
            with _quiet() as buf:
                made = client.create_cds_view(name=name, cds_source=ddl,
                                              description=description, package=package,
                                              transport=transport or None)
            log = buf.getvalue()
            if not made:
                return _create_failure(log)

        with _quiet() as buf:
            res = client.push_object(object_name=name, object_type="cds",
                                     transport=transport or None,
                                     source_file=str(ddl_path))
        res = dict(res) if isinstance(res, dict) else {"success": bool(res)}
        res["ok"] = bool(res.get("success"))
        res["name"] = name.upper()
        res["type"] = "cds"
        res["shell_created"] = not existed
        res["existed"] = existed
        res["log"] = (log + buf.getvalue())[-2500:]
        return _with_hint(res)
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _create_cds_companion(kind: str, fn, name: str, package: str, description: str,
                          source: str, source_file: str, transport: str) -> dict:
    """Shared shell for the CDS companion objects (DDLX, DCLS).

    Both are source-bearing and both are created by the library the correct way
    already -- shell POST, then the source PUT to /source/main. What they lacked
    was an MCP tool and, until this repair, an honest verdict: the library used to
    swallow an upload failure and return success regardless, which produced an
    empty object reported as created.
    """
    buf = None
    try:
        if bool(source) == bool(source_file):
            return {"ok": False, "error": "bad_arguments",
                    "message": "pass exactly one of source / source_file"}
        text = source or Path(source_file).read_text(encoding="utf-8")
        # A DDLX must carry the SAME name as the view it annotates (§4.2 #4), and
        # the source is the only place that says which view that is -- so the
        # verdict is computed after the text is in hand, not from the arguments.
        extends = ""
        if kind == "ddlx":
            try:
                import naming
                extends = naming.extended_view(text) or ""
            except Exception:
                extends = ""
        verdict, refusal = _naming_gate(name, kind, extends=extends)
        if refusal:
            return refusal
        _get_client()
        with _quiet() as buf:
            res = fn(name=name, source=text, description=description,
                     package=package, transport=transport or None)
        log = buf.getvalue()
        out = dict(res) if isinstance(res, dict) else {"success": bool(res)}
        out["ok"] = bool(out.get("success"))
        out["name"] = name.upper()
        out["type"] = kind
        out["log"] = log[-800:]
        if not out["ok"] and not out.get("error"):
            out["error"] = "create_failed"
        return _with_hint(_with_naming(out, verdict))
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_metadata_extension(name: str, package: str, description: str,
                                  source: str = "", source_file: str = "",
                                  transport: str = "",
                                  add_task: bool = False) -> dict:
    """Create a CDS metadata extension (DDLX) from its source.

    adt_create cannot: the generic path answers "Unsupported object type: DDLX/EX".
    A DDLX annotates a view it does not own, so the view it extends must exist and
    carry `@Metadata.allowExtensions: true` -- without that the extension writes
    fine and fails at activation, naming the annotation.

    Pass the source inline as `source` or as a path in `source_file`. Exactly one.
    Not activated here: call adt_activate(object_type="ddlx").
    """
    return _create_cds_companion("ddlx", _get_client().create_metadata_extension,
                                 name, package, description, source, source_file,
                                 transport)


@mcp.tool()
def adt_create_service_definition(name: str, package: str, description: str,
                                  source: str = "", source_file: str = "",
                                  transport: str = "",
                                  add_task: bool = False) -> dict:
    """Create a service definition (SRVD) from its source.

    adt_create cannot: the generic path answers "Unsupported object type: SRVD/SRV".
    The exposed CDS entities must already exist and be active, or activation fails
    naming them. Source looks like
    `@EndUserText.label: '...' define service Z_X { expose ZC_Y as Alias; }`.

    Pass the source inline as `source` or as a path in `source_file`. Exactly one.
    Not activated here: call adt_activate(object_type="srvd"), then
    adt_create_service_binding and adt_publish_service_binding.
    """
    from guardrails import (require_writable, require_customer_namespace,
                             require_transport, GuardrailViolation)
    try:
        require_writable(what="create service definition")
        require_customer_namespace(name, what="service definition")
        if not (transport or "").strip():
            with _quiet():
                local = _get_client().package_takes_no_request(package)
            if not local:
                require_transport(transport, what="service definition creation")
    except GuardrailViolation as gv:
        return {"ok": False, "error": "guardrail_violation", "message": str(gv)}
    return _create_cds_companion("srvd", _get_client().create_service_definition,
                                 name, package, description, source, source_file,
                                 transport)


@mcp.tool()
def adt_write_class_include(name: str, include: str, source_file: str,
                            transport: str, format_source: bool = True,
                            rule_exceptions: list | None = None,
                            add_task: bool = False) -> dict:
    """Write a class's local include: ABAP Unit tests, local types, or a RAP
    behaviour pool's handler classes. Creates the include if the class has none yet.

    include: "testclasses" (ABAP Unit), "implementations" (local classes; for a
             ZBP_* behaviour pool this is the whole handler), "definitions"
             (local types), "macros".
    `source_file` is the complete text of that include. The class must exist
    (adt_push or adt_create first). `transport` is required.

    The class is left inactive on purpose: run adt_syntax_check, then adt_activate
    (object_type="class"), then adt_unit_test for tests. Read an include back with
    adt_get_source(include=...). This is what `behavior_implementation: false` in
    adt_capabilities used to mean you could not do.

    The text is formatted before it is sent, as adt_push formats (format_source=false skips).

    rule_exceptions: only after the developer said yes in the chat to breaking a kit coding
    rule the gate refused -- [{rule, line, reason, approved_by}], `line` as the refusal gave
    it, approved_by the developer's name. Recorded in docs/_Project/Rule-Exceptions/, never
    in the code; nothing else may go here.

    `add_task`: as adt_push -- only after `needs_task`.
    """
    buf = None
    try:
        from guardrails import (require_writable, require_customer_namespace,
                                 require_transport, GuardrailViolation)
        try:
            require_writable(what="write class include")
            require_customer_namespace(name, what="class")
        except GuardrailViolation as gv:
            return {"ok": False, "error": "guardrail_violation", "message": str(gv)}
        client = _get_client()
        refusal, transport, task = _task_gate(client, name, "class", transport, add_task)
        if refusal:
            return refusal
        # A class in $TMP HAS no transport. Asking for one made test classes impossible
        # on a local class (NS4, 2026-11-16: the unit-test skill's first run stopped
        # here), while adt_push on the same class went through. Looked up in TADIR, not
        # inferred from the empty argument, so a forgotten transport on a real class is
        # still refused -- the same rule as delete and push.
        if not (transport or "").strip():
            with _quiet():
                local = client._is_local_object(name, "class")
            if not local:
                try:
                    require_transport(transport, what="class include write")
                except GuardrailViolation as gv:
                    return {"ok": False, "error": "guardrail_violation", "message": str(gv)}
        fmt = _format_file(client, source_file, "class", format_source)
        text = Path(source_file).read_text(encoding="utf-8")
        with _quiet() as buf:
            res = client.write_class_include(name, include, text, transport)
        out = dict(res) if isinstance(res, dict) else {"success": bool(res)}
        out["ok"] = bool(out.get("success"))
        if task:
            out["task_added"] = task
        out["log"] = buf.getvalue()[-800:]
        if fmt:
            out["format"] = fmt
        return _with_hint(out)
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_access_control(name: str, package: str, description: str,
                              source: str = "", source_file: str = "",
                              transport: str = "",
                              add_task: bool = False) -> dict:
    """Create a CDS access control (DCLS) from its DCL source.

    adt_create cannot: the generic path answers "Unsupported object type: DCLS/DL".
    The DCL's name must match the view it protects for SAP to bind them, and the
    view has to exist first.

    Pass the source inline as `source` or as a path in `source_file`. Exactly one.
    Not activated here: call adt_activate(object_type="dcls").
    """
    return _create_cds_companion("dcls", _get_client().create_access_control,
                                 name, package, description, source, source_file,
                                 transport)


@mcp.tool()
def adt_create_behavior_definition(name: str, root_entity: str, package: str,
                                   description: str = "", source: str = "",
                                   source_file: str = "", transport: str = "",
                                   activate: bool = False,
                                   add_task: bool = False) -> dict:
    """Create a behaviour definition (BDEF) over a root entity.

    adt_create cannot reach this type. `root_entity` must be a **root** view
    entity (`define root view entity`) that is already ACTIVE -- a BDEF over a
    plain view entity, or over one still inactive, writes fine and then fails to
    activate.

    Pass the BDEF body as `source` or `source_file` -- exactly one, and one is
    required. There is no generated starter body: the shell now comes from the
    engine's shared source-object path, which knows this type's endpoint, media
    type and root element, and the old generator's bespoke XML was wrong in four
    separate ways.

    `root_entity` is checked against `define behavior for ...` in the source
    rather than sent to SAP. A mismatch between the two otherwise surfaces at
    activation as something much harder to read.

    `activate` defaults to False. Activation is reported honestly when asked for
    -- `activated` and `activation_error` -- and a failure to activate is NOT
    treated as a failure to create, because the usual cause is a dependency that
    is not active yet.

    There is deliberately no companion tool for behaviour IMPLEMENTATIONS: on
    this system no such endpoint exists (`/sap/bc/adt/bo/behaviorimplementations`
    and `/sap/bc/adt/behaviorimplementations` both 404, and ADT discovery declares
    no collection). In RAP the implementation is an ordinary ABAP class -- create
    it with adt_create/adt_push like any other class.
    """
    buf = None
    try:
        if bool(source) == bool(source_file):
            return {"ok": False, "error": "bad_arguments",
                    "message": "pass exactly one of source / source_file"}
        body = source or Path(source_file).read_text(encoding="utf-8")
        verdict, refusal = _naming_gate(name, "behaviordefinition",
                                        root_entity=root_entity)
        if refusal:
            return refusal
        client = _get_client()
        with _quiet() as buf:
            res = client.create_behavior_definition(
                name=name, root_entity=root_entity, package=package, source=body,
                description=description or name, transport=transport or "",
                activate=bool(activate))
        out = dict(res) if isinstance(res, dict) else {"success": bool(res)}
        out["ok"] = bool(out.get("success"))
        out["name"] = name.upper()
        out["type"] = "bdef"
        out["root_entity"] = root_entity.upper()
        out["log"] = buf.getvalue()[-900:]
        if not out["ok"] and not out.get("error"):
            out["error"] = "create_failed"
        return _with_hint(_with_naming(out, verdict))
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_lock_object(name: str, primary_table: str, package: str,
                           description: str, lock_fields: list | None = None,
                           lock_mode: str = "E", transport: str = "",
                           allow_rfc: bool = False,
                           add_task: bool = False) -> dict:
    """Create a lock object (ENQU) over a table.

    adt_create cannot reach this type at all. SAP requires customer lock objects
    to be named `EZ*` or `EY*` -- the E prefix is part of the object type, not a
    namespace violation -- so the Z/Y guard has to let those through.

    `lock_fields` are the table's key fields to lock on (required). SAP itself
    makes every key field a parameter (every field of a key-less structure);
    the tool then unticks the ones not asked for and reads the result back.
    `lock_parameters` is what ENQUEUE_ really takes; `warning` says when that is
    not what was asked (a field that is not a key, a change SAP refused).
    `lock_mode`: E exclusive (default), S shared, X exclusive-not-cumulative.
    """
    buf = None
    try:
        client = _get_client()
        fields = [str(f).upper() for f in (lock_fields or [])]
        if not fields:
            return {"ok": False, "error": "bad_arguments",
                    "message": "lock_fields is required - name the key fields to lock on"}
        with _quiet() as buf:
            done = client.create_lock_object(
                name=name, primary_table=primary_table, description=description,
                package=package, lock_fields=fields, transport=transport or None,
                lock_mode=lock_mode, allow_rfc=bool(allow_rfc))
        log = buf.getvalue()
        if done:
            report = getattr(client, "last_lock_parameters", None) or {}
            out = {"ok": True, "name": name.upper(), "type": "lockobject",
                   "primary_table": primary_table.upper(), "lock_fields": fields,
                   "lock_parameters": report.get("parameters", fields),
                   "log": log[-500:]}
            if report.get("warning"):
                out["warning"] = report["warning"]
            return out
        return _create_failure(log)
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_type_group(name: str, package: str, description: str,
                          types_and_constants: str = "", source_file: str = "",
                          transport: str = "",
                          add_task: bool = False) -> dict:
    """Create a type group (TYPE) from its TYPES/CONSTANTS body.

    adt_create cannot reach this type. Legacy: a type group is consumed with
    `TYPE-POOLS`, and on any system where a class or interface would do, one of
    those is the better home. Kept because older code still declares them.

    Pass the body inline as `types_and_constants` or as a path in `source_file`.
    Exactly one. The `TYPE-POOL <name>.` header line is supplied by SAP; give the
    declarations only.

    **The name is capped at 5 characters.** A type pool's name prefixes every type
    it declares, and SAP enforces the cap by SILENTLY TRUNCATING: asking for
    `ZCM901T` produced an object called `ZCM90`, after which the source push 404s
    against the name you asked for and leaves a nameless-looking husk behind.
    Refused here instead.
    """
    buf = None
    try:
        if bool(types_and_constants) == bool(source_file):
            return {"ok": False, "error": "bad_arguments",
                    "message": "pass exactly one of types_and_constants / source_file"}
        if len(name) > 5:
            return {"ok": False, "error": "name_too_long",
                    "message": ("type group names are capped at 5 characters; SAP would "
                                "silently truncate %r to %r and the source push would then "
                                "404 against the name you asked for"
                                % (name.upper(), name.upper()[:5]))}
        body = types_and_constants or Path(source_file).read_text(encoding="utf-8")
        client = _get_client()
        with _quiet() as buf:
            done = client.create_type_group(
                name=name, types_and_constants=body, description=description,
                package=package, transport=transport or None)
        log = buf.getvalue()
        if done:
            existed = "the source given here was NOT sent" in log
            return {"ok": True, "name": name.upper(), "type": "typegroup", "existed": existed,
                    **({"message": "the type group already existed and its source was NOT sent - "
                                   "write it with adt_push (object_type \"typegroup\")"}
                       if existed else {}), "log": log[-500:]}
        return _create_failure(log)
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_table_type(name: str, package: str, description: str, row_type: str,
                          access_type: str = "standard", key_kind: str = "nonUnique",
                          transport: str = "", key_definition: str = "standard",
                          key_components: list[str] | None = None,
                          add_task: bool = False) -> dict:
    """Create a table type (TTYP) over a row type.

    adt_create cannot (TTYP/DA is unsupported there). `row_type` is a data
    element, structure or built-in type name on THIS system. access_type:
    standard | sorted | hashed | index. key_kind: unique | nonUnique | notSpecified.
    key_definition: standard | rowType | keyComponents; key_components lists the
    key fields in order (giving them implies keyComponents). An existing type
    is rewritten with the same values.
    """
    client = _get_client()
    if not _ddic_exists(client, "tabletype", name):
        # create_table_type writes the row type itself since 2026-10-19: the create POST
        # keeps none of it (the object comes back CHAR(1) with an empty typeName), so
        # the client method now runs set_table_type_content as its second step and
        # fails when that fails. Running it again here would be a second, redundant
        # write with its own lock.
        res = _ddic_typed(client.create_table_type, name, "tabletype",
                          name=name, row_type=row_type, description=description,
                          package=package, transport=transport or None,
                          access_type=access_type, key_kind=key_kind,
                          key_definition=key_definition, key_components=key_components)
        if res.get("ok"):
            res["message"] = "created, row type written (%s)" % row_type.upper()
        return res
    # The object is already there -- a shell an earlier run left CHAR(1), or a plain
    # re-run: rewrite its content rather than report a duplicate.
    buf = None
    try:
        with _quiet() as buf:
            plan = client.resolve_write_transport([(name, "tabletype")], transport or None)
            if plan.get("refusal"):
                return plan["refusal"]
            filled = client.set_table_type_content(
                name, row_type=row_type, description=description,
                access_type=access_type,
                key_kind=key_kind, transport=plan["transport"],
                key_definition=key_definition, key_components=key_components)
        if filled.get("ok"):
            return {"ok": True, "name": name.upper(), "type": "tabletype",
                    "existed": True, "transport": plan["transport"],
                    "message": "row type written (%s)" % filled.get("row_type")}
        return {"ok": False, "error": "row_type_not_written",
                "message": str(filled.get("message"))[:900]}
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_function_group(name: str, package: str, description: str,
                              transport: str = "",
                              add_task: bool = False) -> dict:
    """Create a function group (FUGR).

    adt_create cannot: the generic path answers "Unsupported object type: FUGR/F".
    A function group is a container -- create it before its function modules and
    before any user-managed include that lives under it.
    """
    buf = None
    try:
        client = _get_client()
        with _quiet() as buf:
            done = client.create_function_group(
                name=name, description=description, package=package,
                transport=transport or None)
        log = buf.getvalue()
        existed = "already exist" in log.lower()
        if done or existed:
            return {"ok": True, "name": name.upper(), "type": "functiongroup",
                    "existed": existed, "log": log[-500:]}
        return _create_failure(log)
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_write_function_module(name: str, function_group: str, source_file: str,
                              description: str = "", transport: str = "",
                              format_source: bool = True, processing_type: str = "",
                              update_task_kind: str = "",
                              rule_exceptions: list | None = None,
                              add_task: bool = False) -> dict:
    """Create a function module in its group and push its full source.

    The signature is written INLINE in the source (IMPORTING/EXPORTING as ABAP
    statements after the FUNCTION line), not as an SE37 `*"` comment block -- so
    the whole module, interface included, arrives as text.

    A function module is addressed under its group, never on its own. Create the
    group first.

    `processing_type` ("normal", "rfc", "update"; empty leaves it) sets what SE37 calls
    the processing type, before the source is pushed; `update_task_kind` goes with
    "update" (startImmediate, startDelayed, ...; default startImmediate). Without it a
    remote or update module lands as a normal one, and CALL FUNCTION ... DESTINATION /
    IN UPDATE TASK fail at run time. Never write the group's generated Vnn include
    for an update module: SAP makes it (EU522 "forbidden by SAP*").

    `transport` is chosen as adt_push chooses it, before anything is sent: a group in a
    package that records no changes takes none; else explicit > the request that already
    holds the module or its group > the session pin (adt_set_transport) > refuse.

    The source is formatted before it is sent, as adt_push formats (format_source=false skips).
    Refused with SourceDriftDetected when the module changed on SAP since adt_get_source read it.

    rule_exceptions: only after the developer said yes in the chat to breaking a kit coding
    rule the gate refused -- [{rule, line, reason, approved_by}], `line` as the refusal gave
    it, approved_by the developer's name. Recorded in docs/_Project/Rule-Exceptions/, never
    in the code; nothing else may go here.
    `add_task`: as adt_push -- only after `needs_task`.
    """
    buf = None
    try:
        from object_types import get_source_url
        client = _get_client()
        src_url = get_source_url(name, "function", function_group)   # adt_get_source's own key
        with _quiet():
            drifted = client.source_drifted(src_url)
        if drifted:
            return {"ok": False, "error": "source_drift", "error_type": "SourceDriftDetected", "sent": False,
                    "message": f"Nothing was written: the active source of {name.upper()} changed since you "
                               "read it in this session (somebody edited it, or a saved version was activated), "
                               "and this write would replace that. Read it again with adt_get_source, put your change "
                               "into the new text, then write."}
        fmt = _format_file(client, source_file, "function", format_source)
        refusal, transport, task = _task_gate(client, name, "function", transport, add_task, function_group)
        if refusal:
            return refusal
        src = Path(source_file).read_text(encoding="utf-8")
        with _quiet() as buf:
            plan = client.resolve_write_transport(
                [(function_group, "functiongroup")], transport or None,
                owners=[(name, "function"), (function_group, "functiongroup")])
        if plan.get("refusal"):
            return plan["refusal"]
        with _quiet() as buf:
            client.create_function_module(
                name=name, function_group=function_group,
                description=description or name, transport=plan["transport"],
                local=plan["local"])
            if processing_type.strip():
                client.adt_client.set_function_module_processing(
                    name, function_group, processing_type, update_task_kind or None,
                    transport=plan["transport"])
            res = client.set_function_module_source(
                name=name, function_group=function_group, source_code=src,
                transport=plan["transport"])
        log = buf.getvalue()
        good = res.get("success") if isinstance(res, dict) else bool(res)
        if good or (isinstance(res, dict) and "activation" in res):     # the source was written
            with _quiet():
                client.rebase_source(src_url)
        if good:
            out = {"ok": True, "name": name.upper(), "group": function_group.upper(),
                   "transport": plan["transport"], "message": "created and source pushed",
                   "log": log[-500:]}
            if fmt:
                out["format"] = fmt
            return out
        return {"ok": False, "error": "fm_write_failed",
                "message": (str(res)[:400] + " | " + log[-600:])}
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_write_function_group_include(name: str, function_group: str, source_file: str,
                                     description: str = "", transport: str = "",
                                     format_source: bool = True,
                                     rule_exceptions: list | None = None) -> dict:
    """Write an include of a function group (L<FG>TOP, L<FG>F01, ...), creating it if missing.

    The group's TOP comes with the group and only needs its source; any other
    include is created first. Its global data and forms are what the group's
    function modules need: a module written without them stops on "GV_X is
    unknown" (DAD -> NR4, 2026-12-15). Do NOT write a module's own include
    (L<FG>U01) here -- that is adt_write_function_module. Transport is chosen
    as for adt_write_function_module. Activate the group with its includes and
    modules in one adt_activate(objects=[...]).

    rule_exceptions: only after the developer said yes in the chat to breaking a kit coding
    rule the gate refused -- [{rule, line, reason, approved_by}], `line` as the refusal gave
    it, approved_by the developer's name. Recorded in docs/_Project/Rule-Exceptions/, never
    in the code; nothing else may go here.
    """
    buf = None
    try:
        client = _get_client()
        upper = name.upper()
        group = function_group.upper()
        # A namespace stands before the L: group /ACME/EHO has /ACME/LEHOTOP.
        ns, _, bare = group.rpartition("/")
        stem = (ns + "/" if ns else "") + "L" + bare
        if not upper.startswith(stem) or upper[len(stem):][:1] == "U":
            return {"ok": False, "error": "not_a_group_include",
                    "message": "%s is not an include of %s, or it is a module include "
                               "(L<FG>Unn): those are written with adt_write_function_module"
                               % (upper, group)}
        fmt = _format_file(client, source_file, "include", format_source)
        src = Path(source_file).read_text(encoding="utf-8")
        with _quiet() as buf:
            plan = client.resolve_write_transport(
                [(function_group, "functiongroup")], transport or None,
                owners=[(function_group, "functiongroup")])
        if plan.get("refusal"):
            return plan["refusal"]
        with _quiet() as buf:
            made = client.adt_client.create_function_group_include(
                upper, group, description or upper, transport=plan["transport"])
            client.adt_client.set_function_group_include_source(
                upper, group, src, transport=plan["transport"])
        out = {"ok": True, "name": upper, "group": group, "transport": plan["transport"],
               "created": bool(made.get("created")),
               "message": ("created and source pushed" if made.get("created")
                           else "source pushed"), "log": buf.getvalue()[-500:]}
        if fmt:
            out["format"] = fmt
        return out
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_service_binding(name: str, package: str, description: str,
                               service_definition: str, binding_version: str = "V4",
                               binding_category: str = "0", contract: str = "",
                               transport: str = "",
                               add_task: bool = False) -> dict:
    """Create a service binding (SRVB) for an existing service definition.

    Pass version/category/(contract) as READ FROM THE SOURCE OBJECT, not a
    binding-kind label: object names do not reliably indicate V2 vs V4, and
    `contract` varies by SYSTEM rather than by kind. `service_definition` must be
    the name on THIS system.

    Creating is not delivering -- follow with adt_publish_service_binding.
    """
    buf = None
    try:
        client = _get_client()
        with _quiet() as buf:
            done = client.create_service_binding(
                name=name, description=description, package=package,
                service_definition=service_definition,
                binding_version=binding_version, binding_category=binding_category,
                contract=contract or None, transport=transport or None)
        log = buf.getvalue()
        if done:
            return {"ok": True, "name": name.upper(),
                    "existed": "already exists" in log.lower(),
                    "message": "binding created - publish it next", "log": log[-600:]}
        return {**_create_failure(log), "error": "create_binding_failed"}
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_service_binding_status(name: str) -> dict:
    """Is this service binding actually serving? READ ONLY.

    Returns `published` (the OData service exists), `binding_created`, the
    version/category/contract triple and the service definition it binds.

    Use it to answer "is the service live?" without publishing anything, and to
    read a binding's real kind -- object names do not reliably indicate V2 vs V4.
    An activated but unpublished binding looks complete everywhere else.
    """
    try:
        client = _get_client()
        with _quiet():
            return client.get_service_binding_status(name)
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_odata(path: str, accept: str = "application/json", acknowledge_risk: bool = False,
              approval_text: str = "") -> dict:
    """GET one Gateway OData URL of this system. READ ONLY: GET is the only verb.

    path: relative, starting /sap/opu/odata/ (V2) or /sap/opu/odata4/ (V4), query options
    URL-encoded, e.g. /sap/opu/odata/sap/ZX_SRV/OrderSet?$top=2&$inlinecount=allpages.
    accept: application/json (default) or application/xml for $metadata.
    Returns {ok, http_ok, status, headers (content-type, sap-message, ...), body, truncated}.
    ok means SAP answered; a 4xx or 5xx is data (http_ok false, status), because an error
    answer is often the thing under test.

    An entity set answers with business data, so on a QA/PRD connection it needs
    acknowledge_risk=true and an affirmative approval_text, like a sensitive adt_sql read;
    $metadata is never gated.
    """
    try:
        from guardrails import get_active_tier, _AFFIRMATIVE
        meta = (path or "").split("?", 1)[0].rstrip("/").endswith("$metadata")
        if not meta and get_active_tier() != "DEV" and not (
                acknowledge_risk and str(approval_text or "").strip().lower() in _AFFIRMATIVE):
            return {"ok": False, "error": "GR_PII",
                    "message": "adt_odata refused: an entity set returns business data and this "
                               "is not a DEV system. To proceed pass acknowledge_risk=true AND "
                               "approval_text with an affirmative word ('approve'/'onay')."}
        client = _get_client()
        with _quiet():
            return client.odata_get(path, accept=accept)
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_unpublish_service_binding(name: str, odata_version: str = "V4") -> dict:
    """Withdraw a service binding's OData endpoint — the inverse of publish.

    **Delete a published binding and SAP refuses it**: `412 Service endpoint of
    Service Binding X is published`. Refuse the binding and the service definition
    will not go either (`404 Prerequisites … are not fulfilled`). So a whole RAP
    stack becomes undeletable until the endpoint is withdrawn, and until 2026-08-20
    this engine had no way to do that — it could build a service it could not take
    down (run 3, COMPARISON3 gap 2).

    Order for tearing a stack down: unpublish → delete binding → delete service
    definition → the CDS layer → the table.

    Result carries `verified_published`, read back off `srvb:published` on the
    object, because the call's own answer is a claim and that is the fact.
    """
    buf = None
    try:
        client = _get_client()
        with _quiet() as buf:
            res = client.unpublish_service_binding(name, odata_version=odata_version)
        out = {"ok": bool(res.get("unpublished")), "name": name.upper(),
               "severity": res.get("severity"), "short_text": res.get("short_text"),
               "long_text": res.get("long_text"),
               "verified_published": res.get("verified_published"),
               "log": buf.getvalue()[-400:]}
        if out["ok"] and out["verified_published"] is True:
            out.update(ok=False, error="still_published", message=(
                f"SAP reported no error, but {name.upper()} still reads as published (asked "
                "twice). Check with adt_service_binding_status before deleting it."))
        return out
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_publish_service_binding(name: str, odata_version: str = "V4") -> dict:
    """Publish a service binding's local OData endpoint, and verify it took.

    Activation is NOT delivery: an activated but unpublished binding looks
    complete in every object list while the OData service does not exist. The
    result carries both the publish response AND `verified_published`, read back
    off `srvb:published` on the object itself.

    "Service Definition ... not yet active" is a known transient -- publish after
    the whole RAP stack has activated, then retry.
    """
    buf = None
    try:
        client = _get_client()
        with _quiet() as buf:
            res = client.publish_service_binding(name, odata_version=odata_version)
        out = {"ok": bool(res.get("published")), "name": name.upper(),
               "severity": res.get("severity"), "short_text": res.get("short_text"),
               "long_text": res.get("long_text"),
               "verified_published": res.get("verified_published"),
               "log": buf.getvalue()[-400:]}
        if out["ok"] and out["verified_published"] is False:
            out.update(ok=False, error="not_published", message=(
                f"SAP reported no error, but {name.upper()} does not read as published (asked "
                "twice). Check with adt_service_binding_status, then publish again."))
        return out
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create_ddic_shell(name: str, object_type: str, package: str,
                          description: str, transport: str = "",
                          add_task: bool = False) -> dict:
    """Create an EMPTY table or structure, ready for a DDL source push.

    For REPRODUCING an existing DDIC object from its own definition (cross-system
    transfer, restoring from a serialized copy): create the shell here, then send
    the real definition with adt_push, which carries keys, foreign keys and
    .INCLUDEs because it ships the source text rather than a field list.

    Use adt_create for everything else. It cannot do this one: on a modern S/4
    system a table is a "blue source" object and the generic create path answers
    "Unsupported object type: TABL/DT".

    object_type: 'table' or 'structure'. Guardrails apply (Z/Y namespace,
    ADT_READONLY). Creating an object that already exists is success -- the push
    that follows is what delivers the content.
    """
    verdict, refusal = _naming_gate(name, object_type)
    if refusal:
        return refusal
    buf = None
    try:
        client = _get_client()
        with _quiet() as buf:
            done = client.create_ddic_shell(name=name, object_type=object_type,
                                            description=description, package=package,
                                            transport=transport or None)
        log = buf.getvalue()
        if done:
            # `existed` is load-bearing for the caller, not decoration. A shell
            # this call just created contains only SAP's auto-generated placeholder
            # (a `client` field), so the source push that follows legitimately
            # replaces it. An object that was ALREADY there may hold real fields
            # and real data, and its drops must stay behind the pre-push guard.
            existed = "already exists" in log.lower()
            if not existed and str(object_type).strip().lower() == "table":
                _NEW_TABLES.add(name.strip().upper())
            return _with_naming(
                {"ok": True, "name": name.upper(), "type": object_type,
                 "existed": existed,
                 "message": ("object already existed - shell untouched" if existed
                             else "shell created - push the DDL source next"),
                 "log": log[-600:]}, verdict)
        return {**_create_failure(log), "error": "create_shell_failed"}
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_create(object_type: str, name: str, package: str, description: str,
               transport: str = "",
               add_task: bool = False) -> dict:
    """Create a new ABAP object. Guardrails apply (Z/Y namespace, ADT_READONLY)."""
    verdict, refusal = _naming_gate(name, object_type)
    if refusal:
        return refusal
    buf = None
    try:
        client = _get_client()
        with _quiet() as buf:
            url = client.create_object(object_type=object_type, name=name, package=package,
                                       description=description, transport=transport or None)
        log = buf.getvalue()
        if url:
            return _with_naming({"ok": True, "name": name, "type": object_type,
                                 "url": url}, verdict)
        # FALSE-NEGATIVE FIX (v1.3.2): some ADT create responses omit the Location
        # header, so create_object returns a None URL even though the object WAS created
        # (log shows "[OK] Object created successfully"). Never report failure on a URL-less
        # success — verify by existence first. This also subsumes the idempotent
        # "already exists" (405) case: in every branch the source of truth is "does the
        # object now exist in SAP", not "did ADT echo a URL".
        created_marker = ("object created successfully" in log.lower())
        try:
            with _quiet():
                md = client.get_object_metadata(name, object_type)
        except Exception:
            md = None
        if md or created_marker:
            already = ("already exist" in log.lower() or "405" in log) and not created_marker
            return _with_naming(
                {"ok": True, "name": name, "type": object_type, "url": url or None,
                 "message": ("Object already exists (verified — idempotent create)." if already
                             else "Object created (ADT returned no URL; verified by existence).")},
                verdict)
        return _create_failure(log)
    except Exception as exc:
        out = _err(exc)
        if buf is not None:  # v1.3.4: keep the log on the exception path too
            out["log"] = buf.getvalue()[-2000:]
        # The existence check above only runs when create_object RETURNS. When it
        # raises, the object may still be there: SAP can commit the create and
        # then dump, and on NS4 2026-09-03 two classes were reported
        # "[500] Failed to create CLAS/OC" and were sitting in the system
        # afterwards. The consultant retries, gets "Resource CLASS X does already
        # exist", and now has two answers that both look wrong. Same source of
        # truth as the success path: ask SAP whether the object exists.
        try:
            with _quiet():
                md_after = client.get_object_metadata(name, object_type)
        except Exception:
            md_after = None
        if md_after:
            out["object_exists"] = True
            out["message"] = (
                f"{out.get('message', '')}\n\n"
                f"NOTE: {name.upper()} EXISTS in SAP despite this failure — the "
                f"create reached the system and then failed. Do not retry the "
                f"create; inspect the object (adt_get_source) and either continue "
                f"with it or delete it (adt_delete_object).").strip()
        return out


@mcp.tool()
def adt_activate(name: str = "", object_type: str = "class",
                 objects: list | None = None) -> dict:
    """Activate one object, or several in a single request.

    Returns {ok, activated, log}. On failure the log carries the activation
    messages (syntax errors etc.) instead of swallowing them.

    **Pass `objects` for anything with dependencies between the items** —
    `[{"name": "ZX_D_STATUS", "object_type": "domain"}, {"name": "ZX_E_STATUS",
    "object_type": "dataelement"}, {"name": "ZX_T_TAB", "object_type": "table"}]`.
    They go up as one activation and SAP works out the order.

    One at a time, the caller has to know the dependency order, and getting it
    wrong does not say so: a table over an inactive data element fails with
    `Nametab for table ... cannot be generated`, which names neither the data
    element nor the fact that it is inactive. `objects` removes the question.

    A function module, and an include of a function group, carry their group:
    `{"name": "Z_FM", "object_type": "function", "function_group": "ZFG"}`,
    `{"name": "LZFGTOP", "object_type": "include", "function_group": "ZFG"}`. Send
    the group, its includes and its modules together.

    `name` alone still works and is unchanged.
    """
    buf = None
    try:
        client = _get_client()
        if objects:
            with _quiet() as buf:
                res = client.activate_objects(objects)
            ok = bool(res.get("success"))
            out = {"ok": ok, "activated": ok,
                   "objects": res.get("objects", []),
                   "count": len(res.get("objects", []))}
            errs = res.get("errors") or []
            if errs:
                out["errors"] = errs[:10]
            if not ok and buf is not None:
                out["log"] = buf.getvalue()[-2000:]
            return out
        if not name:
            return {"ok": False, "error": "bad_arguments",
                    "message": "pass either name or objects"}
        with _quiet() as buf:
            ok = client.activate_object(object_name=name, object_type=object_type)
        out = {"ok": bool(ok), "activated": bool(ok)}
        if not ok and buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out
    except Exception as exc:
        out = _err(exc)
        if buf is not None:
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_delete_object(name: str, object_type: str = "class", transport: str = "",
                      confirm_name: str = "", force: bool = False) -> dict:
    """Delete a customer (Z/Y) ABAP object — DESTRUCTIVE, double-confirmed.

    Guardrails: refuses standard (non Z/Y) objects and read-only connections.
    DOUBLE CHECK: pass confirm_name == name AND force=True. Without both, NOTHING is
    deleted and a preview is returned. Provide transport=<an open request you own> so the
    deletion is recorded there (else SAP may auto-generate a ghost for the deletion entry).
    Both the preview and the delete ask SAP's deletion check first: an object SAP says
    it will not delete (still used by another object) is refused with SAP's reasons
    instead of failing half-way. If the check itself is unavailable the delete goes on.
    """
    buf = None
    try:
        confirmed = force and confirm_name and confirm_name.upper() == name.upper()
        check = _deletion_check(_get_client(), name, object_type)
        if "unavailable" not in check and not check.get("deletable", True):
            return {"ok": False, "error": "not_deletable", "deleted": False, "name": name,
                    "deletion_check": check,
                    "message": (f"SAP will not delete {object_type} '{name}': "
                                + "; ".join(m["text"] for m in check.get("messages", [])
                                            if m.get("type") in ("E", "W"))
                                + ". Remove or change the users first (adt_where_used).")}
        if not confirmed:
            # The transport is conditional and the gate used to demand it flatly.
            # A $TMP object cannot be in one, so a consultant who followed this
            # sentence supplied a transport and walked straight into the ghost
            # guard -- while the code forty lines below already exempted local
            # objects. Say when it applies instead of always.
            return {"ok": False, "error": "confirmation_required", "deletion_check": check,
                    "message": (f"Refusing to delete {object_type} '{name}'. To proceed, call again "
                                f"with confirm_name='{name}' AND force=true. If the object is in a "
                                f"transportable package, also pass transport=<an OPEN request you "
                                f"own> so the deletion is recorded there; an object in a package that "
                                f"records no changes ($TMP, ...) takes no transport and needs none.")}
        client = _get_client()
        with _quiet() as buf:
            ok = client.delete_object(object_name=name, object_type=object_type,
                                      transport=transport or None, confirm=False)
        return {"ok": bool(ok), "deleted": bool(ok), "name": name, "type": object_type,
                "log": buf.getvalue()[-1500:]}
    except Exception as exc:
        out = _err(exc)
        if buf is not None:  # v1.3.4: keep the log on the exception path too
            out["log"] = buf.getvalue()[-2000:]
        return out


@mcp.tool()
def adt_remove_from_transport(name: str, transport: str, object_type: str = "class") -> dict:
    """Remove an object's entry from a transport request/task — the inverse of the
    push-time addobject; an include's own entry goes with its SAP type (CLSD, CPUB, METH...). Use to clean a mis-placed entry (e.g. a K-request-level row left by an
    earlier tool) or an orphaned include. Pass the request OR task number that holds the entry.
    Guardrails apply (Z/Y namespace, ADT_READONLY).
    """
    try:
        from guardrails import require_writable, require_customer_namespace, GuardrailViolation
        try:
            require_writable(what="remove from transport")
            require_customer_namespace(name, what=object_type)
        except GuardrailViolation as gv:
            return {"ok": False, "error": "guardrail", "message": str(gv)}
        client = _get_client()
        with _quiet():
            res = client.adt_client.remove_object_from_transport(name, transport, object_type)
        # The engine re-reads the request after the call, so `removed` is what SAP now shows.
        answer = {"name": name, "transport": transport, "removed": bool(res.get("removed")),
                  "verified": bool(res.get("verified")), "status_code": res.get("status_code")}
        if res.get("removed"):
            return {"ok": True, **answer}
        return _with_hint({"ok": False, **answer, "error": "not_removed",
                           "message": (f"{res.get('error')}. If it has to go, remove it in SE09 "
                                       f"(Object List -> delete the entry).")})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_transport_check(name: str, object_type: str = "class", operation: str = "",
                        package: str = "", link_up: bool = False) -> dict:
    """Pre-write transport check (READ-ONLY) — Eclipse's pre-lock check via
    /sap/bc/adt/cts/transportchecks (backend CTS_WBO_API_CHECK_OBJECTS; no lock, no DB change).
    Tells you whether the object needs a transport (`recording_required`), which OPEN
    requests/tasks may record it (`requests`), whether only an existing request may be used
    (`existing_req_only`), and whether it's locked in a foreign request (`locks[].foreign`).
    Run this BEFORE a push to pick the right transport. For an existing object leave operation
    and package empty; for a create pass operation='I' and package=<pkg>. Any other operation is
    refused before anything is sent. Returns {ok, result, recording_required, existing_req_only, requests, locks,
    messages}.
    """
    try:
        from object_types import get_object_url
        client = _get_client()
        obj_url = get_object_url(name, object_type)
        with _quiet():
            res = client.adt_client.transport_check(obj_url, operation=operation,
                                                    devclass=package, link_up=link_up)
        return res if isinstance(res, dict) else {"ok": False, "error": "no_result"}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_create_package(name: str, description: str, super_package: str = "",
                       transport: str = "", sw_component: str = "",
                       transport_layer: str = "", package_type: str = "development",
                       add_task: bool = False) -> dict:
    """Create a new SAP package under a parent package.

    `super_package` is REQUIRED and has no default. It used to default to `ZAI`,
    a package that does not exist on every system -- and when the parent is
    missing SAP does not say so, it refuses the write for a reason two steps
    away.

    `sw_component` and `transport_layer` are DERIVED from the parent when left
    empty, which is what makes this work. Sending the old `sw_component="HOME"`
    blindly is what produced `Request ... is not a local request`: a message
    naming the transport for a fault in the software component. Pass them only to
    override a parent you know is wrong.

    Requires a transport. Guardrails apply (Z/Y namespace, ADT_READONLY).
    Returns {ok, package, location, message, derived_from}.
    """
    try:
        from guardrails import (require_writable, require_customer_namespace,
                                 require_transport, GuardrailViolation)
        try:
            require_writable(what="create package")
            require_customer_namespace(name, what="package")
            require_transport(transport, what="package creation")
        except GuardrailViolation as gv:
            return {"ok": False, "error": "guardrail_violation", "message": str(gv)}

        verdict, refusal = _naming_gate(name, "package")
        if refusal:
            return refusal

        from create_package import (create_package as _create_package,
                                    check_package_exists, get_package_info)
        client = _get_client()
        adt = client.adt_client

        if not super_package:
            return {"ok": False, "error": "super_package_required",
                    "message": ("super_package is required - name the parent package. "
                                "There is no default: the old one (ZAI) does not exist "
                                "on every system, and a missing parent surfaces as an "
                                "unrelated transport error.")}

        # Pre-flight, the half DIAGNOSIS.md S4 says this tool skips. Three questions,
        # in the order that makes each answer useful.
        derived_from = None
        with _quiet() as buf:
            if check_package_exists(adt, name):
                return {"ok": True, "success": True, "package": name.upper(),
                        "existed": True,
                        "message": f"Package {name.upper()} already exists (idempotent)."}

            parent = get_package_info(adt, super_package)
            if parent is None:
                return {"ok": False, "error": "super_package_not_found",
                        "message": (f"Parent package {super_package.upper()} does not "
                                    f"exist. Create it first, or name one that does - "
                                    f"SAP will not tell you this is the problem.")}

            # Inherit what the parent says rather than guessing. A child whose
            # software component disagrees with its parent is refused, and the
            # refusal names the transport instead.
            if not sw_component:
                sw_component = parent.get('sw_component') or 'HOME'
                derived_from = super_package.upper()
            if not transport_layer:
                transport_layer = parent.get('transport_layer') or ''
                derived_from = super_package.upper()

            result = _create_package(
                adt, name=name, description=description,
                super_package=super_package, sw_component=sw_component,
                transport_layer=transport_layer, package_type=package_type,
                transport=transport,
            )
        out = dict(result) if isinstance(result, dict) else {"success": bool(result)}
        out["ok"] = bool(out.get("success"))
        out["sw_component"] = sw_component
        out["transport_layer"] = transport_layer
        if derived_from:
            out["derived_from"] = derived_from
        log = buf.getvalue()
        # Idempotent: an existing package is success per the skill's create rule.
        if not out["ok"] and "already exist" in (str(out.get("message", "")) + log).lower():
            out["ok"] = True
            # `success` has to move with `ok`, or the payload contradicts itself and
            # the boundary wrapper raises on a call this branch just declared fine.
            out["success"] = True
            out["existed"] = True
            out["message"] = f"Package {name} already exists (idempotent)."
        out["log"] = log[-800:]
        return _with_naming(out, verdict)
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_create_transport(description: str, package: str = "", cts_project: str = "") -> dict:
    """Create a new workbench transport request.

    Returns {ok, transport, target, message}. `target` is the route SAP states on
    the request itself. An EMPTY one does NOT mean a local request — on NS4 a
    request with `tm:target=""` transports perfectly well, the route coming from
    the transport layer instead. Reported, not interpreted.

    `package` is optional and lets SAP infer the route; omit it and SAP decides.
    It no longer defaults to `ZAI`, a package that does not exist everywhere.
    `cts_project`: the CTS project, where the system makes one mandatory (the request
    is refused without it). Defaults to ADT_CTS_PROJECT in .conn_adt; empty is fine
    everywhere else.

    Guardrails: refused if ADT_READONLY is set. Tries the modern tm:root endpoint
    first — the path the live ADT handler uses on-prem too, despite its internal
    name — and falls back to the legacy one only on 404/405/501. Prefer
    adt_list_transports + reusing an existing transport unless a new one is
    genuinely wanted.
    """
    try:
        from guardrails import require_writable, GuardrailViolation
        try:
            require_writable(what="create transport")
        except GuardrailViolation as gv:
            return {"ok": False, "error": "guardrail_violation", "message": str(gv)}
        # v1.3.4: SAP's own title for a generated request (ghost_title.py) is RESERVED —
        # it is SAP's auto-generated-ghost signature, and the engine's ghost defenses key on
        # it (GhostRedirectPrevented refuses to push into any transport so described).
        # Creating one by hand would make every push to it refuse. Refuse early instead.
        from ghost_title import is_ghost_title
        if is_ghost_title(description):
            return {"ok": False, "error": "reserved_description",
                    "message": (f"'{description.strip()}' is SAP's ghost-transport "
                                "signature and is reserved — the engine's defenses refuse to push into "
                                "transports so described. Choose a different description.")}
        client = _get_client()
        with _quiet():
            # A system where CTS projects are mandatory refuses a request without one. The
            # project comes from the call, else from ADT_CTS_PROJECT in .conn_adt.
            if not cts_project:
                try:
                    import guardrails
                    cts_project = guardrails._conn_value("ADT_CTS_PROJECT") or ""
                except Exception:
                    cts_project = ""
            result = client.adt_client.create_transport(description=description, package_name=package,
                                                        cts_project=cts_project)
        if isinstance(result, dict) and result.get("success"):
            trkorr = result.get("transport")
            out = {"ok": True, "transport": trkorr, "message": result.get("message", "")}
            # Report the route SAP states on the request. One extra read, and it is
            # the fact that makes a later "not a local request" refusal checkable.
            #
            # An EMPTY target is reported as empty and nothing is concluded from it.
            # Verified on NS4: a request whose `tm:target` is "" is still perfectly
            # transportable -- the route comes from the transport layer and is simply
            # not restated on the request. Reading silence as "LOCAL request" would be
            # the same kind of confident wrong answer this repair exists to remove.
            try:
                with _quiet():
                    info = client.get_transport_info(trkorr) if trkorr else None
                if info:
                    out["target"] = info.get("target", "")
                    if not out["target"]:
                        out["target_note"] = ("not stated on the request; the route comes "
                                              "from the transport layer")
            except Exception:
                pass  # the request exists either way; the route is extra information
            return out
        return {"ok": False, "error": "create_failed", "message": str(result)}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_add_transport_task(transport: str, user: str = "") -> dict:
    """Open a task under an EXISTING request — SE09 / Eclipse "Add User". Use this when
    the user says "bu request altına bana task aç" / "add me to request X".

    `transport`: the request number (not a task). `user`: whose task; empty = the
    logon user. If that user already has a modifiable task under the request, it is
    returned and nothing new is opened.

    SAP decides whether you may add a task to this request (owner, or S_TRANSPRT for
    others' requests). If it refuses, the answer carries SAP's own text; report it and
    ask the request owner to add you in SE09 — do not work around it.

    Returns {ok, transport, user, task, created, tasks, message}.
    Guardrails: refused if ADT_READONLY is set.
    """
    try:
        from guardrails import require_writable, GuardrailViolation
        try:
            require_writable(what="add a transport task")
        except GuardrailViolation as gv:
            return {"ok": False, "error": "guardrail_violation", "message": str(gv)}
        trkorr = (transport or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{3}K\d{6}", trkorr):
            return {"ok": False, "error": "bad_request",
                    "message": f"'{transport}' is not a request number (like ABCK901234)."}
        client = _get_client()
        target = (user or getattr(client.adt_client, "user", "") or "").strip().upper()
        if not target:
            return {"ok": False, "error": "bad_request", "message": "user could not be resolved"}

        def _read(sql):
            with _quiet():
                r = client.run_sql_query(sql, max_rows=100) or {}
            return r.get("data") or []

        head = _read(f"SELECT trkorr, trfunction, trstatus, as4user, strkorr FROM e070 "
                     f"WHERE trkorr = '{trkorr}'")
        if not head:
            return {"ok": False, "error": "not_found", "message": f"{trkorr} does not exist (E070)."}
        _, func, status, owner, parent = (list(head[0]) + [""] * 5)[:5]
        if (parent or "").strip():
            return {"ok": False, "error": "is_a_task",
                    "message": f"{trkorr} is a task of {parent}. Pass the request: {parent}."}
        if (status or "").upper() not in ("D", "L"):
            return {"ok": False, "error": "not_modifiable",
                    "message": f"{trkorr} status is {status or '?'}; tasks can only be added to a modifiable request."}

        import foreign_task
        res = foreign_task.ensure_task(_read, lambda req, u: client.adt_client.add_transport_task(req, u),
                                       trkorr, target, owner)
        if res.get("ok"):
            res["request_owner"] = owner
            res["message"] = (f"Task {res['task']} opened for {target} under {trkorr}." if res["created"]
                              else f"{target} already has modifiable task {res['task']} under {trkorr}.")
        return res        # a refusal carries SAP's text and "ask the owner to add you in SE09"
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_generate_screen(program: str = "", dynpro: str = "0100", title: str = "Liste",
                        screen_type: str = "DOCKING", cc_name: str = "CC_ALV",
                        mode: str = "WRITE", recreate: bool = False,
                        transport: str = "", language: str = "", fm_name: str = "",
                        fields: list | None = None, buttons: list | None = None,
                        layout: list | None = None, layout_file: str = "",
                        subscreen: bool = False, lines: int = 20, columns: int = 100,
                        status: str = "", fields_fm_name: str = "",
                        button_fm_name: str = "") -> dict:
    """Generate a classic Dynpro screen + GUI status + titlebar (what ADT cannot do).

    Calls RFC-enabled generator FMs over the SOAP-RFC channel (dialog context;
    classrun fails with 400), on this engine's own session. A missing generator is
    installed into $TMP automatically (already Remote-Enabled) and the call retries;
    the result then carries `installed`.

    Names are DYNAMIC from `dynpro`: screen <n>, MODULE status_<n>/user_command_<n>,
    GUI status STAT<n>, titlebar TIT<n>. The program MUST use the same number.

    screen_type:
      DOCKING    screen + STAT<n> + TIT<n>, no container (full-screen ALV).
      CONTAINER  the same with one custom control `cc_name` (split screens are split
                 in ABAP via cl_gui_splitter_container).
      LAYOUT     a free layout, one element per line, each with its own line, column
                 and length: `layout` (a list of lines) or `layout_file` (a file inside
                 the project). Kinds: FRAME, TEXT, RADIO, CHECK, TEMPL, CUST, PUSH;
                 a row may end in KEY=VALUE attributes -- the screen-gen skill has
                 the columns. A label/value screen is TEXT + TEMPL rows.
      FIELDS     cannot be written any more (it fixed every line and column): refused
                 with bad_args; only mode READ/DELETE. `fields`/`buttons` are refused.
      LAYOUT does NOT create the GUI status: run DOCKING or CONTAINER once
      for the same dynpro first. `subscreen=true` writes a subscreen (type I, no
      modules, no status needed). `lines`/`columns` are the screen size. After every
      such write the screen is read back, and fewer fields than sent is a failure.

    mode:
      WRITE            generate (`recreate=true` deletes and re-inserts the screen).
      READ             inspect: DOCKING/CONTAINER answer size, containers, flow logic
                       and the program's statuses and titles; LAYOUT (or an existing
                       FIELDS screen) answers the stored type and every field (`type`,
                       `native_fields`).
      DELETE           delete the dynpro.
      STATUS_READ      dump one GUI status's CUA tables (`status`, default STAT<n>).
      STATUS_GENERATE  re-run RS_CUA_GENERATE for the program.
      CHECK            which of the three generators are installed (no `program`).
      INSTALL          install the missing ones into $TMP; `recreate=true` also updates
                       an older one, unless it was extended on this system.
    Adding an application-toolbar button is NOT offered: measured not working.

    Guardrails: writing modes are refused on a read-only connection (ADT_READONLY,
    QA/PRD tier) and outside the Z/Y namespace (the SAPL<group> main program of a Z/Y function
    group counts as Z/Y: its dynpros are the group's, and the group must exist in TADIR; the
    request is then chosen for the group, R3TR FUGR); READ, STATUS_READ and CHECK send no
    write and install nothing there. `transport`: the program's request -- never
    fabricate one; omitted, a write takes it as adt_push does (local program: none; else
    the request that holds it, then the session pin, else refused). `language`: the texts are stored in the
    language of the call. Leave it out: the call is then made in the program's MASTER
    language (TADIR), which is where ATC looks for the titlebar. An explicit `language`
    wins. The answer names `language` and `language_source`, and carries
    `language_warning` when an explicit one differs from the master language or when
    the master language could not be read and the logon language was used.
    EV_RC=0 OK, EV_RC=2 already existed (idempotent). After WRITE: syntax-check + activate.
    """
    try:
        # The caller (screen-gen skill) lives in a sibling skill dir.
        screen_gen_scripts = _SCRIPTS_DIR.parents[1] / "screen-gen" / "scripts"
        if str(screen_gen_scripts) not in sys.path:
            sys.path.insert(0, str(screen_gen_scripts))
        import screen_tool as _screen_tool
        from guardrails import require_writable, require_customer_program, GuardrailViolation

        wanted = (mode or "WRITE").strip().upper()
        writes = wanted in _screen_tool.WRITING_MODES
        try:
            require_writable(what=f"screen generator ({wanted})")
            writable = True
        except GuardrailViolation as gv:
            if writes:
                return gv.as_dict()
            writable = False  # a read stays a read: no generator is installed on the way
        if writes and wanted in _screen_tool.PROGRAM_MODES and program:
            try:
                require_customer_program(program.strip(), what="program")
            except GuardrailViolation as gv:
                return gv.as_dict()

        call = dict(
            program=program, dynpro=dynpro, title=title, screen_type=screen_type,
            cc_name=cc_name, mode=mode, recreate=recreate, transport=transport,
            language=language, fm_name=fm_name, fields=fields, buttons=buttons,
            layout=layout, layout_file=layout_file, subscreen=subscreen, lines=lines,
            columns=columns, status=status, fields_fm_name=fields_fm_name,
            button_fm_name=button_fm_name)
        try:  # a malformed call is answered before any logon
            _screen_tool.normalise(project_dir=_project_dir(), **call)
        except _screen_tool.BadArguments as exc:
            return {"ok": False, "error": "bad_args", "message": str(exc)}

        client = _get_client()
        # The SAPL<group> main program of a function group has no TADIR PROG row: the group's
        # FUGR row is what records it. The group must exist (a typo must not reach SAP) and is
        # the target the request is chosen for.
        group = (_screen_tool.function_group_of(program)
                 if writes and wanted in _screen_tool.PROGRAM_MODES else None)
        if group:
            found = _sql_rows(client, "SELECT devclass FROM tadir WHERE pgmid = 'R3TR' "
                                      f"AND object = 'FUGR' AND obj_name = '{group}'", 5)
            if not found:
                return {"ok": False, "error": "function_group_not_found", "sent": False,
                        "message": (f"'{program.strip().upper()}' is the main program of function "
                                    f"group {group}, which is not in TADIR. Check the group name "
                                    "(adt_search_object); nothing was sent.")}
        # A write with no transport: the program's request is chosen here as adt_push chooses
        # it (SAP's generator would otherwise decide, in a package that records changes).
        chosen = None
        if (writes and wanted in _screen_tool.PROGRAM_MODES and program.strip()
                and not transport.strip()):
            target = (group, "functiongroup") if group else (program, "program")
            with _quiet():
                plan = client.resolve_write_transport([target], None)
            if plan.get("refusal"):
                return plan["refusal"]
            chosen = plan["transport"]
            call["transport"] = chosen or ""
        with _quiet():
            result = _screen_tool.run(
                client.adt_client, project_dir=_project_dir(), writable=writable,
                sql_rows=lambda query: _sql_rows(client, query, 20), **call)
        result = result if isinstance(result, dict) else {"ok": bool(result)}
        if chosen:
            result.setdefault("transport", chosen)
        return result
    except ImportError as exc:
        return {"ok": False, "error": "screen_gen_unavailable",
                "message": f"screen-gen skill not found alongside sap-adt: {exc}"}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_message_class(name: str, action: str = "read", description: str = "",
                      package: str = "", messages: list | None = None,
                      transport: str = "", language: str = "",
                      replace: bool = False,
                      add_task: bool = False) -> dict:
    """Read or fill a message class (MSAG) — create it, then write its texts.

    action="read"   → description, package, master language and every message.
    action="create" → **pass `messages` here.** The collection POST really does drop
                      them, so the texts are written by a PUT immediately afterwards,
                      inside this one call. Without `messages` you get an empty shell,
                      which is not a usable object.
    action="write"  → write the texts into a class that already exists. Existing
                      numbers are overwritten, the rest added, everything else
                      preserved (a PUT replaces the whole object, so the current state
                      is read and merged first). replace=True wipes the numbers not
                      listed. The request is chosen as adt_push chooses it (a class in no
                      request and nothing pinned: refused, nothing sent).

    `User X is currently editing` after a create was the create running inside the
    engine's stateful SAP context, which kept the creator registered as editor for the
    context's lifetime (~30 min). Fixed 2026-11-11: the create now runs outside that
    context, and create + write in one call works (NS4). If the refusal still appears,
    it comes from a class created by an OLDER engine or another session: it clears in
    about 30 minutes; nothing else (SE91, SM12, adt_clear_lock) releases it. The account
    is in `sap_client.py` beside `create_message_class`.

    `messages`: [{"number": "001", "text": "Malzeme &1 bulunamadı"}] — 3 digits,
    &1..&4 placeholders. `language` (TR, EN) is the class's language on create and the
    language the texts are stored under on write; without it a write stores them in the
    class's master language (T100A), not the login language. A second language is a
    translation: that is sap-translate-gen, not this tool.

    ALWAYS check the returned `language`. The MSAG handler keys T100-SPRSL by the
    language in the request body; if it ever comes back blank the texts will not
    resolve at runtime and ATC will report every number as missing, while the class
    looks perfectly normal in SE91.
    """
    try:
        client = _get_client()
        with _quiet() as buf:
            if action == "read":
                return client.get_message_class(name)
            if action == "create":
                ok = client.create_message_class(name, description, package,
                                                 transport=transport or None,
                                                 language=language or None)
                if not ok:
                    return {**_create_failure(buf.getvalue() if buf else ""), "name": name.upper(),
                            "created": False}
                out = {"ok": True, "name": name.upper(), "created": True}
                if not messages:
                    out["message"] = (
                        "Shell created and EMPTY — the collection POST drops message "
                        "texts, SAP keeps only the shell. Pass `messages` to create "
                        "and they are written in the same call; a separate "
                        "action='write' may be refused as 'currently editing'.")
                    return out
                # Chained deliberately. The documented two-step is create-then-write,
                # and on at least two systems the write is refused because the create
                # registered this user as editing the new class. Whether one call
                # clears that is not known -- but a shell with no texts is useless, and
                # `messages` used to be accepted here and silently discarded, which is
                # how an agent ends up believing it wrote texts that do not exist.
                written = client.set_message_class_messages(
                    name, messages, transport=transport or None, replace=replace,
                    language=language or None)
                out["write"] = written
                if written.get("ok"):
                    out["written"] = written.get("written")
                    out["message"] = (f"Created and filled — "
                                      f"{written.get('written')} message(s).")
                    return out
                # The shell exists and is empty: a failure, but re-creating is not the
                # repair. `created` travels with the error so the caller knows that.
                out["ok"] = False
                out["error"] = written.get("error") or "write_failed"
                out["message"] = (
                    f"Shell {name.upper()} was created but is EMPTY — the texts did not "
                    f"land ({written.get('message') or written.get('error')}). Do NOT "
                    f"create it again; retry only the write. If the refusal is "
                    f"'currently editing', see this tool's description.")
                return out
            if action == "write":
                plan = client.resolve_write_transport([(name, "messageclass")], transport or None)
                if plan.get("refusal"):
                    return plan["refusal"]
                out = client.set_message_class_messages(
                    name, messages or [], transport=plan["transport"], replace=replace,
                    language=language or None)
                if isinstance(out, dict) and out.get("ok"):
                    out["transport"] = plan["transport"]
                return out
        return {"ok": False, "error": "bad_action",
                "message": f"unknown action '{action}' (read | create | write)"}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_generate_adobe(interface: str = "", form: str = "", devclass: str = "$TMP",
                       transport: str = "", language: str = "", if_text: str = "",
                       form_text: str = "", template: str = "", mode: str = "WRITE",
                       fm_name: str = "", layout_file: str = "", layout_base64: str = "",
                       layout_out: str = "", layout_type: str = "", lint: bool = True,
                       locale: str = "",
                       param1_name: str = "", param1_type: str = "",
                       param2_name: str = "", param2_type: str = "",
                       values: str = "", values2: str = "", country: str = "TR",
                       pdf_out: str = "", min_bytes: int = 0,
                       recreate: bool = False,
                       add_task: bool = False) -> dict:
    """Build/inspect/render Adobe Interfaces (SFPI) and Forms (SFPF) — what ADT cannot do.

    ADT does not know these object types at all: they are absent from its supported-type
    list, so read/write/create all fail. This calls RFC-enabled FMs over the SOAP-RFC
    channel, wrapping SAP's own SAFPAPI workbench API, on this engine's session. A missing
    FM is installed into $TMP automatically (already Remote-Enabled) and the call retries;
    the result then carries `installed`. Defaults to ZND_FM_ADOBE_GEN.

    NEVER TRUST THE SUCCESS MESSAGE. ADT cannot show these objects, so the only real
    verification is reading back through the same API, and a form is done only when it
    has been RENDERED and the PDF looked at. After any write, call mode="STATUS".

    mode (writing):
      WRITE           create interface + form, activate both (no `template`: a blank
                      layout is applied, since SAP will not activate a form without one).
      DELETE          form then interface.  DEQUEUE_DELETE  release this session's locks first.
      SET_LAYOUT      upload `layout_file` (an .xdp in the project; or `layout_base64`).
                      It is linted first and REFUSED on a lint error (`lint=false` uploads
                      anyway; `locale` e.g. tr_TR); warnings come back in `lint`. A fresh
                      root uuid/timeStamp is written (ADS caches a template by it).
                      `layout_type` S (default) / Z / A.
      SET_LAYOUT_TYPE fix only the layout type (FPUIFB101).
      SET_PARAMS      up to two import parameters: param1_*/param2_* = NAME + DDIC type.
      SYNC_CONTEXT    build the form's context tree from them -- once, on an EMPTY context.
                      With fm_name="ZND_FM_ADOBE_CTX" it ADDS new fields to a populated one
                      (that FM's STATUS is its dry run).
      INSTALL         install the missing FMs (ZND_FM_ADOBE_GEN, ZND_FM_ADOBE_CTX,
                      ZND_FM_FORM_PDF) into $TMP; `recreate=true` also updates an older
                      one and REFUSES one extended on this system.
    mode (reading):
      READ · STATUS (real A/I state, layout type, field-level context/interface check)
      · GET_PARAMS · GET_CONTEXT · RTTI_DEBUG (param1_type) · CHECK (which FMs are
      installed and whether they match the kit) ·
      GET_LAYOUT      returns layout_base64, or writes it to `layout_out` (an .xdp).
      RENDER          fill param1 with `values` ("F=v|F=v") and param2 with `values2`
                      (a table: rows separated by '#'), run the form through ADS
                      (ZND_FM_FORM_PDF, DOCPARAMS `country`), write the PDF to `pdf_out`
                      and judge it: empty, another document (`layout_file` = the uploaded
                      .xdp, its labels looked for in the PDF), or plausible. Stores nothing.
    Files (layout_file, layout_out, pdf_out) must be inside the project folder, not a
    dot-file, no dot-folder except .axet-code/tmp/.

    Guardrails: writing modes are refused on a read-only connection (ADT_READONLY, QA/PRD
    tier) and outside the customer namespace; a read never installs a missing FM there.
    RENDER runs Z/Y forms only. Never fabricate a request. Without `transport`, mode WRITE
    in a package that records changes takes the session pin or is refused; the other writing
    modes take the request that holds the form/interface, then the pin, else refused.
    EV_RC=0 done · 4 already existed and was LEFT UNTOUCHED · 8 failed (read EV_MESSAGE).
    On a partial failure the objects left behind are INACTIVE, and a form will not activate
    over an inactive interface — run mode="DELETE" before retrying.
    """
    try:
        # The caller (adobe-gen skill) lives in a sibling skill dir; its CHECK/INSTALL
        # reuse screen-gen's generator check.
        for skill in ("adobe-gen", "screen-gen"):
            scripts = _SCRIPTS_DIR.parents[1] / skill / "scripts"
            if str(scripts) not in sys.path:
                sys.path.insert(0, str(scripts))
        import adobe_tool as _adobe_tool
        from guardrails import require_writable, GuardrailViolation

        wanted = (mode or "WRITE").strip().upper()
        writes = wanted in _adobe_tool.WRITING_MODES or wanted not in _adobe_tool.MODES
        try:
            require_writable(what=f"Adobe generator ({wanted})")
            writable = True
        except GuardrailViolation as gv:
            if writes:
                return gv.as_dict()
            writable = False  # a read stays a read: no FM is installed on the way

        call = dict(
            interface=interface, form=form, devclass=devclass, transport=transport,
            language=language, if_text=if_text, form_text=form_text, template=template,
            mode=mode, fm_name=fm_name, layout_file=layout_file, layout_base64=layout_base64,
            layout_out=layout_out, layout_type=layout_type, lint=lint, locale=locale,
            param1_name=param1_name, param1_type=param1_type, param2_name=param2_name,
            param2_type=param2_type, values=values, values2=values2, country=country,
            pdf_out=pdf_out, min_bytes=min_bytes, recreate=recreate)
        try:  # a malformed call (and a lint error) is answered before any logon
            _adobe_tool.normalise(project_dir=_project_dir(), **call)
        except _adobe_tool.BadArguments as exc:
            return {"ok": False, "error": "bad_args", "message": str(exc)}

        client = _get_client()
        # A write into an existing form or interface with no transport: chosen here as
        # adt_push chooses it. Mode WRITE creates, and the central create gate chose.
        chosen = None
        if writes and wanted not in ("WRITE", "INSTALL") and not transport.strip():
            first, other = (interface, form) if wanted == "SET_PARAMS" else (form, interface)
            names = [(n, "") for n in (first, other) if n.strip()]
            if names:
                with _quiet():
                    plan = client.resolve_write_transport(names, None)
                if plan.get("refusal"):
                    return plan["refusal"]
                chosen = plan["transport"]
                call["transport"] = chosen or ""
        with _quiet():
            result = _adobe_tool.run(
                client.adt_client, project_dir=_project_dir(), writable=writable,
                sql_rows=lambda query: _sql_rows(client, query, 20), **call)
        result = result if isinstance(result, dict) else {"ok": bool(result)}
        if chosen:
            result.setdefault("transport", chosen)
        return result
    except ImportError as exc:
        return {"ok": False, "error": "adobe_gen_unavailable",
                "message": f"adobe-gen skill not found alongside sap-adt: {exc}"}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_delete_transport(transport: str, confirm_transport: str = "", force: bool = False,
                         recursive: bool = False,
                         remove_locked_objects: bool = False) -> dict:
    """Delete a MODIFIABLE transport the current user OWNS — DESTRUCTIVE, double-confirmed.

    Safety (all enforced; any failure = no-op):
      - Refused if ADT_READONLY is set.
      - Ownership: the transport's E070 owner must equal the logon user (no foreign deletes).
      - Status: must be modifiable (D/L); released (R/N/O) is refused.
      - DOUBLE CHECK: pass confirm_transport equal to `transport` AND force=True. If either
        is missing/mismatched, returns {error:'confirmation_required'} with a preview of the
        owner/status/description and DELETES NOTHING.

    Recommended flow: call once with just `transport` to see the preview, then call again
    with confirm_transport=<same number> and force=True to delete.

    SAP refuses to delete a request that still has TASKS or recorded OBJECTS, which is
    every workbench request that has ever been written to — and the refusal does not say
    which ones. Two opt-in flags clear the way, both behind the same double-confirm:

      - `recursive` — delete the request's tasks first, then the request.
      - `remove_locked_objects` — strip the recorded object entries out of the request
        and its tasks beforehand. Use only when the entries are genuinely unwanted; the
        objects themselves stay on the system, they simply stop being recorded here.

    The result carries `cleared` — the tasks deleted, the objects stripped, and anything
    that resisted — so a partial success says exactly how far it got.
    """
    try:
        client = _get_client()
        with _quiet():
            result = client.delete_transport(
                transport=transport,
                confirm_transport=confirm_transport or None,
                force=force,
                recursive=bool(recursive),
                remove_locked_objects=bool(remove_locked_objects),
            )
        return result if isinstance(result, dict) else {"ok": bool(result)}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_check_scatter(object_name: str) -> dict:
    """Check whether a class's CTS includes are scattered across multiple transports.

    Read-only. Scans the transport-organizer tree for the R3TR entry + all LIMU includes
    (CLSD/CPUB/CPRO/CPRI/METH) of `object_name`. Returns {ok, scattered,
    modifiable_requests, requests}. scattered=true means the includes sit in >1 MODIFIABLE
    request — a push will fragment it further; consolidate first (SE09 / moveobjects).
    Run this BEFORE pushing a class you suspect is fragmented.
    """
    try:
        client = _get_client()
        with _quiet():
            res = client.check_object_scatter(object_name)
        return {"ok": True, **res}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_syntax_check(name: str, object_type: str = "class", source_file: str = "") -> dict:
    """Syntax-check an object — READ-ONLY (ADT check run; no lock, no activation, no write).
    Checks the PENDING (inactive) version, or the active one when nothing is pending;
    `version_checked` says which.

    `source_file`: check THAT source as if it were the object's main source, without
    writing anything — run it before adt_push and fix what it reports, instead of learning
    the errors from a failed push (each failed push takes a lock and can spawn an S-task).
    The object must already exist (adt_create first for a new one).

    Returns {ok, valid, errors, warnings, version_checked}. `valid` is true or false only
    when SAP actually ran the check; otherwise ok=false with error `syntax_not_measured` and
    the reason — unmeasured is neither valid nor invalid. Syntax only: not ATC, not ABAP Unit."""
    try:
        client = _get_client()
        with _quiet():
            if source_file:
                res = client.syntax_check_source(
                    name, object_type, Path(source_file).read_text(encoding="utf-8"))
            else:
                res = client.syntax_check(object_name=name, object_type=object_type)
        if not isinstance(res, dict):
            return {"ok": False, "error": "no_result"}
        # Honesty: the lib catches exceptions into {'valid': False, 'error': ...} —
        # surface that as a FAILURE, not as "syntax invalid with zero errors".
        if res.get("error"):
            return {"ok": False, "error": "check_failed", "message": str(res["error"])[:300]}
        if res.get("verdict") == "not_measured":
            return {"ok": False, "error": "syntax_not_measured",
                    "message": f"SAP did not run the syntax check: {res.get('reason')}",
                    "scope": res.get("scope")}
        return {"ok": True, "valid": bool(res.get("valid")),
                "errors": res.get("errors", []), "warnings": res.get("warnings", []),
                "version_checked": res.get("version_checked"), "scope": res.get("scope")}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_atc_check(name: str, object_type: str = "class", variant: str = "DEFAULT",
                  include_exempted: bool = False) -> dict:
    """Run ATC (ABAP Test Cockpit) quality checks on an object or package — READ-ONLY
    analysis. Returns {ok, findings:[{priority, check, message, location, exemption?}...], truncated}.
    truncated=true: the limit was reached, there may be more findings.

    include_exempted=true also returns findings that carry a requested or approved exemption
    (each with `exemption`): the default view hides them, so a before/after count of a clean-up
    must use it or a waved-through finding reads as fixed."""
    try:
        client = _get_client()
        with _quiet():
            res = client.run_atc_check(object_name=name, object_type=object_type, variant=variant,
                                       include_exempted=bool(include_exempted))
        if not isinstance(res, dict):
            return {"ok": False, "error": "no_result", "message": "ATC returned no result object"}
        return {"ok": True, **res}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_unit_test(name: str, object_type: str = "class", coverage: bool = False) -> dict:
    """Run ABAP Unit tests for an object.

    IMPORTANT: this EXECUTES ABAP code on the SAP system (runs the object's test
    classes) — it writes nothing to the CTS/transport system (no source change, no
    lock, no activation), but unlike adt_syntax_check/adt_atc_check it is not a
    passive read: SAP actually runs the tests, which can have side effects if the
    tests themselves are not properly isolated (that risk is inherent to ABAP Unit,
    not to this tool).

    Returns {ok, object, passed, failed, errors,
    alerts:[{kind, severity, title, message, location, level}...], duration, coverage?,
    warning?, skipped_classes?:[{name, risk_level}...]}.
    Zero passed and zero failed means NOTHING RAN, never a pass: `warning` says why as
    far as SAP tells (often a test class above the client's risk level limit). Report it;
    do not relabel a risky test as HARMLESS to get past the limit.
    `coverage=True` asks for a statement-coverage measurement too (best effort; the
    key is absent when the system does not answer it) -- a test document reports it.
    """
    try:
        client = _get_client()
        with _quiet():
            res = client.run_unit_tests(object_name=name, object_type=object_type,
                                        coverage=bool(coverage))
        if not isinstance(res, dict):
            return {"ok": False, "error": "no_result", "message": "Unit test run returned no result object"}
        return res
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_search(query: str, max_results: int = 50, obj_type: str = "") -> dict:
    """Search the ABAP repository for objects by name pattern (wildcards: 'ZAI*').
    Optional obj_type filter ('CLAS', 'INTF', 'PROG', 'TABL', ...). READ-ONLY.
    Returns {ok, count, objects:[{name, type, uri, description}]}."""
    try:
        client = _get_client()
        with _quiet():
            res = client.search_objects(query=query, max_results=max_results,
                                        obj_type=obj_type or None)
        items = res or []
        return {"ok": True, "count": len(items), "objects": items}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_code_search(query: str, max_results: int = 50) -> dict:
    """Full-text search of ABAP source CODE (statements/string literals) system-wide
    — READ-ONLY. Distinct from adt_search: adt_search matches OBJECT NAMES
    (quickSearch, wildcards like 'ZAI*'); this tool searches INSIDE source code for
    the given text (e.g. every place a literal, field name, or statement appears),
    regardless of what the containing object is named.

    Returns {ok, count, results:[{uri, name, type, description, line?, snippet?}...]}.

    On a system/release where the ADT textSearch endpoint isn't available (401/403
    = missing S_ADT_RES authorization or not exposed to this user; 404 = ICF service
    not activated / SAP_BASIS < 7.51), returns {ok: false, error:
    "text_search_unavailable", status_code, message} instead of raising — fall back
    to adt_search (object-name search) in that case.
    """
    try:
        client = _get_client()
        with _quiet():
            res = client.code_search(query=query, max_results=max_results)
        if not isinstance(res, dict):
            return {"ok": False, "error": "no_result", "message": "code_search returned no result object"}
        return res
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_revisions(name: str, object_type: str = "class", include: str = "main",
                  function_group: str = "") -> dict:
    """An object's version history: who changed it, when, in which request. READ-ONLY.

    Returns {ok, count, revisions:[{id, author, date, versionTitle, transport, uri}]},
    newest first. SAP writes a version when a request is released (and on some explicit
    actions), so an object changed only in open requests has none yet: count 0 is then
    the truth, not a failure. For a class, include= picks the part: main (default),
    definitions, implementations, macros, testclasses. Compare versions with
    adt_revision_diff.
    """
    try:
        from object_types import get_object_url
        client = _get_client()
        obj_url = get_object_url(name, object_type, function_group or None)
        with _quiet():
            revs = client.adt_client.get_object_revisions(obj_url, include=include or "main")
        return {"ok": True, "count": len(revs), "revisions": revs}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_revision_diff(name: str, object_type: str = "class", from_version: str = "",
                      to_version: str = "active", include: str = "main",
                      function_group: str = "", show: str = "diff",
                      context_lines: int = 3, max_chars: int = 20000,
                      ignore_layout: bool = True) -> dict:
    """Compare two versions of an object's source, or read an old one. READ-ONLY.

    from_version / to_version: a version `id` or `uri` from adt_revisions, or "active"
    (the source in the system now). from_version empty = the newest stored version,
    so the default answers "what changed since the last release". show="diff" returns
    a unified diff with added/removed line counts; show="source" returns from_version's
    text. ignore_layout (default) does not count blank lines, indentation, trailing
    spaces or keyword case -- what SAP's templates and the pretty printer change.
    Long answers are cut at max_chars and say so.
    """
    try:
        from object_types import get_object_url
        client = _get_client()
        a = client.adt_client
        obj_url = get_object_url(name, object_type, function_group or None)
        with _quiet():
            feed = a.revision_feed_url(obj_url, include or "main")
            revs = a.get_object_revisions(obj_url, include=include or "main")

            def resolve(v):
                v = (v or "").strip()
                if v.lower() == "active":
                    return "active", a.get_active_include_source(feed)
                if not v:
                    if not revs:
                        raise ValueError("no stored version: SAP writes one when a request is released")
                    v = revs[0]["uri"]
                rev = next((r for r in revs if v in (r["id"], r["uri"])), None)
                if rev is None:
                    raise ValueError(f"version {v!r} is not in adt_revisions for {name}")
                return rev["id"], a.get_revision_source(rev["uri"])
            from_id, old = resolve(from_version)
            if show == "source":
                text = old[:max_chars]
                return {"ok": True, "name": name.upper(), "version": from_id, "source": text,
                        "truncated": len(old) > max_chars}
            to_id, new = resolve(to_version)
        from source_slice import source_diff
        diff, added, removed = source_diff(old, new, max(0, int(context_lines)), ignore_layout,
                                           (f"{name.upper()}@{from_id}", f"{name.upper()}@{to_id}"))
        text = "\n".join(diff)
        return {"ok": True, "name": name.upper(), "from": from_id, "to": to_id,
                "identical": not diff, "added": added, "removed": removed,
                "diff": text[:max_chars], "truncated": len(text) > max_chars}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_inactive_objects(all_users: bool = False) -> dict:
    """Inactive (not yet activated) objects — READ-ONLY. By default YOURS only, which is
    what SAP answers: before mass activation, or to see what a failed one left behind.
    all_users=True reads everybody's from DWINACTIV (type is then the CTS sub-object,
    e.g. CPUB or METH; `name` is the object it belongs to).
    Returns {ok, scope, count, objects:[{name, type, uri, user}]}."""
    try:
        client = _get_client()
        if all_users:
            with _quiet():
                rows = client.adt_client._table_rows(
                    "SELECT object, obj_name, uname FROM dwinactiv", 5000)
            objs = [{"name": r.get("OBJ_NAME", "").split("=")[0].split(" ")[0],
                     "type": r.get("OBJECT", ""), "uri": "", "user": r.get("UNAME", "")} for r in rows]
            return {"ok": True, "scope": "all users", "count": len(objs), "objects": objs,
                    "truncated": len(objs) >= 5000}
        with _quiet():
            res = client.list_inactive_objects()
        if res is None:
            # Honesty: None = the lib hit an error (often a dropped connection) —
            # do NOT report it as "zero inactive objects".
            return {"ok": False, "error": "no_result",
                    "message": "Inactive-object read failed (connection?). Retry; adt_logon re-validates."}
        return {"ok": True, "scope": "your objects", "count": len(res), "objects": res}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_badi_discovery(badi_definition: str, max_implementations: int = 15) -> dict:
    """One BAdI whose name you know: interface, implementations, which are active — READ-ONLY.
    Classic BAdIs with the implementing class and filter value; new-style (enhancement spot)
    BAdIs with their spot, interface methods and implementations, the customer's first.
    Do not know the name? adt_find_enhancement.
    Returns {ok, badi_definition, interface, implementation_count, implementations, ...}."""
    try:
        client = _get_client()
        import enhancement_finder
        _e = lambda v: str(v or '').upper().replace("'", "''")
        badi = _e(badi_definition)

        def _q(sql, n=30):
            r = client.run_sql_query(sql, n)
            return (r or {}).get('data') or []

        with _quiet():
            # SXS_ATTR real columns (verified live): EXIT_NAME, MLTP_USE, FLT_TYPE (filter
            # data element -> filter-dependent if set), INTERNAL, DEVCLASS, MIG_ENHSPOTNAME.
            hdr = _q(f"SELECT exit_name, internal, mltp_use, flt_type, devclass, mig_enhspotname "
                     f"FROM sxs_attr WHERE exit_name = '{badi}'", 2)
            try:
                new = enhancement_finder.describe(client.adt_client._table_rows, badi, max_implementations)
            except Exception as exc:
                if not hdr:
                    raise
                new = {"not_read": f"its new-style implementations were not read: {str(exc)[:200]}"}
            if not hdr:
                if new:
                    return {"ok": True, **new}
                return {"ok": False, "error": "not_found",
                        "message": f"No BAdI definition '{badi}', classic or new-style, in this system. "
                                   f"adt_find_enhancement(words=...) searches by what it is for."}
            inter = _q(f"SELECT inter_name FROM sxs_inter WHERE exit_name = '{badi}'", 2)
            impls = _q(f"SELECT imp_name, flt_val FROM sxc_exit WHERE exit_name = '{badi}'", 1000)

            implementations = []
            for row in impls[:max_implementations]:
                imp = (row[0] or '').strip()
                if not imp:
                    continue
                imp_e = _e(imp)
                attr = _q(f"SELECT active FROM sxc_attr WHERE imp_name = '{imp_e}'", 2)
                cls = _q(f"SELECT imp_class FROM sxc_class WHERE imp_name = '{imp_e}'", 2)
                implementations.append({
                    "impl_name": imp,
                    "impl_class": (cls[0][0] or '').strip() if cls and cls[0] else '',
                    "active": bool(attr and attr[0] and (attr[0][0] or '').strip() == 'X'),
                    "filter_value": (row[1] or '').strip() if len(row) > 1 else '',
                })

        h = (hdr[0] + [None] * 6)[:6]
        return {"ok": True, "badi_definition": badi, "style": "classic",
                # Migrated to an enhancement spot: its live implementations are usually there.
                **({"new_style": new} if new else {}),
                "interface": (inter[0][0] or '').strip() if inter and inter[0] else '',
                "internal": (h[1] or '').strip() == 'X',
                "multi_use": (h[2] or '').strip() == 'X',
                "filter_dependent": bool((h[3] or '').strip()),
                "package": (h[4] or '').strip(),
                "migrated_enhancement_spot": (h[5] or '').strip(),
                "implementation_count": len(impls),
                "implementations": implementations,
                "truncated": len(impls) > max_implementations}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_find_enhancement(target: str = "", words: str = "", max_results: int = 12) -> dict:
    """Where can custom logic be added? BAdIs (new-style and classic) and customer exits,
    ranked — READ-ONLY. `target`: transaction, program, function group, class or package.
    `words`: what it should do, in ENGLISH, comma-separated ("check, post"; a term may be a
    phrase: "goods receipt") — SAP's texts are searched. Give either or both.

    Ranking: called in the target's own program (SAP's cross-reference), then same package,
    then text match; each word found in the name, text or a method adds to it. Each candidate
    carries `why`, `interface` with its `methods`, `matching_methods`, how many implementations
    are active and the customer's own by name. SAP-internal BAdIs are left out by name (SAP
    refuses an implementation). `not_searched` says what else exists: check it before
    answering "there is no BAdI"."""
    try:
        import enhancement_finder
        client = _get_client()
        with _quiet():
            return enhancement_finder.find(client.adt_client._table_rows, target, words, max_results)
    except Exception as exc:
        return _err(exc)


_JOB_STATUS = {"A": "aborted", "F": "finished", "R": "active", "S": "released",
               "P": "scheduled", "Y": "ready", "Z": "put active", "X": "unknown"}


@mcp.tool()
def adt_jobs(job_name: str = "*", user: str = "", status: str = "", days: int = 1,
             max_rows: int = 50, steps: bool = True) -> dict:
    """Background jobs (SM37) — READ-ONLY: job name, status, start/end, scheduler, and
    (steps=true) each step's program, variant and run-as user.

    job_name: SAP pattern, `*` and `+` allowed (ZFI_*). user: the scheduler (SDLUNAME).
    status: any of aborted, finished, active, released, scheduled, ready (comma-separated),
    or the SAP letters A F R S P Y. days: how far back the start date goes (1 = since
    yesterday). The first move when "the job failed": an aborted job's step names the
    program, and adt_dumps in the same window usually holds the dump. Spool content is
    not read here. Idea from vibing-steampunk (MIT); the code is the kit's own.
    """
    import datetime
    try:
        client = _get_client()
        esc = lambda v: str(v or "").upper().replace("'", "''")  # noqa: E731
        since = (datetime.date.today() - datetime.timedelta(days=max(0, int(days)))).strftime("%Y%m%d")
        where = [f"( strtdate >= '{since}' OR sdlstrtdt >= '{since}' )"]
        pat = esc(job_name or "*").replace("*", "%").replace("+", "_")
        if pat and pat != "%":
            where.append(f"jobname LIKE '{pat}'")
        if user:
            where.append(f"sdluname = '{esc(user)}'")
        if status:
            back = {v: k for k, v in _JOB_STATUS.items()}
            letters = []
            for s in status.split(","):
                s = s.strip().lower()
                if s:
                    letters.append(back.get(s, s.upper()[:1]))
            where.append("status IN (" + ", ".join(f"'{esc(x)}'" for x in letters) + ")")
        # One clause per line: data preview cuts long lines, and a literal cut in two is
        # "Literals across more than one line are not allowed".
        nl = "\n"
        sql = ("SELECT jobname, jobcount, status, sdluname, sdlstrtdt, sdlstrttm," + nl
               + "strtdate, strttime, enddate, endtime FROM tbtco" + nl
               + "WHERE " + (nl + "AND ").join(where) + nl
               + "ORDER BY strtdate DESCENDING, strttime DESCENDING, sdlstrtdt DESCENDING")
        with _quiet():
            res = client.run_sql_query(sql, max(1, min(int(max_rows), 500))) or {}
        cols = ["job", "count", "status", "scheduled_by", "planned_date", "planned_time",
                "start_date", "start_time", "end_date", "end_time"]
        jobs = []
        for row in res.get("data", []) or []:
            j = dict(zip(cols, row))
            j["status"] = _JOB_STATUS.get(str(j.get("status") or ""), j.get("status"))
            jobs.append(j)
        if steps and jobs:
            by = {}
            todo = [jobs[start:start + 50] for start in range(0, len(jobs), 50)]   # a WHERE of 50 keys at a time
            while todo:
                part = todo.pop(0)
                keys = (nl + "OR ").join(
                    f"( jobname = '{esc(j['job'])}' AND jobcount = '{esc(j['count'])}' )" for j in part)
                try:
                    with _quiet():
                        sres = client.run_sql_query(
                            "SELECT jobname, jobcount, stepcount, progname, variant, authcknam" + nl
                            + "FROM tbtcp" + nl + "WHERE " + keys, 1000) or {}
                except Exception as exc:
                    # 2026-12-26, live on S25: SAP refused a long WHERE ("only one SELECT statement is allowed")
                    # that it takes in halves; it depends on the names in it. One key alone has to work.
                    if len(part) == 1 or getattr(exc, "status_code", None) != 400:
                        raise
                    half = len(part) // 2
                    todo[:0] = [part[:half], part[half:]]
                    continue
                for r in sres.get("data", []) or []:
                    by.setdefault((r[0], r[1]), []).append(
                        {"step": str(r[2] or "").strip(), "program": r[3], "variant": r[4], "run_as": r[5]})
            for j in jobs:
                j["steps"] = sorted(by.get((j["job"], j["count"]), []),
                                    key=lambda x: int(x["step"] or 0) if str(x["step"]).isdigit() else 0)
        return {"ok": True, "count": len(jobs), "since": since, "jobs": jobs,
                "truncated": len(jobs) >= max(1, min(int(max_rows), 500))}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_runtime_errors(kind: str, key: str = "", name: str = "", user: str = "", text: str = "",
                       days: int = 2, max_rows: int = 50) -> dict:
    """Run-time failures that leave no short dump — READ-ONLY. `kind`:
    idoc    failed and waiting IDocs with the message SAP recorded (WE02)
    queue   tRFC / qRFC entries that did not go through, grouped with a count (SM58, SMQ1, SMQ2)
    update  unfinished or failed update tasks and the module that failed (SM13)
    applog  application logs holding errors (SLG1)
    odata   SAP Gateway errors: service, request, user (/IWFND/ERROR_LOG)

    Without `key`: the list, newest first, over the last `days` days. With `key` (an entry's
    own `key`, or an IDoc / log number): that one in detail — status history, messages, error
    context. `name` narrows by what the kind is about, `*` allowed: message type (idoc),
    function module (queue), transaction or program (update), log object or OBJECT/SUBOBJECT
    (applog), service (odata). `user` narrows by user, `text` by the application log's external ID.
    Messages can hold business data: quote what the analysis needs, nothing more."""
    try:
        import runtime_errors
        client = _get_client()
        lib = client.adt_client
        with _quiet():
            return runtime_errors.read(
                kind, lib._table_rows,
                lambda path: lib._stateless_request("GET", f"{lib.url}{path}", headers=lib._get_headers("*/*")),
                key=key, name=name, user=user, text=text, days=days, max_rows=max_rows)
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def adt_dumps(max_results: int = 10, dump: str = "", sections: str = "",
              max_chars: int = 6000, group: bool = False, new_hours: int = 24) -> dict:
    """ABAP short dumps (ST22) over ADT — READ-ONLY.

    Without `dump`: the recent dumps. Each entry: title (short text), user, date,
    categories (runtime error, program), and `dump`, the link to its text.
    With `dump` (that link): the dump itself, split into ST22 chapters. By default the
    ones a diagnosis needs — Short Text, What happened?, Error analysis, How to correct
    the error, Information on where terminated, Source Code Extract, Active Calls/Events —
    plus the header (runtime error, exception, program, date). `available` lists every
    chapter with its size; pass `sections` (comma-separated titles, e.g. "Chosen
    variables") for others. Chapters over `max_chars` are cut and named in `truncated`.
    group=True: one row per (runtime error, program) -- count, users, first, last, the
    newest dump's link -- most frequent first, and `new` when the group's first dump in
    the list is within `new_hours`. Grouping asks for max(max_results, 200) dumps so a
    recurring problem is not mistaken for a new one (NS4 answers at most 100); `window`
    says which period was read, and "new" is relative to it.
    Dump text can hold field values: treat it as business data."""
    try:
        client = _get_client()
        with _quiet():
            if dump:
                wanted = [s for s in (sections or "").split(",") if s.strip()] or None
                return client.adt_client.get_runtime_dump(dump, wanted, max_chars)
            n = max(int(max_results or 10), 200) if group else max_results
            res = client.adt_client.list_runtime_dumps(max_results=n)
        if not isinstance(res, dict):
            return {"ok": False, "error": "no_result"}
        if group and res.get("ok"):
            import sap_adt_lib as L
            rows = L.group_dumps(res.get("dumps") or [], new_hours=new_hours)
            dates = sorted(d.get("date", "") for d in res.get("dumps") or [] if d.get("date"))
            return {"ok": True, "dumps_read": res.get("count", 0),
                    "window": {"from": dates[0] if dates else "", "to": dates[-1] if dates else ""},
                    "groups": rows, "new_groups": sum(1 for r in rows if r["new"])}
        return res
    except Exception as exc:
        return _err(exc)


# ---------------------------------------------------------------------------
# Optional local HTTP transport (Option B).
# For agents/clients that CANNOT speak stdio MCP (e.g. aXet.code with only a
# `fetch` tool). Because this runs in the SAME long-lived process, it reuses the
# SAME persistent SAPClient (_get_client singleton) => same requests.Session,
# sap-contextid cookie, CSRF token and lock handles across every HTTP call =>
# lock/push/activate/unlock share one SAP session => NO ghost transports, same
# as stdio MCP. Single-user, localhost-only by default. This is NOT multi-tenant:
# one .conn_adt, one client, calls serialized. Every guardrail / auth latch /
# error hint applies because it calls the exact same tool functions.
#   Run:   python adt_mcp_server.py --http [--host 127.0.0.1] [--port 8787]
#   Call:  POST http://127.0.0.1:8787/tool/adt_sql   body: {"query":"..."}
#          GET  http://127.0.0.1:8787/tools           (names + JSON schemas)
#          GET  http://127.0.0.1:8787/health
#
# SECURITY POSTURE (hardened 2026-07-29 after external review).
# This surface can create, push, activate and DELETE objects, and mutate CTS, using
# the credentials in .conn_adt. Loopback is a routing boundary, not an authorization
# one: any other process running as this user, and any web page the user visits, can
# reach 127.0.0.1. So authentication is ON by default and the server generates a
# token if the operator did not set one.
#   ABAP_HTTP_TOKEN=<t>        use this bearer token
#   (unset)                    a random token is generated and printed to stderr
#   ABAP_HTTP_ALLOW_NO_AUTH=1  run with NO authentication (loopback only; refused
#                              on any other bind). Escape hatch for existing local
#                              setups — it is loudly warned about and it is a
#                              deliberate downgrade, not a supported default.
# A non-loopback bind ALWAYS requires a token; bearer tokens travel in cleartext
# over plain HTTP, so put a TLS-terminating authenticating proxy in front of it.
#
# Known limitations, deliberately not "fixed" here (documented so they are not
# mistaken for oversights): one process owns one SAP session, so this is
# single-user and not multi-tenant; a client disconnect or timeout does NOT cancel
# an in-flight SAP operation; and per-call serialization does not give one caller
# ownership of a multi-call lock/push/activate/unlock workflow.
# ---------------------------------------------------------------------------
import hmac as _hmac
import json as _json
import secrets as _secrets
import threading as _threading
import time as _time

_HTTP_CALL_LOCK = _threading.Lock()  # serialize tool calls: ONE SAPClient session
# Which call holds the lock, so a refused caller can say what it is waiting for.
_HTTP_RUNNING: dict = {}

# 1 MiB. Tool arguments are source code at worst; anything larger is a mistake or a
# way to make the server allocate for free.
_HTTP_MAX_BODY = 1 * 1024 * 1024


def _http_is_loopback(host: str) -> bool:
    """True only for addresses that cannot be reached from another machine."""
    import ipaddress
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False  # a name we cannot resolve to loopback is treated as remote


def _http_audit(event: dict) -> None:
    """One structured JSON line per request, to stderr and optionally to a file.

    There was previously NO request log at all on a surface that can change a
    customer's SAP system: `log_message` is suppressed, so nothing recorded who
    called what. SAP's own logs show the ADT user, which is the same for every
    caller, so they cannot answer "which client did this" or "was it retried".

    Arguments are recorded by KEY ONLY. Values routinely carry ABAP source, SQL
    text and business data; naming the keys is enough to reconstruct what was
    invoked without turning the audit trail into a second copy of the payload.
    Set ABAP_HTTP_AUDIT=<path> to also append to a file — stderr alone is lost when
    the server is started detached, which is exactly how the skills start it.
    """
    line = _json.dumps(event, ensure_ascii=False, sort_keys=True)
    sys.stderr.write(f"[adt-audit] {line}\n")
    sys.stderr.flush()
    path = os.getenv("ABAP_HTTP_AUDIT", "").strip()
    if path:
        try:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError as exc:
            sys.stderr.write(f"[adt-audit] WARNING: cannot write {path}: {exc}\n")


def _http_tool_specs():
    """Map tool name -> {fn, schema, description} for every registered MCP tool.

    Tool name == function name, and @mcp.tool() leaves the plain function as a
    module global, so the HTTP layer dispatches to the identical callable the
    stdio path uses (all guardrails/latch/hints included, zero duplication).
    """
    import asyncio
    mod = sys.modules[__name__]
    try:
        tools = asyncio.run(mcp.list_tools())
    except Exception:
        tm = getattr(mcp, "_tool_manager", None)
        tools = list(getattr(tm, "_tools", {}).values()) if tm else []
    specs = {}
    for t in tools:
        name = getattr(t, "name", None)
        fn = getattr(mod, name, None) if name else None
        if callable(fn):
            specs[name] = {
                "fn": fn,
                "schema": getattr(t, "inputSchema", None),
                "description": (getattr(t, "description", "") or "").split("\n")[0],
            }
    return specs


def run_http(host: str = "127.0.0.1", port: int = 8787) -> None:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    specs = _http_tool_specs()
    local = _http_is_loopback(host)
    token = os.getenv("ABAP_HTTP_TOKEN", "").strip()
    allow_no_auth = os.getenv("ABAP_HTTP_ALLOW_NO_AUTH", "").strip() == "1"

    # --- authentication is decided BEFORE the socket is opened -----------------
    # A warning does not stop anything. A write-capable SAP surface bound off
    # loopback with no token is not a configuration to warn about, so it refuses.
    if not local and not token:
        raise SystemExit(
            "[adt-http] REFUSING to start: binding to a non-loopback address "
            f"({host}) exposes SAP write operations to the network.\n"
            "  Set ABAP_HTTP_TOKEN=<secret> and front it with a TLS-terminating "
            "authenticating proxy — a bearer token over plain HTTP travels in "
            "cleartext.\n"
            "  For local use, bind 127.0.0.1 instead.\n")
    if not local and allow_no_auth:
        raise SystemExit(
            "[adt-http] REFUSING to start: ABAP_HTTP_ALLOW_NO_AUTH is loopback-only.\n")
    generated = False
    if not token and not allow_no_auth:
        token = _secrets.token_urlsafe(32)
        generated = True

    # Host values this listener will answer to. A DNS name that resolves to
    # 127.0.0.1 is how a remote page reaches a loopback service; checking Host
    # closes that off, because the browser sends the attacker's name, not ours.
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}",
                     f"{host}:{port}"} if local else {f"{host}:{port}"}

    class _Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send(self, code, obj, extra_headers=None):
            body = _json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            # No CORS headers, ever: a browser must not be able to read a reply
            # from this server, and adding them is the one change that would let it.
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _auth_ok(self):
            if not token:
                return True  # ABAP_HTTP_ALLOW_NO_AUTH, loopback only
            supplied = self.headers.get("Authorization", "")
            return _hmac.compare_digest(supplied, f"Bearer {token}")

        def _host_ok(self):
            values = self.headers.get_all("Host") or []
            return len(values) == 1 and values[0].strip().lower() in allowed_hosts

        def _guard(self):
            """Checks common to every request. Returns True when it already replied."""
            if not self._host_ok():
                self.close_connection = True
                self._send(421, {"ok": False, "error": "misdirected_request",
                                 "message": "Host header does not match this listener"})
                return True
            if not self._auth_ok():
                self._send(401, {"ok": False, "error": "unauthorized"},
                           {"WWW-Authenticate": "Bearer"})
                return True
            return False

        def log_message(self, *a):  # per-request noise off; _http_audit is the record
            pass

        def do_GET(self):
            if self._guard():
                return
            if self.path in ("/", "/health"):
                return self._send(200, {"ok": True, "server": "sap-consultant-sap-adt-http",
                                        "auth": "none" if not token else "bearer",
                                        "busy": _HTTP_CALL_LOCK.locked(),
                                        "approval": _APPROVAL_ASKS,   # this server's writes ask in AXET Studio
                                        "tool_count": len(specs), "tools": sorted(specs)})
            if self.path == "/tools":
                return self._send(200, {"ok": True, "tools": [
                    {"name": n, "description": s["description"], "schema": s["schema"]}
                    for n, s in sorted(specs.items())]})
            return self._send(404, {"ok": False, "error": "not_found"})

        def _read_body(self):
            """Bounded, strictly-framed JSON object. Raises ValueError with a reason."""
            if self.headers.get("Transfer-Encoding"):
                raise ValueError("chunked transfer-encoding is not accepted")
            # A cross-origin form/text POST cannot set this header without a
            # preflight, which is never answered — so requiring it exactly closes
            # off the no-preflight browser POST.
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                raise ValueError("Content-Type must be application/json")
            values = self.headers.get_all("Content-Length") or []
            if len(values) != 1:
                raise ValueError("exactly one Content-Length header is required")
            try:
                clen = int(values[0])
            except ValueError:
                raise ValueError("Content-Length is not an integer")
            if clen < 0 or clen > _HTTP_MAX_BODY:
                raise ValueError(f"body must be 0..{_HTTP_MAX_BODY} bytes")
            raw = self.rfile.read(clen) if clen else b""
            if len(raw) != clen:
                raise ValueError("body shorter than Content-Length")
            kwargs = _json.loads(raw.decode("utf-8")) if raw else {}
            if not isinstance(kwargs, dict):
                raise ValueError("body must be a JSON object of kwargs")
            return kwargs

        def do_POST(self):
            if self._guard():
                return
            if not self.path.startswith("/tool/"):
                return self._send(404, {"ok": False, "error": "not_found",
                                        "message": "use POST /tool/<name>"})
            name = self.path[len("/tool/"):].strip("/")
            spec = specs.get(name)
            if not spec:
                # A tool that is one environment variable away is not the same
                # thing as a tool that does not exist, and both used to answer
                # "unknown_tool". On the read-only surface adt_sql, adt_unit_test
                # and adt_dumps are gated, not removed -- the server says so on
                # its own stderr and the HTTP caller never saw it, so an agent
                # read "no such tool" and gave up on something it could have had.
                gate = (globals().get("_HTTP_GATED_TOOLS") or {}).get(name)
                if gate:
                    # Pinned by the workspace (QA, customer production) is a different
                    # answer from merely closed: opening it is not on offer here, and an
                    # agent told to "set the variable and restart" asked the consultant
                    # for a restart that would have come back shut (2026-11-14).
                    if gate.get("pinned"):
                        return self._send(403, {
                            "ok": False, "error": "tool_gated_pinned",
                            "message": (f"{name} is CLOSED FOR THIS WORKSPACE and cannot be "
                                        f"opened here: the project pins {gate['var']} shut "
                                        f"because {gate['why']}. Do not restart the server "
                                        f"and do not offer to -- it would come back closed. "
                                        f"Say so and go on without this tool."),
                            "env_var": gate["var"], "pinned": True})
                    return self._send(403, {
                        "ok": False, "error": "tool_gated",
                        "message": (f"{name} exists on this surface but is closed. "
                                    f"It is not registered because {gate['why']}. "
                                    f"Opening it is the person's decision, not yours: "
                                    f"{gate['var']}=true (exactly that string) must be set "
                                    f"before the server starts. Ask; never restart it "
                                    f"yourself."),
                        "env_var": gate["var"], "pinned": False})
                return self._send(404, {"ok": False, "error": "unknown_tool",
                                        "message": f"no tool {name!r}; GET /tools for the list"})
            try:
                kwargs = self._read_body()
            except ValueError as exc:
                return self._send(400, {"ok": False, "error": "bad_request",
                                        "message": str(exc)})
            except Exception as exc:
                return self._send(400, {"ok": False, "error": "bad_request",
                                        "message": str(exc)})

            # Never queue. A blocked caller times out, gives up, and retries — while
            # its first call is STILL running against SAP. For a push/activate that
            # means the retry mutates state the abandoned call is mid-way through
            # changing. Refusing immediately keeps the failure legible.
            if not _HTTP_CALL_LOCK.acquire(blocking=False):
                _http_audit({"event": "busy", "tool": name, "client": self.client_address[0]})
                running = dict(_HTTP_RUNNING)
                return self._send(503, {
                    "ok": False, "error": "sap_session_busy",
                    "message": ("another call owns the SAP session; this server is "
                                "single-session by design. Retry when it is free."),
                    "running": running.get("tool", ""),
                    "running_s": int(_time.time() - running["since"]) if running.get("since") else 0},
                    {"Retry-After": "2"})
            started = _time.time()
            _HTTP_RUNNING.update({"tool": name, "since": started})
            try:
                import approval_gate as _ag
                _ag.set_peer(self.client_address[1], self.server.server_address[1],
                             self.headers.get("X-Axet-Studio-Run") == "1")
                result = spec["fn"](**kwargs)
                status = "ok"
            except TypeError as exc:
                _http_audit({"event": "call", "tool": name, "outcome": "bad_args",
                             "client": self.client_address[0],
                             "arg_keys": sorted(kwargs)})
                return self._send(400, {"ok": False, "error": "bad_args",
                                        "message": str(exc)})
            except ToolFailure as exc:
                # A tool that failed on its own terms, not an exception from SAP.
                # `_tool_reporting_failures` raises this so the MCP transport can mark
                # the response isError -- stdio MCP has an error channel and should use
                # it. This transport does not: the caller is a non-MCP client that reads
                # the JSON body and nothing else, so here the payload IS the channel and
                # it must arrive whole.
                #
                # Falling through to the generic handler below would flatten it: the
                # class matches none of _err's SAP exception types, so `error` came back
                # "unexpected" while the real code, the hint and error_source sat
                # stringified inside `message`. An aXet agent reading result["error"]
                # got "unexpected" for every failure the engine had carefully described.
                status = "failure"
                try:
                    result = _json.loads(str(exc))
                except Exception:
                    result = {"ok": False, "error": "tool_failure", "message": str(exc)}
            except Exception as exc:
                status = "exception"
                try:
                    result = _err(exc)
                except Exception:
                    result = {"ok": False, "error": "tool_exception", "message": str(exc)}
            finally:
                _HTTP_RUNNING.clear()
                _HTTP_CALL_LOCK.release()
            # Values would put ABAP source, SQL text and business data in the log.
            _http_audit({"event": "call", "tool": name, "outcome": status,
                         "client": self.client_address[0], "arg_keys": sorted(kwargs),
                         "duration_ms": int((_time.time() - started) * 1000)})
            return self._send(200, result if isinstance(result, dict)
                              else {"ok": True, "result": result})

    srv = ThreadingHTTPServer((host, port), _Handler)
    if token and generated:
        auth_line = ("[adt-http] auth: GENERATED bearer token (no ABAP_HTTP_TOKEN was "
                     f"set) — send:\n[adt-http]   Authorization: Bearer {token}\n")
    elif token:
        auth_line = "[adt-http] auth: bearer token from ABAP_HTTP_TOKEN\n"
    else:
        auth_line = ("[adt-http] !! auth: NONE (ABAP_HTTP_ALLOW_NO_AUTH=1). Any local "
                     "process or web page can drive SAP writes through this port.\n")
    sys.stderr.write(
        f"[adt-http] listening on http://{host}:{port}  ({len(specs)} tools)\n"
        + auth_line
        + "[adt-http] GET /tools  |  POST /tool/<name> with JSON kwargs\n")
    sys.stderr.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        # Stop accepting first, then let an in-flight call finish. Killing the
        # process mid-push is how locks and half-written transports are stranded —
        # the same failure we avoid by holding one session, one layer up.
        srv.shutdown()
        if _HTTP_CALL_LOCK.acquire(timeout=180):
            _HTTP_CALL_LOCK.release()
        else:
            sys.stderr.write("[adt-http] WARNING: a SAP call was still running at "
                             "shutdown; check for stranded locks/transports.\n")
        srv.server_close()


def main():
    import argparse
    ap = argparse.ArgumentParser(add_help=False, description="sap-consultant SAP ADT server")
    ap.add_argument("--http", action="store_true",
                    help="Run a local HTTP transport instead of stdio MCP (for non-MCP clients)")
    ap.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default localhost)")
    ap.add_argument("--port", type=int, default=8787, help="HTTP port (default 8787)")
    args, _unknown = ap.parse_known_args()
    if args.http:
        run_http(args.host, args.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
