---
name: screen-gen
description: >
  Generate classic Dynpro screens + GUI status + titlebar for SAP ABAP programs
  WITHOUT SE51/SE41 - via an RFC-enabled generator FM called over the SOAP-RFC
  channel. ADT cannot create screens or GUI statuses directly; this skill is the
  proven workaround. Use when a classic dialog/report program needs CALL SCREEN +
  PF-STATUS + TITLEBAR, an ALV docking/custom-control container, or a master-detail
  (split) screen, or a label+value detail popup in the Screen Painter shape.
  Triggers: Dynpro, screen, dynpro, CALL SCREEN, GUI status, PF-STATUS,
  SET TITLEBAR, SE51, SE41, classic dialog, ALV container, docking, detail
  screen, alan etiketi, ekran alani, cl_gui_custom_container,
  cl_gui_splitter_container, screen painter.
allowed-tools: Bash(py:*), Read, Write, Edit, Grep, Glob
---

# Classic Dynpro Screen + GUI Status Generator

Generates a classic Dynpro **screen** + **GUI status (PF-STATUS)** + **titlebar** without
SE51/SE41. **ADT cannot create Dynpro screens or GUI statuses.** Companion to `sap-adt`:
every call goes through that skill's engine tool **`adt_generate_screen`**, on the engine's
one persistent SAP session:

This skill is a companion to the **`sap-adt`** skill and reuses its engine
(`sap_client.py` -> `sap_adt_lib.py`) for connection, auth, SSL, and `sap-client`.

> **NTT Studio uyarlaması — MCP değil, HTTP.** aXet.code MCP konuşamıyor; aşağıdaki
> "MCP tool `adt_generate_screen`" burada `POST http://127.0.0.1:8787/tool/adt_generate_screen`
> demek (başlık: `Authorization: Bearer $ABAP_HTTP_TOKEN`, token ortamda — asla dosyaya
> yazma). Araç yalnızca sistem DEV ise 8787'de var (`GET /health` ile bak); DEV değilse
> `404 unknown_tool` ya da `REFUSED [GR_TIER]` döner — bu bir arıza DEĞİL, kullanıcıya söyle.
>
> `adt_call.py` bu dağıtımda yok: `py <ADT>/adt_call.py <araç> '<json>'` (ya da `<sap-adt SCRIPTS_DIR>`)
> geçen her yer `POST $ABAP_HTTP_URL/tool/<araç>` aynı JSON gövdeyle, `Authorization: Bearer
> $ABAP_HTTP_TOKEN` başlığıyla demek; `--ensure-server` / `--restart` yok, sunucuyu NTT Studio yönetir.
> `mode: "INSTALL"` üreteç FM'ini `$TMP`'ye kurar: her seferinde ayrı onay penceresi. `CHECK` yalnız bakar.

---

**Texts keep their letters.** Titles, captions, button texts and status texts go in the
login language with its own letters (`Kaydet`, `Sözleşme No`, never `Sozlesme No`); with a
Turkish login language the engine refuses a folded word (`turkish_letters_missing`).

`<ADT>` is the `SCRIPTS_DIR` of the installed `sap-adt` skill. Never start a script of this
skill yourself: `scripts/generate_screen.py` and `scripts/bootstrap_fm.py` open their own SAP
session and are maintainer tools; their flags (`--layout-file`, `--subscreen`, …) map to the
engine arguments in [`references/MAINTAINER.md`](references/MAINTAINER.md). One exception: `bootstrap_fm.py`
when another skill's Install section gives the command for its own FM; follow that section.

**Use** for a classic dialog program (ALV list, master-detail, header+list) that needs
`CALL SCREEN` + GUI status + titlebar. **Not** for RAP/Fiori, and not for a screen that already
exists (see `screen-gen-patch` below).

## How it works

`RPY_DYNPRO_INSERT` (the screen) and `RS_CUA_INTERNAL_WRITE` (the GUI status) require a
**dialog context**; from an ADT class run (`IF_OO_ADT_CLASSRUN`) they give `400 "Session Timed Out"`.
So small **RFC-enabled** FMs (main one **`ZND_FM_SCREEN_GEN`**; `ZND_FM_SCREEN_FIELDS` for
layout/subscreen/read-back; `ZND_FM_ADD_CUA_BUTTON` reads/regenerates a status's CUA) are
called over **SOAP-RFC** `/sap/bc/soap/rfc`, which provides one. The FMs derive the program's
package from TADIR; a project that installed them under other names passes `fm_name`,
`fields_fm_name` or `button_fm_name`. Deep mechanics: `references/SCREEN_GEN_RECIPE.md`.

**`language` — leave it out.** Titlebar and function texts are stored in the call's language,
and ATC looks for the title in the program's MASTER language (a TR title on an EN program left
*Undefined GUI title*, NS4 2026-11-19). The default is the master language from TADIR; an
explicit `language` still wins. Every answer names `language` and `language_source`, and carries
`language_warning` when an explicit language differs from the master, or when the master could
not be read and the logon language was used.

## Installation: none — it installs itself

On the first call against a system without the generator, the engine installs it into
**`$TMP`** and retries; the install is announced in the output. Nothing goes into a
transportable package (cleanup is an `SE37` delete). The install is a tool, not one of the
task's objects: "every object in package X" does not forbid it. Let it happen and name the FM
in the final report rather than stopping.

| Object | Name |
|---|---|
| Function group (shared by all generators) | `ZND_FG_AUTO_GEN` |
| Adobe generator | `ZND_FM_ADOBE_GEN` |
| Dynpro generator (screen + GUI status) | `ZND_FM_SCREEN_GEN` |
| Free-layout generator (`LAYOUT`; reads a `FIELDS` screen) | `ZND_FM_SCREEN_FIELDS` |
| CUA reader (`STATUS_READ`, `STATUS_GENERATE`) | `ZND_FM_ADD_CUA_BUTTON` |

`ZND_*` is reserved for kit tooling — it never collides with project WRICEF naming.
**There is no SE37 step.** The generator is installed Remote-Enabled through SAP's own
`RPY_FUNCTIONMODULE_INSERT` (why: `references/MAINTAINER.md`).

```bash
py <ADT>/adt_call.py adt_generate_screen '{"mode": "CHECK"}'
py <ADT>/adt_call.py adt_generate_screen '{"mode": "INSTALL"}'
```

`CHECK` answers per generator: installed, function group, Remote-Enabled, same as the kit's
source, and any `IV_MODE` it handles that the kit's source does not (extended on this system).
`INSTALL` installs the missing ones into `$TMP`; `"recreate": true` also updates an older one
(the kit's own previous `ZND_FM_SCREEN_FIELDS`, whose `WRITE` mode was retired, included) and
**refuses** an FM extended on the system. A read-only connection refuses `INSTALL`, and a
read there never installs a missing generator on the way.

## Usage

One call per screen. Arguments are one JSON object; a long one goes in a file under
`.axet-code/tmp/` and is passed as `@.axet-code/tmp/<file>.json`.

```bash
# Docking ALV (full-screen single list) on 0100: screen + STAT0100 + TIT0100
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZAI_P_LIST", "dynpro": "0100", "title": "Sales List", "transport": "TRXXXXXX"}'
# Custom-control container (positioned control CC_ALV)
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZAI_P_DETAIL", "dynpro": "0100", "title": "Detail", "screen_type": "CONTAINER", "cc_name": "CC_ALV", "transport": "TRXXXXXX"}'
# Inspect (no write) / delete / re-create
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZAI_P_LIST", "dynpro": "0100", "mode": "READ"}'
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZAI_P_LIST", "dynpro": "0100", "mode": "DELETE", "transport": "TRXXXXXX"}'
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZAI_P_LIST", "dynpro": "0100", "recreate": true, "transport": "TRXXXXXX"}'
```

**Then:** `adt_syntax_check` the program and activate it (`adt_activate` — `sap-adt` skill).

The answer is `{ok, rc, ev_rc, ev_message, message, ...}`; `installed` when a generator was
installed on the way, `verified` after a LAYOUT write, `transport_warning` when no
transport was passed (a `$TMP` program needs none). `EV_RC=0` OK · `EV_RC=2` screen already
existed (idempotent success) only when `ev_message` says `screen rc=2; status rc=0; generate rc=0`
(`EV_RC` is the sum of the three; a `2` in the status part is `status_not_written`) · anything
else, `bad_args` or `guardrail_violation`:
[`references/TOOLBAR_AND_TROUBLESHOOTING.md`](references/TOOLBAR_AND_TROUBLESHOOTING.md).

### Arguments

| Argument | Default | Meaning |
|---|---|---|
| `program` | (required, except `CHECK`/`INSTALL`) | Target program. Writing modes: customer (Z/Y) namespace only, or the `SAPL<group>` main program of a Z/Y function group. |
| `dynpro` | `0100` | Screen number (4 digits). **Everything is named after this**; it follows the numbering rule below. `1000` (selection screen) is refused. |
| `title` | `Liste` | Titlebar + dynpro description. |
| `screen_type` | `DOCKING` | `DOCKING` / `CONTAINER` / `LAYOUT` to write; `FIELDS` only with `mode` `READ`/`DELETE` — see Layout types. |
| `cc_name` | `CC_ALV` | Custom control name (CONTAINER). |
| `fields`, `buttons` | — | **Removed with the FIELDS type.** Still accepted by the tool only so that a call using them is refused with a clear `bad_args` (use `layout` rows: `TEXT` + `TEMPL`, `PUSH`). |
| `layout` | — | **LAYOUT.** The element rows as a list of lines. A row can end in `KEY=VALUE` attributes (`REQU_ENTRY=O`, `UP_LOWER=X`, `INVISIBLE=X`, …); a `TEXT`/`PUSH` name of `-` is generated. A system that still has the previous generator refuses both (`bad_args`): run `mode` `INSTALL` with `recreate` first. See `references/FIELDS_LAYOUT.md`. |
| `layout_file` | — | **LAYOUT.** The same rows in a file inside the project (not a dot-file; `.axet-code/tmp/` allowed). One of the two. |
| `subscreen` | `false` | **LAYOUT.** Write a SUBSCREEN (type I): empty PBO/PAI, no GUI status. |
| `lines` | `20` | LAYOUT: screen height. |
| `columns` | `100` | LAYOUT: screen width. |
| `mode` | `WRITE` | `WRITE` / `READ` / `DELETE` / `STATUS_READ` / `STATUS_GENERATE` / `CHECK` / `INSTALL`. |
| `recreate` | `false` | Delete + re-insert (apply flow/container/status changes). With `INSTALL`: update an older generator. |
| `status` | `STAT<dynpro>` | `STATUS_READ`: the GUI status whose CUA is dumped. |
| `transport` | — | Program's transport. **Never fabricate — ASK the user** (see `sap-adt` Critical Rule #2). Omitted on a writing mode, it is chosen as `adt_push` does: local program none; else the request holding the program, then the session pin, else refused. |
| `language` | the program's master language | Leave it out (see above). |
| `fm_name` | `ZND_FM_SCREEN_GEN` | Screen + status generator's name, if installed under another. |
| `fields_fm_name` | `ZND_FM_SCREEN_FIELDS` | The same for the layout generator. It takes free-layout rows (`WRITE_FULL`) only, with every line and column given by the caller; label/value `FIELDS` rows are not laid out by it any more (see `references/FIELDS_LAYOUT.md`). |
| `button_fm_name` | `ZND_FM_ADD_CUA_BUTTON` | The same for the CUA reader. |

A call that cannot be made is refused **before anything is sent** (`bad_args`): fields on a
DOCKING screen, a layout line that does not parse (named by its number), an unknown mode.

## Which number? (corporate rule — do not pick freely)

The dynpro number carries the screen tree: **`0RCG`** — `R` = root screen (1-9),
`C` = its child (0 = the root itself), `G` = that child's child. Main screen `0100`, an
unrelated second screen `0200`, a child of `0100` is `0110`, its child `0111`. A screen's
parent: zero its rightmost non-zero digit (`0121` → `0120` → `0100`). Popups and subscreens are
children of the screen that opens/hosts them. `1000` is SAP's selection screen. Binding
definition (9 per level, 3 levels, exceptions): **§3.2 in `NAMING_STANDARD.md`** (`ts-generator`).

## Naming contract (the program MUST match)

| Generated | Name |
|---|---|
| Screen | `<n>` |
| Flow modules | `MODULE status_<n>` (PBO) / `MODULE user_command_<n>` (PAI) |
| GUI status | `STAT<n>` |
| Titlebar | `TIT<n>` |

```abap
CALL SCREEN 0100.
MODULE status_0100 OUTPUT.
  SET PF-STATUS 'STAT0100'.
  SET TITLEBAR  'TIT0100'.
  " ... bind ALV to docking or CC_ALV ...
ENDMODULE.
MODULE user_command_0100 INPUT.
  CASE sy-ucomm.
    WHEN 'BACK' OR 'EXIT' OR 'CANCEL'. LEAVE PROGRAM.   " ESC = F12 = CANCEL
  ENDCASE.
ENDMODULE.
```

Full working programs: `bootstrap/ZAI_P_ALV_TEMP1.prog.abap` (docking),
`bootstrap/ZAI_P_ALV_TEMP2.prog.abap` (custom control), `bootstrap/ZAI_P_ALV_TEMP3.prog.abap` (split).

## Changing a screen that already exists -> `screen-gen-patch`

This skill creates a NEW screen. To change one that is there — a field's attributes, a field
added or removed, a button, a container, the header, the flow logic — use
[`screen-gen-patch`](../screen-gen-patch/SKILL.md): it reads, edits, writes back, re-reads, and
puts the original back when SAP refuses the new one.

**Never re-create a program that has a tabstrip or subscreens** (`recreate`): the subscreen
layout does not survive it. Patch it instead.

## Layout types

| Type | When | How |
|---|---|---|
| **DOCKING** (default) | Full-screen single ALV | program uses `cl_gui_docking_container`. |
| **CONTAINER** | ALV at a fixed position/size, header+list, multiple controls | program uses `cl_gui_custom_container( container_name = 'CC_ALV' )`. |
| **LAYOUT** | Free layout, every element at the line, column and length you give: frame, radio group, checkbox, caption, input/output field, button, custom control. A label/value detail popup is a `TEXT` row and a `TEMPL` row per field. | `layout` or `layout_file`. |
| ~~FIELDS~~ | Removed for writing: it fixed every line and column. Refused (`bad_args`) before anything is sent; `READ` and `DELETE` of an existing FIELDS screen still work. | — |
| **SPLIT** | Master-detail (top/bottom) | **Not a separate type** → generate `CONTAINER`, then split in ABAP with `cl_gui_splitter_container`. |

For CONTAINER the FM uses proven values (screen 200x255, `c_resize_v/h='X'`, `element_of`
empty) — do not override them (why: the recipe).

**Before writing a LAYOUT screen** read
[`references/FIELDS_LAYOUT.md`](references/FIELDS_LAYOUT.md): the row and line formats, a
worked example, subscreens, and why every write is read back (`fields_dropped`). The rules:

1. **`FIELDNAME` must be a GLOBAL variable or structure component of the target
   program** (`GS_DETAIL-EBELN`). A local variable or class attribute cannot be bound; SAP
   accepts the name and the field is simply empty at runtime. Same for every LAYOUT name.
2. **`CALL SCREEN` is illegal in a class pool** (*"Dynpros cannot be defined for a class
   pool"*). Screen logic (`CALL SCREEN`, PBO/PAI, the event handler — usually a local
   `lcl_event_handler`) belongs in the **program**; the class stays business logic.
3. **This type does not create the GUI status or titlebar.** LAYOUT builds only the
   field layout. Run `screen_type` `DOCKING` (or `CONTAINER`) **once** for the same dynpro
   number first, then LAYOUT as often as you like. A `subscreen` needs no status.
4. **Do not use `SELECTION-SCREEN BEGIN OF SCREEN 100` instead.** It collides with the
   program's `PARAMETERS`/`SELECT-OPTIONS` (*"CMT1 was already declared"*) and is not a Dynpro.
5. To CHANGE an existing subscreen, use `screen-gen-patch`, never `recreate` on its main screen.

## Toolbar buttons — cannot be written; the CUA can be read

**A button in the application toolbar (PF-STATUS) is not something this skill can add.**
The CUA write reports success and the button never appears (measured NS4 2026-09-04); the
engine has no such mode. Ask first **which toolbar** is meant:

- **A button on the screen itself**: a `PUSH` row in a LAYOUT. Works, read back.
- **A button on an ALV list**: `cl_gui_alv_grid`'s own toolbar event — pure ABAP, no generator.

ALV toolbar code, `STATUS_READ` / `STATUS_GENERATE` diagnostics and the troubleshooting table:
[`references/TOOLBAR_AND_TROUBLESHOOTING.md`](references/TOOLBAR_AND_TROUBLESHOOTING.md).

## Safety / scope

- **DEV systems only (sandbox or customer DEV); never QA or production.** The engine
  refuses every writing mode (`WRITE`, `DELETE`, `STATUS_GENERATE`, `INSTALL`) on a
  connection whose tier is not DEV or that is read-only; `sap-adt-readonly` does not offer
  this tool at all.
- **Customer namespace only** — writing modes refuse a program outside Z/Y. The one exception is
  the main program of a Z/Y function group, `SAPL<group>` (it starts with S, the group is what
  decides): `SAPLZND_FG_DEMO` is allowed, `SAPLSPO1` and `SAPMV45A` are not. For such a
  program the group must exist in TADIR (`R3TR FUGR`), the request is chosen for the group (a main
  program has no `PROG` row of its own) and the master language is read from the group's row.
  The same program is open by every route: `DOCKING`/`CONTAINER`, `LAYOUT`, `READ`, `DELETE`,
  `STATUS_READ`, `STATUS_GENERATE` and the command line. An include of the group (`LZND_FG_DEMOTOP`)
  is still refused.
- **A function group's main program gets its GUI status like any program** (NS4, 2026-12-15). SAP's
  `RS_CUA_INTERNAL_WRITE` refuses `tr_key-obj_type = PROG` for a function pool (`TRDIR-SUBC F`), so
  the generators write its CUA under `FUGR` and the group's name; `DOCKING`/`CONTAINER` give
  `STAT<n>` and `TIT<n>` there too, and the CUA is the ordinary one.
  **A generator installed before that change still passes `PROG`:** the screen is written, the status
  is not, and the answer is `status_not_written` (`screen_written: true`, `status rc=2`). The
  generators are installed per system: `CHECK` shows `same_as_kit: false`, `INSTALL` with
  `recreate: true` updates them (an FM somebody extended is refused); or maintain the status in SE41.
- A `guardrail_violation` (`GR_READONLY` / `GR_TIER` / `GR_NAMESPACE`) is not a fault to
  work around: stop and tell the user.
- **Transports** — never fabricate. Run `adt_list_transports` (`sap-adt`) and ask the
  user, exactly as for every other write operation.
- **SAP API Policy v1.1 (May 2026)** — this plugin carries the policy notice (Q33–34); the
  SOAP-RFC channel is within that same already-warned posture.
