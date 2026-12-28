#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""screen_tool.py - what the engine's `adt_generate_screen` runs.

The engine tool used to pass ten arguments on to generate_screen() and stop
there: fields, a free layout, a subscreen, the screen size, the CUA read and the
generator install existed only in generate_screen.py's command line, a one-shot
script that opens its own SAP session. A role agent may reach SAP only through
`adt_call.py`, so under an agent those screens could not be built without
breaking the rule (review of 2026-11-19).

This module is the whole argument surface in one place, as JSON-friendly values:
it validates BEFORE anything is sent, then calls the same core functions the
command line calls, on the engine's own session. No SAP session is opened here
and nothing is printed.

Not here on purpose: adding an application-toolbar button (`--add-button`,
measured not working on NS4 2026-09-04) and `--no-verify`. The CUA of a status
can be read and regenerated; it cannot be written through this.
"""
from __future__ import annotations

import re
from pathlib import Path

import generate_screen as gs

SCREEN_TYPES = ("DOCKING", "CONTAINER", "FIELDS", "LAYOUT")
MODES = ("WRITE", "READ", "DELETE", "STATUS_READ", "STATUS_GENERATE", "CHECK", "INSTALL")
# What changes the SAP system. READ, STATUS_READ and CHECK only read -- and on a
# connection that may not write they never install a missing generator either.
WRITING_MODES = frozenset({"WRITE", "DELETE", "STATUS_GENERATE", "INSTALL"})
# Modes that name a program (everything but the generator check/install).
PROGRAM_MODES = frozenset(MODES) - {"CHECK", "INSTALL"}

FUNCTION_GROUP = "ZND_FG_AUTO_GEN"
GENERATORS = (
    ("ZND_FM_SCREEN_GEN", "Classic Dynpro screen + GUI status generator (RFC)"),
    ("ZND_FM_SCREEN_FIELDS", "Classic Dynpro free-layout generator (RFC)"),
    ("ZND_FM_ADD_CUA_BUTTON", "CUA application-toolbar button adder (RFC)"),
)
BOOTSTRAP_DIR = Path(__file__).resolve().parents[1] / "bootstrap"

# Modes the kit took out of one of its own generators on purpose. An installed FM that still
# handles one of them is the PREVIOUS VERSION of the kit's FM, not something a colleague added
# on the system, so it does not block `INSTALL` with `recreate`. Any other mode on the system
# still does: that is somebody's work and is never overwritten here.
RETIRED_MODES = {"ZND_FM_SCREEN_FIELDS": frozenset({"WRITE"})}

# What the previous ZND_FM_SCREEN_FIELDS cannot read in a LAYOUT row (see needs_new_generator).
OLD_FIELDS_FM_HINT = ("update the generator first: mode=INSTALL with recreate=true "
                      "(a maintainer can also run bootstrap_fm.py --force)")

SELECTION_SCREEN = "1000"       # SAP's own: the program's selection screen
MAX_LAYOUT_BYTES = 200_000
SCRATCH = (".axet-code", "tmp")  # the one dot-folder a layout file may sit in

# Same rule as the engine's guardrails.is_customer_object, restated because this
# file must also refuse when it is called without the engine in front of it.
_CUSTOMER = re.compile(r"^(/[A-Z0-9_]+/)?[ZY][A-Z0-9_]*$")
# The main program of a customer function group: SAPL<group>, /NS/SAPL<group>. Its dynpros belong
# to the group, and the group (not the S of SAPL) decides whose it is. SAPLSXXX stays refused.
_FG_MAIN = re.compile(r"^(?P<ns>/[A-Z0-9_]+/)?SAPL(?P<grp>[A-Z0-9_]+)$")
_ABAP_NAME = re.compile(r"^[A-Z0-9_/]{1,40}$")
_FM_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,29}$")
_LANG = re.compile(r"^[A-Za-z]{1,2}$")
# TADIR-MASTERLANG is the one-character key; the logon language is two letters.
_LANG_KEYS = {"E": "EN", "T": "TR", "D": "DE", "F": "FR", "S": "ES", "I": "IT", "N": "NL"}


class BadArguments(ValueError):
    """An argument the call cannot be made with. Raised before anything is sent."""


def _refuse(code: str, message: str, **extra) -> dict:
    return {"ok": False, "error": code, "message": message, **extra}


def project_file(raw: str, project_dir) -> Path:
    """A layout file the tool may read: inside the project, never a dot-file.

    A parse error names the offending line, so a path that reached `.conn_adt`
    would put its first line into the answer. Hence the same rule adt_call.py's
    --out has: inside the project folder, no dot-file, no dot-folder except
    .axet-code/tmp/.
    """
    if not project_dir:
        raise BadArguments("layout_file needs a project folder, and this server has none; "
                           "pass the layout inline as `layout` (a list of lines)")
    base = Path(project_dir).resolve()
    given = Path(str(raw).strip())
    target = (given if given.is_absolute() else base / given).resolve()
    if base != target and base not in target.parents:
        raise BadArguments("layout_file must be inside the project folder")
    parts = list(target.relative_to(base).parts)
    rest = parts[2:] if tuple(parts[:2]) == SCRATCH else parts
    if not rest or any(p.startswith(".") for p in rest):
        raise BadArguments("layout_file may not be a dot-file or sit in a dot-folder "
                           "(the one exception is .axet-code/tmp/)")
    if not target.is_file():
        raise BadArguments(f"layout_file not found: {'/'.join(parts)}")
    if target.stat().st_size > MAX_LAYOUT_BYTES:
        raise BadArguments(f"layout_file is larger than {MAX_LAYOUT_BYTES} bytes")
    return target


def normalise(project_dir=None, **a) -> dict:
    """Validate every argument and return the call as it will be made. Sends nothing."""
    mode = str(a.get("mode") or "WRITE").strip().upper()
    if mode not in MODES:
        raise BadArguments(f"unknown mode '{mode}' ({' | '.join(MODES)})")
    stype = str(a.get("screen_type") or "DOCKING").strip().upper()
    if stype not in SCREEN_TYPES:
        raise BadArguments(f"unknown screen_type '{stype}' ({' | '.join(SCREEN_TYPES)})")

    out = {"mode": mode, "screen_type": stype, "recreate": bool(a.get("recreate")),
           "transport": (a.get("transport") or "").strip().upper() or None,
           "language": (a.get("language") or "").strip().upper() or None}
    if out["language"] and not _LANG.match(out["language"]):
        raise BadArguments("language is a two-letter logon language (TR, EN)")
    if out["transport"] and not re.fullmatch(r"[A-Z0-9]{3}[A-Z][0-9]{6}", out["transport"]):
        raise BadArguments(f"'{out['transport']}' is not a transport request number")
    for key in ("fm_name", "fields_fm_name", "button_fm_name"):
        val = (a.get(key) or "").strip().upper()
        if val and not _FM_NAME.match(val):
            raise BadArguments(f"{key} '{val}' is not a function module name")
        out[key] = val or None
    if mode not in PROGRAM_MODES:
        return out

    prog = (a.get("program") or "").strip().upper()
    if not prog or not _ABAP_NAME.match(prog):
        raise BadArguments("program is required (the target program's name)")
    dynpro = str(a.get("dynpro") or "0100").strip()
    if not dynpro.isdigit() or len(dynpro) > 4 or int(dynpro) == 0:
        raise BadArguments(f"dynpro '{dynpro}' must be a screen number, up to 4 digits")
    out.update(program=prog, dynpro=dynpro.zfill(4))
    status = (a.get("status") or f"STAT{out['dynpro']}").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{1,20}", status):
        raise BadArguments(f"status '{status}' is not a GUI status name")
    out["status"] = status
    if mode in ("WRITE", "DELETE") and out["dynpro"] == SELECTION_SCREEN:
        raise BadArguments("dynpro 1000 is the program's selection screen (SAP's own); "
                           "pick another number")

    has_fields = bool(a.get("fields")) or bool(a.get("buttons"))
    has_layout = bool(a.get("layout")) or bool(a.get("layout_file"))
    if mode != "WRITE":
        if has_fields or has_layout or a.get("subscreen"):
            raise BadArguments(f"mode {mode} takes no fields, buttons, layout or subscreen")
        return out

    title = a.get("title")
    out["title"] = "Liste" if title is None or str(title).strip() == "" else str(title)
    cc = (a.get("cc_name") or "CC_ALV").strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,29}", cc):
        raise BadArguments(f"cc_name '{cc}' is not a custom control name")
    out["cc_name"] = cc

    if stype in ("DOCKING", "CONTAINER"):
        # These were accepted and dropped before: a FIELDS call that forgot
        # screen_type answered "generated" for a screen with no field on it.
        if has_fields or has_layout or a.get("subscreen"):
            raise BadArguments(f"screen_type {stype} has no fields, buttons, layout or "
                               "subscreen; use screen_type LAYOUT")
        return out

    try:
        out["lines"], out["columns"] = int(a.get("lines") or 20), int(a.get("columns") or 100)
    except (TypeError, ValueError):
        raise BadArguments("lines and columns are numbers") from None
    if not (1 <= out["lines"] <= 200 and 1 <= out["columns"] <= 255):
        raise BadArguments("lines must be 1-200 and columns 1-255")
    out["subscreen"] = bool(a.get("subscreen"))

    if stype == "FIELDS":
        # The generator takes free-layout rows only: a FIELDS write would be answered rc=8
        # ('unknown IV_MODE WRITE') by an FM installed from this kit, and worked on an older
        # one -- the same call, a different answer by install date. Say so here, before SAP.
        raise BadArguments("screen_type FIELDS cannot be written any more: it fixed every "
                           "line and column, and the generator now takes the position of "
                           "each element from the caller. Write the screen as screen_type "
                           "LAYOUT: a TEXT row for each caption, a TEMPL row for each value "
                           "(`;I` makes it an input field), a PUSH row for each button. "
                           "READ and DELETE still work for a FIELDS screen.")

    if has_fields:
        raise BadArguments("screen_type LAYOUT takes `layout` or `layout_file`, not fields "
                           "or buttons (a button is a PUSH row)")
    layout, layout_file = a.get("layout"), (a.get("layout_file") or "").strip()
    if layout and layout_file:
        raise BadArguments("give `layout` or `layout_file`, not both")
    if layout_file:
        text = project_file(layout_file, project_dir).read_text(encoding="utf-8-sig")
    elif isinstance(layout, str):
        text = layout
    elif isinstance(layout, (list, tuple)) and all(isinstance(x, str) for x in layout):
        text = "\n".join(layout)
    else:
        raise BadArguments("screen_type LAYOUT needs `layout` (a list of lines) or "
                           "`layout_file` (a file in the project)")
    try:
        gs.parse_layout(text)
    except ValueError as exc:
        raise BadArguments(f"layout: {exc}") from exc
    out["layout"] = text
    return out


# ---------------------------------------------------------------------------
# The generators themselves: are they on the system, and install the missing
# ---------------------------------------------------------------------------

def _bundled(fm: str, bootstrap_dir=None) -> str:
    return (Path(bootstrap_dir or BOOTSTRAP_DIR) / f"{fm}.func.abap").read_text(encoding="utf-8")


def _group_of(entry) -> str:
    """A generator entry is (name, description) or (name, description, function group)."""
    return entry[2] if len(entry) > 2 else FUNCTION_GROUP


def generator_status(adt, sql_rows=None, generators=None, bootstrap_dir=None) -> list:
    """One row per generator FM: installed, where, Remote-Enabled, and local changes.

    TFDIR says where an FM really lives (a colleague may have put it in another
    group) and whether it is Remote-Enabled; without SQL the kit's own group is
    assumed and the row says so. `generators` / `bootstrap_dir` let adobe-gen ask
    the same about its own FMs (adobe_tool.py), one of which lives in another group.
    """
    from bootstrap_fm import mode_literals

    gens = generators or GENERATORS
    home = {g[0]: _group_of(g) for g in gens}
    names = [g[0] for g in gens]
    tfdir, note = {}, ""
    if sql_rows is not None:
        try:
            quoted = ", ".join(f"'{n}'" for n in names)
            for r in sql_rows(f"SELECT funcname, pname, fmode FROM tfdir "
                              f"WHERE funcname IN ({quoted})"):
                tfdir[str(r.get("FUNCNAME", "")).upper()] = r
        except Exception as exc:  # unreadable is not "missing": say so
            sql_rows, note = None, f"TFDIR could not be read ({type(exc).__name__})"
    rows = []
    for name in names:
        row = {"name": name}
        if sql_rows is not None:
            hit = tfdir.get(name)
            row["installed"] = hit is not None
            if hit is None:
                rows.append(row)
                continue
            pool = str(hit.get("PNAME") or "")
            row["function_group"] = pool[4:] if pool.upper().startswith("SAPL") else pool
            row["remote_enabled"] = str(hit.get("FMODE") or "").strip().upper() == "R"
        group = row.get("function_group") or home[name]
        url = f"/sap/bc/adt/functions/groups/{group.lower()}/fmodules/{name.lower()}"
        try:
            remote = adt.get_object_source(url)
        except Exception as exc:
            if sql_rows is None:
                row.update(installed=False, function_group=group,
                           note=(f"{note}; " if note else "") +
                                f"not readable in {group} ({type(exc).__name__})")
            else:
                row["note"] = f"source not readable ({type(exc).__name__})"
            rows.append(row)
            continue
        row.setdefault("installed", True)
        row.setdefault("function_group", group)
        kit = _bundled(name, bootstrap_dir)
        mine, theirs = mode_literals(kit), mode_literals(remote or "")
        extra = theirs - mine
        retired = extra & RETIRED_MODES.get(name, frozenset())
        if extra - retired:  # someone extended it on this system
            row["modes_only_on_system"] = sorted(extra - retired)
        if retired:  # the kit's own previous version: the update may replace it
            row["retired_modes_on_system"] = sorted(retired)
        if mine - theirs:
            row["modes_missing_on_system"] = sorted(mine - theirs)
        row["same_as_kit"] = _squash(remote) == _squash(kit)
        rows.append(row)
    return rows


# Columns a row needs before its optional ones, by kind (the FM's own table).
_LAYOUT_NEED = {"FRAME": 5, "TEXT": 5, "RADIO": 5, "TEMPL": 5, "CHECK": 4, "CUST": 6, "PUSH": 6}
_ATTR_KEY = re.compile(r"[A-Za-z0-9_*]+")


def needs_new_generator(layout_text: str) -> list:
    """What in a LAYOUT only the current ZND_FM_SCREEN_FIELDS can read.

    A `KEY=VALUE` column after the mandatory ones, and a `-` as the name of a TEXT or PUSH row.
    The previous FM takes the first as a positional column and the second as a field called
    "-". Returns the reasons, empty when every row is plain.
    """
    spec, _ = gs.parse_layout(layout_text)
    found = []
    for row in spec.split("|"):
        cols = row.split(";")
        kind = cols[0].strip().upper()
        need = _LAYOUT_NEED.get(kind)
        if not need:
            continue
        if kind in ("TEXT", "PUSH") and len(cols) > 1 and cols[1].strip() == "-":
            found.append(f"a `-` name on a {kind} row")
        for col in cols[need:]:
            key, eq, _v = col.partition("=")
            if eq and _ATTR_KEY.fullmatch(key.strip()):
                found.append(f"a KEY=VALUE column ({key.strip().upper()})")
    return sorted(set(found))


def installed_fields_fm_is_old(adt, sql_rows, fm_name: str):
    """True when the installed FM is the kit's previous version, False when it is not,
    None when it cannot be told (not installed, source not readable): then nothing is refused
    here, a missing generator is installed on the way as it always was."""
    from bootstrap_fm import mode_literals

    name = (fm_name or "ZND_FM_SCREEN_FIELDS").upper()
    group = FUNCTION_GROUP
    if sql_rows is not None:
        try:
            for r in sql_rows(f"SELECT funcname, pname FROM tfdir WHERE funcname = '{name}'"):
                pool = str(r.get("PNAME") or "")
                group = pool[4:] if pool.upper().startswith("SAPL") else (pool or group)
        except Exception:
            pass
    try:
        remote = adt.get_object_source(
            f"/sap/bc/adt/functions/groups/{group.lower()}/fmodules/{name.lower()}")
    except Exception:
        return None
    if not remote:
        return None
    return bool(mode_literals(remote) & RETIRED_MODES.get(name, frozenset()))


def _squash(source: str) -> str:
    return re.sub(r"\s+", " ", source or "").strip().lower()


def install_generators(adt, sql_rows=None, update: bool = False, transport=None,
                       generators=None, bootstrap_dir=None, label: str = "screen generators") -> dict:
    """Install every missing generator into $TMP; with `update`, refresh the others.

    An existing FM is never overwritten when it handles a mode the kit's source
    does not have: on a customer DEV (15.11.2026) two generators had been
    extended by colleagues, and pushing the kit's source would have deleted
    that work. Only the maintainer's bootstrap_fm.py --force does that.
    """
    from bootstrap_fm import ensure_generator_fm, _retarget_function_name

    gens = generators or GENERATORS
    described = {g[0]: g[1] for g in gens}
    home = {g[0]: _group_of(g) for g in gens}
    source_dir = Path(bootstrap_dir or BOOTSTRAP_DIR)
    done, failed = [], []
    for row in generator_status(adt, sql_rows, gens, source_dir):
        name = row["name"]
        if not row.get("installed"):
            ok, msg = ensure_generator_fm(adt, name, home[name],
                                          source_dir / f"{name}.func.abap", described[name])
            (done if ok else failed).append({"name": name, "action": "install", "message": msg})
            continue
        if not update or row.get("same_as_kit"):
            done.append({"name": name, "action": "kept",
                         "message": "already installed" +
                                    ("" if row.get("same_as_kit") else
                                     "; differs from the kit's source (recreate=true updates it)")})
            continue
        if row.get("modes_only_on_system") or "same_as_kit" not in row:
            failed.append({"name": name, "action": "update", "message": (
                "not updated: " + (f"this system's {name} handles modes the kit's source "
                                   f"does not ({', '.join(row['modes_only_on_system'])}); "
                                   "someone extended it here"
                                   if row.get("modes_only_on_system")
                                   else "its current source could not be read") +
                ". Ask the kit's maintainer.")})
            continue
        try:
            res = adt.set_function_module_source(
                name=name, function_group=row.get("function_group") or home[name],
                source_code=_retarget_function_name(_bundled(name, source_dir), name),
                transport=transport, activate=True)
            ok, msg = bool(res.get("success")), str(res.get("message") or "")
        except Exception as exc:
            ok, msg = False, f"{type(exc).__name__}: {exc}"
        note = ""
        if ok and row.get("retired_modes_on_system"):
            note = (f"replaced the previous version, which handled "
                    f"{', '.join(row['retired_modes_on_system'])} (retired on purpose)")
        (done if ok else failed).append({"name": name, "action": "update",
                                         "message": note or msg or "source pushed and activated"})
    return {"ok": not failed, "generators": done + failed,
            **({"error": "install_failed"} if failed else {}),
            "message": (f"{len(failed)} generator(s) could not be installed or updated."
                        if failed else
                        f"The {label} are installed ($TMP, local, no transport). "
                        "They are tools, not objects of the task: name them in the report.")}


def function_group_of(program: str):
    """The function group whose main program this is (SAPL<group>), else None. Name only."""
    m = _FG_MAIN.match((program or "").strip().upper())
    return f"{m.group('ns') or ''}{m.group('grp')}" if m else None


def is_customer_program(program: str) -> bool:
    """May a screen or GUI status of this program be written: a Z/Y program, or the SAPL main
    program of a Z/Y function group. Same rule as the engine's guardrails.is_customer_program."""
    program = (program or "").strip().upper()
    if _CUSTOMER.match(program):
        return True
    group = function_group_of(program)
    return bool(group) and bool(_CUSTOMER.match(group))


def tadir_key(program: str) -> tuple:
    """(TADIR object, name) that records this program: a function group's main program has no
    PROG row of its own, the group's FUGR row holds it."""
    group = function_group_of(program)
    return ("FUGR", group) if group else ("PROG", (program or "").strip().upper())


def master_language(sql_rows, program: str) -> str:
    """The program's master language as a logon language (EN, TR), or '' when unreadable."""
    if sql_rows is None:
        return ""
    otype, oname = tadir_key(program)
    try:
        rows = sql_rows(f"SELECT masterlang FROM tadir WHERE pgmid = 'R3TR' AND object = '{otype}' "
                        f"AND obj_name = '{oname}'")
    except Exception:
        return ""
    raw = str((rows[0].get("MASTERLANG") if rows else "") or "").strip().upper()
    master = _LANG_KEYS.get(raw, raw)
    return master if _LANG.match(master) else ""


def call_language(sql_rows, program: str, asked, logon: str) -> dict:
    """Which language the call is made in, and what to tell the caller about it.

    The texts (titlebar, GUI status function texts, dynpro short text) are stored in
    the language of the call. NS4, 2026-11-19: a titlebar written in the logon
    language (TR) of a program whose master language is EN left ATC's 'Undefined GUI
    title' open -- ATC looks in the master language. So the DEFAULT is the program's
    master language (TADIR); an explicit `language` still wins; and when the master
    language cannot be read the logon language is used and the answer says so.
    """
    master = master_language(sql_rows, program)
    logon = (logon or "").strip().upper()
    if asked:
        out = {"language": asked, "language_source": "argument"}
        if master and master != asked:
            out["language_warning"] = (
                f"{program}'s master language is {master}; this call was made in {asked} as "
                f"asked. ATC looks for the titlebar in the master language: leave `language` "
                f"out unless {asked} is what you want.")
        return out
    if master:
        return {"language": master, "language_source": "master language of the program"}
    return {"language": logon or None, "language_source": "logon language",
            "language_warning": (
                f"{program}'s master language could not be read (TADIR), so the call was made "
                f"in the logon language{f' ({logon})' if logon else ''}. If the program's "
                f"master language is another one, pass it as `language`.")}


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
    if mode in WRITING_MODES and mode in PROGRAM_MODES and not is_customer_program(a["program"]):
        return _refuse("guardrail_violation",
                       f"Refusing to change a screen or GUI status of '{a['program']}': the "
                       "program must be in the Z/Y customer namespace, or be the SAPL main "
                       "program of a Z/Y function group.", code="GR_NAMESPACE")

    if mode == "CHECK":
        rows = generator_status(adt, sql_rows)
        missing = [r["name"] for r in rows if not r.get("installed")]
        return {"ok": True, "generators": rows, "missing": missing,
                "message": ("All three screen generators are installed." if not missing else
                            f"Not installed: {', '.join(missing)}. The first call that needs "
                            "one installs it into $TMP, or run mode='INSTALL'.")}
    if mode == "INSTALL":
        return install_generators(adt, sql_rows, update=a["recreate"], transport=a["transport"])

    if mode == "WRITE" and a["screen_type"] == "LAYOUT":
        wanted = needs_new_generator(a["layout"])
        if wanted and installed_fields_fm_is_old(adt, sql_rows, a["fields_fm_name"]):
            return _refuse("bad_args",
                           "the layout uses " + " and ".join(wanted) + ", which the generator "
                           "installed on this system cannot read (it is the previous version "
                           "of ZND_FM_SCREEN_FIELDS); " + OLD_FIELDS_FM_HINT + ". Nothing was sent.")

    lang = call_language(sql_rows, a["program"], a["language"], getattr(adt, "language", "") or "")
    common = dict(program=a["program"], language=lang["language"])
    if mode in ("STATUS_READ", "STATUS_GENERATE"):
        result = gs.add_toolbar_button(
            adt, status=a["status"], fcode="", fm_name=a["button_fm_name"],
            mode=mode.split("_", 1)[1], auto_install=writable, **common)
        return _with_language(result, lang, mode)

    result = gs.generate_screen(
        adt, dynpro=a["dynpro"], title=a.get("title", "Liste"), screen_type=a["screen_type"],
        cc_name=a.get("cc_name", "CC_ALV"), mode=mode, recreate=a["recreate"],
        transport=a["transport"], fm_name=a["fm_name"], auto_install=writable,
        fields=a.get("fields"), layout=a.get("layout"), lines=a.get("lines", 20),
        columns=a.get("columns", 100), fields_fm_name=a["fields_fm_name"],
        subscreen=a.get("subscreen", False), verify=True, **common)
    if mode == "READ" and a["screen_type"] in ("FIELDS", "LAYOUT") and result.get("ok"):
        # The three facts the write's own read-back compares: SAP's stored dynpro
        # type (I = subscreen) and the field counts, external and native.
        msg = result.get("ev_message") or ""
        for key, pat in (("type", r"type=(\w?)\s"), ("ext_fields", r"ext_fields=(\d+)"),
                         ("native_fields", r"native=(\d+)")):
            m = re.search(pat, msg)
            if m:
                result[key] = int(m.group(1)) if m.group(1).isdigit() else m.group(1)
    return _with_language(result, lang, mode)


def _with_language(result, lang: dict, mode: str):
    """Every answer names the language used; the note travels with writes only."""
    if not isinstance(result, dict):
        return result
    result["language"] = lang.get("language")
    result["language_source"] = lang.get("language_source")
    if mode in WRITING_MODES and lang.get("language_warning"):
        result["language_warning"] = lang["language_warning"]
    return result
