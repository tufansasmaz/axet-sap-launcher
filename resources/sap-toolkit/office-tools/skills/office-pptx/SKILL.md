---
name: office-pptx
description: >
  Build a presentation, two ways. (1) A native, editable PowerPoint .pptx with
  real text boxes, bullet lists and tables via python-pptx, from a JSON spec or a
  Markdown deck -- use when the user wants an editable deck ("PowerPoint", "pptx",
  "editable slides", "management deck they can edit"). (2) A data deck: aggregated
  Excel/CSV/JSON data turned into a Marp presentation rendered as PPTX, PDF or
  HTML -- use for "slides from this data", "weekly report deck", "turn this table
  into a presentation", "PDF slides". Optional KVKK/PII masking.
allowed-tools: Bash(python:*), Bash(py:*), Bash(pip:*), Bash(marp:*), Bash(npx:*), Read, Write, Edit
---

# office-pptx — presentations

| Mode | Script | Input | Output | Editable in PowerPoint |
|---|---|---|---|---|
| **Editable deck** | `scripts/build_pptx.py` | JSON spec or Markdown deck | `.pptx` with real shapes | **yes** |
| **Data deck** (Marp) | `scripts/generate_slides.py` | xlsx / csv / json table | Marp `.md`, rendered to `.pptx` / `.pdf` / `.html` | no — one picture per slide |

Pick **Editable** when execs will tweak the deck afterwards. Pick **Data deck**
when the deck comes from a table (a weekly status, a pivot) and is read, printed
or presented as it is. Until 2026-11-19 the data deck was a skill of its own
(`office-slides`); it is the same script, here.

---

## Editable deck (python-pptx)

Produces real PowerPoint shapes (text boxes, bullet lists, tables) you can edit
afterwards — best for a polished, branded management deck. Dependency:
`python-pptx` (in requirements.txt).

Two input forms (pick one):

```bash
# 1) JSON spec — full control over slide types
py plugins/office-tools/skills/office-pptx/scripts/build_pptx.py \
  --spec deck.json --output deck.pptx --title "Q2 Review" [--redact-pii] [--force]

# 2) Markdown deck — quick: '---' separates slides, '# H' = title, '- ' = bullet
py plugins/office-tools/skills/office-pptx/scripts/build_pptx.py \
  --md deck.md --output deck.pptx
```

### JSON spec shape

```json
{
  "title": "Q2 Review",
  "slides": [
    {"type": "title",   "title": "Q2 Review", "subtitle": "Board update"},
    {"type": "bullets", "title": "Highlights",
     "bullets": ["Revenue +12%", "5 bugs fixed", ["indented sub-point", 1]]},
    {"type": "table",   "title": "Scorecard",
     "headers": ["Metric", "Value"], "rows": [["Pass", "22"], ["Fail", "0"]]}
  ]
}
```

- `bullets` items are either a string or `[text, indent_level]`.
- 16:9 widescreen (13.33×7.5 in), accent title bars + underline, wordmark bottom-right on every slide.
- A natural management deck: (1) title + status, (2) scorecard table,
  (3) before→after table, (4) remaining items, (5) next steps.
- `--redact-pii` masks TCKN / 10-11 digit tax IDs in every string of the spec.

---

## Data deck (Marp)

Generates a slide-per-section Marp Markdown file from tabular data (ideally the
output of `office-excel-transform`) and renders it through
[Marp](https://marp.app/). Typical use: weekly SE report → pivot table → deck.

### Prerequisites

Install `@marp/cli` once (requires Node.js ≥ 18):

```bash
npm install -g @marp-team/marp-cli
# verify
marp --version
```

On Windows npm installs it as `marp.cmd`; the script finds that (or a local copy
through `npx`) on its own. The Python helper needs pandas and openpyxl, which
the kit installs. Without marp the `.md` is still written; only `--render` needs it.

### Usage

```
python plugins/office-tools/skills/office-pptx/scripts/generate_slides.py \
  --input  <data.xlsx|csv|json>  \
  --output <deck.md>             \
  --render <pptx|pdf|html>       \   # optional, requires marp CLI
  --title  "SE Weekly Report"    \
  --lang   tr                    \   # deck's own headings and date: tr (default) or en
  --footer "Proje X"             \   # optional footer text before the date
  --theme  default               \
  --logo   /path/to/logo.png     \   # optional — embedded as base64
  --sheet  Data                  \   # xlsx sheet name (default: first)
  --max-rows 20                  \   # truncate long tables (default: 20)
  --key-col  Team                \   # group slides by this column
  --value-cols "Executions,Avg_Duration"  # which columns to show per slide
```

Minimal example (data from `office-excel-transform`; `<PLUGIN_ROOT>` is in the managed block at the top; under Claude Code it is `${CLAUDE_PLUGIN_ROOT}`):

```bash
# 1. Build pivot
py <PLUGIN_ROOT>/skills/office-excel-transform/scripts/transform_excel.py \
  --input Daily_SE_Report.xlsx --sheet Data \
  --output /tmp/by_team.xlsx \
  --groupby Team \
  --agg "Executions=count(Ticket ID),Avg_Deviation=mean(Total Duration Deviation)"

# 2. Generate slide deck
python plugins/office-tools/skills/office-pptx/scripts/generate_slides.py \
  --input /tmp/by_team.xlsx \
  --output /tmp/se_weekly.md \
  --title "SE Weekly Report — CW17" \
  --render pptx
```

### Slide structure generated

| Slide | Content |
|-------|---------|
| 1 | Title + subtitle (--title, current date in --lang) |
| 2 | Summary (`Özet` / `Executive Summary`) — total and average per numeric column; rate and average columns get an average only |
| 3 | **One row per group** (a weekly status: one line per module): every group in ONE table (`Modul bazında durum`) + bullet highlights |
| 4 | …and a **bar chart** of the parts that add up to the total column (`Tamamlanan + Devam Eden + Başlamadı = Toplam`), written beside the deck as `<deck>-grafik.svg` |
| 3…N | **Several rows per group**: one slide per group, table + bullet highlights |
| N+1 | Appendix: full data table (if --appendix) |

**The look is the house look** (since 2026-09-29): the NTT mark top right on every
slide, Segoe UI, house-blue headings and table header, tinted zebra, numbers
right-aligned, the deck's title in the footer with the date and page number.

### Arguments

| Argument | Default | Purpose |
|----------|---------|---------|
| `--input` | required | Source data (xlsx, csv, json) |
| `--output` | required | Output `.md` path |
| `--render` | none | If set: `pptx`, `pdf`, or `html` (calls marp CLI) |
| `--editable` | false | With `--render pptx`: marp's experimental `--pptx-editable`. **Needs LibreOffice** |
| `--title` | `Rapor` / `Report` | Deck title |
| `--subtitle` | auto | Generated from current date |
| `--lang` | `tr` | Language of the deck's own words and date: `tr` or `en` |
| `--footer` | none | Footer text after the title; the date always follows |
| `--theme` | `default` | Marp theme: `default`, `gaia`, `uncover` |
| `--logo` | the NTT mark | Another logo image (embedded as base64) |
| `--no-logo` | false | No mark (a deck that is not ours) |
| `--sheet` | first | Sheet to read from xlsx |
| `--max-rows` | 20 | Max rows per data slide |
| `--key-col` | none | Column to group slides by |
| `--value-cols` | all | Comma-separated columns to show |
| `--highlight` | none | `col>val=text` rules for bullet callouts |
| `--appendix` | false | Add full data table as last slide |
| `--force` | false | Overwrite output if exists |

### Tips

- Feed the output of `office-excel-transform --groupby` — slides are most
  readable with 3–10 rows of aggregated data.
- `--key-col Team` with SE reports: one row per team gives one table and a
  chart; several rows per team give one slide per team.
- Keep `--theme default`: the house style is laid over it. The `.svg` chart must
  stay beside the `.md` — rendering passes `--allow-local-files` for it.
- Numbers: whole numbers print without `.0`; a column named like a rate
  (`Oran`, `ratio`, `rate`, `%`) with values 0..1 prints as a percentage
  (`%50` in tr, `50%` in en) and is never summed.
- **The data deck's PPTX is not editable.** Marp's `--pptx` puts one picture per
  slide: it opens and presents in PowerPoint, but its text cannot be changed
  there. `--editable` asks marp for real text boxes, which is experimental and
  needs LibreOffice (`soffice`) on the machine. When the deck has to be edited
  afterwards, use the **Editable deck** mode above (`build_pptx.py`).

---

Need a flat PDF document instead? Use **office-pdf**. Need a Word doc? **office-docx**.
