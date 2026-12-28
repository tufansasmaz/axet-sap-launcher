#!/usr/bin/env python3
"""Self-test for the cross-system transfer scripts. No SAP system, no network.

    py plugins/sap-consultant/skills/sap-object-transfer/scripts/test_transfer.py

Every check names the failure it catches, and most of them exist because that
failure actually happened on 2026-08-11 while this was built against two live
systems. The expensive ones to re-learn are pinned here so they cannot come back:

  * the ADT package listing hands back search uris that serve no content, so an
    empty read looked exactly like "this object has no dependencies";
  * a service binding's category is the STRING "0" -- unquoted in YAML it comes
    back as the integer 0 and reaches SAP as a different value;
  * a RAP behaviour pool cannot deploy with ordinary classes;
  * `select` decides what TRAVELS, not what gets RENAMED.

Exit 0 = all pass. ASCII output only (cp1252 console).
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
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

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parents[1] / "sap-adt" / "scripts"))

import deploy_check as dc  # noqa: E402
import transfer_deploy as dep  # noqa: E402
import transfer_extract as ext  # noqa: E402
import transfer_normalize as nrm  # noqa: E402
import transfer_rename as ren  # noqa: E402
import transfer_types as tt  # noqa: E402

RESULTS = []


def check(name, catches, fn):
    try:
        fn()
        RESULTS.append(("PASS", name, catches, ""))
    except AssertionError as exc:
        RESULTS.append(("FAIL", name, catches, str(exc)))
    except Exception as exc:  # noqa: BLE001 - a crash is a failure
        RESULTS.append(("FAIL", name, catches, "%s: %s" % (type(exc).__name__, exc)))


# --- 1: the type table -------------------------------------------------------

def t_table_vs_structure():
    assert tt.code_for("TABL/DT") == "TABL"
    assert tt.code_for("TABL/DS") == "STRU"


def t_packages_are_not_objects():
    for t in ("DEVC/K", "DEVC/P", "DEVC/DV", "DEVC/F"):
        assert tt.code_for(t) is None, "%s treated as transferable" % t


def t_uri_is_built_not_taken():
    # The listing hands back /sap/bc/adt/tabl/dts/<name>, which serves nothing.
    uri = tt.object_uri("TABL", "ZFOO")
    assert uri == "/sap/bc/adt/ddic/tables/zfoo", uri
    assert tt.object_uri("CLAS", "ZCL_FOO") == "/sap/bc/adt/oo/classes/zcl_foo"
    # Types the engine does not know still resolve, from the measured extras.
    assert tt.object_uri("SRVB", "ZSB") == "/sap/bc/adt/businessservices/bindings/zsb"
    assert tt.object_uri("SRVD", "ZSD") == "/sap/bc/adt/ddic/srvd/sources/zsd"
    # Message classes answer on the UPPER-case form; everything else lower.
    assert tt.object_uri("MSAG", "ZMSG").endswith("/ZMSG")


def t_rap_types_have_a_write_path():
    for code, expected in (("BDEF", "behaviordefinition"),
                           ("SRVD", "servicedefinition"),
                           ("DDLS", "cds"), ("TABL", "table"), ("STRU", "structure")):
        assert tt.kit_type_for(code) == expected, "%s -> %s" % (code, tt.kit_type_for(code))


def t_behaviour_pool_deploys_after_its_definition():
    assert tt.order_of("CLAS") == 7
    assert tt.order_of("CLAS", behavior_pool=True) == 13.5
    assert tt.order_of("CLAS", behavior_pool=True) > tt.DEPLOY_ORDER["BDEF"]
    # And a function-group include lands between its FG and the FMs.
    assert tt.DEPLOY_ORDER["FUGR"] < tt.order_of("INCL", parent_fugr="ZFG") \
        < tt.DEPLOY_ORDER["FUNC"]


def t_generated_types_never_travel():
    for t in ("SUSH", "SICF", "IWMO", "IWSV"):
        assert t in tt.GENERATED_TADIR, "%s would be transferred as a real object" % t


# --- 2: plan generation ------------------------------------------------------

def t_yaml_quotes_number_like_values():
    # srvb:category is "0". Unquoted, YAML gives back int 0.
    assert ext.yaml_str("0") == '"0"'
    assert ext.yaml_str("V4") == "V4"
    assert ext.yaml_str("true") == '"true"'
    assert ext.yaml_str("ZKIB_FOO") == "ZKIB_FOO"


def t_prefix_proposal_flags_rather_than_guesses():
    name, note = ext.propose("ZREA_CC_CALL", "ZREA_", "ZKIB_")
    assert name == "ZKIB_CC_CALL" and not note
    name, note = ext.propose("ZCL_SHARED_UTIL", "ZREA_", "ZKIB_")
    assert name == "ZCL_SHARED_UTIL", name
    assert note, "a name outside the prefix was renamed silently"


def t_topo_sort_orders_and_survives_cycles():
    items = [{"from": "B", "needs": ["A"]}, {"from": "A", "needs": []}]
    out = [o["from"] for o in ext.topo_within_tier(items)]
    assert out == ["A", "B"], out
    cyc = [{"from": "X", "needs": ["Y"]}, {"from": "Y", "needs": ["X"]}]
    assert len(ext.topo_within_tier(cyc)) == 2, "a cycle dropped an object"


def t_sort_plan_is_monotone():
    objs = [{"from": "P", "order": 20, "needs": []},
            {"from": "D", "order": 1, "needs": []},
            {"from": "C", "order": 7, "needs": []}]
    orders = [o["order"] for o in ext.sort_plan(objs)]
    assert orders == sorted(orders), orders


def t_every_row_gets_a_tier_before_the_plan_is_sorted():
    """Measured on ZPP_000, 2026-08-24: extract died with KeyError: 'order'.

    The payload loop `continue`s past a `via: request` row -- there is no ADT
    endpoint to read -- and the tier assignment sits at the END of that body, so
    54 of 179 rows never got one. sort_plan then groups by `order` and raised on
    the first of them. Any package holding an untransferable type (ENHO, TRAN,
    TOBJ, SXCI, AQQU/AQSG, AVAS, SUSC) could never be extracted at all.

    The existing untransferable-types test did not catch it because its fixture
    writes `"order": 50` by hand -- it hands the pipeline the very field the
    pipeline forgets. So this one deliberately builds the row the way the loop
    leaves it: with no order at all.
    """
    rows = [{"type": "TRAN", "from": "ZGNLPP001", "to": "ZTSTPP001",
             "select": False, "via": "request"},
            {"type": "DTEL", "from": "ZGNL_E_X", "to": "ZTST_E_X",
             "select": True, "order": 2}]
    ext.ensure_order(rows)
    assert all("order" in r for r in rows), rows
    # Untransferable types are not in DEPLOY_ORDER, so order_of returns its
    # unknown-type fallback and they sort last -- which is where an open item
    # belongs, rather than buried mid-plan.
    by_name = {r["from"]: r for r in rows}
    assert by_name["ZGNLPP001"]["order"] == 50, by_name["ZGNLPP001"]
    # A row that already earned a tier keeps it.
    assert by_name["ZGNL_E_X"]["order"] == 2, by_name["ZGNL_E_X"]
    # And the thing that actually broke now runs.
    orders = [r["order"] for r in ext.sort_plan(rows)]
    assert orders == sorted(orders), orders


def t_binding_triple_is_read_not_guessed():
    xml = ('<srvb:serviceBinding srvb:published="true" adtcore:name="ZSB">'
           '<srvb:services><srvb:content>'
           '<srvb:serviceDefinition adtcore:type="SRVD/SRV" adtcore:name="ZSD_OLD"/>'
           '</srvb:content></srvb:services>'
           '<srvb:binding srvb:type="ODATA" srvb:version="V2" srvb:category="1">'
           '</srvb:binding></srvb:serviceBinding>')
    got = ext.raw_opts("SRVB", xml)
    assert got["binding"] == {"type": "ODATA", "version": "V2", "category": "1"}, got
    assert got["_service_definition_src"] == "ZSD_OLD"
    # contract only when the source actually carries it
    assert "contract" not in got["binding"]
    with_c = ext.raw_opts("SRVB", xml.replace("<srvb:serviceBinding ",
                                              '<srvb:serviceBinding srvb:contract="C1" '))
    assert with_c["binding"]["contract"] == "C1"


def t_message_texts_come_from_the_source():
    xml = ('<mc:messageClass><mc:message mc:msgno="001" mc:msgtext="Malzeme yok"/>'
           '<mc:message mc:msgno="042" mc:msgtext="Tutar hatali"/></mc:messageClass>')
    got = ext.raw_opts("MSAG", xml)
    assert got["messages"] == [{"number": "001", "text": "Malzeme yok"},
                               {"number": "042", "text": "Tutar hatali"}], got
    # An empty message class is legitimate and must still be carried.
    assert ext.raw_opts("MSAG", "<mc:messageClass/>") == {"messages": []}
    # DAD -> NR4, 2026-12-15: the XML attribute travelled escaped, the engine
    # escaped it again and NR4 stored "&amp;1"; a 73-character text grew past 73.
    text = "The confirmation cannot be posted because the goods receipt batch status&"
    xml = ('<mc:messageClass><mc:message mc:msgno="004" mc:msgtext="The confirmation '
           'cannot be posted because the goods receipt batch status&amp;"/>'
           '<mc:message mc:msgno="006" mc:msgtext="The batch is &quot;On Hold&quot; for &amp;1"/>'
           '</mc:messageClass>')
    got = ext.raw_opts("MSAG", xml)["messages"]
    assert got[0]["text"] == text and len(text) == 73, got
    assert got[1]["text"] == 'The batch is "On Hold" for &1', got


def t_domain_fixed_values_travel():
    """A domain's value range (F4 list) lost every fixed value in a transfer, silently:
    the create and the activation succeeded and the target domain had no range."""
    xml = ("<doma:domain><doma:datatype>CHAR</doma:datatype><doma:length>1</doma:length>"
           "<doma:fixValues>"
           "<doma:fixValue><doma:low>A</doma:low><doma:text>Aktif</doma:text></doma:fixValue>"
           "<doma:fixValue><doma:low>B</doma:low><doma:text>Pasif</doma:text></doma:fixValue>"
           "<doma:fixValue><doma:low>C</doma:low></doma:fixValue>"
           "<doma:fixValue><doma:low></doma:low><doma:text>no value</doma:text></doma:fixValue>"
           "</doma:fixValues></doma:domain>")
    got = ext.raw_opts("DOMA", xml)
    assert got.get("fixed_values") == [{"value": "A", "text": "Aktif"},
                                       {"value": "B", "text": "Pasif"},
                                       {"value": "C", "text": "C"}], got
    # a domain with no range has no key at all (not an empty list), so "none" and
    # "the range failed to carry" cannot be mixed up on the other side
    assert "fixed_values" not in ext.raw_opts(
        "DOMA", "<doma:domain><doma:datatype>CHAR</doma:datatype><doma:length>1</doma:length></doma:domain>")


def t_fixed_values_survive_the_plan_file():
    """The plan is YAML: a list of dicts that falls into the generic branch is written as
    a Python repr string and comes back as a STRING -- the shape that looked like 'none'."""
    import tempfile
    objs = [{"type": "DOMA", "from": "ZA_STATUS", "to": "ZB_STATUS", "order": 1, "select": True,
             "opts": {"datatype": "CHAR", "length": "1",
                      "fixed_values": [{"value": "A", "text": "Aktif: yes"},
                                       {"value": "1", "text": "Bir"}]}}]
    meta = {"name": "t", "created": "2026-10-19", "reason": "r", "source_conn": "s",
            "source_system": "u", "source_client": "100", "source_package": "ZP",
            "target_conn": "", "target_system": "", "target_client": "", "to_package": "ZT",
            "transport": "T1", "catalog": "standard", "prefix_from": "ZA_", "prefix_to": "ZB_"}
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "plan.yaml"
        ext.write_plan(p, meta, objs)
        back = dep.yaml.safe_load(p.read_text(encoding="utf-8"))
    fv = back["objects"][0]["opts"]["fixed_values"]
    assert isinstance(fv, list) and fv == [{"value": "A", "text": "Aktif: yes"},
                                           {"value": "1", "text": "Bir"}], fv


def t_deploy_forwards_fixed_values_only_when_there_are_some():
    src = (Path(dep.__file__)).read_text(encoding="utf-8")
    assert 'opts["fixed_values"]' in src and 'if opts.get("fixed_values")' in src


# --- 3: the rename map -------------------------------------------------------

PLAN_OBJS = [
    {"type": "TABL", "from": "ZREA_CC_CALL", "to": "ZKIB_CC_CALL", "select": True},
    {"type": "TABL", "from": "ZREA_CC_CALLD", "to": "ZKIB_CC_CALLD", "select": True},
    # deselected because it is ALREADY on the target
    {"type": "TABL", "from": "ZREA_GDP_LOG", "to": "ZKIB_GDP_LOG", "select": False,
     "exists_on_target": True},
    {"type": "FUGR", "from": "ZREA_FG01", "to": "ZKIB_FG01", "select": True},
    {"type": "CLAS", "from": "ZREA_OLD", "to": "-", "select": False, "via": "skip"},
]


def t_map_covers_deselected_objects():
    m = ren.build_map(PLAN_OBJS)
    assert m.get("ZREA_GDP_LOG") == "ZKIB_GDP_LOG", \
        "a deselected object's references would keep the SOURCE name"


def t_map_excludes_skipped_objects():
    m = ren.build_map(PLAN_OBJS)
    assert "ZREA_OLD" not in m, "a via:skip row was mapped to a non-name"


def t_map_carries_the_package():
    m = ren.build_map(PLAN_OBJS, "ZREA_DENEME", "ZCMTEST")
    assert m.get("ZREA_DENEME") == "ZCMTEST", \
        "packageRef and program headers would keep the source package"


def t_fugr_includes_are_enumerated():
    m = ren.build_map(PLAN_OBJS)
    for suffix in ("TOP", "UXX", "F01", "O01", "U99"):
        assert m.get("LZREA_FG01" + suffix) == "LZKIB_FG01" + suffix, suffix


def t_word_boundary_does_not_eat_longer_names():
    m = {"ZREA_CC_CALL": "ZKIB_CC_CALL"}
    out, sites = ren.apply_map("SELECT * FROM zrea_cc_calld.", m)
    assert "ZKIB" not in out.upper(), out
    assert not sites


def t_literals_are_renamed_too():
    m = {"Z_REA_FM": "Z_KIB_FM", "ZREA_P_RPT": "ZKIB_P_RPT"}
    out, sites = ren.apply_map("CALL FUNCTION 'Z_REA_FM'.\nSUBMIT zrea_p_rpt.", m)
    assert "Z_KIB_FM" in out and "ZKIB_P_RPT" in out, out
    assert len(sites) == 2, sites


def t_longest_name_wins():
    m = {"ZREA_A": "ZKIB_A", "ZREA_A_B": "ZKIB_A_B"}
    out, _ = ren.apply_map("DATA lv TYPE zrea_a_b.", m)
    assert "ZKIB_A_B" in out, out


def t_a_target_that_is_also_a_source_is_renamed_once():
    """Renumbering inside one scheme (001 -> 002, 002 -> 003): both came out as 003."""
    names = ["ZPP_001_T_A", "ZPP_002_T_A", "ZPP_003_T_A"]
    text = "SELECT * FROM zpp_001_t_a.\nzpp_002_t_a = ZPP_001_T_A."
    up = {names[0]: names[1], names[1]: names[2]}
    for m in (up, dict(reversed(list(up.items())))):
        out, sites = ren.apply_map(text, m)
        assert out == "SELECT * FROM ZPP_002_T_A.\nZPP_003_T_A = ZPP_002_T_A.", out
        assert len(sites) == 3, sites
    out, _ = ren.apply_map(text, {names[0]: names[1], names[1]: names[0]})
    assert out == "SELECT * FROM ZPP_002_T_A.\nZPP_001_T_A = ZPP_002_T_A.", "a swap: " + out
    out, _ = ren.apply_map("zpp_1 zpp_1_long", {"ZPP_1": "ZPP_1_LONG", "ZPP_1_LONG": "ZPP_2"})
    assert out == "ZPP_1_LONG ZPP_2", out


# --- 4: deploy-side judgement ------------------------------------------------

class FakeSession:
    def __init__(self, source):
        self.source = source
        self.calls = []

    def call(self, tool, **kw):
        self.calls.append(tool)
        return {"ok": True, "source": self.source}


BARE = ("@EndUserText.label : 'x'\ndefine table zkib_gdp_log {\n\n"
        "  key client : abap.clnt not null;\n\n}")
REAL = ("define table zkib_gdp_log {\n  key mandt : mandt not null;\n"
        "  key log_id : sysuuid_c32 not null;\n  payload : abap.string(0);\n}")


def t_bare_shell_is_recognised():
    assert dep.is_bare_shell(FakeSession(BARE), "ZKIB_GDP_LOG", "table") is True


def t_real_table_is_never_acked():
    assert dep.is_bare_shell(FakeSession(REAL), "ZKIB_GDP_LOG", "table") is False
    # An unreadable object must not be treated as empty either.
    assert dep.is_bare_shell(FakeSession(""), "ZKIB_GDP_LOG", "table") is False


def t_shell_first_types_are_the_source_bearing_ones():
    assert dep.SHELL_FIRST == {"TABL", "STRU", "BDEF", "SRVD", "DDLS"}


def t_failure_reason_keeps_the_engine_log():
    res = {"error": "create_shell_failed",
           "log": "x" * 50 + "[ERROR] [400] Failed to create table shell ZFOO"}
    got = dep.why(res)
    assert "400" in got, "the run file would lose the only actionable detail"


def t_empty_source_is_not_metadata():
    """An include with no source answers 200 and no body at /source/main; the bare
    path then serves its metadata XML. That XML must never become the payload."""
    from types import SimpleNamespace

    class Session:
        def get(self, url, timeout=0):
            body = "" if url.endswith("/source/main") else '<?xml version="1.0"?><adtcore:x/>'
            return SimpleNamespace(status_code=200, text=body)

    client = SimpleNamespace(adt_client=SimpleNamespace(session=Session(), url="https://h"))
    got = ext.read_payload(client, "INCL", "ZX_EMPTY_INCLUDE")
    assert got.strip() == "", "empty include read as %r" % got[:40]
    assert got, "an empty include must still count as read (it exists)"
    # a metadata type still reads its XML
    assert ext.read_payload(client, "DOMA", "ZX_DOMA").startswith("<?xml")


def t_reconcile_never_writes():
    """A stage whose job is to report the truth must not be able to change it."""
    src = (_HERE / "transfer_reconcile.py").read_text(encoding="utf-8")
    called = set()
    for line in src.splitlines():
        if "s.call(" in line and not line.strip().startswith("#"):
            called.add(line.split('s.call("')[1].split('"')[0])
    write_tools = {"adt_push", "adt_create", "adt_create_ddic_shell", "adt_activate",
                   "adt_create_service_binding", "adt_publish_service_binding",
                   "adt_delete_object", "adt_set_transport", "adt_message_class"}
    leaked = called & write_tools
    assert not leaked, "reconcile calls write tools: %s" % sorted(leaked)


_META = {
    "name": "t", "created": "2026-08-13", "reason": "test",
    "source_conn": ".transfer/source", "source_system": "NR4", "source_client": "100",
    "source_package": "ZGNL_PP_001", "target_conn": ".", "target_system": "NS4",
    "target_client": "100", "to_package": "ZCMTEST", "transport": "NS4K900135",
    "catalog": "library", "prefix_from": "ZGNL_", "prefix_to": "ZTST_",
}


def t_untransferable_types_stay_in_the_plan():
    """Rule 6. Measured on ZGNL_PP_001, 2026-08-13: transaction ZGNLPP001 and the
    table-maintenance object ZGNL_PP_001_T_DPS were dropped to a console line, so
    the plan claimed 13 of 13 while two objects had never left the source."""
    import tempfile
    import yaml
    objs = [{"type": "TRAN", "from": "ZGNLPP001", "to": "ZTSTPP001", "order": 50,
             "select": False, "via": "request", "note": "transaction code"},
            {"type": "DTEL", "from": "ZGNL_E_X", "to": "ZTST_E_X", "order": 2,
             "select": True}]
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "plan.yaml"
        ext.write_plan(path, _META, objs)
        text = path.read_text(encoding="utf-8")
        rows = yaml.safe_load(text)["objects"]
    assert "ZGNLPP001" in text, "the untransferable object never reached the plan"
    assert "via:" in text, "the row was written without via -> deploy would try it"
    by_name = {r["from"]: r for r in rows}
    assert by_name["ZGNLPP001"].get("via") == "request", by_name["ZGNLPP001"]
    # The rows that DO travel must not acquire a via -- `defaults: via: adt`
    # covers them, and writing it on every row would bury the exceptions.
    assert "via" not in by_name["ZGNL_E_X"], "via written on an ordinary row"
    # Mirrors the filter in transfer_deploy.py: select AND effective via == adt.
    default_via = yaml.safe_load(text).get("defaults", {}).get("via")
    deployable = [r["from"] for r in rows
                  if r.get("select") and (r.get("via") or default_via) == "adt"]
    assert deployable == ["ZGNL_E_X"], deployable


def t_not_via_adt_is_wired_to_the_extractor():
    """The constant existed and nothing imported it, so the rule it encodes was
    documented and unimplemented for as long as both were in the repo."""
    assert "TRAN" in tt.NOT_VIA_ADT and "DYNP" in tt.NOT_VIA_ADT
    assert ext.NOT_VIA_ADT is tt.NOT_VIA_ADT, "extract does not import the table"
    src = (_HERE / "transfer_extract.py").read_text(encoding="utf-8")
    assert "NOT_VIA_ADT.get(" in src, "the table is imported but never consulted"


class FakeTadir:
    """Answers the one TADIR query also_object_rows makes, rows in a fixed order."""
    def __init__(self, rows):
        self.rows = rows
        self.queries = []

    def run_sql_query(self, sql, max_rows=100):
        self.queries.append((sql, max_rows))
        return {"data": self.rows[:max_rows]}


def t_also_object_prefers_the_carriable_type():
    """Measured on ZPP_020_DDL_CHR, 2026-08-24: TADIR holds the CDS view (DDLS)
    and a generated STOB under the same name; taking the first row picked the
    STOB whenever SAP returned it first, and the view was never transferred."""
    for rows in ([["STOB", "ZPP_020"], ["DDLS", "ZPP_020"]],
                 [["DDLS", "ZPP_020"], ["STOB", "ZPP_020"]]):
        got = ext.also_object_rows(FakeTadir(rows), "ZPP_020_DDL_CHR")
        assert len(got) == 1, (rows, got)
        row = got[0]
        assert row["type"] == "DDLS", (rows, row)
        assert row.get("select") is True and "via" not in row, row
        assert row["from_package"] == "ZPP_020", row


def t_also_object_keeps_what_adt_cannot_carry():
    """Measured on ZPP_020_V_CHR, 2026-08-24: an --also-object name ADT cannot
    carry was dropped to a console line, so the SQL view under a transferred CDS
    view was neither listed nor renamed and residue.md still read clean."""
    got = ext.also_object_rows(FakeTadir([["VIEW", "ZPP_020"]]), "ZPP_020_V_CHR")
    assert len(got) == 1, "the object fell out of the plan"
    row = got[0]
    assert row["via"] == "request" and row["select"] is False, row
    assert row["type"] == "VIEW" and row["from_package"] == "ZPP_020", row
    assert row["note"], "a deferred row must say why"
    # It must be written exactly like the package listing's deferred rows.
    listed = ext.deferred_row("VIEW", "ZPP_020_V_CHR")
    assert {k: row[k] for k in listed} == listed, (row, listed)


def t_also_object_unknown_name_is_none():
    assert ext.also_object_rows(FakeTadir([]), "ZNOPE") == []


def t_also_object_skips_generated_rows():
    got = ext.also_object_rows(FakeTadir([["SICF", "ZX"], ["IWSG", "ZX"]]), "ZX_SRV")
    assert len(got) == 1 and got[0]["via"] == "request", got


def t_value_help_search_helps_enter_the_plan():
    """DAD -> NR4 2026-12-15: ZPH_PP052T_HP stopped on "Search help ZQM_007_SH_ARBPL
    not active"; the search help was listed only in external.md."""
    class Sap:
        def __init__(self):
            self.sql = []

        def run_sql_query(self, q, max_rows=0):
            self.sql.append(q)
            if "FROM DD35L" in q:
                return {"data": [["ZT_HP", "ZQM_SH_ARBPL"], ["ZT_HP", "H_T001W"],
                                 ["ZT_HP", "ZQM_SH_ARBPL"]]}
            if "FROM DD04L" in q:
                return {"data": [["ZE_X", "YSH_X"]]}
            if "FROM TADIR" in q:
                return {"data": [["SHLP", "ZQM_007"]]}
            raise AssertionError(q)
    objs = [{"type": "TABL", "from": "ZT_HP"}, {"type": "DTEL", "from": "ZE_X"},
            {"type": "PROG", "from": "ZP"}]
    s = Sap()
    got = ext.value_help_shlps(s, objs)
    assert got == {"ZQM_SH_ARBPL": "ZT_HP", "YSH_X": "ZE_X"}, got   # SAP's own is not ours
    assert all("AS4LOCAL = 'A'" in q for q in s.sql), s.sql
    assert not ext.value_help_shlps(Sap(), [{"type": "PROG", "from": "ZP"}])
    row = ext.also_object_rows(Sap(), "ZQM_SH_ARBPL")
    assert len(row) == 1 and row[0]["via"] == "request" and "shlp-create" in row[0]["note"], row

    class Down(Sap):
        def run_sql_query(self, q, max_rows=0):
            raise RuntimeError("no free SQL")
    try:
        ext.value_help_shlps(Down(), objs)
    except SystemExit as e:
        assert "Nothing was written" in str(e), e
    else:
        raise AssertionError("an unreadable DD35L must stop the extract")
    src = Path(ext.__file__).read_text(encoding="utf-8")
    assert "value_help_shlps(client, objs)" in src



def t_builtin_types_bind_to_sap_standard_domains():
    """DAD -> NR4 2026-12-15: "plan is missing domain_name" for ZPP_031 E_LTEXT (STRING)
    and ZPP_034 E_DAY (INT1); only CHAR/NUMC had a domain."""
    def dtel(dt, length, dec="0"):
        return ("<dtel:typeKind>predefinedAbapType</dtel:typeKind><dtel:dataType>%s</dtel:dataType>"
                "<dtel:dataTypeLength>%s</dtel:dataTypeLength><dtel:dataTypeDecimals>%s"
                "</dtel:dataTypeDecimals><dtel:typeName></dtel:typeName>" % (dt, length, dec))
    dom = lambda *a: ext.raw_opts("DTEL", dtel(*a)).get("domain")
    assert dom("STRING", "000000") == "STRING"
    assert dom("INT1", "000003") == "INT1"
    assert dom("RAWSTRING", "000000") == "RAWSTRING"
    assert dom("DECFLOAT34", "000034") == "D34N"
    assert dom("CHAR", "000010") == "CHAR10"
    assert dom("XSTRING", "000000") is None, "SAP's XSTRING domain is CHAR 1024"
    assert dom("INT4", "000005") is None, "a length that is not the domain's binds nothing"
    assert dom("DEC", "000015", "3") is None


def t_a_carried_data_elements_domain_enters_the_plan():
    """DAD -> NR4 2026-12-15: ZQM_011_E_STATUS came with --also-object, its domain
    ZQM_011_D_STATUS (another package) did not."""
    class Sap:
        def run_sql_query(self, q, max_rows=0):
            assert "FROM DD04L" in q and "AS4LOCAL = 'A'" in q, q
            return {"data": [["ZQM_011_E_STATUS", "ZQM_011_D_STATUS"], ["ZE_STD", "MATNR"],
                             ["ZE_IN", "ZD_IN"], ["ZE_BI", ""]]}
    objs = [{"type": "DTEL", "from": "ZQM_011_E_STATUS"}, {"type": "DTEL", "from": "ZE_STD"},
            {"type": "DTEL", "from": "ZE_IN"}, {"type": "DOMA", "from": "ZD_IN"},
            {"type": "DTEL", "from": "ZE_BI"}]
    assert ext.dtel_domains(Sap(), objs) == {"ZQM_011_D_STATUS": "ZQM_011_E_STATUS"}
    assert not ext.dtel_domains(Sap(), [{"type": "PROG", "from": "ZP"}])
    src = Path(ext.__file__).read_text(encoding="utf-8")
    assert "dtel_domains(client, objs)" in src and "nm.target(dom)" in src


def t_a_table_goes_without_a_value_help_the_target_lacks():
    """A search help on the table that uses it (ZPP_009_T_WROOM, DAD -> NR4 2026-12-15)
    cannot go first; NS4 answered the table's push with "Search help ... not active"."""
    src = ("define table zt {\n  key mandt : mandt not null;\n  key code : char10 not null\n"
           "    with value help zsh_code\n      where code = zt.code\n        and x = zt.x;\n"
           "  room : char4\n    with value help zsh_other;\n  descr : char40;\n}\n")
    msg = ("Activation failed / Activation was cancelled. / Search field ZT-CODE of search help "
           "interface: Search help ZSH_CODE not active / TABL ZT was not activated")
    missing = {m.upper() for m in dep.MISSING_SHLP.findall(msg)}
    assert missing == {"ZSH_CODE"}, missing
    out, removed = dep.strip_value_helps(src, missing)
    assert removed == ["ZSH_CODE"], removed
    assert "zsh_code" not in out and "key code : char10 not null;" in out, out
    assert "with value help zsh_other;" in out, "a search help the target has stays"
    dsrc = Path(dep.__file__).read_text(encoding="utf-8")
    assert 'step="value-help"' in dsrc and "--only %s:%s" in dsrc


def t_payload_keeps_sap_lines():
    """DAD zpp_007 2026-12-15: CRLF from ADT written in text mode became CR CR LF, and
    every line of every source arrived followed by a blank one."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "x.src"
        ext.write_payload(f, "  INCLUDE LZTOP.\r\n  INCLUDE LZUXX.\r\n")
        assert f.read_bytes() == b"  INCLUDE LZTOP.\n  INCLUDE LZUXX.\n", f.read_bytes()
        assert f.read_text(encoding="utf-8").splitlines() == ["  INCLUDE LZTOP.", "  INCLUDE LZUXX."]
    src = Path(ext.__file__).read_text(encoding="utf-8")
    assert "write_text(text" not in src and "write_text(isrc" not in src and "write_text(fsrc" not in src


def t_also_object_takes_a_table_and_its_maintenance_group():
    """DAD ZQM_007_T_HP, 2026-12-15: TABL and its SE54 FUGR share the name; only the
    FUGR came, and a report stopped on "ZPH_PP052T_HP is not declared"."""
    real = ext.resolve_tabl
    ext.resolve_tabl = lambda client, name: "TABL"
    try:
        for rows in ([["FUGR", "ZQM_007"], ["TABL", "ZQM_007"]],
                     [["TABL", "ZQM_007"], ["FUGR", "ZQM_007"]]):
            got = ext.also_object_rows(FakeTadir(rows), "ZQM_007_T_HP")
            assert sorted(r["type"] for r in got) == ["FUGR", "TABL"], (rows, got)
            assert all(r["select"] and "via" not in r for r in got), got
    finally:
        ext.resolve_tabl = real
    src = Path(ext.__file__).read_text(encoding="utf-8")
    # The caller keys on type + name, so a name already listed as one type still
    # brings its other type in.
    assert 'have = {(o["type"], o["from"]) for o in objs}' in src
# --- 5: the project name map -------------------------------------------------

import subprocess  # noqa: E402
import tempfile  # noqa: E402

import name_map as nmap  # noqa: E402

_MAP = """prefixes:
  - {from: ZPP_000_, to: ZPH_PP046_}
  - {from: ZPP_022_, to: ZPH_PP059_}
  - {from: ZPP_008_, to: ZPH_PP053_}
names:
  - {from: ZPP_000, to: ZPH_PP046}
  - {from: ZPP_000_T_MATTYP, to: ZPH_PP046_T_MTYP}
residue_pattern: 'ZPP_?\\d{3}'
"""


def _nm():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "naming-map.yaml"
        f.write_text(_MAP, encoding="utf-8")
        return nmap.NameMap.load(f)


def t_name_map_exact_then_longest_prefix():
    nm = _nm()
    assert nm.target("ZPP_000_T_MATTYP") == "ZPH_PP046_T_MTYP"   # exact wins
    assert nm.target("ZPP_022_P_ON_HAND_QTY") == "ZPH_PP059_P_ON_HAND_QTY"
    assert nm.target("zpp_000") == "ZPH_PP046"                   # message class
    assert nm.target("ZPP_099_P_X") is None                      # not covered
    assert nm.target("ZOTHER_X") is None


def t_name_map_derives_sap_spellings():
    """LZPP_008_FG_001I01 has no word boundary around the group name, so the group's
    own rename never reaches it; lock objects carry an E and generated modules."""
    nm = _nm()
    assert nm.target("LZPP_008_FG_001I01") == "LZPH_PP053_FG_001I01"
    assert nm.target("SAPLZPP_008_FG_001") == "SAPLZPH_PP053_FG_001"
    assert nm.target("EZPP_000_LOCK") == "EZPH_PP046_LOCK"
    assert nm.target("ENQUEUE_EZPP_000_LOCK") == "ENQUEUE_EZPH_PP046_LOCK"


def t_name_map_refuses_bad_input():
    for bad in ("prefixes:\n  - {from: ZPP_000_, to: ZA_}\n  - {from: ZPP_000_, to: ZB_}\n",
                "prefixes:\n  - {from: MARA, to: ZMARA}\n",
                "names:\n  - {from: EMARA, to: EZMARA}\n",
                "prefixes:\n  - {from: ZPP_000_}\n"):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.yaml"
            f.write_text(bad, encoding="utf-8")
            try:
                nmap.NameMap.load(f)
            except nmap.NameMapError:
                continue
            raise AssertionError("accepted: %r" % bad)


def t_extract_proposes_from_the_map():
    nm = _nm()
    assert ext.propose("ZPP_022_P_X", "ZPP_022_", "ZPH_PP013_", nm) == ("ZPH_PP059_P_X", "")
    name, note = ext.propose("ZXCCAU01", "", "", nm)
    assert name == "ZXCCAU01" and "not covered" in note
    # Without a map, the single pair behaves exactly as before.
    assert ext.propose("ZPP_022_P_X", "ZPP_022_", "ZPH_PP013_") == ("ZPH_PP013_P_X", "")


def t_length_limits_cover_every_type():
    assert tt.too_long("ZPH_PP046_T_MATTYP", "TABL"), "18-char table accepted"
    assert not tt.too_long("ZPH_PP046_T_MTYP", "TABL")
    assert tt.too_long("Z" * 27, "FUGR") and not tt.too_long("Z" * 26, "FUGR")
    assert tt.too_long("Z" * 21, "TRAN")
    # ADT refuses a report or include over 30 (NR4 and NS4, 2026-12-15:
    # ZPH_PP052_I_FINISHED_GOOD_LB_CLS, 32, "Program name too long").
    assert tt.too_long("ZPH_PP052_I_FINISHED_GOOD_LB_CLS", "INCL")
    assert tt.too_long("Z" * 31, "PROG") and not tt.too_long("Z" * 30, "PROG")


_SRC = ("REPORT zpp_022_p_on_hand_qty.\n"
        "INCLUDE lzpp_008_fg_001i01.\n"
        "SELECT * FROM zpp_000_t_mattyp INTO TABLE @DATA(lt).\n"
        "MESSAGE e001(zpp_000).\n")


def _rename_run(extra_rows="", src=_SRC, map_text=_MAP, ddls=None, desc="Stock on hand"):
    d = tempfile.mkdtemp()
    base = Path(d)
    (base / "naming-map.yaml").write_text(map_text, encoding="utf-8")
    (base / "payload" / "PROG").mkdir(parents=True)
    (base / "payload" / "PROG" / "ZPP_022_P_ON_HAND_QTY.abap").write_text(src, encoding="utf-8")
    rows = ("  - type: PROG\n    from: ZPP_022_P_ON_HAND_QTY\n    to: ZPH_PP059_P_ON_HAND_QTY\n"
            "    order: 30\n    select: true\n    payload: payload/PROG/ZPP_022_P_ON_HAND_QTY.abap\n"
            + ("    description: \"%s\"\n" % desc if desc else ""))
    if ddls:
        (base / "payload" / "DDLS").mkdir(parents=True)
        (base / "payload" / "DDLS" / "ZPP_022_DDL_X.asddls").write_text(ddls, encoding="utf-8")
        rows += ("  - type: DDLS\n    from: ZPP_022_DDL_X\n    to: ZPH_PP059_DDL_X\n"
                 "    order: 20\n    select: true\n    payload: payload/DDLS/ZPP_022_DDL_X.asddls\n")
    plan = ("version: 1\nsource: {package: ZPP_022}\ntarget: {package: ZPH_PP059}\n"
            "naming:\n  rule:\n    prefix: {from: ZPP_022_, to: ZPH_PP059_}\n"
            "  map: naming-map.yaml\ndefaults: {via: adt}\nobjects:\n" + rows + extra_rows)
    (base / "plan.yaml").write_text(plan, encoding="utf-8")
    r = subprocess.run([sys.executable, str(_HERE / "transfer_rename.py"),
                        "--plan", str(base / "plan.yaml")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r, base


def t_rename_repoints_other_plans_objects():
    """The defect the map exists for: ZPP_022's code calls ZPP_000's table, which is
    not a row of ZPP_022's plan. A single prefix left it pointing at the source and
    the residue scan, anchored on ZPP_022_, read clean."""
    r, base = _rename_run()
    assert r.returncode == 0, r.stdout + r.stderr
    out = (base / "out" / "PROG" / "ZPH_PP059_P_ON_HAND_QTY.abap").read_text(encoding="utf-8").upper()
    assert "ZPH_PP046_T_MTYP" in out and "ZPP_000_T_MATTYP" not in out, out
    assert "LZPH_PP053_FG_001I01" in out, out
    assert "E001(ZPH_PP046)" in out, out
    assert "_No source-prefix names survived" in (base / "reports" / "residue.md").read_text(
        encoding="utf-8")


def t_residue_covers_every_project_prefix():
    r, base = _rename_run(src=_SRC + "CALL FUNCTION 'ZPP_099_FM_X'.\n")
    assert r.returncode == 0, r.stdout + r.stderr
    residue = (base / "reports" / "residue.md").read_text(encoding="utf-8")
    assert "ZPP_099_FM_X" in residue, "a source name outside every mapped prefix read clean"


def t_blocked_row_stops_rename():
    row = ("  - type: TABL\n    from: ZPP_022_T_X\n    to: ZPH_PP059_T_X\n    order: 5\n"
           "    select: true\n    blocked: exists\n")
    r, base = _rename_run(extra_rows=row)
    assert r.returncode == 2, r.stdout
    assert "Blocked rows" in (base / "reports" / "collisions.md").read_text(encoding="utf-8")
    assert not (base / "out").exists(), "something was written"


def t_over_long_names_stop_rename():
    row = ("  - type: TABL\n    from: ZPP_022_T_LONGER\n    to: ZPH_PP059_T_LONGER\n"
           "    order: 5\n    select: true\n")
    r, base = _rename_run(extra_rows=row)
    assert r.returncode == 2, r.stdout
    assert "ZPH_PP059_T_LONGER" in (base / "reports" / "lengths.md").read_text(encoding="utf-8")
    ddls = "@AbapCatalog.sqlViewName: 'ZPP_022_V_CHRXY'\ndefine view ZPP_022_DDL_X as select from mara { matnr }\n"
    r, base = _rename_run(ddls=ddls)
    assert r.returncode == 2, r.stdout
    assert "ZPH_PP059_V_CHRXY" in (base / "reports" / "lengths.md").read_text(encoding="utf-8")


def t_missing_map_file_stops_rename():
    r, base = _rename_run()
    (base / "naming-map.yaml").unlink()
    r = subprocess.run([sys.executable, str(_HERE / "transfer_rename.py"),
                        "--plan", str(base / "plan.yaml")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 2, r.stdout


def t_name_map_accepts_shared_prefix_and_lock_names():
    """The DAD project folds two name groups (ZPP_093_, ZQM_093_) into one target
    prefix and maps lock objects (EZ...) by name; both are legitimate."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "m.yaml"
        f.write_text("prefixes:\n  - {from: ZPP_093_, to: ZPH_PP077_}\n"
                     "  - {from: ZQM_093_, to: ZPH_PP077_}\n"
                     "names:\n  - {from: EZMM_000_LO_BATC, to: EZPH_LO_BATC}\n", encoding="utf-8")
        nm = nmap.NameMap.load(f)
    assert nm.target("ZQM_093_T_X") == "ZPH_PP077_T_X"
    assert nm.target("EZMM_000_LO_BATC") == "EZPH_LO_BATC"


def t_rename_stops_when_two_names_meet_one_target():
    text = "prefixes:\n  - {from: ZPP_022_, to: ZPH_PP059_}\n  - {from: ZPP_093_, to: ZPH_PP077_}\n" \
           "  - {from: ZQM_093_, to: ZPH_PP077_}\n"
    r, base = _rename_run(src=_SRC.replace("zpp_000_t_mattyp", "zpp_093_t_x")
                          + "SELECT * FROM zqm_093_t_x INTO TABLE @DATA(l2).\n", map_text=text)
    assert r.returncode == 2, r.stdout
    assert "ZPH_PP077_T_X" in (base / "reports" / "collisions.md").read_text(encoding="utf-8")
    assert not (base / "out").exists()


def t_description_is_read_from_the_source_document():
    xml = ('<program:abapProgram adtcore:description="Recipe &amp; batch &quot;A&quot;" '
           'adtcore:name="ZX"><adtcore:packageRef adtcore:description="other"/>')
    assert ext.description_of(xml) == 'Recipe & batch "A"', ext.description_of(xml)
    assert ext.description_of("") == ""


def t_descriptions_survive_the_plan_file():
    import tempfile
    objs = [{"type": "FUGR", "from": "ZA_FG", "to": "ZB_FG", "order": 1, "select": True,
             "description": 'Recipe: "PAI" \\ #1',
             "opts": {"function_modules": [{"from": "ZA_FM", "to": "ZB_FM",
                                            "description": "Read: recipe"}]}}]
    meta = {"name": "t", "created": "2026-12-14", "reason": "r", "source_conn": "s",
            "source_system": "u", "source_client": "100", "source_package": "ZP",
            "target_conn": "", "target_system": "", "target_client": "", "to_package": "ZT",
            "transport": "T1", "catalog": "standard", "prefix_from": "ZA_", "prefix_to": "ZB_"}
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "plan.yaml"
        ext.write_plan(p, meta, objs)
        back = dep.yaml.safe_load(p.read_text(encoding="utf-8"))["objects"][0]
    assert back["description"] == 'Recipe: "PAI" \\ #1', back["description"]
    assert back["opts"]["function_modules"][0]["description"] == "Read: recipe", back


def t_descriptions_are_renamed_and_scanned():
    r, base = _rename_run(desc="Stock of ZPP_022_P_ON_HAND_QTY via ZPP_099_FM_X")
    assert r.returncode == 0, r.stdout + r.stderr
    got = json.loads((base / "out" / "descriptions.json").read_text(encoding="utf-8"))
    d = got["PROG/ZPH_PP059_P_ON_HAND_QTY"]
    assert "ZPH_PP059_P_ON_HAND_QTY" in d and "ZPP_022_" not in d, d
    residue = (base / "reports" / "residue.md").read_text(encoding="utf-8")
    assert "| description | ZPP_099_FM_X" in residue, residue
    r, base = _rename_run(desc="")
    assert r.returncode == 0, r.stdout
    assert "PROG/ZPH_PP059_P_ON_HAND_QTY" in (base / "reports" / "descriptions.md").read_text(
        encoding="utf-8"), "a row without a description was not reported"


def t_deploy_never_invents_a_description():
    src = Path(dep.__file__).read_text(encoding="utf-8")
    assert not re.search(r'"Migrated from %s"\s*%', src), "a placeholder description is back"
    tmp = Path(tempfile.mkdtemp())
    assert dep.description_for({}, tmp, "PROG", "ZX") == ""
    assert dep.description_for({"PROG/ZX": "Own"}, tmp, "PROG", "ZX") == "Own"
    (tmp / "out" / "DDLS").mkdir(parents=True)
    (tmp / "out" / "DDLS" / "ZV.asddls").write_text(
        "@EndUserText.label: 'Recipe view'\ndefine view entity ZV as select from mara { matnr }",
        encoding="utf-8")
    assert dep.description_for({}, tmp, "DDLS", "ZV") == "Recipe view"
    assert "--descriptions-only" in src and "adt_set_description" in src


def t_existence_is_checked_per_namespace():
    """NR4: another customer's transaction ZPH_PP046 blocked the message class
    ZPH_PP046. Only names in one SAP namespace collide."""
    assert not tt.same_namespace("MSAG", "TRAN/T")
    assert tt.same_namespace("MSAG", "MSAG/N")
    assert tt.same_namespace("DTEL", "TABL/DT"), "a table and a data element share a name space"
    assert tt.same_namespace("INCL", "PROG/P") and tt.same_namespace("INTF", "CLAS/OC")
    assert not tt.same_namespace("FUNC", "FUGR/F")
    assert tt.same_namespace("PROG", ""), "an unreadable hit must still count as a clash"
    src = Path(ext.__file__).read_text(encoding="utf-8")
    assert "same_namespace(" in src and src.count("= on_target(tclient, ") == 2, \
        "objects and modules both go through the rule"


def t_residue_sees_names_glued_after_an_underscore():
    r, base = _rename_run(src=_SRC + "DATA ms_zpp_000_t_mattyp TYPE zpp_000_t_mattyp.\n")
    assert r.returncode == 0, r.stdout + r.stderr
    out = (base / "out" / "PROG" / "ZPH_PP059_P_ON_HAND_QTY.abap").read_text(encoding="utf-8").upper()
    assert "MS_ZPP_000_T_MATTYP TYPE ZPH_PP046_T_MTYP" in out, "the local name is renamed or the type is not"
    residue = (base / "reports" / "residue.md").read_text(encoding="utf-8")
    assert "ZPP_000_T_MATTYP" in residue, residue


def t_rows_that_are_not_ours_stay_home():
    """DAD ZPP_000, 2026-12-14: 67 ZZ1_ rows, four SE54 groups and SAP's XCCA/XCSA
    were all selected and routed via adt."""
    tmg = {"ZPP_000_T_MATTYP"}
    assert "key-user" in ext.not_ours({"type": "DDLS", "from": "ZZ1_233NQ7XENO4X3XV2ZGMVZNADKA"}, tmg)
    assert "key-user" in ext.not_ours({"type": "DTEL", "from": "ZZ1_YIELD"}, tmg)
    assert "table-maintenance" in ext.not_ours({"type": "FUGR", "from": "ZPP_000_T_MATTYP"}, tmg)
    assert "SAP function group" in ext.not_ours({"type": "FUGR", "from": "XCCA"}, tmg)
    assert ext.not_ours({"type": "FUGR", "from": "ZPP_000_FG_X"}, tmg) == ""
    assert ext.not_ours({"type": "CLAS", "from": "ZPP_000_CL_EXITS"}, tmg) == ""
    assert ext.not_ours({"type": "FUGR", "from": "/ABC/FG"}, tmg) == ""

    class Fake:
        def run_sql_query(self, q, max_rows=0):
            assert "'SAPLZA'" in q and "'SAPLZB'" in q and "VIEWFRAME_" in q, q
            return {"data": [["SAPLZA"]]}
    assert ext.table_maintenance_groups(Fake(), ["ZA", "ZB"]) == {"ZA"}
    assert ext.table_maintenance_groups(Fake(), []) == set()


def t_maintenance_groups_long_names_view_groups_and_a_failed_query():
    """DAD ZPP_006, 2026-12-15: TABLEFRAME_ZPP_006_FG_EXPIRY_DATE passed FUNCNAME's
    30, SAP refused the query, and the refusal read as "no SE54 groups": three
    were carried. ZPP_008_V_MATKL holds VIEWFRAME_ only and was carried too."""
    long_name = "ZPP_006_FG_EXPIRY_DATE"
    seen = []

    class Sap:
        """Answers like TFDIR: by main program, a frame module in two groups."""
        frames = {"SAPLZPP_006_T_UNPACK": "TABLEFRAME_ZPP_006_T_UNPACK",
                  "SAPLZPP_008_V_MATKL": "VIEWFRAME_ZPP_008_V_MATKL"}

        def run_sql_query(self, q, max_rows=0):
            seen.append(q)
            for lit in re.findall(r"'([A-Z0-9_]+)'", q):
                assert lit.startswith("SAPL") and len(lit) <= 40, lit
            return {"data": [[p] for p in self.frames if "'%s'" % p in q]}
    got = ext.table_maintenance_groups(Sap(), [long_name, "ZPP_006_T_UNPACK", "ZPP_008_V_MATKL"])
    assert got == {"ZPP_006_T_UNPACK", "ZPP_008_V_MATKL"}, got
    assert "TABLEFRAME_" + long_name not in seen[0]

    class Refuses:
        def run_sql_query(self, q, max_rows=0):
            raise RuntimeError("[400] not a valid value for C(30,0)")
    try:
        ext.table_maintenance_groups(Refuses(), ["ZA"])
    except SystemExit as e:
        assert "TFDIR" in str(e) and "Nothing was written" in str(e), e
    else:
        raise AssertionError("a refused query must stop the extract, not read as 'none'")

    class ErrorReply:
        def run_sql_query(self, q, max_rows=0):
            return {"error": "query failed"}
    try:
        ext.table_maintenance_groups(ErrorReply(), ["ZA"])
    except SystemExit:
        pass
    else:
        raise AssertionError("an error reply must stop the extract")

    many = ["ZG%03d" % i for i in range(ext.TMG_BATCH + 3)]
    seen.clear()
    ext.table_maintenance_groups(Sap(), many)
    assert len(seen) == 2, "a long list is read in batches"


def t_table_type_key_travels():
    """DAD -> NR4, 2026-12-15: five sorted/hashed table types landed with the
    standard key; /ui2/cl_json=>name_mappings needs HASHED UNIQUE KEY abap."""
    xml = ('<ttyp:tableType><ttyp:rowType><ttyp:typeKind>dictionaryType</ttyp:typeKind>'
           '<ttyp:typeName>ZPH_S_MAP</ttyp:typeName></ttyp:rowType>'
           '<ttyp:accessType>hashed</ttyp:accessType>'
           '<ttyp:primaryKey ttyp:isVisible="true"><ttyp:definition>keyComponents</ttyp:definition>'
           '<ttyp:kind>unique</ttyp:kind><ttyp:components ttyp:isVisible="true">'
           '<ttyp:component ttyp:name="abap"/><ttyp:component ttyp:name="JSON"/></ttyp:components>'
           '<ttyp:alias/></ttyp:primaryKey></ttyp:tableType>')
    got = ext.raw_opts("TTYP", xml)
    assert got == {"row_type": "ZPH_S_MAP", "access_type": "hashed", "key_kind": "unique",
                   "key_definition": "keyComponents", "key_components": ["ABAP", "JSON"]}, got
    std = ext.raw_opts("TTYP", xml.replace("keyComponents", "standard").replace(
        '<ttyp:component ttyp:name="abap"/><ttyp:component ttyp:name="JSON"/>', ""))
    assert std["key_definition"] == "standard" and "key_components" not in std, std
    with tempfile.TemporaryDirectory() as d:
        pth = Path(d) / "plan.yaml"
        meta = {"name": "t", "created": "2026-12-15", "reason": "r", "source_conn": "s",
                "source_system": "u", "source_client": "100", "source_package": "ZP",
                "target_conn": "", "target_system": "", "target_client": "", "to_package": "ZT",
                "transport": "T1", "catalog": "standard", "prefix_from": "ZA_", "prefix_to": "ZB_"}
        ext.write_plan(pth, meta,
                       [{"type": "TTYP", "from": "ZA_TT", "to": "ZB_TT", "order": 1,
                         "select": True, "opts": got}])
        back = dep.yaml.safe_load(pth.read_text(encoding="utf-8"))["objects"][0]["opts"]
    assert back["key_components"] == ["ABAP", "JSON"], back
    src = Path(dep.__file__).read_text(encoding="utf-8")
    assert '"key_components": list(opts.get("key_components") or [])' in src
    assert '"key_definition": opts.get("key_definition", "standard")' in src


def t_group_includes_travel_top_first():
    """DAD -> NR4, 2026-12-15: a group arrived without its TOP and F01, and every
    module that read the group's data stopped on "... is unknown"."""
    class Fake:
        def __init__(self, rows=None, fail=False):
            self.rows, self.fail, self.q = rows or [], fail, ""

        def run_sql_query(self, q, max_rows=0):
            self.q = q
            if self.fail:
                return {"error": "SQL not allowed"}
            return {"data": [[r] for r in self.rows]}
    f = Fake(["LZA_FGF01", "LZA_FGUXX", "LZA_FGU01", "LZA_FG$01", "LZA_FGSAP", "LZA_FGTOP", "LZA_FGV01",
              "LZAXFGTOP", "LZA_FGD01"])
    assert ext.group_includes(f, "za_fg") == ["LZA_FGTOP", "LZA_FGD01", "LZA_FGF01"], \
        ext.group_includes(f, "za_fg")
    assert "LIKE 'LZA_FG%'" in f.q, f.q
    try:
        ext.group_includes(Fake(fail=True), "ZA_FG")
    except SystemExit as e:
        assert "TRDIR" in str(e)
    else:
        raise AssertionError("a failed include list must stop the extract")
    meta = {"name": "t", "created": "2026-12-15", "reason": "r", "source_conn": "s",
            "source_system": "u", "source_client": "100", "source_package": "ZP",
            "target_conn": "", "target_system": "", "target_client": "", "to_package": "ZT",
            "transport": "T1", "catalog": "standard", "prefix_from": "ZA_", "prefix_to": "ZB_"}
    with tempfile.TemporaryDirectory() as d:
        pth = Path(d) / "plan.yaml"
        fms = [{"from": "ZA_FM", "to": "ZB_FM", "processing": "update",
                "update_kind": "startImmediate"}, {"from": "ZA_FM2", "to": "ZB_FM2"}]
        ext.write_plan(pth, meta, [{"type": "FUGR", "from": "ZA_FG", "to": "ZB_FG", "order": 8,
                                    "select": True, "opts": {"includes": ["LZA_FGTOP"],
                                                             "function_modules": fms}}])
        back = dep.yaml.safe_load(pth.read_text(encoding="utf-8"))["objects"][0]["opts"]
    assert back["includes"] == ["LZA_FGTOP"], back
    # An update module keeps its kind; SAP makes its Vnn include on the target.
    assert back["function_modules"] == fms, back
    src = Path(ren.__file__).read_text(encoding="utf-8")
    assert '("FINC", inc, "L" + grp_to + inc[len("L" + grp_from):])' in src


def t_group_warns_on_an_explicit_vnn_include():
    """NR4 2026-12-15: the main program bound V01 explicitly and SAP bound it again;
    "A FORM already exists". The run says so instead of a bare activation failure."""
    src = ("  INCLUDE LZB_FGTOP.          \" Global Declarations\n"
           "  INCLUDE LZB_FGUXX.\n* INCLUDE LZB_FGV02.\n  INCLUDE lzb_fgv01.\n")
    assert dep.explicit_v_includes(src, "zb_fg") == ["INCLUDE lzb_fgv01."]
    assert dep.explicit_v_includes(src.replace("  INCLUDE lzb_fgv01.\n", ""), "ZB_FG") == []

    class S:
        def __init__(self, main):
            self.main, self.calls = main, []

        def call(self, tool, **k):
            self.calls.append(tool)
            return {"ok": True, "source": self.main} if tool == "adt_get_source" else {"ok": True}
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        (base / "out" / "FUNC").mkdir(parents=True)
        (base / "out" / "FUNC" / "ZB_FM.src").write_text("x", encoding="utf-8")
        s, results = S(src), []
        failed = dep.write_function_group(s, "ZB_FG", ("ZA_FG", []),
                                          [{"from": "ZA_FM", "to": "ZB_FM", "processing": "rfc"}],
                                          base, {"FUNC/ZB_FM": "M"}, "T1", results)
        warn = [r for r in results if r["status"] == "warning"]
        assert failed == 0 and len(warn) == 1 and "lzb_fgv01" in warn[0]["message"], results
        n, r2 = S(src), []
        dep.write_function_group(n, "ZB_FG", ("ZA_FG", []), [{"from": "ZA_FM", "to": "ZB_FM"}],
                                 base, {"FUNC/ZB_FM": "M"}, "T1", r2)
        assert "adt_get_source" not in n.calls, "a group of normal modules is not read"


def t_group_writes_includes_then_modules_then_activates_together():
    """The modules of a group activate only with its includes; one at a time the
    first module checks against a TOP that is not active yet."""
    class S:
        def __init__(self):
            self.calls = []

        def call(self, tool, **k):
            self.calls.append((tool, k))
            if tool == "adt_write_function_module":
                return {"ok": False, "error": "fm_write_failed", "message": "activation"}
            return {"ok": True}

    class Refuses(S):
        def call(self, tool, **k):
            got = super().call(tool, **k)
            return {"ok": False, "error": "x", "message": "CL_ABAP_DIFF is unknown"} \
                if tool == "adt_activate" else got
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        for kind, n in (("FINC", "LZB_FGTOP"), ("FINC", "LZB_FGF01"), ("FUNC", "ZB_FM")):
            (base / "out" / kind).mkdir(parents=True, exist_ok=True)
            (base / "out" / kind / (n + ".src")).write_text("x", encoding="utf-8")
        s, results = S(), []
        failed = dep.write_function_group(
            s, "ZB_FG", ("ZA_FG", ["LZA_FGTOP", "LZA_FGF01"]),
            [{"from": "ZA_FM", "to": "ZB_FM", "processing": "update"}],
            base, {"FUNC/ZB_FM": "Module"}, "T1", results)
        r2, bad = [], Refuses()
        failed2 = dep.write_function_group(bad, "ZB_FG", ("ZA_FG", ["LZA_FGTOP"]),
                                           [{"from": "ZA_FM", "to": "ZB_FM"}], base,
                                           {"FUNC/ZB_FM": "Module"}, "T1", r2)
    fm_call = [k for t, k in s.calls if t == "adt_write_function_module"][0]
    assert fm_call.get("processing_type") == "update", fm_call
    assert "processing_type" not in [k for t, k in bad.calls if t == "adt_write_function_module"][0]
    assert failed2 == 1 and "CL_ABAP_DIFF is unknown" in r2[-1]["message"], r2
    tools = [(t, k.get("name")) for t, k in s.calls]
    assert tools == [("adt_write_function_group_include", "LZB_FGTOP"),
                     ("adt_write_function_group_include", "LZB_FGF01"),
                     ("adt_activate", None), ("adt_write_function_module", "ZB_FM"),
                     ("adt_activate", None), ("adt_get_source", "ZB_FG")], tools
    last = [k for t, k in s.calls if t == "adt_activate"][-1]["objects"]
    assert [m["name"] for m in last] == ["ZB_FG", "LZB_FGTOP", "LZB_FGF01", "ZB_FM"], last
    assert all(m.get("function_group") == "ZB_FG" for m in last[1:]), last
    assert failed == 0 and all(r["status"] == "success" for r in results), results
    src = Path(dep.__file__).read_text(encoding="utf-8")
    # A report and its include pushed apart activate together at the end of the run.
    assert 'res.get("source_uploaded") and res.get("activated") is False' in src


def t_only_names_one_row_or_stops():
    """DAD -> NR4, 2026-12-15: --only ZPH_PP052TUNPACK picked the table and the
    SE54 group of the same name; an empty group was created on NR4."""
    objs = [{"type": "TABL", "to": "ZPH_PP052TUNPACK"},
            {"type": "FUGR", "to": "ZPH_PP052TUNPACK"},
            {"type": "CLAS", "to": "ZPH_PP052_CL_X"}]
    try:
        dep.select_only(objs, ["ZPH_PP052TUNPACK"])
    except SystemExit as e:
        assert "TABL:ZPH_PP052TUNPACK" in str(e) and "FUGR:ZPH_PP052TUNPACK" in str(e), e
    else:
        raise AssertionError("a bare name two rows share must stop")
    got = dep.select_only(objs, ["TABL:ZPH_PP052TUNPACK", "ZPH_PP052_CL_X"])
    assert [o["type"] for o in got] == ["TABL", "CLAS"], got
    assert dep.select_only(objs, ["NOPE"]) == []


def t_a_row_can_name_its_own_package():
    """Hook objects go to the project's hook package in the same run (K3)."""
    objs = [{"type": "INCL", "from": "ZXCCAU01", "to": "ZPH_PP046_I_ZXCCAU01", "order": 9,
             "select": True, "package": "ZPH_PP000"}]
    meta = {"name": "t", "created": "2026-12-14", "reason": "r", "source_conn": "s",
            "source_system": "u", "source_client": "100", "source_package": "ZP",
            "target_conn": "", "target_system": "", "target_client": "", "to_package": "ZT",
            "transport": "T1", "catalog": "standard", "prefix_from": "ZA_", "prefix_to": "ZB_"}
    with tempfile.TemporaryDirectory() as d:
        pth = Path(d) / "plan.yaml"
        ext.write_plan(pth, meta, objs)
        back = dep.yaml.safe_load(pth.read_text(encoding="utf-8"))["objects"][0]
    assert back["package"] == "ZPH_PP000", back
    src = Path(dep.__file__).read_text(encoding="utf-8")
    loop = src[src.index("for o in ([] if args.descriptions_only else objs):"):
               src.index("# --- reports and includes that only activate together")]
    assert "package=package" not in loop, "a create in the loop ignores the row's package"
    assert loop.count("package=pkg") >= 6
    assert "--package-of" in Path(ext.__file__).read_text(encoding="utf-8")


def t_many_source_packages_may_share_one_target():
    """DAD ZPP_000 + --also-object from ZMM_000/ZMM_009 -> ZPH_PP046 was blocked
    as '1 target name claimed twice'."""
    objs = [{"type": "CLAS", "from": "ZMM_000_CL_BATCH_CREATE", "to": "ZPH_PP046_CL_BATCH_CREATE",
             "select": True, "from_package": "ZMM_000"},
            {"type": "DDLS", "from": "ZMM_009_DDL_MATERIAL", "to": "ZPH_PP046_DDL_MATERIAL",
             "select": True, "from_package": "ZMM_009"},
            {"type": "PROG", "from": "ZPP_000_P_A", "to": "ZPH_PP046_P_A", "select": True}]
    m = ren.build_map(objs, "ZPP_000", "ZPH_PP046")
    assert m["ZMM_000"] == m["ZMM_009"] == m["ZPP_000"] == "ZPH_PP046", m
    assert ren.name_clashes(m, ren.package_names(objs, "ZPP_000")) == {}
    m2 = dict(m, ZPP_000_P_B="ZPH_PP046_P_A")
    assert ren.name_clashes(m2, ren.package_names(objs, "ZPP_000")) == {
        "ZPH_PP046_P_A": {"ZPP_000_P_A", "ZPP_000_P_B"}}


def t_lock_modules_follow_the_lock_object():
    """DAD ZPP_004: names: EZPP_004_VRSIO -> EZPH_PP050VRSIO, while the code's
    ENQUEUE_EZPP_004_VRSIO went by the prefix rule to ENQUEUE_EZPH_PP050_VRSIO and
    mode_zpp_004_s_lock_obj was not renamed at all."""
    nm = nmap.NameMap([("ZPP_004_", "ZPH_PP050_")],
                          [("EZPP_004_VRSIO", "EZPH_PP050VRSIO")])
    assert nm.target("ENQUEUE_EZPP_004_VRSIO") == "ENQUEUE_EZPH_PP050VRSIO"
    assert nm.target("DEQUEUE_EZPP_004_VRSIO") == "DEQUEUE_EZPH_PP050VRSIO"
    assert nm.target("MODE_ZPP_004_S_LOCK_OBJ") == "MODE_ZPH_PP050_S_LOCK_OBJ"
    assert nm.target("MODE_SOMETHING") is None
    assert nm.is_source("ENQUEUE_EZPP_004_VRSIO")
    rows = ("  - type: ENQU\n    from: EZPP_022_VRSIO\n    to: EZPH_PP059VRSIO\n"
            "    order: 15\n    select: false\n    via: request\n"
            "  - type: TABL\n    from: ZPP_022_S_LOCK\n    to: ZPH_PP059_S_LOCK\n"
            "    order: 10\n    select: false\n    via: request\n")
    src = _SRC + ("CALL FUNCTION 'ENQUEUE_EZPP_022_VRSIO' EXPORTING mode_zpp_022_s_lock = 'E'\n"
                  "  EXCEPTIONS error_message = 98 OTHERS = 99.\n"
                  "CALL FUNCTION 'DEQUEUE_EZPP_022_VRSIO'.\n")
    r, base = _rename_run(extra_rows=rows, src=src)
    assert r.returncode == 0, r.stdout + r.stderr
    out = (base / "out" / "PROG" / "ZPH_PP059_P_ON_HAND_QTY.abap").read_text(encoding="utf-8").upper()
    assert "'ENQUEUE_EZPH_PP059VRSIO'" in out and "'DEQUEUE_EZPH_PP059VRSIO'" in out, out
    assert "MODE_ZPH_PP059_S_LOCK = 'E'" in out, out
    residue = (base / "reports" / "residue.md").read_text(encoding="utf-8")
    assert "No source-prefix names survived" in residue, residue


def t_a_source_name_inside_its_target_name_is_not_residue():
    """DAD ZPP_000: exit include ZXCIFU02 -> ZPH_PP046_I_ZXCIFU02 gave 10 residue
    rows, every one the new name itself."""
    rows = ("  - type: INCL\n    from: ZXCIFU02\n    to: ZPH_PP059_I_ZXCIFU02\n"
            "    order: 31\n    select: false\n    via: request\n")
    mp = _MAP.replace("names:\n", "names:\n  - {from: ZXCIFU02, to: ZPH_PP059_I_ZXCIFU02}\n")
    src = _SRC + "INCLUDE zph_pp059_i_zxcifu02.\nDATA ls_zxcifu02 TYPE i.\n"
    r, base = _rename_run(extra_rows=rows, src=src, map_text=mp)
    assert r.returncode == 0, r.stdout + r.stderr
    residue = (base / "reports" / "residue.md").read_text(encoding="utf-8")
    assert "ZPH_PP059_I_ZXCIFU02" not in residue, residue
    assert "| ZXCIFU02 |" in residue, "a real glued source name is still reported: " + residue


def t_tadir_recovery_keeps_a_same_named_object_of_another_type():
    """DAD ZPP_004: NROB ZPP_004 never reached the plan; MSAG ZPP_004 was listed."""
    src = Path(ext.__file__).read_text(encoding="utf-8")
    assert "(namespace_of(o[\"type\"]), o[\"from\"]) for o in objs" in src
    assert "(namespace_of(obj_type), obj_name) in from_adt" in src
    assert ext.namespace_of("NROB") != ext.namespace_of("MSAG")
    assert ext.namespace_of("PROG") == ext.namespace_of("INCL")
    assert ext.namespace_of("TABL") == ext.namespace_of("STRU")
    assert ext.namespace_of("STOB") == ext.namespace_of("DDLS"), "a CDS view's STOB is not a second object"


def t_extract_never_cuts_a_package_silently():
    """DAD ZPP_000: 207 objects, the default 200 dropped 11 of 14 --also-object rows."""
    src = Path(ext.__file__).read_text(encoding="utf-8")
    assert "unique[:args.max_objects]" not in src.split("# ZPP_000 (DAD, 2026-12-15)")[0]
    assert "args.max_objects is None and len(unique) > MAX_OBJECTS" in src
    assert "[WARN] --max-objects" in src
    assert 'if o["from"] in asked] +' in src, "an --also-object name must never be the one cut"


def t_also_object_takes_names_only():
    """DAD: a file path before the name went into TADIR's SQL; SAP answered 400."""
    ok = ["ZROOT_CL_X", "/IBP/ETS_TIMEPROFILE_ID", "EZMM_000_LO_BATC", "Y1"]
    bad = ["C:\\WORK\\ZROOT_X", "ZROOT X", "Z'; DROP", "ZROOT.ABAP", "", "_Z"]
    assert all(ext.OBJECT_NAME.match(n) for n in ok)
    assert not any(ext.OBJECT_NAME.match(n) for n in bad)


def t_name_map_carries_texts_sap_does_not_have():
    """DAD: nine hook and message classes have no description; a text typed into
    plan.yaml is lost at the next extract, so it lives in the name map."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "m.yaml"
        p.write_text("prefixes:\n  - {from: ZPP_000_, to: ZPH_PP046_}\n"
                     "descriptions:\n  - {name: zpp_000_cl_workorder_confirm, "
                     "text: Work order confirmation BAdI}\n", encoding="utf-8")
        nm = nmap.NameMap.load(p)
        assert nm.description("ZPP_000_CL_WORKORDER_CONFIRM") == "Work order confirmation BAdI"
        assert nm.description("ZPP_000_CL_OTHER") == ""
        for bad in ("descriptions:\n  - {name: ZA}\n",
                    "descriptions:\n  - {name: ZA, text: '%s'}\n" % ("x" * 61)):
            p.write_text("prefixes:\n  - {from: ZA_, to: ZB_}\n" + bad, encoding="utf-8")
            try:
                nmap.NameMap.load(p)
            except nmap.NameMapError:
                continue
            raise AssertionError("accepted: " + bad)
    src = Path(ext.__file__).read_text(encoding="utf-8")
    assert 'if not o["description"] and nm is not None and nm.description(o["from"])' in src, \
        "the map's text must only fill an EMPTY description"


def t_substitutes_recreate_an_add_on_object_under_a_customer_name():
    """DAD ZCROSS_004: three /IBP/ data elements, no IBP add-on on NR4."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "m.yaml"
        p.write_text("prefixes:\n  - {from: ZCROSS_004_, to: ZPH_PP050_}\n"
                     "substitutes:\n  - {from: /IBP/ETS_IBP_SYSTEM_ID, to: ZPH_PP050_E_IBP_SYSID}\n",
                     encoding="utf-8")
        nm = nmap.NameMap.load(p)
        assert nm.target("/ibp/ets_ibp_system_id") == "ZPH_PP050_E_IBP_SYSID"
        assert nm.is_source("/IBP/ETS_IBP_SYSTEM_ID")
        for bad in ("substitutes:\n  - {from: ZPP_X, to: ZPH_X}\n",          # customer -> names:
                    "substitutes:\n  - {from: /IBP/X, to: /IBP/Y}\n",        # must become Z/Y
                    "substitutes:\n  - {from: 'C:/x', to: ZPH_X}\n"):
            p.write_text("prefixes:\n  - {from: ZA_, to: ZB_}\n" + bad, encoding="utf-8")
            try:
                nmap.NameMap.load(p)
            except nmap.NameMapError:
                continue
            raise AssertionError("accepted: " + bad)
        p.write_text("prefixes:\n  - {from: ZA_, to: ZB_}\nnames:\n  - {from: /IBP/X, to: ZB_X}\n",
                     encoding="utf-8")
        try:
            nmap.NameMap.load(p)
            raise AssertionError("names: took an SAP name")
        except nmap.NameMapError:
            pass
    text = "  sysid : /ibp/ets_ibp_system_id;\n  x : /IBP/ETS_IBP_SYSTEM_ID_X;\n  y : Z/IBP/ETS_IBP_SYSTEM_ID;\n"
    out, sites = ren.apply_map(text, {"/IBP/ETS_IBP_SYSTEM_ID": "ZPH_PP050_E_IBP_SYSID"})
    assert "sysid : ZPH_PP050_E_IBP_SYSID;" in out, out
    assert "/IBP/ETS_IBP_SYSTEM_ID_X" in out and "Z/IBP/ETS_IBP_SYSTEM_ID" in out, "partial names touched"
    rows = ("  - type: DTEL\n    from: /IBP/ETS_IBP_SYSTEM_ID\n    to: ZPH_PP059_E_IBP_SYSID\n"
            "    order: 3\n    select: false\n    via: request\n")
    mp = _MAP + "substitutes:\n  - {from: /IBP/ETS_IBP_SYSTEM_ID, to: ZPH_PP059_E_IBP_SYSID}\n"
    r, base = _rename_run(extra_rows=rows, map_text=mp,
                          src=_SRC + "DATA: a TYPE /ibp/ets_ibp_system_id,\n      b TYPE /ibp/ets_timeprf.\n")
    assert r.returncode == 0, r.stdout + r.stderr
    out = (base / "out" / "PROG" / "ZPH_PP059_P_ON_HAND_QTY.abap").read_text(encoding="utf-8").upper()
    assert "A TYPE ZPH_PP059_E_IBP_SYSID" in out, out
    residue = (base / "reports" / "residue.md").read_text(encoding="utf-8")
    assert "/IBP/ETS_TIMEPRF" in residue, "another name of the substituted namespace: " + residue
    assert "/IBP/ETS_IBP_SYSTEM_ID" not in residue, residue
    assert tt.object_uri("DTEL", "/IBP/ETS_IBP_SYSTEM_ID") == \
        "/sap/bc/adt/ddic/dataelements/%2fibp%2fets_ibp_system_id"


def t_a_data_element_on_a_builtin_type_gets_a_standard_domain():
    """/IBP/ETS_TIMEPROFILE_ID is NUMC 10 with no domain; the engine creates a
    data element on a domain, and the plan said 'missing domain_name'."""
    xml = ("<dtel:typeKind>predefinedAbapType</dtel:typeKind><dtel:typeName></dtel:typeName>"
           "<dtel:dataType>NUMC</dtel:dataType><dtel:dataTypeLength>000010</dtel:dataTypeLength>"
           "<dtel:dataTypeDecimals>000000</dtel:dataTypeDecimals>")
    o = ext.raw_opts("DTEL", xml)
    assert o["domain"] == "NUMC10" and o["builtin"] == "NUMC 10", o
    dec = xml.replace("NUMC", "DEC").replace("<dtel:dataTypeDecimals>000000", "<dtel:dataTypeDecimals>000002")
    assert not ext.raw_opts("DTEL", dec).get("domain"), "DEC with decimals has no CHAR/NUMC twin"
    dom = "<dtel:typeKind>domain</dtel:typeKind><dtel:typeName>ZDOM</dtel:typeName>"
    assert ext.raw_opts("DTEL", dom)["domain"] == "ZDOM"


def t_opts_names_follow_the_name_map_and_are_residue_scanned():
    """DAD ZPP_004: DTEL ZPH_PP050_E_YIELD kept domain ZPP_035_D_YIELD (another
    package, covered by the map); NR4 refused it and residue read 0."""
    src = Path(ext.__file__).read_text(encoding="utf-8")
    assert "opts[key] = ref_target(opts[key])" in src
    assert "nm.target(up) if nm is not None" in src, "the map must cover names outside the plan"
    rows = ("  - type: DTEL\n    from: ZPP_022_E_QTY\n    to: ZPH_PP059_E_QTY\n"
            "    order: 3\n    select: true\n    description: Quantity\n"
            "    opts:\n      domain: ZPP_000_D_QTY\n"
            "  - type: DTEL\n    from: ZPP_022_E_OK\n    to: ZPH_PP059_E_OK\n"
            "    order: 3\n    select: true\n    description: Flag\n"
            "    opts:\n      domain: XFELD\n")
    r, base = _rename_run(extra_rows=rows)
    residue = (base / "reports" / "residue.md").read_text(encoding="utf-8")
    assert "opts.domain" in residue and "ZPP_000_D_QTY" in residue, residue
    assert "XFELD" not in residue, "SAP standard domains are not residue"


# --- normalize: out/ and payload/ written before fd3bb2bf -------------------------

SAP_SOURCE = "REPORT zkq_norm.\n\nDATA lv TYPE i.\n\nWRITE lv.\n"


def _damaged(text):
    """What the old extract left on disk: CRLF written as CR CR LF."""
    return text.replace("\n", "\r\r\n").encode("utf-8")


def _run_normalize(folder, apply):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        counts = nrm.normalize(folder, apply, "20261216T000000Z")
    return counts, buf.getvalue()


def t_normalize_gives_sap_lines_back():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "PROG" / "ZKQ_NORM.src"
        f.parent.mkdir()
        f.write_bytes(_damaged(SAP_SOURCE))
        (r, e, x, _m), out = _run_normalize(Path(d), apply=True)
        assert (r, e, x) == (1, 0, 0), (r, e, x, out)
        got = f.read_bytes()
        assert got == SAP_SOURCE.encode("utf-8"), repr(got)
        assert "10 -> 5 lines" in out, out


def t_normalize_reads_renamed_out_files_too():
    # rename read the damaged payload universal-newline and wrote CRLF: a\r\n\r\nb...
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "x.src"
        f.write_bytes(SAP_SOURCE.replace("\n", "\n\n").replace("\n", "\r\n").encode("utf-8"))
        _run_normalize(Path(d), apply=True)
        assert f.read_bytes() == SAP_SOURCE.encode("utf-8"), repr(f.read_bytes())


def t_normalize_leaves_real_blank_lines_alone():
    with tempfile.TemporaryDirectory() as d:
        body = "REPORT z.\n\nDATA a TYPE i.\nDATA b TYPE i.\n\nWRITE a.\n"
        f = Path(d) / "y.src"
        f.write_bytes(body.encode("utf-8"))
        (r, e, x, _m), out = _run_normalize(Path(d), apply=True)
        assert (r, e, x) == (0, 0, 0), out
        assert f.read_bytes() == body.encode("utf-8")
        assert not (Path(d) / nrm.BACKUP_DIR).exists(), "backup made for an unchanged file"


def t_normalize_crlf_only_gets_lf_only():
    with tempfile.TemporaryDirectory() as d:
        body = "REPORT z.\nDATA a TYPE i.\nWRITE a.\n"
        f = Path(d) / "z.src"
        f.write_bytes(body.replace("\n", "\r\n").encode("utf-8"))
        (r, e, x, _m), out = _run_normalize(Path(d), apply=True)
        assert (r, e, x) == (0, 1, 0), out
        assert "line endings only" in out, out
        assert f.read_bytes() == body.encode("utf-8")


def t_normalize_dry_run_writes_nothing():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "p.src"
        raw = _damaged(SAP_SOURCE)
        f.write_bytes(raw)
        (r, e, x, _m), out = _run_normalize(Path(d), apply=False)
        assert r == 1 and "would repair" in out, out
        assert f.read_bytes() == raw, "dry run changed the file"
        assert not (Path(d) / nrm.BACKUP_DIR).exists(), "dry run made a backup"


def t_normalize_backs_up_and_is_idempotent():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "FUNC" / "Z_FM.src"
        f.parent.mkdir()
        raw = _damaged(SAP_SOURCE)
        f.write_bytes(raw)
        _run_normalize(Path(d), apply=True)
        bak = Path(d) / nrm.BACKUP_DIR / "20261216T000000Z" / "FUNC" / "Z_FM.src"
        assert bak.read_bytes() == raw, "backup is not the original bytes"
        (r, e, x, _m), out = _run_normalize(Path(d), apply=True)
        assert (r, e, x) == (0, 0, 0), "second run changed something: " + out
        assert f.read_bytes() == SAP_SOURCE.encode("utf-8")


def t_normalize_reports_an_alternating_source_and_keeps_it():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "alt.src"
        f.write_bytes(SAP_SOURCE.encode("utf-8"))      # code, blank, code, blank, code
        (r, e, x, _m), out = _run_normalize(Path(d), apply=True)
        assert (r, e, x) == (0, 0, 0) and "left as is" in out, out
        assert f.read_bytes() == SAP_SOURCE.encode("utf-8")


def t_normalize_reports_a_mixed_file_and_keeps_it():
    with tempfile.TemporaryDirectory() as d:
        # a doubled region, then lines typed in later as single lines
        body = ("REPORT z.\n\nDATA a TYPE i.\n\nDATA b TYPE i.\n\nWRITE a.\n\n"
                "WRITE b.\nWRITE / 'x'.\n")
        raw = body.replace("\n", "\r\n").encode("utf-8")
        f = Path(d) / "mix.src"
        f.write_bytes(raw)
        (r, e, x, m), out = _run_normalize(Path(d), apply=True)
        assert (r, e, x, m) == (0, 0, 0, 1) and "mixed pattern" in out, out
        assert f.read_bytes() == raw, "a mixed file was changed"
        assert not (Path(d) / nrm.BACKUP_DIR).exists(), "backup made for a mixed file"


def t_rename_writes_out_with_lf():
    src = (_HERE / "transfer_rename.py").read_text(encoding="utf-8")
    writes = re.findall(r"dst\.write_text\(new_text[^)]*\)", src)
    assert writes and all('newline="\\n"' in w for w in writes), writes


# --- deploy compares with the target before it writes ----------------------------

def t_compare_classifies():
    """Each verdict from the texts alone."""
    a = "REPORT z.\nWRITE 1.\n"
    assert dc.classify(a, None, None) == dc.NEW
    assert dc.classify(a, "REPORT z.\r\nWRITE 1.   \r\n", None) == dc.SAME
    assert dc.classify(a, "REPORT z.\n\nWRITE 1.\n\n", None) == dc.LAYOUT
    old = "REPORT z.\nWRITE 0.\n"
    assert dc.classify(a, old, dc.digest(old)) == dc.OURS
    assert dc.classify(a, "REPORT z.\nWRITE 2.\n", dc.digest(old)) == dc.CHANGED
    assert dc.classify(a, "REPORT z.\nWRITE 2.\n", None) == dc.NO_RECORD
    assert dc.classify(a, None, None, "HTTP 500") == dc.UNREADABLE
    got = dc.summary(a, "REPORT z.\nWRITE 2.\n")
    assert "first difference at target line 2: WRITE 2." in got, got


class _DeploySession:
    """The MCP session as transfer_deploy.main sees it; `target` is the system."""

    def __init__(self, target, push_ok=True):
        self.target, self.push_ok, self.calls = dict(target), push_ok, []

    def health(self):
        return {"tool_count": 1, "auth": "ok"}

    def call(self, tool, **k):
        self.calls.append((tool, k))
        if tool == "adt_logon":
            return {"url": "https://ns4.example"}
        if tool == "adt_get_source":
            if k["name"] in self.target:
                return {"ok": True, "source": self.target[k["name"]]}
            return {"ok": False, "error": "not_found", "message": "404"}
        if tool == "adt_push":
            if not self.push_ok:
                return {"ok": False, "error": "activation_failed"}
            self.target[k["name"]] = Path(k["source_file"]).read_text(encoding="utf-8")
        return {"ok": True}

    def writes(self):
        return [t for t, _ in self.calls if t in ("adt_set_transport", "adt_create",
                                                  "adt_push", "adt_create_ddic_shell")]


def t_session_address_comes_from_the_project():
    """aXet starts the session on 8787 or the next free port with a random token and
    records both; stages 3-4 knew only 8786 and ABAP_HTTP_TOKEN (2026-12-22)."""
    import os
    import transfer_session as ts

    def refusal(*args, **kw):
        try:
            ts.session_address(*args, **kw)
        except SystemExit as exc:
            return str(exc)
        raise AssertionError("not refused: %s %s" % (args[1:], kw))

    keep = os.environ.pop("ABAP_HTTP_TOKEN", None)
    try:
        with tempfile.TemporaryDirectory() as d:
            plan = Path(d) / ".transfer" / "zrea" / "plan.yaml"
            plan.parent.mkdir(parents=True)
            state = Path(d) / ".axet-code" / "adt-http.json"
            state.parent.mkdir()
            assert "--ensure-server" in refusal(plan, None, None, writes=True), "no next step named"
            state.write_text(json.dumps({"port": 8791, "token": "t1", "kind": "write"}), encoding="utf-8")
            assert ts.session_address(plan, None, None, writes=True) == (8791, "t1")
            assert ts.session_address(plan, 9000, "mine", writes=True) == (9000, "mine"), "what is passed wins"
            assert "recorded session" in refusal(plan, 9000, None, writes=True), "a token sent to another port"
            os.environ["ABAP_HTTP_TOKEN"] = "env"
            assert ts.session_address(plan, None, None, writes=True) == (ts.MANUAL_PORT, "env")
            del os.environ["ABAP_HTTP_TOKEN"]
            state.write_text(json.dumps({"port": 8790, "token": "t2", "kind": "read"}), encoding="utf-8")
            assert "read-only" in refusal(plan, None, None, writes=True)
            assert ts.session_address(plan, None, None, writes=False) == (8790, "t2"), "reconcile only reads"
            own = Path(d) / "qa" / ".transfer" / "zrea" / "plan.yaml"
            own.parent.mkdir(parents=True)
            (Path(d) / "qa" / ".conn_adt").write_text("", encoding="utf-8")
            assert "--ensure-server" in refusal(own, None, None, writes=False), "another system's session used"
        code, sess, _ = _deploy({}, state={"port": 8791, "token": "t3", "kind": "write"})
        assert code == 0 and sess.address == (8791, "t3"), "deploy did not use the recorded session"
        code, sess, _ = _deploy({}, state={"port": 8790, "token": "t4", "kind": "read"})
        assert code != 0 and not hasattr(sess, "address"), "deploy went on with a read-only session"
    finally:
        if keep is not None:
            os.environ["ABAP_HTTP_TOKEN"] = keep


def _deploy(target, argv=(), push_ok=True, record=None, sent="REPORT zkq_p1.\nWRITE 1.\n",
            state=None):
    """Run transfer_deploy.main over a one-program plan; (exit code, session, record). With
    `state`, no --token is passed and that .axet-code/adt-http.json is the project's."""
    import contextlib
    import io
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        (base / "out" / "PROG").mkdir(parents=True)
        (base / "out" / "PROG" / "ZKQ_P1.src").write_bytes(sent.encode("utf-8"))
        (base / "out" / "descriptions.json").write_text(json.dumps({"PROG/ZKQ_P1": "Test"}))
        (base / "plan.yaml").write_text(
            "target: {system: 'https://ns4.example', package: $TMP, transport: T1}\n"
            "objects:\n- {to: ZKQ_P1, type: PROG, select: true, via: adt, order: 50}\n")
        if record:
            (base / "runs").mkdir()
            (base / "runs" / "deployed.json").write_text(json.dumps(record))
        sess = _DeploySession(target, push_ok)
        old_session, old_argv = dep.Session, sys.argv
        def session(port, token):
            sess.address = (port, token)
            return sess
        dep.Session = session
        sys.argv = ["transfer_deploy.py", "--plan", str(base / "plan.yaml")] + list(argv)
        if state is None:
            sys.argv += ["--token", "t"]
        else:
            (base / ".axet-code").mkdir()
            (base / ".axet-code" / "adt-http.json").write_text(json.dumps(state))
        code = 0
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                dep.main()
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
        finally:
            dep.Session, sys.argv = old_session, old_argv
        rec = dc.load_record(base)
    return code, sess, rec


def t_deploy_writes_a_new_object_and_records_it():
    code, s, rec = _deploy({})
    assert code == 0 and "adt_push" in s.writes(), (code, s.writes())
    assert rec["PROG/ZKQ_P1"]["sha"] == dc.digest("REPORT zkq_p1.\nWRITE 1.\n"), rec


def t_deploy_skips_what_the_target_already_holds():
    code, s, rec = _deploy({"ZKQ_P1": "REPORT zkq_p1.\r\nWRITE 1.\r\n"})
    assert code == 0 and "adt_push" not in s.writes() and "adt_create" not in s.writes(), \
        s.writes()


def t_deploy_stops_on_a_change_nobody_recorded():
    code, s, _ = _deploy({"ZKQ_P1": "REPORT zkq_p1.\nWRITE 99. \" hand fix\n"})
    assert code == 3 and s.writes() == [], (code, s.writes())
    code, s, _ = _deploy({"ZKQ_P1": "REPORT zkq_p1.\nWRITE 99.\n"},
                         record={"PROG/ZKQ_P1": {"sha": dc.digest("REPORT zkq_p1.\nWRITE 0.\n")}})
    assert code == 3 and s.writes() == [], (code, s.writes())


def t_deploy_overwrites_only_with_a_named_override():
    hand = {"ZKQ_P1": "REPORT zkq_p1.\nWRITE 99.\n"}
    code, s, _ = _deploy(hand, ["--overwrite", "ZKQ_P2"])
    assert code == 3 and s.writes() == [], s.writes()
    for argv in (["--overwrite", "ZKQ_P1"], ["--overwrite", "PROG:ZKQ_P1"], ["--overwrite-all"]):
        code, s, _ = _deploy(hand, argv)
        assert code == 0 and "adt_push" in s.writes(), (argv, code, s.writes())


def t_deploy_writes_over_its_own_previous_version():
    old = "REPORT zkq_p1.\nWRITE 0.\n"
    code, s, rec = _deploy({"ZKQ_P1": old}, record={"PROG/ZKQ_P1": {"sha": dc.digest(old)}})
    assert code == 0 and "adt_push" in s.writes(), (code, s.writes())
    assert rec["PROG/ZKQ_P1"]["sha"] == dc.digest("REPORT zkq_p1.\nWRITE 1.\n"), rec


def t_deploy_blank_lines_only_is_written_not_stopped():
    code, s, _ = _deploy({"ZKQ_P1": "REPORT zkq_p1.\n\nWRITE 1.\n\n"})
    assert code == 0 and "adt_push" in s.writes(), (code, s.writes())


def t_deploy_writes_over_sap_s_generated_skeleton():
    """A failed first attempt leaves SAP's skeleton; the retry must not stop on it."""
    skel = ("*&------------------------------------------------------------*\n"
            "*& Report ZKQ_P1\n*&------------------------------------------------------------*\n"
            "REPORT zkq_p1.\n")
    code, s, _ = _deploy({"ZKQ_P1": skel})
    assert code == 0 and "adt_push" in s.writes(), (code, s.writes())
    assert dc.is_template("CLASS zcl_x DEFINITION PUBLIC FINAL CREATE PUBLIC .\n"
                          "PUBLIC SECTION.\nPRIVATE SECTION.\nENDCLASS.\n"
                          "CLASS zcl_x IMPLEMENTATION.\nENDCLASS.")
    assert dc.is_template("define table zt { key client : abap.clnt not null; }")
    assert not dc.is_template(skel + "WRITE 1.\n")
    assert not dc.is_template("define table zt { key client : abap.clnt not null; "
                              "key id : abap.char(10); }")


def t_deploy_records_only_what_landed():
    code, s, rec = _deploy({}, push_ok=False)
    assert code == 1 and "adt_push" in s.writes() and rec == {}, (code, rec)


def t_deploy_dry_run_compares_and_writes_nothing():
    code, s, _ = _deploy({"ZKQ_P1": "REPORT zkq_p1.\nWRITE 99.\n"}, ["--dry-run"])
    assert code == 0 and s.writes() == [], (code, s.writes())
    assert any(t == "adt_get_source" for t, _ in s.calls), s.calls


def _deploy_built(answers):
    """Deploy one object of each kind that is built from parameters; `answers` are the engine's
    create answers by tool. Returns (exit code, {name: row of the run file}, console text)."""
    import contextlib
    import io
    import yaml

    class S(_DeploySession):
        def call(self, tool, **k):
            if tool == "adt_message_class" and k["action"] != "create":
                return {"ok": True}
            return dict(answers[tool]) if tool in answers else super().call(tool, **k)
    rows = [("ZB_D", "DOMA", "datatype: CHAR"), ("ZB_E", "DTEL", "domain: ZB_D"),
            ("ZB_T", "TTYP", "row_type: ZB_S"), ("ZB_M", "MSAG", "messages: [{number: '001', text: a}]"),
            ("ZB_FG", "FUGR", "x: y")]
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        (base / "out").mkdir()
        (base / "out" / "descriptions.json").write_text(
            json.dumps({"%s/%s" % (c, n): "Test" for n, c, _ in rows}))
        (base / "plan.yaml").write_text(
            "target: {system: 'https://ns4.example', package: ZB, transport: T1}\nobjects:\n"
            + "".join("- {to: %s, from: %s, type: %s, select: true, via: adt, order: 5, opts: {%s}}\n"
                      % (n, n, c, o) for n, c, o in rows))
        old_session, old_argv, out = dep.Session, sys.argv, io.StringIO()
        dep.Session = lambda port, token: S({})
        sys.argv = ["transfer_deploy.py", "--plan", str(base / "plan.yaml"), "--token", "t"]
        try:
            with contextlib.redirect_stdout(out):
                dep.main()
        except SystemExit as exc:
            code = exc.code
        finally:
            dep.Session, sys.argv = old_session, old_argv
        run = yaml.safe_load(next((base / "runs").glob("*.yaml")).read_text(encoding="utf-8"))
    return code, {r["to"]: r for r in run["results"]}, out.getvalue()


def t_deploy_says_what_was_already_there():
    """The engine leaves an existing domain as it is, so a CHAR 10 stayed where CHAR 20 was
    planned and the run said "created + activated"."""
    new = {t: {"ok": True, "existed": False} for t in (
        "adt_create_domain", "adt_create_data_element", "adt_create_table_type",
        "adt_create_function_group", "adt_message_class")}
    code, rows, out = _deploy_built(new)
    assert code == 0 and all(r["status"] == "success" for r in rows.values()), rows
    assert "already on the target" not in out, out
    there = {t: {"ok": True, "existed": True} for t in new}
    there["adt_message_class"] = {"ok": False, "error": "create_failed", "message": "already exists"}
    code, rows, out = _deploy_built(there)
    assert code == 0, "a re-run meets its own objects: a warning, never a failure"
    assert {r["status"] for r in rows.values()} == {"warning"}, rows
    assert "left as it is" in rows["ZB_D"]["message"] and "rewritten" in rows["ZB_E"]["message"], rows
    assert "created" not in out, out
    code, rows, _ = _deploy_built({**new, "adt_create_domain": {"ok": False, "error": "HTTP 500"}})
    assert code == 1 and rows["ZB_D"]["status"] == "error", rows


def t_extract_keeps_a_failed_target_search_apart():
    """A search that failed was written as `exists_on_target: false`, and --on-exists block
    let the row through."""
    import contextlib
    import io
    import yaml

    class Client:
        def __init__(self, search):
            self.search = search

        def list_package_contents(self, package):
            return [{"type": "DOMA/DD", "name": "ZA_D"}, {"type": "DTEL/DE", "name": "ZA_E"}]

        def run_sql_query(self, sql, max_rows=0):
            return {"data": []}

        def search_objects(self, name, max_results=0):
            return self.search(name)

    def run(search, *argv):
        keep = {n: getattr(ext, n) for n in ("connect", "read_payload", "read_description")}
        old_argv, out = sys.argv, io.StringIO()
        ext.connect = lambda folder: (Client(search), "https://h", "100")
        ext.read_payload = lambda *a, **k: "<x/>"
        ext.read_description = lambda *a, **k: "Test"
        with tempfile.TemporaryDirectory() as d:
            sys.argv = ["transfer_extract.py", "--source", "s", "--target", "t", "--package", "ZA",
                        "--prefix-from", "ZA_", "--prefix-to", "ZB_", "--created", "2026-12-22",
                        "--out", str(Path(d) / "plan.yaml")] + list(argv)
            try:
                with contextlib.redirect_stdout(out):
                    ext.main()
            finally:
                sys.argv = old_argv
                for n, fn in keep.items():
                    setattr(ext, n, fn)
            rows = yaml.safe_load((Path(d) / "plan.yaml").read_text(encoding="utf-8"))["objects"]
        return {r["to"]: r for r in rows}, out.getvalue()

    def half(name):
        if name == "ZB_D":
            raise ConnectionError("dropped")
        return [{"name": "ZB_E", "type": "DTEL/DE"}]
    rows, out = run(half)
    assert "exists_on_target" not in rows["ZB_D"] and "NOT CHECKED" in rows["ZB_D"]["note"], rows
    assert rows["ZB_D"]["select"] is False, "an unchecked name went on to the deploy"
    assert rows["ZB_E"]["exists_on_target"] is True and rows["ZB_E"]["select"] is False, rows
    assert "[WARN] the target search failed for 1 name(s)" in out and "ZB_D" in out, out
    rows, _ = run(half, "--on-exists", "block")
    assert "not checked" in str(rows["ZB_D"].get("blocked")) and rows["ZB_E"]["blocked"] == "exists", rows
    rows, out = run(lambda name: [], "--on-exists", "block")
    assert all(r["exists_on_target"] is False and "blocked" not in r for r in rows.values()), rows
    assert "[WARN]" not in out, out


def t_reconcile_never_verifies_what_it_could_not_check():
    """The engine answers ok: False when the inactive-object read fails; reconcile printed
    "inactive objects on the system: 0" and called an inactive object verified."""
    import contextlib
    import io

    import transfer_reconcile as rec

    def run(inactive, own=None):
        class S(_DeploySession):
            def call(self, tool, **k):
                if tool == "adt_inactive_objects":
                    return inactive if k.get("all_users") or own is None else own
                if tool == "adt_search":
                    return {"ok": True, "objects": [{"name": k["query"]}]}
                return super().call(tool, **k)
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "out" / "PROG").mkdir(parents=True)
            (base / "out" / "PROG" / "ZB_P.src").write_text("REPORT zb_p.", encoding="utf-8")
            (base / "plan.yaml").write_text(
                "target: {system: 'https://ns4.example'}\nobjects:\n"
                "- {to: ZB_P, type: PROG, select: true}\n- {to: ZB_D, type: DOMA, select: true}\n")
            old_session, old_argv, out = rec.Session, sys.argv, io.StringIO()
            rec.Session = lambda port, token: S({"ZB_P": "REPORT zb_p."})
            sys.argv = ["transfer_reconcile.py", "--plan", str(base / "plan.yaml"), "--token", "t"]
            try:
                with contextlib.redirect_stdout(out):
                    rec.main()
            except SystemExit as exc:
                code = exc.code
            finally:
                rec.Session, sys.argv = old_session, old_argv
            return code, out.getvalue(), (base / "reports" / "reconcile.md").read_text(encoding="utf-8")

    code, out, _ = run({"ok": True, "objects": []})
    assert code == 0 and "verified 2 | gaps 0" in out, out
    code, out, _ = run({"ok": True, "objects": [{"name": "ZB_D"}]})
    assert code == 1 and "verified 1 | gaps 1" in out, out
    code, out, report = run({"ok": False, "error": "no_result", "message": "read failed"})
    assert code == 1 and "verified 0" in out and "system: 0" not in out, out
    assert "ACTIVATION NOT CHECKED" in report and "read failed" in report, report
    no_sql = {"ok": False, "error": "HTTP 403", "message": "SQL is not allowed here"}
    code, out, _ = run(no_sql, own={"ok": True, "objects": []})
    assert code == 0 and "verified 2" in out and "of this user: 0" in out, out
    code, out, _ = run(no_sql, own={"ok": True, "objects": [{"name": "ZB_D"}]})
    assert code == 1 and "gaps 1" in out, out


def t_extract_never_drops_a_module_silently():
    """A module whose source could not be read, or a module list that could not be read,
    left the plan without a word and the group travelled short."""
    import contextlib
    import io
    import yaml

    class Client:
        def __init__(self, fms, tadir):
            self.fms, self.tadir = fms, tadir

        def list_package_contents(self, package):
            return [{"type": "FUGR/F", "name": "ZA_FG"}, {"type": "DTEL/DE", "name": "ZA_E"}]

        def run_sql_query(self, sql, max_rows=0):
            if sql.startswith("SELECT FUNCNAME"):
                if self.fms is None:
                    raise ConnectionError("dropped")
                return {"data": [[f] for f in self.fms]}
            if sql.startswith("SELECT OBJECT, OBJ_NAME FROM TADIR"):
                return {"data": [["DEVC", "ZA"]] * min(self.tadir, max_rows)}
            return {"data": []}

    def run(fms, unread=(), tadir=1):
        fakes = {"connect": lambda folder: (Client(fms, tadir), "https://h", "100"),
                 "read_payload": lambda *a, **k: "<x/>", "read_description": lambda *a, **k: "Test",
                 "read_fm_processing": lambda *a: {},
                 "read_fm_source": lambda c, g, fm: "" if fm in unread else "FUNCTION x."}
        keep = {n: getattr(ext, n) for n in fakes}
        old_argv, out = sys.argv, io.StringIO()
        for n, fn in fakes.items():
            setattr(ext, n, fn)
        with tempfile.TemporaryDirectory() as d:
            sys.argv = ["transfer_extract.py", "--source", "s", "--package", "ZA", "--prefix-from", "ZA_",
                        "--prefix-to", "ZB_", "--created", "2026-12-23", "--out", str(Path(d) / "plan.yaml")]
            try:
                with contextlib.redirect_stdout(out):
                    ext.main()
            finally:
                sys.argv = old_argv
                for n, fn in keep.items():
                    setattr(ext, n, fn)
            rows = yaml.safe_load((Path(d) / "plan.yaml").read_text(encoding="utf-8"))["objects"]
        return {r["to"]: r for r in rows}, out.getvalue()

    rows, out = run(["ZA_F1", "ZA_F2"])
    assert rows["ZB_FG"]["select"] is True and "[WARN]" not in out, out
    rows, out = run(["ZA_F1", "ZA_F2"], unread=["ZA_F2"])
    fg = rows["ZB_FG"]
    assert fg["select"] is False and "ZA_F2" in fg["note"] and "select: true" in fg["note"], fg
    assert [f["to"] for f in fg["opts"]["function_modules"]] == ["ZB_F1"], fg
    assert rows["ZB_E"]["select"] is True, "one module must not stop the rest of the package"
    assert "[WARN] function group(s) left out" in out and "ZA_FG (ZA_F2)" in out, out
    rows, out = run(None)
    assert rows["ZB_FG"]["select"] is False and "TFDIR" in rows["ZB_FG"]["note"], rows
    _, out = run([], tadir=ext.TADIR_ROWS)
    assert "[WARN] TADIR was read only up to %d" % ext.TADIR_ROWS in out, out


def t_reconcile_checks_what_a_group_holds():
    """A function group was checked by its own name: a module that never landed read as verified."""
    import contextlib
    import io

    import transfer_reconcile as rec

    def run(target, inactive=(), select="true", broken=""):
        class S(_DeploySession):
            def call(self, tool, **k):
                if tool == "adt_inactive_objects":
                    return {"ok": True, "objects": [{"name": n} for n in inactive]}
                if tool == "adt_search":
                    return {"ok": True, "objects": [{"name": k["query"]}]}
                if tool == "adt_get_source" and k["name"] == broken:
                    return {"ok": False, "error": "connection_failed", "message": "dropped"}
                if tool == "adt_get_source" and k["object_type"] == "function":
                    assert k["function_group"] == "ZB_FG", k
                return super().call(tool, **k)
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "plan.yaml").write_text(
                "target: {system: 'https://ns4.example'}\nobjects:\n"
                "- {from: ZA_FG, to: ZB_FG, type: FUGR, select: %s, exists_on_target: true, opts: "
                "{includes: [LZA_FGTOP], function_modules: [{from: ZA_FM, to: ZB_FM}]}}\n" % select)
            old_session, old_argv, out = rec.Session, sys.argv, io.StringIO()
            rec.Session = lambda port, token: S(target)
            sys.argv = ["transfer_reconcile.py", "--plan", str(base / "plan.yaml"), "--token", "t"]
            try:
                with contextlib.redirect_stdout(out):
                    rec.main()
            except SystemExit as exc:
                code = exc.code
            finally:
                rec.Session, sys.argv = old_session, old_argv
            return code, out.getvalue(), (base / "reports" / "reconcile.md").read_text(encoding="utf-8")

    # The text differs from anything sent, and an empty include is there: neither is a gap.
    full = {"LZB_FGTOP": "", "ZB_FM": "FUNCTION zb_fm.\n  formatted.\nENDFUNCTION."}
    code, out, _ = run(full)
    assert code == 0 and "verified 1 | gaps 0" in out, out
    code, _, report = run({"LZB_FGTOP": ""})
    assert code == 1 and "| ZB_FM | FUNC | MISSING |" in report, report
    code, _, report = run({"ZB_FM": "x"})
    assert code == 1 and "| LZB_FGTOP | FINC | MISSING |" in report, report
    code, _, report = run(full, inactive=["ZB_FM"])
    assert code == 1 and "| ZB_FM | FUNC | INACTIVE |" in report, report
    code, _, report = run(full, broken="ZB_FM")
    assert code == 1 and "| ZB_FM | FUNC | UNREADABLE |" in report, report
    code, out, report = run({}, select="false")
    assert code == 0 and "verified 0" in out and "NOT checked" in report, report


def t_group_skips_an_include_the_target_holds():
    class S:
        def __init__(self):
            self.calls = []

        def call(self, tool, **k):
            self.calls.append((tool, k))
            return {"ok": True}
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        for kind, n in (("FINC", "LZB_FGTOP"), ("FUNC", "ZB_FM")):
            (base / "out" / kind).mkdir(parents=True, exist_ok=True)
            (base / "out" / kind / (n + ".src")).write_text("x", encoding="utf-8")
        s, results, landed = S(), [], []
        dep.write_function_group(s, "ZB_FG", ("ZA_FG", ["LZA_FGTOP"]),
                                 [{"from": "ZA_FM", "to": "ZB_FM"}], base,
                                 {"FUNC/ZB_FM": "Module"}, "T1", results,
                                 skip={"FINC/LZB_FGTOP"},
                                 on_landed=lambda key, path: landed.append(key))
    names = [k.get("name") for t, k in s.calls if t.startswith("adt_write")]
    assert names == ["ZB_FM"], names
    assert landed == ["FUNC/ZB_FM"], landed
    assert results[0]["status"] == "skipped", results


def main():
    for fn, name, catches in [
        (t_opts_names_follow_the_name_map_and_are_residue_scanned,
         "names inside opts follow the name map and are residue-scanned",
         "DAD ZPP_004: DTEL kept a source domain from another package; residue read 0"),
        (t_substitutes_recreate_an_add_on_object_under_a_customer_name,
         "substitutes: recreate an add-on object under a customer name",
         "DAD ZCROSS_004: /IBP/ data elements refused by the name map, NR4 has no IBP"),
        (t_a_data_element_on_a_builtin_type_gets_a_standard_domain,
         "a built-in-type data element gets SAP's CHAR<n>/NUMC<n> domain",
         "deploy: 'plan is missing domain_name' for every data element without a domain"),
        (t_name_map_carries_texts_sap_does_not_have, "the name map carries texts SAP does not have",
         "DAD: descriptions typed into plan.yaml lost at the next extract"),
        (t_extract_never_cuts_a_package_silently, "extract never cuts a package silently",
         "DAD ZPP_000: 207 objects cut to 200 without a word"),
        (t_also_object_takes_names_only, "--also-object takes object names only",
         "DAD: a path before the name reached TADIR's SQL, SAP answered 400"),
        (t_lock_modules_follow_the_lock_object, "ENQUEUE_/DEQUEUE_ and MODE_ follow the lock object and its table",
         "DAD ZPP_004: lock object EZPH_PP050VRSIO, code calling ENQUEUE_EZPH_PP050_VRSIO"),
        (t_a_source_name_inside_its_target_name_is_not_residue, "a source name inside its target name is not residue",
         "DAD ZPP_000: 10 residue rows for ZPH_PP046_I_ZXCIFU02, the new name itself"),
        (t_tadir_recovery_keeps_a_same_named_object_of_another_type, "TADIR recovery tells NROB ZPP_004 from MSAG ZPP_004",
         "DAD ZPP_004: the number range object never reached the plan"),
        (t_many_source_packages_may_share_one_target, "several source packages may share one target package",
         "DAD ZPP_000: --also-object rows from ZMM_000/ZMM_009 blocked rename as a name collision"),
        (t_maintenance_groups_long_names_view_groups_and_a_failed_query,
         "SE54 groups: long names, maintenance-view groups, a failed query stops",
         "DAD ZPP_006/008: four SE54 groups carried because a refused query read as none"),
        (t_table_type_key_travels, "a table type's primary key travels",
         "sorted/hashed table types landing with the standard key"),
        (t_value_help_search_helps_enter_the_plan,
         "a carried table's customer search help enters the plan (via: request)", "DAD -> NR4 2026-12-15"),
        (t_builtin_types_bind_to_sap_standard_domains,
         "a built-in data element binds SAP's own domain of that type", "a STRING or INT1 data element stopping the deploy on a missing domain"),
        (t_a_carried_data_elements_domain_enters_the_plan,
         "a carried data element's domain enters the plan", "a data element pulled in without its domain from another package"),
        (t_a_table_goes_without_a_value_help_the_target_lacks,
         "a table goes first without a value help the target lacks", "a table and its own search help each waiting for the other"),
        (t_payload_keeps_sap_lines,
         "a source keeps SAP's lines: no blank line after each", "DAD zpp_007 2026-12-15"),
        (t_also_object_takes_a_table_and_its_maintenance_group,
         "--also-object brings every carriable type of a name", "DAD ZQM_007_T_HP 2026-12-15"),
        (t_group_warns_on_an_explicit_vnn_include,
         "an explicit INCLUDE of a generated Vnn in the main program is a warning", "NR4 2026-12-15"),
        (t_group_includes_travel_top_first, "a group's TOP and other includes travel, TOP first",
         "DAD->NR4 2026-12-15"),
        (t_group_writes_includes_then_modules_then_activates_together,
         "includes, then modules, then one activation", "DAD->NR4 2026-12-15"),
        (t_only_names_one_row_or_stops, "--only names one row or stops",
         "an empty function group created on NR4 because a table shared its name"),
        (t_rows_that_are_not_ours_stay_home, "key-user, SE54 and SAP exit groups stay home",
         "DAD ZPP_000: 67 ZZ1_ rows, four SE54 groups and XCCA/XCSA selected via adt"),
        (t_a_row_can_name_its_own_package, "a row can name its own target package",
         "exit includes and BAdI classes landing in the delivery package, not the hook package"),
        (t_existence_is_checked_per_namespace, "a name only collides inside its SAP namespace",
         "NR4: eleven message classes blocked by another customer's transaction codes"),
        (t_residue_sees_names_glued_after_an_underscore, "residue sees MS_<source name>",
         "CL_EXITS on NR4: MS_ZPP_004_T_MRP_LG left behind while residue read clean"),
        (t_description_is_read_from_the_source_document, "the description is the object's own",
         "the package's description taken for the object's"),
        (t_descriptions_survive_the_plan_file, "descriptions survive the plan file",
         "a quote, colon or backslash in a description breaking plan.yaml"),
        (t_descriptions_are_renamed_and_scanned, "descriptions are renamed and residue-scanned",
         "DAD -> NR4: 'Migrated from ZPP_013_...' on every include, unseen by the residue scan"),
        (t_deploy_never_invents_a_description, "the deploy never invents a description",
         "a placeholder naming the source object written into the target system"),
        (t_table_vs_structure, "table and structure stay apart",
         "a structure written as a transparent table"),
        (t_packages_are_not_objects, "package entries are not objects",
         "DEVC rows entering the transfer as objects"),
        (t_uri_is_built_not_taken, "object uris are built from the type",
         "reading a search uri that serves no content, so every object looks dependency-free"),
        (t_rap_types_have_a_write_path, "RAP and DDIC types resolve to a write path",
         "a type silently skipped at deploy time"),
        (t_behaviour_pool_deploys_after_its_definition, "behaviour pool is tiered after BDEF",
         "SAP refusing the class: not a root entity or not released for BEHAVIOR"),
        (t_generated_types_never_travel, "generated Gateway/auth rows are filtered",
         "shipping SICF nodes and authorization defaults as if they were code"),
        (t_yaml_quotes_number_like_values, "number-like values are quoted",
         "srvb category \"0\" read back as the integer 0"),
        (t_prefix_proposal_flags_rather_than_guesses, "names outside the prefix are flagged",
         "an unrelated object renamed without anyone deciding to"),
        (t_topo_sort_orders_and_survives_cycles, "intra-tier topological order",
         "a structure deploying before the structure it includes; a cycle dropping objects"),
        (t_sort_plan_is_monotone, "the plan is emitted in deploy order",
         "a data element deploying after the table that uses it"),
        (t_every_row_gets_a_tier_before_the_plan_is_sorted,
         "every plan row carries a deploy tier",
         "extract dying with KeyError: 'order' on any package holding a "
         "via: request object"),
        (t_binding_triple_is_read_not_guessed, "binding triple is copied from the source",
         "a V2 binding recreated as V4 because its NAME said so"),
        (t_message_texts_come_from_the_source, "message texts travel with the class",
         "an empty message class on the target and no texts at runtime"),
        (t_untransferable_types_stay_in_the_plan, "objects ADT cannot carry stay in the plan",
         "an inventory that looks complete while a TRAN and a TOBJ never left the source"),
        (t_not_via_adt_is_wired_to_the_extractor, "the NOT_VIA_ADT table is consulted",
         "a rule documented in SKILL.md and implemented nowhere"),
        (t_also_object_prefers_the_carriable_type, "--also-object picks the type it can carry",
         "a CDS view skipped because TADIR returned its STOB row first"),
        (t_also_object_keeps_what_adt_cannot_carry, "--also-object keeps untransferable names",
         "an object referenced by the transfer silently missing from the plan"),
        (t_also_object_unknown_name_is_none, "--also-object reports a name TADIR lacks",
         "a typo becoming an empty plan row"),
        (t_also_object_skips_generated_rows, "--also-object never carries generated rows",
         "a Gateway/ICF row shipped as if it were code"),
        (t_name_map_exact_then_longest_prefix, "name map: exact name, then longest prefix",
         "a broad prefix renaming what a specific entry decided"),
        (t_name_map_derives_sap_spellings, "name map renames L/SAPL/E spellings",
         "LZPP_008_FG_001I01 surviving the rename of its group"),
        (t_name_map_refuses_bad_input, "name map refuses ambiguous or non-Z rows",
         "two packages renamed into one, or a standard name rewritten"),
        (t_extract_proposes_from_the_map, "extract proposes from the map",
         "a plan proposing the single-prefix name the project did not choose"),
        (t_length_limits_cover_every_type, "length limits cover FUGR/TRAN/PROG",
         "a 27-char function group accepted; a 35-char report flagged"),
        (t_rename_repoints_other_plans_objects, "rename repoints other plans' objects",
         "code calling ZPP_000's table by its source name while residue read clean"),
        (t_residue_covers_every_project_prefix, "residue covers every project prefix",
         "a source name of another package passing the residue gate"),
        (t_blocked_row_stops_rename, "a blocked row stops rename",
         "overwriting another customer's object on a shared target"),
        (t_over_long_names_stop_rename, "over-long names stop rename",
         "SAP truncating a table or SQL view name nobody typed"),
        (t_missing_map_file_stops_rename, "a missing name map stops rename",
         "silent fallback to the single prefix"),
        (t_name_map_accepts_shared_prefix_and_lock_names, "name map: shared target prefix, lock names",
         "a real project map refused at load"),
        (t_rename_stops_when_two_names_meet_one_target, "two names on one target stop rename",
         "ZPP_093_T_X and ZQM_093_T_X both becoming ZPH_PP077_T_X"),
        (t_map_covers_deselected_objects, "deselected objects are still renamed",
         "transferred code pointing back at the source system's object"),
        (t_map_excludes_skipped_objects, "skipped objects are not mapped",
         "renaming references to the placeholder '-'"),
        (t_map_carries_the_package, "the package is renamed too",
         "packageRef and program headers keeping the source package"),
        (t_fugr_includes_are_enumerated, "function-group includes are derived",
         "LZREA_FG01TOP surviving because a word boundary never matched it"),
        (t_word_boundary_does_not_eat_longer_names, "renaming respects word boundaries",
         "ZREA_CC_CALL half-replacing inside ZREA_CC_CALLD"),
        (t_literals_are_renamed_too, "string literals are renamed",
         "CALL FUNCTION 'Z_OLD' still calling the source system's module"),
        (t_longest_name_wins, "longest name replaced first",
         "a shorter prefix name corrupting a longer one"),
        (t_bare_shell_is_recognised, "an empty shell is recognised",
         "a first-run transfer permanently blocked by the data-loss guard"),
        (t_real_table_is_never_acked, "a real table is never auto-acked",
         "acking a field drop on a table that holds data"),
        (t_shell_first_types_are_the_source_bearing_ones, "shell-first list matches the types",
         "adt_create being asked for a type it answers Unsupported for"),
        (t_domain_fixed_values_travel, "a domain's fixed values are extracted",
         "a transferred domain arriving with no value range and no error"),
        (t_fixed_values_survive_the_plan_file, "fixed values survive the plan file",
         "the list written as a repr string and read back as 'none'"),
        (t_deploy_forwards_fixed_values_only_when_there_are_some, "deploy forwards fixed values",
         "the extracted range never reaching the create call"),
        (t_failure_reason_keeps_the_engine_log, "failures keep the engine log",
         "a run file that records the error code and discards the diagnosis"),
        (t_empty_source_is_not_metadata, "an empty include is read as empty",
         "metadata XML deployed as an include's source"),
        (t_reconcile_never_writes, "reconcile is read-only",
         "the stage that reports the truth being able to change it"),
        (t_normalize_gives_sap_lines_back, "normalize repairs the blank line after every line",
         "a source extracted before fd3bb2bf deployed with every line doubled"),
        (t_normalize_reads_renamed_out_files_too, "normalize repairs out/ as rename wrote it",
         "the renamed copy (CRLF, blank lines) slipping past the payload pattern"),
        (t_normalize_leaves_real_blank_lines_alone, "normalize leaves a normal source alone",
         "real blank lines of a source taken for damage and removed"),
        (t_normalize_crlf_only_gets_lf_only, "normalize: CRLF-only gets LF only",
         "line endings fixed by dropping lines"),
        (t_normalize_dry_run_writes_nothing, "normalize dry run writes nothing",
         "a report-only run changing files"),
        (t_normalize_backs_up_and_is_idempotent, "normalize backs up and is idempotent",
         "a repair with no way back, or a second run cutting real lines"),
        (t_normalize_reports_an_alternating_source_and_keeps_it, "normalize keeps an alternating source",
         "a source that alternates code and blank lines cut in half"),
        (t_normalize_reports_a_mixed_file_and_keeps_it, "normalize names a mixed file, never changes it",
         "a hand-edited half-doubled file passing in silence, or being cut"),
        (t_rename_writes_out_with_lf, "rename writes out/ with LF",
         "out/ going back to CRLF on Windows after the extract fix"),
        (t_session_address_comes_from_the_project, "stages 3-4 find the project's session",
         "a session started by aXet that the transfer cannot reach"),
        (t_compare_classifies, "deploy check: each verdict from the texts",
         "a hand fix on the target read as new, same or ours"),
        (t_deploy_writes_a_new_object_and_records_it, "deploy writes a new object and records it",
         "no record of what was sent, so the next run cannot tell its own version"),
        (t_deploy_skips_what_the_target_already_holds, "deploy skips what the target holds",
         "an identical object rewritten (and re-transported) for nothing"),
        (t_deploy_stops_on_a_change_nobody_recorded, "deploy stops on a foreign change",
         "a hand fix or a later run on the target silently overwritten"),
        (t_deploy_overwrites_only_with_a_named_override, "deploy overwrites only when told",
         "an override for one object releasing another"),
        (t_deploy_writes_over_its_own_previous_version, "deploy writes over its own last version",
         "every second run of a plan stopping on its own output"),
        (t_deploy_blank_lines_only_is_written_not_stopped, "deploy: blank-line-only difference is no stop",
         "the old doubled-blank-line damage blocking the repaired source"),
        (t_deploy_writes_over_sap_s_generated_skeleton, "deploy writes over SAP's empty skeleton",
         "the retry after a failed first push stopping on SAP's generated header"),
        (t_deploy_records_only_what_landed, "deploy records only what landed",
         "a failed write recorded as ours, so a later hand fix gets overwritten"),
        (t_deploy_dry_run_compares_and_writes_nothing, "deploy dry run compares, writes nothing",
         "a dry run that writes, or that hides what would stop"),
        (t_deploy_says_what_was_already_there, "deploy says what was already on the target",
         "an existing domain left as it was and reported created + activated"),
        (t_extract_keeps_a_failed_target_search_apart, "extract: a failed target search is not 'not there'",
         "an object of someone else's on the target written into without a word"),
        (t_reconcile_never_verifies_what_it_could_not_check, "reconcile: a failed inactive read is not zero",
         "an inactive object reported as verified after a dropped connection"),
        (t_a_target_that_is_also_a_source_is_renamed_once, "a new name is never renamed again",
         "001 -> 002 beside 002 -> 003 turning both into 003"),
        (t_extract_never_drops_a_module_silently, "extract: an unread module leaves its group out, named",
         "a function module missing from the plan without a word; a package cut at the TADIR cap"),
        (t_reconcile_checks_what_a_group_holds, "reconcile: a group's modules and includes are looked up",
         "a group reported as verified while one of its modules never landed"),
        (t_group_skips_an_include_the_target_holds, "group: an include the target holds is skipped",
         "function group includes and modules escaping the comparison"),
    ]:
        check(name, catches, fn)

    width = max(len(r[1]) for r in RESULTS)
    failed = 0
    for status, name, catches, detail in RESULTS:
        print("  [%s] %-*s  catches: %s" % (status, width, name, catches))
        if status == "FAIL":
            failed += 1
            print("         -> %s" % detail)
    print()
    print("  %d/%d passed" % (len(RESULTS) - failed, len(RESULTS)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
