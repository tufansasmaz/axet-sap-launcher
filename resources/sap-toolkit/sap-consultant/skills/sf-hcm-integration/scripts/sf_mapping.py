#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sf_mapping.py - what the SuccessFactors Employee Central replication does in this S/4HANA HCM
system: which customizing is filled, what each EC code and key becomes in HCM, what the project
still has to fill, and whether a maintained row points at something that does not exist. Reads
only (free SQL through the project's ADT surface); never calls SuccessFactors.

    py sf_mapping.py inventory --cwd . [--country TR]
    py sf_mapping.py mapping   --cwd . --country TR --molga 47 [--lang tr|en] [--out <dir>]
    py sf_mapping.py check     --cwd . --country TR --molga 47
    py sf_mapping.py status    --cwd . [--pernr 79]

`mapping` writes SF_HCM_Mapping_<country>.md and .csv into docs/_Project/Integration/ (the kit's
docs layout) unless --out says otherwise. The HCM field a code value lands in comes from
references/EC_MAPPING.json, which holds only what was read in SAP's classes.

Exit: 0 nothing wrong, 1 errors found (check), 2 could not read.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hr_rfc  # noqa: E402

REF = json.loads((HERE.parent / "references" / "EC_MAPPING.json").read_text(encoding="utf-8"))
MAX_SHOWN = 20
CHUNK = 100

# (table, side, what): the customizing and the runtime tables of the replication, by group.
TABLES = [
    ("setup", "T77SFEC_COUNTRY", "customer", "countries replicated (empty: every country)"),
    ("setup", "T77SFEC_PUSH_REP", "customer", "push replication job and user"),
    ("setup", "T77SFEC_PTP_CONF", "customer", "query configuration (point to point)"),
    ("setup", "HRSFEC_CNTRY", "SAP", "country -> main class per content type"),
    ("setup", "HRSFEC_D_REPCLAS", "SAP", "country -> compensation, cost, date classes"),
    ("setup", "T77SFEC_HIR_IMPC", "customer", "hire class per country (overrides _IMPS)"),
    ("setup", "T77SFEC_ADR_IMPC", "customer", "address class per country (overrides _IMPS)"),
    ("setup", "T77SFEC_BANKMAPC", "customer", "bank class per country (overrides _BANKMAPS)"),
    ("infotypes", "T77SFEC_S_SUP_IT", "SAP", "infotypes the replication supports"),
    ("infotypes", "T77SFEC_C_SUP_IT", "customer", "infotypes the customer added"),
    ("infotypes", "T77SFEC_IT_FILT", "customer", "infotypes / subtypes the replication leaves alone"),
    ("infotypes", "T77SFEC_S_INFTY", "SAP", "EC node -> infotype a customer field may go to"),
    ("codes", "T77SFEC_CVPROPS", "SAP", "how each EC code list is mapped (mode)"),
    ("codes", "T77SFEC_CVPROPC", "customer", "the mode, changed by the customer"),
    ("codes", "T77SFEC_CVMAPS", "SAP", "EC code -> HCM value, SAP's"),
    ("codes", "T77SFEC_CVMAPC", "customer", "EC code -> HCM value, the customer's"),
    ("codes", "T77SFEC_CVMAP2C", "customer", "two EC codes -> one HCM value"),
    ("codes", "T77SFEC_REVCVMPC", "customer", "HCM value -> EC code (back to EC)"),
    ("keys", "T77SFEC_KMAPCOMC", "customer", "EC company -> company code"),
    ("keys", "T77SFEC_KMAPPEST", "customer", "EC location -> personnel area / subarea"),
    ("keys", "T77SFEC_KMAPCOSC", "customer", "EC cost centre -> cost centre"),
    ("fields", "T77SFEC_EXTMAP", "customer", "EC field -> infotype field"),
    ("pay", "T77SFEC_WT_PROC", "customer", "wage type -> infotype it is written to"),
    ("pay", "T77SFEC_WTP_ADPY", "customer", "additional payment wage type -> infotype"),
    ("pay", "T77SFEC_PC_OCRSN", "customer", "pay component -> off-cycle reason"),
    ("pay", "T77SFEC_CURR", "customer", "wage type -> storage currency"),
    ("dates", "T77SFEC_MAP_DATE", "customer", "EC date -> date type (IT0041)"),
    ("dates", "T77SFEC_MAP_DAT2", "customer", "EC date -> date type (IT0041), second table"),
    ("runtime", "HRSFEC_D_EEKEYMP", "runtime", "EC employee -> personnel number"),
    ("runtime", "HRSFEC_D_REPSTAT", "runtime", "replication status per person"),
    ("runtime", "HRSFEC_D_REPSMSG", "runtime", "replication messages"),
    ("runtime", "HRSFEC_D_EE_QUAR", "runtime", "persons in quarantine"),
]

# Customer rows checked against what they point at: (table, columns, [(target, {target col: col})]).
ROW_CHECKS = [
    ("T77SFEC_WT_PROC", ["MOLGA", "LGART", "INFTY"],
     [("T512W", {"MOLGA": "MOLGA", "LGART": "LGART"}), ("T582A", {"INFTY": "INFTY"})]),
    ("T77SFEC_WTP_ADPY", ["MOLGA", "LGART", "INFTY"],
     [("T512W", {"MOLGA": "MOLGA", "LGART": "LGART"}), ("T582A", {"INFTY": "INFTY"})]),
    ("T77SFEC_PC_OCRSN", ["COUNTRY_ISO", "PAY_COMPONENT", "MOLGA", "OCRSN"], [("T52OCR", {"OCRSN": "OCRSN"})]),
    ("T77SFEC_CURR", ["MOLGA", "LGART", "WAERS", "WAERS_REPL"],
     [("T512W", {"MOLGA": "MOLGA", "LGART": "LGART"}), ("TCURC", {"WAERS": "WAERS"})]),
    ("T77SFEC_MAP_DATE", ["MOLGA", "EC_DATE_NODE", "EC_DATE_NAME", "ERP_DATE_TYPE"], [("T548Y", {"DATAR": "ERP_DATE_TYPE"})]),
    ("T77SFEC_MAP_DAT2", ["MOLGA", "EC_DATE_NODE", "EC_DATE_NAME", "ERP_DATE_TYPE"], [("T548Y", {"DATAR": "ERP_DATE_TYPE"})]),
    ("T77SFEC_IT_FILT", ["MOLGA", "INFTY", "SUBTY"], [("T582A", {"INFTY": "INFTY"})]),
    ("T77SFEC_C_SUP_IT", ["INFTY"], [("T582A", {"INFTY": "INFTY"})]),
    ("T77SFEC_EXTMAP", ["NODE_NAME", "ELEMENT_NAME", "INFOTYPE", "FIELDNAME", "EC_DATA_TYPE"],
     [("T77SFEC_S_INFTY", {"NODE_NAME": "NODE_NAME", "INFOTYPE": "INFOTYPE"})]),
]

# The document's fixed words. scripts/test_hr_skills.py holds them equal to the `sf_mapping` table of
# plugins/office-tools/lib/doc_language.json (a loose skill cannot read that file at run time).
TEXT = {
    "title": ("SuccessFactors EC → HCM Eşleme", "SuccessFactors EC → HCM Mapping"),
    "note": ("Bu belge sistem okunarak üretildi; sisteme hiçbir şey yazılmadı.",
             "This document was produced by reading the system; nothing was written to it."),
    "system": ("Sistem", "System"), "date": ("Tarih", "Date"), "country": ("Ülke", "Country"),
    "sec_setup": ("Replikasyon Kurulumu", "Replication Setup"),
    "sec_infotypes": ("Bilgi Tipleri", "Infotypes"),
    "sec_codes": ("Kod Değeri Eşlemesi", "Code Value Mapping"),
    "sec_keys": ("Anahtar Eşlemesi", "Key Mapping"),
    "sec_fields": ("Müşteri Alan Eşlemesi", "Customer Field Mapping"),
    "sec_pay": ("Ücret ve Tarih Eşlemesi", "Pay and Date Mapping"),
    "sec_country": ("Ülkeye Özgü Alanlar", "Country-Specific Fields"),
    "sec_todo": ("Projenin Dolduracakları", "What the Project Fills"),
    "sec_errors": ("Hatalar", "Errors"),
    "col_value": ("Değer", "Value"), "col_table": ("Tablo", "Table"),
    "col_type": ("EC kod listesi", "EC code list"), "col_mode": ("Eşleme biçimi", "Mapping mode"),
    "col_hcm": ("HCM alanı", "HCM field"), "col_sap": ("SAP satırı", "SAP rows"),
    "col_cust": ("Müşteri satırı", "Customer rows"), "col_state": ("Durum", "Status"),
    "col_ec": ("EC tarafı", "EC side"), "col_evidence": ("Kanıt", "Evidence"),
    "st_sap": ("SAP'nin", "SAP's"), "st_filled": ("dolu", "filled"), "st_todo": ("DOLDURULACAK", "TO FILL"),
    "st_as_is": ("aynen alınır", "taken as is"),
    "st_as_is_unless": ("doldurulmazsa aynen alınır", "taken as is unless filled"),
    "st_empty": ("boş", "empty"), "st_not_read": ("kit okumadı", "not read by the kit"),
    "st_every_country": ("filtre yok: her ülke", "no filter: every country"),
    "todo_code": ("{0} → {1} (biçim {2}): müşteri satırı yok. Satır yoksa: {3}.",
                  "{0} → {1} (mode {2}): no customer row. Without one: {3}."),
    "todo_key": ("{0} boş ({1} → {2}). Satır yoksa: {3}.",
                 "{0} is empty ({1} → {2}). Without a row: {3}."),
    "nr_message_blank": ("çalışana bir hata iletisi yazılır, alan boş kalır",
                         "an error message is collected for the employee and the field stays empty"),
    "nr_massg_blank": ("MASSG boş kalır (neden aktarılmaz)", "MASSG stays empty (the reason is not replicated)"),
    "nr_as_is": ("EC değeri bir ileti ile aynen alınır", "the EC value is taken as it is, with a message"),
    "nr_location": ("WERKS boş kalır ve HRSFEC_SERVICES 094 hatası verilir",
                    "WERKS stays empty and error HRSFEC_SERVICES 094 is raised"),
    "nr_company": ("'*' satırı, o da yoksa EC şirket kimliği (en çok 4 karakter) aynen alınır",
                   "the row '*', else the EC company ID (at most 4 characters) is taken as it is"),
    "nr_unknown": ("kit bunu okumadı", "not read by the kit"),
    "mode_S": ("SAP'nin tablosu", "SAP's table"),
    "mode_SI": ("SAP'nin tablosu, yoksa EC değeri aynen", "SAP's table, else the EC value as it is"),
    "mode_C": ("müşterinin tablosu", "the customer's table"),
    "mode_CI": ("müşterinin tablosu, yoksa EC değeri aynen", "the customer's table, else the EC value as it is"),
    "mode_I": ("EC değeri aynen", "the EC value as it is"),
    "mode_by_customer": ("biçimi müşteri değiştirdi", "mode changed by the customer"),
    "col_node": ("EC düğümü", "EC node"), "col_infty": ("Bilgi tipi", "Infotype"),
    "supported": ("desteklenen bilgi tipleri", "supported infotypes"),
    "customer_added": ("müşterinin eklediği bilgi tipleri", "infotypes added by the customer"),
    "left_alone": ("replikasyonun dokunmadığı bilgi tipi / alt tipler", "infotypes / subtypes the replication leaves alone"),
    "nodes_note": ("müşteri alanının yazılabileceği bilgi tipleri", "the infotypes a customer field may be written to"),
    "first_hire": ("ilk işe giriş tarihi", "the first hire date"),
    "no_errors": ("Bakımı yapılmış satırlarda hata yok.", "No error in the maintained rows."),
}


class Unreadable(Exception):
    pass


def t(key: str, lang: str) -> str:
    return TEXT[key][0 if lang == "tr" else 1]


def q(cwd: str, query: str) -> list[dict]:
    res = hr_rfc.sql(cwd, query)
    if not res["ok"]:
        raise Unreadable(res["message"])
    return res["rows"]


def lit(v: str) -> str:
    return "'" + str(v).replace("'", "''") + "'"


def today() -> str:
    return dt.date.today().strftime("%Y%m%d")


def count(cwd: str, table: str) -> int:
    return int(q(cwd, f"SELECT COUNT(*) AS n FROM {table}")[0]["N"])


def rows_of(cwd: str, table: str, cols: list[str], where: str = "") -> list[dict]:
    return q(cwd, f"SELECT {', '.join(cols)} FROM {table}{(' WHERE ' + where) if where else ''}")


def present(cwd: str, table: str, mapping: dict[str, str], rows: list[dict]) -> set[tuple]:
    """The tuples of `table`'s columns (mapping's keys) that exist, for the values in `rows`."""
    tcols = list(mapping)
    first = tcols[0]
    # Both spellings in the filter: EC node names are stored as written (job_information), SAP keys in
    # upper case; the comparison below is case-blind.
    vals = sorted({v for r in rows if r.get(mapping[first]) for v in (r[mapping[first]], r[mapping[first]].upper())})
    found: set[tuple] = set()
    for i in range(0, len(vals), CHUNK):
        part = ", ".join(lit(v) for v in vals[i:i + CHUNK])
        for r in q(cwd, f"SELECT DISTINCT {', '.join(tcols)} FROM {table} WHERE {first} IN ({part})"):
            found.add(tuple(r[c].upper() for c in tcols))
    return found


def missing_refs(cwd: str, rows: list[dict], target: str, mapping: dict[str, str]) -> list[dict]:
    """Rows whose values (all non-blank) are not in `target`."""
    want = [r for r in rows if all(r.get(src) for src in mapping.values())]
    have = present(cwd, target, mapping, want) if want else set()
    return [r for r in want if tuple(r[src].upper() for src in mapping.values()) not in have]


# ---- the code value lists -------------------------------------------------------------
def modes(cwd: str, country: str) -> dict[str, dict]:
    """Effective mapping properties per EC data type on today."""
    cols = ["EC_DATA_TYPE", "COUNTRY_ISO", "ALT_LIST_ID", "IS_COUNTRY_DEPENDENT", "MAPPING_MODE"]
    where = f"country_iso IN ( ' ', {lit(country)} ) AND begda <= '{today()}' AND endda >= '{today()}'"
    out: dict[str, dict] = {}
    rows = {side: rows_of(cwd, table, cols, where)
            for table, side in (("T77SFEC_CVPROPS", "SAP"), ("T77SFEC_CVPROPC", "customer"))}
    # SAP's order (CL_HRSFEC_CODE_VALUE_MAPPING=>GET_DT_PROPERTIES_WITH_VAL): the customer's row for
    # the country, SAP's for the country, the customer's for all countries, SAP's for all countries.
    for side, for_country in (("SAP", False), ("customer", False), ("SAP", True), ("customer", True)):
        for r in rows[side]:
            if bool(r["COUNTRY_ISO"]) == for_country:
                out[r["EC_DATA_TYPE"]] = {"mode": r["MAPPING_MODE"], "alt": r["ALT_LIST_ID"],
                                          "dep": r["IS_COUNTRY_DEPENDENT"] == "X", "set_by": side}
    return out


def code_rows(cwd: str, table: str, country: str) -> dict[tuple, list[dict]]:
    cols = ["EC_DATA_TYPE", "COUNTRY_ISO", "ALT_LIST_ID", "EC_CODE_VALUE", "ERP_CODE_VALUE"]
    out: dict[tuple, list[dict]] = {}
    for r in rows_of(cwd, table, cols, f"country_iso IN ( ' ', {lit(country)} )"):
        out.setdefault((r["EC_DATA_TYPE"], r["COUNTRY_ISO"], r["ALT_LIST_ID"]), []).append(r)
    return out


def code_report(cwd: str, country: str, molga: str) -> tuple[list[dict], list[str]]:
    props = modes(cwd, country)
    sap, cust = code_rows(cwd, "T77SFEC_CVMAPS", country), code_rows(cwd, "T77SFEC_CVMAPC", country)
    items, errors = [], []
    for typ in sorted(props):
        p = props[typ]
        key = (typ, country if p["dep"] else "", p["alt"])
        s_rows, c_rows = sap.get(key, []), cust.get(key, [])
        ref = REF["code_values"].get(typ, {})
        mode = p["mode"]
        if mode in ("C", "CI"):
            state = "st_filled" if c_rows else ("st_todo" if mode == "C" else "st_as_is_unless")
        elif mode in ("S", "SI"):
            state = "st_sap"
        else:
            state = "st_as_is"
        items.append({"type": typ, "mode": mode, "set_by": p["set_by"], "hcm": ref.get("field", ""),
                      "sap": len(s_rows), "cust": len(c_rows), "state": state,
                      "no_row": ref.get("no_row", ""), "evidence": ref.get("evidence", "")})
        chk = ref.get("check")
        if chk and c_rows:
            mapping = {chk["column"]: "ERP_CODE_VALUE"}
            rows = [dict(r) for r in c_rows]
            if chk.get("molga"):
                mapping = {"MOLGA": "MOLGA", chk["column"]: "ERP_CODE_VALUE"}
                for r in rows:
                    r["MOLGA"] = molga
            for r in missing_refs(cwd, rows, chk["table"], mapping):
                errors.append(f"T77SFEC_CVMAPC {typ} {r['EC_CODE_VALUE']} -> {r['ERP_CODE_VALUE']}: "
                              f"not in {chk['table']}-{chk['column']}" + (f" for MOLGA {molga}" if chk.get("molga") else ""))
    return items, errors


# ---- keys and the other customer tables --------------------------------------------------
def mapping_of(chk: dict) -> dict[str, str]:
    """{target column: source column} of one check in EC_MAPPING.json's keys."""
    return chk.get("columns") or {chk["column"]: chk["from"]}


def key_report(cwd: str) -> tuple[list[dict], list[str]]:
    items, errors = [], []
    for k in REF["keys"]:
        cols = [k["ec"]] + sorted({src for chk in k["check"] for src in mapping_of(chk).values()})
        rows = rows_of(cwd, k["table"], cols)
        items.append({**k, "rows": rows})
        for chk in k["check"]:
            mapping = mapping_of(chk)
            for r in missing_refs(cwd, rows, chk["table"], mapping):
                vals = ", ".join(f"{src}={r[src]}" for src in mapping.values())
                errors.append(f"{k['table']} {r[k['ec']]} -> {vals}: not in {chk['table']}")
    return items, errors


def row_checks(cwd: str) -> tuple[dict[str, list[dict]], list[str]]:
    data, errors = {}, []
    for table, cols, rules in ROW_CHECKS:
        rows = rows_of(cwd, table, cols)
        data[table] = rows
        for target, mapping in rules:
            for r in missing_refs(cwd, rows, target, mapping):
                vals = ", ".join(f"{src}={r[src]}" for src in mapping.values())
                errors.append(f"{table} ({' '.join(r[c] for c in cols if r[c])}): {vals} not in {target}")
    for r in data["T77SFEC_EXTMAP"]:
        if r["INFOTYPE"] and r["FIELDNAME"]:
            found = q(cwd, f"SELECT fieldname FROM dd03l WHERE tabname = {lit('P' + r['INFOTYPE'])} "
                           f"AND fieldname = {lit(r['FIELDNAME'].upper())} AND as4local = 'A'")
            if not found:
                errors.append(f"T77SFEC_EXTMAP {r['NODE_NAME']}.{r['ELEMENT_NAME']}: "
                              f"P{r['INFOTYPE']}-{r['FIELDNAME']} does not exist")
    return data, errors


def setup(cwd: str, country: str) -> dict:
    def one(table: str, col: str, keycol: str, val: str, cols: str = "") -> str:
        rows = q(cwd, f"SELECT {keycol}, {col} FROM {table} WHERE {keycol} IN ( 'XX', {lit(val)} ){cols}")
        by = {r[keycol]: r[col] for r in rows}
        return by.get(val) or (by.get("XX", "") + (" (XX)" if by.get("XX") else ""))

    def own(table: str, keycol: str, col: str) -> str:
        rows = q(cwd, f"SELECT {col} FROM {table} WHERE {keycol} = {lit(country)}")
        return rows[0][col] if rows else ""

    return {
        "countries": [r["INTCA"] for r in rows_of(cwd, "T77SFEC_COUNTRY", ["INTCA"])],
        "main": one("HRSFEC_CNTRY", "CLASS_NAME", "COUNTRY_ISO", country, " AND replcontenttype = 'ECEMD'"),
        "hire": own("T77SFEC_HIR_IMPC", "INTCA", "HIRE_IMPL_CLASS") or one("T77SFEC_HIR_IMPS", "HIRE_IMPL_CLASS", "INTCA", country),
        "address": own("T77SFEC_ADR_IMPC", "INTCA", "ADDR_IMPL_CLASS") or one("T77SFEC_ADR_IMPS", "ADDR_IMPL_CLASS", "INTCA", country),
        "bank": own("T77SFEC_BANKMAPC", "COUNTRY_ISO", "BANK_DET_MAP_CLS") or one("T77SFEC_BANKMAPS", "BANK_DET_MAP_CLS", "COUNTRY_ISO", country),
        "push": rows_of(cwd, "T77SFEC_PUSH_REP", ["PUSH_REPL_JOB_IND", "REPLICATION_USER", "CONFIGURATION_ID"]),
        "ptp": rows_of(cwd, "T77SFEC_PTP_CONF", ["CONFIG_ID", "COMPANY", "COUNTRY", "TARGET_SYSTEM"]),
        "address_fields": rows_of(cwd, "HRSFEC_D_ADR_MAP", ["TARGET_FIELD", "SOURCE_FIELD", "SOURCE_FIELD_2"],
                                  f"intca = {lit(country)}"),
        "supported": [r["INFTY"] for r in rows_of(cwd, "T77SFEC_S_SUP_IT", ["INFTY"])],
        "nodes": rows_of(cwd, "T77SFEC_S_INFTY", ["NODE_NAME", "INFOTYPE"]),
    }


def in_use(cwd: str) -> bool:
    """Anything says this system takes employees from EC: a mapped employee, a status, a key map."""
    return any(count(cwd, tb) for tb in ("HRSFEC_D_EEKEYMP", "HRSFEC_D_REPSTAT", "T77SFEC_KMAPCOMC",
                                          "T77SFEC_KMAPPEST", "T77SFEC_PTP_CONF", "T77SFEC_PUSH_REP"))


def collect(cwd: str, country: str, molga: str) -> dict:
    codes, e1 = code_report(cwd, country, molga)
    keys, e2 = key_report(cwd)
    rows, e3 = row_checks(cwd)
    return {"setup": setup(cwd, country), "codes": codes, "keys": keys, "rows": rows,
            "errors": e1 + e2 + e3, "in_use": in_use(cwd)}


def todo(d: dict, lang: str) -> list[str]:
    """What a project fills: empty key maps and mode C code lists without a customer row."""
    nr = lambda v: t(f"nr_{v}" if v else "nr_unknown", lang)  # noqa: E731
    out = [t("todo_key", lang).format(k["table"], k["what"], k["hcm"], nr(k.get("no_row")))
           for k in d["keys"] if not k["rows"]]
    out += [t("todo_code", lang).format(c["type"], c["hcm"] or t("st_not_read", lang), c["mode"], nr(c["no_row"]))
            for c in d["codes"] if c["state"] == "st_todo"]
    return out


# ---- the document -------------------------------------------------------------------------
def md_table(head: list[str], rows: list[list]) -> list[str]:
    cell = lambda v: str(v).replace("|", "\\|")  # noqa: E731
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + \
           ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows] + [""]


def document(d: dict, system: str, country: str, molga: str, lang: str) -> tuple[str, list[list]]:
    s, L = d["setup"], (lambda k: t(k, lang))
    csv_rows: list[list] = []
    out = [f"# {L('title')} — {country}", "",
           f"**{L('system')}:** {system} · **{L('date')}:** {dt.date.today():%d.%m.%Y} · "
           f"**{L('country')}:** {country} (MOLGA {molga})", "", f"> {L('note')}", "",
           f"## 1. {L('sec_setup')}", ""]
    setup_rows = [["T77SFEC_COUNTRY", ", ".join(s["countries"]) or L("st_every_country")],
                  ["HRSFEC_CNTRY (ECEMD)", s["main"]], ["T77SFEC_HIR_IMP*", s["hire"]],
                  ["T77SFEC_ADR_IMP*", s["address"]], ["T77SFEC_BANKMAP*", s["bank"]],
                  ["T77SFEC_PUSH_REP", "; ".join(" ".join(v for v in r.values() if v) for r in s["push"]) or L("st_empty")],
                  ["T77SFEC_PTP_CONF", "; ".join(" ".join(v for v in r.values() if v) for r in s["ptp"]) or L("st_empty")]]
    out += md_table([L("col_table"), L("col_value")], setup_rows)
    csv_rows += [["setup", a, b, "", ""] for a, b in setup_rows]
    if s["address_fields"]:
        rows = [[r["SOURCE_FIELD"] + (" + " + r["SOURCE_FIELD_2"] if r["SOURCE_FIELD_2"] else ""), r["TARGET_FIELD"]]
                for r in s["address_fields"]]
        out += [f"HRSFEC_D_ADR_MAP ({country}, IT0006):", ""] + md_table([L("col_ec"), L("col_hcm")], rows)
        csv_rows += [["address", a, b, "HRSFEC_D_ADR_MAP", ""] for a, b in rows]
    out += [f"## 2. {L('sec_infotypes')}", "", f"T77SFEC_S_SUP_IT ({L('supported')}): " + ", ".join(s["supported"]), "",
            f"T77SFEC_S_INFTY ({L('nodes_note')}):", ""]
    out += md_table([L("col_node"), L("col_infty")], [[r["NODE_NAME"], r["INFOTYPE"]] for r in s["nodes"]])
    for table, word in (("T77SFEC_C_SUP_IT", "customer_added"), ("T77SFEC_IT_FILT", "left_alone")):
        rws = d["rows"][table]
        out += [f"{table} ({L(word)}): " + ("; ".join(" ".join(v for v in r.values() if v) for r in rws) or L("st_empty")), ""]
    out += [f"## 3. {L('sec_codes')}", ""]
    crows = [[c["type"], c["mode"] + ("" if c["set_by"] == "SAP" else " *"), c["hcm"] or L("st_not_read"),
              c["sap"], c["cust"], L(c["state"])] for c in d["codes"]]
    out += md_table([L("col_type"), L("col_mode"), L("col_hcm"), L("col_sap"), L("col_cust"), L("col_state")], crows)
    out += ["; ".join(f"{m} = {L('mode_' + m)}" for m in ("S", "SI", "C", "CI", "I")) + " (* = " + L("mode_by_customer") + ")", ""]
    csv_rows += [["code", r[0], r[2], r[1], r[5]] for r in crows]
    out += [f"## 4. {L('sec_keys')}", ""]
    for k in d["keys"]:
        out += [f"**{k['what']}** → {k['hcm']} ({k['table']})", ""]
        if k["rows"]:
            cols = list(k["rows"][0])
            out += md_table(cols, [[r[c] for c in cols] for r in k["rows"][:200]])
        else:
            out += [L("st_todo"), ""]
        csv_rows += [["key", k["table"], k["hcm"], len(k["rows"]), L("st_filled") if k["rows"] else L("st_todo")]]
    out += [f"## 5. {L('sec_fields')}", ""]
    ext = d["rows"]["T77SFEC_EXTMAP"]
    out += md_table(["NODE_NAME", "ELEMENT_NAME", "INFOTYPE", "FIELDNAME", "EC_DATA_TYPE"],
                    [[r[c] for c in ("NODE_NAME", "ELEMENT_NAME", "INFOTYPE", "FIELDNAME", "EC_DATA_TYPE")] for r in ext]) \
        if ext else [L("st_empty"), ""]
    out += [f"## 6. {L('sec_pay')}", ""]
    for table in ("T77SFEC_WT_PROC", "T77SFEC_WTP_ADPY", "T77SFEC_PC_OCRSN", "T77SFEC_CURR",
                  "T77SFEC_MAP_DATE", "T77SFEC_MAP_DAT2"):
        rws = d["rows"][table]
        out += [f"**{table}**", ""] + (md_table(list(rws[0]), [list(r.values()) for r in rws]) if rws else [L("st_empty"), ""])
        csv_rows += [["pay", table, "", len(rws), L("st_filled") if rws else L("st_empty")]]
    spec = REF["countries"].get(country)
    if spec:
        out += [f"## 7. {L('sec_country')}", ""]
        rows = [[f["hcm"], L(f["ec"][1:]) if f["ec"].startswith("@") else f["ec"], f["evidence"]] for f in spec["fields"]]
        out += md_table([L("col_hcm"), L("col_ec"), L("col_evidence")], rows)
        csv_rows += [["country", r[1], r[0], "", r[2]] for r in rows]
    out += [f"## 8. {L('sec_todo')}", ""] + ([f"- {x}" for x in todo(d, lang)] or [L("st_empty")]) + [""]
    out += [f"## 9. {L('sec_errors')}", ""] + ([f"- {e}" for e in d["errors"]] or [L("no_errors")]) + [""]
    return "\n".join(out), csv_rows


def out_dir(cwd: str, given: str | None) -> Path:
    if given:
        Path(given).mkdir(parents=True, exist_ok=True)
        return Path(given)
    import docs_layout
    root = docs_layout.find_root(cwd)
    folder, _ = docs_layout.resolve(root, "Integration")
    docs_layout.check_path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


# ---- commands -----------------------------------------------------------------------------
def cmd_inventory(a) -> int:
    group = None
    for g, table, side, what in TABLES:
        if g != group:
            print(f"\n[{g}]")
            group = g
        print(f"  {table:<18} {side:<9} {count(a.cwd, table):>6}  {what}")
    if a.country:
        s = setup(a.cwd, a.country)
        print(f"\n{a.country}: main {s['main']}, hire {s['hire']}, address {s['address']}, bank {s['bank']}")
    return 0


def cmd_mapping(a) -> int:
    d = collect(a.cwd, a.country, a.molga)
    text, rows = document(d, Path(a.cwd).resolve().name, a.country, a.molga, a.lang)
    folder = out_dir(a.cwd, a.out)
    md = folder / f"SF_HCM_Mapping_{a.country}.md"
    md.write_text(text, encoding="utf-8")
    with (folder / f"SF_HCM_Mapping_{a.country}.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["section", "ec_side_or_table", "hcm_side", "mode_or_rows", "status_or_evidence"])
        w.writerows(rows)
    print(f"[OK] {md}  ({len(d['codes'])} code lists, {len(todo(d, a.lang))} to fill, {len(d['errors'])} errors)")
    if not d["in_use"]:
        print("[INFO] no employee is replicated and no key is mapped on this system: section 8 is the list a "
              "project fills before the first replication.")
    return 1 if d["errors"] else 0


def cmd_check(a) -> int:
    d = collect(a.cwd, a.country, a.molga)
    for e in d["errors"][:MAX_SHOWN * 5]:
        print(f"[ERROR] {e}")
    for x in todo(d, "en"):
        print(f"[OPEN]  {x}")
    if not d["in_use"]:
        print("[INFO] replication is not set up here (no employee mapped, no key mapping, no push or query "
              "configuration): the OPEN lines are what a project fills, not faults.")
    print(f"{len(d['errors'])} error(s), {len(todo(d, 'en'))} open")
    return 1 if d["errors"] else 0


def msg_text(cwd: str, rows: list[dict], lang: str) -> dict[tuple, str]:
    ids = sorted({r["MSGID"] for r in rows if r["MSGID"]})
    texts: dict[tuple, str] = {}
    for i in range(0, len(ids), CHUNK):
        part = ", ".join(lit(x) for x in ids[i:i + CHUNK])
        for spr in ("E", lang.upper()[:1]):
            for r in q(cwd, f"SELECT arbgb, msgnr, text FROM t100 WHERE sprsl = {lit(spr)} AND arbgb IN ({part})"):
                texts[(r["ARBGB"], r["MSGNR"])] = r["TEXT"]
    return texts


def fill(text: str, vals: list[str]) -> str:
    for i, v in enumerate(vals, 1):
        text = text.replace(f"&{i}", v)
    for v in vals:
        text = text.replace("&", v, 1)
    return text


def cmd_status(a) -> int:
    where = f" WHERE pernr = {lit(a.pernr.zfill(8))}" if a.pernr else ""
    mapped = q(a.cwd, f"SELECT COUNT(*) AS n FROM hrsfec_d_eekeymp{where}")[0]["N"]
    states = q(a.cwd, "SELECT cur_repl_status, COUNT(*) AS n FROM hrsfec_d_repstat GROUP BY cur_repl_status")
    quar = count(a.cwd, "HRSFEC_D_EE_QUAR")
    print(f"employees mapped EC -> PERNR: {mapped}; in quarantine: {quar}")
    print("replication status: " + (", ".join(f"{r['CUR_REPL_STATUS'] or '-'}={r['N']}" for r in states) or "no person"))
    if a.pernr:
        for r in q(a.cwd, f"SELECT employee_id, employment_id, bukrs, user_id FROM hrsfec_d_eekeymp{where}"):
            print(f"  EC employee {r['EMPLOYEE_ID']} employment {r['EMPLOYMENT_ID']} user {r['USER_ID']} BUKRS {r['BUKRS']}")
    msgs = q(a.cwd, "SELECT pernr, infty, begda, msgty, msgid, msgno, msgv1, msgv2, msgv3, msgv4 FROM hrsfec_d_repsmsg "
                    f"WHERE msgty IN ( 'E', 'A' ){where.replace(' WHERE ', ' AND ')}")
    texts = msg_text(a.cwd, msgs, "E")
    for r in msgs[:MAX_SHOWN * 5]:
        txt = fill(texts.get((r["MSGID"], r["MSGNO"]), ""), [r["MSGV1"], r["MSGV2"], r["MSGV3"], r["MSGV4"]])
        print(f"  [{r['MSGTY']}] {r['PERNR']} IT{r['INFTY']} {r['BEGDA']}: {r['MSGID']} {r['MSGNO']} {txt}")
    if not int(mapped) and not states:
        print("[INFO] no employee has been replicated to this system.")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):      # the console is cp1252; the document words are not
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="SuccessFactors EC -> HCM replication: mapping and checks, read only.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("inventory", "mapping", "check", "status"):
        p = sub.add_parser(name)
        p.add_argument("--cwd", default=".")
        if name in ("mapping", "check"):
            p.add_argument("--country", required=True, help="ISO code of the country (TR)")
            p.add_argument("--molga", required=True, help="the HCM country grouping (47 for Turkey)")
        if name == "inventory":
            p.add_argument("--country")
        if name == "mapping":
            p.add_argument("--lang", choices=("tr", "en"), default="tr")
            p.add_argument("--out", help="folder for the .md and .csv (default: docs/_Project/Integration)")
        if name == "status":
            p.add_argument("--pernr")
    a = ap.parse_args(argv)
    if getattr(a, "country", None):
        a.country = a.country.upper()
    try:
        return {"inventory": cmd_inventory, "mapping": cmd_mapping, "check": cmd_check, "status": cmd_status}[a.cmd](a)
    except Unreadable as e:
        print(f"[FAIL] could not read: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
