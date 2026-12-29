---
name: ts-generator
description: >
  Use when the user asks to convert a SAP Functional Specification (FS) into a
  Technical Specification (TS), or says "FS to TS", "create TS from FS", "TS üret",
  "TS hazırla", "teknik spesifikasyon oluştur",
  "fonksiyonel spesifikasyondan teknik spesifikasyon oluştur". Not when the user asks
  to develop from an FS: that goes straight to development. Reads the project brief
  (CLAUDE.md) for the target system, SAP version, namespace and output language so the
  TS matches the project's reality without re-asking. Produces a Clean-Core-compliant,
  code-ready TS kept within its scope's page budget and rendered to branded PDF
  (office-pdf) or editable Word (office-docx). Companion to fs-generator (which authors
  the FS this consumes). For an interface it also writes the PO/CPI team's integration
  detail sheet (.xlsx), and for a pure middleware flow with nothing built in SAP, that
  sheet alone. Triggers: TS, technical specification, WRICEF, Clean Core, Gap List,
  ts-generator, fs2ts (former name), teknik spesifikasyon.
---

# ts-generator — SAP Functional Spec → Technical Spec Converter

> **NTT Studio uyarlaması — `${CLAUDE_PLUGIN_ROOT}` ve `SCRIPTS_DIR` önsözü yok.** Eklenti kökü
> diye bir şey, o ortam değişkeni ve dosyanın başında bir `SCRIPTS_DIR` satırı bu dağıtımda yok.
> Aşağıda `<SCRIPTS>`, `SCRIPTS_DIR` ya da `${CLAUDE_PLUGIN_ROOT}/skills/<ad>/scripts` geçen her
> yerde o skill'in kendi klasöründeki **`scripts/`** alt klasörünü oku (`<ts-generator SCRIPTS>` =
> ts-generator skill'inin `scripts/` klasörü; `summary_check.py` orada). `${CLAUDE_PLUGIN_ROOT}/scripts/`
> ise proje kökündeki **`.axet-code/scripts/`**.

> Formerly named `fs2ts`; renamed 2026-08-02 for symmetry with `fs-generator`.

## Purpose

Analyze a SAP Functional Specification (FS) and produce a Technical Specification (TS)
that follows SAP Clean Core principles — detailed enough for a code-generation agent
(or a developer using `abapgit-workflow`) to implement directly, rendered to a branded
PDF or an editable Word document.

**IMPORTANT:** This skill is interactive. Ask the STEP 4 clarification round and wait
for answers BEFORE generating the TS.

## Project brief first (CRITICAL)

If the project root has a **`CLAUDE.md` project brief** (auto-loaded on NTT-managed
projects), it is the single source of truth for project facts — take these from it,
never re-ask, never invent:

- **Target platform:** SAP product + version (answers "Public/Private Cloud vs
  On-Premise, ABAP Cloud active?" — do not ask what the brief states).
- **Clean Core profile:** the front-matter line `clean_core:` (`public`, `s4-strict`,
  `s4-balanced`, `s4-legacy`, `ecc`). It decides what STEP 3 may propose and how §1.3
  words each object. The rules are **not in this file**: read the `clean-core` skill's
  `references/PROFILES.md`. No line in the brief → ask once and remind that the project
  lead sets it centrally; no answer → the strictest profile of the brief's platform,
  with the sentence PROFILES.md gives, at the top of §1.3.
- **`fm_wrapper:`** (optional) → the TS's code calls every function module through that
  class; reads use an unflagged path only where the result is the same. Rule and
  wording: `abap-code-review`'s `references/ABAP_DEV_GUIDELINES.md` §4.1 -- the wrapper
  relocates the SAP note 2438131 finding, the TS must not call it fixed.
- **System landscape** (DEV/QA/PRD SIDs) → used in 2.13 Transport & Deployment, only
  when 2.13 is written (a development with steps beyond the standard landscape).
- **Namespace convention** → supplies the `<Prefix1>` (Z/Y) for the naming standard
  below; on conflict the brief wins. **Never put a concrete package name in a TS:** write
  the `<ZPKG>` placeholder (NAMING_STANDARD §1.2) on package, program, includes, classes
  and structures. Resolving it is the `sap-adt` skill's step when work starts.
- **Output language** (else match the user; Turkish → Turkish). Preserve UTF-8. **Every
  fixed word follows it** — `Doküman Kontrolü`, the §1.3 table columns, the Doğrulama
  values, the tags, `Karar bekleyen noktalar`: an English TS uses the English column of
  [`references/DOCUMENT_LANGUAGE.md`](references/DOCUMENT_LANGUAGE.md), and no Turkish
  heading or label stays in it (nor an English one in a Turkish TS).
- **Customer / project / module context** → TS header block.
- **Customer template:** the front-matter line `doc_template:` (usually absent). Present →
  the TS's headings follow that template instead of `references/TS_TEMPLATE.md`; the
  content rules of `references/SPEC_LENGTH.md` (budget, out-of-scope line, FR/BR
  references, no boilerplate) stay. A `.docx`/`.dotx` template: read its headings
  (`office-docx` can extract them) and write the Markdown in that order. Absent → the
  kit's template; never ask for one.
- A brief field marked `[BİLİNMİYOR]` that the TS needs → ask the user, and remind
  once that the project lead should fill it centrally.

The brief governs *project facts*; the *requirement/technical content* comes only from
the FS and the user's answers.

## Skill Scripts

| Script | Language | Description |
|--------|----------|-------------|
| `scripts/extract_pdf.js` | Node.js | Extract text from a PDF FS (pdfjs-dist) |
| `scripts/merge_and_pdf.py` | Python | Merge the TS parts and render the final PDF via office-pdf |
| `scripts/spec_length.py` | Python | Scope of a development, page count of the rendered TS/FS against its budget, the length lint (`references/SPEC_LENGTH.md`) |
| `scripts/summary_check.py` | Python | Length check of the two-page TS summary and the one-page FS summary (STEP 8) |
| `scripts/deps.js` | Node.js | Where `extract_pdf.js`'s npm package lives (outside the catalog cache) and its one-time install |
| `scripts/package.json` | — | Node.js dependencies |

## Requirements

- **Input:** FS document (PDF, text, or `fs-generator` output)
- **A Word or Excel input** is read with `py <SCRIPTS>/doc_text.py "<file>" --out work/okunan/<name>.txt`, then the `.txt`: it also reads what Word embeds (HTML screen mock-ups, Excel field lists).
- **Output directory:** the `TS/<Module>/<development>/` folder of the project's one docs layout
  ([`references/DOCS_LAYOUT.md`](references/DOCS_LAYOUT.md)) unless the user specifies one —
  `py <SCRIPTS>/docs_layout.py dir --type TS --from <the FS>` prints it, the IDs read from the
  FS's Doküman Kontrolü or its file name (exit 2 = none found: ask for the development ID or the
  Jira ID, never invent one). An old output folder from before this layout is offered for a move
  (`propose-move`), never written to again.
- **PDF input only:** `extract_pdf.js` needs one npm package. It is kept outside the
  catalog cache (`%LOCALAPPDATA%\ntt-node\spec-pdf\`), so a catalog release does not undo
  it. If the script reports it missing (exit 3), ask the user one question, *"PDF okuma
  paketi eksik, kurayım mı?"*, and on yes run `node <SCRIPTS>/deps.js --install` yourself,
  once per machine. Never show the command to the user or ask them to run anything.

`merge_and_pdf.py` locates the `office-pdf` skill's `md_to_pdf.py` automatically
(override with `OFFICE_PDF_SCRIPT`).

**Chromium** is installed by the kit (first setup and every update). If a script still reports it missing, ask the user one question, *"Chromium eksik, kurayım mı?"*, and on yes run `py -m pip install playwright` and then `py -m playwright install chromium` yourself. Never show these commands to the user or ask them to run anything.

---

## Writing style (readability is a feature, length is a cost)

The TS must read like a senior architect wrote it — precise, direct, no fat:

- **A page budget, not a feeling.** [`references/SPEC_LENGTH.md`](references/SPEC_LENGTH.md)
  is the one place for it: scope from the WRICEF type and the §2.1 object count, then
  simple ≤ 5, medium ≤ 10, complex ≤ 18 pages, measured on the rendered file (STEP 6).
  Detail lives where the developer needs it (object list, logic, messages, tests);
  everywhere else a table row beats a paragraph. State a fact ONCE and reference it by
  section ("bkz. §2.8") — never restate.
- **A section that does not apply is not written** — no heading, no "Bu geliştirmede
  arayüz yoktur." sentence. The template's numbers stay, and ONE closing line lists what
  was left out: `Kapsam dışı bölümler: 1.2 Teknik Mimari · 2.9 Veri Eşleme` (English:
  `Out of scope sections:`; `references/DOCUMENT_LANGUAGE.md`).
- **The TS does not repeat the FS.** A requirement or business rule is cited by its
  number — `(BR-003)`, `FR-002` — in §2.5, §2.7 and §2.12; its text stays in the FS.
- **No boilerplate.** A paragraph true of any development ("standard role concept",
  "errors go to the application log", "performance will be optimised") is not written;
  §2.10 and §2.11 hold only what this development adds or must meet.
- **The five parts are how the TS is written, not how it is read.** The reader
  gets one merged document with no "Part 3" in it, so a reference is `§2.8`,
  never `Part 3 §2.8` (a sample TS shipped with "bkz. Part 5 §4 karar 6").
- **Human voice, no AI smell.** Short active sentences; no actor-hiding passives.
  Banned: bureaucratic filler ("işbu", "söz konusu", "önem arz etmektedir"),
  marketing adjectives ("kapsamlı", "güçlü", "sorunsuz"), mechanical
  rule-of-three lists, information-free sentences.
- **Quiet formatting.** Bold only for critical terms; pseudocode and tables carry
  the precision — prose around them stays lean.
- **The deletion test:** if removing a sentence loses no information, remove it.

## WORKFLOW (APPLY IN ORDER — DO NOT SKIP STEPS)

### STEP 0: Resolve the scripts directory

Materialized NTT installs carry a preamble block at the top of this file naming
`SCRIPTS_DIR` — use it. In a classic Claude Code plugin install, the scripts are at
`${CLAUDE_PLUGIN_ROOT}/skills/ts-generator/scripts`. Below, `<SCRIPTS>` means that
resolved directory.

### STEP 1: Extract the PDF content

If the FS is a PDF:

```bash
node <SCRIPTS>/extract_pdf.js "<pdf_path>" "<output_txt>"
```

### STEP 2: Analyze the FS and build the Gap List

Extract from the FS:

1. **General information:** WRICEF ID (Orbit key), title, development type (Enhancement,
   Report, Interface, Conversion, Form, Workflow), requesting module. If the FS has no
   WRICEF/FS number, ask for the development ID or the Jira ID (the docs layout's exit 2,
   see Requirements); never derive or invent one.
2. **Business requirement:** purpose summary, As-Is process, To-Be process, functional
   requirements (itemized).
3. **Technical clues:** table/field references, transaction codes, integration points.
4. **Gap List:** number every functional requirement (GAP-01, GAP-02, …).
5. **Open items:** list anything marked "Open Item", `[Açık Konu]`, "TBD", "?" or left
   ambiguous (fs-generator outputs collect these in their final section — read it).
   A reference to an existing development without a technical name ("like the request
   screen") is an open item too: search the system read-only for candidates; use one only
   when exactly one fits beyond doubt, otherwise ask the consultant which program /
   transaction is meant. Never pick one of several yourself (2026-12-10).

Present a short summary to the user at the end of this step (WRICEF ID, title, module,
type, Gap List, open items, and the **expected scope** with its page budget —
`spec_length.py scope --type <type> --objects <estimated objects>`; the scope is settled
in STEP 6 from the real §2.1 row count).

**An integration?** Development type Interface, a middleware named (PO, CPI, Integration
Suite) or a connection method (IDoc, Proxy, REST, SOAP, RFC, file transfer): the
integration team's sheet is written too — `references/INTEGRATION_SHEET.md`, read it now.
Say so in the summary (*"Entegrasyon: evet — entegrasyon detayı da yazılacak"*). With no
SAP object to create or change it is the **integration-only** path described there: the
sheet instead of the five parts.

**FS approval gate:** if the FS carries a document-control Status (`Durum`) field and
it is not `Onaylı`, warn the user: *"Bu FS hâlâ Taslak görünüyor — onaylanmamış
FS'ten TS üretmek rework riski taşır. Yine de devam edeyim mi?"* Proceed only on an
explicit yes. An external FS without a Status field gets one neutral note, not a block.

### STEP 3: Apply the Clean Core decision tree

For each Gap, evaluate the extensibility levels in order and pick the **lowest** viable one:

| Level | Name | Use when |
|-------|------|----------|
| 1 | Key User Extensibility (custom field, BRFplus, Fiori adaptation) | Solvable without code |
| 2 | Developer Extensibility / In-App (RAP, Released API, ABAP Cloud) | A released API exists |
| 3 | Side-by-Side (BTP: CAP, Integration Suite) | UI/integration-heavy |
| 4 | Classic Extensibility (BAdI, User-Exit, Enhancement) | The above are insufficient |

Rules: always choose the lowest level that can do the job. **Which levels exist, and
which need a written reason, is the brief's Clean Core profile** — PROFILES.md, table
"Extension technique per profile": Level 4 does not exist on `public`, is an exception
with a written reason on `s4-strict`, and is ordinary work on `s4-balanced` and
`s4-legacy`. A modification, an implicit enhancement or a direct write to a standard
table is never proposed for new development on any profile. Record the decision
rationale per Gap.
When the design writes a standard business object, pick the API with the `clean-core`
skill's `references/WRITE_API.md` and put its API choice table in the TS.

**On `public` this is a different document, not a stricter one.** Before writing
anything, read the `clean-core` skill's `references/PUBLIC_CLOUD.md` and follow its
section "What this changes in a TS": the object list, the UI, authorization, transport
and the verification step all change shape.

**Mandatory release-status verification (not optional):** every STANDARD SAP object
the TS relies on — tables read, BAPIs/FMs called, BAdIs implemented, released
APIs/CDS consumed — is verified through the `clean-core` skill BEFORE the TS is
written: ONE `clean_core_checker.py` call for the whole list, **with the brief's profile
and release**, with `--json`. **Read
[`references/CLEAN_CORE_IN_TS.md`](references/CLEAN_CORE_IN_TS.md) before making that
call and before writing the §1.3 table**: it has the flags per platform, the wording of
every `decision` and the Source/Target line.

- §1.3 gets two evidence columns, read **per object** from the JSON, never from the
  run's summary line: **Seviye** (the object's own level and state) and **Karar** (the
  profile's `decision`, in PROFILES.md's wording). Above the table one line gives the
  profile's sentence from PROFILES.md, never its name; under it the checker's **Source** and **Target**.

  | `decision` | Karar |
  |---|---|
  | `free` | `Serbest` (`Released` for a level A object) |
  | `reason` | `Gerekçeyle — <gerekçe>`; the reason names the successor that was not taken |
  | `approval` | `İstisna — onay bekliyor` |
  | `note` | `Listelendi` (+ `ikame: <successor>` when SAP names one) |
  | `forbidden` | `Yasak (ikame: <successor>)` — `(ikame yok)` when none |
  | `no_new` | `Yeni kullanım yasak` — a TS describes new development, so this is `Yasak` here |
  | `blocked` | `Doğrulanamadı — doğrulanana kadar kullanılmaz`; an open item, not a building block |
  | `unverified` | `Doğrulanamadı` + the reason: *SAP deposunda kayıt yok*, or *kit indeksi eksik* |

- A run with no `decision` in it was made without `--profile`: do not ship its answer.
- A `forbidden` or `no_new` object **must not be used**: take the successor or redesign,
  then re-run. A TS that still contains one after the self-check is defective.
- Every `reason` and `approval` row is also a line in STEP 7's decision list.
- Source `NO INDEX` verified nothing (the kit install is incomplete; say so). On `ecc`
  the call is not made and the column reads `Ölçülmez (ECC)`. Exit code 3 (a row is
  `Doğrulanamadı`) is an honest state, not a failure.
- **An UNVERIFIED claim presented as fact is a defect.**
- Two taxonomies, both written in §1.3: L1–L4 answers *"which extensibility path?"*,
  the A–D letter answers *"what did SAP say about this object?"* (NAMING_STANDARD §0).

### STEP 4: ONE clarification round (CRITICAL — ALWAYS BEFORE THE TS)

**⚠️ Do not generate the TS before the user answers.** Ask everything as **ONE numbered
question list** mapped to the Gap List — not one question at a time — and do NOT ask
anything the brief or the FS already answers. Cover what is genuinely open among:
functional/data detail (mandatory vs optional fields, data volume, existing Z/Y
objects), integration (released API/BAPI/CDS, sync vs async), UI (Fiori Elements vs
freestyle vs backend-only), authorization (new auth object vs existing role),
enhancement detail (which spot/BAdI/User-Exit, filter-dependent? — found with
`adt_find_enhancement`, never named from memory),
performance/volume/scheduling, and each FS open item (resolved, assume, or blocker?).

**An integration** (STEP 2): the sheet's questions join the SAME list, after the TS
questions, under their own heading — `references/INTEGRATION_SHEET.md`, *The questions*.
What the FS answers is shown to confirm, not asked.

**Then STOP and wait.** If answers arrive only partially, mark the still-assumed points
explicitly in the TS "Assumptions / Open Items" section — never assume silently. If the
user says "proceed as draft", tag every gap-fill as `[Varsayım]`. The same holds for a
filter, exclusion or limit the logic needs that no FS line, brief or answer gave: it is a
decision for approval in that section, never a condition written quietly into the design.

### STEP 5: Generate the TS

**Only after the user has answered.** The sections, their numbers and what goes in each
are in [`references/TS_TEMPLATE.md`](references/TS_TEMPLATE.md) (or the customer's
template, `doc_template:` above); read it now. Create the part files below in the output
directory.
**Every Z/Y object name in the TS comes from `references/NAMING_STANDARD.md`** (next
to this SKILL.md) — the NTT DATA/TR corporate naming standard with per-object-type
formulas (classic, CDS/RAP, integration, Public Cloud, workflow). Its section 7 "AI
İçin Uygulama Kuralları" is binding: no "isim TBD", consistent `<Description>` across
one logical group, the equality rules (a metadata extension carries the same name as
the view it extends — this REVERSED with guideline v2.0 on 2026-08-15, it used to
require `_MX_` and a different name), and a "teyit gerekli" note whenever a type has
no formula. The header block comes from the brief.

**On `public`** the five parts keep their numbers and their job, with the content
PUBLIC_CLOUD.md describes: §2.1 lists only object types the platform has and gains an
**Uzantı türü** column, §2.6 pictures Fiori screens, §2.10 is IAM app and business
catalog, §2.13 is tenants and software collections. The two paragraphs below (generator
routes, naming of classic objects) do not apply there.

**Two object types cannot be created through ADT** — put a one-line note next to each
in §2.1 naming the route, so the developer does not read a 404 as "impossible": Adobe
Form / Adobe Interface (`AF` / `IF`) → `sap-consultant/adobe-gen` (layout still
LiveCycle); classic Dynpro / GUI status / titlebar → `sap-consultant/screen-gen`. Do
**not** name a package for them either: `<ZPKG>` applies here as everywhere.

The parts are a way of writing in steps; the reader gets one merged document. A part
whose sections are all out of scope is not written. **Read
[`references/TS_PARTS.md`](references/TS_PARTS.md) before creating the part files**: it
says what each section holds.

| File | Sections |
|---|---|
| `<WRICEF_ID>-TS-Part1-Header.md` | `## Doküman Kontrolü` (unnumbered), 1.1–1.5 |
| `<WRICEF_ID>-TS-Part2-Solution.md` | 2.1, 2.1a, 2.1b, 2.2 |
| `<WRICEF_ID>-TS-Part3-Logic.md` | 2.3–2.8 (2.6 with a picture of every screen) |
| `<WRICEF_ID>-TS-Part4-Test.md` | 2.9–2.14 |
| `<WRICEF_ID>-TS-Part5-Diagrams.md` | 3. Diagrams, 4. Karar bekleyen noktalar (always), the closing out-of-scope line |

- The header's *project* is the brief's **Proje adı**, never the folder name or the
  `project:` code; **Kapsam Düzeyi** = scope with type and object count. Revision History
  is a `###` under Doküman Kontrolü, never `###` straight under the `#` title.
- 1.1 cites the FR/BR numbers the TS covers; §2.5 is numbered pseudocode per method, each
  step citing its FR/BR; §2.7 is the message table (class, number, type, full text,
  FR/BR); §2.12 has every covered FR/BR in a row.
- §2.8, §2.10, §2.11, §2.13 hold only what is specific to this development.
- Diagrams: simple none, medium at most 2, complex at most 4 — only a diagram that shows
  what no table shows.

#### §2.6 User interface: every screen as a picture

A development with a screen — a selection screen, an ALV list, a Dynpro, a popup, a
Fiori app — shows each one in §2.6 **as a picture, embedded in the TS**, never replaced
by "see the FS's screens". **Read [`references/SCREENS.md`](references/SCREENS.md)
before writing §2.6.**

1. **The FS has pictures → the same pictures**, same order and names. Do not redraw a
   screen the customer already approved.
2. **No pictures, but a screen → draw it** with `screen-mockup` (a Dynpro) or
   `fiori-mockup` (a Fiori app) and run `mockup.py <src.html> --fs-dir <TS output folder>`.
   Say in §2.6 that the picture was drawn for the TS and has not been through the customer.
3. **Under each picture, the TS's own detail** — parameters and their checks, the ALV
   field catalogue, PBO / PAI modules, GUI status and function codes.
4. **No screen at all:** §2.6 is not written and goes on the out-of-scope line.

If `screen-mockup` is not installed for this role, write §2.6 as text, say that the
screens are not pictured, and name the skill that would draw them.

### STEP 5a: Verify the object list against the system (SKIP CLEANLY IF OFFLINE)

- **On `public` this step does not run.** Leave the Doğrulama column out and write
  *"Nesne listesi sistemde doğrulanmadı: Public Cloud'da katalog tabloları okunamaz;
  doğrulama §1.3'teki release kontrolüdür."* above the §2.1 table.
- **No system** (no `.conn_adt`, no `adt_sql`, VPN down, or the first query errors) →
  stop this step, leave the **Doğrulama column out of §2.1**, put one sentence above the
  table (*"Nesne listesi sistemde doğrulanmadı: bağlantı yoktu."*) and carry on. **Never
  ask the user to set up a connection in order to write a TS.**
- **With a connection:** read
  [`references/SYSTEM_VERIFICATION.md`](references/SYSTEM_VERIFICATION.md) before the
  first query and use its **six or seven `adt_sql` calls** as written, whatever the
  list's size (one per catalog table, each with an `IN` list).
- **Consumed** standard objects must exist; **created** `Z`/`Y` names must **not** exist
  (one that does is a name collision).
- Fill the §2.1 column: `✓ doğrulandı` · `✗ bulunamadı` · `⚠ ad çakışması` ·
  `— doğrulanamadı` (only for a type with no cheap check). **A `✗` or `⚠` is a defect in
  the TS — fix it here, before the self-check.**
- Read-only, catalog tables only, through the SAP surface the role installed
  (`sap-adt-readonly`, or `sap-adt` for the technical consultant). It does not replace
  §1.3: `✓ doğrulandı` never turns a §1.3 `Doğrulanamadı` into `Released`.

### STEP 5b: Self-check (MANDATORY — before showing anything to the user)

Silently verify the five parts and FIX what fails; the user sees only the one-line
result:

1. Every object in 2.1 Object List is named by a `references/NAMING_STANDARD.md`
   formula, within MaxLen, equality rules held (metadata extension = the name of the
   view it extends; BDEF root `_R_`, BDEF projection `_C_`), consistent
   `<Description>` across the logical group.
2. Every 2.1 object is actually detailed in the later sections; every GAP maps to at
   least one object AND at least one test scenario (traceability chain unbroken).
   Requirements and rules are cited by FR/BR number, never copied from the FS.
3. Message texts are complete (class/number + full text); pseudocode is numbered;
   diagrams within the scope's limit (simple none, medium 2, complex 4), each renders.
4. Header block matches the brief; **§1.3 opens with the sentence PROFILES.md gives for the
   brief's profile, the profile's name (`s4-…`) stands nowhere in the TS or its summary**, and
   nothing in the TS goes beyond it — no technique the profile's row forbids (no
   Level 4, report, Dynpro or classic transport on `public`), no object whose Karar is
   `Yasak` or `Doğrulanamadı — doğrulanana kadar kullanılmaz` used as a building
   block; every `Gerekçeyle` row carries its reason and every `İstisna` row is in the
   STEP 7 list; **every standard SAP object in the TS appears in the §1.3 evidence
   columns** (Seviye + Karar, or an honest "Doğrulanamadı") — no unverified release
   claims; the Source/Target line is present, the target is the brief's and it names
   the profile.
5. If STEP 5a ran, every §2.1 row carries a **Doğrulama** value — `✓ doğrulandı`,
   `✗ bulunamadı`, `⚠ ad çakışması` or `— doğrulanamadı`. An empty cell is a missed
   step; a `✗` or `⚠` still present is a defect that must not ship. If it did not
   run, the column is absent and the sentence above the table says why.
6. No unanswered STEP 4 point without an explicit `[Varsayım]`/Assumption entry.
7. Language uniform per the brief, **including every heading, table column, status
   word and tag** (`references/DOCUMENT_LANGUAGE.md`); UTF-8 intact.
8. No "Part N" left in the text; references are by section (`§2.8`).
9. Every screen the development has is pictured in §2.6 (the FS's pictures, or drawn
   with screen-mockup), each followed by its TS-level detail; or §2.6 says why not.
10. Writing-style pass done: repetition, filler and boilerplate removed; every
   section with nothing project-specific left out and named on the ONE closing
   `Kapsam dışı bölümler:` line; the mandatory sections (Doküman Kontrolü, 1.1, 1.3,
   2.1, 2.5, 2.12, 4) present; actor-less passives rewritten (see "Writing style").

### STEP 6: Merge the parts and render

```bash
py <SCRIPTS>/merge_and_pdf.py <output_dir> [wricef_id] [title] [--lang tr|en]    # merges the parts; also a branded PDF
```

**Always build the Word file**, whichever format is delivered: the page budget is measured
on it (`references/SPEC_LENGTH.md`). Hand the merged `<WRICEF_ID>-Teknik-Spesifikasyon.md`
to the `office-docx` skill:

```
build_docx.py --input <merged.md> --output <merged.docx>
              --title "<kısa iş başlığı>" --lang <tr|en>
              --eyebrow "<Teknik Spesifikasyon | Technical Specification>"
              --classification "<Gizli — Müşteriye Özel | Confidential — Customer Restricted>"
              --density spec
```

`--density spec` is the specification style (10 pt, 1.15 leading, close table padding); a TS is
always rendered with it, and the page budget is measured on it. `--lang` sets the contents heading and the footer's page word (İçindekiler / Sayfa,
Contents / Page); the eyebrow and classification per language are in
`references/DOCUMENT_LANGUAGE.md`. The PDF is a delivery format only (another style, not
the budget's measure); its script takes the same `--lang` flag.

`--title` is the **business** title, not the WRICEF id (it becomes the footer's left
slot). The NTT mark is placed automatically. A **simple** TS adds `--toc off`.

**Measure it — the page budget is not advisory.** After the render:

```bash
py <SCRIPTS>/spec_length.py check <merged.md> --kind ts --rendered <merged.docx> \
   --type <WRICEF type> --objects <rows of §2.1> --fs <the FS .md, when there is one>
```

It counts the pages of the `.docx` (Word on Windows; without Word an estimate it labels
as such), compares them with the scope's budget in `references/SPEC_LENGTH.md` and lints
the out-of-scope line, the FR/BR references, copied FS text and boilerplate. Exit 1 lists
the longest sections: shorten those and render again. **Never cut an object, a message, a
test or an open point to fit**; if the content really needs more pages, keep them and say
so in the briefing with the number and the reason. Report the count and how it was made.

### STEP 6a: The integration sheet (integrations only)

Write `<WRICEF_ID>-Entegrasyon-Detay.json` from the answers and render it with
`integration_sheet.py` (`references/INTEGRATION_SHEET.md`, *Writing the sheet*), in the
TS's language. Every field carries its honest source; a derived value is `proposal`, an
unknown one `open` — never a guess that makes the sheet look complete. Check it against
the TS before the briefing: sync/async, the methods and the systems must agree.

### STEP 7: Review briefing (what the user actually reads — NEVER dump the TS)

Present a compact briefing in chat, nothing more:

1. One result line: WRICEF ID, title, merged file path, **pages / budget (scope, counted
   by Word|estimate)** — e.g. `4 / 5 sayfa (basit, Report 3 nesne; Word)`.
2. One self-check line (e.g. `Öz-denetim: 2.1'deki 8 nesnenin 8'i standarda uygun ·
   izlenebilirlik zinciri tam · 3 bölüm kapsam dışı`).
3. **"SENİN KARARIN GEREKEN N NOKTA"** — every Assumption, open item, Clean Core
   exception and `teyit gerekli` naming note as a numbered one-liner with its
   part/section reference. This list is the review surface.
4. A reading map: 2.1 Object List + Clean Core decision table (read), processing
   logic (skim per interest), diagrams and tests (reference).
5. **The summary offer — ALWAYS the last line of the briefing, every TS (STEP 8):**

   > Bir de **2 sayfalık teknik özet** ister misin? Ne inşa edilecek, nerede risk var,
   > karar bekleyen maddeler ve nereye bakılacağı. (`<WRICEF_ID>-TS-Ozet.md`)

   The briefing is not finished without it: the *document* is optional, the *question*
   is not. Not for the integration-only path (no TS to summarise, the sheet is one page).

Iterate in dialogue; keep the TS header Status `Taslak` until the user explicitly
approves. **Before asking for approval, check the offer was made** — if the briefing
went out without it, make it now. Record `summary_offered` (and the answer) in
`work/.state/ts-generator.json` so a restarted run does not ask twice or skip it.

### Approve and save to the project store

When the person is satisfied, ask whether they approve this TS — in the
wording and under the rules of the **`project-store`** skill, which owns them.
In short: show the file(s), the project code and the destination first, ask
once, and save only on an explicit yes. Silence or "sonra" is not a yes.

**Order matters.** The TS header Status is `Taslak` until now; it becomes the approved status. Update it, **re-render the Word file, and only
then save** — the record hashes the saved bytes, so saving first would store an
"approved" document that still says draft inside.

```bash
py <project-store SCRIPTS>/project_store.py save --kind TS \
    --file <ts.docx> --file <ts.md> --skill ts-generator --approved
```

An integration adds `--file <WRICEF_ID>-Entegrasyon-Detay.xlsx` to the same save; the
integration-only path saves the .xlsx alone.

Run it from the project folder. Relay the result as `project-store` describes —
in particular, exit 3 means **nothing was saved** (the Projects folder is not
synced here), which must never be reported as success.


### STEP 8: The two-page technical summary (the offer is mandatory, the document is the user's choice)

**The offer is item 5 of the STEP 7 briefing and is made on every TS**; ask, do not
assume. Only on a yes — and then **read
[`references/TS_SUMMARY.md`](references/TS_SUMMARY.md) before writing it**:

1. Build it from `references/TS_OZET_TEMPLATE.md`. It is **not a shortened TS**.
2. Its decision list is the briefing's "SENİN KARARIN GEREKEN N NOKTA" list; nothing
   may be dropped to save space — cut prose first.
3. Object names carry the `<ZPKG>` placeholder, exactly as in the TS.
4. Save as `<output_dir>/<WRICEF_ID>-TS-Ozet.md`.
5. **Measure it — the length rule is not advisory:**
   `py <SCRIPTS>/summary_check.py <ozet.md> --kind ts`. FAIL means cut and re-run. More
   than 18 object rows: keep the ones carrying logic and close with
   `+ N destekleyici nesne (tam liste: §2.1)`.
6. Render it the same way as the TS if the user wants PDF/Word.

## Surviving a restart

aXet.code can lose the conversation after an LLM error (a 429 rate limit, a dropped
connection) and start the same task again with no new message from the person —
measured three times in one Fast Scan run on 2026-09-25, each time asking twenty
minutes of answers again. So this skill keeps its own record on disk:

- **`work/.state/ts-generator.json` under the project root** (beside `docs/`; `work/` is the
  layout's place for intermediate files, and a role agent may not write under
  `.axet-code/`). Every answer the person
  gave (in their words), every choice settled, the source files in use, the steps
  finished with their output files, and `next` — the step to do now. Write it the
  moment one of these changes, not at the end.
- **Read it first, on every run.** If it exists and is not `"complete": true`, say in
  one line what you are reusing and continue from `next`; ask only what it does not
  hold. A run that begins again without a new request from the person is exactly
  this case — never ask again what the file already answers.
- **Close it** with `"complete": true` when the deliverable is done. A new request
  for another deliverable renames the old file with its date and starts a new one.
- Decisions and paths only: no document text, no source content, nothing the
  person did not type.

For this skill that is: the FS it starts from, the objects and naming settled
against the project brief, the answers given, the sections written, and the
output file.


## Output files

```
<output_dir>/
├── <WRICEF_ID>-TS-Part1-Header.md ... Part5-Diagrams.md   (only the parts with content)
├── <WRICEF_ID>-Teknik-Spesifikasyon.md    (merged)
├── <WRICEF_ID>-Teknik-Spesifikasyon.docx  (always — the budget is measured on it; .pdf beside it when a PDF is delivered)
├── <WRICEF_ID>-TS-Ozet.md                 (OPTIONAL — only if the user asked, STEP 8)
├── <WRICEF_ID>-Entegrasyon-Detay.json     (integrations only — the answers, STEP 6a)
└── <WRICEF_ID>-Entegrasyon-Detay.xlsx     (integrations only — the PO/CPI team's sheet)
```

Integration-only: the two `Entegrasyon-Detay` files, and no Part 1–5.

## Critical rules

1. **Project facts come from the brief; technical content from the FS and answers.**
   Neither is ever invented.
2. **Do not generate the TS without the STEP 4 round and its answers.**
3. Every object in the 2.1 Object List must be detailed in later sections and named
   by the formulas in `references/NAMING_STANDARD.md` (brief supplies Prefix1/PkgNo).
4. Include complete message texts (message class/number **and** full text with placeholders).
5. Use numbered pseudocode, code-translatable, per method.
6. Stay within the scope's page budget (`references/SPEC_LENGTH.md`), measured on the
   render; leave out what does not apply and list it on the one closing line; cite the
   FS by FR/BR number, never copy it.
7. Preserve UTF-8 characters (ı, ğ, ş, ç, ö, ü, İ).
8. The brief's Clean Core profile governs: what it forbids is not proposed, what it
   allows with a reason carries the reason, what it calls an exception waits for the
   project lead. The rules are in the `clean-core` skill's `references/PROFILES.md`,
   never restated from memory.
9. Mark any point the user did not answer as an explicit "Assumption".
10. When the code exists: every line of `docs/_Project/Rule-Exceptions/rule-exceptions.jsonl` whose
    object belongs to this development goes into the TS's exceptions as one line (rule, object,
    line, reason, who approved) -- the approved rule breaks live there, never as code comments.

## Error cases

| Error | Fix |
|-------|-----|
| `pdfjs-dist` not installed (`extract_pdf.js` exit 3) | Ask once, then run `node <SCRIPTS>/deps.js --install` yourself (Requirements) |
| office-pdf not found | Ensure the **office-tools** plugin/skills are installed (or set `OFFICE_PDF_SCRIPT` to its `md_to_pdf.py`) |
| Mermaid render timeout | Reduce/simplify the diagrams |
| `spec_length.py` over budget | Shorten the sections it lists; never drop an object, message, test or open point |
| Turkish characters garbled | Ensure UTF-8 encoding throughout |
| PDF contains only filenames | Use `merge_and_pdf.py` — do not pass part files individually |

## References

Each step above says when to read its reference (`TS_TEMPLATE.md`, `SPEC_LENGTH.md`,
`NAMING_STANDARD.md`, `INTEGRATION_SHEET.md`, `SYSTEM_VERIFICATION.md`,
`CLEAN_CORE_IN_TS.md`, `TS_PARTS.md`, `SCREENS.md`, `TS_SUMMARY.md`,
`DOCUMENT_LANGUAGE.md`, `DOCS_LAYOUT.md`). Other skills this one leans on: `fs-generator`
(authors the FS), `clean-core` (`references/PROFILES.md`, `references/PUBLIC_CLOUD.md`),
`office-pdf` / `office-docx` (rendering), `project-store` (approval), and
`abapgit-workflow` or the sap-adt agent to *deliver* the resulting ABAP.
