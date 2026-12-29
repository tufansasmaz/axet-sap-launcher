#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gate tests for adt_readonly_server.py. No SAP connection, no network.

    py plugins/sap-consultant/skills/sap-adt-readonly/scripts/test_readonly_surface.py

Each test states the failure it would catch. Exit code 0 = all pass.
"""
from __future__ import annotations

import importlib
import io
import re
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

RESULTS = []


def check(name, catches, fn):
    try:
        fn()
        RESULTS.append(("PASS", name, catches, ""))
    except AssertionError as exc:
        RESULTS.append(("FAIL", name, catches, str(exc)))
    except Exception as exc:  # noqa: BLE001 — a crash is a failure, not a stack trace
        RESULTS.append(("FAIL", name, catches, f"{type(exc).__name__}: {exc}"))


def fresh(**env):
    """Re-import both modules with a clean registry and the given environment.

    Every ADT_RO_ALLOW_* variable is cleared by prefix, not by name: a hard-coded
    list silently stops clearing a gate the moment one is added, and the leftover
    value from the previous test leaks into the next one.
    """
    for k in [k for k in os.environ if k.startswith("ADT_RO_ALLOW_")] + ["ADT_READONLY"]:
        os.environ.pop(k, None)
    os.environ.update(env)
    for mod in ("adt_readonly_server", "adt_mcp_server", "guardrails"):
        sys.modules.pop(mod, None)
    # NTT Studio: the wrapper also pins the origin of its own modules (ntt_tier,
    # ntt_binding, sap_adt_lib, ...). A test that copies both skills elsewhere must
    # import those from the copy too, so every module of the two script folders goes.
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None) or ""
        parts = Path(f).resolve().parts if f else ()
        if len(parts) >= 3 and parts[-2] == "scripts" and parts[-3] in ("sap-adt", "sap-adt-readonly"):
            sys.modules.pop(name, None)
    return importlib.import_module("adt_readonly_server")


def quiet(fn, *a, **kw):
    """Run fn with stderr captured — the module narrates to stderr by design."""
    saved, sys.stderr = sys.stderr, io.StringIO()
    try:
        return fn(*a, **kw)
    finally:
        sys.stderr = saved


# --- 1: the classification covers the engine exactly -------------------------
def t_covers_engine():
    ro = fresh()
    registered = set(ro.engine.mcp._tool_manager._tools)
    classified = ro.ALLOW | set(ro.GATED) | ro.DENY
    assert registered == classified, (
        f"unclassified={sorted(registered - classified)} "
        f"stale={sorted(classified - registered)}")
    # A literal, not len(classified) — that would compare the classification to
    # itself and pass through any drift. Bump it deliberately when the engine
    # gains a tool, in the same commit that classifies it.
    # 42 since 2026-08-11. Nine added for cross-system transfer, eight of them
    # writes (DENY): adt_create_ddic_shell, adt_create_domain,
    # adt_create_data_element, adt_create_table_type, adt_create_function_group,
    # adt_write_function_module,
    # adt_create_service_binding,
    # adt_publish_service_binding -- plus adt_service_binding_status (ALLOW, one GET).
    # 50 since 2026-09-03. Eight more, and they had been registered for a while
    # before anyone noticed: nothing runs this file, so the entrypoint's own
    # fail-closed refusal was the first report -- on a consultant's machine, where
    # it read as "the SAP tool does not start". Seven are creators (DENY):
    # adt_create_cds_view, adt_create_metadata_extension,
    # adt_create_behavior_definition, adt_create_access_control,
    # adt_create_type_group, adt_create_lock_object,
    # adt_unpublish_service_binding -- plus adt_capabilities (ALLOW, one GET on
    # /sap/bc/adt/discovery).
    # 52 since 2026-11-11: adt_create_service_definition and adt_write_class_include,
    # both writes (DENY).
    # 53 since 2026-11-11: adt_edit_source (DENY).
    # 54 since 2026-11-11: adt_jobs (ALLOW).
    # 56 since 2026-11-11: adt_include_main_programs, adt_deletion_check (ALLOW).
    # 57 since 2026-11-12: adt_leftover_sessions (DENY: it ends SAP sessions).
    # 58 since 2026-11-12: adt_revision_diff (ALLOW).
    # 60 since 2026-11-12: adt_text_elements (ALLOW), adt_write_text_elements (DENY).
    # 61 since 2026-11-12: adt_edit_method (DENY).
    # 62 since 2026-11-12: adt_find_definition (ALLOW).
    # 63 since 2026-11-12: adt_transport_diff (ALLOW).
    # 65 since 2026-11-12: adt_spool_list (ALLOW), adt_spool_read (GATED).
    # 66 since 2026-12-14: adt_set_description (DENY).
    # 67 since 2026-12-15: adt_write_function_group_include (DENY).
    # 68 since 2026-12-18: adt_odata (DENY: entity sets are business data).
    # 69 since 2026-12-22: adt_runtime_errors (GATED: error messages quote field values).
    # 70 since 2026-12-22: adt_find_enhancement (ALLOW).
    # 71 since 2026-12-26: adt_add_transport_task (a write: denied here).
    # +1 (NTT Studio): adt_dump_detail, registered by ntt_dump_detail.py (not upstream) -- GATED.
    assert len(registered) == 72, f"engine registers {len(registered)} tools, expected 72"


# --- 2: default surface is reads only ----------------------------------------
def t_default_surface():
    ro = fresh()
    keep = quiet(ro.build)
    assert keep == ro.ALLOW, f"surface != ALLOW: {sorted(keep ^ ro.ALLOW)}"
    # 18 since 2026-08-11: adt_service_binding_status joined ALLOW (one GET).
    # 19 since 2026-09-03: adt_capabilities joined ALLOW (one GET).
    # 20 since 2026-11-11: adt_jobs joined ALLOW (SM37 job metadata, no spool).
    # 22 since 2026-11-11: adt_include_main_programs and adt_deletion_check (reads).
    # 23 since 2026-11-12: adt_revision_diff (reads two versions).
    # 24 since 2026-11-12: adt_text_elements.
    # 25 since 2026-11-12: adt_find_definition.
    # 26 since 2026-11-12: adt_transport_diff.
    # 27 since 2026-11-12: adt_spool_list.
    # 28 since 2026-12-22: adt_find_enhancement.
    assert len(keep) == 28, f"expected 28 tools on install, got {len(keep)}"
    live = set(ro.engine.mcp._tool_manager._tools)
    assert live == keep, f"registry != surface: {sorted(live ^ keep)}"


# --- 3: no write tool survives, in the registry OR as a callable spec ---------
def t_no_write_tools():
    ro = fresh()
    quiet(ro.build)
    live = set(ro.engine.mcp._tool_manager._tools)
    leaked = sorted(ro.DENY & live)
    assert not leaked, f"write tools still registered: {leaked}"
    # The HTTP surface derives from the same registry — assert it, don't assume it.
    specs = set(quiet(ro.engine._http_tool_specs))
    assert not (ro.DENY & specs), f"write tools reachable over HTTP: {sorted(ro.DENY & specs)}"
    assert specs == live, f"HTTP surface != stdio surface: {sorted(specs ^ live)}"


# --- 4: every gate ships closed and opens only on the exact string -----------
def t_gate_closed_by_default():
    ro = fresh()
    keep = quiet(ro.build)
    still_open = sorted(set(ro.GATED) & keep)
    assert not still_open, f"gated tools exposed with no variable set: {still_open}"


def t_gate_rejects_truthy_spellings():
    ro0 = fresh()
    for name, gate in ro0.GATED.items():
        for value in ("1", "yes", "on", "TRUE ", "True"):
            ro = fresh(**{gate["var"]: value})
            keep = quiet(ro.build)
            opened = name in keep
            # 'TRUE '/'True' normalise to true by design (strip+lower); 1/yes/on do not.
            expected = value.strip().lower() == "true"
            assert opened == expected, f"{gate['var']}={value!r} -> {name} opened={opened}"


def t_gate_opens():
    ro0 = fresh()
    # One at a time: opening a gate must expose that tool and nothing else.
    for name, gate in ro0.GATED.items():
        ro = fresh(**{gate["var"]: "true"})
        keep = quiet(ro.build)
        assert keep == ro.ALLOW | {name}, \
            f"{gate['var']}=true changed the surface by more than {name}: " \
            f"{sorted(keep ^ (ro.ALLOW | {name}))}"

    # All five together (four upstream + NTT Studio's adt_dump_detail).
    ro = fresh(**{g["var"]: "true" for g in ro0.GATED.values()})
    keep = quiet(ro.build)
    assert len(keep) == 34, f"expected 34 tools with every gate open (+ adt_dump_detail), got {len(keep)}"
    assert not (ro.DENY & keep), "opening the gates exposed a write tool"


def t_pinned_gate_says_so():
    """A gate the PROJECT pins shut is reported as pinned, not as "set this and restart".

    2026-11-14: in a QA or customer-production workspace the installer pins these
    variables to false, and the agent -- told only "set the variable" -- offered the
    consultant a server restart that would have come back closed.
    """
    import shutil
    import tempfile
    ro0 = fresh()
    var = ro0.GATED["adt_sql"]["var"]
    src = Path(ro0.__file__).resolve().parent
    with tempfile.TemporaryDirectory() as d:
        # Both skills, side by side: the read-only entrypoint resolves the engine
        # relative to its own file and refuses to start without it.
        skill = Path(d) / "sap-adt-readonly"
        shutil.copytree(src, skill / "scripts")
        shutil.copytree(src.parent.parent / "sap-adt" / "scripts",
                        Path(d) / "sap-adt" / "scripts")
        (skill / "SKILL.md").write_text("\n".join([
            "---", "name: sap-adt-readonly", "---",
            "> PROJECT ENV PINS - set these in the environment of every tool:",
            f">   {var}=false", ">   ADT_RO_ALLOW_DUMPS=false", ""]), encoding="utf-8")
        sys.path.insert(0, str(skill / "scripts"))
        try:
            ro = fresh()
            pins = ro._pinned_shut()
            assert var in pins, f"the project's pin was not read: {pins}"
            keep = quiet(ro.build)
            assert "adt_sql" not in keep, "a pinned gate must stay closed"
            engine = sys.modules["adt_mcp_server"]
            gate = engine._HTTP_GATED_TOOLS["adt_sql"]
            assert gate.get("pinned") is True, "the caller is not told the gate is pinned"
            assert engine._HTTP_GATED_TOOLS["adt_unit_test"].get("pinned") is False,                 "a gate the project does not pin must not be reported as pinned"
        finally:
            sys.path.remove(str(skill / "scripts"))
    fresh()


def t_pinned_reply_forbids_a_restart():
    """The words the agent reads: a pinned gate must not invite a restart."""
    eng = (Path(__file__).resolve().parent.parent.parent / "sap-adt" / "scripts"
           / "adt_mcp_server.py").read_text(encoding="utf-8", errors="replace")
    i = eng.index("tool_gated_pinned")
    # The message is written as adjoining f-strings over several lines; join them
    # back the way the caller reads it before looking for a phrase.
    flat = lambda t: " ".join(re.sub(r'"\s*f?"', "", t).replace('"', " ").split())  # noqa: E731
    said = flat(eng[i:i + 700])
    assert "cannot be opened here" in said and "Do not restart the server" in said,         "the pinned reply does not forbid a restart"
    plain = flat(eng[eng.index('"error": "tool_gated"', i):][:700])
    assert "never restart it" in plain and "person's decision" in plain,         "the merely-closed reply still reads as an instruction to the agent"


def t_each_gate_is_a_distinct_variable():
    """One variable must not open two tools."""
    ro = fresh()
    variables = [g["var"] for g in ro.GATED.values()]
    assert len(set(variables)) == len(variables), \
        f"gates share a variable, so one opt-in opens several tools: {variables}"


# --- 5: the belt is on -------------------------------------------------------
def t_belt_set():
    ro = fresh()
    assert os.environ.get("ADT_READONLY") == "true", "ADT_READONLY not set by the entrypoint"
    assert ro.guardrails.is_readonly(), "guardrails does not see the connection as read-only"


def t_refuses_if_belt_cleared():
    ro = fresh()
    os.environ["ADT_READONLY"] = ""
    try:
        quiet(ro.build)
    except SystemExit:
        return
    finally:
        os.environ["ADT_READONLY"] = "true"
    raise AssertionError("build() continued after ADT_READONLY was cleared")


# --- 6: the drift pin ---------------------------------------------------------
def t_drift_new_tool_refuses():
    ro = fresh()

    @ro.engine.mcp.tool()
    def zz_hypothetical_new_write_tool() -> dict:  # noqa: D401
        """A tool a future upstream version might add."""
        return {"ok": True}

    try:
        quiet(ro.build)
    except SystemExit as exc:
        assert "zz_hypothetical_new_write_tool" in str(exc), \
            f"refusal did not name the unclassified tool: {exc}"
        return
    raise AssertionError("an unclassified tool was accepted instead of refusing to start")


def t_drift_renamed_tool_refuses():
    ro = fresh()
    ro.engine.mcp._tool_manager._tools.pop("adt_push")
    try:
        quiet(ro.build)
    except SystemExit as exc:
        assert "adt_push" in str(exc), f"refusal did not name the vanished tool: {exc}"
        return
    raise AssertionError("a stale classification was accepted instead of refusing to start")


def t_classification_disjoint():
    """The shipped sets must not overlap, and an overlap must be refused."""
    ro = fresh()
    assert not (ro.ALLOW & ro.DENY), f"shipped ALLOW & DENY overlap: {ro.ALLOW & ro.DENY}"
    assert not (ro.ALLOW & set(ro.GATED)), "shipped ALLOW & GATED overlap"
    assert not (set(ro.GATED) & ro.DENY), "shipped GATED & DENY overlap"

    # A write tool listed in BOTH sets passes the drift check (the union is
    # unchanged) and then wins, because keep = set(ALLOW).
    ro.ALLOW.add("adt_push")
    try:
        quiet(ro.build)
    except SystemExit as exc:
        assert "adt_push" in str(exc), f"refusal did not name the double-classified tool: {exc}"
        return
    raise AssertionError("a tool classified as both ALLOW and DENY was exposed")


def t_engine_identity():
    """The imported engine must be the sibling skill's file, not any same-named module."""
    ro = fresh()
    engine_dir = Path(ro.__file__).resolve().parents[2] / "sap-adt" / "scripts"
    assert Path(ro.engine.__file__).resolve() == (engine_dir / "adt_mcp_server.py").resolve(), \
        f"engine imported from {ro.engine.__file__}, not the sap-adt skill"
    assert Path(ro.guardrails.__file__).resolve() == (engine_dir / "guardrails.py").resolve(), \
        f"guardrails imported from {ro.guardrails.__file__}, not the sap-adt skill"
    # And the check itself has teeth.
    try:
        ro._assert_origin(ro.engine, engine_dir / "not_the_engine.py")
    except SystemExit:
        return
    raise AssertionError("_assert_origin accepted a module from the wrong file")


def t_refuses_without_registry():
    ro = fresh()
    ro.engine.mcp._tool_manager._tools = None  # simulate an mcp-version internals change
    try:
        quiet(ro.build)
    except SystemExit as exc:
        assert "REFUS" in str(exc).upper(), f"unexpected exit message: {exc}"
        return
    raise AssertionError("build() fell back to belt-only instead of refusing to start")



# --- NTT Studio: adt_dump_detail -----------------------------------------------
def t_dump_detail_gated():
    """Our tool, behind its own variable; the served function is ours, not a shadow."""
    ro = fresh()
    gate = ro.GATED.get("adt_dump_detail")
    assert gate and gate["var"] == "ADT_RO_ALLOW_DUMP_DETAIL", f"gate: {gate}"
    keep = quiet(ro.build)
    assert "adt_dump_detail" not in keep, "adt_dump_detail open with no variable set"
    ro = fresh(ADT_RO_ALLOW_DUMP_DETAIL="true")
    keep = quiet(ro.build)
    assert "adt_dump_detail" in keep, "ADT_RO_ALLOW_DUMP_DETAIL=true did not open it"
    fn = getattr(ro.engine, "adt_dump_detail", None)
    assert fn is not None and fn.__module__ == "ntt_dump_detail", f"served: {fn!r}"


def t_adt_dumps_pii_gate():
    """The served adt_dumps is NTT Studio's GR_PII wrapper, in the MCP schema AND on HTTP;
    on PRD a value-bearing chapter is refused before SAP is called."""
    ro = fresh(ADT_RO_ALLOW_DUMPS="true")
    quiet(ro.build)
    fn = getattr(ro.engine, "adt_dumps", None)
    assert fn is not None and fn.__module__ == "ntt_dump_detail", f"served: {fn!r}"
    spec = quiet(ro.engine._http_tool_specs)["adt_dumps"]
    props = (spec["schema"] or {}).get("properties", {})
    assert spec["fn"] is fn, "HTTP dispatches to another adt_dumps"
    assert {"acknowledge_risk", "approval_text", "dump", "sections"} <= set(props), f"schema: {sorted(props)}"
    saved = ro.guardrails.get_active_tier
    ro.guardrails.get_active_tier = lambda: "PRD"
    try:
        r = fn(dump="X", sections="Chosen variables")
    finally:
        ro.guardrails.get_active_tier = saved
    assert isinstance(r, dict) and r.get("ok") is False and r.get("code") == "GR_PII", f"PRD: {r!r}"[:300]
def t_read_tools_shared():
    """Both ADT skills carry the same read palette: a technical install has no sap-adt-readonly
    and a functional one has no sap-adt, so each needs its own copy, and the copies stay equal."""
    here = Path(__file__).resolve().parents[1]
    sibling = here.parent / "sap-adt"
    for name in ("READ_TOOLS.md", "ANALYSIS_RECIPES.md"):
        mine, theirs = here / "references" / name, sibling / "references" / name
        assert mine.is_file() and theirs.is_file(), f"{name} missing in one of the two skills"
        assert mine.read_bytes() == theirs.read_bytes(), f"{name} differs between sap-adt and sap-adt-readonly"
    for skill in (here, sibling):
        assert "references/READ_TOOLS.md" in (skill / "SKILL.md").read_text(encoding="utf-8"), \
            f"{skill.name}/SKILL.md no longer points at references/READ_TOOLS.md"


CHECKS = [
    ("read palette shared", "a role losing its read-tool table because only the other skill has it", t_read_tools_shared),
    ("classification covers the engine", "a tool the engine has but nobody classified", t_covers_engine),
    ("default surface is the 20 reads", "an accidental change to the allowlist", t_default_surface),
    ("no write tool in stdio or HTTP", "a write tool surviving the prune", t_no_write_tools),
    ("all gates closed on install", "ABAP run, or personal data read, on a system nobody opted in for", t_gate_closed_by_default),
    ("gates ignore 1/yes/on", "a gate opened by an unrelated truthy env value", t_gate_rejects_truthy_spellings),
    ("each gate opens only itself", "one opt-in quietly widening the surface past what was asked for", t_gate_opens),
    ("gates have distinct variables", "one variable opening three tools at once", t_each_gate_is_a_distinct_variable),
    ("a pinned gate says so", "an agent offering a restart that cannot open it", t_pinned_gate_says_so),
    ("the pinned reply forbids a restart", "wording that invites the agent to restart the server", t_pinned_reply_forbids_a_restart),
    ("belt in effect", "suspenders-only, with call-time guardrails disarmed", t_belt_set),
    ("refuses if belt cleared", "an env wipe silently re-enabling writes", t_refuses_if_belt_cleared),
    ("drift pin: new tool", "a new upstream write tool silently exposed", t_drift_new_tool_refuses),
    ("drift pin: renamed tool", "a renamed write tool becoming unclassified", t_drift_renamed_tool_refuses),
    ("refuses without a registry", "mcp internals drift degrading this to belt-only", t_refuses_without_registry),
    ("classification is disjoint", "a write tool in ALLOW and DENY at once, exposed by ALLOW", t_classification_disjoint),
    ("engine is the sibling skill's", "pruning the registry of a same-named module that is not served", t_engine_identity),
    ("dump detail behind its own gate", "dump field values handed out on a system nobody opted in for", t_dump_detail_gated),
    ("adt_dumps values behind GR_PII", "dump field values on PRD without the user's approval", t_adt_dumps_pii_gate),
]


def main():
    for name, catches, fn in CHECKS:
        check(name, catches, fn)
    width = max(len(r[1]) for r in RESULTS)
    failed = 0
    print()
    for status, name, catches, detail in RESULTS:
        mark = "PASS" if status == "PASS" else "FAIL"
        print(f"  [{mark}] {name.ljust(width)}   catches: {catches}")
        if detail:
            failed += 1
            print(f"         -> {detail}")
    total = len(RESULTS)
    print(f"\n  {total - failed}/{total} passed\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
