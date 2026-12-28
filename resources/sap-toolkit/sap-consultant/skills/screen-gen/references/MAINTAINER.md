# Maintainer tools (not for an agent)

`scripts/generate_screen.py` and `scripts/bootstrap_fm.py` each open **their own SAP
session** from the project's connection file. A role agent may not run them (its only SAP
command is `adt_call.py`); they are for the kit's maintainer at a terminal: CI, a system
without a running engine, installing a generator under another name or into a transportable
package, and `--force` over a generator that was extended on a system.

```bash
py scripts/generate_screen.py --program ZAI_P_LIST --dynpro 0100 --mode READ --cwd "C:\project"
py scripts/bootstrap_fm.py --source-file bootstrap/ZND_FM_SCREEN_GEN.func.abap --fm-name ZND_FM_SCREEN_GEN --fg-name ZND_FG_AUTO_GEN --cwd "C:\project"
```

| Command-line flag | Engine argument |
|---|---|
| `--program`, `--dynpro`, `--title`, `--screen-type`, `--cc-name`, `--mode`, `--recreate`, `--transport`, `--language`, `--fm-name`, `--fields-fm-name`, `--lines`, `--columns` | the same name with `_` |
| `--layout-file` | `layout_file` (inside the project) or `layout` |
| `--subscreen` | `subscreen` |
| `--add-button --button-mode READ` / `GENERATE` | `mode` `STATUS_READ` / `STATUS_GENERATE` (+ `status`) |
| `--add-button` (write), `--modal`, `--button-code`, `--button-text`, `--button-icon` | none: not working, not offered |
| `--no-verify` | none: the engine always reads back |
| `bootstrap_fm.py` (install, update), `--force` | `mode` `CHECK` / `INSTALL` (+ `recreate`); `--force` has no engine form |

`bootstrap_fm.py` run again UPDATES the FM in place, but first compares `IV_MODE` values: if
the system's FM handles a mode the bundled source lacks (someone extended it there), it stops
and names them; `--force` overwrites anyway. The engine's `INSTALL` with `recreate` is more
lenient on one point: a mode the kit retired on purpose (`RETIRED_MODES` in `screen_tool.py`:
`WRITE` of `ZND_FM_SCREEN_FIELDS`) does not block it. This script does not know that list, so on
a system that still has the previous `ZND_FM_SCREEN_FIELDS` it stops at `WRITE` and wants `--force`.

## Files

- `scripts/screen_tool.py` — what the engine's `adt_generate_screen` runs: argument
  validation, the modes, the generator check/install.
- `scripts/generate_screen.py` — the SOAP-RFC core the engine imports.
- `scripts/bootstrap_fm.py` — the generator installer the engine imports.
- `bootstrap/ZND_FM_SCREEN_GEN.func.abap` — the screen + GUI status FM.
- `bootstrap/ZND_FM_ADD_CUA_BUTTON.func.abap` — the CUA FM behind `STATUS_READ` and
  `STATUS_GENERATE`. Its WRITE mode does not produce a visible button.
- `bootstrap/ZND_FM_SCREEN_FIELDS.func.abap` — the free-layout FM (`LAYOUT`; it also reads and
  deletes a `FIELDS` screen). The generator before this version was proven on NS4 2026-09-03
  against `ZOO031_P_PURCHASE_ORDER`/0100, 12 pairs; this version has not been run on a system
  in this repository yet.

## Why the install needs no SE37 step

ADT cannot set the Remote-Enabled flag — it rejects `processingType` as a create attribute —
which is why this used to cost one manual click per system. SAP's own
**`RPY_FUNCTIONMODULE_INSERT`** ships remote-enabled everywhere and takes a `REMOTE_CALL`
flag, so the generator installs itself over the same SOAP-RFC channel it will then be called
on. No bootstrap paradox: the FM doing the bootstrapping is SAP's. Measured on DS4:
`TFDIR-FMODE = R` immediately after the call.
