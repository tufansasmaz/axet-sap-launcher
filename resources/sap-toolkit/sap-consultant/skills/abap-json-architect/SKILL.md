---
name: abap-json-architect
description: >
  Pick an S/4HANA API (API_*, OP_*, CE_*) from a bundled set of 1,176 OpenAPI specs from the
  SAP Business Accelerator Hub, pick a method and path, and get (a) the request JSON, full and
  required-only, (b) the response JSON, (c) the field list with lengths, decimals and what is
  required, and (d) ABAP TYPES for request and response with /ui2/cl_json name mappings (or
  xco_cp_json on ABAP Cloud) and a serialize/deserialize snippet. Offline: no SAP system, no
  network. Command line for the agent, an optional local page for the consultant. Use when a
  developer has to call or expose an S/4HANA OData/REST API from ABAP and needs the payload and
  the types. Triggers: JSON şablonu, request body, payload, OpenAPI, API_SALES_ORDER_SRV,
  CE_PURCHASEORDER, ABAP types from JSON, /ui2/cl_json, name_mappings, xco_cp_json, deep insert,
  "bu API'ye ne gönderiyorum", "JSON'dan ABAP tipi".
allowed-tools: Bash(python:*), Bash(py:*), Read, Write, Grep, Glob
author: "NTT DATA SAP kit"
---

# abap-json-architect: S/4HANA API -> JSON payloads and ABAP types

> **NTT Studio uyarlaması — `SCRIPTS_DIR` önsözü yok.** `<SCRIPTS_DIR>` bu skill'in kendi
> `scripts/` klasörü demek.
>
> SAP'a bağlanmaz (çevrim dışı OpenAPI dizini).

Touches no SAP system and opens no network connection. Everything comes from the bundled
specs (`<SCRIPTS_DIR>/data/specs.db`, stamped in `_meta.json`: source, date, sha256, terms)
or from a spec file the consultant downloaded themselves.

## The four commands

```bash
py <SCRIPTS_DIR>/architect.py list sales order            # search name, title, description
py <SCRIPTS_DIR>/architect.py list --kind odata-v4 purchase
py <SCRIPTS_DIR>/architect.py ops API_SALES_ORDER_SRV      # numbered operations: method, path, summary
py <SCRIPTS_DIR>/architect.py show API_SALES_ORDER_SRV --op 2
py <SCRIPTS_DIR>/architect.py show API_SALES_ORDER_SRV --op 2 --part minimal,abap --target cloud
py <SCRIPTS_DIR>/architect.py show API_SALES_ORDER_SRV --op 2 --out <project folder>/api/sales_order_create
```

- Choose the operation with `--op <no>` from `ops`. `METHOD PATH` also works
  (`show API_SALES_ORDER_SRV POST /A_SalesOrder`), but OData paths carry quotes and
  parentheses (`/A_SalesOrder('{SalesOrder}')`) that shells mangle; the number is safer.
  The numbers come from the spec, so read them from `ops` each time instead of reusing one.
- `--part` is any of `url,request,minimal,response,fields,abap` (default: all).
- `--target classic` (default) is `/ui2/cl_json` for on-premise and private cloud;
  `--target cloud` is `xco_cp_json` for ABAP Cloud. Ask which one if the brief does not say.
- `--expand-request N` (default 1) is how many navigation levels the request carries
  (deep insert: header with items and partners). `--expand-response N` (default 0) is the
  response with `$expand`. Navigation left out is listed at the end of the output.
- `--out <dir>` writes `request.json`, `request_minimal.json`, `response.json`,
  `request_fields.csv`, `response_fields.csv`, `types.abap`. `--json` gives everything as one object.

## What to tell the consultant

1. **Minimal is the spec's `required` list, not the business minimum.** SAP marks the key
   as required even where the system numbers the document (`SalesOrder` in
   `A_SalesOrderType-create`), and customising decides what a create really needs (sales
   area, sold-to party, items). Say both, every time.
2. **GET and DELETE have no body.** The request is the URL: show it with its path and
   query parameters. A `204` answer is "no response body" -- say exactly that.
3. **Every `" guess:` in the TYPES is an assumption.** The mapping and the reasons are in
   [references/ABAP_MAPPING.md](references/ABAP_MAPPING.md): decimals become
   `p LENGTH n DECIMALS s` from the spec's precision and scale, ISO dates `d`, OData V2
   `/Date(ms)/` stays `string`, `date-time` is `timestampl` (a guess). Read that file before
   promising a type.
4. **Names.** ABAP names are at most 30 characters; a longer one is cut deterministically
   (head + `_` + 4 hex characters of its hash) and listed under "names shortened". With
   `/ui2/cl_json` the name-mapping table restores the JSON name; with `xco_cp_json` there
   is no per-field mapping, so a shortened or non-PascalCase name (`d`, `results`, `value`,
   `@odata.count`, `to_Item`) is listed as "xco cannot map" and must be renamed by hand.
5. **Serialize with `compress = abap_true`**, or every empty field goes to SAP.

## A spec that is not bundled

`list` finds nothing, or `ops`/`show` answer "is not in the bundled spec set": the API is
not one of the 1,176. Tell the consultant to download it **with their own api.sap.com
account** -- open the API's page on the SAP Business Accelerator Hub, download the API
specification as JSON -- and pass the file:

```bash
py <SCRIPTS_DIR>/architect.py ops --spec-file "<path to the downloaded .json>"
py <SCRIPTS_DIR>/architect.py show --spec-file "<path>" --op 3
```

Never ask for, store or use a password, a shared account or a cookie, and never try to
download a spec yourself. A SOAP service has no REST/OData operations here; say so.

## The local page (optional, for the consultant)

```bash
py <SCRIPTS_DIR>/architect.py serve
```

It starts a small server on this computer only, opens the page **in the consultant's
browser by itself**, prints "opened in your browser" and the port, returns at once and stops
after 60 idle minutes. Start it only when the consultant asks for the page. Do not try to
open, fetch or test the page yourself: you have the same answers on the command line, and
the agent shell refuses loopback addresses on purpose. The page shows the same eight things
as `show` (URL, required and full request, response, fields, types, mapping, usage, guesses)
and takes a downloaded spec file too; the file never leaves the computer.

## Credits and terms

The specs are SAP's content from the SAP Business Accelerator Hub; its terms of use apply
(see `THIRD_PARTY_NOTICES.txt`). The approach -- full and required-only examples from the
OpenAPI schema, the field list, the URL with parameters -- follows Doğukan Durak's
`sap-api-distill` (template_build.py); the code and the page here are the kit's own.
