---
name: fs-readiness
description: >
  Decides whether an SAP Functional Specification (FS) is ready to go straight to a
  developer (AI + ABAP developer in aXet.code) without a TS, and if not, lists the
  questions that must be answered before it can be coded. Works on one FS or a whole folder (150 FS is the intended scale) and
  writes one card per FS plus an assignment workbook. Use when the user says "FS hazır mı",
  "geliştirmeye hazır mı", "FS'leri değerlendir", "hangi FS'ler atanabilir",
  "TS yazmadan geliştirilebilir mi", "FS hazırlık", "cevaplar geldi", "fs-readiness", "is this FS ready
  for development", or hands over a folder of FSs to triage. Not a review that rewrites
  the document — for detailed findings on one FS use spec-reviewer.
---

# fs-readiness — is this FS ready for development?

> **NTT Studio uyarlaması — `SCRIPTS_DIR` önsözü yok.** `<SCRIPTS_DIR>` bu skill'in kendi
> `scripts/` klasörü demek.
>
> SAP'a bağlanmaz. Her değerlendirme ayrı bir `axet-code run` oturumu açar (FS başına yaklaşık
> 250 bin jeton): bir klasör vermeden önce danışmana FS sayısını ve maliyeti söyle, onay al.

## What it gives the user

**The principle (2026-11-20): the FS must become codable with the answers. A question that does
not block coding is not asked; every question that does is.** So an FS gives two lists:

- **Sorulacaklar** — blockers (the business must answer) and dependencies (another system / team
  must deliver). Only these go to a person as questions.
- **Geliştiricinin varsayımları** — everything else: the developer proceeds on the stated assumption.
  Listed for objection, never asked. One marked "teyit önerilir" (high impact, or a blocker the check
  lifted) is confirmed before test.

For every FS one of four decisions:

| Karar | Meaning | Next step |
|---|---|---|
| **İade** | at least one thing only the business can decide is missing or contradictory | back to the module consultant with the questions |
| **Bağımlılık bekliyor** | the FS is fine, but another system / team / FS still owes something (a service contract, another FS's function) | wait; no FS change needed |
| **Hazır, teyit önerilir** | buildable; an assumption is expensive if wrong, confirm it before test | assign |
| **Hazır** | buildable on the listed assumptions; how many there are does not matter | assign |

"Teknik lider baksın" is added when the independent runs disagreed — the decision is still the
majority, a person confirms it. The score (0-100, band düşük/orta/yüksek) only ranks; it never decides.

## How it decides (and why you must not decide it yourself)

The model never scores and never gives the verdict. Measured on a 15-FS pilot (2026-11-18): asking a
model "is this ready, out of 100" swung 25-58 on the same FS; closed questions decided by code did not.

1. **Read** — the FS becomes plain text (`.docx`, `.md`, `.txt`) through `scripts/doc_text.py`, the kit's one document reader: what the Word file embeds (HTML screen mock-ups, Excel field lists, a nested Word file) is read too and its quotes verify; a picture stays `[RESİM]`. An old `.doc` is converted by Word on this machine into a `.docx` copy in the output folder (opened read-only, the original is never touched); without Word it is listed as skipped.
2. **Parts** — a model names what the FS really builds (report + mail + log, ...), each with a verbatim quote. The WRICEF label is ignored: most FSs are labelled "Enhancement".
3. **Questions** — code builds the sheet: general questions + each part's questions from `references/CATALOG.md` + the places a script found where the FS stops short (a colon with nothing after it, an empty section, "netleşecek").
4. **Answers, up to 3 independent runs** — each a fresh session; the model answers VAR / EKSIK / BELIRSIZ / CELISKI / UYGULANMAZ with a quote, who can resolve it and, where nobody is asked, the assumption to proceed with. Code checks every quote is in the FS. One run is enough when it is far from any boundary; otherwise three (adaptive: about 40 % fewer runs, same decisions in the pilot).
5. **Decision** — code: majority per question, then the rules at the end of `CATALOG.md`. "Only the business can answer" (`IS_BIRIMI`) blocks on any question; an assumption never does, whatever their number.
6. **Blocker check** — each blocker goes to a separate skeptical "senior developer" prompt, three runs, on **another model family** than the answers; it may lift it (an assumption, already in the FS — with a quote code verifies — or another team's deliverable). In the pilot this turned 46 blockers into 6 real ones, and the final decision was the same whichever check run was used (15/15). In aXet the check picks GPT 6.1 when it is offered (measured: 9/10 runs agreeing, misses on the strict side), otherwise the next GPT, otherwise the answering model; Sonnet as its own check lifted a real blocker, so say so if the run prints Sonnet as the check model.

Every model session is closed off: in aXet it runs an agent (written into the work folder) that may run, edit, load and delegate nothing; with `--runner claude` it gets no tools, no MCP servers and no skills. The FS is customer text inside the prompt, so a sentence in it that reads like an instruction stays a sentence.

## Running it

Resolve the scripts directory first: an NTT install carries a preamble naming `SCRIPTS_DIR`; in a
Claude Code plugin install it is `${CLAUDE_PLUGIN_ROOT}/skills/fs-readiness/scripts`. Below, `<SCRIPTS>`.

```
py <SCRIPTS>/fsr.py run "<FS file or folder>" --out "<project root>/work/fs-readiness"
```

The run folder is intermediate (`work/`); what people read goes into the project's one docs layout
([`references/DOCS_LAYOUT.md`](references/DOCS_LAYOUT.md)) once the run is done:

```
py <SCRIPTS>/docs_layout.py place --type Readiness work/fs-readiness/FS_Hazirlik.md work/fs-readiness/FS_Hazirlik.xlsx work/fs-readiness/FS_Hazirlik.json
py <SCRIPTS>/docs_layout.py place --type Readiness work/fs-readiness/kartlar
```

The cards land beside the summary in `_Project/Readiness/`, one file per FS named after it. They are
NOT filed under `Card/`: since 2026-11-19 that folder holds the dev-memory card of a finished
development, a different thing, and the helper offers an FS card it finds there a move to
`_Project/Readiness/` (`propose-move`). When the FSs are already in the layout, point `run` at the
`FS/` folders, not at `docs/` (it would read the other documents as FSs).

- In aXet.code the default runner is `axet-code run`; in Claude Code pass `--runner claude`.
- Model: the user's default unless `--model` is given. Recommend Sonnet 5.5
  (`--model aws_anthropic/eu.anthropic.claude-sonnet-5-5` in aXet; the name `axet-code models` lists).
  `--judge-model` overrides the check model the script picks (it prints both at the start).
- A folder of 150: say first what it costs — 3-6 minutes per FS (`--workers 3` runs three in
  parallel) and, about 250 thousand tokens per FS (measured 2026-11-20 on 90 FS in aXet: 244 thousand). Measure it: every run ends
  with a usage line and `py <SCRIPTS>/fsr.py usage --out <dir>` prints it again (calls and tokens in
  total, per FS, by step and model, from `.fsr-work/usage.jsonl`). Offer `--limit 5` as a trial run
  before the full folder and quote its measured figure.
- The output folder must NOT be inside the customer's document folder or a git repository.
- Rerunning over the same folder costs nothing: results are cached per file content, catalog
  version and model. An edited FS is evaluated again; nothing else is.

Output in `--out`:

- `FS_Hazirlik.md` — the whole run in Markdown: per FS the decision, what is asked (with the FS
  sentence it rests on), the assumptions, what a project standard closed. **Read this file, not the
  workbook**: an `.xlsx` read through a tool has come back with its text cells empty.
- `FS_Hazirlik.xlsx` — the same for people: sheet `Ozet` (one row per FS), `Sorular` (what is asked),
  `Varsayımlar` (what is not), and `Standartlar` when a standards file applied.
- `kartlar/<FS>.md` — one card per FS; this is what goes back to the module consultant.
- `FS_Hazirlik.json` — the same for another tool (Trace Lens imports it to collect the answers):
  every FS and every item with a `key` (FS id + question id) that stays while the FS stays, and
  `ask` / `confirm` / `assume` per item, and `assumption` (the same sentence) on a VARSAYIM or PARAMETRE item. Not for reading; `py <SCRIPTS>/fsr.py export --out <dir> [--json <file>]` writes it alone. Place it with the
  other two (`place --type Readiness ... FS_Hazirlik.json`).

`py <SCRIPTS>/fsr.py report --out <dir>` rebuilds them from the cache (`--any-catalog` also takes
records made before the catalog last changed). `--hide-developer` (on `run` or `report`) leaves the
developer's own technical decisions (`GELISTIRICI` assumptions) out of the workbook, the cards and
the summary, which says how many; the decision and the score do not change. The `Modül` column is the input's
sub-folder, or in a flat folder the development ID's letters (MM014 → MM), else the FS's `Modül` field.

## Project standards

A project often answers one question for every FS ("all interfaces go through CPI as REST", "on
error: stop and show a message"). `py <SCRIPTS>/fsr.py standards --out <dir>` writes
`Proje_Standartlari.md`: every such question that has items, most frequent first, with an empty
**Proje kararı** cell (run again later: filled rows are kept). The project fills the cells it has a
rule for; `report` / `export` then take those items out of both lists, show them as "closed by
project standard" and recompute the decision from what is left. No model call: a standard is applied
when the reports are written, never to the cache. The file is read from `--standards <file>`, else
`--out`, else the project's `docs/_Project/Readiness/` (place it there with the other outputs);
one with no decision filled in is passed over. Only the catalog's `A` questions can be standardised; anything else is named in one line and ignored.
After a run with many assumptions on the same question, offer this instead of asking them one by one.

## The answers come back

One round, one FS at a time; nothing is answered twice and nothing else is evaluated again.

1. `py <SCRIPTS>/fsr.py answers --out <dir> [--fs <part of the file name>]` writes `cevaplar/<FS>.md`: what is
   asked, then the assumptions worth confirming, each with an empty **Cevap** cell. Send it, or fill it
   yourself from what the person says in the chat, a mail or a meeting note: their words and values,
   nothing added. What they did not answer stays empty. Show the filled rows once.
2. The FS is revised by the FS writer, not here: **`fs-generator`, "Revising from answers"** (in a
   project with its own FS form, that form's skill). It writes each answer where it belongs.
3. Run the same `fsr.py run` command again: only the revised FS is evaluated, the others come from the
   cache. Then `answers` again: `[ANSWERED, NOT CLOSED]` names an answer that did not settle its question.
   Answers whose question is gone move to **Kapananlar** in the sheet, which the FS writer does not read;
   `[CHECK]` names one that may only have been reworded: make sure it is in the FS.
   Say the old and the new decision in one line; do not ask a closed question again.

## When a call fails

The script handles it; do not rerun by hand inside the same run, and never retry the same thing
three times. What it does, and what the summary says (`Değerlendirilemedi` + the reason, never a verdict):

- **Output limit** — an answer cut short keeps the answers that closed and asks the rest again in
  halves, down to a few questions. Only if even that is cut does the FS fail (`limit`).
- **Network** (VPN down, proxy, connection reset, gateway 5xx, rate limit) — waits and retries three
  times (20 s, 60 s, 180 s), then stops that FS as `network`. This is never "the file could not be
  read": tell the user to run the same command again once the connection is back; everything
  evaluated so far comes from the cache.
- **Timeout** — tried once more. **Empty / prose / broken JSON** — a second session answers once.

The raw answer of every failure is kept in `<out>/.fsr-work/failed/` for the maintainer.
`py <SCRIPTS>/fsr.py questions <fs> REPORT NOTIFICATION` prints the question sheet without a model.

## What to tell the user afterwards

Lead with the counts per decision, then the İade list with each FS's questions in one line, then the
"teknik lider baksın" ones. Do not turn an assumption into a question to the user: it is asked only
if they object. Quote the card's sentences; do not soften or harden a decision, and do
not re-judge an FS yourself — if the user disagrees with one, that disagreement is the feedback
the catalog needs: note which question and why, and say so.

## Rules

- Never change a verdict by hand, and never present the score as the decision.
- An FS that did not read (`Okunamadı`) is reported as such — never guessed.
- Customer documents stay where they are: read only; the cache and cards hold quotes from them, so the
  output folder is as confidential as the FSs themselves.
- Questions are added or changed only in `references/CATALOG.md`; the prompts are
  `references/DETECT.md`, `EVAL.md`, `JUDGE.md`. Any change there invalidates the cache (a new
  catalog version), which is intended.
- A catalog question is never deleted and never inserted in the middle: its number is its line
  position and another tool stores answers under it. Retire it (`- X:`), add new ones at the end.
