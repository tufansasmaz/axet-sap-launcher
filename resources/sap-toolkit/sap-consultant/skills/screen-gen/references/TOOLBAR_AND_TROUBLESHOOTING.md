# Toolbar buttons, status diagnostics, troubleshooting

Read when a toolbar button is asked for, when a function in a generated status does not show
or fire, or when a call answers with an rc/error you do not recognise.

## Toolbar buttons — why they cannot be written

Writing the CUA tables through `RS_CUA_INTERNAL_WRITE` reports success and the button never
appears (NS4, 2026-09-04; ruled out one by one: `FUN`, `BUT`, `ACT`, `SET`, the status's
`BUTCODE` group, `MODAL='D'`, a stale generated status, the 4-character code limit). The
engine tool has no such mode. The cause is not fully understood; the trail is in
`docs/specs/2026-09-04-cua-buton-parked/` (maintainer repo).

### A button on an ALV list — pure ABAP, no CUA, no generator

```abap
CLASS lcl_handler DEFINITION.
  PUBLIC SECTION.
    METHODS on_toolbar FOR EVENT toolbar OF cl_gui_alv_grid
      IMPORTING e_object e_interactive.
    METHODS on_user_command FOR EVENT user_command OF cl_gui_alv_grid
      IMPORTING e_ucomm.
ENDCLASS.

METHOD on_toolbar.
  APPEND VALUE #( function = 'ITEM' icon = '@1F@'
                  quickinfo = 'Kalemler' text = 'Kalemler'
                  butn_type = 0 ) TO e_object->mt_toolbar.
ENDMETHOD.

" after set_table_for_first_display:
go_grid->set_toolbar_interactive( ).
SET HANDLER lo_h->on_toolbar lo_h->on_user_command FOR go_grid.
```

## Diagnostics: what a status holds

```bash
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZOO031_P_PURCHASE_ORDER", "dynpro": "0100", "mode": "STATUS_READ"}'
py <ADT>/adt_call.py adt_generate_screen '{"program": "ZOO031_P_PURCHASE_ORDER", "mode": "STATUS_GENERATE"}'
```

`STATUS_READ` dumps `MODAL`, `BUTCODE`, `FUN`, `BUT`, `ACT`, `SET` and `PFK` of one status
(`status`, default `STAT<dynpro>`) in one line and writes nothing. `STATUS_GENERATE` re-runs
`RS_CUA_GENERATE` for the program: the kernel renders the GENERATED status, not the CUA
tables, so after a failed generate the two disagree until it is run again.

| In the dump | Meaning |
|---|---|
| `modal='D'` | A dialog-box status: it draws no application toolbar row at all. |
| `butcode=''` | The status points at no toolbar group (the generator's clean-toolbar pass clears it). |
| the code is not under `ACT` | The kernel treats the function as invalid: runtime `00256 "select a valid function"`. |
| a toolbar code longer than 4 characters | `RSMPE_BUT-CODE` is CHAR 4; menu and function-key codes go to 20. |

## Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| SOAP Fault "FM not found" / HTTP 404 | FM missing or **not Remote-Enabled**. `"mode": "CHECK"` says which; `"mode": "INSTALL"` installs a missing one Remote-Enabled. HTTP 404 with no fault: `/sap/bc/soap/rfc` is inactive (SICF). |
| `400 Session Timed Out` | You called via classrun, not SOAP-RFC. This skill uses SOAP-RFC — don't bypass it. |
| Runtime `00256 "select a valid function"` | Donor `act` (active-function list) was pruned. The FM intentionally KEEPS `act`; don't edit that out. |
| Runtime `00264 "GUI status not generated"` | `RS_CUA_GENERATE` not called. The FM calls it after WRITE — if you reimplement, keep it. |
| Buttons unresponsive | `fun-type='E'` left as-is. The FM forces BACK/EXIT/CANCEL to NORMAL type. |
| ALV doesn't fill the window | Custom control `c_resize_v/h='X'` not set. The FM sets it for CONTAINER. |
| INSERT `illegal_field_value` (rc=6) | CUST_CTRL `element_of='SCREEN'`. Must be EMPTY (FM leaves it empty). |
| GUI texts in German/blank; ATC *Undefined GUI title* | The texts were written in another language than the program's master language. Run the call again without `language`; check `language` and `language_source` in the answer. |
| `mandatory parameter BIV` (RABAX) | `biv` from FETCH must be passed to WRITE. The FM does this. |
| **LAYOUT:** `fields_dropped` — rc=0 but the screen holds fewer fields | The root container row is missing from the FM (see `FIELDS_LAYOUT.md` § Why the result is read back). Check that `APPEND VALUE #( type = 'SCREEN' name = 'SCREEN' )` is still in `ZND_FM_SCREEN_FIELDS`. |
| **LAYOUT:** value fields render empty at runtime | The bound name is not a GLOBAL variable of the program. Move it to a program-level `DATA`. |
| **LAYOUT:** activation says *"Dynpros cannot be defined for a class pool"* | `CALL SCREEN` sits in a class. Move the screen logic (CALL SCREEN, PBO/PAI modules, the event handler) into the **program**. |
| **LAYOUT:** `"CMT1" was already declared` / `Parameter already defined` | You reached for `SELECTION-SCREEN BEGIN OF SCREEN 100`, which collides with the program's existing PARAMETERS. Use a real Dynpro. |
| **LAYOUT:** `SET PF-STATUS 'STAT0100'` fails / no titlebar | This type does not create the GUI status. Run `screen_type` `DOCKING` once for the same dynpro number first. |
| `status_not_written` — `screen rc=0; status rc=2; generate rc=0`, or `rc=2` twice | The screen is in (`screen_written`) and its GUI status is not: `RS_CUA_INTERNAL_WRITE` refused the write (`invalid_data`; the generator's message gives the codes only). On a function group's main program (`SAPL<group>`, `TRDIR-SUBC F`) the cause is a generator FM installed before the kit's learned function pools: it passes `tr_key-obj_type = PROG`, SAP wants `FUGR` for a function pool (message EU 651). Update the generators: `mode` `CHECK` shows `same_as_kit: false`, `mode` `INSTALL` with `recreate: true` replaces them (an FM somebody extended is refused), then call again; or maintain `STAT<n>`/`TIT<n>` in SE41. Another program: SAP's own checks in that FM (the program exists, its type, on a SAP-internal system the master language). `STATUS_READ` / `STATUS_GENERATE` answer `RS_CUA_INTERNAL_FETCH failed subrc=1` while the program has no CUA at all. |
| `button_failed`, `EV_RC=12` — `RS_CUA_INTERNAL_WRITE failed (subrc 2)` on a `SAPL<group>` | The same cause for the button FM: an installed `ZND_FM_ADD_CUA_BUTTON` older than the kit's. Update the generators as in the row above. (Measured on NS4, 15.12.2026: the FM answers 12 here, not the 2 of "already wired".) |
| `bad_args` | The call was refused before anything was sent; the message names the argument. |
| `guardrail_violation` (`GR_READONLY`, `GR_TIER`, `GR_NAMESPACE`) | A writing mode on a read-only connection or outside Z/Y. Not a fault to work around. |
