# Spec length — the page budget of an FS and a TS

<!-- The ONE place for the scope rule and the page budgets. fs-generator, ts-generator and
     spec-reviewer read this file; scripts/spec_length.py parses the two tables below at run
     time, so a number changed here changes the check. scripts/test_spec_length.py holds it. -->

Why (Kit-4, 2026-11-19): a very simple report came out of the kit as a 15–20 page TS, and the
skill itself promised a merged TS of about thirty-five pages. Nobody reads that; the developer skims it,
the reviewer does not open it, and the parts that matter (objects, logic, messages, tests,
open points) drown in boilerplate. The budget below is what the content of each scope
actually needs. It is **measured after rendering**, never estimated from the Markdown alone.

## Scope

Scope comes from two things only: the **WRICEF type** and the **number of objects**.

- **TS:** objects = rows of §2.1 Object List — every Z/Y object created or changed
  (program, include, class, interface, CDS view, table, structure, message class,
  transaction, authorization object, form, BAdI implementation, ...). Text elements,
  variants and documentation are not objects.
- **FS:** components = what the FS describes the solution as — each selection screen,
  list or output, form, own table, interface direction, enhancement point, workflow step.
  An FS is written before the objects exist; a component is its nearest stand-in, so the
  FS uses the same thresholds.
- **More than one WRICEF type in one development** (a report with an enhancement, an
  interface with a form): take the larger scope of the types, then one step up, never
  above complex.

<!-- spec-length:scope -->
| WRICEF type | simple | medium | complex |
|---|---|---|---|
| Report | 1-4 | 5-10 | 11+ |
| Form | 1-4 | 5-10 | 11+ |
| Enhancement | 1-3 | 4-8 | 9+ |
| Conversion | 1-3 | 4-8 | 9+ |
| Interface | - | 1-8 | 9+ |
| Workflow | - | 1-6 | 7+ |

`-` means the type is never that scope: an interface always has two systems and a mapping,
a workflow always has an agent rule and a state model.

## Page budget

<!-- spec-length:budget -->
| Scope | TS pages | FS pages |
|---|---|---|
| simple | 5 | 4 |
| medium | 10 | 8 |
| complex | 18 | 14 |

The TS numbers are the user's decision (Kit-4). The FS numbers for medium and complex are
the same proportion as the simple pair (4 / 5 = 0.8 of the TS, rounded down): an FS says
*what*, a TS adds *how*, and the ratio of the two does not change with size.

Both documents are rendered with office-docx `--density spec` (10 pt body, 1.15 leading,
close table padding; every other document keeps the default house style), and **the budget
is always measured on that `.docx`**, title block and contents list included — also when the
deliverable is a PDF. The PDF route (office-pdf, its own style) is for delivery, not for
measurement: build the `.docx` for the measure even if nobody receives it. The two-page TS
summary (`TS_OZET_TEMPLATE.md`) and the one-page FS summary are separate documents with
their own budgets (`summary_check.py`) and do not count here.

## Measuring

```bash
py <ts-generator SCRIPTS>/spec_length.py scope --type Report --objects 3
py <ts-generator SCRIPTS>/spec_length.py check <doc.md> --kind ts|fs --rendered <doc.docx> \
      [--type Report --objects 3 | --scope simple] [--fs <the FS .md>]
```

`check` counts the pages of the rendered file and says **how** it counted, in this order:

1. **Word** (`.docx`, Windows with Word installed): Word opens the file read-only, invisibly,
   and reports its page count; nothing is saved. This is the number a reader sees.
2. **PDF** (`.pdf` passed instead): the page count of the PDF, labelled `pdf`. Only for a
   document that exists as nothing else (an FS received from outside); it is not the
   budget's measure for a document the kit renders.
3. **Estimate** (no Word, or `NTT_DOCX_NO_WORD` set): from the Markdown — words,
   table rows, code lines and pictures against a page model calibrated on Word renders of
   the kit's own documents. It says `estimate` in its output; never present it as measured.

Over budget is exit 1, and the output lists the **longest sections** with their share of
the document. Nothing is cut automatically: the author shortens what the list points at
(usually prose that restates the FS, a generic paragraph, or a diagram that repeats a table)
and renders again. If the content genuinely needs more pages, say so in the review
briefing with the number — never drop an object, a message, a test or an open point to
meet the budget.

`check` also lints the Markdown (exit 1 on a defect):

- **Out-of-scope line** — see below.
- **TS repeats the FS** (`--fs` given): a sentence of eight or more words from the FS's
  requirement or business-rule tables found again in the TS. Reference it instead.
- **No FR/BR reference** — the FS has FR-/BR- numbers and the TS cites none of them.
- **Boilerplate** — a generic authorisation, logging or performance paragraph (a warning:
  rewrite it as project-specific content or leave the section out).

## A section that does not apply is not written

The template's numbering stays (references such as `§2.8` and `bkz. Böl. 6` keep their
meaning), but a section with nothing project-specific to say is **left out**, heading and
all. No "Bu geliştirmede arayüz yoktur." paragraph, no section closed with one sentence.
Instead the document ends its body with **one** line listing every left-out section:

- Turkish: `Kapsam dışı bölümler: 2.2 Veri Modeli ve Yapılar · 2.9 Veri Eşleme · 3. Diyagramlar`
- English: `Out of scope sections: 2.2 Data Model and Structures · 2.9 Data Mapping · 3. Diagrams`

The words are in `DOCUMENT_LANGUAGE.md`. In a TS the line is the last line of the document;
in an FS it is the last line before `12. Onay`. A document that left nothing out writes no
line. A section that is mandatory for every scope (below) is never on the list.

| Document | Always written |
|---|---|
| TS | Doküman Kontrolü · 1.1 Genel Bakış · 1.3 Clean Core Değerlendirmesi · 2.1 Nesne Listesi · 2.5 İşlem Mantığı · 2.12 Test Senaryoları · 4. Karar bekleyen noktalar |
| FS | 1. Doküman Kontrolü · 2. Amaç ve Kapsam · 4. Hedef Süreç (To-Be) · 5. Fonksiyonel Gereksinimler · 10. Test Senaryoları · 11. Açık Konular ve Varsayımlar · 12. Onay |

## The TS does not repeat the FS

The FS is the approved statement of *what*; the TS references it. A business rule, a
functional requirement or an acceptance criterion is cited by its number — `(BR-003)`,
`FR-002` — in the processing logic, the validation table and the test table, and its text
stays in the FS. Copying it makes the TS longer and, after the first FS change, wrong.
The one thing the TS does carry over is the **screen pictures**: they are embedded in
§2.6, not referred to, because not everyone who reads the TS has the FS.

## Tables, not prose; no boilerplate

Where the content is a list of things with attributes (objects, messages, fields, tests,
transport steps, decisions), it is a table. Prose is kept for the reasoning a table cannot
carry — why this design, why not the alternative.

A paragraph that would be true of any development is boilerplate and is not written:
"authorisations follow the SAP standard role concept", "errors are logged in the
application log", "performance will be optimised with suitable indexes", "the development
follows the NTT naming standard". §2.10 Yetkilendirme holds only an authorisation object,
field or role this development adds or checks; §2.11 holds only a number (volume, run
time, schedule) this development must meet. With none, the section is left out.

## A customer template (`doc_template:`)

Usually there is none, and the kit's template is used. When a customer insists on its own
FS/TS template, the project brief carries **one line** in its front matter:

```yaml
doc_template: Templates/ACME-TS-Sablonu.docx
```

The value is a path relative to the project root (the folder above `dev/qa/prod`), or a
bare file name looked for in the project root's `docs/_Project/`. Then the **headings
follow that template** — its order, numbering and titles — and the content rules above do
not change: the budget, the out-of-scope line, the FR/BR references, no boilerplate. A
heading of the customer's template with nothing to say goes on the out-of-scope line, in
the customer's wording. The catalog generator refuses a value that is not one line, is an
absolute or `..` path, a URL, or a file type other than `.md`, `.docx` or `.dotx`
(`plugins/project-kb/README.md`).
