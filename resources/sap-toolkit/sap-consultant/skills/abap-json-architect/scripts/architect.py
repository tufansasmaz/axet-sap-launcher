#!/usr/bin/env python3
"""abap-json-architect: S/4HANA API -> request/response JSON, field list, ABAP types.

    py architect.py list [words...] [--kind odata-v4] [--limit 30]
    py architect.py ops API_SALES_ORDER_SRV
    py architect.py show API_SALES_ORDER_SRV --op 2 [--part minimal,abap] [--target cloud]
    py architect.py show API_SALES_ORDER_SRV POST /A_SalesOrder
    py architect.py show --spec-file C:\\Downloads\\API_X.json --op 1 --out C:\\work\\api_x
    py architect.py serve            # the same in a small local page, opened in your browser

Everything the page shows, this command line shows too. No SAP system, no network.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abap_types  # noqa: E402
import openapi_model as om  # noqa: E402
import spec_store  # noqa: E402

PARTS = ("url", "request", "minimal", "response", "fields", "abap")
FIELD_COLS = ("path", "type", "format", "required", "nav", "max_length", "precision", "scale", "abap", "label")


def get_spec(api: str | None, spec_file: str | None) -> tuple[str, dict]:
    if spec_file:
        spec = spec_store.load_file(spec_file)
        return Path(spec_file).stem, spec
    if not api:
        raise spec_store.SpecError("name an API (for example API_SALES_ORDER_SRV) or pass --spec-file")
    return api.upper(), spec_store.load(api)


def pick_op(spec: dict, op_no: int | None, method: str | None, path: str | None) -> dict:
    ops = om.operations(spec)
    if not ops:
        kind = "SOAP service" if spec.get("x-sap-ws-operations") else "spec"
        raise spec_store.SpecError(f"this {kind} has no REST/OData operations; the skill covers REST and OData")
    if op_no is not None:
        if not 1 <= op_no <= len(ops):
            raise spec_store.SpecError(f"--op {op_no}: the API has operations 1..{len(ops)} (see `ops`)")
        return ops[op_no - 1]
    if not (method and path):
        raise spec_store.SpecError("pick an operation: --op <no> (see `ops`) or METHOD PATH")
    m = method.upper()
    want = path.replace("\\", "/")
    for op in ops:  # exact, then without the leading slash, then a shell-mangled prefix
        if op["method"] == m and op["path"] == want:
            return op
    for op in ops:
        if op["method"] == m and (op["path"].lstrip("/").lower() == want.lstrip("/").lower()
                                  or want.lower().endswith(op["path"].lower())):
            return op
    raise spec_store.SpecError(f"{m} {path} is not an operation of this API (see `ops`)")


def field_rows(fields: list[dict]) -> list[dict]:
    rows = []
    for f in fields:
        abap = ""
        if f.get("_scalar") is not None:
            abap, note = abap_types.scalar_abap(f["_scalar"])
            abap += "  (guess)" if note else ""
        rows.append({**{k: v for k, v in f.items() if k != "_scalar"}, "abap": abap})
    return rows


def build(spec: dict, op: dict, target: str = "classic", nav_request: int = 1, nav_response: int = 0) -> dict:
    """One operation, everything: what the CLI prints and what the page shows."""
    d = om.describe(spec, op["method"], op["path"], nav_request, nav_response)
    abap = abap_types.generate(spec, d, target, nav_request, nav_response)
    out = {k: v for k, v in d.items() if not k.endswith("_schema")}
    out["request_fields"] = field_rows(d["request_fields"])
    out["response_fields"] = field_rows(d["response_fields"])
    out["abap"] = abap
    return out


def dump(obj: object) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=True)


def text_fields(rows: list[dict]) -> str:
    if not rows:
        return "  (none)"
    lines = []
    for r in rows:
        req = "REQ" if r["required"] else "   "
        nav = " nav" if r["nav"] else ""
        size = f" len {r['max_length']}" if r["max_length"] else ""
        size += f" p{r['precision']},{r['scale'] or 0}" if r["precision"] else ""
        lines.append(f"  {req} {r['path']:<45} {r['type']:<8}{(r['format'] or ''):<14}{size}{nav}"
                     f"  -> {r['abap'] or '-'}")
    return "\n".join(lines)


def print_show(api: str, res: dict, parts: tuple) -> None:
    p = sys.stdout.write
    p(f"{api}  {res['method']} {res['path']}\n{res['summary']}\n\n")
    if "url" in parts:
        p(f"== URL ==\n{res['url']}\n")
        for prm in res["parameters"]:
            if prm["in"] == "path" or prm["required"] or prm["name"] in ("$filter", "$select", "$expand", "$top"):
                enum = f" ({prm['enum_count']} values)" if prm["enum_count"] else ""
                p(f"  {prm['in']:<6} {prm['name']:<20} {'required' if prm['required'] else 'optional'}{enum}\n")
        p("\n")
    if "request" in parts:
        p("== REQUEST (all fields) ==\n" + (dump(res["request"]) if res["request"] is not None
                                            else res["request_note"]) + "\n\n")
    if "minimal" in parts:
        body = dump(res["request_minimal"]) if res["request_minimal"] is not None else res["request_note"]
        p("== REQUEST (required only) ==\n" + body + "\n")
        if res["request_minimal"] is not None:
            p(f"  note: {res['request_note']}\n")
        p("\n")
    if "response" in parts:
        p(f"== RESPONSE ({res['response_note']}) ==\n"
          + (dump(res["response"]) if res["response"] is not None else "no response body") + "\n\n")
    if "fields" in parts:
        p("== REQUEST FIELDS ==\n" + text_fields(res["request_fields"]) + "\n\n")
        p("== RESPONSE FIELDS ==\n" + text_fields(res["response_fields"]) + "\n\n")
    if "abap" in parts:
        a = res["abap"]
        p("== ABAP TYPES ==\n" + a["types"] + "\n\n")
        if a["mapping"]:
            p("== NAME MAPPINGS (/ui2/cl_json) ==\n" + a["mapping"] + "\n\n")
        p("== USAGE ==\n" + a["usage"] + "\n\n")
        for line in a["guesses"]:
            p(f"guess: {line}\n")
        for key, label in (("shortened", "names shortened to 30"),
                           ("unmappable", "xco cannot map (rename by hand)"),
                           ("conflicts", "name mapping conflicts"),
                           ("cut_navigation", "navigation left out (raise --expand-*)")):
            if a[key]:
                p(f"{label} ({len(a[key])}): " + "; ".join(a[key][:12])
                  + (" ..." if len(a[key]) > 12 else "") + "\n")


def write_out(out_dir: Path, res: dict) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []

    def put(name: str, text: str) -> None:
        (out_dir / name).write_text(text, encoding="utf-8", newline="\n")
        written.append(name)

    if res["request"] is not None:
        put("request.json", dump(res["request"]) + "\n")
        put("request_minimal.json", dump(res["request_minimal"]) + "\n")
    if res["response"] is not None:
        put("response.json", dump(res["response"]) + "\n")
    a = res["abap"]
    put("types.abap", a["types"] + "\n\n" + (a["mapping"] + "\n\n" if a["mapping"] else "") + a["usage"] + "\n")
    for kind in ("request", "response"):
        rows = res[f"{kind}_fields"]
        if rows:
            with (out_dir / f"{kind}_fields.csv").open("w", newline="", encoding="utf-8-sig") as fh:
                w = csv.DictWriter(fh, fieldnames=FIELD_COLS, extrasaction="ignore", delimiter=";")
                w.writeheader()
                w.writerows(rows)
            written.append(f"{kind}_fields.csv")
    return written


def cmd_list(a: argparse.Namespace) -> int:
    kinds = tuple(k.strip() for k in (a.kind or "").split(",") if k.strip())
    rows = spec_store.search(" ".join(a.words), a.limit, kinds)
    if a.json:
        print(dump(rows))
        return 0
    m = spec_store.meta()
    print(f"bundled: {m.get('count', '?')} S/4HANA APIs, fetched {m.get('fetched', '?')}; {len(rows)} shown")
    for r in rows:
        print(f"  {r['name']:<42} {r['kind']:<9} {r['n_ops']:>4} ops  {r['title']}")
    if not rows:
        print("  nothing matches; a spec that is not bundled can be passed with --spec-file (see SKILL.md)")
    return 0


def cmd_ops(a: argparse.Namespace) -> int:
    api, spec = get_spec(a.api, a.spec_file)
    ops = om.operations(spec)
    if a.json:
        print(dump({"api": api, "title": (spec.get("info") or {}).get("title"), "operations": ops}))
        return 0
    print(f"{api}: {(spec.get('info') or {}).get('title', '')}  ({len(ops)} operations)")
    if not ops:
        print("  no REST/OData operations (a SOAP service); the skill covers REST and OData")
    for op in ops:
        print(f"  {op['no']:>3}  {op['method']:<6} {op['path']}   {op['summary'][:70]}")
    return 0


def cmd_show(a: argparse.Namespace) -> int:
    api, spec = get_spec(a.api if not a.spec_file else None, a.spec_file)
    method, path = a.method, a.path
    if a.spec_file and a.api and not path:  # `show --spec-file f POST /X` parses POST as api
        method, path = a.api, a.method
    op = pick_op(spec, a.op, method, path)
    res = build(spec, op, a.target, a.expand_request, a.expand_response)
    parts = tuple(x.strip() for x in a.part.split(",")) if a.part else PARTS
    bad = [x for x in parts if x not in PARTS]
    if bad:
        raise spec_store.SpecError(f"--part {','.join(bad)}: choose from {','.join(PARTS)}")
    if a.out:
        files = write_out(Path(a.out), res)
        print(f"written to {a.out}: {', '.join(files)}")
    if a.json:
        print(dump({"api": api, **res}))
    elif not a.out or a.part:
        print_show(api, res, parts)
    return 0


def cmd_serve(a: argparse.Namespace) -> int:
    import architect_server
    return architect_server.start(a.port, a.foreground, a.idle_minutes, a.no_browser)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list", help="search the bundled APIs")
    s.add_argument("words", nargs="*")
    s.add_argument("--kind", help="odata-v2, odata-v4, rest, soap (comma separated)")
    s.add_argument("--limit", type=int, default=40)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_list)
    s = sub.add_parser("ops", help="the operations (method + path) of one API")
    s.add_argument("api", nargs="?")
    s.add_argument("--spec-file")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_ops)
    s = sub.add_parser("show", help="request/response JSON, fields and ABAP types of one operation")
    s.add_argument("api", nargs="?")
    s.add_argument("method", nargs="?")
    s.add_argument("path", nargs="?")
    s.add_argument("--op", type=int, help="operation number from `ops`")
    s.add_argument("--spec-file", help="a spec you downloaded with your own api.sap.com account")
    s.add_argument("--part", help="comma separated: " + ",".join(PARTS))
    s.add_argument("--target", choices=("classic", "cloud"), default="classic",
                   help="classic = /ui2/cl_json (default), cloud = xco_cp_json")
    s.add_argument("--expand-request", type=int, default=1, help="navigation levels in the request (deep insert)")
    s.add_argument("--expand-response", type=int, default=0, help="navigation levels in the response ($expand)")
    s.add_argument("--out", help="also write request/response JSON, fields CSV and types.abap here")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("serve", help="open the local page in your browser")
    s.add_argument("--port", type=int, default=8765, help="tried first; another free one if taken")
    s.add_argument("--foreground", action="store_true", help="run in this window (Ctrl+C stops it)")
    s.add_argument("--idle-minutes", type=int, default=60)
    s.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_serve)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except spec_store.SpecError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
