# Why the run rules are shaped this way

Background for maintainers and for an agent that wants to know why a rule in SKILL.md exists.
Nothing here is needed on a normal run; every rule it explains is stated in SKILL.md.

## The 2026-09-04 nine-chapter MM run

One session, measured end to end. Each line became a rule:

- **Broad greps.** A wide alternation (`Purchase Requisition|Quotation|Source List|...`) hits the
  100-match cap on a megabyte-scale TSV and returns ~22 KB, loading the file into context by the
  back door. Three such greps cost 66 KB. → one concept or one Scope Item ID per `Grep`.
- **Per-chapter lookups.** 238 seconds across 27 greps, 160 KB of matches in context (re-sent on
  every later turn, so the real bill was larger than four minutes), the same scope items searched
  two and three times because each chapter started its own hunt. → all lookups once, for the
  whole document, as soon as the chapter list exists.
- **One growing file.** Finding its end cost nine PowerShell line-counts, fourteen tail `view`s and
  one 107-second `edit` that missed its `old_string` — 292 seconds, a fifth of the run. → one
  file per chapter under `<stem>_parts/`, joined by `merge_parts.py`. A run interrupted halfway
  resumes from the parts that exist.
- **Silence.** Nine chapters at ~90 seconds each (~11 KB a chapter) is about twenty minutes in
  which the folder holds only part files; the consultant reported the skill as hung. The
  checkpoint used to fire only at 10+ chapters, so a nine-chapter document ran forty minutes
  without a word. → announce chapter count, duration and "no Word file until the end" before
  drafting; checkpoint every 2-3 chapters, no threshold.
- **Re-reading references.** Re-reading SKILL.md, the template and `_meta.json` mid-run cost
  39 KB and bought nothing. → read each once; the part-file listing is the document's structure.
- **Restarting.** After two chapters the agent disliked the heading levels and began again under a
  second filename: eleven minutes and 37 KB discarded, every grep re-run, the abandoned file left
  in the folder looking like a deliverable — and the restart produced a different wrong shape.
  → rule 0 settles name and heading levels before chapter 1; repair in place, never restart.
- **Placeholders.** The document carried "Belirtilmemiştir" forty-five times and "Yok" through most
  of its 5.2 blocks. → a field the sources cannot fill is omitted.
- **Repeated fields.** 3.2's step blocks and 3.3's app table carried the same role, app, app ID and
  Scope Item ID per step; 5.2 repeated 5.1's type, requirement and priority — together a quarter
  of the document. → the template says which half owns each field.
- **The over-correction.** The first run under the "do not repeat" rule dropped half the Fit-Gap
  sections, reading it together with "omit what you cannot fill". → the ban is on repeated
  fields, never on sections, tables or rows.
- `todos` costs ~17 seconds a call → update it every 2-3 chapters.

## Restarts (2026-09-25)

aXet.code lost the conversation after LLM errors (a 429, a dropped connection) three times in one
Fast Scan run and asked twenty minutes of answers again each time. → `work/.state/bbp-creator.json`.

## Title printed twice (2026-09-28)

The sample BBP showed its title as a title block and again as Heading 1. → pass `--title` with the
same text as the `#` line; `office-docx` replaces that line.

## Language (2026-10-01, 2026-11-05)

Before 2026-10-01 the template's English section titles (`PURPOSE`, `ANALYSIS`, `Current
Situation`) and its Turkish meta block, columns and closing sections stayed as they were whatever
the language: an English document with `Kapsam Dışı Bağımlılıklar`, a Turkish one with `PURPOSE`.
On 2026-11-05 an English BBP still came out with 23 Turkish sub-headings (`2.1.1 Süreç Genel
Bakışı`, `4.1 Hedef Süreç Genel Bakışı`, …) and ten tables with Turkish column heads, every one
of them in the table. → render with `--lang` and act on the `[doc-language]` line.

## Bold numbered items

A numbered item written as a bold paragraph shows neither in Word's navigation pane nor in the
contents list, and looks heavier than the real heading above it. → always a heading.
