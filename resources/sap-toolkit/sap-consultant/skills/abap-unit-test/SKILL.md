---
name: abap-unit-test
description: >
  Test that ABAP code WORKS, technically: read the class or program and what it depends on,
  write ABAP Unit test classes with test doubles for the database and the other objects, one
  test method per test case, activate, run them with coverage, and run the program once in
  WebGUI as a smoke test. If asked at the start, write the house test document (.docx) with the
  results and screenshots. For the ABAP consultant before handing a development to the module
  consultant; the same case IDs then carry into process-test. DEV only for writing tests.
  Triggers: unit test, ABAP Unit, birim testi, test sınıfı yaz, test double, kodu test et,
  çalışıyor mu, kapsam, coverage, teknik test, test dokümanı, LTC_, FOR TESTING.
allowed-tools: Bash(node:*), Bash(py:*), Bash(python:*), Read, Write, Edit, Grep, Glob
author: "NTT DATA SAP kit"
---

# abap-unit-test: does the code work?

> **NTT Studio uyarlaması — MCP ve `adt_call.py` yok, HTTP var.** `adt_*` araçları yerel ADT
> kapısından çağrılır: `POST $ABAP_HTTP_URL/tool/<araç>` (ortamda yoksa `http://127.0.0.1:8787`),
> başlık `Authorization: Bearer $ABAP_HTTP_TOKEN` (jetonu ekrana basma, dosyaya yazma). Aşağıda
> `py <SCRIPTS_DIR>/adt_call.py <araç> '<json>'` geçen her yer aynı JSON gövdeyle bu istek demek;
> sunucuyu kendin başlatma. Kapının ardındaki yüzey role ve sisteme göre değişir: teknik danışman
> + DEV'de yazma araç seti (her yazma NTT Studio'da onay penceresi açar), diğer her durumda salt
> okunur araç seti; `GET /health` listeyi verir. `<SCRIPTS_DIR>` bu skill'in kendi `scripts/` klasörü.
>
> - Test sınıfı `adt_write_class_include` (`include="testclasses"`) ile yazılır: kaynak dosyadan,
>   önce `%abap-code-review` + `axet_inceleme_kaydet`, sonra NTT Studio onay penceresi.
> - Salt okunur yüzeyde `adt_unit_test` kapalı (NTT Studio kararı); testler yalnız DEV'de koşar.
> - WebGUI duman testi hiçbir şey kaydetmez: `sap-enduser-doc` sürücülerinde kaydetme kapalı.

The process side (does a user get what the FS asked for) is `process-test`'s and the module
consultant runs it. This skill is the ABAP consultant's: tests in code, repeatable, run by
anyone with `adt_unit_test` (the module consultant's read-only surface can run them too).
Same test case IDs and run file as process-test — `references/TEST_CASES.md`.

## Step 0 — ask two things first

1. **"Bu testi dokümante etmek ister misiniz?"** Yes → results, coverage and the smoke-run
   screenshots go into the house test document at the end. No → the tests are written and run,
   the result is told in chat, `tests.json` is kept.
2. **The system**: `adt_logon` → `tier`. Writing test classes is a write: `DEV` only. In a QA
   workspace the writer is not installed and the read-only surface pins `adt_unit_test` shut,
   so unit tests are written and run on DEV; on QA only the smoke run (step 5) happens.

## Step 1 — the test cases

**A Word or Excel document** (an FS, a TS, an analysis file) is read with `py <SCRIPTS>/doc_text.py "<file>" --out work/okunan/<name>.txt`, then the `.txt`: it also reads what Word embeds (HTML screen mock-ups, Excel field lists) that other readers drop; `--list` names them.

**Start from the document's own scenarios:** `py <SCRIPTS>/test_seed.py --doc "<FS.docx>" --doc "<TS.docx>"
--run work/<task>/tests.json` brings them in and prints every FR and BR that has no test (`[NO TEST]`).
Then, from the TS (and the FS acceptance criteria behind it), one case per rule or branch that
matters and is not there yet: the normal path, each boundary, each error the code raises. Write them into
`work/<task>/tests.json` with an ID and the **expected result before writing any test**, and
show the list. The expected result comes from the TS/FS, never from what the code currently
returns — a test that asserts today's output proves nothing.

## Step 2 — read the code and its dependencies

`adt_get_source` the class (and its includes), then list what the code under test reaches out
to, because each one decides how the test isolates it:

| Dependency | Isolate with | Notes |
|---|---|---|
| `SELECT` on tables / CDS | `cl_osql_test_environment` (tables) · `cl_cds_test_environment` (CDS) | test data inserted into the double, never into the real table |
| another class via an interface | `cl_abap_testdouble=>create( 'ZIF_...' )` + `configure_call` | needs the dependency injected (constructor or setter) |
| a function module / BAPI / a class without an interface | a local test double behind `TEST-SEAM` / `TEST-INJECTION` | last resort, legacy code |
| `sy-datum`, `sy-uname`, time | pass them in, or a seam | a test that depends on the date fails next month |
| nothing (pure logic) | none | the cheapest test there is |

**Changing production code to make it testable** (adding an interface, a constructor parameter,
a seam) **is a change to the development: ask first**, say what and why, and do it in the same
transport. Never change the code under test to make a test pass.

## Step 3 — write the test class

```abap
"! Test cases TC-01..TC-04 (tests.json), one method each.
CLASS ltc_calculate DEFINITION FINAL FOR TESTING DURATION SHORT RISK LEVEL HARMLESS.
  PRIVATE SECTION.
    DATA mo_cut TYPE REF TO zcl_...   "class under test
    METHODS setup.
    "! TC-01 group A below the threshold
    METHODS tc01_group_a FOR TESTING.
ENDCLASS.
CLASS ltc_calculate IMPLEMENTATION.
  METHOD setup.
    mo_cut = NEW #( ).
  ENDMETHOD.
  METHOD tc01_group_a.
    cl_abap_unit_assert=>assert_equals( act = mo_cut->calculate( iv_amount = 1000 iv_group = 'A' )
                                        exp = 100 msg = 'TC-01: 1000 A -> 100' ).
  ENDMETHOD.
ENDCLASS.
```

- **One method per case, named after it** (`tc01_...`), the case ID in every `msg`. That is
  how a failure in the run maps back to a line of the document.
- `RISK LEVEL HARMLESS` and `DURATION SHORT` unless the test really needs more; a test that
  writes to the database is not harmless and is wrong here.
- Write it with `adt_write_class_include(name, include="testclasses", source_file, transport)`.
  A class in `$TMP` needs no transport (fixed 2026-11-16: it used to be refused); a class in a
  Z package takes ITS transport — ask, never invent one.
- A **report** (no class): its local test class goes at the end of the program source; that
  is a change to the program, so ask, then `adt_push` the program. Logic buried in FORMs that
  cannot be reached from a test is a finding to report, not a reason to skip the case.

## Step 4 — activate, run, read

`adt_syntax_check` → `adt_activate(object_type="class")` →
`adt_unit_test(name, object_type, coverage=true)`. Copy `passed/failed/errors`, the coverage
(`statement`, `branch`, `procedure` percentages) into `unit_run`, and set each case's `status`
and `actual` from the run. A failed test is either a **code defect** (the expected result is
right) — report it to yourself or the developer, do not "fix" the expectation — or a **test
defect** (wrong setup, wrong double) — fix the test and say so. Optional: `adt_atc_check` on the
class; its findings go into `findings`.

## Step 5 — smoke run on the screen (when the development has a screen)

Unit tests do not open the program. Run it once the way a user would — selection screen, F8,
the result — through `sap-enduser-doc`'s `screen_route.py` and the driver it picks
(`capture.js` for WebGUI, `sapgui_drive.py` for SAP GUI scripting), exactly as `process-test`
describes (its step 3: walkthrough JSON with `"headed": true` so the consultant watches it in a visible
window, `readScreen` for the value on screen, `readMessage` for the status bar, one screenshot
per step). This catches what unit tests cannot: a dump in a FORM, a missing
text element, an authorization check, a screen that does not open. **Before any step that would
create a business document, ask in chat**, as process-test does. Record it as its own case
(`TC-.. smoke`) with `steps`. When the program needs a document to exist first (it reads
an order), follow process-test's step 1b: ask for a number, or rehearse the creation without
saving, show it, and save only on a yes; it goes into `test_data`.

## Step 6 — the document (only if the answer in step 0 was yes)

```bash
py <skills>/abap-unit-test/scripts/docs_layout.py dir --type Test --dev <ID> --jira <ID>   # prints <Test folder>
py <skills>/abap-unit-test/scripts/test_report.py check  --run work/<task>/tests.json
py <skills>/abap-unit-test/scripts/test_report.py render --run work/<task>/tests.json \
   --out "<Test folder>/Test_<OBJECT>.docx"
```

The document goes into the `Test/<Module>/<development>/` folder of the project's one docs layout
([`references/DOCS_LAYOUT.md`](references/DOCS_LAYOUT.md)); `tests.json` stays in `work/<task>/`.
The IDs come from the FS (`--from <the FS>`) or the person; exit 2 = none known, ask.

Then hand `tests.json` (and the shots) to the module consultant: process-test adds its cases to
the same file, and the next render is one document for both. Report in chat: passed / failed,
coverage, findings, where the file is.

## Measured on NS4, 16.11.2026

`ZCL_KQ_TST_IND` ($TMP): four cases written as `ltc_calculate`, include written without a
transport (local class), activated, 4/4 passed, coverage statement 5/5, branch 3/3, procedure 1/1;
the same call on a Z-package class without a transport was still refused. Two engine defects
were found and fixed on the way: the include write demanded a transport for a `$TMP` class, and
coverage always came back empty because S/4HANA puts the totals on the object node, not on the
root the parser read.

## Not this skill

Process / acceptance testing by the module consultant: `process-test`. A review of the code
against the standard: `abap-code-review`, `abap-code-checker` (which also runs the unit tests
as one of its release gates).
