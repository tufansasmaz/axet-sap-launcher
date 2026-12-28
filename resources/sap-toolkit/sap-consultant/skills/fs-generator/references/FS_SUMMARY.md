# One-page FS summary (STEP 6 in full)

Read this only when the user said yes to the one-page summary offered in the STEP 5
delivery question.

An FS is up to 4–14 pages by scope and the people who must *approve* it often will not read it.
The offer, asked inside the STEP 5 delivery question rather than as another round:

> Bir de **1 sayfalık özet** ister misin? Tam FS'i okumayacak kişiler için:
> ne isteniyor, kapsam, karar bekleyen maddeler ve nereye bakılacağı.
> (`<FS-NO>-Ozet.md`)

Only if the user says yes:

1. Build it from `references/FS_OZET_TEMPLATE.md`. It is **not a shortened FS** —
   it answers "what is this, what is wanted from me, where do I look", and a
   section-by-section miniature of the FS fails that job. The template explains
   the shape; follow it, including the per-section budgets.
2. **Every** `[Açık Konu]`, `[Varsayım]`, `[Bağımlılık]`, `[Netleştirilmesi
   Gereken Nokta]` and `[Öneri]` in the FS — the same set as section 11 — appears in
   the summary's decision list (an `[Öneri]` waits for someone's yes like the others). That list is
   why the document exists; nothing may be dropped to save space. Cut prose first. The
   8-item cap stays: when `[Öneri]` items push the list over 8, group them into one line
   "N öneri — Böl. 11" rather than dropping any.
3. Save next to the FS as `<FS-NO>-<short-name>-Ozet.md`.
4. **Measure it — the length rule is not advisory:**

```bash
py <ts-generator SCRIPTS>/summary_check.py <ozet.md> --kind fs
```

   FAIL means cut and re-run, never ship past it. The budget is calibrated against
   real renders (48 counted lines = one page), and the most common overrun is a
   table cell long enough to wrap — one 44-character cell in a four-column table
   was measured costing three lines. Decisions are therefore a numbered list, not
   a table.

5. Render it the same way as the FS if the user wants PDF/Word.
