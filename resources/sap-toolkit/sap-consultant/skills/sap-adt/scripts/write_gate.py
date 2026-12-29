#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The engine's ONE write gate: which tool changes SAP, and the check every call passes.

Until 2026-11-20 the read-only (ADT_READONLY) and DEV-only (tier) checks lived in
guardrails.require_writable(), and each write tool had to remember to call it. 16 of
34 write tools did not -- adt_create_domain went tool -> SAPClient -> sap_adt_lib
without a check anywhere, and so did adt_activate, adt_clear_lock, adt_message_class
and twelve others. What kept a QA or production system safe was the installer never
putting sap-adt into such a workspace, which is a distribution rule, not code.

So the classification lives HERE, once, and adt_mcp_server's tool wrapper
(`_tool_reporting_failures`, the decorator every @mcp.tool passes through) asks
`refusal()` before a tool body runs. The stdio MCP path and the local HTTP server
(adt_call.py) both call that wrapped function, so neither can reach a body without
the gate. The per-tool require_writable() calls stay: defence in depth, and the
mode-dependent tools still need them to decide what a read may do on the way.

Every registered tool is in exactly one of:

  READ   reads SAP or the engine; changes no repository object, lock or request.
  LOCAL  changes only this process's own state (nothing is sent that writes).
  WRITE  changes SAP: create, push, activate, delete, lock release, transport
         create / remove / delete, CUA / screen / form generation.
  MODE   one name, read or write by argument. A predicate decides per call, built
         on the tool's OWN list of writing modes where it has one, so the two can
         never disagree; an unknown mode counts as a write (fail closed).

A tool registered without a class is treated as WRITE at call time, and
scripts/test_adt_engine.py fails on it: a human decides, the gate does not guess.
"""
from __future__ import annotations

import inspect
import os
import re
import sys
from pathlib import Path

READ = frozenset({
    "ping", "adt_capabilities", "adt_doctor", "adt_logon",
    "adt_sql",                 # SELECT through ADT's data preview; SAP allows no DML there
    "adt_list_transports", "adt_transport_status", "adt_transport_check",
    "adt_transport_diff", "adt_check_scatter",
    "adt_get_source", "adt_list_package", "adt_where_used", "adt_text_elements",
    "adt_find_definition", "adt_include_main_programs",
    "adt_deletion_check",      # SAP's "may this be deleted?" -- answers, deletes nothing
    "adt_service_binding_status",
    "adt_odata",               # GET on /sap/opu/odata(4)/ only; the client refuses any other path
    "adt_spool_list", "adt_spool_read", "adt_jobs", "adt_dumps",
    "adt_runtime_errors",      # failed IDocs, RFC queues, updates, SLG1, Gateway log: reads only
    "adt_syntax_check",        # a check run since 2026-10-27; it no longer activates
    "adt_atc_check",
    # Executes the object's test classes. Changes no object, which is why it is not
    # WRITE; the read-only surface still gates it because a badly isolated test can
    # commit. That is a data question, not a repository write.
    "adt_unit_test",
    "adt_search", "adt_code_search", "adt_revisions", "adt_revision_diff",
    "adt_inactive_objects", "adt_badi_discovery", "adt_find_enhancement",
})

# Pins the transport later writes default to. Held in process memory only; the
# validation reads E070. The write that uses the pin passes the gate on its own.
LOCAL = frozenset({"adt_set_transport"})

WRITE = frozenset({
    "adt_push", "adt_edit_source", "adt_edit_method", "adt_write_class_include",
    "adt_write_text_elements", "adt_write_function_module", "adt_set_description",
    "adt_write_function_group_include",
    "adt_create", "adt_create_ddic_shell", "adt_create_domain", "adt_create_data_element",
    "adt_create_table_type", "adt_create_type_group", "adt_create_lock_object",
    "adt_create_function_group", "adt_create_cds_view", "adt_create_metadata_extension",
    "adt_create_access_control", "adt_create_behavior_definition",
    "adt_create_service_definition", "adt_create_service_binding",
    "adt_publish_service_binding", "adt_unpublish_service_binding",
    "adt_create_package", "adt_activate",
    # The preview (no confirm/force) only reads, but it exists to lead to the
    # delete; adt_deletion_check is the read. delete_transport's own client
    # method already refused the preview on a read-only connection.
    "adt_delete_object", "adt_delete_transport",
    "adt_clear_lock",          # releases an ENQUEUE lock on the system
    "adt_create_transport", "adt_remove_from_transport", "adt_add_transport_task",
})


def _upper(value, default: str) -> str:
    return str(value if value not in (None, "") else default).strip().upper()


def _sibling(skill: str) -> Path:
    return Path(__file__).resolve().parents[2] / skill / "scripts"


def _import_sibling(skill: str, module: str):
    path = str(_sibling(skill))
    if path not in sys.path:
        sys.path.insert(0, path)
    return __import__(module)


def _screen_writes(args: dict) -> bool:
    mode = _upper(args.get("mode"), "WRITE")
    try:
        tool = _import_sibling("screen-gen", "screen_tool")
        return mode in tool.WRITING_MODES or mode not in tool.MODES  # unknown = write
    except Exception:  # noqa: BLE001 -- without its mode list, every mode is a write
        return True


def _adobe_writes(args: dict) -> bool:
    # adobe_tool's own lists: INSTALL and the generator's writing modes write; READ,
    # STATUS, GET_*, RTTI_DEBUG, CHECK and RENDER (ADS renders, nothing is stored) do
    # not -- and on a read-only connection those never install a missing FM either.
    mode = _upper(args.get("mode"), "WRITE")
    try:
        tool = _import_sibling("adobe-gen", "adobe_tool")
        return mode in tool.WRITING_MODES or mode not in tool.MODES  # unknown = write
    except Exception:  # noqa: BLE001 -- without its mode list, every mode is a write
        return True


def _message_class_writes(args: dict) -> bool:
    # read | create | write; anything else is answered "bad_action" by the tool
    # on a writable system and refused here on a read-only one.
    return str(args.get("action") or "read").strip().lower() != "read"


def _leftover_sessions_writes(args: dict) -> bool:
    # close=True ends SAP sessions and so releases their locks, the same class of
    # change as adt_clear_lock; close=False only lists them.
    return bool(args.get("close", True))


MODE = {
    "adt_generate_screen": _screen_writes,
    "adt_generate_adobe": _adobe_writes,
    "adt_message_class": _message_class_writes,
    "adt_leftover_sessions": _leftover_sessions_writes,
}

# Tools whose object must be the customer's (Z/Y, or a namespace the project opened) and that
# reach SAP without asking anywhere below: {tool: (argument that carries the name, what it is)}.
# The two function-group tools are judged by their GROUP: an include is named LZ..., and a
# module of a Z group may be called CONVERSION_EXIT_... . Found 2026-12-22: "create data element
# MATNR" rewrote SAP's own data element, because an existing one is written, not refused.
CUSTOMER_OBJECT = {
    "adt_write_function_module": ("function_group", "function group"),
    "adt_write_function_group_include": ("function_group", "function group"),
    "adt_create_function_group": ("name", "function group"),
    "adt_create_data_element": ("name", "data element"),
    "adt_create_table_type": ("name", "table type"),
    "adt_message_class": ("name", "message class"),
}

CLASSES = {"READ": READ, "LOCAL": LOCAL, "WRITE": WRITE, "MODE": frozenset(MODE)}


def classify(name: str) -> str | None:
    """READ / LOCAL / WRITE / MODE, or None for a tool nobody classified."""
    for label, names in CLASSES.items():
        if name in names:
            return label
    return None


def _bound_arguments(fn, args: tuple, kwargs: dict) -> dict | None:
    """The call's arguments with the tool's defaults filled in, or None if they do not bind."""
    try:
        bound = inspect.signature(fn).bind(*args, **kwargs)
    except (TypeError, ValueError):
        return None
    bound.apply_defaults()
    return dict(bound.arguments)


def writes(name: str, fn=None, args: tuple = (), kwargs: dict | None = None) -> bool:
    """Would this call change SAP? Unclassified and unbindable calls count as writes."""
    label = classify(name)
    if label in ("READ", "LOCAL"):
        return False
    if label == "MODE":
        bound = _bound_arguments(fn, args, kwargs or {}) if fn is not None else dict(kwargs or {})
        return True if bound is None else bool(MODE[name](bound))
    return True  # WRITE, or nobody decided


def _apply_project_dir() -> None:
    """Point .conn_adt discovery at ADT_CWD before the tier is read.

    _get_client() does this on the first SAP call, but the gate runs BEFORE the tool
    body -- so a write as the very first call would otherwise read the tier from
    whatever folder the generic search lands on.
    """
    cwd = os.getenv("ADT_CWD")
    if not cwd:
        return
    try:
        import sap_adt_lib
        if getattr(sap_adt_lib, "_explicit_working_dir", None) is None:
            sap_adt_lib.set_explicit_working_dir(cwd)
    except Exception:  # noqa: BLE001 -- the tier read below falls back on its own
        pass


def standard_object_refusal(name: str, fn=None, args: tuple = (),
                            kwargs: dict | None = None) -> dict | None:
    """The refusal when a CUSTOMER_OBJECT tool names one of SAP's own objects, else None."""
    if name not in CUSTOMER_OBJECT:
        return None
    from guardrails import GuardrailViolation, require_customer_namespace
    arg, what = CUSTOMER_OBJECT[name]
    bound = _bound_arguments(fn, args, kwargs or {}) if fn is not None else dict(kwargs or {})
    if bound is None:
        return None  # the call itself fails on its arguments, before anything is sent
    try:
        require_customer_namespace(str(bound.get(arg) or "").strip(), what=what)
    except GuardrailViolation as gv:
        out = gv.as_dict()
        out.update({"tool": name, "gate": "central", "sent": False})
        return out
    return None


# The writers of an existing object's source: PLAN(name, arguments) -> (refusal or None, plan or
# None), set by the server (foreign_task.plan through its SAP session). It only reads.
PLAN_TOOLS = frozenset({"adt_push", "adt_edit_source", "adt_edit_method", "adt_write_class_include",
                        "adt_write_function_module"})
PLAN = None


def opens_task(name: str, bound: dict) -> bool:
    """Is this a call whose request is looked up before the question, and in which the person's
    task may be opened after the yes: a source writer, or (2026-12-26) one that makes a new object."""
    return name in PLAN_TOOLS or name == "adt_create_package" or _creates(name, bound)


def may_go_on(name: str, fn=None, args: tuple = (), kwargs: dict | None = None) -> bool:
    """False when refusal() will refuse this call for the system or SAP's own object. Reads files
    only: the server asks it before it looks up the request of a new object, so a read-only
    system is asked nothing and its own reason is the one given."""
    if not writes(name, fn, args, kwargs):
        return True
    from guardrails import _WRITABLE_TIERS, is_readonly, tier_and_source
    _apply_project_dir()
    return (not is_readonly() and tier_and_source()[0] in _WRITABLE_TIERS
            and standard_object_refusal(name, fn, args, kwargs) is None)


def refusal(name: str, fn=None, args: tuple = (), kwargs: dict | None = None) -> dict | None:
    """The refusal payload when this call would write on a read-only system, else None.

    Same shape as every per-tool refusal (GuardrailViolation.as_dict()), plus the
    tool's name and `sent: False`: nothing has gone to SAP when this answers.
    """
    if not writes(name, fn, args, kwargs):
        return None
    from guardrails import GuardrailViolation, require_writable
    _apply_project_dir()
    try:
        require_writable(what=name)
    except GuardrailViolation as gv:
        out = gv.as_dict()
        out.update({"tool": name, "gate": "central", "sent": False})
        return out
    standard = standard_object_refusal(name, fn, args, kwargs)
    if standard is not None:
        return standard
    ruled = code_rules_refusal(name, fn, args, kwargs) or tr_letters_refusal(name, fn, args, kwargs)
    if ruled is not None:
        return ruled
    # 2026-12-23: while AXET Studio has the project open, a person's yes in its window
    # (approval_gate.py). Last, so the person is asked only about a write that could go.
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import approval_gate
    bound = (_bound_arguments(fn, args, kwargs or {}) if fn is not None else None) or dict(kwargs or {})
    # 2026-12-25: which request and task the write goes to is known before the question, so the
    # window can show it, and a write that has no request yet asks for that instead.
    plan = None
    if PLAN is not None and opens_task(name, bound):
        no, plan = PLAN(name, bound)
        if no is not None:
            return {**no, "tool": name}
    return approval_gate.ask(name, bound, plan=plan)


# ------------------------------------------------------------ Turkish letters ----
# A text a user reads goes into SAP with its own letters: `Sözleşme`, never `Sozlesme`
# (sap-adt Critical Rule 4). It was prose only, and consultants kept finding `Sozlesme No`
# on buttons, messages and column headings (2026-12-15). Asked of every WRITE call when
# the text's language is Turkish: the call's `language`, else ADT_SAP_LANGUAGE. A system
# that cannot store the letters (a non-Unicode one) sets ADT_TR_LETTERS=off in .conn_adt.
_TR = {"TR", "T"}


def _tr_language(bound: dict) -> bool:
    lang = str(bound.get("language") or "").strip()
    if not lang:
        try:
            from guardrails import _conn_value
            lang = str(_conn_value("ADT_SAP_LANGUAGE") or "")
        except Exception:  # noqa: BLE001
            lang = os.getenv("ADT_SAP_LANGUAGE", "")
    return lang.strip().upper() in _TR


def _tr_check_off() -> bool:
    try:
        from guardrails import _conn_value
        value = _conn_value("ADT_TR_LETTERS")
    except Exception:  # noqa: BLE001
        value = os.getenv("ADT_TR_LETTERS")
    return str(value or "").strip().lower() == "off"


def tr_letters_refusal(name: str, fn=None, args: tuple = (), kwargs: dict | None = None) -> dict | None:
    """The refusal payload when a write would put a Turkish word without its letters into
    SAP (a description, message, text element, label, screen text or ABAP text literal)."""
    if not writes(name, fn, args, kwargs):
        return None
    bound = _bound_arguments(fn, args, kwargs or {}) if fn is not None else dict(kwargs or {})
    if not bound or not _tr_language(bound) or _tr_check_off():
        return None
    try:
        import tr_letters
    except Exception:  # noqa: BLE001 -- a missing module must not block every write
        return None
    found = [{"where": w, "written": x, "correct": r} for w, x, r in tr_letters.argument_findings(bound)]
    layout_file = bound.get("layout_file")
    if layout_file:
        try:
            text = Path(str(layout_file)).read_text(encoding="utf-8", errors="replace")
            found += [{"where": "layout_file", "written": x, "correct": r}
                      for x, r in tr_letters.findings(text)]
        except OSError:
            pass
    if name in SOURCE_TOOLS:
        src = _source_of(name, bound)
        if src is not None:
            found += [{"where": "source line %d" % n, "written": x, "correct": r}
                      for n, x, r in tr_letters.source_findings(src[0])]
    if not found:
        return None
    return {
        "ok": False,
        "error": "turkish_letters_missing",
        "message": (f"{len(found)} Turkish word(s) written without their letters; nothing was "
                    "sent. Texts a user reads go into SAP with their own letters (Sozlesme -> "
                    "the correct spelling below). Write them so and call again. A system that "
                    "cannot store them: ADT_TR_LETTERS=off in .conn_adt."),
        "findings": found[:40],
        "tool": name, "gate": "tr-letters", "sent": False,
    }


# ---------------------------------------------------------------- code rules ----
# The kit's ABAP coding rules (abap-code-checker/scripts/abap_rules.py) run here, on the
# source a tool is about to send, before anything reaches SAP (2026-11-22). Until then the
# agent was asked to run them; an agent that forgot still wrote. A BLOCKER refuses the
# call. A rule broken on purpose needs a person's yes (2026-12-16): the call carries
# `rule_exceptions` ({rule, line, reason, approved_by}) and every exception used is written to
# the project's docs/_Project/Rule-Exceptions/rule-exceptions.jsonl -- NOT into the code, where
# a customer reviewing the source met the kit's rule numbers and English excuses. SAP's own
# pseudo comments ("#EC CI_SEL_NESTED, "#EC CI_ALL_FIELDS_NEEDED, ##NO_HANDLER) still count,
# and a `"#Rnnn <reason>` already in a source still passes, so re-pushing old code works.
#
# tool -> (argument holding the source, is it a file path, is it the whole object)
SOURCE_TOOLS = {
    "adt_push": ("source_file", True, True),
    "adt_write_class_include": ("source_file", True, True),
    "adt_write_function_module": ("source_file", True, True),
    "adt_write_function_group_include": ("source_file", True, True),
    "adt_edit_source": ("new_string", False, False),
    "adt_edit_method": ("body", False, False),
}
# A fragment does not show what came before it: an emptiness check or a SORT may sit
# outside it, so the two rules that look backwards are left to the whole-object push.
_NEEDS_CONTEXT = {"R002", "R004"}
_ABAP_TYPES = {"class", "clas", "program", "prog", "report", "include", "incl", "interface",
               "intf", "function", "func", "fugr", "function_group", "function_module"}
_ALWAYS_ABAP = {"adt_write_class_include", "adt_write_function_module", "adt_edit_method",
                "adt_write_function_group_include"}


def _source_of(name: str, bound: dict) -> tuple[str, bool] | None:
    """(source text, whole object?) the tool will send, or None when it is not ABAP."""
    arg, is_file, whole = SOURCE_TOOLS[name]
    if name not in _ALWAYS_ABAP:
        kind = str(bound.get("object_type") or "class").strip().lower()
        if kind not in _ABAP_TYPES:
            return None          # CDS, BDEF, DDIC: other rules, other checks
    value = bound.get(arg)
    if not value:
        return None
    if is_file:
        try:
            value = Path(str(value)).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None          # the tool reports the unreadable file itself
    return str(value), whole


def _rule_log_path() -> Path | None:
    """Where each rule check is recorded: ADT_CODE_RULES_LOG, else the project's .axet-code/.

    Only an existing .axet-code folder is written into, so a server started anywhere else
    leaves no file behind. ADT_CODE_RULES_LOG=off records nothing.
    """
    env = os.environ.get("ADT_CODE_RULES_LOG", "").strip()
    if env.lower() == "off":
        return None
    if env:
        return Path(env)
    folder = Path.cwd() / ".axet-code"
    return folder / "code-rules.jsonl" if folder.is_dir() else None


def _log_rule_check(name: str, bound: dict, rows: list, rules) -> None:
    """One line per checked source: when, which tool and object, which rules fired.

    The source itself is never recorded, only rule ids, so the file says whether the gate
    earns its place (how often it refuses, and whether the next push of the same object
    passes) without holding customer code. A failure to write never touches the call.
    """
    path = _rule_log_path()
    if path is None:
        return
    import json
    import time
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "tool": name,
        "object": str(bound.get("name") or bound.get("class_name") or "").upper()[:60],
        "blockers": sorted({r[0] for r in rows if r[1] == rules.BLOCKER}),
        "warnings": sorted({r[0] for r in rows if r[1] != rules.BLOCKER}),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=True) + "\n")
    except OSError:
        pass                # the record is for measurement; it never blocks a write


def _rule_rows(name: str, fn=None, args: tuple = (), kwargs: dict | None = None):
    """(rows, rules module, bound arguments) for the source this call sends, or None when
    there is nothing to check (not a source tool, rules off, no checker, no source)."""
    if name not in SOURCE_TOOLS or os.environ.get("ADT_CODE_RULES", "").strip().lower() == "off":
        return None
    bound = _bound_arguments(fn, args, kwargs or {}) if fn is not None else dict(kwargs or {})
    if not bound:
        return None
    found = _source_of(name, bound)
    if found is None:
        return None
    text, whole = found
    try:
        rules = _import_sibling("abap-code-checker", "abap_rules")
    except Exception:       # noqa: BLE001 -- missing or broken checker: do not block writes
        return None
    try:
        rows = rules.check_text(text, fm_class_based=fm_is_class_based)
    except TypeError:       # an older checker beside a newer engine: no resolver
        rows = rules.check_text(text)
    rows = [r for r in rows if whole or r[0] not in _NEEDS_CONTEXT]
    used, ignored = [], []
    asked = bound.get("rule_exceptions")
    if asked and hasattr(rules, "apply_exceptions"):
        rows, used, ignored = rules.apply_exceptions(rows, asked if isinstance(asked, list) else [asked])
    return rows, rules, bound, used, ignored


def code_rules_refusal(name: str, fn=None, args: tuple = (), kwargs: dict | None = None) -> dict | None:
    """The refusal payload when the source this call sends breaks a BLOCKER rule, else None.

    Fails open when the checker is not installed beside this skill (a role without
    abap-code-checker) or ADT_CODE_RULES=off: the rules are a quality gate, the
    read-only gate above is the safety one.
    """
    checked = _rule_rows(name, fn, args, kwargs)
    if checked is None:
        return None
    rows, rules, bound, _used, ignored = checked
    blockers = [r for r in rows if r[1] == rules.BLOCKER]
    _log_rule_check(name, bound, rows, rules)
    if not blockers:
        return None
    fired = sorted({r[0] for r in blockers})
    out = {
        "ok": False,
        "error": "code_rule_violation",
        "message": (f"{len(blockers)} kit coding rule(s) broken; nothing was sent. Change the "
                    f"code so it follows the rule (`fix` says how) and call again. Only if it "
                    f"truly cannot follow it, ASK the developer in the chat -- name the rule, "
                    f"the line and why -- and only on their yes call again with rule_exceptions="
                    f"[{{rule, line, reason, approved_by: <the developer's name>}}]. The "
                    f"exception is recorded in the project's documents; never write a comment "
                    f"about it into the code."),
        "findings": [{"rule": r, "line": s.first, "rule_text": rules.RULES[r][1],
                      "detail": d, "statement": s.code[:160]} for r, _sev, s, d in blockers],
        "fix": {rid: rules.RULES[rid][2] for rid in fired},
        "tool": name, "gate": "code-rules", "sent": False,
    }
    if ignored:
        out["exceptions_not_applied"] = [{"exception": e, "why": why} for e, why in ignored]
    return out


WARNINGS_SHOWN = 20


def code_rules_warnings(name: str, fn=None, args: tuple = (), kwargs: dict | None = None) -> dict | None:
    """The WARNING findings of the source a successful write sent (2026-12-12), for its result.

    Until then a warning went to the measurement log only and the agent that wrote the code
    never saw it, so the ATC findings each one predicts arrived a week later. None when
    there is none. Line numbers are those of the file after the push (the engine formats it)."""
    checked = _rule_rows(name, fn, args, kwargs)
    if checked is None:
        return None
    rows, rules, _bound, _used, _ignored = checked
    warns = [r for r in rows if r[1] != rules.BLOCKER]
    if not warns:
        return None
    fired = sorted({r[0] for r in warns})
    return {
        "count": len(warns),
        "findings": [{"rule": r, "line": s.first, "detail": d, "statement": s.code[:120]}
                     for r, _sev, s, d in warns[:WARNINGS_SHOWN]],
        "fix": {rid: rules.RULES[rid][2] for rid in fired},
        "note": "sent and activated; ATC will likely report these -- fix them now",
    }


# R022 and class-based function modules (2026-12-16). A FM whose interface declares exception
# CLASSES is called inside TRY ... CATCH, not with EXCEPTIONS; the rule cannot see the
# interface, so the gate asks SAP. On NS4 (SAP_BASIS 816) FUPARAREF marks such an exception row
# (PARAMTYPE 'X', PARAMETER = the class name) with RESFLAG2 = 'X' -- 19 rows of 638,054, all
# CX_* classes (FCLM_BAM_ODATA_STRUCTTRANS, SATC_EXECUTE_PROJECT, RFC_CLASS_BASED_EXCP...);
# there is no EXCEPCLASS field. TFDIR says the FM exists, so "no such row" means classic.
# One read per name per server session; anything not definite is None and R022 fires.
_FM_NAME = re.compile(r"[A-Z0-9_/]{1,30}")
_FM_KIND: dict[str, bool] = {}
_FM_SQL: list = [None]          # run_sql(sql, max_rows) -> {"data": rows}, set by the server


def set_fm_lookup(run_sql) -> None:
    """The server hands the gate its SAP session's SQL runner (None: offline, nothing asked)."""
    _FM_SQL[0] = run_sql
    _FM_KIND.clear()


def fm_is_class_based(name: str) -> bool | None:
    """True: the FM declares class-based exceptions; False: it exists and declares none;
    None: unknown (no session, a failed read, a name that is not a plain FM name)."""
    fm = str(name or "").strip().upper()
    if fm in _FM_KIND:
        return _FM_KIND[fm]
    run_sql = _FM_SQL[0]
    if run_sql is None or not _FM_NAME.fullmatch(fm):
        return None
    try:
        cls = run_sql(f"SELECT funcname FROM fupararef WHERE funcname = '{fm}' AND paramtype = 'X' "
                      f"AND resflag2 = 'X'", 1)
        cls_rows = cls.get("data") if isinstance(cls, dict) else None
        if cls_rows is None:
            return None
        if cls_rows:
            _FM_KIND[fm] = True
            return True
        ex = run_sql(f"SELECT funcname FROM tfdir WHERE funcname = '{fm}'", 1)
        ex_rows = ex.get("data") if isinstance(ex, dict) else None
        if not ex_rows:
            return None             # no answer, or no such FM: R022 judges it as before
        _FM_KIND[fm] = False
        return False
    except Exception:   # noqa: BLE001 -- unknown: the rule fires as it always did
        return None



# The Fiori RFC contract at the moment of writing (2026-12-18). Two things the source alone
# cannot decide, so they are said in the write's result rather than refused: a remote-enabled
# function module without a BAPIRET2 return (whether a Fiori app will call it is not in the
# code; SE37's processing type is in TFDIR-FMODE), and a *_DPC_EXT written or activated (the
# contract is checked on the running service, by abap-code-checker's odata_contract.py).
_RETURN_TYPE = re.compile(r"\b(?:TYPE|LIKE|STRUCTURE)\s+(?:STANDARD\s+TABLE\s+OF\s+|TABLE\s+OF\s+)?"
                          r"(?:BAPIRET2(?:_T|_TAB|_TT)?|BAPIRETTAB|BAPIRET1|BAPIRETURN1?)\b", re.I)
_FM_SECTIONS = re.compile(r"\b(IMPORTING|EXPORTING|TABLES|CHANGING|EXCEPTIONS|RAISING)\b", re.I)
_DPC_TOOLS = {"adt_push", "adt_edit_source", "adt_edit_method", "adt_write_class_include",
              "adt_activate"}


def fm_is_remote(name: str) -> bool | None:
    """True: TFDIR-FMODE is 'R' (remote-enabled); False: it is not; None: unknown."""
    fm = str(name or "").strip().upper()
    run_sql = _FM_SQL[0]
    if run_sql is None or not _FM_NAME.fullmatch(fm):
        return None
    try:            # not cached: the processing type can change between two writes
        res = run_sql(f"SELECT fmode FROM tfdir WHERE funcname = '{fm}'", 1)
        rows = res.get("data") if isinstance(res, dict) else None
        if not rows:
            return None
        first = rows[0]
        mode = (first.get("FMODE", first.get("fmode")) if isinstance(first, dict) else first[0]) or ""
        return str(mode).strip().upper() == "R"
    except Exception:   # noqa: BLE001 -- unknown: nothing is said
        return None


def fm_returns_messages(text: str) -> bool | None:
    """Does a function module's interface hand back a BAPIRET2 table? None: no FUNCTION line.

    Reads both spellings: the inline signature ADT writes after FUNCTION, and SE37's `*"`
    comment block. Only EXPORTING, TABLES and CHANGING count -- a return table is output."""
    m = re.search(r"(?im)^\s*FUNCTION\s+[\w/]+(.*?)\.", "\n".join(
        ln for ln in text.splitlines() if not ln.lstrip().startswith(("*", '"'))) , re.S)
    if not m:
        return None
    block = " ".join(ln.strip()[2:] for ln in text.splitlines() if ln.strip().startswith('*"'))
    header = m.group(1) + " " + block
    section = ""
    for part in _FM_SECTIONS.split(header):
        if _FM_SECTIONS.fullmatch(part.strip() or "-"):
            section = part.strip().upper()
        elif section in ("EXPORTING", "TABLES", "CHANGING") and _RETURN_TYPE.search(part):
            return True
    return False


def fiori_contract_hint(name: str, fn=None, args: tuple = (), kwargs: dict | None = None) -> list | None:
    """What a successful write should be told about the Fiori RFC contract, or None."""
    bound = _bound_arguments(fn, args, kwargs or {}) if fn is not None else dict(kwargs or {})
    if not bound:
        return None
    obj = str(bound.get("name") or "").strip().upper()
    out = []
    kind = str(bound.get("object_type") or "").strip().lower()
    if name == "adt_write_function_module" or (name == "adt_push" and kind in (
            "function", "func", "function_module")):
        found = _source_of(name, bound) if name in SOURCE_TOOLS else None
        if found is not None and fm_returns_messages(found[0]) is False:
            remote = str(bound.get("processing_type") or "").strip().lower() == "rfc" or fm_is_remote(obj)
            if remote:
                out.append(f"{obj} is remote-enabled and returns no BAPIRET2 table. If a Fiori/OData "
                           "service calls it, add EXPORTING et_return TYPE bapiret2_t and fill it "
                           "(TYPE, ID, NUMBER, MESSAGE, V1-V4, PARAMETER/FIELD for a field error); "
                           "adding an exporting parameter breaks no caller. Contract: "
                           "abap-code-checker references/FIORI_RFC.md.")
    names = [obj] + [str(o.get("name") or "").strip().upper() for o in (bound.get("objects") or [])
                     if isinstance(o, dict)]
    for dpc in dict.fromkeys(n for n in names if n.endswith("_DPC_EXT")) if name in _DPC_TOOLS else ():
        out.append(f"{dpc} is a Gateway DPC_EXT. Before delivery run abap-code-checker's "
                   "odata_contract.py --cwd . --service <SERVICE> until it prints its report (the "
                   "service: adt_sql SELECT technical_name FROM /iwbep/i_mgw_srh WHERE class_name = "
                   f"'{dpc}'), fix every BLOCKER and MAJOR, and hand its person-only tests to the "
                   "developer unticked.")
    return out or None

_EXC_FOLDER = ("docs", "_Project", "Rule-Exceptions")
_EXC_FILE = "rule-exceptions.jsonl"


def _project_root(start: Path) -> Path | None:
    """The project root as the docs layout finds it (docs_layout.find_root): the nearest folder
    marked .ntt-project.yaml, else the nearest with .ntt-profile.yaml or .conn_adt. None when
    neither: a server started outside a project writes no documents."""
    chain = [start, *start.parents]
    for d in chain:
        if (d / ".ntt-project.yaml").is_file():
            return d
    for d in chain:
        if (d / ".ntt-profile.yaml").is_file() or (d / ".conn_adt").is_file():
            return d
    return None


def rule_exceptions_path() -> Path | None:
    """ADT_RULE_EXCEPTIONS_LOG (a file, or off), else <project root>/docs/_Project/Rule-Exceptions/."""
    env = os.environ.get("ADT_RULE_EXCEPTIONS_LOG", "").strip()
    if env.lower() == "off":
        return None
    if env:
        return Path(env)
    root = _project_root(Path(os.getenv("ADT_CWD") or Path.cwd()).resolve())
    return root.joinpath(*_EXC_FOLDER, _EXC_FILE) if root else None


def record_rule_exceptions(name: str, fn=None, args: tuple = (), kwargs: dict | None = None) -> list:
    """After a write went through: one line per exception it used, in the project's documents.

    The TS (exceptions section) and the developer's card list these, so the reason and who
    said yes stay with the development instead of in the customer's source. Only the
    whole-object writes record: adt_edit_source / adt_edit_method write through adt_push,
    which records with the object's own line numbers. A failure to write never touches
    the call; the entries are returned for the tool's answer either way."""
    if name not in SOURCE_TOOLS or not SOURCE_TOOLS[name][2]:
        return []
    checked = _rule_rows(name, fn, args, kwargs)
    if checked is None or not checked[3]:
        return []
    _rows, _rules, bound, used, _ignored = checked
    import json
    import time
    workspace = Path(os.getenv("ADT_CWD") or Path.cwd()).resolve()
    root = _project_root(workspace)
    system = workspace.name if root and workspace != root else ""
    obj = str(bound.get("name") or "").upper()[:60]
    kind = str(bound.get("object_type") or bound.get("include") or
               {"adt_write_function_module": "function",
                "adt_write_function_group_include": "include"}.get(name, "")).lower()
    lines = [{"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "object": obj,
              "type": kind, "rule": rule, "line": s.first,
              "statement": s.code[:120], "reason": e["reason"],
              "approved_by": e["approved_by"], "system": system, "tool": name}
             for e, rule, s in used]
    path = rule_exceptions_path()
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                for entry in lines:
                    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass
    return lines


def exceptions_for_whole(fragment: str, whole: str, exceptions) -> list:
    """adt_edit_source / adt_edit_method: the developer's yes was given against the lines of
    the fragment the edit sends; the write itself is a push of the whole edited source, checked
    again with the object's own line numbers. Each exception that matched a fragment statement
    is moved to the same statement in the whole source; the others pass as they are (they
    name a line of the whole object, from a refusal of the push)."""
    if not exceptions:
        return []
    try:
        rules = _import_sibling("abap-code-checker", "abap_rules")
    except Exception:       # noqa: BLE001 -- no checker: the push checks nothing either
        return list(exceptions)
    entries = exceptions if isinstance(exceptions, list) else [exceptions]
    _rows, used, _ignored = rules.apply_exceptions(rules.check_text(fragment or ""), entries)
    whole_rows = rules.check_text(whole or "")
    out, moved = [], set()
    for e, rule, s in used:
        target = next((w for r, sev, w, _d in whole_rows
                       if r == rule and w.code == s.code and w.first not in moved), None)
        if target is not None:
            moved.add(target.first)
            out.append({**e, "line": target.first})
    matched = {(e["rule"], e["line"]) for e, _r, _s in used}
    for e in entries:
        if isinstance(e, dict):
            try:
                line = int(e.get("line"))
            except (TypeError, ValueError):
                line = None
            if (str(e.get("rule") or "").strip().upper().lstrip("#"), line) not in matched:
                out.append(e)
    return out


# ------------------------------------------------- a creation needs a transport ----
# A tool that CREATES an object in a package that records changes, and was given no transport,
# leaves the choice to SAP. This system's answer is to open a request of its own, "Generated
# Request for Change Recording", and record the object in it; when the create then fails
# half way (HTTP 500 after the registry entry), the object sits in a request nobody asked for
# and the next write to it is refused as a ghost redirect. adt_push already refuses in this
# case (NoTransportResolved) and adt_delete_object falls back to the pinned transport;
# the creating tools did neither (2026-12-02, seen on a customer DEV).
#
# tool -> the argument that names the package
CREATE_TOOLS = {
    "adt_create": "package", "adt_create_ddic_shell": "package", "adt_create_domain": "package",
    "adt_create_data_element": "package", "adt_create_table_type": "package",
    "adt_create_type_group": "package", "adt_create_lock_object": "package",
    "adt_create_function_group": "package", "adt_create_cds_view": "package",
    "adt_create_metadata_extension": "package", "adt_create_access_control": "package",
    "adt_create_behavior_definition": "package", "adt_create_service_definition": "package",
    "adt_create_service_binding": "package", "adt_message_class": "package",
    "adt_generate_adobe": "devclass",  # mode WRITE creates the form and its interface
}
# Not here on purpose: adt_create_transport (it makes the request), adt_create_package (the
# request is of the package's layer, not the object's). adt_write_function_module, the pushes
# and the other writes into an EXISTING object are not creations by this table: the object may
# already sit in a request, which SAPClient.resolve_write_transport / push_object choose before
# anything is sent. scripts/test_adt_engine.py holds every creating tool to this table.
_PACKAGE_NAME = re.compile(r"[A-Za-z0-9_/$]{1,30}")


def package_delivery_unit(run_sql, package: str):
    """The package's delivery unit; 'LOCAL' when it takes no request (SAP records no changes in
    it, TDEVC-KORRFLAG blank), '' when SAP has no such package, None when the answer does not
    say. A package that records changes takes a request whatever its software component or
    transport layer says (a package without a layer records into a local request). The create
    gate and the push/delete exemption (sap_client.package_takes_no_request) read this one
    rule. `package` must be safe to put in a SELECT."""
    res = run_sql(f"SELECT dlvunit, korrflag FROM tdevc WHERE devclass = '{package}'", 1)
    rows = res.get("data") if isinstance(res, dict) else None
    if rows is None:
        return None
    if not rows:
        return ""
    if len(rows[0]) < 2:  # no flag in the answer: unknown, never "takes no request"
        return None
    unit, records = (str(value or "").strip() for value in rows[0][:2])
    if records != "X":
        return "LOCAL"
    # Recording: a request, even when the software component says LOCAL -- calling it local
    # would send the object's writes without one.
    return unit if unit and unit.upper() != "LOCAL" else "?"


def _creates(name: str, bound: dict) -> bool:
    if name not in CREATE_TOOLS:
        return False
    if name == "adt_message_class":
        return str(bound.get("action") or "").strip().lower() == "create"
    if name == "adt_generate_adobe":
        return (str(bound.get("mode") or "").strip().upper() or "WRITE") == "WRITE"
    return True


def create_transport_decision(name: str, fn=None, args: tuple = (), kwargs: dict | None = None,
                              pinned: str = "", lookup=None) -> tuple[str, object]:
    """("pass", None) | ("pin", transport) | ("refuse", payload) | ("unchecked", line) for one
    creating call.

    `lookup(package)` answers the package's delivery unit ('LOCAL' when it takes no request),
    '' when SAP has no such package, or None when it could not be asked. Only a package that is
    POSITIVELY recording changes is refused or pinned. An unknown one is left to the tool, whose
    own error ("package does not exist", a broken logon) is the useful one -- and "unchecked"
    carries one line for the answer, because the create then goes out with no request chosen.
    $TMP and anything starting with $, and a package without change recording
    (TDEVC-KORRFLAG blank), take no request.
    """
    bound = _bound_arguments(fn, args, kwargs or {}) if fn is not None else dict(kwargs or {})
    if not bound or not _creates(name, bound):
        return "pass", None
    if str(bound.get("transport") or "").strip():
        return "pass", None
    package = str(bound.get(CREATE_TOOLS[name]) or "").strip().upper()
    if not package or package.startswith("$") or not _PACKAGE_NAME.fullmatch(package):
        return "pass", None
    unit = lookup(package) if lookup is not None else None
    if unit is None:
        return "unchecked", (
            f"Transport not checked: package {package} could not be looked up (TDEVC), so no "
            f"request was chosen" + (f" and the pinned {pinned} was not applied" if pinned else "")
            + ". If the package records changes, SAP may have put the object in a request of its "
              "own: check it (adt_list_transports, SE09).")
    if not unit or str(unit).strip().upper() == "LOCAL":
        return "pass", None
    if pinned:
        return "pin", pinned
    return "refuse", {
        "ok": False,
        "error": "no_transport_resolved",
        "error_type": "NoTransportResolved",
        "message": (f"No transport for {name} in package {package}: none was passed, SAP records "
                    f"changes in this package and no session transport is pinned. Left to SAP, this "
                    f"system opens a request of its own ('Generated Request for Change "
                    f"Recording') for the object, and a create that fails half way leaves it "
                    f"there. Nothing was sent."),
        "fix": ("pass transport=<an open request you own> (adt_list_transports; for a package without "
                "a transport layer, a local request), or pin it once with adt_set_transport after the "
                "user has confirmed the number"),
        "package": package, "tool": name, "gate": "transport", "sent": False,
    }


# Arguments that carry an object, group or package name. A consultant who met a 404 for
# /ITETR/EHO_..._TOP (NP4, 2026-12-12) retried with the URL spelling %2fitetr%2f... and the
# engine then held two names for one object: the read worked, the namespace check refused
# "must start with Z or Y", the include check found no master program. Every tool now sees
# the plain name; adt_name() encodes it again where a URL is built.
NAME_ARGS = frozenset({
    "name", "package", "function_group", "program", "fm_name", "class_name", "domain_name",
    "root_entity", "primary_table", "row_type", "service_definition", "super_package",
    "interface", "form", "devclass", "object_name", "badi_definition", "group", "confirm_name",
    "behavior_definition", "include_name",
})


def plain_name_args(fn, args: tuple, kwargs: dict | None) -> tuple[tuple, dict]:
    """The same call with every URL-encoded name argument decoded (%2fitetr%2fx -> /ITETR/X)."""
    from guardrails import plain_name
    kwargs = dict(kwargs or {})
    try:
        params = list(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        params = []
    new_args = list(args)
    for i, value in enumerate(new_args):   # positional, as the caller passed them
        if i < len(params) and params[i] in NAME_ARGS and isinstance(value, str):
            new_args[i] = plain_name(value)
    for key, value in kwargs.items():
        if key in NAME_ARGS and isinstance(value, str):
            kwargs[key] = plain_name(value)
    return tuple(new_args), kwargs


def with_transport(fn, args: tuple, kwargs: dict | None, transport: str) -> tuple[tuple, dict]:
    """The same call with `transport` filled in (a keyword, whatever way it was passed)."""
    bound = inspect.signature(fn).bind(*args, **(kwargs or {}))
    bound.arguments["transport"] = transport
    return bound.args, bound.kwargs

