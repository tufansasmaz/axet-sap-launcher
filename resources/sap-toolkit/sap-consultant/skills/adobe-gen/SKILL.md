---
name: adobe-gen
description: >
  Build Adobe Forms (SFPF) and Adobe Interfaces (SFPI) WITHOUT SFP — create, activate,
  add interface parameters, upload the XDP layout, sync the form's context tree and
  render the form to a PDF, via RFC-enabled FMs over the SOAP-RFC channel. ADT does not
  know these object types at all: they are absent from its supported type list, so
  create, read and write all fail there. Use when a development needs a print/output
  form, a form interface, or an interface+form pair in a customer package — and when an
  existing one must be inspected, since ADT cannot show it either.
  Triggers: Adobe Form, Adobe Interface, SFP, SFPF, SFPI, PDF form, print form,
  form interface, XDP, layout, form context, çıktı formu, form arayüzü, Adobe formu,
  fatura çıktısı, PDF çıktı, form bağlamı.
allowed-tools: Bash(py:*), Read, Write, Edit, Grep, Glob
---

# Adobe Form + Interface Generator

> **NTT Studio uyarlaması — MCP ve `adt_call.py` yok, HTTP var.** `adt_generate_adobe` yerel ADT
> kapısından çağrılır: `POST $ABAP_HTTP_URL/tool/adt_generate_adobe` (yoksa `http://127.0.0.1:8787`),
> `Authorization: Bearer $ABAP_HTTP_TOKEN`. Aşağıdaki `py <ADT>/adt_call.py adt_generate_adobe '<json>'`
> satırları aynı JSON gövdeyle bu istek demek. Araç yalnız teknik danışman + DEV'de var; yazan her
> mod (WRITE, SET_*, SYNC_CONTEXT, DELETE, INSTALL) NTT Studio'da onay penceresi açar, okuyanlar
> (READ, STATUS, GET_*, CHECK, RENDER) açmaz. `generate_adobe.py` / `render_form.py`'yi kendin çalıştırma.

**ADT cannot touch these objects** (`SFPF`/`SFPI` are not in its type list; a try gives 404).
SAP's own workbench API (package **`SAFPAPI`**), which SFP itself drives, can — this skill
wraps it in an RFC-enabled FM (default **`ZND_FM_ADOBE_GEN`**) called over SOAP-RFC, because
the `CL_FP_WB_*` APIs need a dialog context that an ADT class run does not have. Every call
goes through the `sap-adt` engine tool **`adt_generate_adobe`**, on the engine's one SAP session:

```bash
py <ADT>/adt_call.py adt_generate_adobe '{"interface": "ZPM001_IF_ORDER", "form": "ZPM001_AF_ORDER", "mode": "STATUS"}'
```

`<ADT>` is the `SCRIPTS_DIR` of the installed `sap-adt` skill. Never start a script of this
skill that talks to SAP yourself (`generate_adobe.py`, `render_form.py`): they open their own
SAP session and are maintainer tools — [`references/MAINTAINER.md`](references/MAINTAINER.md).
A long argument object goes in a file under `.axet-code/tmp/` and is passed as
`@.axet-code/tmp/<file>.json`. Why each step is built the way it is:
[`references/MECHANICS.md`](references/MECHANICS.md). First time, or stuck:
[`references/worked-example.md`](references/worked-example.md), one form built end to end
with every wrong turn.

## The rule that governs everything here

> **Never believe a success message. Read the object back.**

ADT cannot display SFPI/SFPF, so the only verification is asking the same API what it stored.
Apparent success differed from reality five times while this was built (the table is in
MECHANICS). That is why the diagnostic modes ship in production instead of being deleted after
the bug. Use them. After any WRITE or SET_PARAMS, run mode `STATUS`.

**After any change to a DDIC type the interface uses** — not only after a WRITE — run `STATUS`
too: a field added to the structure is taken by the interface and not by the form's context,
and the form prints it empty without an error. STATUS names what is missing; the repair is
`ZND_FM_ADOBE_CTX` ([`references/context-new-fields.md`](references/context-new-fields.md)):

```bash
py <ADT>/adt_call.py adt_generate_adobe '{"form": "<FORM>", "mode": "SYNC_CONTEXT", "fm_name": "ZND_FM_ADOBE_CTX", "param1_name": "IS_HEADER", "transport": "<REQUEST>"}'
# STATUS again -> "context/interface uyumlu ... (alan duzeyinde de)"
```

It only adds: stale, renamed or duplicated nodes are still the manual repair below.

**`STATUS` reads the objects; it does not run them. A form is done when it has been rendered through
ADS and the PDF looked at** — mode `RENDER` fills the parameters with test values, runs the form
through ADS in one RFC call (`ZND_FM_FORM_PDF`, no printer, no classrun), writes the PDF and says
whether ADS drew anything (empty layout ≈ 4600 bytes; one filled page ≈ 11 KB) and, with
`layout_file`, whether it is YOUR layout. For what it cannot fill (a deep structure, a third
parameter) see `references/render_test.abap` (a classrun the developer runs in ADT) and
`scripts/render_pdf_check.py` on its saved output (local, no SAP).

## Modes

| Mode | Does |
|---|---|
| `WRITE` | create interface + form, activate both (no `template`: `bootstrap/blank.xdp` is applied, since SAP will not activate a form without a layout) |
| `READ` | existence, in SAP's own words |
| `DELETE` | form then interface (dependency order) |
| `DEQUEUE_DELETE` | release this session's lock on both, then `DELETE` |
| `SET_LAYOUT` | upload `layout_file` (lint first, a fresh root uuid, layout type `S` default) |
| `SET_LAYOUT_TYPE` | fix only the layout type (FPUIFB101 *"Layout type 'Unknown'"*), XDP untouched |
| `GET_LAYOUT` | download the XDP to `layout_out` |
| `SET_PARAMS` | add up to two import parameters; the others stay |
| `SYNC_CONTEXT` | build the form's context tree — **empty context only** |
| `RENDER` | test values in, the PDF out to `pdf_out`, judged; stores nothing |

**Verification** — `STATUS` (real A/I state, layout type, context/interface comparison) ·
`GET_PARAMS` · `GET_CONTEXT` · `RTTI_DEBUG` (a DDIC type's runtime kind and row type, `param1_type`).

## Installation: none — it installs itself

On the first call against a system without it, the engine installs **`ZND_FM_ADOBE_GEN`**
(function group **`ZND_FG_AUTO_GEN`**, shared with screen-gen) into **`$TMP`**, already
Remote-Enabled, and retries — no SE37 step, no transport, cleanup is a SE37 delete. The same
happens for `ZND_FM_ADOBE_CTX` and for the render FM `ZND_FM_FORM_PDF` (own group
`ZND_FG_FORM_TOOLS`). The install is a tool, not one of the task's objects: "every object in
package X" does not forbid it — continue and name the FM in the final report.

```bash
py <ADT>/adt_call.py adt_generate_adobe '{"mode": "CHECK"}'
py <ADT>/adt_call.py adt_generate_adobe '{"mode": "INSTALL", "recreate": true}'
```

> **An FM installed before a fix still has the bug** (the duplicated-node fix, the field-level
> `STATUS` of 15.11.2026). A generator is installed only when it is MISSING, so a system that
> already has `ZND_FM_ADOBE_GEN` keeps the old one and says nothing. `CHECK` shows it
> (`differs_from_kit`); **updating it is one call:** `INSTALL` with `"recreate": true` pushes
> the bundled source over the existing FM and activates it.
>
> **It refuses to overwrite a local fork.** Before pushing, it lists every `IV_MODE` value the
> system's FM handles and the bundled source does not; any → it stops and names them. Take the
> modes into the kit first, or ask the kit's maintainer.
>
> Never delete the **function group** `ZND_FG_AUTO_GEN` — screen-gen shares it. After updating,
> confirm that `STATUS` says `(alan duzeyinde de)`.

## Use

Ask the developer the standard three questions first — the API takes package and transport
as parameters, so guessing them writes to the wrong place:
**which module · which package · which request.**

```bash
# 1. objects
py <ADT>/adt_call.py adt_generate_adobe '{"interface": "ZPM001_IF_ORDER", "form": "ZPM001_AF_ORDER", "devclass": "ZPM001", "transport": "DS4K900067"}'

# 2. interface parameters, then the context tree they feed
py <ADT>/adt_call.py adt_generate_adobe '{"interface": "ZPM001_IF_ORDER", "mode": "SET_PARAMS", "param1_name": "IS_HDR", "param1_type": "ZPM001_S_HDR", "param2_name": "IT_OPS", "param2_type": "ZPM001_TT_OP", "transport": "DS4K900067"}'
py <ADT>/adt_call.py adt_generate_adobe '{"interface": "ZPM001_IF_ORDER", "form": "ZPM001_AF_ORDER", "mode": "SYNC_CONTEXT", "param1_name": "IS_HDR", "param1_type": "ZPM001_S_HDR", "param2_name": "IT_OPS", "param2_type": "ZPM001_TT_OP", "transport": "DS4K900067"}'

# 3. layout -- linted on the way: ADS renders some broken layouts without an error
py <ADT>/adt_call.py adt_generate_adobe '{"form": "ZPM001_AF_ORDER", "mode": "SET_LAYOUT", "layout_file": "work/order.xdp", "locale": "tr_TR", "transport": "DS4K900067"}'

# 4. ALWAYS verify
py <ADT>/adt_call.py adt_generate_adobe '{"interface": "ZPM001_IF_ORDER", "form": "ZPM001_AF_ORDER", "mode": "STATUS"}'

# 5. render it (the real test): test values in, the PDF out, judged
py <ADT>/adt_call.py adt_generate_adobe '{"form": "ZPM001_AF_ORDER", "mode": "RENDER", "param1_name": "IS_HDR", "param1_type": "ZPM001_S_HDR", "values": "AUFNR=4711|KTEXT=Pompa bakimi", "param2_name": "IT_OPS", "param2_type": "ZPM001_TT_OP", "values2": "VORNR=0010|LTXA1=Sok#VORNR=0020|LTXA1=Tak", "pdf_out": "work/order.pdf", "layout_file": "work/order.xdp"}'
#   table rows are separated by '#'; a field the type does not have is NAMED, never dropped silently
#   ok=false + render_empty / render_wrong_document = looks empty OR is ANOTHER form
```

Order matters: `WRITE` → `SET_PARAMS` → `SYNC_CONTEXT` → layout → `SET_LAYOUT` → `RENDER` → `STATUS`.

**The lint.** `SET_LAYOUT` runs the XDP rules (`scripts/xdp_lint.py`, also runnable on its own:
`py scripts/xdp_lint.py work/order.xdp --locale tr_TR`, no SAP) and **refuses the upload on an
error** — nothing is sent; fix the XDP. Warnings come back in `lint.findings`; read them.
`"lint": false` uploads anyway — only when the developer says the finding is wrong.

**Always pass `layout_file` to `RENDER` with the layout you uploaded.** A healthy-sized PDF can
still be a different form: ADS caches a template by the root `uuid`. The labels of your layout
are looked for in the PDF text: none found is `WRONG DOCUMENT` — upload again (a fresh uuid is
written on every `SET_LAYOUT`) and render again. If it says `IDENTITY NOT CHECKED` (no
`pypdf`/`pymupdf`), open the PDF and confirm the headings are yours before telling the developer
it is done. Never report "rendered" on size alone.

A program calling the form must pass `/1BCDWB/DOCPARAMS`
(`VALUE sfpdocparams( langu = sy-langu country = 'TR' )`), or the PDF comes out empty.

**SFP only when needed.** A hand-written layout has no data schema (`dataDescription`) and its
bound fields may render empty; the lint warns `data-schema`. After `SYNC_CONTEXT`, `GET_LAYOUT`
with `layout_out` — the answer says `has_data_schema`; if true, derive from that file. Ask the
developer to open and save the form in SFP once only when the lint warns, the render shows bound
fields empty and `GET_LAYOUT` has no schema — and SAY WHY (that is how SFP writes the schema);
then `GET_LAYOUT` again and derive every later version from it, changing only `<template>`.

Changing the layout does not need
a new form. `DELETE` always removes the interface too: to delete only the form, pass an interface
name that does not exist (the form goes, the interface step reports "does not exist").
Layout patterns that held up, and five layout traps: [`references/design-pattern.md`](references/design-pattern.md).

### The context: build it once, at creation

- The form's generated FM takes its signature from the **context**, not the interface. Copying
  `template` keeps the template's context; pointed at another interface, the caller dies with
  `CALL_FUNCTION_CONFLICT_TYPE`. Copy a template only when you want its design; `STATUS` shows a
  mismatch.
- `SYNC_CONTEXT` works **once, on an empty context**; a populated one is refused (`EV_RC=4`, an
  SAP limit). **To fix an existing context, delete the nodes in SFP's Context tab and press "Get
  from Interface".** Run `GET_CONTEXT` first to see what is there.
- Duplicated nodes (`Düğüm adı X benzersiz değil`, empty PDF) — `STATUS` never detects
  duplicates and `GET_CONTEXT` does not show loop fields; render, or read SFP's Context tab.
  Repair is the same manual step.

## Copy to another system or name

Whole, with all parameters and code: [`references/COPY.md`](references/COPY.md).

## Naming

Corporate standard (`ts-generator/references/NAMING_STANDARD.md`, rows 29–30):
`<Prefix1><Module><PkgNo>_<Prefix2>_<Description>`, max 30 characters — Adobe Form `AF`
(`ZSD001_AF_INVOICE`), Adobe Interface `IF` (`ZSD001_IF_INVOICE`).

> ⚠ `IF` here is **Adobe Interface**, in the middle of the name. An ABAP interface class is
> `ZIF_…` with the prefix at the front. Do not conflate them.

A TS never carries a concrete package (standard §1.2) — it writes `<ZPKG>`, resolved by the
three questions above when work starts.

## Results and troubleshooting

`EV_RC=0` done · `EV_RC=4` already existed and was **left untouched** · `EV_RC=8` failed (read
`EV_MESSAGE`). `bad_args` = refused before anything was sent (the message names the argument).
A generate failure is reported as a note, not an error: a "generate" note in the answer is a
failure — check the generated FM's signature in `FUPARAREF`.
Every symptom with its fix: [`references/TROUBLESHOOTING.md`](references/TROUBLESHOOTING.md).

## Boundaries

- **DEV only.** The engine refuses every writing mode (`WRITE`, `DELETE`, `DEQUEUE_DELETE`,
  `SET_LAYOUT`, `SET_LAYOUT_TYPE`, `SET_PARAMS`, `SYNC_CONTEXT`, `INSTALL`) on a read-only or
  non-DEV connection; a read there never installs a missing FM.
- Customer namespace only (`Z`, `Y`, `/`) — enforced before the call; `RENDER` runs Z/Y forms only.
- **Never fabricate a request** — run `adt_list_transports` (`sap-adt`) and ask. Without
  `transport`, mode `WRITE` into a package that records changes takes the session pin or is
  refused (`NoTransportResolved`); the other writing modes take the request that holds the
  form/interface, then the pin, else are refused.
- Files (`layout_file`, `layout_out`, `pdf_out`) stay inside the project folder, no dot-folder
  except `.axet-code/tmp/`.
- `SET_PARAMS` / `SYNC_CONTEXT` take two parameter slots, not an arbitrary list — enough
  for the common header-structure + item-table pair.
- Designing the layout is still human work; this skill moves an existing `.xdp` in and out.
- The render FM `ZND_FM_FORM_PDF` renders only Z/Y forms and writes nothing.
- **A stuck lock on a form or interface** (`DELETE basarisiz` naming a lock): mode `DEQUEUE_DELETE`
  releases a lock THIS session holds before deleting. A lock left by another session (an SFP
  window, a crashed call) is not released by it; list and release your own locks with
  `sap-lock-release`.
