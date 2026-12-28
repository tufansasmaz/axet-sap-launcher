# JSON -> ABAP: how abap-json-architect maps a spec

One table, implemented in `scripts/abap_types.py` (`scalar_abap`). "Guess" means the output
carries a `" guess:` comment and the field list says `(guess)`: the type is reasonable but
depends on the serializer release or on how the API really fills the field.

## Scalars

| OpenAPI (SAP spec) | ABAP | Guess? | Why |
|---|---|---|---|
| `string` + `maxLength` n (n <= 255) | `c LENGTH n` | no | the spec's length is the DDIC length |
| `string`, no length or longer than 255 | `string` | no | |
| `format: decimal` + `x-sap-precision` p, `x-sap-scale` s | `p LENGTH ceil((p+1)/2) DECIMALS s` | no | a packed number holds 2*LENGTH-1 digits; V2 sends decimals as JSON strings (`"12.300"`), V4 as numbers or strings -- both serializers move them into a P field |
| `format: decimal`, no precision | `decfloat34` | yes | no size to derive |
| `format: date` (OData V4, `2026-01-01`) | `d` | no | ISO date |
| `format: date-time` (V4, `...T...Z`) | `timestampl` | yes | `/ui2/cl_json` and xco recognise a timestamp by its DDIC type; on an older release keep `string` |
| `format: time` (V4, `12:00:00`) | `t` | yes | |
| V2 `string` with example `/Date(1492041600000)/` | `string` | yes | Edm.DateTime in V2 JSON; convert it yourself (milliseconds since 1970) or try a TIMESTAMP field if your `/ui2/cl_json` converts it |
| V2 `string` with example `PT12H00M00S` | `string` | yes | Edm.Time as an ISO duration |
| `format: uuid` | `sysuuid_c36` | no | 36-character GUID text |
| `format: byte` / `binary` / `base64url` | `xstring` | no | |
| `integer` (`int32`, `int16`, `uint8`) | `i` | no | |
| `integer` `int64` | `int8` | no | |
| `number` `double` | `f` | no | |
| `number` other | `decfloat34` | no | |
| `boolean` | `abap_bool` | no | |
| no type | `string` | yes | |

## Objects and arrays

- A schema the spec names (`$ref`) becomes one `TYPES BEGIN OF ts_<name>` and is reused
  wherever the spec reuses it. `A_` and `Type` are dropped from the name and `-create` /
  `-update` become `_c` / `_u`: `A_SalesOrderItemType-create` -> `ts_salesorderitem_c`.
- An array of a structure becomes `tt_<name> TYPE STANDARD TABLE OF ts_<name> WITH EMPTY KEY`.
- An array of scalars is an inline `STANDARD TABLE OF <type> WITH EMPTY KEY` component.
- An unnamed object (the V2 wrapper `d`, a navigation wrapper `{ "results": [...] }`) is named
  after its property: `ts_to_item`. The roots are `ts_request` and `ts_response`.
- A schema that refers to itself further down is cut and typed `string` (a guess), so the
  types always activate.

## Navigation properties

SAP names them `to_X` (OData V2) and `_X` (V4). The request carries one level by default
(deep insert: a header with its items); the response none, because a navigation property
comes back only with `$expand`. `--expand-request` / `--expand-response` change that; what
was left out is listed.

## Names

- ABAP names are at most 30 characters. A longer one keeps its first 25 and gets `_` and the
  first four hex characters of its SHA-1: the same JSON name always gives the same ABAP name.
  Two names that collide get `_2`, `_3`.
- Characters ABAP does not allow become `_`; a name that does not start with a letter gets an
  `x` in front (`__metadata` -> `x__metadata`, `@odata.count` -> `x_odata_count`).

### /ui2/cl_json (classic target)

The component keeps the JSON spelling (`SalesOrder`) -- ABAP does not care about case, and the
code stays readable. `/ui2/cl_json` writes component names in upper case unless told
otherwise, and none of its pretty modes produces SAP's PascalCase, so every component whose
JSON name is not its upper-case ABAP name goes into one `name_mappings` table, used for both
`serialize` and `deserialize`. Serialize with `compress = abap_true`, or every initial field
is sent. One ABAP name meeting two different JSON names in two structures is reported as a
conflict: split the call or rename one component.

### xco_cp_json (cloud target)

Components are snake_case (`SalesOrder` -> `sales_order`, `SDDocumentReason` ->
`s_d_document_reason`) and the transformations `underscore_to_pascal_case` /
`pascal_case_to_underscore` translate them. xco has no per-field mapping, so every name that
does not survive the round trip -- shortened, lower-case (`d`, `results`, `value`), with an
underscore (`to_Item`) or a symbol (`@odata.count`) -- is listed as "xco cannot map". Rename
those keys in the JSON string before or after the transformation, or build that level of
the payload by hand. xco writes initial fields too.

The snippet the tool prints uses the names as documented for these classes; check it against
the release of the system it runs on before you build on it.
