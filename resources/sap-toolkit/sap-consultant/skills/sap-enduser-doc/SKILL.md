---
name: sap-enduser-doc
description: Generate polished, end-user-facing Word (.docx) documentation, in the kit's house style, for existing SAP classic GUI (dynpro/ALV) programs and Fiori/UI5 apps in the launchpad. Use this skill whenever the user wants to create user documentation, a user manual, "kullanıcı dokümanı", "son kullanıcı dokümantasyonu", a training guide, or a how-to guide for a custom SAP report, transaction or Fiori app — even if they only say "document this program", paste a launchpad link (`/sap/bc/ui2/flp...#Object-action`), or mention a Z-program/tcode and end users. The skill analyzes the source, interviews the consultant for business context, captures annotated screenshots from SAP GUI for HTML (WebGUI) or the Fiori launchpad via Playwright, and renders a Word document (a branded PDF beside it on request).
---

# SAP End-User Documentation Generator

> **NTT Studio uyarlaması — MCP değil, HTTP; ve kurulum gerektiriyor.**
> `adt_*` araçları MCP'den değil yerel ADT kapısından çağrılır —
> `POST http://127.0.0.1:8787/tool/adt_search`, `.../adt_get_source`. Kapının ardındaki
> motor role ve sisteme göre `sap-adt` ya da `sap-adt-readonly` olur; bu skill'in
> ihtiyacı olan iki araç da her iki yüzeyde var, o yüzden fark etmez. **Yazma yüzeyi
> açık olsa bile bu skill SAP'a yazmaz** — ürettiği şey bir Word dokümanı.
>
> **Kaydetme bu dağıtımda kapalı.** Yukarı akışta bir yürüyüş `"allowSave": true` ile SAP'ta
> kaydedebiliyor (test belgesi yaratma, ters kayıt). NTT Studio'da sürücüler (`capture.js`,
> `sapgui_drive.py`, `desktop_drive.py`) bu anahtarı yok sayar: kaydeden, deftere nakleden ya da
> ters kayıt yapan her adım reddedilir, hangi sistem olursa olsun. Test verisi gerekiyorsa mevcut
> belgeyi ara; yoksa danışmana belgeyi kendisinin yaratmasını söyle. `allowSave` koyma.
>
> Ayrıca bu skill **tek başına çalışmaz**: Node 18+, `npm install` (playwright, marked,
> sharp, mermaid) ve makinede kurulu bir Chromium ister. Bunlar paketle GELMİYOR ve
> otomatik kurulmuyor; kullanıcı onaylı, tek seferlik bir adım. İşe başlamadan önce
> `node scripts/precheck.js` çalıştır ve eksikse dokümana değil kullanıcıya dön.

A business-language user guide, delivered as **Word (.docx) in the kit's house style** (the same look as the FS, TS and test document), for an existing SAP classic GUI program (report, ALV, dynpro transaction) or a launchpad Fiori/UI5 app, for **SAP end users at the customer** — what it does and how to use it, zero jargon. Rendered from Markdown, with Mermaid diagrams and annotated screenshots. A PDF is made only when the consultant asks for one, beside the Word file.

**Which mode.** A transaction code or a `/sap/bc/gui/sap/its/webgui` link is the classic mode — everything below applies as written. A launchpad link (`/sap/bc/ui2/flp...#Object-action`) or a named Fiori app is the **Fiori mode**: the same phases, with the differences under "Fiori apps" and the capture rules in `references/fiori-capture.md`.

## Non-negotiable principles

1. **Task-oriented, not screen-oriented.** Structure the document around what the user is trying to accomplish ("Aylık stok raporunu nasıl alırım?"), never around the program's menu/feature structure.
2. **Scenario drives everything.** The scenarios come, in this order, from (a) **the development's FS, when it has test steps** — its scenarios, steps and values, in its order (Phase 1); (b) the field values already stored in the SAP variant the user named; (c) the program itself — the ABAP analysis and records that exist on the system, checked in WebGUI (Phase 3); a scenario confirmed in the interview overrides any of them. Never invent, blend, or partially overwrite either — do not type new values into an existing variant's fields, and do not caption a screenshot with numbers that were not actually on screen.
3. **Code tells you *what*, a confirmed source tells you *why*.** ABAP analysis produces skeletons (field tables, message lists). Business meaning comes from the consultant interview when one happens, otherwise only from what the code and the captured run demonstrably show. If the "why" is not in the code, not on screen, and nobody can be asked, **omit the sentence/field/row** — no placeholder (principle 7).
4. **No production data.** Screenshots come from a test/quality system with representative, non-sensitive data. The production check is the connection's **declared tier**, never the system name: `adt_logon` returns `tier` and `tier_declared` (from `ADT_SAP_TIER` in `.conn_adt`, the same rule sap-adt follows). `PRD` → hard stop. Not declared in `.conn_adt` → the project folder's `.ntt-profile.yaml` `risk:` is the declaration (`customer-dev` → DEV, `customer-qa` → QA, `customer-production` → PRD: the launcher writes it from the system's kind the person chose); only when neither says it, ask once before capturing anything. A SID that merely looks like production (`PRD`, `P01`) is a reason to ask, never a reason to proceed or to stop on its own. In the interview, also confirm the data is safe to show the customer.
5. **One language throughout.** Default Turkish (`sap-language=TR` in WebGUI so screen labels match the text). Another language switches the document language and the WebGUI logon language together.
6. **The cover title is always dynamic**: the **real functional business/program name** from the analysis or metadata (e.g. "Ertelenmiş Vergi Raporu"), else the transaction code — never "SAP Kullanıcı Dokümanı", never repeating "Kullanıcı Dokümanı" (the subtitle carries it). `render.js` enforces it too (`resolveCoverTitle`). The YAML front-matter fields appear only in the cover's info table and the header/footer (`render.js` separates them); never repeat the metadata in the body or the contents.
7. **Unverifiable information never goes into the document.** Department, usage frequency, exact business purpose, support contact, business rules and the like: write them when the ABAP analysis, the SAP screens, existing metadata or verified project content reliably give them. When they do not, write **no explanation, warning, note or placeholder** — nothing like "doğrulanamadı", "teyit edilmesi önerilir", "danışmanla kontrol edilmelidir", "bilgi paylaşılmamıştır". Remove the sentence, row or field entirely. Missing or unverifiable topics are reported to the user only in the end-of-task report (in chat) or on the "Kalan işler" line of `SESSION_HANDOFF.md` — never inside `document.md` or the PDF.

## When this skill is not the right tool

A technical audience ([`../as-built-doc/SKILL.md`](../as-built-doc/SKILL.md), `fs-generator` / `ts-generator`); nothing built yet; a UI that is neither WebGUI nor UI5 in the launchpad (Web Dynpro, non-SAP web, desktop-only — `capture.js` knows only those two); customer **production** (principle 4, and the tier-3 install gate); a single quick screenshot.

## Default trigger — one sentence is enough

The consultant's Turkish trigger, quoted as the literal input: **"`<İŞLEM_KODU>` işlem kodunda `<VARYANT>` varyantı için son kullanıcı dokümanı oluştur"** (or equivalent). **With a tcode and an existing variant** it runs the flow below unattended. **With a tcode alone** the scenarios come from the development's FS test steps when it has them, otherwise from the program and the system's own records (Phase 1, Phase 3) — not from a question. This is the default behaviour.

The run: PRECHECK and the form check (stop on failure) → resume from `SESSION_HANDOFF.md` if it exists → the development and its FS (Phase 1) → Phase 2 → Phase 4 with the variant **selected without altering any of its field values**, the normal user flow (F8/Enter), `readMessage` after critical steps → Phase 5 from what was observed (unconfirmed content left out, principle 7) → Phase 6 → handoff and end-of-task report. Ask only on a genuine ambiguity or safety condition (tier production or undeclared, variant not found, an unexpected confirm/delete dialog). Tcode, program and variant are runtime inputs (Operating rule 7).

**Fiori form:** "`<launchpad link>` için son kullanıcı dokümanı oluştur". Same steps, with the Fiori differences; the task folder is `work/<intent>/` (e.g. `work/konfUrun-manage/`).

## Fiori apps — what changes

Read `references/fiori-capture.md` before writing a Fiori walkthrough (`describeApp`, selectors, value-help fields, messages). The gates stay here:

1. **Discovery is a short first run**: logon, `describeApp`, one screenshot — app id and title (the cover title's first candidate), OData service, pages, every visible control and label. `logon-system` in `verifications.json` must be the SID the connection's tier was declared for (principle 4); a different SID is a stop.
2. **Analysis reads the backend**: labels come from `describeApp` verbatim; meaning lives in the OData service — `adt_search` the service (`ZPP_..._SRV`), read its `*_DPC_EXT` for `MESSAGE` / `RAISE` texts and checks, or for a CDS app the view, metadata extension and behaviour definition. No selection screen to inventory.
3. **Buttons that change data** are pressed only when the consultant has said the system may be written to, and verified with `readMessage` right after.
4. **Remove the template's WebGUI note** ("ekran görüntüleri web arayüzünden alınmıştır").

## Operating rules (apply to every phase)

1. **Install nothing unasked: ask once, then install it yourself.** For missing **npm packages**, ask one question, *"Doküman araçlarının paketleri eksik, kurayım mı? (bir kez)"*, and on yes run `node scripts/deps.js --install` yourself, then PRECHECK again; `deps.js --install` also fetches Chromium itself when no usable build exists (the same yes covers it). **Chromium** is installed by the kit (first setup and every update). If a script still reports it missing, ask *"Chromium eksik, kurayım mı?"*, and on yes run `py -m pip install playwright` and then `py -m playwright install chromium` yourself. Never show these commands to the user or ask them to run anything. Without that yes nothing is installed, and nothing is installed mid-capture: never a bare `npm install` or `npx playwright install`, and never delete or clear a Playwright lock file to "fix" a launch failure.
2. **One tool call at a time.** `screen_route.py` → `precheck.js` → `capture.js` (or `sapgui_drive.py`) → `annotate.js` → `render.js` → `to_word.py` strictly in sequence, each result read before the next; nothing parallel on the same SAP session, folder or output file.
3. **No silent retries.** A timeout, a non-zero exit, a 403/400 from SAP/WebGUI, a dropped connection or an empty result: stop, surface the exact error, wait. No re-run hoping it works, no loop, no reinstall or cache clearing. `capture.js` already stops on a failed step or a still-on-logon-page state — never wrap it in a retry loop.
4. **Scope file access to the current task.** No recursive workspace scan; never open, grep or load `node_modules/`, `.git/`, `build/`, `dist/`, `output/`, `logs/`, screenshots beyond those you QC, recordings, browser profile/cache dirs, or another task's `work/<other-task>/`. One folder per task, `work/<TCODE>__<VARIANT>/` (or `work/<TCODE>/`); stay inside it.
5. **Keep tool output small.** Exit code and the last relevant lines. Full ABAP source, `dumpDom`/`dumpInputs` JSON and raw logs are read for the fields needed, never pasted into the conversation, `analysis.md` or `document.md`; no screenshot bytes/base64.
6. **Credentials never touch text you produce.** `SAP_WEBGUI_USER`/`SAP_WEBGUI_PASS` come from the environment, auto-loaded from the project's `.conn_adt` by `scripts/env.js` — never a value you type or infer, never asked for in chat. Never echo them or write them into `analysis.md`, `walkthrough.json`, `SESSION_HANDOFF.md`, screenshots, metadata, logs or chat — not even partially. A script or file with a literal username/password is a leaked-credential incident: delete the value and tell the user to rotate that SAP password immediately.
7. **No hardcoded transaction/program/variant.** Nothing in `scripts/`, `assets/` or `references/` hardcodes a tcode, program, variant, client or hostname — always runtime inputs (user message, `walkthrough.json`, CLI args).
8. **`screen_route.py` decides what drives SAP's screen** (2026-12-10): `capture.js` (WebGUI) or `sapgui_drive.py` (SAP GUI scripting), in the order the project's brief gives, the first that works. Never a browser tool the host offers (Claude in Chrome, a built-in browser pane, a Playwright MCP): those act in the person's own browser and cannot sign in with `.conn_adt`. Read [`references/SCREEN_DRIVERS.md`](references/SCREEN_DRIVERS.md) before the first capture.
9. **Foreground by default.** `capture.js` opens its browser **in front, visible** — the consultant watches it work and can close it. Only when the consultant asks for it in the background ("arka planda") does the walkthrough get `"headed": false`. Say before the first capture: "Ekranınızda bir tarayıcı penceresi açılacak; adımları orada görebilirsiniz." A job that runs in the background blocks every other SAP/browser action until its result has been read.
10. **Pass/fail is a technical decision, not a visual impression.** A critical SAP step (run, save, post, status change) is confirmed by the `readMessage` result in `verifications.json`, `dumpInputs`/`dumpDom` field values and/or an explicit state change — never by the screenshot alone.

## Workflow

Phases in order. The interview is skipped only by the default trigger with an existing variant.

### Phase 0 — Precheck (mandatory, read-only)

```bash
py scripts/screen_route.py --cwd <project folder>
```

Which way to the screen (`references/SCREEN_DRIVERS.md`): `webgui` → the `precheck.js` below; `sapgui-scripting` → Phase 4 runs `sapgui_drive.py`; `null` → stop with the reasons it lists. A Fiori app needs `webgui`.

```bash
node scripts/precheck.js
```

Only when the route answered `webgui` (it ran it already; run it again after installing anything). Read-only (Node, packages, Chromium on disk, credentials present). On a non-zero exit report which check failed; a missing package or browser goes through Operating rule 1, anything else stops. `PW_EXECUTABLE` and the package folder: `references/setup-and-handoff.md`.

```bash
py scripts/test_form.py form
```

**The document's form, before any other work** (2026-11-26: the question came after 20 minutes of capture). `[OK]` with a customer form: note the `--template` path it prints for Phase 6. `[OK]` with no form: the kit's Word document. Exit 2 (the brief names a form and it is not on this machine): **ask now, one question**: put the form at the printed path and say so / write the kit's own Word document / stop. Nothing else runs before the answer.

### Phase 1 — Gather inputs

Minimum: the **transaction code** (and the **variant name** if the flow uses a saved selection), and **the development it belongs to** (its ID, and the Jira ID if any) — asked now, in the same message as anything else missing, because it finds the FS and names the folder in Phase 6.

**The FS's test steps come first.** `py scripts/docs_layout.py gather <development ID>` lists the development's documents across the docs layout; an FS the consultant names or attaches counts too. Read a Word or Excel FS with `py scripts/doc_text.py "<FS>" --out work/<TCODE>__<VARIANT>/fs.txt` (it also reads what Word embeds), then its test section (Test Senaryoları, Test Adımları, Test Cases, Birim Test…). **When it has test steps, they are the guide's scenarios**: the same cases, steps and values, in the same order — the capture runs them in WebGUI and the guide shows what they produce. A step that does not work on the system as written is reported to the consultant, never rewritten silently. **No FS, or an FS without test steps** → the scenarios are built in Phase 3 from the program and the system, without asking for them. Say which it is in one line before Phase 2 ("FS'teki 4 test adımı kullanılacak" / "FS'te test adımı yok; senaryoları programdan çıkaracağım"). Ask only for what is genuinely missing: program and source come from Phase 2, URL/system/client from `.conn_adt`, credentials per Operating rule 6. Optional: customer name, a `--logo` file (otherwise the bundled `assets/ntt-data-logo.png`, once, in the running header, which the cover carries too), an accent colour.

### Phase 2 — Discover the program and analyze the ABAP source

**Discovery** (when given a tcode, not a program): this skill has no ADT client — use **`sap-adt`** ([`../sap-adt/SKILL.md`](../sap-adt/SKILL.md)), or `sap-adt-readonly` where that is the installed surface: `adt_search` on the tcode → `adt_get_source` on the main program. `adt_sql` with `SELECT tcode, pgmna, dypno FROM tstc WHERE tcode = '<TCODE>'` answers the same where enabled; on the read-only surface it is gated behind `ADT_RO_ALLOW_SQL`, so prefer `adt_search`. Once per task (check `SESSION_HANDOFF.md` first). Each `INCLUDE zxx_...` line of the main program is read on its own with `adt_get_source(name="<INCLUDE>", object_type="include")`; as `program` it 404s.

Read `references/abap-analysis.md`, then extract the seeds: selection screen inventory → field table; MESSAGE statements → error table; AUTHORITY-CHECK objects → prerequisites/roles; ALV field catalog / output structure → output interpretation; main flow → Mermaid flowchart. Write it to `work/<TCODE>__<VARIANT>/analysis.md`, every item marked `[from-code]` (drafts). Business-relevant seeds only — no raw ABAP blocks, internal FORM/method names, table technical names or full field catalogs; cite as "koddan" if traceability needs it.

### Phase 3 — Interview the consultant

**Scenarios without an FS:** derive them yourself — the main flow from the Phase 2 analysis (what the user selects, runs, sees, can do next), one case per task the program serves, and values that **return data on this system** (read its tables with `adt_sql` first; `references/TEST_DATA.md`), checked once in WebGUI before the capture. With the FS's test steps (Phase 1), use those instead. The interview below asks only what neither the FS, a variant, the code nor the system can answer — never the scenario data itself unless no record fits and the consultant must choose.

One batch of questions, not one by one: (1) the business problem, in a sentence a department user would say; (2) who uses it and how often; (3) **scenario data** — only when neither the FS's test steps, a variant nor the system's own records give a run that returns a result; (4) optionally the most common error/edge case; (5) for each field flagged ambiguous in Phase 2, what the user enters and why; (6) which system, and is its data safe to publish to the customer (hard stop if production or sensitive); (7) where users report problems and what they attach. Do not capture until the scenarios are settled (from the FS, a variant, or derived and checked in WebGUI).

**Default trigger with a real, existing variant:** skip the interview — the variant's stored values are the scenario (principle 2). Still check system safety by the declared tier (principle 4). If there is no variant, behaviour-changing parameters are not covered by it, or topic 1 cannot be derived from the code, ask just that one thing — never invent it.

### Phase 4 — Capture and annotate screenshots

Read `references/webgui-capture.md` first (frames, dynamic IDs, keyboard-first navigation, selecting a variant without altering it, `readMessage`).

0. **The data the guide shows must exist.** Read the program's tables for records that fit the scenario. If none do, the guide may **create** them — a sales order, a delivery, a mail-log entry — **with the consultant's yes in chat for every document**, after a rehearsal that stops before Save, on DEV or QA, never production: [`references/TEST_DATA.md`](references/TEST_DATA.md). Cancelling or reversing such a document goes the same way (same file, "Taking a test document back"). A program that would change other records too (a batch job, no selection screen) needs its own yes, with the list of those records (same file). An empty result instead of a document is not a guide; a made-up value is never one.
1. From the confirmed scenario **or** the named variant, write `work/<TCODE>__<VARIANT>/walkthrough.json` (step schema in `scripts/capture.js`). From a variant: select it, then only navigate/execute (`press: F8`, `Enter`, …) — never `type` steps over the variant's values. Add a `readMessage` step right after every critical action (run, save, post).
2. Run `node scripts/capture.js work/<TCODE>__<VARIANT>/walkthrough.json work/<TCODE>__<VARIANT>/shots/` — screenshots, `markers.json` (bounding boxes), `verifications.json` (`readMessage` results). When the route answered `sapgui-scripting`: `walkthrough-gui.json` and `py scripts/sapgui_drive.py run ...` instead (`references/SCREEN_DRIVERS.md` section 3); same output files.
   **A program that reads or writes a file** (an Excel upload, a result download): the driver does it, no OS dialog, nobody asked. `{ "action": "upload", "file": "work/<task>/upload/<file>", "trigger": [...] }` and `{ "action": "download", "trigger": {...} }` (`references/webgui-capture.md`, "Files"); in SAP GUI a `file` step puts the path into the field (`references/SCREEN_DRIVERS.md`). The file comes from the consultant or, when none was given, you build it from the scenario's test data under `work/<task>/upload/` (office-tools; test data only, `references/TEST_DATA.md`); ask only when its content cannot be derived. Only files under the project's `work/` or `test-data/` go to SAP. Exit 5 with `[FILE-BY-HAND] step N` means the screen offered nothing the driver can fill: tell the consultant in one line which file to pick at that step, never stop silently.
3. Run `node scripts/annotate.js work/<TCODE>__<VARIANT>/shots/` to draw numbered callouts. The callout numbers must match the numbered steps in the text.
4. **Look only at `shots/review/`**, never at `shots/*.png` or a `*.full.png`: copies (long side ≤ 1500 px, a long page in parts `-p1`, `-p2`…) that every driver and `annotate.js` refresh; else `node scripts/review.js <shots>`. A full-size original in the conversation ended a session for good (2026-12-18). View every review copy **and** read `verifications.json`: correct screen, data exactly the variant/scenario (nothing typed over it), correct language, no sensitive values, no cut-off dialogs, every expected message present. Re-capture anything wrong. Never ship a screenshot whose review copy you have not looked at; never mark a step Pass from the picture alone.

### Phase 5 — Write the document

1. Read `references/writing-guide.md` (language and tone, Turkish; jargon substitution table).
2. Copy `assets/template.md` to `work/<TCODE>__<VARIANT>/document.md` and fill every placeholder. The template is the contract: keep its section order and metadata block (including `variant`); `title` follows principle 6. "Hangi Kayıtlar Bu Ekranda Görünür?" and "Ekrandaki İşlemler" are mandatory for interactive transactions / worklists (list → detail → action buttons, status transitions) and deleted for display-only reports. Classify every selection field as filter vs. behaviour (`references/abap-analysis.md`); a behaviour parameter gets its own DIKKAT box, never just a table row.
3. **Business logic in, code out.** Every `[from-code]` draft becomes plain business language: no FORM/method names, internal table/structure names, message class+number pairs (text only), variable names or line numbers; a detail with no end-user translation is dropped.
4. Mermaid flowchart of the user's flow (enter data → run → check output → handle errors), max ~10 nodes.
5. Error table: each message the user can realistically hit, its business meaning and what to do; internal messages dropped; an observed message quoted as captured in `verifications.json`.
6. In the interview flow, show the draft Markdown to the consultant before rendering. The default trigger does **not** stop here: it renders, unconfirmed statements are left out (principle 7), and the consultant asks for changes after seeing the document.

### Phase 6 — Render the Word document

1. **Where it goes — ask, never guess.** The guide goes into the `User-Guide/<Module>/<development>/` folder of the project's docs layout ([`references/DOCS_LAYOUT.md`](references/DOCS_LAYOUT.md)): `py scripts/docs_layout.py dir --type User-Guide --dev <ID> --jira <ID> --name "<short name>"` prints it, with the development settled in Phase 1. When it is still not known (exit 2, or the user gave none), **ask the consultant** "which development does this guide belong to (and its Jira ID, if any)?" — even under the default trigger, this is a genuine ambiguity. Use `--project-level` (`docs/_Project/User-Guide/`) **only when the consultant answers that the program belongs to no development**; never choose it yourself, and never take a number from a package description as the ID (2026-11-25: a guide landed in `_Project` because the agent did both). Analysis, captures and drafts stay in `work/<TCODE>__<VARIANT>/`.
2. **The flow diagram as a picture:** `node scripts/render.js work/<TCODE>__<VARIANT>/document.md --diagrams work/<TCODE>__<VARIANT>/word/diagrams` (Word cannot draw Mermaid). It finds Chromium the way `precheck.js` did and never installs one; on a launch failure report it, do not install — `PW_EXECUTABLE` is in `references/setup-and-handoff.md`.
3. **The customer's own form, when the project has one.** If the project brief carries `user_guide_template:`, the guide is written into that form and steps 2–3 here are skipped: [`references/CUSTOMER_FORM.md`](references/CUSTOMER_FORM.md) — `guide.json`, then `py scripts/test_form.py fill --guide ...` with the `--template` path Phase 0 printed. The form was settled in Phase 0: do not look for it again or ask again. Never mix the two looks; never fall back to the kit's document unasked.
4. **The Word file:** `py scripts/to_word.py work/<TCODE>__<VARIANT>/document.md "<User-Guide folder>/<TCODE> - User Guide.docx"` (`--lang en` for an English guide). It renders through office-docx in the house style — cover eyebrow "Kullanıcı Dokümanı", the contents, the classification line — drops the front-matter and turns the `[!NOT]`/`[!IPUCU]`/`[!DIKKAT]` boxes into labelled quotes. It never overwrites an existing `.docx` (a consultant may have edited it): replacing one needs the consultant's yes and `--force`.
5. **A PDF only on request:** `node scripts/render.js work/<TCODE>__<VARIANT>/document.md "<User-Guide folder>/<TCODE> - User Guide.pdf" --logo <path> --accent <hex>` (logo/accent optional), into the same folder.
6. Inspect the result **as page images**, not extracted text — the checklist is in `references/setup-and-handoff.md` ("PDF visual check"; for the Word file, export it to PDF first). Fix `document.md` and render again as needed.
7. Deliver the Word file plus the Markdown master: `py scripts/docs_layout.py place --type User-Guide --dev <ID> --jira <ID> work/<TCODE>__<VARIANT>/document.md` (or `--project-level`) copies it beside it. Then the handoff and the end-of-task report — both mandatory.

## Quality checklist (before delivering)

Callouts and numbered steps match both ways · screenshot data is exactly the scenario/variant · critical steps verified technically (rule 10) · zero jargon (Phase 5.3, the writing guide's substitution table) · error table with a concrete action per message · interactive transactions: every visible button with its precondition and reversibility, and the visibility rules ("hangi kayıtlar görünür") · behaviour parameters in DIKKAT boxes · metadata from this run, cover table and header/footer only, cover title per principle 6 · nothing invented or hedged (principle 7) · the "images are from the web interface" note present if users work on desktop SAP GUI (classic mode) · the visual check of the Word file passed · no standalone "Destek" section (see template): destek yönlendirmesi, gerekiyorsa tek cümle olarak ilgili yere gömülür — uydurma bir destek kanalı yazma · `SESSION_HANDOFF.md` at its final state (status = completed, NEXT_ACTION cleared or set to a real follow-up) · the end-of-task report given.

## End-of-task report (mandatory, every task)

At the end of every task — success or a controlled stop — list the exact paths produced (analysis, shots folder, `document.md`, the `.docx`, a PDF if one was asked for), paths only. If a phase did not run, report only what exists and the phase it stopped at. Example in `references/setup-and-handoff.md`.

## Continuity across sessions — SESSION_HANDOFF.md

Every task folder keeps one small `SESSION_HANDOFF.md`, the only resume mechanism — a pointer file, not a journal. Its format is in `references/setup-and-handoff.md`; read it before writing the first one.

- **Read it first.** On any task whose `work/<TCODE>__<VARIANT>/` already exists, read `SESSION_HANDOFF.md` before anything else. `Durum: completed`: do not redo the work — ask what they want next (fresh scenario? re-render?). `in-progress`: resume from `NEXT_ACTION`, do not repeat completed phases.
- **Write it after every phase**, and **after every interview answer and every confirmed scenario value**: aXet.code can restart the task with no new message, and that run reads this file first and asks only what it does not hold. Answers go on a `- Cevaplar:` line (the person's words, no credentials).
- **Never write credentials, full logs, full ABAP source or full tool output into it.**
- **One handoff file per task folder** — never two transactions in one file.
