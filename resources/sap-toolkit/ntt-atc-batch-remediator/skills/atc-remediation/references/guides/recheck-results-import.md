---
step_id: recheck-results-import
phase: verify
order: 4
kind: consultant
title: Drop the recheck XML/ZIP and let the verifier compute the delta
prerequisites:
  - recheck-run
next:
  - human-review-triage
sap_notes:
  - 2754597
estimated_time: "1 min"
---

# Recheck results import

## TCODE

(none — purely a file-drop step)

## What to do

1. Take the ATC export (ZIP or XML) of the recheck, see `recheck-run`. The file the `ZATC_RECHECK_<batch-id>` report writes is not an ATC export; the verifier refuses it and says so.
2. Rename it so the filename contains the batch id, e.g. `PRD_after_b-0007.xml`.
3. Drop it at:

   ```
   ./remediation/inputs/recheck-results/
   ```

4. Run `/atc-batch-remediator:verify b-0007`. The verifier:
   - re-ingests the original findings ZIP (the "before" snapshot),
   - ingests this recheck file (the "after" snapshot),
   - keeps only the findings of the batch's own objects, in both files (it reads the object list from `output/patches/<slug>__b-0007.zip`; without that ZIP it compares everything and says so),
   - counts what is left per object and check,
   - appends a `## Verification — batch b-0007` section to `./remediation/output/remediation-report.md`.

## Why

Line numbers move: a fix that adds or removes a line shifts every finding below it. So the verifier counts per object and check and does not look at the line; a moved finding is one that remains. A fix that clears one finding and causes another of the same check in the same object shows as one remaining: read the residual findings in ATC before closing the batch.

## Expected output

- A new section in `remediation-report.md` showing what was compared, the resolved / remaining / new counts and the change per check.
- A new row in `PROGRESS.md` recorded by the PostToolUse hook ("consultant added recheck").

## Pitfalls

- If the filename does NOT contain the batch id, the verifier cannot match it and exits with a clear error. Rename and re-run.
- If you forgot to apply SAP Note 2754597, ATC may have produced a result for the OLD variant — the verifier will count this as "no improvement". Inspect the variant version in the recheck XML before assuming the patch failed.

## Lessons-learned trigger

If the verifier returns 0 delta but you know the patch was activated, capture a lesson with `category: recheck-no-delta`, `pr_candidate: true`, `what_happened` describing the activation evidence, `proposed_change` suggesting a verifier diagnostic.
