# The five part files

Read before creating the part files in STEP 5. `TS_TEMPLATE.md` is the skeleton; this
says what each part holds. Moved out of SKILL.md on 2026-11-20, text unchanged (the
paragraph on what an earlier version required is history).

## STEP 5: the five part files, section by section (from SKILL.md)

The parts are a way of writing in steps; the reader gets one merged document. A part
whose sections are all out of scope is not written (`merge_and_pdf.py` merges whatever
parts exist, in order).

- `<WRICEF_ID>-TS-Part1-Header.md` — `## Doküman Kontrolü` (unnumbered) holding the
  header table (customer/project/module from the
  brief; *project* is the brief's **Proje adı**, never the folder name or the
  `project:` code — those are technical identifiers; **Kapsam Düzeyi** = scope with type
  and object count) and the Revision History as its `###` sub-heading. Never `###`
  straight under the `#` title: the levels jump and the contents list opens with two
  orphan lines. Then 1. Technical Context: 1.1 Overview (approach and why, and the FR/BR
  numbers this TS covers — the business purpose is the FS's, cited not retold), 1.2
  Architecture (one Mermaid, medium/complex only), 1.3 Clean Core Assessment + evidence
  table, 1.4 Assumptions, 1.5 Dependencies
- `<WRICEF_ID>-TS-Part2-Solution.md` — 2.1 Object List (with a **Doğrulama** column
  when STEP 5a ran, and the FR/BR each object serves), 2.1a Class/Interface method
  signatures (full ABAP), 2.1b CDS/RAP detail, 2.2 Data Model & Structures
- `<WRICEF_ID>-TS-Part3-Logic.md` — 2.3 Input, 2.4 Output, 2.5 Processing Logic (numbered
  pseudocode per method, each step citing the FR/BR it implements), 2.5a Enhancement/BAdI
  detail, 2.6 UI design **with a picture of every screen** (below), 2.7 Validations (the
  message table: class, number, type, full text, FR/BR), 2.8 Error Handling (only what is
  specific: exception classes, rollback, what the user or job log sees)
- `<WRICEF_ID>-TS-Part4-Test.md` — 2.9 Data Mapping, 2.10 Authorization (only a check this
  development adds), 2.11 Non-Functional Requirements (only numbers it must meet), 2.12
  Test Scenarios (table, every covered FR/BR in a row), 2.13 Transport & Deployment (only
  steps beyond the standard landscape), 2.14 Appendix
- `<WRICEF_ID>-TS-Part5-Diagrams.md` — 3. Diagrams (simple: none; medium: at most 2;
  complex: at most 4 — only a diagram that shows what no table shows), 4. Karar bekleyen
  noktalar (always), then the closing out-of-scope line

What used to be here and is gone (Kit-4): the Definition-of-Done checklist (the team's
standard, the same in every TS), the "at least 5 Mermaid types" rule (a diagram that
redraws §2.5 is length without information) and the closing summary (the two-page
summary of STEP 8 does that job, as a separate document).

---

## Project brief: the namespace line and why a TS carries `<ZPKG>` (from SKILL.md)

- **Namespace convention** → supplies the `<Prefix1>` (Z/Y) for the naming standard
  below; on conflict the brief wins. **Never put a concrete package name in a TS:**
  the package is the next free number in the development system when work starts,
  which nobody can know while the document is being written, and claiming one lets
  another development take it first. Write the `<ZPKG>` placeholder instead
  (NAMING_STANDARD §1.2) — package, program, includes, classes and structures all
  carry it, so one substitution resolves the whole document. A developer resolves
  it with three questions (module / package / transport) before the first object
  is created; that step belongs to the `sap-adt` skill, not to this one.

## STEP 5: the two object types ADT cannot create (from SKILL.md)

**Two object types cannot be created through ADT at all** — a developer reading the TS
will hit a 404 and may conclude the design is impossible. When the Object List contains
either, add a one-line note next to it in section 2.1 naming the generator, so the reader
knows there is a route:

| In the TS | Prefix2 | Route for the developer |
|---|---|---|
| Adobe Form / Adobe Interface | `AF` / `IF` | `sap-consultant/adobe-gen` (layout still LiveCycle) |
| Classic Dynpro / GUI status / titlebar | — | `sap-consultant/screen-gen` |

Both need a one-time generator FM in the target system. Do **not** name a package for
them either — `<ZPKG>` applies here as everywhere (§1.2); the generators take the package
and transport as parameters, resolved by the three questions when work starts.

## STEP 6: the `--title` rule (from SKILL.md)

`--title` is the **business** title, not the WRICEF id: it also becomes the
footer's left slot, which is what names the document on a page torn out of a
printed copy, and `ZFI015` alone tells a reader nothing. The NTT mark is placed
in the header of every page automatically — pass nothing for it. A **simple** TS adds
`--toc off`: a contents page is a fifth of its budget and a five-page document is
navigated by its headings.

## The References list as it stood in SKILL.md

- `references/TS_TEMPLATE.md` — the TS's sections, numbers and what each holds
- `references/SPEC_LENGTH.md` — scope, page budget, out-of-scope line, FR/BR rule,
  `doc_template:`; the one place for them (fs-generator and spec-reviewer read it too)
- `references/INTEGRATION_SHEET.md` — the integration team's sheet: when it is written,
  its questions, the integration-only path, and `scripts/integration_sheet.py`
- `references/SYSTEM_VERIFICATION.md` — the seven catalog queries STEP 5a runs, why each
  is filtered the way it is, and the rule that no connection means the TS is written
  exactly as before
- `references/NAMING_STANDARD.md` — the binding NTT DATA/TR naming standard for every
  Z/Y object the TS names (tokens, per-type formulas, package hierarchy, ZNT shared
  packages, AI application rules)
- [SAP Clean Core Extensibility Guide](https://help.sap.com/docs/sap-btp-abap-environment/abap-environment/clean-core)
- The `fs-generator` skill (sap-consultant plugin) — authors the FS this skill consumes
- The `clean-core` skill (same plugin) — verify object release status for the brief's
  target; its `references/PROFILES.md` holds the Clean Core profiles and
  `references/PUBLIC_CLOUD.md` what a TS looks like on Public Cloud
- The `office-pdf` / `office-docx` skills (office-tools plugin) — PDF / Word rendering
- To *deliver* the resulting ABAP, use the `abapgit-workflow` skill (abapgit-bridge
  plugin, developer-in-the-loop) or the sap-adt agent directly
