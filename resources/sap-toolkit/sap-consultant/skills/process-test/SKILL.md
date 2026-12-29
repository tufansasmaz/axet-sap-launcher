---
name: process-test
description: >
  Test that a development WORKS the way the business process expects: run the program or
  transaction in SAP GUI for HTML (WebGUI) step by step with the test case's inputs, read what
  the screen and the message bar actually say, compare it with the expected result, capture a
  screenshot of every step, and — if asked at the start — write the house test document
  (.docx) with the screenshots. For the module consultant testing what the ABAP consultant
  built; also runs the developer's ABAP Unit tests on the read-only surface. Asks in chat
  before any step that would create a business document. DEV / QA only, never production.
  Triggers: süreç testi, fonksiyonel test, kabul testi, UAT koş, test et, çalışıyor mu,
  geliştirmeyi test et, test dokümanı, test kanıtı, ekran görüntülü test, process test,
  functional test, acceptance test, run the UAT, "VA03 ekranına gir", işlem kodunu aç.
allowed-tools: Bash(node:*), Bash(py:*), Bash(python:*), Read, Write, Edit, Grep, Glob
author: "NTT DATA SAP kit"
---

# process-test: does it work, in the process?

> **NTT Studio uyarlaması — MCP ve `adt_call.py` yok, HTTP var.** `adt_*` araçları yerel ADT
> kapısından çağrılır: `POST $ABAP_HTTP_URL/tool/<araç>` (ortamda yoksa `http://127.0.0.1:8787`),
> başlık `Authorization: Bearer $ABAP_HTTP_TOKEN` (jetonu ekrana basma, dosyaya yazma). Aşağıda
> `py <SCRIPTS_DIR>/adt_call.py <araç> '<json>'` geçen her yer aynı JSON gövdeyle bu istek demek;
> sunucuyu kendin başlatma. Kapının ardındaki yüzey role ve sisteme göre değişir: teknik danışman
> + DEV'de yazma araç seti (her yazma NTT Studio'da onay penceresi açar), diğer her durumda salt
> okunur araç seti; `GET /health` listeyi verir. `<SCRIPTS_DIR>` bu skill'in kendi `scripts/` klasörü.
>
> - **Bu dağıtımda SAP'ta belge YARATILMAZ.** Ekran sürücüleri `sap-enduser-doc`'unkiler ve
>   orada kaydetme kapalı (`allowSave` yok sayılır): kaydeden, deftere nakleden ya da ters kayıt
>   yapan adım reddedilir. Test verisi gerekiyorsa mevcut belgeyi ara; yoksa danışmana belgeyi
>   kendisinin yaratmasını söyle, sonra o belgeyle devam et.
> - Salt okunur yüzeyde `adt_unit_test` kapalı (NTT Studio kararı): geliştiricinin unit testlerini
>   koşmak geliştiricinin işi; sonucu ondan iste.

The technical side (does the code do what the TS says) is `abap-unit-test`'s, and the ABAP
consultant runs it. This skill answers the other question: when a user runs it with real
inputs, in the order the process has them, does the system do what the FS asked for? Same
test case IDs, same run file (`references/TEST_CASES.md`), so both halves end up in one
document.

**Only "go into screen X"** (no test case, no document): skip the steps below and follow
`<skills>/sap-enduser-doc/references/SCREEN_DRIVERS.md`, section 5. Same route, no questions about a document.

**Which one:** deciding WHAT to test (which document types the system really uses, which were
never covered) is `test-scenarios`, read-only; RUNNING a test case on screen and documenting it
is this skill.

## Step 0 — settle these first, before anything runs

1. **"Bu testi dokümante etmek ister misiniz?"** (in the person's language). Yes → every step
   is screenshotted and the house test document is written at the end. No → the same test
   runs, the result is told in chat, and only `tests.json` is kept.
2. **The system.** The connection's declared tier (`adt_logon` → `tier`): `DEV` or `QA` go on,
   `PRD` stops here. Undeclared in `.conn_adt` → the folder's `.ntt-profile.yaml` `risk:` declares it
   (`customer-dev` DEV, `customer-qa` QA, `customer-production` PRD; the launcher writes it from the
   system's kind); neither → ask once. A SID that looks like production is a reason to
   ask, never to proceed.
3. **On a yes to 1, the form — now, not at the end:** `py <SCRIPTS>/test_form.py form --key test_template`.
   `[OK]` → note the path it prints (a customer form, or none: the house document). Exit 2 (the
   brief names a form, not on this machine) → ask in the same breath: put the form at the printed
   path / write the house document / stop. Nothing runs before the answer.

## Step 1 — the test cases

**A Word or Excel document** (an FS, a TS, an analysis file) is read with `py <SCRIPTS>/doc_text.py "<file>" --out work/okunan/<name>.txt`, then the `.txt`: it also reads what Word embeds (HTML screen mock-ups, Excel field lists) that other readers drop; `--list` names them.

From the FS's test scenarios, a `sap-cr-handover` UAT script or a `test-scenarios` plan, in that
order (`references/TEST_CASES.md`). With an FS or a TS, start with
`py <SCRIPTS>/test_seed.py --doc "<FS.docx>" --run work/<task>/tests.json`: it brings the document's own
scenarios in and prints every requirement that has no test (`[NO TEST]`); say those to the person
with a proposed case each. Otherwise write `work/<task>/tests.json` with an ID, the
reference, the input and the **expected result of every case before running any of them**, and
show the list. Nothing written down → propose cases, and run only what the person confirmed.
An HR development (test employees, payroll simulation, P_ORGIN): `references/HR_SECTIONS.md`.

## Step 1b — test data: what each case stands on

Most developments need a document to exist before they can be tested (a report reads an
order, an exit fires on a delivery). Write each case's **precondition** in `tests.json`
("an open TA order, customer group B") and settle it before anything runs:

1. **Ask first:** "Bu koşulu sağlayan bir belge numaranız var mı?" A number given is used as
   it is, recorded as existing test data (`test_data`, `created_by_test: false`). Look in the tables
   first (`adt_sql`; on the read-only surface SQL is open for the project team); where SQL is
   closed, ask rather than guess.
2. **None exists: propose making one**, naming the transaction and the master data — order
   type, sales organization, distribution channel, division, customer, material, quantity.
   Master data comes from the FS, the brief or the person, **never invented**. If the
   customer or material itself does not exist, stop: the case is `BLOCKED` ("ana veri eksik").
   Creating master data is the customer's business, not this skill's.
3. **Rehearse without saving.** One capture run that fills every field and stops before
   Save, then ends the session (nothing is written). Show the person the last screenshot and
   what it says (net value, warnings, popups seen), then ask in chat: "VA01'de TA türünde,
   1710/10/00, müşteri 17100003, TG11 × 1 bir sipariş oluşturacağım (net 17,55 USD). Kaydedeyim
   mi?" The rehearsal is also how the walkthrough is debugged: a field that did not take, a
   popup (open contracts), an error mode that locks every field but one.
4. **On a yes only:** run the same walkthrough with `"allowSave": true` and the save step, `readMessage` after it,
   and read the number from the message bar. Give the save a long `settleMs` (45000): the
   first save on a system can compile programs, and a session closed mid-save rolls the
   document back (NS4: "Compiling RMCSS008", no order). **No message after a save is not
   "nothing happened":** before running again, find out whether the document exists — put a
   unique value in a reference field (Müşteri ref. `KIT-<case>-<time>`) and look for it (VA05
   for orders), or ask the person. A second run is a second document. Record it in `test_data` with
   `created_by_test: true`, how it was made and `approved_by` (who said yes, and when). A no
   makes the cases that need it `BLOCKED`.
5. The document lists the test data in its own section, so whoever comes later knows what
   the test left in the system and can reverse it.
6. **Taking one back** (cancel, reversal; "iptal et", "ters kayıt") is allowed the same way: DEV or
   QA, rehearsed, a yes per document. `<skills>/sap-enduser-doc/references/TEST_DATA.md`, "Taking a
   test document back", says how. Do not refuse it because the project is read-only: that is ADT.
7. **A program that would change other records too** (a batch job, no selection screen): list what it
   would take and ask for that run separately; same file, "A program that changes more than your record".

Ask again for every document; QA is no exception. Never on production.

## Step 2 — does the developer's code pass its own tests?

If the development has ABAP Unit tests, run them first: `adt_unit_test(name, object_type,
coverage=true)`. On the read-only surface this tool sits behind `ADT_RO_ALLOW_UNIT_TEST`, which
the module consultant's profile opens (2026-11-16); a workspace that pins it shut (QA, customer
production) says so — do not restart the server to get around it. Copy the result into
`unit_run` and the cases it covers. A failing unit test is a finding for the ABAP consultant;
the process test still runs, so they see both.

## Step 3 — run the process on the screen, in a window the person can see

**First the route** (2026-12-10): `py <skills>/sap-enduser-doc/scripts/screen_route.py --cwd <project folder>`
picks the way in the project's order: `webgui` → `capture.js`, as below; `sapgui-scripting` →
`sapgui_drive.py` with its own walkthrough (`<skills>/sap-enduser-doc/references/SCREEN_DRIVERS.md`);
`null` → stop and list the reasons. A fallback is said in one line before the run. The rules
below (visible run, ask before a save, `readScreen` / `readMessage` for the result) hold for
both; on all three drivers a save needs `"allowSave": true`, set only after the yes. A rehearsal
never carries it: pressing Save "to see the popup" saves where the client records nothing.

The WebGUI engine is `sap-enduser-doc`'s `scripts/capture.js` (WebGUI and Fiori, credentials from
`.conn_adt`, never printed). **Always with `"headed": true`**: a visible browser window opens on
the consultant's screen and the steps play in it, slowed down (`slowMoMs`, default 250) so they
can be followed, and the last screen stays up for a few seconds (`keepOpenMs`). Say so before
the first run: "Ekranınızda bir tarayıcı penceresi açılacak, adımları orada görebilirsiniz;
pencereyi kapatırsanız koşu durur." Without it the browser runs invisibly in the background --
right for a user manual, wrong for a test someone is accountable for, and the consultant would
be asked to approve a save they never saw. Only when the person asks for it ("arka planda yap")
is it left out; the rehearsal before a save is always visible.

**The route's driver and nothing else drives the screen** -- not a browser tool the host offers
(Claude in Chrome, a built-in browser pane, a Playwright MCP). Those act in the person's own
browser, in a tab that may sit behind other windows, and cannot sign in with `.conn_adt`, so
the person is asked to log in while a test waits (seen 2026-11-18: "WebGUI giriş sayfası
açıldı, lütfen kendin login ol"). `capture.js` opens its own window in front and signs in
itself. If no driver works, say what is missing (the route lists it); do not fall back to a
browser tool.

In a visible window, **click fields by their id** (`"click", "selector": "[id=\"M0:46:::0:34\"]"`,
ids from a `dumpInputs` step) rather than relying on where the cursor lands: on NS4 the same
walkthrough that worked headless typed the order number nowhere in a visible window, and the
report stopped with "P_VBELN zorunlu alanı doldurun".

One capture run per case: a walkthrough JSON with the case's inputs, a `screenshot` after
every step that shows something, and for the result:

- `readScreen` — the whole visible text of the screen into `<name>.txt` (the value a list or
  a screen printed). Use it for `actual`.
- `readMessage` — the status bar after a save or a check (`verifications.json`).

`baseUrl`: the route's `web_url`, port included (it is `ADT_EXTERNAL_URL` when the project has
one). The host alone reaches another port and answers 503.

```json
{ "baseUrl": "<the route's web_url>", "client": "100", "language": "TR", "transaction": "SA38", "headed": true,
  "steps": [
    {"action": "wait", "ms": 4000},
    {"action": "type", "text": "ZSD012_P_FATURA"}, {"action": "press", "key": "F8", "settleMs": 3000},
    {"action": "type", "text": "1000017"}, {"action": "press", "key": "Tab"},
    {"action": "screenshot", "name": "tc02-01-giris"},
    {"action": "press", "key": "F8", "settleMs": 3500},
    {"action": "readMessage", "name": "tc02-run"},
    {"action": "screenshot", "name": "tc02-02-sonuc"},
    {"action": "readScreen", "name": "tc02-ekran"}
  ] }
```

```bash
node <skills>/sap-enduser-doc/scripts/precheck.js
node <skills>/sap-enduser-doc/scripts/capture.js work/<task>/walk_tc02.json work/<task>/shots
```

Run it from the project folder (the one holding `.conn_adt`). Read
`sap-enduser-doc/references/webgui-capture.md` for the quirks (frames, slow first paint,
grid cells, value help). Two rules from it that matter here:

- **A failed logon is never retried in a loop.** `capture.js` stops on the logon page; look at
  `FAILED-logon.png` and fix the cause. A transaction with parameters in the URL
  (`*SA38 RS38M-PROGRAMM=...`) broke the logon form on NS4 — open `SA38` and type the name.
- **One transaction per run**; never resume a half-run session.

**Before a step that creates a business document** (an order, a delivery, a goods movement,
an invoice, a posting — any "Kaydet"/"Save"/"Post" that writes application data): **stop and
ask in chat**, naming the transaction, the document type and the key inputs: "VA01'de ZOR
türünde, müşteri 1000017 için bir sipariş oluşturacağım. Kaydedeyim mi?". Only a yes in chat
lets that step run; a no makes the case `BLOCKED` with the reason. After saving, read the
document number from the message bar and put it in the case's `document`. Ask again for every
such document; one yes is not a yes for the next. Never on production.

## Step 4 — compare and record

For each step, `actual` is the text read, `status` follows from comparing it with `expected`:
`PASSED`, `FAILED` (it ran and said something else), `BLOCKED` (could not run: no data, an
authorization, a dump, a "no" to a document), `NOT RUN`. Never mark PASSED from a screenshot's
look. A FAILED step makes the case FAILED; write what happened into `findings`.

## Step 5 — the document (only if the answer in step 0 was yes)

```bash
py <skills>/process-test/scripts/docs_layout.py dir --type Test --dev <ID> --jira <ID>   # prints <Test folder>
py <skills>/process-test/scripts/test_report.py check  --run work/<task>/tests.json
py <skills>/process-test/scripts/test_report.py render --run work/<task>/tests.json \
   --out "<Test folder>/Test_<OBJECT>.docx"
```

The document goes into the `Test/<Module>/<development>/` folder of the project's one docs layout
([`references/DOCS_LAYOUT.md`](references/DOCS_LAYOUT.md)); `tests.json` and the screenshots stay
in `work/<task>/`. The IDs come from the FS (`--from <the FS>`) or the person; exit 2 = none known, ask.

**The brief names a `test_template:`** (the customer's own form): add `--template "<project root>/<test_template>"` to `render`, and write the form's extra values into `tests.json` first (`references/TEST_CASES.md`, last section). Use the path step 0 printed and do not search or ask again: when the project has no copy, the script uses the one the brief ships (`[INFO]` says so); only `[FAIL] template not found` means neither exists: say so and where the brief says it is kept, and do not fall back to the house document unasked.

Otherwise the house Word theme (office-docx), the document language from `DOCUMENT_LANGUAGE.md`, the
screenshots cropped to what is on screen (originals kept). `check` refuses a document that
would claim more than was tested. Open the `.docx` and look at it before handing it over.
Report in chat: cases passed / failed / blocked, the documents created, where the file is.

## Measured on NS4, 16.11.2026

A report (`ZKQTS01_R`) run through SA38 with two cases: inputs typed, F8, `readScreen` read
"İndirim : 700" and "İndirim : 0" — both as expected; four ABAP Unit tests of its class passed
with 100 % statement coverage on the read-only path's tool; the run file rendered into a
four-page document with the cropped screenshots. `dumpDom` cut each element at 60 characters
and lost the printed value, which is why `readScreen` was added to `capture.js`.

Test data, same day: no order on NS4 fit `ZKQTS02_R` (it reads an order), so one was made.
The VA01 rehearsal found three things a blind save would have hit: the customer reference
is mandatory (after Enter the screen locks every field but that one), a popup for open
contracts on the material, and grid cells that lose what was typed when clicked during a
roundtrip. The person said yes in chat; the first save closed mid-compile and rolled back
(checked before retrying), the second saved order 6330 (17,55 USD); the report then read
"İndirim : 0,8775", as expected; the document lists TD-01 with who approved it.

## Not this skill

- Writing or fixing unit tests: `abap-unit-test` (ABAP consultant).
- Choosing WHAT to test across a module: `test-scenarios`. Writing the UAT script for the
  customer: `sap-cr-handover`. A user manual: `sap-enduser-doc`.
