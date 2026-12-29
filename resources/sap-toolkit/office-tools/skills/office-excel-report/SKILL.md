---
name: office-excel-report
description: >
  Write Excel: save CSV/JSON data as an .xlsx, generate a formatted,
  presentation-ready Excel report (house header block, filterable table,
  number formats, optional chart, A4 print setup), or pull the embedded pictures
  out of a workbook as image files. Use when the user asks to "save as Excel",
  "export to Excel", "write to xlsx", "convert CSV to Excel", "create a report",
  "format Excel", "make a professional Excel", "add a chart", "generate Excel
  report", "styled spreadsheet" -- or "extract images from Excel", "get the
  pictures out of this spreadsheet", "save the embedded images".
allowed-tools: Bash(python:*), Bash(pip:*), Read, Write
---

# Excel Report Skill

Everything that WRITES a file out of spreadsheet data, in three modes:

| Mode | Script | Use it when |
|---|---|---|
| **Report** | `scripts/report_excel.py` | the reader will open it: house look, header block, chart, print setup |
| **Write** | `scripts/write_excel.py` | the data just has to become an `.xlsx` (CSV/JSON → workbook), plain styled header |
| **Images** | `scripts/extract_images.py` | the pictures embedded in a workbook are wanted as files |

Until 2026-11-19 Write and Images were skills of their own
(`office-excel-write`, `office-excel-images`); the scripts are the same, here.
When in doubt between Report and Write, take **Report**: it is the look every
other NTT document has.

---

## CRITICAL RULES

1. **Never overwrite without confirming** — if the output file already exists,
   ask the user before overwriting.
2. **Run `office-excel-transform` first** if the data needs cleaning — these
   scripts write data as-is; they do not clean or reshape.
3. **Charts require numeric data** — confirm column types with `office-excel-read`
   before requesting a chart. String columns cannot be chart series.
4. **Large files** — OpenPyXL loads the entire file; warn the user if the
   input exceeds ~50k rows (suggest summary/pivot first).
5. **Multi-sheet / management reports** — `report_excel.py` handles one flat
   table per run. For several sheets, KPI rows and per-sheet charts, write a
   **short script on the house theme** (see "Multi-Sheet Management Reports").
6. **Sheet name max 31 chars** — Excel silently truncates; warn the user.
7. **Images: only inserted pictures are embedded** — charts, sparklines,
   conditional formatting and cell colours are not images in the file and cannot
   be extracted (only `xl/media/` comes out). Legacy `.xls` is not supported:
   ask the user to re-save as `.xlsx`. Extracted images may hold product photos,
   signatures or ID scans — say so before extracting a customer workbook.

---

## Report — the house look

**The look is the house look, not an option.** Since 2026-09-29 every report
is built on `lib/xlsx_theme.py`, the workbook theme Fast Scan uses: the NTT mark
and a header block (title, customer, project, date, one line on how to read it),
a real Excel table (filter and sort on every column), house-blue header, zebra,
frozen header, A4 landscape fitted to one page wide with the title and page
numbers in the footer. Column names are shown without underscores
(`Devam_Eden` → `Devam Eden`), a share column (`…Oran…`, `rate`, `pct` with
values 0–1) as a percentage, whole numbers with thousands separators. The old
colour flags are accepted and ignored.

| Option | Flag | Default |
|---|---|---|
| Report title | `--title "Haftalık Durum"` | none |
| Header block | `--customer`, `--project`, `--version` | none (date is today) |
| One line under the title | `--legend "..."` | how to filter/sort |
| Language of the words it writes | `--lang tr\|en` | tr |
| Number format per column | `--number-format "Revenue=#,##0.00,Pct=0.00%"` | automatic (see above) |
| Conditional format | `--cond-format "Revenue<0=red"` (red/green/yellow/orange = soft fills) | none |
| Chart type | `--chart bar\|line\|pie` | none |
| Chart columns | `--chart-cols "Month,Revenue,Cost"` | none |
| Chart title | `--chart-title "..."` | the series names — never "Chart" |
| Sheet name | `--sheet "Rapor"` | Rapor |
| Read from specific sheet | `--input-sheet "Data"` | first sheet |

The chart takes the house blues (never red/green for "in progress"/"not
started"), sits under the table as wide as the table, and is inside the print
area — the page prints as one piece.

### Step 1 — Prepare source data

Data should already be clean and shaped. Run `office-excel-read` then
`office-excel-transform` if needed.

### Step 2 — Run report_excel.py

Run each command on one line (aXet refuses a multi-line command). `<SCRIPTS_DIR>` is this skill's
`scripts/` folder; an installed copy names it in the block at the top. On macOS or Linux write
`python3` for `py`. The kit installs the libraries: create no venv in the project.
If an import fails: `py -m pip install -r ${CLAUDE_PLUGIN_ROOT}/requirements.txt`.

```bash
py <SCRIPTS_DIR>/report_excel.py --input "<data.csv|json|xlsx>" --output "<report.xlsx>" --title "Monthly Revenue Report" --customer "Örnek A.Ş." --project "S/4HANA Dönüşüm" [--number-format "Revenue=#,##0.00"] [--chart bar --chart-cols "Month,Revenue" --chart-title "Aylık gelir"]
```

### Step 3 — Report to user

Confirm the output file path and size, and what the reader will find (the
table, the chart, which columns were formatted as percentages).

### Step 4 — Offer a slide deck

After confirming the report, always ask:
> "Would you like a PDF/PPTX presentation from this data as well? I can use
> `office-pptx` (its data-deck mode) to generate a deck in under 30 seconds."

---

## Write — data to .xlsx

Writes structured data (CSV, TSV or a JSON array of objects) to an `.xlsx` with
auto column widths and a styled header row.

```bash
py <SCRIPTS_DIR>/write_excel.py --input "<input_file>" --output "<output.xlsx>" [--sheet "<Sheet1>"] [--title "<Report Title>"] [--no-header-style]
```

`--stdin` instead of `--input` takes the data from a pipe:
`echo '[{"col": 1}]' | py <SCRIPTS_DIR>/write_excel.py --stdin --output out.xlsx`.
Run `office-excel-read` on any input xlsx before writing back to it. After exit 0,
confirm the file exists and report its size and full path.

---

## Images — pictures out of a workbook

Pulls every embedded picture out of an `.xlsx` / `.xlsm` and writes each one as a
standalone file (`.png`, `.jpg`, …), named by the sheet and cell it is anchored to
(e.g. `Sheet1_B2_1.png`). Useful for product photos or logos suppliers embed in
price lists, screenshots pasted into an Excel test log, or moving image assets
out of a spreadsheet. `openpyxl` is the only dependency.

```bash
py <SCRIPTS_DIR>/extract_images.py "<file.xlsx>" [--out "<output_folder>"] [--output summary|json]
```

Default folder is `<file-stem>_images` next to the workbook; `--output json` gives
a manifest another step can read (e.g. `office-manual` or `office-pptx`).
Tell the user how many images were extracted and where, the sheet/cell of each,
and whether any were **rescued from `xl/media/`** without a cell anchor (header /
footer images, grouped shapes — named `unplaced_*`). Zero images: the workbook
only has charts or formatting.

| Pass | Tool | Purpose |
|---|---|---|
| 1 | openpyxl worksheet `_images` | Locates each picture by **sheet + anchor cell** → friendly names |
| 2 | direct zip scan of `xl/media/` | Rescues images openpyxl misses (header/footer, grouped shapes), de-duplicated by content hash |

---

## Multi-Sheet Management Reports

When the request involves **multiple sheets or sections, KPI rows and per-sheet
charts** (e.g. a top-management consolidated report), write a short script — but
build it on the house workbook theme, **never on a palette of your own**.
`plugins/office-tools/lib/xlsx_theme.py` is what `report_excel.py`, the Excel
delta, Fast Scan and library-match use; a hand-rolled "NTT palette" is how a
report came out in `003087` navy and Calibri beside documents in `0072BC` and
Segoe UI (that palette stood in this section until 2026-09-29).

```python
import sys
sys.path.insert(0, "${CLAUDE_PLUGIN_ROOT}/lib")   # write the real path: PLUGIN_ROOT in the block at the top
import xlsx_theme as xt
from theme import ACCENT_HEX, DEEP_HEX, MUTED_HEX     # the house colours

meta = {"title": "Yönetim Raporu — Eylül 2026", "customer": "Örnek A.Ş.",
        "project": "S/4HANA Dönüşüm"}
wb = xt.new_workbook(meta)
for name, columns, rows in sections:                  # one sheet per section
    ws = xt.add_table_sheet(wb, name, columns, rows, meta=meta,
                            legend="Her kolonda filtre ve sıralama var.")
    # ...a chart under the table, series in ACCENT_HEX, DEEP_HEX, "6CACE4", MUTED_HEX
wb.save("rapor.xlsx")
```

Each sheet then has the NTT mark and header block, a filterable Excel table,
house-blue header, tinted zebra, frozen header, A4 landscape on one page wide and
the title and page numbers in the footer. `columns` is a list of
`{"key", "header", "width", "input", "choices"}`; see the module's docstring.

### Chart series API (openpyxl 3.x)

In openpyxl 3.x the `series[0].title.v` attribute **does not exist**:

```python
from openpyxl.chart.shapes import GraphicalProperties
series.graphicalProperties = GraphicalProperties(solidFill=ACCENT_HEX)
data_ref = Reference(ws, min_col=2, max_col=2, min_row=header_row, max_row=last_row)
chart.add_data(data_ref, titles_from_data=True)   # the header row becomes the label
chart.x_axis.delete = False; chart.y_axis.delete = False   # or the axes vanish
```

Blues for status series; keep red and green for a real good/bad meaning, not for
"in progress" and "not started".

---

## Common Pitfalls

| Pitfall | Why it happens | Fix |
|---|---|---|
| Chart shows no data | Column is string type | Ensure numeric columns; use `office-excel-transform --add-col` to cast |
| Column too narrow after auto-width | Column has a very long header | Set `--max-col-width 50` |
| Conditional format not visible | Colour hex missing `#` | Script accepts both `FF0000` and `#FF0000` |
| `PermissionError` on output | File open in Excel | Close the file first |
| `series[0].title.v` AttributeError | openpyxl 3.x removed that attr | Use `titles_from_data=True` on `add_data()` or set series colour only |
| `openpyxl` not found | pandas doesn't pull it automatically | `py -m pip install openpyxl` |
| SAP BEx export has 100+ unnamed cols | BEx writes sparse multi-section grids | Read with `header=None`, scan row-by-row to find section headers and data anchors |
| Number format has commas | `Tutar=#,##0.00,Oran=0.00%` | Works as written: a new entry starts only where a column name and `=` follow the comma |
| Write: JSON not an array | JSON is a dict, not a list of records | Wrap in `[]` or use `--json-key <key>` to extract the array |
| Write: date columns saved as text | Pandas reads them as strings | Use `--parse-dates "<col1>,<col2>"` |
| Images: "No embedded images found" | Workbook has charts or coloured cells, not inserted pictures | Nothing to extract; suggest a screenshot |
| Images: `.xls` rejected | Old binary format stores pictures in OLE, not a zip | Re-save as `.xlsx` and retry |
| Images: duplicates collapse to one | Same picture reused in many cells shares one `xl/media/` entry | By design — de-duplicated by MD5; one file per unique image |
| Images: `BadZipFile` | File is corrupt or a renamed `.xls`/HTML | Open in Excel and re-save as `.xlsx` |
| Images: wrong cell reported | Two-cell anchors report the top-left `from` marker | Intended anchor origin; the image may span to a lower-right cell |
