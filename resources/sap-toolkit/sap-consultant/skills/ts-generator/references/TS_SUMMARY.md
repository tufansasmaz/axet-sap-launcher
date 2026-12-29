# The two-page technical summary

Read before writing the summary (only after the user said yes to the STEP 7 offer).
Moved out of SKILL.md on 2026-11-20, text unchanged.

## STEP 8: the two-page technical summary (from SKILL.md)

### STEP 8: The two-page technical summary (the offer is mandatory, the document is the user's choice)

The briefing above lives in chat and dies with the session. Even a TS within its budget
is five to eighteen pages, and the lead assigning the work, the ABAP developer picking it
up and the reviewer all need the same few answers. **The offer is item 5 of the STEP 7 briefing and is made on
every TS**; ask, do not assume.

Only if the user says yes:

1. Build it from `references/TS_OZET_TEMPLATE.md`. It is **not a shortened TS** — a
   miniature of the five parts fails the job. Follow the template's shape and budgets.
2. The decision list is the same list as the briefing's "SENİN KARARIN GEREKEN N
   NOKTA" — every Assumption, open item, Clean Core exception and `teyit gerekli`
   naming note. There, spoken; here, permanent. Nothing may be dropped to save space;
   cut prose first.
3. Object names carry the `<ZPKG>` placeholder, exactly as in the TS (§1.2). A summary
   never invents a concrete package name the TS deliberately left open.
4. Save as `<output_dir>/<WRICEF_ID>-TS-Ozet.md`.
5. **Measure it — the length rule is not advisory:**

```bash
py <SCRIPTS>/summary_check.py <ozet.md> --kind ts
```

   FAIL means cut and re-run. The budget is calibrated against real renders; the
   usual overrun is a wrapping table cell, which is why decisions are a numbered
   list. If the object table exceeds 18 rows, keep the ones carrying logic and close
   with `+ N destekleyici nesne (tam liste: §2.1)` — a developer needs the
   shape of the build, not a second copy of 2.1.
6. Render it the same way as the TS if the user wants PDF/Word.
