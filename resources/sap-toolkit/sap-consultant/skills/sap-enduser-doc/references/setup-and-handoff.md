# Setup, files and the handoff record

Read this the first time PRECHECK fails on a dependency, before the first `SESSION_HANDOFF.md`
of a task is written, and when `PW_EXECUTABLE` has to be set. The rules themselves are in
SKILL.md; this file holds the formats and the background.

## Dependencies

Node 18+, the npm packages `playwright`, `marked`, `sharp`, and a Chromium build.
`node scripts/precheck.js` checks all of them read-only: Node version, that the packages
resolve, that a Chromium executable is really on disk (via `scripts/browser-path.js` —
Playwright's own build if it exists, otherwise a scan of the local Playwright browser cache;
it never downloads), and that `SAP_WEBGUI_USER`/`SAP_WEBGUI_PASS` are set (presence only,
values never printed). It installs nothing and connects to no SAP system.

`SAP_WEBGUI_USER` / `SAP_WEBGUI_PASS` come from environment variables, auto-loaded by
`scripts/env.js` from the project's existing `.conn_adt` if not already set: its
`SAP_WEBGUI_*` lines when the project keeps a separate end-user account, otherwise the
project's `ADT_SAP_USER`/`ADT_SAP_PASSWORD`.

**No usable Chromium, or a mismatched/corrupted build revision.** Point both `capture.js` and
`render.js` at an existing binary with `PW_EXECUTABLE=/abs/path/to/chrome-win64/chrome.exe`.
Prefer a full `chrome`/`chromium` build over a `chromium_headless_shell` — the headless shell
cannot print the header/footer templates. A mismatched or corrupted build is pointed around
this way, not reinstalled. `render.js` fails with a clear message when no usable Chromium is
found, or when Playwright's expected revision is present but a different one is the valid one
on disk. See also `references/webgui-capture.md`.

**One-time machine setup.** `node scripts/deps.js --install` (run by the agent after the
user's yes, Operating rule 1) puts the npm packages in
`%LOCALAPPDATA%\ntt-node\sap-enduser-doc\<hash of package-lock.json>\` and fetches Chromium
when none is usable. That folder is **outside** the catalog cache on purpose: the cache path
carries the catalog version, so packages installed next to the skill were lost on every
catalog release. A release asks again only when this skill's dependencies change. A
`node_modules` inside the skill folder (a repo checkout) still wins. Declared in
`profiles/catalog-meta.yaml` under `needs_machine_bootstrap`, so the installer names the step
and the skill folder rather than leaving it to be discovered from a failed run.

Program/source discovery from a transaction code depends on the `sap-adt` skill (or
`sap-adt-readonly`); this skill has no ADT client of its own.

## SESSION_HANDOFF.md format

One per task folder `work/<TCODE>__<VARIANT>/`. It is a pointer file, not a journal. The field
labels stay Turkish: the file sits next to a Turkish document and the consultant reads it.

```markdown
# SESSION_HANDOFF — <TCODE> / <VARIANT>

- İşlem kodu: <TCODE>
- Program: <PROGRAM_NAME veya "bilinmiyor">
- Varyant: <VARIANT veya "yok">
- Durum: in-progress | completed | blocked
- Son başarıyla tamamlanan adım: <örn. "Phase 4 — screenshots captured and reviewed">
- NEXT_ACTION: <tek cümle, örn. "Phase 5: document.md yaz">
- Tamamlanan dosyalar: analysis.md, walkthrough.json, shots/ (12 screenshot), document.md
- Kalan işler: <varsa>
- Cevaplar: <the person's answers in their words, no credentials>
- Son hata (varsa): <kısa, tek satır — tam stack trace/log YAZMA>
```

Why it is written after every answer and not only per phase: aXet.code can lose the
conversation after an LLM error and start the task again with no new message from the person
(measured 2026-09-25).

## End-of-task report — example

```
- Analiz: work/ZFI0460__TEST11/analysis.md
- Screenshot klasörü: work/ZFI0460__TEST11/shots/
- Doküman (Markdown): work/ZFI0460__TEST11/document.md
- PDF: docs/User-Guide/FI/FI46 PRJ-120 Banka mutabakati/ZFI0460 - User Guide.pdf
```

Paths only, no content dump. A run that stopped early reports only what exists and names the
phase it stopped at.

## PDF visual check (Phase 6)

Render the pages to images and look at them (PyMuPDF: `fitz.open(pdf)[i].get_pixmap(dpi=90)` —
no poppler needed); extracted text is not enough. Check:

- one logo on the cover page (the running header's, not a second copy) and the logo in the
  running header of every page;
- a real contents: dotted leaders, a page number on every line, each number the page its
  heading is really on, entries that jump to their heading when clicked;
- Mermaid diagrams rendered as vector, not blank;
- Turkish characters correct, images sharp;
- no large blank gaps or orphaned headings at page bottoms (screenshots are height-capped in
  `style.css` to prevent the gaps).

`render.js` converts Markdown to HTML, renders Mermaid in the page, applies `assets/style.css`
(cover, headers/footers with page numbers, print typography) and prints through Playwright. It
prints twice to give the contents its page numbers (the first PDF's own bookmarks say where
each heading landed; no PDF library needed), strips the YAML front-matter out of the body and
the contents, and resolves the cover title (`resolveCoverTitle`: real business name, else the
transaction code).

## Bundled resources

- `assets/template.md` — document skeleton with placeholders (Turkish), including `variant` and
  guidance on the dynamic cover title.
- `assets/style.css` — print stylesheet: cover, header/footer, typography, tables, callouts;
  screenshots height-capped.
- `assets/ntt-data-logo.png` — default logo for the running header (the cover carries it there;
  no second copy in the cover body). A `--logo` file wins.
- `scripts/precheck.js` — Phase 0 read-only diagnostic; installs nothing.
- `scripts/browser-path.js` — locates an already-installed Chromium; never installs one.
- `scripts/deps.js` — where the npm packages live, and `--install` (agent, after the yes).
- `scripts/env.js` — loads `SAP_WEBGUI_USER`/`SAP_WEBGUI_PASS` from `.conn_adt`; never logs values.
- `scripts/capture.js` — WebGUI / Fiori walkthrough runner; screenshots, `markers.json`,
  `verifications.json` (`readMessage` results). The step schema is documented in the script.
- `scripts/annotate.js` — numbered callouts on screenshots (sharp + SVG overlay).
- `scripts/review.js` — the review copies in `shots/review/` (long side ≤ 1500 px, a long page in
  parts) the agent looks at instead of the originals; `capture.js` and `annotate.js` run it.
  `scripts/review_copy.py` is the same for the two Python drivers (stdlib, no Node).
- `scripts/render.js` — Markdown → HTML → PDF (marked + Mermaid + Playwright).
- `references/writing-guide.md` — Turkish end-user language rules and the jargon substitution table.
- `references/abap-analysis.md` — what to extract from the source and how it becomes doc seeds.
- `references/webgui-capture.md` — WebGUI quirks, keyboard map, variant selection, `readMessage`,
  troubleshooting.
- `references/fiori-capture.md` — the Fiori mode: `describeApp`, UI5 selectors, value-help fields,
  Fiori messages, data-changing buttons, client certificates.
