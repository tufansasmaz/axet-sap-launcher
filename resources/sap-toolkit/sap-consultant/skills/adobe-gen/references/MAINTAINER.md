# Maintainer tools (not for an agent)

`scripts/generate_adobe.py` and `scripts/render_form.py` each open **their own SAP session**
from the project's connection file, and so does screen-gen's `scripts/bootstrap_fm.py`. A role
agent may not run them (its only SAP command is `adt_call.py`); they are for the kit's
maintainer at a terminal: CI, a system without a running engine, installing a generator under
another name or into a transportable package, and `--force` over a generator that was extended
on a system. Each asks the engine's write gate (`guardrails.write_refusal`) before a writing
mode, as the engine does.

```bash
py scripts/generate_adobe.py --interface ZPM001_IF_ORDER --form ZPM001_AF_ORDER --mode STATUS --cwd "C:\project"
py scripts/render_form.py --form ZPM001_AF_ORDER --param IS_HDR:ZPM001_S_HDR --values "AUFNR=4711" --out order.pdf --xdp order.xdp --cwd "C:\project"
py ../screen-gen/scripts/bootstrap_fm.py --fm-name ZND_FM_ADOBE_GEN --fg-name ZND_FG_AUTO_GEN --source-file bootstrap/ZND_FM_ADOBE_GEN.func.abap --description "Adobe Form/Interface generator (RFC)" --cwd "C:\project"
```

| Command line | Engine argument (`adt_generate_adobe`) |
|---|---|
| `--interface`, `--form`, `--devclass`, `--transport`, `--language`, `--if-text`, `--form-text`, `--template`, `--mode`, `--layout-type`, `--fm-name` | `interface`, `form`, `devclass`, `transport`, `language`, `if_text`, `form_text`, `template`, `mode`, `layout_type`, `fm_name` |
| `--param1 NAME:TYPE`, `--param2 NAME:TYPE` | `param1_name` + `param1_type`, `param2_name` + `param2_type` |
| `--layout-file` with `SET_LAYOUT` | `layout_file` (linted, refused on an error; `lint`, `locale`) or `layout_base64` |
| `--layout-file` with `GET_LAYOUT` | `layout_out` (an `.xdp` in the project) |
| `xdp_lint.py <file> --locale` | run inside `SET_LAYOUT`; the script itself reads a file only and may still be run |
| `render_form.py --form --param --values --param2 --values2 --country --out --xdp --min-bytes` | `mode` `RENDER`: `form`, `param1_*`, `values`, `param2_*`, `values2`, `country`, `pdf_out`, `layout_file`, `min_bytes` |
| `bootstrap_fm.py` (install, update) | `mode` `CHECK` / `INSTALL` (+ `recreate`); `--force`, `--package`, `--transport` have no engine form |

`bootstrap_fm.py` run again UPDATES the FM in place, but first compares `IV_MODE` values: if the
system's FM handles a mode the bundled source lacks (someone extended it there), it stops and
names them; `--force` overwrites anyway. The engine's `INSTALL` never overwrites such an FM.

## Files

- `scripts/adobe_tool.py` — what the engine's `adt_generate_adobe` runs: argument validation,
  file rules, the lint before `SET_LAYOUT`, `RENDER`, `CHECK`/`INSTALL` (screen-gen's
  `screen_tool.generator_status` / `install_generators` with the Adobe FMs).
- `scripts/generate_adobe.py` — the SOAP-RFC core the engine imports; also the command line.
- `scripts/render_form.py`, `scripts/render_pdf_check.py` — the render call and the PDF verdict
  (`assess`), shared by the engine and the command lines.
- `scripts/xdp_lint.py` — the layout rules.
- `bootstrap/ZND_FM_ADOBE_GEN.func.abap`, `ZND_FM_ADOBE_CTX.func.abap` (group `ZND_FG_AUTO_GEN`),
  `ZND_FM_FORM_PDF.func.abap` (group `ZND_FG_FORM_TOOLS`), `blank.xdp`.

`add_task` (mode `WRITE`) is the engine's own argument, not the generator's: a new form in a colleague's
request opens the user's task there after the yes. See sap-adt `references/TRANSPORTS.md`.
