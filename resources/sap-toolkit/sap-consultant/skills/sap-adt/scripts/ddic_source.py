"""DDL source for a structure or table built from a field list.

SAPClient.create_structure / create_table took `fields` and sent them inside the create
request; SAP keeps only its skeleton from that request (measured on NS4 2026-12-16: a
structure came back with COMPONENT_TO_BE_CHANGED, a table with a client field only). The
definition of a table or structure IS its source, so the fields are written the way every
other DDIC source is: create the shell, then push this text. Stdlib only.
"""
from __future__ import annotations

import re

# Built-in types that take (length) or (length, decimals), and those that take nothing.
_WITH_LENGTH = {"char", "numc", "raw", "sstring", "unit", "cuky", "lchr", "lraw"}
_WITH_DECIMALS = {"dec", "curr", "quan", "d16d", "d34d"}
_FIXED = {"dats", "tims", "int1", "int2", "int4", "int8", "clnt", "lang", "fltp",
          "string", "rawstring", "d16n", "d34n", "datn", "timn", "utcl", "accp", "prec",
          "d16r", "d34r", "d16s", "d34s"}
_SHORT = re.compile(r"^([a-z0-9]+?)(\d+)(?:[_,.](\d+))?$")
_NAME = re.compile(r"^[A-Za-z/][A-Za-z0-9_/]*$")


def type_expr(raw: str) -> str:
    """'char10' -> abap.char(10), 'dec15_2' -> abap.dec(15,2), 'dats' -> abap.dats,
    'abap.char(10)' as given, anything else is a data element name (MATNR, ZKQ_E_X)."""
    t = str(raw or "").strip()
    if not t:
        raise ValueError("a field has no type")
    low = t.lower()
    if low.startswith("abap."):
        return low
    if low in _FIXED:
        return f"abap.{low}"
    m = _SHORT.match(low)
    if m and m.group(1) in _WITH_LENGTH and not m.group(3):
        return f"abap.{m.group(1)}({int(m.group(2))})"
    if m and m.group(1) in _WITH_DECIMALS:
        return f"abap.{m.group(1)}({int(m.group(2))},{int(m.group(3) or 0)})"
    if low in _WITH_LENGTH or low in _WITH_DECIMALS:
        raise ValueError(f"type '{t}' needs a length, e.g. {low}10")
    if not _NAME.match(t):
        raise ValueError(f"type '{t}' is neither a built-in type nor a data element name")
    return low


def _label(text: str) -> str:
    return str(text or "").replace("'", "''")[:60]


def _rows(fields, *, table: bool) -> list[str]:
    if not fields:
        raise ValueError("no fields given")
    names, out = set(), []
    width = max(len(str(f.get("name") or "")) for f in fields)
    for f in fields:
        name = str(f.get("name") or "").strip().lower()
        if not _NAME.match(name):
            raise ValueError(f"field name '{f.get('name')}' is not valid")
        if name in names:
            raise ValueError(f"field '{name.upper()}' is given twice")
        names.add(name)
        key = table and bool(f.get("key"))
        lead = "key " if key else ("    " if table and any(x.get("key") for x in fields) else "")
        tail = " not null" if key else ""
        out.append(f"  {lead}{name.ljust(width)} : {type_expr(f.get('type'))}{tail};")
    return out


def structure_source(name: str, description: str, fields) -> str:
    return "\n".join([
        f"@EndUserText.label : '{_label(description)}'",
        "@AbapCatalog.enhancement.category : #NOT_EXTENSIBLE",
        f"define structure {name.lower()} {{",
        *_rows(fields, table=False),
        "}",
        "",
    ])


_CATEGORY = {"TRANSP": "#TRANSPARENT", "TRANSPARENT": "#TRANSPARENT",
             "GTT": "#GLOBAL_TEMPORARY", "GLOBAL_TEMPORARY": "#GLOBAL_TEMPORARY"}
_MAINT = {"ALLOWED": "#ALLOWED", "RESTRICTED": "#RESTRICTED", "NOT_ALLOWED": "#NOT_ALLOWED",
          "LIMITED": "#LIMITED", "DISPLAY": "#LIMITED"}


def table_source(name: str, description: str, fields, *, table_category: str = "TRANSP",
                 delivery_class: str = "A", data_maintenance: str = "ALLOWED") -> str:
    cat = _CATEGORY.get(str(table_category or "TRANSP").upper())
    if not cat:
        raise ValueError(f"table category '{table_category}' cannot be written as source "
                         f"(only TRANSP or GTT)")
    maint = _MAINT.get(str(data_maintenance or "ALLOWED").upper())
    if not maint:
        raise ValueError(f"data maintenance '{data_maintenance}' is not one of "
                         f"{', '.join(sorted(_MAINT))}")
    dc = str(delivery_class or "A").upper()
    if not re.fullmatch(r"[ACLGEWS]", dc):
        raise ValueError(f"delivery class '{delivery_class}' is not valid")
    if not any(f.get("key") for f in fields or []):
        raise ValueError("a table needs at least one key field (key: True)")
    return "\n".join([
        f"@EndUserText.label : '{_label(description)}'",
        "@AbapCatalog.enhancement.category : #NOT_EXTENSIBLE",
        f"@AbapCatalog.tableCategory : {cat}",
        f"@AbapCatalog.deliveryClass : #{dc}",
        f"@AbapCatalog.dataMaintenance : {maint}",
        f"define table {name.lower()} {{",
        *_rows(fields, table=True),
        "}",
        "",
    ])


def field_differences(requested, got) -> str:
    """'' when the activated fields are the requested ones, in order; else what differs."""
    want = [str(f.get("name") or "").upper() for f in requested]
    have = [str(g or "").strip().upper() for g in got if str(g or "").strip()]
    if want == have:
        return ""
    missing = [w for w in want if w not in have]
    extra = [h for h in have if h not in want]
    parts = []
    if missing:
        parts.append("missing " + ", ".join(missing))
    if extra:
        parts.append("not asked for " + ", ".join(extra))
    if not parts:
        parts.append("order differs: " + ", ".join(have))
    return "; ".join(parts)
