# CDS views in place of a direct table read

One table, read by `abap-code-review` (ABAP_DEV_GUIDELINES.md §4.1), `ts-generator` and
`atc-solver` when ATC reports a direct read of one of these tables. Each row was read on a
non-production S/4HANA system on 2026-12-12 (the view's source and its access control);
the checker's answer for the project's own release still wins over this page.

| Table | View | Contract | Access control | Same rows as the table? | What to watch |
|---|---|---|---|---|---|
| `AUSP` | `I_ClfnObjectCharcValueBasic` | `#SAP_INTERNAL_API` (not released) | `#NOT_ALLOWED` -- no DCL, never filtered | yes, `SELECT FROM ausp`, no WHERE | field names change (`ClfnObjectID`, `CharcInternalID`, ...); level C on a profile that counts it |
| `INOB` | `I_ClfnInternalIdObjectMapping` | `#SAP_INTERNAL_API` (not released) | `#NOT_ALLOWED` -- no DCL | yes, `SELECT FROM inob`, no WHERE | `ClfnObjectInternalID` is `CUOBJ` |
| `TCURC` | `I_Currency` | released (checker: level A, SAP-named successor of TCURC) | `#NOT_REQUIRED` | one row per currency; joins `TCURX` for decimals | -- |
| `TCURT` | `I_CurrencyText` | released (checker: level A, SAP-named successor of TCURT) | `#NOT_REQUIRED` | yes | language is a key field: filter it |
| `JEST` | `I_StatusObjectStatusBasic` | not in SAP's release lists | **`#PRIVILEGED_ONLY`**: its DCL grants `where false` | only with `WITH PRIVILEGED ACCESS` -- a plain `SELECT` returns **no rows** and raises no error | inactive rows are kept (`StatusIsInactive`): filter `= @abap_false` as the old `inact = space` did. `WITH PRIVILEGED ACCESS` bypasses authorization on purpose: the TS or review states why, and an auditor will ask |

**Rules that go with the table**

- Switch only where the result is the same. A view that filters, joins or renames is
  checked against the old read on the development's data before the change is called done
  (`atc-solver`'s FIX_PATTERNS.md §25, same-data proof).
- **Never switch to a view whose access control is `#CHECK` (it has a DCL that filters)
  without the user's decision.** The old table read saw every row; the view sees what the
  running user is authorised for, so the same program returns fewer rows for some users
  and nothing says so. Ask, and write the answer into the TS.
- `#PRIVILEGED_ONLY` is the same trap in its strongest form (no rows at all). The row
  above is the only one in this table that needs `WITH PRIVILEGED ACCESS`.
- An internal (`#SAP_INTERNAL_API`) view removes the table-read finding; it does not make
  the code Clean Core. On `public` and `s4-strict` it is still not allowed (PROFILES.md).
