# The customer's own user-guide form (`user_guide_template:`)

Usually absent: the guide is the kit's Word document (`scripts/to_word.py`). When a customer
insists on its own form, the project brief names it in one line,
`user_guide_template: docs/_Project/Templates/<form>.docx` (`.docx` or `.dotx`, a path from the
project root), and the guide is written INTO that form instead. Nothing else changes: the same
analysis, the same screenshots, the same principles (nothing unverified, business language).

Where the guide form is the project's test form, it is a "Geliştirme Kullanıcı Dökümanı" with the
development's identity block, the test data, one table per scenario with its steps and a
screenshot per step, and the approval signatures. The result and accept/reject columns are left
empty: the customer fills them on paper.

## 1. Write `work/<TCODE>__<VARIANT>/guide.json`

```json
{
  "title": "<business name of the program>",
  "lang": "tr",
  "jira": "SAP-12345",
  "module": "QM",
  "dev_title": "QM037 - <business name>",
  "tcodes": "ZQM0051",
  "integrations": "N/A",
  "date": "25.11.2026",
  "test_data": [{"id": "TD-01", "what": "<field or object>", "document": "<value used>"}],
  "cases": [{
    "id": "TC-01", "kind": "Pozitif Test",
    "description": "<what the user achieves>", "precondition": "<what must be true>",
    "expected": "<what the user sees when it worked>",
    "steps": [{"no": 1, "action": "<instruction, business language>", "tcode": "ZQM0051",
               "expected": "<what appears>", "shot": "shots/step-01-selection-annotated.png"}]
  }]
}
```

- **When the FS has test steps (SKILL.md Phase 1), its cases are the form's cases one to one:**
  the same order, description, precondition, steps and expected results, in the FS's words;
  `kind` as the FS says it. Otherwise one case per task of the guide (the "Adım Adım Kullanım"
  flow is the first case; each "Örnek Senaryo" is one more). `kind` is exactly the form's word: **"Pozitif Test"** or
  **"Negatif Test"** — nothing else ("Kullanım senaryosu" is not a word of the form). A
  negative case only when the analysis or a captured message shows it; never invented.
- **The main case shows the program working: a result on screen.** Pick selection values
  that return data on this system (read the table with `adt_call.py adt_sql` first: a date
  range, a plant, a document that exists). A made-up value that returns "no record found" is
  not a user guide (2026-11-25: "TEST-DOKUMAN-ORNEK-2026" gave an empty result and the word
  "uydurma" landed in the customer's document). Sensitive columns (e-mail addresses, names,
  amounts) are kept out of the picture — a narrower viewport, a layout without them, or the
  columns scrolled away — never by inventing a value. If no record exists on the system at
  all, say so to the consultant and ask before writing anything.
- `test_data` holds the values the screenshots actually show, in the words a user would say
  ("Gönderim tarihi", "Üretim yeri"); never "uydurma", "örnek", "test" labels.
- `integrations`: **"N/A"** when the development has none (the analysis shows no RFC, IDoc,
  service or file interface). Empty only when it is genuinely not known.
- `jira` / `module` / `dev_title`: the development settled in SKILL.md Phase 1. A value
  that is not known stays empty and is named in the end-of-task report, never guessed.
- `shot` paths are relative to the task folder; use the annotated picture where one exists,
  and say the callout numbers in the step's `action` ("Kontrol Partisi (1)").
- No `status` and no `actual`: those columns belong to the customer.

## 2. Fill the form

```bash
py scripts/test_form.py fill --guide --run work/<TCODE>__<VARIANT>/guide.json --template "<project root>/<user_guide_template>" --out "<User-Guide folder>/<TCODE> - User Guide.docx"
```

`[WARN] left empty: ...` names every placeholder the guide file did not fill: fill it and run
again, or report it. A missing screenshot or a step with no instruction is refused before
anything is written. Each screenshot goes into its step's instruction cell, under the text, at
that cell's width (the customer's own manual guides look so; the tester adds the actual result's
picture to the same row), and the row is kept on one page.

The form: the project's own copy at the brief's path first; when the project has none, the copy
the brief ships (`assets/<form>.tmpl`, which the installer copies to `.axet-code/brief-assets/`) is used and `[INFO]` says so —
pass the brief's path as it is, the script finds it. Only when neither exists (`[FAIL] template
not found`): say so and where the brief says it is kept, and do not fall back to the kit's
document unasked.

Check the result as page images (export to PDF first), like any other render.
