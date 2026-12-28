---
name: office-excel-read
description: >
  Read, inspect and profile an Excel file (.xlsx, .xls, .xlsm, .csv), or compare
  two of them into a delta report (added, removed, changed rows). Use when the
  user says "read this Excel", "what's in this spreadsheet", "analyze this file",
  "load Excel", "inspect xlsx", "show me the columns", "what sheets does this
  have", or uploads/points to a spreadsheet file -- and when they ask to "compare
  Excel files", "what changed between these spreadsheets", "diff two files",
  "before and after", "migration delta", "find differences", or "reconcile two
  extracts".
allowed-tools: Bash(python:*), Bash(pip:*), Read, Write
---

# Excel Read Skill

Two jobs on spreadsheets that already exist, neither of which changes them:

| Mode | Script | What you get |
|---|---|---|
| **Read** (one file) | `scripts/read_excel.py` | sheet names, columns, data types, null counts, sample rows, basic statistics |
| **Compare** (two files) | `scripts/compare_excel.py` | a delta workbook: summary, added, removed, changed rows |

Always read first before any transform or report. Until 2026-11-19 compare was a
skill of its own (`office-excel-compare`); it is the same script, here.

---

## CRITICAL RULES

1. **Always check the file exists** before calling the script. If the path
   is ambiguous, ask the user to confirm the exact path.
2. **Never print raw binary** — always use the script; do not `cat` an xlsx.
3. **Polars is faster for large files** (>100k rows). Offer it when the user
   mentions performance or large data volumes.
4. **Multiple sheets** — if the file has multiple sheets, list all of them
   and ask the user which to load if they haven't specified.
5. **Compare needs a key column.** `--key` is required and names ONE column; there
   is no positional fallback, and a key missing from either file stops the script.
   Always ask which column uniquely identifies a row (order number, material
   number, cost centre).
6. **Compare: same columns** for a full diff. If the columns differ, the script
   lists the added and removed columns in the summary and compares values on the
   common columns only.
7. **The delta holds real data values.** If it is customer data, confirm the user
   is comfortable with the output file sitting in the project folder
   (`--summary-only` prints the counts and writes no file).
8. **SAP numbers stay as they are written.** A column with leading zeros
   (`0000012345`) stays text, and the text `NA` (Namibia) is not a blank. A `NOTE:`
   line on stderr names such a column. The transform and report scripts do the same.

---

## Read — one file

### Step 1 — Run read_excel.py

Run each command on one line (aXet refuses a multi-line command). `<SCRIPTS_DIR>` is this skill's
`scripts/` folder; an installed copy names it in the block at the top. On macOS or Linux write
`python3` for `py`. The kit installs the libraries: create no venv in the project.
If an import fails: `py -m pip install -r ${CLAUDE_PLUGIN_ROOT}/requirements.txt`.

```bash
py <SCRIPTS_DIR>/read_excel.py "<file_path>" [--sheet "<sheet_name_or_index>"] [--rows <n>] [--engine pandas|polars] [--output summary|json|csv]
```

Default: first sheet, 5 sample rows, pandas engine, summary output.

### Step 2 — Interpret and report

Read the stdout and summarise for the user:
- How many rows and columns
- Which columns have nulls and how many
- Any obvious data quality issues (mixed types, unexpected nulls, duplicate rows)
- What the data appears to represent

### Step 3 — Suggest next steps

Based on the profile, suggest:
- `office-excel-transform` if data needs cleaning or reshaping
- `office-excel-report` if a formatted output is needed (or the embedded pictures
  are wanted as files)
- the **Compare** mode below if the user wants to diff against another file

---

## Compare — two files

Diffs two Excel or CSV files row by row on a key column and writes the delta in
the NTT house look (`lib/xlsx_theme.py`): a summary sheet, then one sheet each
for added, removed and changed rows — changed rows show only the columns that
changed, old and new side by side. Every sheet is a filterable Excel table with
the header block and an A4 print setup. Turkish by default (`--lang en` for
English). Useful for SAP migration validation, data reconciliation and change
tracking.

### Step 1 — Confirm the key column

Ask: "Which column uniquely identifies each row in both files?"

### Step 2 — Run compare_excel.py

```bash
py <SCRIPTS_DIR>/compare_excel.py --file1 "<before.xlsx>" --file2 "<after.xlsx>" --key "<KeyColumn>" [--sheet1 "<Sheet1>"] [--sheet2 "<Sheet1>"] --output "<delta_report.xlsx>" [--title "Geliştirme Listesi — v1 / v2"] [--customer "..."] [--project "..."] [--lang tr|en] [--summary-only]
```

`--summary-only` prints counts only and writes no delta workbook (useful when
data is sensitive and you only need the delta count).

### Step 3 — Report findings

Summarise for the user:
- Total rows in file 1 vs file 2
- Added rows (in file 2, not in file 1)
- Removed rows (in file 1, not in file 2)
- Changed rows (same key, different values) — list which columns changed
- Unchanged rows
- Any key column duplicates found (signals a data quality issue)

### Step 4 — Suggest next steps

- Many changes: `office-excel-transform` to filter and focus on one change type
- Unexpected removals: check whether the key column is the right one
- Schema diff: confirm both files represent the same extract (read both first)

---

## Common Pitfalls

| Pitfall | Why it happens | Fix |
|---|---|---|
| `BadZipFile` error | File is `.xls` (old format), not `.xlsx` | Keep the `.xls` extension (read uses xlrd for it on its own); if xlrd is missing, `py -m pip install xlrd` |
| Mixed dtype in column | Column has numbers and text | Script reports this — suggest cleaning with `office-excel-transform` |
| Large file hangs | Pandas loads full file into memory | Switch to `--engine polars` |
| Date columns read as float | Excel stores dates as serial numbers | Check for columns ending in `_date`, `_dt` — script flags them |
| SAP BEx export: 100+ "Unnamed" columns, all nulls | BEx writes sparse multi-section pivot grids; pandas guesses headers from row 0 which is a BEx filter row | Read with `pd.read_excel(..., header=None)`, then scan rows to find the real header row and section anchors |
| SAP BEx: `BExRepositorySheet` or hidden first sheet | BEx always prepends a hidden repository sheet | Skip it; the real data starts on the second sheet |
| `openpyxl` not installed | `pip install pandas` does not pull openpyxl automatically | `py -m pip install openpyxl` |
| Compare: all rows show as changed | Key column has trailing spaces or case differences | Add `--normalize-keys` to strip and lowercase keys before compare |
| Compare: duplicate key warning | Key column is not unique in one or both files | Repeated keys are left out of the value comparison and counted as "not compared"; everything else is compared — ask the user for another key column (`--key` takes one column; a composite key has to be built as a column first, e.g. with `office-excel-transform`) |
| Compare: a key is a number in one file, text in the other | One extract lost the leading zeros or has a letter in the column | Nothing to do: `1000`, `1000.0` and `"1000"` match, and `0000012345` matches `12345` when the other file holds plain numbers |
| Compare: columns added/removed | Files have different column sets | Summary lists them; values are compared on the common columns only — read both files first |
| Compare: large file is slow | Pandas merge on large frames | Add `--engine polars` for files >100k rows |

## SAP BEx Export Pattern

SAP BEx workbooks export multi-section pivot grids where:
- Row 0 is a filter/parameter row (mostly empty)
- Multiple data sections sit side-by-side (Actual, Budget, Delta…) separated
  by blank columns, each starting with the same time-period header row
- Column positions must be determined by scanning, not assumed

```python
import pandas as pd

df = pd.read_excel("report.xlsx", sheet_name="Region Performance", header=None)

# Discover section boundaries from the header row (usually row 2)
hdr_row = df.iloc[2]
for col_idx, val in enumerate(hdr_row):
    if str(val).strip() == "YTD":
        print(f"YTD column at index {col_idx}")

# Extract data starting at known row
data_rows = df.iloc[4:]   # adjust to the first data row
regions   = data_rows[2]  # region names in column C (index 2)
ytd_act   = data_rows[19] # YTD Actual (section 1, YTD col)
ytd_bud   = data_rows[39] # YTD Budget (section 2, YTD col)
```
