# adobe-gen — troubleshooting

Read when a call fails, a form prints empty or wrong, or SFP complains. Background for each
row: `MECHANICS.md`.

| Symptom | Meaning | Fix |
|---|---|---|
| `fm_not_found` | install ran and still failed | read the message — it carries the install error |
| HTTP 404, no fault | `/sap/bc/soap/rfc` inactive | Activate the service in SICF |
| `EV_RC=4` | Object already existed — **left untouched** | Rename, or mode `DELETE` first |
| `EV_RC=8` | Real failure | Read `EV_MESSAGE` — it carries SAP's exception text. Objects left behind are INACTIVE and a form will not activate over an inactive interface: `DELETE` before retrying |
| Reported active, SFP shows inactive | the dark-mode trap | already fixed; verify with `STATUS` |
| Context tab empty | parameters ≠ context | run `SYNC_CONTEXT` (once, on an empty context) |
| `Düğüm adı X benzersiz değil` / layout won't open | context nodes duplicated | `GET_CONTEXT` to confirm, then repair in SFP — the API cannot rewrite a full context |
| **FPUIFB101** on Save in SFP | layout type is empty (*Unknown*) | mode `SET_LAYOUT_TYPE`, `layout_type` `S` |
| PDF empty (about 4600 bytes) from a program, full in SFP's F8 | the form module was called without `/1BCDWB/DOCPARAMS` | pass `VALUE sfpdocparams( langu = sy-langu country = 'TR' )` on every call |
| PDF empty although `STATUS` says compatible | duplicated context nodes | see MECHANICS § Duplicated nodes; render to confirm |
| the PDF still shows the OLD design after `SET_LAYOUT` | ADS template cache keyed on the XDP root's `uuid` | `SET_LAYOUT` now refreshes it; an XDP uploaded by another route needs a new uuid and timeStamp |
| item table or some fields empty | a hand-written XDP has no data schema (the lint warns `data-schema`) | `GET_LAYOUT` and look for `dataDescription`; only if absent, have the developer open and save the form in SFP once, then derive from that XDP |
| `FM lock failed` on bootstrap | two different causes wear this label | the two causes are not written down here yet; read the full message |
| `OBJECT_NOT_IN_A_FORM` | fields attached to the loop node | attach to `GET_LOOP_DATA( )` |
| `CL_ABAP_ELEMDESCR is not compatible … CL_ABAP_STRUCTDESCR` | the table type's row type is broken, not the code | `RTTI_DEBUG` it: `lineKind=E` means the DDIC row type never bound. Re-PUT the table type with a proper `rowType` |
| `CALL_FUNCTION_CONFLICT_TYPE` in the caller | the form's context drifted from the interface (usually `template`) | `STATUS` shows it; repair in SFP: Context → delete the nodes → *Get from Interface* |
| `DELETE basarisiz` naming a lock | a lock on the form or interface | mode `DEQUEUE_DELETE` releases THIS session's lock, then deletes; another session's lock: `sap-lock-release` |
