# The Fiori RFC contract

Read this when a function module is written or changed for a Fiori app, or a Gateway
`*_DPC_EXT` class is touched: new screens and changes to existing ones alike. Three of its
rules run by themselves in the write gate (R028-R030, warnings); the rest is checked on the
running service by `scripts/odata_contract.py` before delivery. The tests only a person can
run are listed in that report; never write them down as done.

## Before the RFC is written

Read the TS, the screens and the authorisation matrix; look for an RFC, DDIC type or service
that already does the job. Write one line per screen action before any code:

| Screen / action | RFC + input (direction) | DDIC type | OData property / query option | Sample request -> answer |
|---|---|---|---|---|

An open point becomes a question with a proposed answer, sorted as: business rule / missing
RFC or Gateway surface / environment, role or data / Fiori link. Never guessed into code.

## The shape: one need, one shape

Every RFC a Fiori service calls returns `ET_RETURN TYPE BAPIRET2_T` (exporting). Adding it to
an existing RFC is safe: a new exporting parameter breaks no caller.

| Need | RFC | Gateway |
|---|---|---|
| A report's main list | filters in, `ET_ROWS` (+ `EV_TOTAL_COUNT`) out | GET_ENTITYSET |
| One record | key in, `ES_DETAIL` out | GET_ENTITY |
| A value help | one code + text table | its own entity set |
| Create / change one record | flat `IS_INPUT` (a structure) -> `ES_RESULT` | CREATE_ENTITY / UPDATE_ENTITY |
| A command on a record | key (+ version) | function import / POST |
| Two independent tables | two RFCs or two outputs | two entity sets |
| Header + items, read | - | navigation + `$expand` |
| Header + N items saved together | - | CREATE_DEEP_ENTITY |

Not: five result tables for one report, an input table for a one-row button (it forces a deep
create the screen does not need), fields the screen does not use, or a field the screen needs
missing (both force code in DPC_EXT). Deep and `$expand` are separate decisions; any bulk or
deep choice carries a written reason with a measurement.

## Lists: filter, count, paging

- A filter field is an RFC RANGE mapped to a filterable property in SEGW (Query mapping:
  `CreateDate` -> `IR_CREATE_DATE`). It is an input, never also an output column.
- Count BEFORE `$skip`/`$top`, sort stably (the key last), then cut the page. Fill
  `es_response_context-inlinecount` for `$inlinecount=allpages`.
- Test: EQ, an interval, several values, empty, an operator the RFC does not support (a 4xx
  with a message, never a silent full list).

```abap
FUNCTION z_req_get_report
  IMPORTING VALUE(ir_create_date) TYPE ztt_range_date
            VALUE(iv_skip) TYPE i
            VALUE(iv_top)  TYPE i
  EXPORTING VALUE(et_rows) TYPE ztt_req_row
            VALUE(ev_total_count) TYPE i
            VALUE(et_return) TYPE bapiret2_t.
```

## Writes, keys, errors

- The body is flat. A version or ETag guards against overwriting someone else's change.
- `$batch` changeset is one LUW: one failure saves nothing.
- A retried create must not make a second document (check by a client-side key).
- Collections: `null`, `[]` and a missing property mean different things; say which.
- Keep leading zeros (ALPHA conversion both ways), keep date, time and timestamp apart,
  amounts with their currency.
- Authority is checked in the RFC from the session user; a `CanEdit` flag on the screen is
  convenience, the RFC checks again.

## Messages: RETURN -> the app

`ET_RETURN` rows are complete: TYPE, ID, NUMBER, MESSAGE, MESSAGE_V1-V4, and PARAMETER / ROW /
FIELD for a field error. In DPC_EXT:

```abap
DATA(lo_mc) = mo_context->get_message_container( ).
IF line_exists( lt_return[ type = 'E' ] ) OR line_exists( lt_return[ type = 'A' ] ).
  lo_mc->add_messages_from_bapi( it_bapi_messages = lt_return ).
  RAISE EXCEPTION TYPE /iwbep/cx_mgw_busi_exception EXPORTING message_container = lo_mc.
ENDIF.
lo_mc->add_messages_from_bapi( it_bapi_messages = lt_return
                               iv_add_to_response_header = abap_true ).   " W / I / S
```

E/A -> 4xx with the messages in the error body; W/I/S -> the `sap-message` header; a technical
failure (dump, missing configuration) -> `/iwbep/cx_mgw_tech_exception`, a 5xx. The SAPUI5
MessageManager then shows each message once, on its field. An RFC test in SE37 does not replace
a Gateway test.

## Names and types

English, 1:1 between RFC and OData (`CREATE_DATE` -> `CreateDate`); no `DATA1`, `DATE2`. A
date that may be empty is nullable, not `00000000`.

## Documents

Small files: Base64 once (`XSTRING` -> `Edm.Binary`). Large ones: a media entity / stream.
A DMS link checks the user's authority for the document, not only for the screen.

## Before handing over

The engine says it too: a write of a remote-enabled FM with no BAPIRET2 return, and any write or
activation of a `*_DPC_EXT`, comes back with a `fiori_contract` line. Act on it; it is not an error.

1. `py <SCRIPTS_DIR>/odata_contract.py --cwd . --service <SERVICE>` until it prints the report;
   fix every BLOCKER and MAJOR.
2. Give the developer the report's "Tests only a person in the app can run" list; the agent
   neither runs nor ticks it.
3. Hand over the mapping table above, the report and the open questions.
