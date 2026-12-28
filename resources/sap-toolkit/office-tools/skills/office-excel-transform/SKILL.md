---
name: office-excel-transform
description: >
  Transform, clean, and reshape Excel or CSV data. Use when the user asks to
  filter rows, sort, rename columns, remove duplicates, fill blanks, group by,
  aggregate, pivot, unpivot, or clean messy spreadsheet data.
  Triggers: filter Excel, clean data, pivot table, group by, aggregate, dedupe,
  rename columns, fill empty cells, drop columns.
allowed-tools: Bash(python:*), Bash(pip:*), Read, Write
---

# Excel Transform Skill

Applies data operations to an Excel or CSV file using Pandas and writes the
result to a new file. Chains multiple operations in one call.

---

## CRITICAL RULES

1. **Always write to a new file** — the script refuses to write over its input,
   always, and over any other existing file without `--force`. Default output is
   `<input>_transformed.xlsx`, so a second run needs `--force` or another name:
   ask before overwriting a file the user may have worked in.
2. **The preview is not a confirmation** — the script prints the row/column
   counts and the first 5 rows of output and saves in the same run (`--no-preview`
   drops the rows). It never asks; if the user wants to agree before a file
   exists, ask before running.
3. **Column names are case-sensitive** — confirm exact column names from
   `office-excel-read` output before referencing them.

4. **Leading zeros stay.** A column such as `0000012345` is kept as text (a `NOTE:`
   names it). A bare number in a filter still compares as a number (`KUNNR > 100`),
   a quoted one as text (`KUNNR == '0000012345'`).

---

## Available Operations

| Operation | Flag | Example |
|---|---|---|
| Filter rows | `--filter "col op value"` | `--filter "Revenue > 10000"` |
| Rename columns | `--rename "Old=New,A=B"` | |
| Drop columns | `--drop "col1,col2"` | |
| Remove duplicates | `--dedupe [--dedupe-cols "col1,col2"]` | dedupe on all cols if `--dedupe-cols` is omitted |
| Fill nulls | `--fillna "col=value,col2=0"` | |
| Group + aggregate | `--groupby "col" --agg "sum_col=sum(Revenue)"` | |
| Pivot table | `--pivot-index "col" --pivot-cols "col2" --pivot-values "val"` | |
| Unpivot (melt) | `--melt-id "col1,col2" --melt-value-name "Value"` | |
| Add column | `--add-col "NewCol=ColA * ColB"` | supports simple expressions |
| Sort | `--sort "col1 asc,col2 desc"` | `--sort "Date desc,Name asc"` |
| Keep columns | `--keep "col1,col2,col3"` | |

Operations are applied in the order listed above, whatever order the flags are
given in: sort and keep run last, so they can name a column that rename, group,
pivot or add-col created. Chain multiple in one call. There is no merge or join
of sheets; one call reads one sheet.

---

## Steps

### Step 1 — Read the file first

Always run `office-excel-read` first to confirm column names and data types.

### Step 2 — Run transform_excel.py

Run each command on one line (aXet refuses a multi-line command). `<SCRIPTS_DIR>` is this skill's
`scripts/` folder; an installed copy names it in the block at the top. On macOS or Linux write
`python3` for `py`. The kit installs the libraries: create no venv in the project.
If an import fails: `py -m pip install -r ${CLAUDE_PLUGIN_ROOT}/requirements.txt`.

```bash
py <SCRIPTS_DIR>/transform_excel.py --input "<file.xlsx>" [--sheet "<sheet>"] --output "<output.xlsx>" [--filter "Status == 'Active'"] [--sort "Date desc"] [--dedupe] [--groupby "Region" --agg "Total=sum(Revenue),Count=count(Revenue)"] [--keep "Region,Total,Count"] [--force]
```

### Step 3 — Validate and report

After transform, run `office-excel-read` on the output and report:
- Row count before → after
- Columns before → after
- Any nulls introduced

---

## Common Pitfalls

| Pitfall | Why it happens | Fix |
|---|---|---|
| Filter changes nothing | Column name typo or wrong case: the expression does not parse, the script prints `WARNING: could not parse filter` and goes on unfiltered | Re-check with `office-excel-read` |
| Groupby loses columns | Aggregation only keeps groupby + agg cols | Use `--keep` after groupby to restore columns if needed |
| A blank group in the result | Rows without a value in a group or pivot key are kept, so the totals add up; a `NOTE:` counts them | Filter them out first if they are not wanted |
| Pivot fails with duplicate index | Multiple values for same index/column pair | Add `--pivot-aggfunc mean` or `sum` |
| Date filter fails | Date column is string type | Add `--parse-dates "DateCol"` |
