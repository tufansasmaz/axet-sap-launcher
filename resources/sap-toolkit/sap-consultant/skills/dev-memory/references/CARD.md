# The card: what goes in `dev-memory.json`

You write **one JSON file**; `scripts/memory.py render` turns it into `dev-memory.html` (the page,
three tabs), `dev-memory.md` (the same as text) and `.index-terms.txt` (what the project's
`docs/00-index.html` searches). Never write the HTML yourself. A full example, from a real test
development on a sandbox system: [`example/dev-memory.json`](example/dev-memory.json).

## The three layers

| Layer | Read in | What it answers |
|---|---|---|
| **Card** | 30 seconds, one screen | what it does, why it exists, where it is triggered, the 3-5 objects a fix starts in, where it breaks most often; a box that maps a typed complaint to a step |
| **Story** | 5 minutes | ONE example record followed end to end: each step with its object, the code excerpt, the line (highlighted, the breakpoint), what it reads and writes, where to look and the likely causes |
| **Deep** | when changing it | object map (who calls whom), reads and writes (one object: a line of table chips; two or more: a matrix, written tables first and marked, `R/W` where an object does both, a table name clickable), decisions and their reasons, the code map with line references, the revision guide and a self-test |

## The shape

```jsonc
{
  "lang": "tr",                                     // or "en"
  "dev": "MM014", "jira": "SAP-11776",              // the development; "scope" for a package card
  "title": "Sipariş tutar eşiği kontrolü",
  "system": "DEV", "package": "ZMM014", "transport": "DEVK900123", "date": "2026-11-19",
  "contexts": [{"id": "dialog", "label": "Diyalog"}, {"id": "update", "label": "Güncelleme görevi"},
               {"id": "background", "label": "Arka plan (job)"}],
  "card": {
    "what": "one sentence (<= 180 characters)",
    "why": "one sentence (<= 180); [BİLİNMİYOR] when no source says",
    "trigger": "t-code, event, job, BAdI -- where it starts (<= 140)",
    "objects": ["ZMM014_R_...", "ZCL_MM014_...", "ZMM014_T_LOG"],       // 3-5, the ones a fix starts in
    "breaks": [{"where": "Mail: `notify`", "why": "send( ) without COMMIT WORK"}]   // 1-3
  },
  "story": {
    "example": "a role and test values, never a real record: 'bir satınalma siparişi, üç kalem'",
    "steps": [{
      "id": "s1", "title": "Kalem tutarları toplanır", "object": "ZCL_MM014_CHECK", "where": "sum_amount",
      "context": "dialog", "line": 55,                            // the breakpoint line, inside the excerpt
      "code": {"from": 53, "text": "  METHOD sum_amount.\n    SELECT ...\n  ENDMETHOD."},  // the source's own lines
      "reads": ["EKPO"], "writes": [],
      "detail": "optional, one sentence", "breakpoint": "what to watch when it stops there",
      "symptoms": ["yanlış tutar", "toplam hatalı"],           // the complaints that land on this step
      "look": ["EKPO: SE16N, LOEKZ", "ME23N"],                 // where to look when it goes wrong
      "causes": ["WHERE'de LOEKZ yok", "..."],                 // 1-3 likely causes
      "include": "optional: the include a SAP GUI breakpoint needs", "mark": null
    }]
  },
  "deep": {
    "objects": [{"name": "ZCL_MM014_CHECK", "type": "CLAS", "purpose": "...", "calls": [], "called_by": [],
                 "reads": ["EKKO"], "writes": ["ZMM014_T_LOG"], "if_changed": "...", "mark": null}],
    "tables": [{"name": "ZMM014_T_LOG", "role": "write", "text": "...", "keys": ["MANDT", "EBELN"]}],
    "decisions": [{"what": "...", "why": "... or [BİLİNMİYOR]", "source": "TS 4.2 / kod satır 73"}],
    "code_map": [{"object": "ZCL_MM014_CHECK", "where": "sum_amount", "line": 55, "to": null,
                  "anchor": "SELECT SUM( netwr )", "what": "Tutar toplamı"}],
    "revisions": [{"ask": "Eşik değişsin", "objects": ["ZCL_MM014_CHECK"], "tables": [],
                   "tests": ["eşiğin altında ve üstünde bir sipariş"], "dont_touch": ["ZMM014_T_LOG"]}]
  },
  "unknowns": [{"what": "...", "who": "modül danışmanı"}],
  "versions": {}                                    // written by `memory.py stamp`, never by hand
}
```

Text fields take `` `NAME` `` (code; a described object becomes clickable), `**bold**`,
`[ÇIKARIM]` and `[BİLİNMİYOR]`. A `mark` of `çıkarım` or `bilinmiyor` does the same for a whole item.

## What the renderer refuses (`render`, exit 1)

- a missing layer, an empty object list, a step without code (unless marked `bilinmiyor`), a
  breakpoint `line` outside its excerpt, a step without `causes` or `look`;
- a card over budget: `what`/`why` 180, `trigger` 140, a `breaks` row 170, 1000 in all; 3-5 objects;
  2-9 steps;
- a Z/Y name used in the card, a step, the code map or the revision guide that is not described
  under `deep.objects` or `deep.tables` -- usually a typo;
- a number of seven digits or more in prose -- a record number; write the role instead.

## What `check` adds (against what was read)

- every Z/Y name anywhere in the JSON is in the evidence (`--evidence`, one or more object lists)
  or `--allow`;
- every step excerpt is, line for line, the saved source (`--src`, files named `<OBJECT>.abap`);
- every code-map `anchor` stands on its `line` (or between `line` and `to`).

A line reference whose object has no saved source is a finding, not a pass. Exit 2 means a part
was not checked.

## Writing the symptoms

Write them as the complaint arrives, in the user's words: *mail gitmedi*, *yanlış tutar*, *ekranda
alan boş*, *log yok*, *job hata verdi*. The feedback mode matches a complaint against `symptoms`
first, then what the step writes and reads and where to look, then the title and the causes. A step
that shows a value someone else computed says so in `causes` and points at that step.
