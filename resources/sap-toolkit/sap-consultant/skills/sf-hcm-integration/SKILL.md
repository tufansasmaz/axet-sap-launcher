---
name: sf-hcm-integration
description: >
  The SuccessFactors Employee Central to S/4HANA HCM replication, seen from the HCM side: which
  replication customizing is filled, what each EC code list, key and country field becomes in HCM
  (the mapping document, Turkish or English), what the project still has to fill before the first
  employee arrives, whether a maintained row points at a wage type, action, pay scale, company code
  or personnel area that does not exist, and where a replicated employee failed and why. Reads only;
  never calls SuccessFactors. Use for "SF entegrasyonu", "EC replikasyonu", "Employee Central",
  "SF eşleme", "kod değeri eşlemesi", "T77SFEC", "HRSFEC", "replikasyon hatası", "çalışan neden
  aktarılmadı", "pay component", "event reason", "core hybrid".
allowed-tools: Bash(python:*), Bash(py:*), Read, Write, Grep, Glob
author: "NTT DATA SAP kit"
---

# sf-hcm-integration: what EC sends, what HCM makes of it

> **NTT Studio uyarlaması — MCP ve `adt_call.py` yok, HTTP var.** `adt_*` araçları yerel ADT
> kapısından çağrılır: `POST $ABAP_HTTP_URL/tool/<araç>` (ortamda yoksa `http://127.0.0.1:8787`),
> başlık `Authorization: Bearer $ABAP_HTTP_TOKEN` (jetonu ekrana basma, dosyaya yazma). Aşağıda
> `py <SCRIPTS_DIR>/adt_call.py <araç> '<json>'` geçen her yer aynı JSON gövdeyle bu istek demek;
> sunucuyu kendin başlatma. Kapının ardındaki yüzey role ve sisteme göre değişir: teknik danışman
> + DEV'de yazma araç seti (her yazma NTT Studio'da onay penceresi açar), diğer her durumda salt
> okunur araç seti; `GET /health` listeyi verir. `<SCRIPTS_DIR>` bu skill'in kendi `scripts/` klasörü.
>
> - `hr_rfc.py`'nin `sql` yolu NTT Studio'da `adt_sql`'i doğrudan bu HTTP kapısından okur.
> - QA/PRD'de kişisel veri tabloları `GR_PII` ile reddedilir; onayı yalnız kullanıcı verir.

> **Status: run on NS4 (S/4HANA HCM, 27.11.2026)**, which has the built-in EC replication
> (package `PAOC_PAD_SE_SFEC`) and no project using it: 56 code lists read, 31 open items, 0
> errors, no employee replicated. What each code and key becomes in HCM was read in SAP's own
> classes (`references/EC_MAPPING.json`, each entry names its method). **Not measured:** a system
> with replicated employees (`status` has only seen empty tables), the SFIHCM add-on (ECC), the
> SuccessFactors side.

## Rules

- **Reads only.** Free SQL through the project's ADT surface. Nothing is written to SAP and nothing
  is sent to SuccessFactors; there is no tenant to call and the role has no credentials for one.
- **The system decides, not the file.** Every table is read from the system; `EC_MAPPING.json` only
  says what a table cannot (the HCM field a code lands in, which table proves the value, what happens
  without a row). An entry is there only when the class was read; anything else is printed as "not
  read by the kit". Do not fill that gap from memory in the document.
- **A gap is not a fault.** On a system that replicates nobody yet, the open items are the list a
  project fills (`[OPEN]`); only a maintained row that points at nothing is an error (exit 1).
- **The fix is the consultant's.** A missing mapping row goes in with `hr-config` (customizing, on DEV,
  check mode first); this skill never writes one.

## Commands

```bash
py <SCRIPTS_DIR>/sf_mapping.py inventory --cwd . [--country TR]
py <SCRIPTS_DIR>/sf_mapping.py mapping   --cwd . --country TR --molga 47 [--lang tr|en] [--out <dir>]
py <SCRIPTS_DIR>/sf_mapping.py check     --cwd . --country TR --molga 47
py <SCRIPTS_DIR>/sf_mapping.py status    --cwd . [--pernr 79]
```

`--cwd` is the project's system folder. Exit 0 nothing wrong, 1 errors (a maintained row points at
nothing), 2 could not read (SQL closed in this workspace).

- `inventory`: every replication table with its owner (SAP, customer, runtime) and row count, and
  the classes a country runs through.
- `mapping`: the mapping document, `SF_HCM_Mapping_<country>.md` and `.csv` (`;`, UTF-8) in
  `docs/_Project/Integration/` (`scripts/docs_layout.py`, `references/DOCS_LAYOUT.md`). Nine
  sections: setup, infotypes, code values (mode, HCM field, SAP and customer rows), keys, customer
  fields, pay and dates, the country's own fields, what the project fills, errors. The words follow
  `--lang` (`references/DOCUMENT_LANGUAGE.md`); settle the language first (the brief's `language`,
  else ask). For Word: `office-docx`'s `build_docx.py` with the same `--lang`.
- `check`: the same reading as `[ERROR]` and `[OPEN]` lines.
- `status`: employees mapped EC to PERNR, replication status counts, persons in quarantine, and every
  error message with its text from T100; `--pernr` narrows it to one employee.

## How a code value is decided (SAP's order)

The mode of an EC code list comes from the customer's row for the country, else SAP's for the
country, else the customer's for all countries, else SAP's (`T77SFEC_CVPROPC` / `_CVPROPS`, as
`CL_HRSFEC_CODE_VALUE_MAPPING=>GET_DT_PROPERTIES_WITH_VAL` reads them). Mode `C` reads only the
customer's table: without a row the HCM side does what `EC_MAPPING.json` says for that list, which
is not the same everywhere (measured): an employee class without a row writes an error for the
employee, an event reason without one leaves MASSG empty, a pay component or pay scale without one
is taken as the EC code itself.

The tables, their owners and what NS4 held: `references/MAPPING.md`.
