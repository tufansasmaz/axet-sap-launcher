---
name: sap-tcode-tmg-gen
description: >
  Create SAP transaction codes (SE93), table maintenance dialogs (SE11/SE54 "Table
  Maintenance Generator", SM30), view clusters (SE54, SM34) and area menus (SE43) WITHOUT SAP
  GUI. ADT has no endpoint for
  any of them, so this skill drives small Remote-Enabled generator FMs over SOAP-RFC.
  Use after a Z table / report exists and the developer needs its t-code, its SM30
  maintenance screen, or a menu that gathers the t-codes. Triggers: area menu, alan menüsü,
  SE43, menü oluştur, tcode oluştur, SE93, işlem kodu, bakım ekranı, bakım tablosu,
  SM30, SE54, SM30'a veri gir, bakım tablosunu doldur, kayıt ekle, tablo kayıtları, table maintenance generator, TMG, "tablo için bakım diyaloğu üret", bakım görünümü
  için bakım ekranı, kod + metin tek ekranda, SV 265, view cluster, görünüm kümesi, cluster view,
  SM34, VCLS.
allowed-tools: Bash(python:*), Read, Write, Edit, Grep, Glob
---

# SAP t-code + table maintenance generator

> **NTT Studio uyarlaması — onaylı RFC üretimi (yukarıdaki/aşağıdaki "Install" ve
> `.conn_adt` anlatımının yerine geçer).** Bu skill yalnız **teknik danışman** profilinde
> ve yalnız **DEV** sistemde çalışır. Betikler (`scripts/*.py`) parolayı OKUMAZ ve SAP'a
> kendileri gitmez: `soap_rfc.py` çağrıyı NTT Studio'nun onaylı sunucusuna
> (`$ABAP_HTTP_URL/tool/axet_rfc_uret`, jeton `$ABAP_HTTP_TOKEN`) gönderir; sunucu
> nesneyi, paketi, transport'u gösteren bir **onay penceresi** açar ve RFC'yi ancak
> kullanıcı onaylarsa kendi SAP oturumuyla yapar. Her yazma kendi penceresi (oturum izni
> kapsamaz); onay tek kullanımlık.
>
> - Çıkış **3** + `approval_pending:` satırı → kullanıcıya NTT Studio'daki pencereyi söyle;
>   onaylayınca **AYNI komutu AYNI argümanlarla** tekrar çalıştır.
> - Çıkış **2** + `REFUSED [GR_TIER]` → sistem DEV değil; `REFUSED [GR_ROLE]` → bu rolde/
>   sistemde yazma sunucusu yok; `REFUSED [GR_APPROVAL] approval_denied` → dur, başka yoldan
>   deneme. `paket_gerekli` / `transport_belirsiz` → paketi ve transport'u kullanıcıya SOR
>   (`adt_list_package`, `adt_list_transports`); asla tahmin etme.
> - Üreteç FM'i sistemde yoksa sunucu onu `$TMP`'ye (`ZND_FG_AUTO_GEN`) **ayrı bir onay
>   penceresiyle** kendisi kurar. `screen-gen/scripts/bootstrap_fm.py`'yi elle ÇALIŞTIRMA.
> - 2026-12 kitinin üreteçleri: alan menüsü (`gen_area_menu.py`, SE43) ve görünüm kümesi
>   (`gen_view_cluster.py`, SE54) aynı kapıdan geçer; `read` penceresizdir. **`table_rows.py` ve
>   `cust_data.py` (`ZND_FM_CUST_DATA`, uyarlama / bakım tablosu SATIRLARI) bu dağıtımda kapalı:**
>   sunucu `bilinmeyen_uretec` ile reddeder. Satırları danışman SM30'da girer; test satırı için
>   `seed_table.py` (Z/Y tablo, onaylı).
> - HOOK kaynağı (`--source-file`) için önce `%abap-code-review`, sonra
>   `axet_inceleme_kaydet` (`tip="ENHO"`, nesne = enhancement adı); kayıt yoksa
>   `inceleme_yok`, kritik bulgu varsa `kritik_bulgu` ile durur.

Companion to `sap-adt` (writes objects) and `screen-gen` (same generator-FM pattern).
Verified on S/4HANA 2023 (DS4). Everything below was run, not assumed.

## Why generators

| Need | Standard API | Problem |
|---|---|---|
| t-code | `RPY_TRANSACTION_INSERT` / `_DELETE` | not RFC-enabled, ADT has no TRAN endpoint |
| TMG | none (`VIEW_MAINTENANCE_GENERATE` only does `CALL TRANSACTION 'SE55'`) | dialog only |
| area menu | `STREE_HIERARCHY_SAVE` (SE43's own `BMENU_CREATE_TREE` is a dialog) | its node, reference and text tables fail the SOAP kernel; the FM keeps them inside ABAP |
| view cluster | `VIEWCLUSTER_SAVE_DEFINITION` + `OBJ_GENERATE` (SE54's editor is a dialog) | not RFC-enabled; the save writes no TADIR, request or customizing object |

So the wrapper FMs are installed once per system into `$TMP` (local, no transport), group
`ZND_FG_AUTO_GEN`, same place as `ZND_FM_ADOBE_GEN`:

| FM | Does | Source |
|---|---|---|
| `ZND_FM_TCODE_GEN` | create/delete report t-code (`R`) or SM30 parameter t-code (`P`) | `bootstrap/ZND_FM_TCODE_GEN.func.abap` |
| `ZND_FM_TMG_GEN` | batch input on SE54: `SAPMSVIM 0050` (`=CRMO`) -> popup -> `0120` (`=GENE`) -> object-directory popups | `bootstrap/ZND_FM_TMG_GEN.func.abap` |
| `ZND_FM_TABLE_SEED` | write TEST rows into a Z/Y customizing table (delivery class `C` only) | `bootstrap/ZND_FM_TABLE_SEED.func.abap` |
| `ZND_FM_CUST_DATA` | write REAL rows, checked, onto the person's request (`table_rows.py`) | `bootstrap/ZND_FM_CUST_DATA.func.abap` |
| `ZND_FM_AREA_MENU` (own group `ZND_FG_AREA_MENU`) | read / create / extend an area menu | `bootstrap/ZND_FM_AREA_MENU.func.abap` |
| `ZND_FM_VIEW_CLUSTER` (own group `ZND_FG_VIEW_CLUSTER`) | read / create a view cluster | `bootstrap/ZND_FM_VIEW_CLUSTER.func.abap` |
| `ZND_FM_DYNPRO_DUMP` | read-only: lists a dynpro's fields, push-button FCODEs, flow logic (use to extend the BDC) | `bootstrap/ZND_FM_DYNPRO_DUMP.func.abap` |

## Rules (non-negotiable)

- **Transport: ask the user, never invent one.** A transportable package needs an open
  request the user named or confirmed (`adt_list_transports` to show candidates). The
  scripts refuse a transportable package without `--transport`.
- **Installing a generator: say it out loud first** - "I am writing three function modules
  to `$TMP` (function group `ZND_FG_AUTO_GEN`) on this system" - then install. Say how many
  (three for t-code/TMG/dump, a fourth if the user wants test data seeded).
- **The generator is a tool, not one of the task's objects.** "Create every object in package
  X on request Y" covers the table, function group, t-code and maintenance dialog you build;
  it does not forbid the one-time `$TMP` install of the generator FMs. Do not stop over it.
  Install (dev/sandbox only), carry on, and list the installed FMs in the final report. When
  nobody can be asked (a headless or scripted run), "say it" means: put it in that report.
  Measured 2026-11-11: an agent refused the whole maintenance dialog on exactly this reading.
- **Never install the generators on PRD or QA.** Dev/sandbox systems only. Code holds it: every
  script asks the sap-adt engine's write gate first (read-only flag, `ADT_SAP_TIER` in
  `.conn_adt`, else the workspace risk) and exits 3 with `[REFUSED]` before anything is sent.
  (T-codes and TMG screens reach PRD/QA by transport, not by this skill.)

## Install (once per system, tell the user it writes to `$TMP`)

`<PLUGIN_ROOT>` is in the managed block at the top; under Claude Code it is `${CLAUDE_PLUGIN_ROOT}`.

```
py <PLUGIN_ROOT>/skills/screen-gen/scripts/bootstrap_fm.py --source-file <PLUGIN_ROOT>/skills/sap-tcode-tmg-gen/bootstrap/ZND_FM_TCODE_GEN.func.abap --fm-name ZND_FM_TCODE_GEN --fg-name ZND_FG_AUTO_GEN --description "Transaction code generator (RFC)" --cwd <project>
```
Same for `ZND_FM_TMG_GEN`, `ZND_FM_DYNPRO_DUMP`, `ZND_FM_AREA_MENU` (with `--fg-name
ZND_FG_AREA_MENU`, only when a menu is wanted) and, only when test data is wanted,
`ZND_FM_TABLE_SEED`. **`ZND_FM_TMG_GEN` gained the `RESET` action on 2026-11-09: a system that
has the older copy must have it re-installed before `--reset` works** (the older FM does not know
`IV_ACTION`, the call fails instead of regenerating). A copy from before 2026-12-23 says OK to a
CREATE on a table that already has a TMG, although nothing was generated. `bootstrap_fm.py` creates the FM already
Remote-Enabled (via SAP's `RPY_FUNCTIONMODULE_INSERT`). If it fails with
`Session not found` on the function-group step, update the source with the sap-adt tool
`adt_write_function_module` instead (the FM is already RFC; the flag survives).
(Also: a Remote-Enabled flag CAN be set later through ADT by PUT of the FM metadata with
`fmodule:processingType="rfc"` while locked, then activate through
`POST /sap/bc/adt/activation` - ADT only rejects it as a create attribute.)

## T-code

```
python scripts/gen_tcode.py --cwd . --tcode ZPM_MP_REPROC --text "Reprocess ..." \
    --program ZPM_P_X --package ZPM --transport <OPEN REQUEST>
python scripts/gen_tcode.py --cwd . --tcode ZPM_MP_SET --text "..." --view ZPM_T_MP_MATKL \
    --package ZPM --transport <OPEN REQUEST>
python scripts/gen_tcode.py --cwd . --tcode ZND_TEST --delete --package '$TMP'
```
- SM30 t-code: `--view` is the **table (or maintenance view) name**, NOT the TOBJ name
  (`ZPM_T_X_S`). Result is identical to a hand-made one: `TSTCP.PARAM =
  /*SM30 VIEWNAME=<table>;UPDATE=X;`, `CINFO=02`. Report t-code: `CINFO=80`, `DYPNO=1000`.
- Naming: copy the project's existing pattern (`SELECT tcode FROM tstc WHERE tcode LIKE 'Z<MOD>%'`).
- Z/Y namespace only. Transportable package needs an open request the user confirmed
  (`adt_list_transports`); the entry lands in the user's task (`E071`, `R3TR TRAN`).

## Table maintenance dialog

```
python scripts/gen_tmg.py --cwd . --table ZPM_T_MP_DEF --fugr ZFG_PM_MP_SET --package ZPM \
    --transport <OPEN REQUEST> --liste 0002
```
> **Transportable CREATE: verified on NS4 (2026-11-11).** `gen_tmg.py` sends `$TMP` to the FM
> (some releases have no `TVDIR-DEVCLASS` input field on SE54 0120, and the run stopped there)
> and answers the popups instead: three object-directory popups (`SAPLSTRD 0100`, the package),
> then request (`SAPLSTRD 0300`, the request) / package pairs. The order shifts once SE54 has
> created the TOBJ entry, so a run that stops on a popup mismatch is retried (up to 3). If a
> system still stops elsewhere, the message names the screen (`[A PROG/DYNPRO] ...`): inspect it
> with `ZND_FM_DYNPRO_DUMP`, pass `--pre/--post`, and record the step here.

Preconditions (check, do not guess): table active; function group exists in the same
package (`adt_create_function_group`); `--liste` is free in that group (second table in the
same group = `0002`; reusing `0001` overwrites the first table's screen). Authorization group
defaults to `&NC&`; one-step maintenance (`--two-step` for two-step).

Regenerate after a table field changed (renamed / retyped / added) - the TMG already exists:
```
python scripts/gen_tmg.py --cwd . --table ZPM_T_MP_DEF --fugr ZFG_PM_MP_SET --package ZPM     --transport <OPEN REQUEST> --reset
```
Verified on ZPM (**transportable**): SE54 `0120 =RESE` > `1240 RES_DYNPRO=X =O.K.` > `1243 LISTSCR=X
=O.K.`; message "Maintenance screen 0002 will be deleted and re-created". Success = `TVDIR`
`GENDATE`/`GENTIME` moved (two runs in the same second would read as "unchanged" - re-read the
screen with `ZND_FM_DYNPRO_DUMP` to confirm the new field). Not a CREATE: with no TMG yet it refuses.

Verified on `$TMP`: result row in `TVDIR` identical to a SE11-generated one
(`LISTE=0001, DETAIL=0000, BASTAB=X`), `TDDAT-CCLASS=&NC&`, TOBJ `<TABLE>S` created, function
group regenerated and active. Transportable package: verified on NS4 2026-11-11 (fresh table,
CREATE, a field added, `--reset`), see the note above.

## Code + text on one screen, or a maintenance view

`--table` takes a table or a maintenance view (SE11 view class C); a TMG on a view was verified on
S25 on 2026-12-09 (SM30 wrote both tables). Two ways to one screen with a code and its text:

1. **The entity table alone.** When the text table's foreign key to it is marked *key fields of a
   text table*, the TMG of the entity table shows the text column and writes the text table in
   the logon language. No view to build. Measured on S25: `gen_tmg.py --table <code table>` gave
   code, text and active in one SM30 screen.
2. **A maintenance view**, when the screen should show more (a third table, a selection
   condition, hidden or read-only fields). Build it with `sap-classic-objects` `mview-create`,
   then `gen_tmg.py --table <view>`.

The view must not hold the text table's language field. SE54 refuses such a view on its first
screen with **SV 265** *"field LANGUAGE in view definition is not valid"*; the long text says
view maintenance fills that language itself. `ZND_FM_TMG_GEN` checks this before it drives SE54
and says which field to remove (`sap-classic-objects` `mview-fix`). It also refuses a view that is
not a maintenance view. A project lost a day to SV 265 on a view built by hand (2026-12).

## Area menu (SE43)

```
python scripts/gen_area_menu.py read   --cwd . --menu ZMM_MENU
python scripts/gen_area_menu.py create --cwd . --menu ZMM_MENU --text "MM custom transactions"     --item "Reports:ZMM_STOCK" --item "Reports>Details:ZMM_STOCK_DET" --item "Settings:ZMM_SET"     --package ZMM --transport <OPEN REQUEST>
python scripts/gen_area_menu.py add    --cwd . --menu ZMM_MENU --item "Settings:ZMM_SET2"     --package ZMM --transport <OPEN REQUEST>
```
`--item` is `<folder>><folder>:<TCODE>`: folders are created as needed and found again by their
text; `<folder>:` is a folder alone, `:<TCODE>` a t-code right under the menu. A t-code already
in that folder is skipped, a t-code that does not exist is refused (create it first, see above);
its text comes from the t-code (the menu's language, else English). `create` never overwrites a
menu; nothing is deleted, renamed or moved (that is SE43). Z/Y menus only, at most 30 characters.

What the FM holds, whatever the call says (2026-12-10, measured on NS4):
- **The package is the menu's own** (TADIR) once it exists; `--package` counts only for `create`.
  Only `$` and Z/Y packages are written; a transportable one needs `--transport`, and the request
  must exist and still be modifiable. `add` on a menu in a transportable package without
  `--transport` is refused, whatever `--package` says.
- **`add` keeps the title in every language** and refuses `--text`: a rename is SE43's.
- The menu is locked (`E_TREE`) while `add` writes it, so SE43 open on the same menu refuses it.
- **Exit 4** means saved, but its entries are not in the request: the message names what to add
  in SE09 (`R3TR SHI3 <menu>`). Say it; never report it as done.
- A folder name cannot contain `:`; an `--item` with two is refused.

How a menu is stored, read from one SE43 made (S25, 2026-12-09), and what the FM writes:
- root node `<MENU>_T`, folders: `NODE_TYPE = 'NULL'` - the text, not an empty field. With an
  empty type the menu saves and reads back, but SE43 answers *1X 131 "The selected structure
  cannot be displayed"*.
- t-code node: `NODE_TYPE = 'TCOD'`, references `BMFR HLA0009999` and `TCOD <t-code>`; folders
  `BMFR HLA0009999`, the root `BMFR HLB0009009`; one text per node.
- `STREE_HIERARCHY_SAVE` places a node by its ROW, not by `PARENT_ID`: the list must be depth
  first, each node's children right after it. A t-code appended at the end landed under the last
  folder. The FM orders the list from `PARENT_ID` / `BROTHER_ID` before it saves.

Measured on S25 (`$TMP`): `create` with three folders (one nested) and three t-codes, then `add`
of a t-code into an existing folder, a new folder, a t-code under the root and one that was there
(skipped); SE43 displayed the tree exactly as `read` printed it, `TADIR R3TR SHI3`. Refused: a
t-code that does not exist, `create` on an existing menu, a non-Z menu.

Measured with `--transport` on a routed S/4 system, through the router bridge (10.12.2026):
`create` of a 16-node menu in a transportable package passed and `read` returned it; no dump.
The FM records the menu's entries (SHI6/SHI7/TABU, SAP note 455542) as abapGit does.

Request content measured on S25 (10.12.2026, package and request made for the test, then
deleted): `create --package <Z package> --transport <REQ>` with two folders (one nested) and
three t-codes. The user's task got `R3TR SHI3` and `TABU TMENU01 / TMENU01T / TMENU01R` from the
save itself; the request got `SHI3`, `SHI6`, `SHI7` and the same three `TABU` entries from the
FM. The E071K keys name the menu (`TMENU01`, `TMENU01T` in the logon language) and every node
(`TMENU01R`, folders `BMFRHLA0009999` and t-codes `TCOD<tcode>`), so the request carries the whole tree.

Cleaning up a test menu: SE43 *Delete* removes the tree but leaves `TADIR R3TR SHI3` in its
package, and the request entries stay locked. To drop the package: SE03 *Unlock Objects (Expert
Tool)* on the task and the request, SE03 *Change Object Directory Entries* to move the SHI3 entry
to `$TMP`, delete the package in SE21, then delete the requests.
The first tries there dumped "Type conflict in a function module call"
(`CALL_FUNCTION_CONFLICT_TAB_TYP`): `TR_RECORD_OBJ_CHANGE_TO_REQ` takes `TREDT_OBJECTS` (KO200
lines) and `TREDT_KEYS` (E071K lines), and a table `WITH EMPTY KEY` or `TR_OBJECTS` (E071 lines)
is not accepted. An FM installed before that fix needs `bootstrap_fm.py --force`.

## View cluster (SE54, SM34)

```
python scripts/gen_view_cluster.py read   --cwd . --vcl ZMM_VC_PLANT
python scripts/gen_view_cluster.py create --cwd . --vcl ZMM_VC_PLANT --text "Plant settings" \
    --object "ZMM_T_PLANT=Plants" --object "ZMM_T_STORE<ZMM_T_PLANT=Storage places" \
    --object "ZMM_T_BIN<<ZMM_T_STORE" --package ZMM --transport <OPEN REQUEST>
```
`--object` is `<object>` (a header object), `<object><<parent>` (its entries belong to ONE
selected parent entry, SE54 dependency `S`) or `<object><<<parent>` (several, `M`), with an
optional `=<text>` for SM34's navigation (else the table's or view's own text). Parents come
before their children; the first object is where SM34 starts. Every object needs its maintenance
dialog first (`gen_tmg.py`). A dependent object's key fields are tied to the parent's key fields
of the same name (client excluded); one that shares none is refused, its mapping is SE54's.
`create` never overwrites a cluster and nothing is changed or deleted afterwards (that is SE54:
*Edit view cluster*, the header entry's *Delete* + *Save* removes the cluster with its TADIR
`VCLS`, `TOBJ <name>C` and `OBJH` entries, measured). Z/Y
clusters only. `read` also shows a cluster SE54 never activated, and says when the customizing
object is missing.

How a cluster is stored, read from ones SE54 made (S25, 2026-12-12), and what the FM writes:
- `VCLDIR`/`VCLDIRT` header, `VCLSTRUC`/`VCLSTRUCT` one row per object, `VCLSTRUDEP` field
  dependencies, `VCLMF` events (none written). `VCLDIR-CHANGEDATE` is what makes it active:
  SM34 refuses one without it (SV 552).
- a header object: `PREDOBJECT` = itself, `DEPENDENCY 'R'`, one `VCLSTRUDEP` row with an empty
  `OBJFIELD`; a dependent one: `PREDOBJECT` = its parent and one row per shared key field.
- **The customizing object is part of the cluster**: `OBJH`/`OBJS` type `C` and `TADIR R3TR TOBJ
  <name>C`, made by `OBJ_GENERATE` (SAP's `VIEWCLUSTER_COPY_DEFINITION` and abapGit make the
  same call after the save). Without it SM34 opens the cluster, shows the tree, and dumps on
  *Save*: `OBJECTS_OBJREF_NOT_ASSIGNED_NO` in `CL_BCFG_CHANGE_LOG_SERVICE` (measured; SM30 on
  the same table saved fine). The first version of the FM missed it.

Measured on S25 (`$TMP`, 2026-12-12): three tables (plant / storage place / bin, shared keys),
TMGs from `gen_tmg.py`, `create` with `R` / `S` / `M`; `read` printed the tree with its field
ties, TADIR got `VCLS` and `TOBJ <name>C`, SM34 showed the three levels and saved an entry on the
second level (parent key filled in). Refused: an object without a dialog, a parent listed after
its child, a non-Z name, `create` on an existing cluster. Not measured: `--transport` (the FM
passes the request to `RS_CORR_INSERT` and `OBJ_GENERATE`; check the request in SE09).
Cleaning up the test tables: SE54 *Generated objects > Delete* with every box ticked removed the
TMG (TVDIR, `TOBJ <table>S`, the group's code) but left `TADIR R3TR FUGR` in `$TMP`; recreating
the group (`adt_create_function_group`) and deleting it (`adt_delete_object`) removed that too.

## The rows of a maintenance table

Real rows (codes, texts, settings) are **never typed on the SM30 screen** by a driver: Tab does not
land where a person's does, and Save saves -- where the client records nothing no request popup comes
up to stop it (customer DEV, 2026-12-26: rows in the wrong cells, saved by a run meant as a try).

```
python scripts/table_rows.py write --cwd . --table ZMM_T_TYPE --rows work/rows.json --transport <W REQUEST>
python scripts/table_rows.py write ... --yes      # after the person's yes to the list it printed
python scripts/table_rows.py read --cwd . --table ZMM_T_TYPE
```
- `rows.json`: `[{"CODE": "01", "TEXT": "..."}, ...]`, internal format, every key field, no client field.
- Without `--yes` nothing is written: SAP checks every row (check tables, lengths, SCC4, the request)
  and the list says add / change / same. Show it, ask once, then `--yes`.
- **The request is a customizing one (type W)**: ask the person for it. The workbench request of the
  table itself is refused for client-dependent rows. The keys go on their task and are read back from
  E071K before the commit, also where the client does not record by itself (SM30 needs its
  *Transport* button there). Without a request the output says the rows stay in this client.
- Code table first, then its text table: a text needs its code. Texts are per language: a row for
  each logon language (`SPRAS` in the internal form, `T`, `E`).
- `delete` takes keys; `undo --backup tmp/backups/<file>` takes one written row back.
- Runs through `ZND_FM_CUST_DATA` (source in `bootstrap/`), installed like the others:
  `bootstrap_fm.py --fm-name ZND_FM_CUST_DATA --fg-name ZND_FG_AUTO_GEN`. A copy from before
  2026-12-26 drops the request in a client without recording; the script notices and stops.

**Before the table exists**, define it for SM30: delivery class `#C` and `dataMaintenance #ALLOWED`.
With `#RESTRICTED` SE54 generates the dialog and SM30 refuses the table (SV 792, measured on S25);
`gen_tmg.py` prints a `[WARN]` for it and for class A.

## Test data

```
python scripts/seed_table.py --cwd . --table ZPM_T_MP_MATKL --rows "MATKL=J36060000|MATKL=J36060100"
```
Rows nobody but a test needs. `FIELD=VALUE;FIELD=VALUE` per row, rows separated by `|`; `MANDT` is
filled automatically, `MODIFY` makes it re-runnable and writes the WHOLE row: on an existing row every
field you do not name becomes empty. Guards in the FM: Z/Y namespace, transparent table, delivery class
`C`. No check tables, no request, no backup. `--delete-first` empties the table in this client, whoever
made the rows: it stops without `--yes`, given after the person saw the rows.

## Gotchas learned

- `RSPARAM` here has `FIELD`/`VALUE`, not `SELNAME`/`LOW` (check `DD03L` before writing).
- Macros (`DEFINE`) cannot take table expressions (`lt[ 1 ]`) as arguments: assign first.
- A report-type parameter given as `to_upper( x )` raises `Type conflict during a function module call` - use a typed variable.
- `BDCMSGCOLL` fields are `DYNAME` / `DYNUMB`.
- Function code of the generate button is `GENE` (found by reading `MODULE D0120_PAI`), not `SAVE`.
- `TVDIR-DEVCLASS` and `CORR_CON_S` are not input fields for `$TMP` - skip them there.
- Function group `ZFG_...` that a SE11 TMG creates includes: do NOT hand-edit.
- `adt_push` on a table can report success while SAP rejected the DDL (comments after the
  closing `}` -> HTTP 400 swallowed). Always read the active source back.
- Do not leave scratch tables: a generated TMG makes the table undeletable until `TVDIR`/TOBJ go.
  Remove it in SE54 > *Generated Objects* > *Delete*: it deletes the TMG, and for the last one in
  the group the function group; for a view it then offers to delete the view itself.

## Safety

Generators carry no authority bypass: `S_DEVELOP`, `S_TCODE` and the transport checks run
inside SAP's own FMs under the calling user. They install into `$TMP`; do not transport them.
