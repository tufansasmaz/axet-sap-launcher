"""OpenAPI 3 -> operations, example JSON (full / required-only), field list, URL.

Pure functions over a spec dict; no I/O. The ABAP half is abap_types.py.

Approach (full example with spec example/default/enum first, required-only minimal,
field metadata, URL with path/query parameters) ported from Dogukan Durak's
sap-api-distill template_build.py, rewritten for the kit: navigation depth, OData
V2/V4 date and decimal handling, cycle cut, 204.
"""
from __future__ import annotations

import re
from typing import Any

METHODS = ("get", "post", "put", "patch", "delete")
MAX_DEPTH = 12
V2_DATE = re.compile(r"^/Date\(")
SCALAR_KEYS = ("type", "format", "maxLength", "x-sap-precision", "x-sap-scale", "example", "anyOf", "oneOf")


def is_nav(name: str) -> bool:
    """SAP naming: OData V2 navigation properties are to_X, V4 ones _X."""
    return name.startswith("to_") or (name.startswith("_") and not name.startswith("__"))


def ref_name(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


def lookup(spec: dict, ref: str) -> dict:
    if not ref.startswith("#/"):
        return {}
    node: Any = spec
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        node = node.get(part) if isinstance(node, dict) else None
        if node is None:
            return {}
    return node if isinstance(node, dict) else {}


def resolve(spec: dict, schema: Any) -> tuple[dict, str | None]:
    """Follow $ref and single-$ref allOf. Returns (schema, ref name or None)."""
    name = None
    s = schema if isinstance(schema, dict) else {}
    for _ in range(MAX_DEPTH):
        if "$ref" in s:
            name = ref_name(s["$ref"])
            s = lookup(spec, s["$ref"])
            continue
        all_of = s.get("allOf")
        if isinstance(all_of, list) and all_of:
            if len(all_of) == 1:
                extra = {k: v for k, v in s.items() if k != "allOf"}
                inner, inner_name = resolve(spec, all_of[0])
                name = inner_name or name
                s = {**inner, **{k: v for k, v in extra.items() if k not in inner}}
                continue
            merged: dict = {"type": "object", "properties": {}, "required": []}
            for part in all_of:
                p, _ = resolve(spec, part)
                merged["properties"].update(p.get("properties") or {})
                merged["required"] += list(p.get("required") or [])
            s = merged
        break
    return s, name


def kind(s: dict) -> str:
    """object | array | scalar."""
    if s.get("type") == "array" or "items" in s:
        return "array"
    if s.get("type") == "object" or "properties" in s:
        return "object"
    return "scalar"


def scalar_type(s: dict) -> tuple[str, str | None]:
    """(json type, format) of a scalar, through anyOf/oneOf."""
    fmt = s.get("format")
    if fmt == "decimal" or "x-sap-precision" in s:
        return "decimal", "decimal"
    typ = s.get("type")
    if not typ:
        for alt in (s.get("anyOf") or s.get("oneOf") or []):
            if isinstance(alt, dict) and alt.get("type"):
                typ = alt["type"]
                fmt = fmt or alt.get("format")
                break
    if typ == "string" and not fmt and V2_DATE.match(str(s.get("example") or "")):
        return "string", "odata-v2-date"
    if typ == "string" and not fmt and str(s.get("example") or "").startswith("PT"):
        return "string", "odata-v2-time"
    return str(typ or "unknown"), fmt


def scalar_example(s: dict) -> Any:
    if "example" in s:
        return s["example"]
    if "default" in s:
        return s["default"]
    if s.get("enum"):
        return s["enum"][0]
    typ, fmt = scalar_type(s)
    if fmt == "decimal":
        return "0"
    if typ == "integer":
        return 0
    if typ == "number":
        return 0.0
    if typ == "boolean":
        return False
    return {"date": "2026-01-01", "date-time": "2026-01-01T00:00:00Z", "time": "12:00:00",
            "uuid": "00000000-0000-0000-0000-000000000000"}.get(fmt or "", "string")


def example(spec: dict, schema: Any, nav_left: int, minimal: bool,
            stack: tuple = (), depth: int = 0) -> Any:
    s, name = resolve(spec, schema)
    if name and name in stack or depth > MAX_DEPTH:
        return {}
    stack = stack + ((name,) if name else ())
    k = kind(s)
    if k == "array":
        item = example(spec, s.get("items") or {}, nav_left, minimal, stack, depth + 1)
        return [item]
    if k == "scalar":
        return scalar_example(s)
    props = s.get("properties") or {}
    required = set(s.get("required") or [])
    out = {}
    for pname, pschema in props.items():
        if minimal and pname not in required:
            continue
        nav = is_nav(pname)
        if nav and nav_left <= 0 and pname not in required:
            continue
        out[pname] = example(spec, pschema, nav_left - 1 if nav else nav_left, minimal, stack, depth + 1)
    return out


def fields(spec: dict, schema: Any, nav_left: int, prefix: str = "",
           stack: tuple = (), depth: int = 0) -> list[dict]:
    s, name = resolve(spec, schema)
    if name and name in stack or depth > MAX_DEPTH:
        return []
    stack = stack + ((name,) if name else ())
    if kind(s) == "array":
        return fields(spec, s.get("items") or {}, nav_left, prefix + "[]", stack, depth + 1)
    out: list[dict] = []
    required = set(s.get("required") or [])
    for pname, pschema in (s.get("properties") or {}).items():
        p, _ = resolve(spec, pschema)
        path = f"{prefix}.{pname}" if prefix else pname
        k = kind(p)
        typ, fmt = (k, None) if k != "scalar" else scalar_type(p)
        nav = is_nav(pname)
        out.append({
            "path": path, "name": pname, "type": typ, "format": fmt,
            "required": pname in required, "nav": nav,
            "max_length": p.get("maxLength"),
            "precision": p.get("x-sap-precision"), "scale": p.get("x-sap-scale"),
            "nullable": bool(p.get("nullable")),
            "label": str(p.get("title") or "")[:80],
            "description": str(p.get("description") or "")[:200],
            "_scalar": {key: p[key] for key in SCALAR_KEYS if key in p} if k == "scalar" else None,
        })
        if k != "scalar" and (not nav or nav_left > 0):
            out += fields(spec, pschema, nav_left - 1 if nav else nav_left, path, stack, depth + 1)
    return out


def body_schema(content: Any) -> Any:
    if not isinstance(content, dict) or not content:
        return None
    for media in ("application/json", "application/*+json"):
        if media in content:
            return (content[media] or {}).get("schema")
    first = next(iter(content.values()))
    return first.get("schema") if isinstance(first, dict) else None


def response_of(spec: dict, op: dict) -> tuple[str | None, Any]:
    """(status code, schema); schema None means no body."""
    responses = op.get("responses") or {}
    for code in ("200", "201", "202", "204", "2XX", "default"):
        if code not in responses:
            continue
        r, _ = resolve(spec, responses[code])
        return code, body_schema(r.get("content"))
    return None, None


def parameters(spec: dict, item: dict, op: dict) -> list[dict]:
    out, seen = [], set()
    for raw in list(op.get("parameters") or []) + list(item.get("parameters") or []):
        prm, _ = resolve(spec, raw)
        key = (prm.get("name"), prm.get("in"))
        if not prm.get("name") or key in seen or prm.get("in") not in ("path", "query", "header"):
            continue
        seen.add(key)
        sch, _ = resolve(spec, prm.get("schema") or {})
        enum = sch.get("enum") or (sch.get("items") or {}).get("enum") or []
        out.append({
            "name": prm["name"], "in": prm["in"], "required": bool(prm.get("required")),
            "type": sch.get("type"), "max_length": sch.get("maxLength"),
            "enum_count": len(enum), "example": prm.get("example", sch.get("example")),
            "description": re.sub(r"\(https?://[^)]*\)", "", str(prm.get("description") or ""))[:160],
        })
    return out


def param_value(p: dict) -> str:
    if p.get("example") not in (None, ""):
        return str(p["example"])
    if p.get("type") in ("integer", "number"):
        return "1"
    if p.get("type") == "boolean":
        return "true"
    return "<" + p["name"] + ">"


def operations(spec: dict) -> list[dict]:
    ops = []
    for path, item in (spec.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for m in METHODS:
            if m in item:
                op = item[m] or {}
                ops.append({"no": len(ops) + 1, "method": m.upper(), "path": path,
                            "summary": str(op.get("summary") or op.get("description") or "")[:120]})
    return ops


def base_path(spec: dict) -> str:
    for srv in spec.get("servers") or []:
        url = str(srv.get("url") or "")
        if "{host}" in url or "sandbox" not in url:
            return re.sub(r"^https?://[^/]+", "", url)
    return ""


def describe(spec: dict, method: str, path: str, nav_request: int = 1, nav_response: int = 0) -> dict:
    """Everything one operation needs: URL, parameters, examples, fields."""
    item = (spec.get("paths") or {})[path]
    op = item[method.lower()] or {}
    params = parameters(spec, item, op)
    url = path
    for p in params:
        if p["in"] == "path":
            url = url.replace("{" + p["name"] + "}", param_value(p))
    query = [f"{p['name']}={param_value(p)}" for p in params if p["in"] == "query" and p["required"]]
    if query:
        url += "?" + "&".join(query)
    req_schema = body_schema((resolve(spec, op.get("requestBody") or {})[0]).get("content"))
    code, resp_schema = response_of(spec, op)
    res: dict = {
        "method": method.upper(), "path": path,
        "summary": str(op.get("summary") or ""), "description": str(op.get("description") or "")[:600],
        "url": f"{method.upper()} {base_path(spec)}{url}", "parameters": params,
        "request_schema": req_schema, "response_schema": resp_schema, "response_code": code,
    }
    if req_schema is None:
        res["request"] = res["request_minimal"] = None
        res["request_note"] = "no request body; the request is the URL and its parameters"
        res["request_fields"] = []
    else:
        res["request"] = example(spec, req_schema, nav_request, minimal=False)
        res["request_minimal"] = example(spec, req_schema, 0, minimal=True)
        req = sorted((resolve(spec, req_schema)[0].get("required") or []))
        res["request_note"] = (("required in the spec: " + ", ".join(req) if req else
                                "the spec declares no required field") +
                               ". The spec's list is not the business minimum: SAP often marks a key "
                               "the system assigns, and customising decides what else a create needs.")
        res["request_fields"] = fields(spec, req_schema, nav_request)
    if resp_schema is None:
        res["response"] = None
        res["response_note"] = "no response body" + (f" ({code})" if code else "")
        res["response_fields"] = []
    else:
        res["response"] = example(spec, resp_schema, nav_response, minimal=False)
        res["response_note"] = f"{code}; navigation properties only with $expand"
        res["response_fields"] = fields(spec, resp_schema, nav_response)
    return res
