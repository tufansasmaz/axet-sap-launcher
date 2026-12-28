#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adobe_tool.py - what the engine's `adt_generate_adobe` runs.

Until 2026-11-20 adobe-gen's SKILL.md told the agent to run generate_adobe.py,
xdp_lint.py, render_form.py and screen-gen's bootstrap_fm.py itself. Three of them
open their own SAP session, and a role agent may reach SAP only through
`adt_call.py`, so under an agent an Adobe form could not be built without breaking
the rule. This module is the whole surface as JSON-friendly arguments, on the
engine's one session:

  * every generator mode (generate_adobe.MODES), ZND_FM_ADOBE_CTX via `fm_name`;
  * `layout_file` instead of hand-made base64, linted (xdp_lint) and given a fresh
    root uuid before SET_LAYOUT; `layout_out` writes what GET_LAYOUT read;
  * CHECK / INSTALL of the three bundled FMs (the old "update with bootstrap_fm.py");
  * RENDER: test values in, the PDF out to `pdf_out`, judged (render_form +
    render_pdf_check), identity checked against `layout_file`.

Everything is validated BEFORE anything is sent; no SAP session is opened here and
nothing is printed.

The lint REFUSES on an ERROR (and on an XDP it cannot read) unless `lint` is false;
warnings travel in the answer. Refusing is the safer side: the one ERROR rule is a
script ADS renders without complaint and never runs, so an upload with it is a form
that looks fine and is wrong, and nothing after the upload reports it. A warning is
a suspicion the render decides, so it does not block.
"""
from __future__ import annotations

import base64
import binascii
import re
from pathlib import Path

import generate_adobe as ga

HERE = Path(__file__).resolve().parent
BOOTSTRAP_DIR = HERE.parent / "bootstrap"

# The generator FM's own modes, plus three this module answers itself.
FM_MODES = tuple(ga.MODES)
MODES = FM_MODES + ("RENDER", "CHECK", "INSTALL")
# RENDER runs the form through ADS with test values: nothing is stored. Like every
# read here it installs a missing FM only on a connection that may write.
READ_MODES = frozenset(ga.READ_ONLY_MODES) | {"RENDER", "CHECK"}
WRITING_MODES = frozenset(MODES) - READ_MODES

GENERATORS = (
    ("ZND_FM_ADOBE_GEN", ga.BUNDLED_FMS["ZND_FM_ADOBE_GEN"], "ZND_FG_AUTO_GEN"),
    ("ZND_FM_ADOBE_CTX", ga.BUNDLED_FMS["ZND_FM_ADOBE_CTX"], "ZND_FG_AUTO_GEN"),
    # its own group: one broken module in the generators' group stops every generator
    ("ZND_FM_FORM_PDF", "Adobe form test render to PDF (RFC)", "ZND_FG_FORM_TOOLS"),
)

SCRATCH = (".axet-code", "tmp")      # the one dot-folder a file may sit in
MAX_XDP_BYTES = 16_000_000
LAYOUT_IN = (".xdp", ".xml")

_OBJ = re.compile(r"^[A-Z0-9_/]{1,30}$")
_FM = re.compile(r"^[A-Z][A-Z0-9_]{0,29}$")
_PARAM = re.compile(r"^[A-Z][A-Z0-9_]{0,29}$")
_TYPE = re.compile(r"^[A-Z0-9_/]{1,30}$")
_DEVCLASS = re.compile(r"^\$?[A-Z0-9_/]{1,30}$")
_TRKORR = re.compile(r"^[A-Z0-9]{3}[A-Z][0-9]{6}$")
_LANG = re.compile(r"^[A-Z]{1,2}$")


class BadArguments(ValueError):
    """An argument the call cannot be made with. Raised before anything is sent."""


def _refuse(error: str, message: str, **extra) -> dict:
    return {"ok": False, "error": error, "message": message, **extra}


def _up(value) -> str:
    return str(value or "").strip().upper()


# ---------------------------------------------------------------------------
# Files: the same rule adt_call.py's --out has
# ---------------------------------------------------------------------------

def project_path(raw: str, project_dir, label: str, suffixes: tuple, must_exist: bool) -> Path:
    """A file inside the project folder, never a dot-file, no dot-folder but .axet-code/tmp/.

    A file read here goes to SAP or into the answer; a file written here could replace
    .conn_adt or aXet's state. Hence one rule for both directions, and a suffix list:
    an .xdp in, an .xdp or .pdf out, nothing else.
    """
    if not project_dir:
        raise BadArguments(f"{label} needs a project folder, and this server has none")
    base = Path(project_dir).resolve()
    text = str(raw).strip()
    given = Path(text)
    if ".." in Path(text.replace("\\", "/")).parts:
        raise BadArguments(f"{label} may not contain '..'")
    target = (given if given.is_absolute() else base / given).resolve()
    if base != target and base not in target.parents:
        raise BadArguments(f"{label} must be inside the project folder")
    parts = list(target.relative_to(base).parts)
    rest = parts[2:] if tuple(parts[:2]) == SCRATCH else parts
    if not rest or any(p.startswith(".") for p in rest):
        raise BadArguments(f"{label} may not be a dot-file or sit in a dot-folder "
                           "(the one exception is .axet-code/tmp/)")
    if target.suffix.lower() not in suffixes:
        raise BadArguments(f"{label} must end in {' or '.join(suffixes)}")
    if must_exist:
        if not target.is_file():
            raise BadArguments(f"{label} not found: {'/'.join(parts)}")
        if target.stat().st_size > MAX_XDP_BYTES:
            raise BadArguments(f"{label} is larger than {MAX_XDP_BYTES} bytes")
    return target


def _relative(path: Path, project_dir) -> str:
    try:
        return path.relative_to(Path(project_dir).resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# ---------------------------------------------------------------------------
# The layout: lint, fresh identity, base64
# ---------------------------------------------------------------------------

def lint_layout(raw: bytes, locale: str | None = None) -> dict:
    """xdp_lint's rules over the bytes: {errors, warnings, notes, findings, readable}."""
    import xml.parsers.expat
    import xdp_lint
    try:
        findings = xdp_lint.lint(xdp_lint.parse(raw), locale or None)
    except (xml.parsers.expat.ExpatError, ValueError) as exc:
        return {"readable": False, "errors": 1, "warnings": 0, "notes": 0,
                "findings": [f"NOT CHECKED: {exc}"]}
    count = {lv: sum(1 for f in findings if f[0] == lv) for lv in ("ERROR", "WARN", "INFO")}
    return {"readable": True, "errors": count["ERROR"], "warnings": count["WARN"],
            "notes": count["INFO"],
            "findings": [f"{lv} {rule} line {line}: {msg}" for lv, rule, line, msg in findings
                         if lv != "INFO"]}


def prepare_layout(raw: bytes, lint: bool, locale: str | None) -> tuple[str, dict]:
    """(base64, facts) of an XDP about to be uploaded. Raises BadArguments on a lint ERROR."""
    facts: dict = {}
    if lint:
        report = lint_layout(raw, locale)
        facts["lint"] = report
        if report["errors"]:
            raise BadArguments(
                ("the layout is not readable XML or has no XFA template" if not report["readable"]
                 else f"the layout has {report['errors']} lint error(s)")
                + ": " + "; ".join(report["findings"][:5])
                + ". Fix the XDP and upload again; `lint: false` uploads it anyway.")
    else:
        facts["lint"] = "skipped (lint: false)"
    fresh, changed = ga.refresh_xdp_identity(raw)
    facts["identity_refreshed"] = changed
    facts["layout_bytes"] = len(fresh)
    return base64.b64encode(fresh).decode("ascii"), facts


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------

def _param(a: dict, slot: int) -> tuple[str | None, str | None]:
    name, typ = _up(a.get(f"param{slot}_name")), _up(a.get(f"param{slot}_type"))
    if name and not _PARAM.match(name):
        raise BadArguments(f"param{slot}_name '{name}' is not a parameter name")
    if typ and not _TYPE.match(typ):
        raise BadArguments(f"param{slot}_type '{typ}' is not a DDIC type name")
    return name or None, typ or None


def normalise(project_dir=None, **a) -> dict:
    """Validate every argument and return the call as it will be made. Sends nothing."""
    mode = _up(a.get("mode")) or "WRITE"
    if mode not in MODES:
        raise BadArguments(f"unknown mode '{mode}' ({' | '.join(MODES)})")
    out: dict = {"mode": mode, "recreate": bool(a.get("recreate"))}
    transport = _up(a.get("transport"))
    if transport and not _TRKORR.match(transport):
        raise BadArguments(f"'{transport}' is not a transport request number")
    out["transport"] = transport or None
    language = _up(a.get("language"))
    if language and not _LANG.match(language):
        raise BadArguments("language is a logon language (TR, EN)")
    out["language"] = language or None

    has_file = bool(str(a.get("layout_file") or "").strip())
    has_b64 = bool(str(a.get("layout_base64") or "").strip())
    has_out = bool(str(a.get("layout_out") or "").strip())
    has_pdf = bool(str(a.get("pdf_out") or "").strip())
    if mode in ("CHECK", "INSTALL"):
        if has_file or has_b64 or has_out or has_pdf:
            raise BadArguments(f"mode {mode} takes no layout or output file")
        return out

    interface, form = _up(a.get("interface")), _up(a.get("form"))
    for label, name in (("interface", interface), ("form", form)):
        if name and not _OBJ.match(name):
            raise BadArguments(f"{label} '{name}' is not an object name (up to 30 characters)")
    if not interface and not form:
        raise BadArguments("at least one of interface / form is required")
    out.update(interface=interface, form=form)
    out["p1"], out["p2"] = _param(a, 1), _param(a, 2)

    if mode == "RENDER":
        return _normalise_render(project_dir, a, out, has_b64, has_out)

    fm = _up(a.get("fm_name"))
    if fm and not _FM.match(fm):
        raise BadArguments(f"fm_name '{fm}' is not a function module name")
    devclass = _up(a.get("devclass")) or "$TMP"
    if not _DEVCLASS.match(devclass):
        raise BadArguments(f"devclass '{devclass}' is not a package name")
    layout_type = _up(a.get("layout_type"))
    if layout_type and layout_type not in ("S", "Z", "A"):
        raise BadArguments("layout_type is S (Standard), Z (ZCI) or A (xACF)")
    out.update(fm_name=fm or None, devclass=devclass, layout_type=layout_type or None,
               template=_up(a.get("template")) or None,
               if_text=str(a.get("if_text") or "") or None,
               form_text=str(a.get("form_text") or "") or None)
    if has_pdf or a.get("values") or a.get("values2"):
        raise BadArguments("values, values2 and pdf_out belong to mode RENDER")

    if mode == "SET_LAYOUT":
        if not form:
            raise BadArguments("SET_LAYOUT needs `form`")
        if has_file == has_b64:
            raise BadArguments("SET_LAYOUT needs `layout_file` (an .xdp in the project) "
                               "or `layout_base64`, exactly one")
        if has_out:
            raise BadArguments("layout_out belongs to GET_LAYOUT")
        if has_file:
            path = project_path(a["layout_file"], project_dir, "layout_file", LAYOUT_IN, True)
            raw = path.read_bytes()
            out["layout_source"] = _relative(path, project_dir)
        else:
            try:
                raw = base64.b64decode(str(a["layout_base64"]).strip(), validate=True)
            except (binascii.Error, ValueError) as exc:
                raise BadArguments(f"layout_base64 does not decode ({exc})") from None
        out["layout_base64"], out["layout_facts"] = prepare_layout(
            raw, a.get("lint", True) is not False, str(a.get("locale") or "").strip() or None)
        return out

    if has_file or has_b64:
        raise BadArguments(f"mode {mode} takes no layout; layout_file goes with SET_LAYOUT "
                           "and RENDER")
    if has_out:
        if mode != "GET_LAYOUT":
            raise BadArguments("layout_out belongs to GET_LAYOUT")
        out["layout_out"] = project_path(a["layout_out"], project_dir, "layout_out",
                                         (".xdp",), False)
    return out


def _normalise_render(project_dir, a: dict, out: dict, has_b64: bool, has_out: bool) -> dict:
    form = out["form"]
    if not form:
        raise BadArguments("RENDER needs `form`")
    if not form.startswith(("Z", "Y")):
        raise BadArguments(f"only Z/Y forms are rendered: {form}")
    if not all(out["p1"]):
        raise BadArguments("RENDER needs param1_name and param1_type (the form's first parameter)")
    if bool(out["p2"][0]) != bool(out["p2"][1]):
        raise BadArguments("param2_name and param2_type go together")
    if has_b64 or has_out:
        raise BadArguments("RENDER takes `layout_file` (the uploaded .xdp, for the identity check), "
                           "not layout_base64 or layout_out")
    if not str(a.get("pdf_out") or "").strip():
        raise BadArguments("RENDER needs `pdf_out`, a .pdf path inside the project "
                           "(the PDF is there to be looked at)")
    out["pdf_out"] = project_path(a["pdf_out"], project_dir, "pdf_out", (".pdf",), False)
    xdp = str(a.get("layout_file") or "").strip()
    out["xdp"] = project_path(xdp, project_dir, "layout_file", LAYOUT_IN, True) if xdp else None
    for key in ("values", "values2"):
        val = a.get(key) or ""
        if not isinstance(val, str):
            raise BadArguments(f"{key} is one string: \"FIELD=value|FIELD=value\" "
                               "(table rows separated by '#')")
        out[key] = val
    country = _up(a.get("country")) or "TR"
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise BadArguments("country is two letters (TR)")
    out["country"] = country
    try:
        out["min_bytes"] = int(a.get("min_bytes") or 0)
    except (TypeError, ValueError):
        raise BadArguments("min_bytes is a number") from None
    return out


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def render(adt, a: dict, writable: bool, project_dir=None) -> dict:
    """Run the form through ADS with test values, write the PDF, judge it."""
    import render_form as rf
    import render_pdf_check as rpc

    p1, p2 = a["p1"], (a["p2"][0] or "", a["p2"][1] or "")
    params = rf.build_params(a["form"], p1, a["values"], p2, a["values2"], a["country"])
    out: dict = {}
    resp = rf.call(adt, params, a["language"])
    fault = ga._fault_message(resp.text or "")
    if fault and any(k in fault.lower() for k in ("not found", "not exist", "unknown function")):
        if not writable:
            return _refuse("fm_not_found",
                           f"{rf.FM_NAME} is not installed on this system, and a read-only "
                           "connection does not install it. On a DEV connection the first "
                           "RENDER (or mode INSTALL) installs it into $TMP.")
        ok, msg = rf.install(adt)
        if not ok:
            return _refuse("fm_not_found", f"{rf.FM_NAME} is missing and the install failed: {msg}")
        out["installed"] = msg
        resp = rf.call(adt, params, a["language"])
        fault = ga._fault_message(resp.text or "")
    if resp.status_code >= 400 or fault:
        return {**out, **_refuse("soap_fault", f"SOAP-RFC (HTTP {resp.status_code}): "
                                               f"{fault or (resp.text or '')[:400]}")}
    text = resp.text or ""
    out.update(ev_rc=ga._tag(text, "EV_RC"), ev_message=ga._tag(text, "EV_MESSAGE"))
    b64 = (ga._tag(text, "EV_PDF_B64") or "").replace("\n", "").replace("\r", "")
    if not b64:
        return {**out, **_refuse("no_pdf", "No PDF came back. Read ev_message: an inactive form, "
                                           "a parameter name the interface does not have, or a "
                                           "type that does not exist.")}
    try:
        pdf = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        return {**out, **_refuse("no_pdf", f"the PDF's base64 does not decode ({exc})")}
    target: Path = a["pdf_out"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(pdf)
    verdict = rpc.assess(pdf, a["min_bytes"] or rpc.EMPTY_LIMIT,
                         str(a["xdp"]) if a["xdp"] else None)
    out.update(pdf=_relative(target, project_dir) if project_dir else target.as_posix(),
               bytes=verdict["bytes"], pages=verdict["pages"], verdict=verdict["verdict"],
               message=" ".join(verdict["lines"]))
    if verdict.get("identity"):
        out["identity"] = verdict["identity"]
    if not a["xdp"]:
        out["identity"] = ("IDENTITY NOT CHECKED: no layout_file given. Pass the uploaded .xdp: "
                           "a healthy size does not prove it is YOUR layout.")
    if verdict["code"]:
        out.update(ok=False, error="render_" + verdict["verdict"])
    else:
        out["ok"] = True
    return out


# ---------------------------------------------------------------------------
# The one entry point
# ---------------------------------------------------------------------------

def run(adt, *, project_dir=None, writable: bool = True, sql_rows=None, **args) -> dict:
    """Validate, guard, then make the call on the engine's session.

    `writable` is the engine's verdict on this connection (ADT_READONLY, tier).
    Without it nothing that writes is sent, and a read never installs a missing
    generator on the way.
    """
    try:
        a = normalise(project_dir=project_dir, **args)
    except BadArguments as exc:
        return _refuse("bad_args", str(exc))
    mode = a["mode"]
    if mode in WRITING_MODES and not writable:
        return _refuse("guardrail_violation",
                       f"mode {mode} writes to SAP and this connection is read-only.",
                       code="GR_READONLY")

    if mode in ("CHECK", "INSTALL"):
        import screen_tool
        if mode == "INSTALL":
            return screen_tool.install_generators(
                adt, sql_rows, update=a["recreate"], transport=a["transport"],
                generators=GENERATORS, bootstrap_dir=BOOTSTRAP_DIR, label="Adobe generators")
        rows = screen_tool.generator_status(adt, sql_rows, GENERATORS, BOOTSTRAP_DIR)
        missing = [r["name"] for r in rows if not r.get("installed")]
        old = [r["name"] for r in rows if r.get("installed") and r.get("same_as_kit") is False]
        return {"ok": True, "generators": rows, "missing": missing, "differs_from_kit": old,
                "message": ("All three Adobe FMs are installed." if not missing else
                            f"Not installed: {', '.join(missing)}. The first call that needs one "
                            "installs it into $TMP, or run mode INSTALL.")
                           + (f" Older than the kit or changed here: {', '.join(old)}; mode "
                              "INSTALL with recreate=true updates it unless it was extended on "
                              "this system." if old else "")}

    if mode == "RENDER":
        return render(adt, a, writable, project_dir)

    p1, p2 = a["p1"], a["p2"]
    result = ga.generate_adobe(
        adt, interface=a["interface"], form=a["form"], devclass=a["devclass"],
        transport=a["transport"], language=a["language"], if_text=a["if_text"],
        form_text=a["form_text"], template=a["template"], mode=mode, fm_name=a["fm_name"],
        layout_base64=a.get("layout_base64"), param1_name=p1[0], param1_type=p1[1],
        param2_name=p2[0], param2_type=p2[1], layout_type=a["layout_type"],
        auto_install=writable)
    if not isinstance(result, dict):
        return {"ok": bool(result)}
    if mode == "SET_LAYOUT":
        result.update(a["layout_facts"])
        if a.get("layout_source"):
            result["layout_file"] = a["layout_source"]
    if mode == "GET_LAYOUT" and a.get("layout_out") and result.get("layout_base64"):
        raw = base64.b64decode(result.pop("layout_base64"))
        target: Path = a["layout_out"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        result["layout_written"] = _relative(target, project_dir)
        result["layout_bytes"] = len(raw)
        result["has_data_schema"] = b"dataDescription" in raw
    return result
