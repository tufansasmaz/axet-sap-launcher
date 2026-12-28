# Analysis recipes

Read before a table profile, an as-is process analysis, an impact analysis, an inventory of
Z developments or a "where do we put this logic / which BAdI" question. Moved out of SKILL.md on 2026-11-20, text unchanged.

## Analysis recipes (from SKILL.md, Analyst workflow)

**Analysis recipes** (the module consultant's real questions):

1. **"Tabloyu profille"** — `adt_get_source` on the table (structure, keys) →
   `adt_sql` for a small sample (`SELECT ... UP TO 20 ROWS`) and counts → report
   fields, value distributions of interest, and where the table is written from
   (`adt_where_used` on the table).
2. **"Bu süreç as-is nasıl çalışıyor?"** (FS hazırlığı) — entry point'i bul
   (`adt_search` on the tcode/program) → `adt_get_source` ana programı oku →
   çağrı zincirini `adt_where_used` / `adt_code_search` ile genişlet → veri
   iddialarını `adt_sql` ile doğrula → findings feed `fs-generator`'s As-Is
   section, each statement traceable to an object you actually read.
3. **"Bu alanı/nesneyi değiştirirsek ne etkilenir?"** — `adt_where_used` from the
   object → for field-level impact add `adt_code_search` on the field name →
   present as an impact list (object, type, usage kind).
4. **"Mevcut Z geliştirmelerinin envanteri"** — `adt_list_package` on the brief's
   package(s) → classify by type → `adt_revisions` for freshness where it matters.
5. **"Bu kontrolü/bu mantığı nereye yazarız?"**, "hangi BAdI?", "MIGO kaydında..." — for an FS's
   or a TS's extension point. Not from memory: a remembered BAdI may not exist here, may be
   SAP-internal, or may never be called by this transaction.
   1. `adt_find_enhancement(target="<tcode or program>", words="<English: check, post>")`.
   2. Read the first three to five: `matching_methods` with their texts say WHEN each is called.
      "Before saving" and "on every Enter" are different answers. `why` says how sure the place
      is: *called in* is SAP's own cross-reference, *same package* is only a neighbour.
   3. `customer_implementations` not empty → the project already sits there; adding to it beats a
      second implementation. `occupied: true` → a single-use BAdI that is taken.
   4. Clean Core: `clean_core_checker.py <BAdI> --profile <the project's>` (skill `clean-core`) on
      the ones left. No entry is "not verified", never "allowed".
   5. Answer with ONE recommendation (BAdI, method, why this moment) and the runner-up with the
      reason it lost. Implementing one is `sap-badi-impl-gen`; it says which kinds need SE19.
   6. Nothing fits → `not_searched` names what is left: `adt_code_search` for `ENHANCEMENT-POINT`
      or `PERFORM userexit` in the main program (`user_exit_includes`: a modification of SAP's
      include, which only an `s4-legacy` / `ecc` project accepts), a RAP behaviour extension for a
      Fiori app. Only then say there is no extension point.
