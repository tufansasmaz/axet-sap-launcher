# LAYOUT screens — formats, examples, read-back

Detail for the field-bearing screen type of `adt_generate_screen`. The rules an agent
follows on every run stay in `../SKILL.md`; this file is the format and the evidence.

## A label/value detail screen is a LAYOUT

The old `FIELDS` type (`fields`: `label;FIELDNAME;length[;in]`, `buttons`) put a caption in
column 3 and its value in column 30, one pair per line, and nothing could change that. The
generator FM no longer lays anything out: **every line, column and length comes from the
caller**. `screen_type` `FIELDS` is therefore refused before anything is sent (`bad_args`);
`mode` `READ` and `DELETE` still work for a FIELDS screen that exists.

The popup behind a double-click on an ALV row, written as a LAYOUT. A caption is a `TEXT`
row, its field a `TEMPL` row (`O` output only, `I` input), a button a `PUSH` row; a name of
`-` becomes `LBL<n>` / `BTN<n>`. Where the value goes is yours to choose — move it right when
a caption is longer, and add `KEY=VALUE` attributes where a field needs them.

```
TEXT;-;Satınalma Siparişi;3;3
TEMPL;GS_DETAIL-EBELN;3;30;12;12;O
TEXT;-;Kalem;4;3
TEMPL;GS_DETAIL-EBELP;4;30;6;6;O
TEXT;-;Tedarikçi;5;3
TEMPL;GS_DETAIL-LIFNR;5;30;12;12;O
TEXT;-;Malzeme;6;3
TEMPL;GV_MATNR;6;30;18;18;I;REQU_ENTRY=O
PUSH;-;CHECK;Check;8;3
```

```bash
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZOO031_P_PURCHASE_ORDER", "dynpro": "0100", "screen_type": "LAYOUT", "layout_file": ".axet-code/tmp/screen_0100.txt", "title": "Satınalma Siparişi Detayı", "recreate": true, "transport": "<REQ>"}'
```

On click of a `PUSH` row PAI gets its OK code (`CASE sy-ucomm. WHEN 'CHECK'.`).

Why the screen writes no GUI status / titlebar: a detail screen gets its layout re-generated
many times while it is tuned, and rewriting `STAT`/`TIT` each time is churn.

## Installing the generator on a system that has an older one

A system installed before this version has a `ZND_FM_SCREEN_FIELDS` that still handles the
plain `WRITE` mode. The kit retired that mode on purpose (`RETIRED_MODES` in
`scripts/screen_tool.py`), so the previous FM is recognised as the kit's own older version and
`adt_generate_screen` with `mode` `INSTALL` and `recreate: true` replaces it:

```bash
py <ADT>/adt_call.py adt_generate_screen '{"mode": "INSTALL", "recreate": true}'
```

The answer says `replaced the previous version, which handled WRITE (retired on purpose)`.
A mode somebody ELSE added to the FM on that system (anything besides `WRITE`) still blocks
the update, so that work is never overwritten; only the maintainer's
`scripts/bootstrap_fm.py --source-file bootstrap/ZND_FM_SCREEN_FIELDS.func.abap --fm-name ZND_FM_SCREEN_FIELDS --fg-name ZND_FG_AUTO_GEN --force --cwd <project>`
does that (see `MAINTAINER.md`).

Until a system is updated its old FM takes the plain `WRITE_FULL` rows of a LAYOUT but not
the `KEY=VALUE` columns or the `-` names. A LAYOUT that uses them is refused before anything
is sent (`bad_args`, "update the generator first"); a plain LAYOUT is written as before. If the
installed FM's source cannot be read nothing is refused here.

## LAYOUT — free layout, one element per line

When the screen is not a column of label/value pairs — a selection dialog with a frame, a
radio group, a checkbox, an input field, a button and a custom control for a list — write each
element where it goes, one per line, `;` between columns (a title may contain a comma; `#`
starts a comment). Pass it as `layout` (list of lines) or `layout_file` (a file inside the
project folder, not a dot-file; `.axet-code/tmp/` is allowed) — one of the two.

```
FRAME;FR_SECIM;Seçim kriterleri;1;2;70;6     # name;title;line;col[;len[;height]]
RADIO;GV_R1;2;4;RG1                          # name;line;col;group
TEXT;T_R1;Tüm kayıtlar;2;7                   # name;text;line;col
CHECK;GV_CB;4;4                              # name;line;col
TEMPL;GV_MATNR;8;20;18;18;I                  # name;line;col;len[;vislen[;I|O]]  (O = output only, default)
PUSH;BT_ARA;ARA;Ara;10;2;10                  # name;fcode;text;line;col[;len]
CUST;CC_LISTE;12;2;8;70                      # name;line;col;height;len  (a container for ALV)
```

```bash
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZMM013_P_CHECK", "dynpro": "0200", "screen_type": "LAYOUT", "layout_file": "work/screen_0200.txt", "recreate": true, "transport": "<REQ>"}'
```

### Attributes: `KEY=VALUE` columns

Any row can end with `KEY=VALUE` columns. `KEY` is a component name of the screen field
structure `RPY_DYFATC`, so an attribute needs no code change in the FM:

```
TEMPL;GV_MATNR;8;20;18;18;I;REQU_ENTRY=O;UP_LOWER=X   # required, lower case allowed
TEMPL;GV_SECRET;9;20;12;INVISIBLE=X                   # hidden
TEMPL;GV_NR;10;20;10;LEAD_ZEROS=X                     # leading zeros kept
TEXT;-;Material;8;4                                   # name '-' becomes LBL<n>
PUSH;-;GO;Go;12;2                                     # name '-' becomes BTN<n>
```

Positional optional columns (`length`, `visible length`, `I|O`) come first, the attributes
after them; a column that has an `=` after a name made of letters, digits, `_` or `*` is an
attribute, anything else is positional. A name of `-` on a `TEXT` or `PUSH` row is replaced by
`LBL<n>` / `BTN<n>` (n = the element's row number). An unknown key is **not** skipped in
silence: the answer says `okunamayan_satir=<n>` and names it (`bilinmeyen özellik <KEY>`).

Measured on NS4 15.11.2026: the file above, ten elements and the custom control, all read
back. History: taken from a colleague's copy on a customer DEV system (`WRITE_FULL`) and
repaired — it split on `,` (a title with a comma broke the row), skipped a short row in
silence, and its TEXT row read a fifth column it had not checked for. The attribute columns and
the `-` names come from a second colleague's copy, which also dropped
the old `,` separator: a row is split on `;` only.

## Subscreens

`"subscreen": true` writes a LAYOUT screen as a **subscreen** (dynpro type I) for a
tabstrip page or a subscreen area: no `status_`/`user_command_` modules and no STAT/TIT,
because the main screen's PBO/PAI drives it (`CALL SUBSCREEN sub INCLUDING sy-repid '9100'`
in PBO, `CALL SUBSCREEN sub` in PAI). The read-back must say type I; an FM installed before
the flag ignores it and the tool says so (update it with `"mode": "INSTALL", "recreate": true`).
Read back as type I on NS4, 15.11.2026.

## Why the result is read back

`RPY_DYNPRO_INSERT` can answer **rc=0 for a screen it wrote nothing to.** Its converter binds
every elementary field to an entry in the `CONTAINERS` table, and without the root
`type='SCREEN' name='SCREEN'` row it skips them all — no exception, no message. On NS4, 24
fields went in, rc was 0, and the dynpro held only `OKCODE`.

So after a successful write the generator re-reads the screen with `RPY_DYNPRO_READ` and
compares SAP's **native** field list (`fields_list`, `d021s` — what the converter actually
wrote to disk) against what was sent. Fewer fields than expected fails with
`fields_dropped`. The engine tool always checks (the answer carries `verified`).

To inspect an existing screen without writing:

```bash
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZOO031_P_PURCHASE_ORDER", "dynpro": "0100", "screen_type": "FIELDS", "mode": "READ"}'
```

`READ` answers by `screen_type`: DOCKING/CONTAINER give the size, containers, flow logic and
the program's statuses and titles; FIELDS/LAYOUT give the stored `type` (I = subscreen) and
every field (`ext_fields`, `native_fields`).
