---
name: bbp-creator
description: Use when the user asks to create/generate a SAP Conceptual Design / Business Blueprint (BBP) Solution Document from meeting notes, Fast Scan analyzer Q&A, workstream plans or a requirements/ister list — "create BBP", "generate conceptual design document", "BBP oluştur", "konsept tasarım dokümanı hazırla", "solution document yaz", "blueprint hazırla". Works for ANY SAP module (MM, SD, FI/CO, PP, QM, PM, HR, PS, EWM, …) — detects the module(s) from the source documents, no need to state it. Produces a Word document in the fixed five-section shape (Purpose / Analysis with a strict current-state section / Best Practice Process Flow with Scope Item IDs and Fit-Gap / Functional Design / Developments), either one document with a chapter per topic or one document per scope item. Ranks conflicting sources by recency, keeps every open point in one table rather than as prose caveats, and traces content to requirement IDs when an ister list exists.
---

# Solution Document (BBP) Generator

## When to use this skill

The user provides project input documents — meeting notes, Fast Scan analyzer Q&A (Excel),
workstream (WS) plans, requirement/ister lists — and asks for a **Conceptual Design / Business
Blueprint (BBP) Solution Document** in Word, following the customer's fixed template.

**Module-agnostic** (piloted on MM): never hard-code MM assumptions; derive the module and its
content from the current sources.

## When this skill is not the right tool

A BBP is a **conceptual design**, before anyone builds it. Already built: [`../as-built-doc/SKILL.md`](../as-built-doc/SKILL.md)
or [`../sap-enduser-doc/SKILL.md`](../sap-enduser-doc/SKILL.md). One development: [`../fs-generator/SKILL.md`](../fs-generator/SKILL.md),
then [`../ts-generator/SKILL.md`](../ts-generator/SKILL.md). "Should we build this at all":
[`../sap-cr-scope/SKILL.md`](../sap-cr-scope/SKILL.md) or [`../library-match/SKILL.md`](../library-match/SKILL.md).
No source documents: the design itself is the consultant's job, not a generator's.

## Three rules that decide whether the document can be trusted

These override anything else in this file.

1. **The current-state section contains no SAP.** `2.1 Current Situation` describes how the work is
   done today — process steps, departments and roles, manual handling, Excel/e-mail/paper, data
   sources, approval points, existing integrations, pain points. It contains **no** target design:
   no transaction code, no Fiori app, no configuration, no SAP role, no development, no Best
   Practice, no proposed solution. An existing SAP system may be named only when the sources state
   it is in use today, and then only *that* it is used, never how the target will use it. The SAP
   answer lives in sections 3, 4 and 5 and nowhere earlier.

2. **Prose never carries a caveat; open points go to one table.** Anything the sources do not settle
   — a threshold, an approval limit, an owner, an integration detail, a business rule — becomes a
   row in `2.1.10 Açık Konular ve Varsayımlar`, with the affected process, the responsible party
   and the decision needed. The body text does **not** say "teyit edilmeli", "varsayım",
   "netleştirilecek" or anything like it, and does not fill the gap with a plausible value either.

3. **Nothing is invented.** No business rule, organisation element, threshold, approval limit or
   integration the sources do not contain. No Scope Item ID from memory. No requirement reference
   that is not in the ister list. A silent source → rule 2. A source contradicted by a newer one →
   the newer one wins and the contradiction is recorded (see "Sources and scope").

## Sources and scope (settle before drafting)

**A Word or Excel document** (an FS, a TS, an analysis file) is read with `py <SCRIPTS>/doc_text.py "<file>" --out work/okunan/<name>.txt`, then the `.txt`: it also reads what Word embeds (HTML screen mock-ups, Excel field lists) that other readers drop; `--list` names them.

**Scope is a runtime input, not a template blank.** The document covers exactly the modules, Scope
Item IDs and process headings the user names; if none were named, derive them from the sources and
**state them back once** before drafting. Everything outside that line is excluded — even when it
appears in the meeting notes. An out-of-scope process with a dependency or interface to the scoped
one gets a short entry under *Kapsam Dışı Bağımlılıklar* at the end, and no functional design or
development detail.

**Source priority, highest first:** (1) decisions in the **most recent** meeting notes; (2) earlier
meeting notes, newest first; (3) the WS plan; (4) Fast Scan analyzer answers; (5) any other
supporting document. A Fast Scan answer a later meeting changed is superseded. A genuine conflict:
take the newest meeting decision as the target design, list it in `2.1.9 Tespit Edilen
Tutarsızlıklar` naming both versions and which was taken, and **never resolve it by inventing a
third position**. A question no source has decided is not a conflict — it is an open point (`2.1.10`).

## Module scope & detection (first, before drafting anything)

Read [`references/MODULES.md`](references/MODULES.md) (signal table and per-module substance), then:
(an HR chapter also reads [`references/HR_SECTIONS.md`](references/HR_SECTIONS.md): its sub-headings under 4.)

1. **Detect the module(s) from the source documents**, not the user's phrasing; several at once is
   normal (each chapter scoped to its own; a cross-module dependency noted only where sources say so).
2. **State it once** before drafting ("Bu notlar QM sürecini anlatıyor, dokümanı QM için
   hazırlıyorum."). Genuinely ambiguous: `ask_user` with the candidates — never silently guess.
3. **Reflect it in the title and Purpose** ("<Customer> - QM Conceptual Design Document") and in the
   Best Practice file (step 2 of "How to use this skill").

## Requirement traceability (when a requirements/ister list is supplied)

If any source contains an explicit list — an "İster Listesi", "Requirements List", numbered
FR-xx/REQ-xx items, or a Fast Scan column enumerating discrete asks —
extract it first as a lookup (ID → short description); end a Functional Design sentence that
addresses one with **(Ref: İster 12)**; fill the **İster Ref** column of `3.4 Fit-Gap` and
`5.1 Geliştirme Listesi`; list every ID no section addressed under *Karşılanmayan İsterler*. **Never
invent a requirement reference** — content that traces to none carries none, and with no list
supplied none of this applies.

## Document language

**One** language per BBP (the brief's, else the person's, said once); every title, sub-section
name, table column, field label and closing summary comes from
[`references/DOCUMENT_LANGUAGE.md`](references/DOCUMENT_LANGUAGE.md) in it (`Bölüm N` is `Chapter N`;
the template's headings are structural keys). Names, Scope Item descriptions (SAP's English) and
quotes stay as they are. **Do not rely on remembering this**: render with `--lang <tr|en>` —
`office-docx` translates every heading and table header row in the table and prints
`[doc-language] N heading(s) … put into 'en'`; if it also prints `NOT in the table, still Turkish`,
translate those headings in the Markdown yourself, tell the person which, and render again.

## Document structure

The full skeleton is [`references/BBP_TEMPLATE.md`](references/BBP_TEMPLATE.md) — read it before
drafting. One unit of blueprint:

| section | sourced from | carries |
|---|---|---|
| **1. PURPOSE** | everything below it — written last | 4–5 sentences, Scope Item ID named |
| **2. ANALYSIS** — `2.1 Current Situation` | the source documents only | today's process, 2.1.1–2.1.10; **no SAP** (rule 1); decisions (2.1.8), conflicts (2.1.9) and open points (2.1.10) each in their own table |
| **3. BEST PRACTICE PROCESS FLOW** | the bundled scope-item reference | Scope Item ID visible; steps in the reference's hierarchy; apps/roles table; **3.4 Fit-Gap** — Fit / Partial Fit / Gap per step, one table, no separate GAP list |
| **4. FUNCTIONAL DESIGN** | meeting decisions + in-scope Best Practices | 4.1 overview · 4.2 end-to-end target flow · 4.3 org structure · 4.4 master data · 4.5 documents · 4.6 workflow/approval · 4.7 integration · 4.8 reporting/KPI · 4.9 exceptions — **only the sub-sections the sources support** |
| **5. DEVELOPMENTS** | 3.4's Gaps + 4.x | every candidate first answered *standard / configuration / development*; 5.1 list; 5.2 one detail block per development, concrete enough to hand to `fs-generator` |

Followed by three closing summaries: *Kapsam Dışı Bağımlılıklar*, *Açık Konular* (pointing at
2.1.10, not repeating it), and *Karşılanmayan İsterler* when a requirements list exists.

**Sub-sections are used, not filled.** A heading the sources cannot populate is absent — no
heading, no sentence saying there is nothing — and named once, on the document's closing line:
`Kapsam dışı bölümler: 4.6 Workflow, Onay ve Yetki Tasarımı · 4.8 Raporlama` (English: `Out of
scope sections:`; `references/DOCUMENT_LANGUAGE.md`). A document that left nothing out writes no
line. **The same goes for a single field**: `Yetki gereksinimleri: Yok`, `Kontrol / karar noktası:
—`, `İş kuralları: Belirtilmemiştir` say nothing — omit the line. A topic that still needs a
decision is a row in 2.1.10, which is different from a heading with nothing to say.

**Never print the same fact twice.** The template says which half owns each field (3.2's step
blocks vs 3.3's app table; 5.1's table vs 5.2's blocks) — follow it, and key a detail block to its
table row by name rather than restating it. **The ban is on repeated fields, never on sections,
tables or rows**: 3.3 and 3.4 are written for every chapter, 3.4 has a row for every step in 3.2,
and 5.2 has a block for every row in 5.1.

**A customer template is the exception, not the default.** When the brief's front matter carries
`doc_template:` or the user hands a blueprint template over, read
[`references/CUSTOMER_TEMPLATE.md`](references/CUSTOMER_TEMPLATE.md) first: its headings replace
the template's, the content rules stay. Never ask for a template.

### Packaging: one document or several

**One document, one chapter per topic** is the default (one document-level Purpose, never per
chapter). **One document per Scope Item** (own meta block and Purpose each) when the customer's
template or the user asks, or when one scope item would need its own table of contents. Both
plausible: ask once; otherwise the default, and say which you chose.

## How to use this skill

1. **Gather inputs** (meeting notes, Fast Scan Q&A, WS plan, any ister list), **detect the module**,
   **settle scope and rank the sources**, then extract `2.1`, `4.` and `5.` strictly from them —
   rule 1 in 2.1, rule 2 for every gap, decisions/conflicts/open points in 2.1.8/2.1.9/2.1.10.
2. **Section 3 comes from the bundled reference — never from the internet and never from memory.**
   `references/bp/`, split by LOB; nothing is downloaded.
   - **`Grep` the LOB file**: MM → `sourcing.tsv` (and `supply-chain.tsv`), SD → `sales.tsv`, FI/CO →
     `finance.tsv`, PP and QM → `manufacturing.tsv`, PM → `asset-mgmt.tsv`, PS →
     `rnd.tsv` (`_meta.json`'s `dosyalar` map is authoritative). No clean mapping: `Grep` the whole
     directory rather than guess. **HR has no LOB file worth searching** (`hr.tsv` holds one row: the
     S/4HANA package carries almost no HR scope items, HR processes live in SuccessFactors / H4S4):
     `Grep` the whole directory for the concept (payroll posting sits in `finance.tsv`); with no hit,
     section 3 says so in one sentence and the process stays a 2.1.10 row — never a scope item from memory. Never load a whole file into context.
   - **One concept, or one Scope Item ID, per `Grep`** — a broad alternation hits the 100-match cap
     and loads the file by the back door.
   - **All lookups once, for the whole document, as soon as the chapter list exists** — never again
     per chapter; grep again only for an ID that pass genuinely missed.
   - Present the Scope Item's `Solution Activity (Hierarchy)` steps in order; **leading spaces carry
     the tree depth** (four per level) — reproduce it. Show the **Scope Item ID** next to every best
     practice ("Bank Integration with SAP Multi-Bank Connectivity (16R)"). A user-supplied ID list:
     filter to it instead of keyword search.
   - **State the reference's date once**, in the end-of-task report, from `_meta.json` (`tarih`) —
     SAP renumbers and retires scope items. Not per chapter, not in the document.
   - **A newer or customer-specific export wins** (conventionally `Best Practices/*.tsv|.xlsx|.csv` in
     the project folder): use it and say so ([`references/SCOPE_ITEM_EXPORT.md`](references/SCOPE_ITEM_EXPORT.md)).
   - **Nothing matched?** Write that no best practice was found. Never write this section from
     recollection: an invented scope item ID reads exactly like a real one (rule 3).
3. **Apply requirement traceability** where a list was supplied.
4. **Apply Clean Core principles** in sections 4 and 5: standard Fiori apps / released APIs named in
   the reference over classic transactions or direct table access; flag anything needing a
   non-released object; never invent an app ID. In section 5, a candidate standard or configuration
   covers is recorded as exactly that, in the template's wording — not a Z object.
5. **Render to Word with the `office-docx` skill** — pass `--lang <tr|en>`, and the eyebrow and
   classification from `references/DOCUMENT_LANGUAGE.md`. Named after the detected module
   (`<Customer> - QM Conceptual Design Document.docx`), or the Scope Item when packaging per scope
   item, in `docs/_Project/BBP/` (`references/DOCS_LAYOUT.md`) — the name the assembled Markdown
   carries (rule 0 below). Assemble first; do not restructure at render time.

   Pass the document title as `--title`, **the same text** as the assembled Markdown's `#` line, and
   keep that line: `office-docx` owns the title, and with `--title` it replaces a leading `# …` line
   with its title block instead of printing the title a second time as Heading 1.

   Once rendered and accepted, offer to approve and save it through the **`project-store`** skill
   (`--kind BBP`), under that skill's rules: explicit yes only, re-render before saving if approval
   changes anything inside the document, and never report exit 3 (store not synced) as saved.
6. **Ask for missing inputs** (via `ask_user`, one question) only if none of the source documents
   (meeting notes / Fast Scan Q&A / WS plan) were provided at all, or module detection is genuinely
   ambiguous. Otherwise proceed with what is available; gaps become 2.1.10 rows (rule 2), not a block.

## Surviving a restart

aXet.code can restart the task after an LLM error with no new message. So:

- **`work/.state/bbp-creator.json` under the project root** (beside `docs/`; a role agent may not
  write under `.axet-code/`): every answer the person gave (their words), every choice settled (the
  detected module and its confirmation, the scope stated back, the packaging, the ranked source
  list, the chapter plan), the source files, the steps finished with their outputs, and `next`.
  Write it the moment one changes, not at the end. The part files keep the text; this keeps the rest.
- **Read it first, on every run.** Exists and not `"complete": true`: say in one line what you reuse,
  continue from `next`, ask only what it does not hold — never again what it already answers.
- **Close it** with `"complete": true` when done. A request for another deliverable renames the old
  file with its date and starts a new one.
- Decisions and paths only: no document text, no source content, nothing the person did not type.

## Working chapter-by-chapter (mandatory for multi-chapter documents)

Never draft or edit a multi-chapter BBP in one pass — creating and revising are split into one unit
of work per chapter (truncation risk; the user checks scope as it goes). Why each rule exists: [`references/RUN_HISTORY.md`](references/RUN_HISTORY.md).

### A. Creating a new BBP from scratch

0. **Settle the file name and the heading levels before chapter 1.** Decide the final document name
   now (step 5 of "How to use this skill"), create `work/bbp/<stem>_parts/` under the project root (intermediate files in
   `work/`, the document in `docs/_Project/BBP/` — [`references/DOCS_LAYOUT.md`](references/DOCS_LAYOUT.md)),
   write the meta block as `<stem>_parts/00-meta.md`, and fix the nesting. None of this is
   renegotiated once chapters exist:

   | level | what sits there |
   |---|---|
   | `#` | the document title, once |
   | `##` | `1. PURPOSE` — document-level, written last |
   | `##` | `Bölüm N: <name>` — one per chapter |
   | `###` | that chapter's `2. ANALYSIS` … `5. DEVELOPMENTS` |
   | `####` | their sub-sections (`2.1 Current Situation`, `3.1 …`) |
   | `#####` | the numbered items under those (`2.1.1 …`, `5.2.1 …`) |

   A single-chapter document sits one level higher (sections `##`, `2.1` `###`, `2.1.1` `####`).
   A numbered item is always a heading, never a bold paragraph. `BBP_TEMPLATE.md` describes **one
   chapter** (sections at `##`); in a multi-chapter BBP every template heading moves down one level.
   No invented container heading — the document title already is one.
1. **Plan the chapter list first, and say it out loud.** Register one todo per chapter (`todos`
   tool), plus one closing task for the Word render. Before drafting a word, tell the user how many
   chapters there are, roughly how long that is (~90 seconds per chapter of the usual size), and
   that **no Word file appears until the very end** — otherwise a quiet folder reads as a hang.
2. **Draft one chapter at a time, each into its own file** under `<stem>_parts/`, numbered in
   document order: `02-bolum-01.md`, `03-bolum-02.md`, … Gather that chapter's source material,
   then write its sections **2 → 3 → 4 → 5** in template order as a single `write`. Section 1 waits.
   Absent headings and fields, and the no-repeated-fields rule, are in "Document structure". **One
   file per chapter, never one growing document.** Update the todo list every 2-3 chapters, not
   after each one.
3. **Write the document-level Purpose last**, once every chapter exists, to
   `<stem>_parts/01-purpose.md` (it sorts into second place). Then **assemble the parts into
   `docs/_Project/BBP/<stem>.md`** (`py <SCRIPTS>/docs_layout.py dir --type BBP` prints the folder;
   `<SCRIPTS>` is this skill's `scripts/`) with the skill's script — never re-typed, never a pipeline:

   ```
   py <SCRIPTS>/merge_parts.py "work/bbp/<stem>_parts" "docs/_Project/BBP/<stem>.md"
   ```

   It joins the parts in name order (UTF-8), prints parts and lines, refuses an empty folder.
4. **Render to Word only once, at the end** (step 5).
5. **Checkpoint after every 2-3 chapters**, always — "Chapters 1-3 done, continuing with 4-6" —
   so the user can redirect scope. No chapter-count threshold.
6. **Read each reference once.** `SKILL.md`, `BBP_TEMPLATE.md` and `_meta.json` stay in context
   after the opening pass. The document's structure is the part-file listing (`ls <stem>_parts/`),
   never a `view` of the assembled document.
7. **Never restart the document.** If the structure turns out wrong mid-run, repair it in place
   with `edit`. Rule 0 is there so the question is never open.

### B. Analyzing / revising an existing BBP

1. **Read the whole document first** (`view`, no offset/limit).
2. **One todo per affected chapter/section.** An ambiguous scope ("remove the Türkiye content" —
   one chapter or all?) → **ask via `ask_user`** with concrete options *before* editing anything
   wider than the chapter under discussion.
3. **One chapter per turn** when the user asks for "sırayla" / step-by-step: edit that chapter only,
   report concisely, name the next chapter, and wait for the go-ahead (`onaylıyorum` / "continue").
4. **After an edit pass across chapters**, re-scan the whole file for residual mismatches (a Fit-Gap
   row or Functional Design paragraph referencing content another chapter's edit removed, an İster
   Ref pointing at an ID that no longer exists) and fix them before declaring the pass complete.
5. **Re-render once**, after all requested chapters, unless the user asks for intermediate versions.
6. **Report status honestly.** Asked "is everything done", re-diff the original request against the
   current file chapter by chapter (not from memory); call out anything skipped or partial.

## Reference data

`references/`: `BBP_TEMPLATE.md` (skeleton, Turkish labels verbatim), `MODULES.md`, `bp/*.tsv` +
`_meta.json` (scope items per LOB; source, sha256, rows, date), `SCOPE_ITEM_EXPORT.md` (bundle
split, refresh, project override), `CUSTOMER_TEMPLATE.md`, `RUN_HISTORY.md`, `DOCUMENT_LANGUAGE.md`, `DOCS_LAYOUT.md`. The
Word rendering is [`../../../office-tools/skills/office-docx/SKILL.md`](../../../office-tools/skills/office-docx/SKILL.md)'s.
