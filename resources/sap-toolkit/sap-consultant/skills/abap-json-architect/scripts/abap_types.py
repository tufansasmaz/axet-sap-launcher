"""JSON schema -> ABAP TYPES, name mappings and a usage snippet.

Two targets:
  classic  /ui2/cl_json (on-premise, private cloud). Components keep the JSON name
           (ABAP is case-insensitive, so SalesOrder stays readable); every name the
           serializer would not produce by itself goes into a name_mappings table.
  cloud    xco_cp_json (ABAP Cloud). Components are snake_case and the
           underscore_to_pascal_case transformation maps them; names that do not
           survive that round trip are listed, because xco has no per-field mapping.

Scalar mapping, and what is a guess, is documented in references/ABAP_MAPPING.md.
Every guess carries a `" guess:` comment in the TYPES and guess=True in the field rows.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

import openapi_model as om

MAX_NAME = 30


def shorten(name: str, limit: int = MAX_NAME) -> str:
    """Deterministic: a name over the limit keeps its head and gets a 4-hex hash tail."""
    if len(name) <= limit:
        return name
    tail = hashlib.sha1(name.encode("utf-8")).hexdigest()[:4]
    return name[: limit - 5].rstrip("_") + "_" + tail


def ident(raw: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    if not s or not s[0].isalpha():
        s = "x" + s
    return s


def type_base(ref: str) -> str:
    """API_SALES_ORDER_SRV.A_SalesOrderItemType-create -> salesorderitem_c."""
    base = ref.rsplit(".", 1)[-1]
    base, _, variant = base.partition("-")
    base = re.sub(r"^A_", "", base)
    base = re.sub(r"_?Type$", "", base) or base
    suffix = {"create": "_c", "update": "_u"}.get(variant, "_" + variant if variant else "")
    return ident(base + suffix).lower()


def snake(raw: str) -> str:
    return re.sub(r"(?<!^)([A-Z])", r"_\1", raw).lower()


def pascal(snake_name: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in snake_name.split("_"))


@dataclass
class Registry:
    target: str = "classic"
    defs: list[str] = field(default_factory=list)
    names: set[str] = field(default_factory=set)
    by_ref: dict[str, str] = field(default_factory=dict)
    mappings: dict[str, str] = field(default_factory=dict)  # ABAP upper -> JSON
    conflicts: list[str] = field(default_factory=list)
    unmappable: list[str] = field(default_factory=list)
    shortened: list[str] = field(default_factory=list)
    guesses: list[str] = field(default_factory=list)
    cut: list[str] = field(default_factory=list)

    def unique(self, base: str) -> str:
        name = shorten(base)
        n = 2
        while name.upper() in self.names:
            name = shorten(f"{base[:24]}_{n}")
            n += 1
        self.names.add(name.upper())
        return name


def scalar_abap(s: dict) -> tuple[str, str | None]:
    """(ABAP type, guess note or None)."""
    typ, fmt = om.scalar_type(s)
    if fmt == "decimal":
        prec, scale = s.get("x-sap-precision"), s.get("x-sap-scale") or 0
        if isinstance(prec, int) and 0 < prec <= 31:
            return f"p LENGTH {min(16, math.ceil((prec + 1) / 2))} DECIMALS {scale}", None
        return "decfloat34", "decimal without precision"
    if fmt == "date":
        return "d", None
    if fmt == "date-time":
        return "timestampl", "ISO date-time into TIMESTAMPL; use string if your release does not convert it"
    if fmt == "time":
        return "t", "ISO time of day into T"
    if fmt == "odata-v2-date":
        return "string", "OData V2 /Date(ms)/ kept as string; convert yourself or try TIMESTAMP"
    if fmt == "odata-v2-time":
        return "string", "OData V2 duration PThhHmmMssS kept as string"
    if fmt == "uuid":
        return "sysuuid_c36", None
    if fmt in ("byte", "binary", "base64url"):
        return "xstring", None
    if typ == "string":
        n = s.get("maxLength")
        return (f"c LENGTH {n}", None) if isinstance(n, int) and 0 < n <= 255 else ("string", None)
    if typ == "integer":
        return ("int8", None) if fmt == "int64" else ("i", None)
    if typ == "number":
        return ("f", None) if fmt == "double" else ("decfloat34", None)
    if typ == "boolean":
        return "abap_bool", None
    return "string", f"no JSON type in the spec ({typ})"


def component(reg: Registry, json_name: str, taken: set[str]) -> str:
    base = snake(ident(json_name)) if reg.target == "cloud" else ident(json_name)
    name = shorten(base)
    n = 2
    while name.upper() in taken:
        name = shorten(f"{base[:24]}_{n}")
        n += 1
    taken.add(name.upper())
    if name != base:
        reg.shortened.append(f"{json_name} -> {name}")
    if reg.target == "cloud":
        if pascal(name) != json_name:
            reg.unmappable.append(f"{name} <> {json_name}")
    elif name.upper() != json_name:
        prior = reg.mappings.get(name.upper())
        if prior and prior != json_name:
            reg.conflicts.append(f"{name.upper()}: {prior} / {json_name}")
        else:
            reg.mappings[name.upper()] = json_name
    return name


def struct(reg: Registry, spec: dict, s: dict, type_name: str, nav_left: int,
           stack: tuple, ctx: str) -> str:
    """Emit TYPES BEGIN OF type_name ... END OF; returns type_name."""
    lines = [f"  BEGIN OF {type_name},"]
    taken: set[str] = set()
    width = max([len(p) for p in (s.get("properties") or {})] + [8])
    for pname, pschema in (s.get("properties") or {}).items():
        nav = om.is_nav(pname)
        if nav and nav_left <= 0:
            reg.cut.append(f"{ctx}.{pname}")
            continue
        comp = component(reg, pname, taken)
        typ, note = field_type(reg, spec, pschema, nav_left - 1 if nav else nav_left,
                               stack, f"{ctx}.{pname}", comp)
        line = f"    {comp.ljust(min(width, MAX_NAME))} TYPE {typ},"
        if note:
            line += f' " guess: {note}'
            reg.guesses.append(f"{ctx}.{pname}: {note}")
        lines.append(line)
    if len(lines) == 1:
        lines.append('    dummy TYPE c LENGTH 1, " the spec declares no properties')
    lines.append(f"  END OF {type_name}.")
    reg.defs.append(f"TYPES:\n" + "\n".join(lines))
    return type_name


def named_struct(reg: Registry, spec: dict, schema: object, nav_left: int, stack: tuple,
                 ctx: str, hint: str) -> str:
    s, ref = om.resolve(spec, schema)
    if ref and ref in reg.by_ref:
        return reg.by_ref[ref]
    type_name = reg.unique("ts_" + (type_base(ref) if ref else ident(hint).lower()))
    if ref:
        reg.by_ref[ref] = type_name
    return struct(reg, spec, s, type_name, nav_left, stack + ((ref,) if ref else ()), ctx)


def field_type(reg: Registry, spec: dict, schema: object, nav_left: int, stack: tuple,
               ctx: str, hint: str) -> tuple[str, str | None]:
    s, ref = om.resolve(spec, schema)
    if ref and ref in stack:
        reg.guesses.append(f"{ctx}: recursive reference to {ref} cut")
        return "string", f"recursive reference to {ref} cut"
    k = om.kind(s)
    if k == "scalar":
        return scalar_abap(s)
    if k == "array":
        items, iref = om.resolve(spec, s.get("items") or {})
        if om.kind(items) == "scalar":
            t, note = scalar_abap(items)
            return f"STANDARD TABLE OF {t} WITH EMPTY KEY", note
        if iref and iref in stack:
            return "string", f"recursive reference to {iref} cut"
        row = named_struct(reg, spec, s.get("items") or {}, nav_left, stack, ctx + "[]", hint)
        tt = reg.unique("tt_" + row[3:])
        reg.defs.append(f"TYPES {tt} TYPE STANDARD TABLE OF {row} WITH EMPTY KEY.")
        return tt, None
    return named_struct(reg, spec, schema, nav_left, stack, ctx, hint), None


def root_type(reg: Registry, spec: dict, schema: object, role: str, nav_left: int) -> str:
    """Define the request or response root as ts_<role> (or tt_<role>)."""
    s, ref = om.resolve(spec, schema)
    if om.kind(s) == "scalar":
        t, _ = scalar_abap(s)
        name = reg.unique(f"ty_{role}")
        reg.defs.append(f"TYPES {name} TYPE {t}.")
        return name
    if om.kind(s) == "object" and not ref:
        return struct(reg, spec, s, reg.unique(f"ts_{role}"), nav_left, (), role)
    t, _ = field_type(reg, spec, schema, nav_left, (), role, role)
    name = reg.unique(f"ts_{role}" if om.kind(s) == "object" else f"tt_{role}")
    reg.defs.append(f"TYPES {name} TYPE {t}.")
    return name


def grouped(items: list[str]) -> list[str]:
    """'ctx: note' rows -> 'note (n): first ctx, ...' so one note is one line."""
    by: dict[str, list[str]] = {}
    for it in items:
        ctx, _, note = it.partition(": ")
        by.setdefault(note, []).append(ctx)
    return [f"{note} ({len(c)}): " + ", ".join(c[:4]) + (" ..." if len(c) > 4 else "")
            for note, c in by.items()]


def mapping_code(reg: Registry) -> str:
    if reg.target == "cloud" or not reg.defs:
        return ""
    if not reg.mappings:
        return "\" no name mapping needed: every JSON name is the upper-case ABAP name"
    rows = [f"  ( abap = '{a}' json = '{j}' )" for a, j in sorted(reg.mappings.items())]
    return "DATA(gt_name_map) = VALUE /ui2/cl_json=>name_mappings(\n" + "\n".join(rows) + " )."


def usage(reg: Registry, req: str | None, resp: str | None) -> str:
    out = []
    if reg.target == "cloud":
        if req:
            out += [f"DATA ls_request TYPE {req}.",
                    "DATA(lv_body) = xco_cp_json=>data->from_abap( ls_request )->apply( VALUE #(",
                    "  ( xco_cp_json=>transformation->underscore_to_pascal_case ) ) )->to_string( ).",
                    '" initial fields are serialized too: fill what you send, or build the JSON from the minimal template']
        if resp:
            out += [f"DATA ls_response TYPE {resp}.",
                    "xco_cp_json=>data->from_string( lv_response )->apply( VALUE #(",
                    "  ( xco_cp_json=>transformation->pascal_case_to_underscore ) ) )->write_to( REF #( ls_response ) )."]
        return "\n".join(out)
    if req:
        out += [f"DATA ls_request TYPE {req}.",
                "DATA(lv_body) = /ui2/cl_json=>serialize( data          = ls_request",
                "                                         compress      = abap_true   \" leave out initial fields",
                "                                         name_mappings = gt_name_map )."]
    if resp:
        out += [f"DATA ls_response TYPE {resp}.",
                "/ui2/cl_json=>deserialize( EXPORTING json          = lv_response",
                "                                     name_mappings = gt_name_map",
                "                           CHANGING  data          = ls_response )."]
    return "\n".join(out)


def generate(spec: dict, op: dict, target: str = "classic",
             nav_request: int = 1, nav_response: int = 0) -> dict:
    """ABAP for one described operation (openapi_model.describe output)."""
    reg = Registry(target=target)
    req = resp = None
    if op.get("request_schema") is not None:
        req = root_type(reg, spec, op["request_schema"], "request", nav_request)
    if op.get("response_schema") is not None:
        resp = root_type(reg, spec, op["response_schema"], "response", nav_response)
    header = [f'" {op["method"]} {op["path"]}  (target: {target})',
              '" generated by abap-json-architect from the bundled OpenAPI spec; "guess:" marks an assumption']
    if req is None:
        header.append('" no request body: the request is the URL')
    if resp is None:
        header.append('" no response body')
    return {
        "types": "\n".join(header) + "\n\n" + "\n\n".join(reg.defs),
        "mapping": mapping_code(reg),
        "usage": usage(reg, req, resp),
        "request_type": req, "response_type": resp,
        "type_names": sorted(reg.names),
        "mappings": dict(sorted(reg.mappings.items())),
        "conflicts": reg.conflicts, "unmappable": reg.unmappable,
        "shortened": reg.shortened, "guesses": grouped(reg.guesses), "cut_navigation": reg.cut,
    }
