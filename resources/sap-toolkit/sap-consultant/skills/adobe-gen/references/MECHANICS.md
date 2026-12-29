# adobe-gen — how it works and why each rule exists

Read when a step misbehaves, before changing the generator FM, or when you need the reason
behind a rule in `../SKILL.md`. The full diagnosis record is `worked-example.md`.

## Apparent success vs reality

ADT cannot display SFPI/SFPF, so the only real verification is asking the same API what it
stored. While this skill was built, apparent success differed from reality five times:

| Reported | Reality | Caught by |
|---|---|---|
| "created and activated" | `state = I` (inactive) | `STATUS` |
| "layout written" | layout unchanged | `GET_LAYOUT` |
| "parameters added" | Context tab empty | `GET_PARAMS` + user's screenshot |
| `STATUS`: "context/interface compatible" | a field added to a DDIC structure is in the interface and NOT in the context; the layout prints it empty and nothing errors | `STATUS` **since 15.11.2026** — before that it compared top-level names only |
| `STATUS`: "context/interface compatible" | every field twice in the context; ADS returned an EMPTY page, static text included | **rendering the form** and looking at the PDF |
| "layout uploaded" | ADS kept serving the OLD design from its template cache | a fresh uuid on every upload, then a render |

New fields on a populated context, measured end to end on NS4 15.11.2026: the old FM answered
*uyumlu* with 14 fields missing; the new one named all 14, `ZND_FM_ADOBE_CTX` added and
activated them, STATUS then agreed.

## Why SOAP-RFC, not classrun

The `CL_FP_WB_*` APIs need a **dialog context**. From an ADT class run they fail with
`400 "Session Timed Out"` — the same trap as screen-gen. So an **RFC-enabled** wrapper FM
(default `ZND_FM_ADOBE_GEN`) is called over `/sap/bc/soap/rfc`.

```
adt_generate_adobe --> POST /sap/bc/soap/rfc --> ZND_FM_ADOBE_GEN (RFC)
                                                  |
                        cl_fp_interface=>create ──┤ in memory only
                        cl_fp_wb_interface=>create│
                                        ->save( ) │ <-- WITHOUT THIS NOTHING IS WRITTEN
                        cl_fp_wb_helper=>interface_activate( )
```

**`CREATE` does not persist.** It builds an in-memory object in `INSERT` mode, state
INACTIVE. `SAVE( )` is what writes it — verified by reading `CL_FP_WB_INTERFACE=>CREATE`'s body.

### Activation: `CL_FP_WB_HELPER`, nothing else

SOAP-RFC gives a dialog context but **not a window system**, so the workbench's normal
activation dies sending a dynpro (`Sending of dynpro SAPLSEWORKINGAREA 0205 not possible`).
`RS_WORKING_OBJECT_ACTIVATE` with `UI_DECOUPLED='X'` ("dark mode") **returns `EV_RC=0` and
leaves the object inactive** — the origin of "reported active, SFP shows inactive". The real
answer is **`CL_FP_WB_HELPER=>INTERFACE_ACTIVATE` / `FORM_ACTIVATE`**: a global friend of both
objects with public, dialog-free wrappers calling `LOAD_INTERNAL(...)->INT_ACTIVATE()`.
Undocumented — found by reading the source (worked-example §1–2).

Every activation that leaves the form consistent (`SET_LAYOUT`, `SYNC_CONTEXT`) is followed by
`CL_FP_WB_FORM=>GENERATE`, so the callable `/1BCDWB/…` module exists and matches the context.
A generate failure is reported as a note, not an error — when in doubt, check the generated
FM's signature in `FUPARAREF`.

## A form with NO layout cannot be activated

SAP will not activate a form without a layout, and the error names nothing useful
(`Nesne verilerini dönüştürme sırasında hata`, from `SAVE_OBJECT`'s `CALL TRANSFORMATION`).
That produced two illusions: "template-free create is impossible", and always copying
`template` (which drags the template's context along). Diagnosis: worked-example §9.1.
Fixed by `bootstrap/blank.xdp` (653-byte A4 XFA subform), applied automatically on a `WRITE`
without `template`.

## The layout

`IF_FP_LAYOUT` carries both `GET_LAYOUT_DATA` and `SET_LAYOUT_DATA` (an earlier version of the
skill claimed read-only — wrong, worked-example §3):

```
CL_FP_WB_FORM=>LOAD(i_dark=X) -> GET_OBJECT -> downcast IF_FP_FORM
  -> GET_LAYOUT -> GET/SET_LAYOUT_DATA (xstring) -> SAVE -> FORM_ACTIVATE
```

**The XDP is not the whole layout.** `FPLAYOUT.TYPE` is a separate field and
`SET_LAYOUT_DATA` does not touch it. Empty means *Unknown*: the form works until someone saves
in SFP and gets **FPUIFB101 "Layout type 'Unknown' is no longer valid"**. Valid: **`S`
Standard** (default here), `Z` ZCI, `A` xACF. `SET_LAYOUT` writes it every time;
`SET_LAYOUT_TYPE` repairs an older form; `STATUS` warns when it is empty.

An XDP travels **base64** (`CL_HTTP_UTILITY=>ENCODE_X_BASE64` ↔ Python `base64`). The round
trip grows (SAP adds XLIFF ids); identical byte counts would be the suspicious result.

ADS caches a template by the XDP root's `uuid`; `SET_LAYOUT` writes a fresh one each time. An
XDP uploaded by another route needs a new uuid and timeStamp.

## SYNC_CONTEXT

Interface parameters and the layout are independent of the form's context tree. SFP builds
the tree on *"Get from Interface"*; the API chain never does. `SYNC_CONTEXT` walks the
parameter types with RTTI:

- structure → `CREATE_STRUCTURE` + one `CREATE_DATA` per component
- table → `CREATE_LOOP`, then **`GET_LOOP_DATA( )`**, and the fields hang off *that*.
  Attaching them to the loop node raises `OBJECT_NOT_IN_A_FORM`.

### The callable FM is generated from the CONTEXT

SAP takes the generated form FM's signature from **the form's context tree**, not the
interface. **`template`** makes them drift: a copied form keeps the template's context, the
generated FM expects the old structure/names, and the caller dies with
`CALL_FUNCTION_CONFLICT_TYPE`. `STATUS` reports it:

```
context/interface uyumlu [IS_HDR][IT_ITEM].
UYARI: context ile interface UYUSMUYOR - context [IS_HDR][IT_OPS], interface [IS_HDR][IT_ITEM] …
```

### Why it works only once, on an empty context

Activation re-loads the form with delayed loading, and `SAVE_OBJECT` writes the **raw context
blob from the database** back over what was just saved (the `m_context_raw` ELSE branch,
worked-example §9.2). Saving through the same instance wants a window system. An empty context
escapes because `m_context_raw` is initial — so the mode refuses a populated one with `EV_RC=4`.

`ZND_FM_ADOBE_CTX` avoids this for NEW fields: the static `CL_FP_WB_FORM=>ACTIVATE` loads the
inactive version without delayed loading. Details: `context-new-fields.md`.

### Duplicated nodes

`Düğüm adı AUFNR benzersiz değil`, SFP refusing the layout, ADS returning an empty page. Two
causes: (1) `SYNC_CONTEXT` ran more than once on a populated context; (2) a single run on an
empty context doubled a structure's fields (DEV system: 11 fields written, 22 nodes read back)
because `create_structure`/`create_loop` open DDIC components themselves and the old code added
each again with `create_data`. The generator now counts existing children and skips its
`create_data` loop when there are any, for a structure, a loop's data node, both slots.
`GET_CONTEXT` lists only two levels (a loop shows `DATA`, not its fields) and `STATUS` does not
look for repeated names — read SFP's Context tab, or render.

## The base XDP and SFP

A hand-written layout has no data schema (`dataDescription`); bound fields may then render
empty. Whether `GET_LAYOUT` after `SYNC_CONTEXT` already carries the schema was not measured;
the lint and the render decide. Asking for SFP: only when the lint warns, the render shows the
bound fields empty and `GET_LAYOUT` has no schema — the developer opens the form in SFP once and
saves it (that is how SFP writes the schema), then `GET_LAYOUT` again and derive every later
version from that file, changing only `<template>`.

## The render FM

No `RENDER_TEST` mode inside the generator: it would be new, uncompiled ABAP in the FM every
call depends on. The render is its own FM, `ZND_FM_FORM_PDF`, in its own function group
`ZND_FG_FORM_TOOLS` (installed on first use, $TMP). Taken from a colleague's copy on a customer
DEV system (2026), extended with the second parameter and DOCPARAMS country; measured on NS4
15.11.2026: a header field and two table rows in, 5.4 KB PDF, the bound value and all three
layout labels in its text. Only Z/Y forms; it writes nothing.

## Two SAP quirks

- **Explicit `CONV` at every type boundary.** `FPNAME` vs `E071-OBJ_NAME` vs `FPFIELD` vs
  `FPNODENAME` do not resolve implicitly across SOAP-RFC parameters.
- **`<tag/>` and `<tag></tag>` are not equivalent** to SAP's ADT XML parser. A self-closing
  empty element made a table-type PUT fail with *"System expected the element …"*.
