# The test run file (`tests.json`) — shared by abap-unit-test and process-test

One development, one list of test cases, one file. The ABAP consultant fills the technical
side (`unit`), the module consultant the process side (`steps`), each under the same case ID,
so the document shows per acceptance criterion whether it was tested in code, on screen, both
or not at all. Both skills ship this page and `scripts/test_report.py` unchanged; a test holds
the copies equal.

## Where the cases come from

In this order, and say which one you used:

1. **The FS's and the TS's test scenarios section** (`fs-generator` and `ts-generator` write one),
   read by script, not retyped:
   ```bash
   py <SCRIPTS>/test_seed.py --doc "<FS.docx>" --doc "<TS.docx>" --run work/<task>/tests.json
   ```
   Every scenario becomes a case, every FR and BR is kept in `requirements`, and each one no
   scenario covers is printed as `[NO TEST]`. Tell the person those before anything runs and
   propose a case for each, or write in `scope` why it is not tested; what is left is listed in the
   document under "Testi Olmayan Gereksinimler". Run it again after the FS changed: cases that are
   there keep their results, new ones are added, a scenario that now reads differently is named.
   Exit 1 = no scenario table (a customer's own form, an old FS): write the cases by hand; each
   acceptance criterion becomes a case with its section number as `ref`.
2. **A UAT script** from `sap-cr-handover`: each step with an expected result is a case.
3. **A `test-scenarios` plan** (document types in use): each scenario is a case.
4. Nothing written down: propose cases from the TS and the code, show them, and let the
   person confirm or change them **before** anything runs. A case nobody agreed to is not
   a test of what was asked for.

## The file

```json
{
  "title": "ZSD_FATURA_KONTROL — Test Dokümanı",
  "lang": "tr",
  "system": "DS4 (DEV)", "client": "100",
  "object": "ZCL_SD012_FATURA, ZSD012_P_FATURA", "transport": "DS4K900431",
  "tested_by": "Ad Soyad", "date": "16.11.2026",
  "scope": "What is tested and what deliberately is not (one paragraph).",
  "unit_run": {"object": "ZCL_SD012_FATURA", "passed": 6, "failed": 0, "errors": 0,
               "coverage": "Komut %87 (41/47) · Dal %75 (9/12)"},
  "test_data": [
    {"id": "TD-01", "what": "Standart sipariş, müşteri grubu B", "document": "6331",
     "how": "VA01, TA 1710/10/00, müşteri 17100003, TG11 x 1", "created_by_test": true,
     "approved_by": "Ad Soyad, sohbette 16.11.2026 14:05"}
  ],
  "cases": [
    {"id": "TC-01", "ref": "FS 5.2", "description": "Kredi limiti aşılınca uyarı",
     "expected": "ZSD 042 uyarısı", "actual": "ZSD 042 uyarısı", "status": "PASSED",
     "unit": {"class": "LTC_CREDIT", "method": "TC01_LIMIT_EXCEEDED"}},
    {"id": "TC-02", "ref": "FS 5.2", "description": "VA01 ile sipariş, limit içinde",
     "expected": "Sipariş kaydedilir, uyarı yok", "actual": "4500001234 kaydedildi",
     "status": "PASSED", "document": "4500001234",
     "steps": [
       {"no": 1, "action": "VA01, sipariş türü ZOR", "input": "Müşteri 1000017",
        "expected": "Başlık ekranı", "actual": "Başlık ekranı", "status": "PASSED",
        "shot": "tc02-01-baslik.png"}
     ]}
  ],
  "requirements": {"FR-001": "text from the FS (written by test_seed.py)"},
  "findings": ["TC-05: ... (what failed, where, who is told)"],
  "conclusion": "One paragraph: ready / not ready, and why.",
  "approvers": [{"role": "ABAP danışmanı", "name": ""}, {"role": "Modül danışmanı", "name": ""}]
}
```

- `status` is one of `PASSED`, `FAILED`, `BLOCKED` (could not be run: no data, an
  authorization, a dump before the step), `NOT RUN`. Nothing else.
- `expected` is written **before** the run. A PASSED case with no expected result is refused.
- `actual` is what was read — from `adt_unit_test`, from the screen text (`readScreen`), from
  the message bar (`readMessage`) — never from what the screenshot "looks like".
- `shot` paths are relative to `tests.json`. Keep the originals; the document uses cropped
  copies in `_doc/`.
- `document`: the business document a step created (order, delivery number). Say it; the
  person may have to reverse it.
- `precondition` (per case): what must exist before it runs; `test_data` (per case): the
  `TD-..` ids it uses. Top-level `test_data` lists each one: its number, how it came to be,
  and — when the test created it — who approved it in chat. `check` refuses created test data
  without a number or an approver, and a case pointing at a `TD-..` that is not listed.

## Turning it into the document

```bash
py <skill>/scripts/test_report.py check  --run work/<task>/tests.json
py <skill>/scripts/test_report.py render --run work/<task>/tests.json --out "docs/Test/<Module>/<development>/Test_<OBJECT>.docx"
```

`check` refuses, before any Word file exists: an unknown status, a PASSED case with no expected
result, no actual result or no evidence, a PASSED case with a FAILED step, a missing screenshot, a repeated case ID.
`render` writes the Markdown next to `tests.json` and the `.docx` with office-docx in the house
theme (eyebrow "Test Dokümanı" / "Test Document", the classification, the table of contents).
The document's fixed words are in `DOCUMENT_LANGUAGE.md`; `lang` (or `--lang`) picks Turkish or
English and every heading and column follows it.

## The customer's own form (`test_template:`)

Usually the kit's document above. When the customer insists on its own test form, the project
brief names it in one line, `test_template: docs/_Project/Templates/<form>.docx` (`.docx` or
`.dotx`, a path from the project root), and the document is written INTO that form:

```bash
py <skill>/scripts/test_report.py render --run work/<task>/tests.json --template "<project root>/<test_template>" --out "<Test folder>/Test_<OBJECT>.docx"
```

The same check runs first; only the paper changes. The form carries placeholders, put in once
by hand (`scripts/test_form.py` lists them; `test_form.py check --template <form>` shows what a
form carries): `{{run.<key>}}`, `{{case.<key>}}`, `{{step.<key>}}`, `{{data.<key>}}`,
`{{case.no}}`, `{{step.status_label}}`, `{{step.shot}}` (the picture), and `{{#cases}}` /
`{{/cases}}` around what repeats per case. A form asks for values the kit's document does not;
write them into the run file when the brief names a form:

- top level: `jira`, `module`, `dev_title`, `tcodes`, `integrations` (whatever the form's
  identity block asks), in the form's language;
- per case: `kind` ("Pozitif Test" / "Negatif Test", the form's words);
- per step: `tcode`.

A value left out is left empty in the form and named on the console (`[WARN] left empty`); fill
it and render again rather than handing over a form with holes.
