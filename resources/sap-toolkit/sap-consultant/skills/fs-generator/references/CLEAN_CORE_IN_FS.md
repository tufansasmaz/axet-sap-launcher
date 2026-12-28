# Clean Core in an FS

Read this before writing the solution section, and whenever the FS names a standard SAP
object or calls one released.

- **Clean Core follows the brief's profile.** The brief's front matter carries
  `clean_core:` (`public`, `s4-strict`, `s4-balanced`, `s4-legacy`, `ecc`); what each
  permits is in the `clean-core` skill's `references/PROFILES.md` and is not restated
  here. No line → ask once in the question list and remind that the project lead sets it
  centrally; no answer → the strictest profile of the brief's platform, said in one
  sentence in the solution section. The profile's name (`s4-…`) is never written in the FS;
  write the sentence PROFILES.md gives for it. An `[Öneri]` never proposes what the profile forbids:
  no classic enhancement on `public`, no modification or implicit enhancement anywhere, on
  `s4-strict` a classic API only with its reason.
- **On `public`, read the `clean-core` skill's `references/PUBLIC_CLOUD.md` first** — the
  solution section starts from the standard scope item and proposals are tagged by route
  (key user / developer / side-by-side), as its "What this changes in an FS" says.
- **Standard objects.** Do NOT invent SAP standard objects (tables, tcodes, BAdIs, APIs,
  IDocs, CDS, …) the inputs do not contain; tag every suggestion of yours `[Öneri]`. A
  claim that a standard object is *released* or *Clean Core compliant*
  comes from the `clean-core` skill run with the brief's profile and release
  (`--profile`, `--s4core`/`--sp`, `--json`), only for objects returned `verified: true`,
  in the wording PROFILES.md gives for the `decision`; an object returned `forbidden` is
  not proposed; anything unverified is `[Açık Konu] release durumu doğrulanamadı` (no
  repository entry, or the kit's index missing) — never released.
- The checker answers for Public Cloud when given no target, and that answer does not
  hold for Private Cloud or on-premise. On `ecc` nothing is measured and the FS makes no
  release claim at all.
