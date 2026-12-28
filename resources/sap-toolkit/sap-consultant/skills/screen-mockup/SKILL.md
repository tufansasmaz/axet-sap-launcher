---
name: screen-mockup
description: >
  Use when a screen has to be AGREED before anyone builds it — an FS needs its
  "Girdi / Çıktı ve Ekran Tasarımı" section, a customer asks "what will it look
  like", or a developer wants the layout settled before touching SE51. Produces a
  clickable HTML mock-up in classic SAP GUI style (header, toolbar, status bar,
  bordered group boxes, ALV-like grid, bottom action buttons), plus a written note
  on which fields are editable, required or calculated and what each button does.
  Touches no SAP system; the output is one .html file plus a PNG of every
  screen for the FS.
  Triggers in Turkish or English: "ekran tasarımı", "ekran taslağı", "ekranı bir
  çizelim", "nasıl görünecek", "seçim ekranı", "ALV ekranı", "maket", "mockup",
  "screen design", "screen draft", "selection screen".
  NOT for building the real thing: a Dynpro, GUI status and titlebar on a live
  system is screen-gen. NOT for an Adobe form (adobe-gen), and NOT for writing the
  FS itself (fs-generator) — this fills one section of it.
author: "Beyhan Meyrali <beyhan.meyrali@nttdata.com>"
---

# screen-mockup — the screen, agreed on paper, before it costs anything

A screen is the cheapest thing to argue about and the most expensive thing to
rebuild. This skill produces the artefact that moves the argument earlier: a
working HTML mock-up in classic SAP GUI dress that a functional consultant, a
customer and a developer can all look at and point to.

**It connects to no system and writes no ABAP.** One `.html` file comes out,
and a picture of every screen and popup for the FS.
When the layout is settled, **`screen-gen`** builds the real Dynpro.

---

## 0 · On Public Cloud there is no Dynpro — stop and say so

**First, before anything else:** read the project brief's `clean_core:` line (the
`project-kb` brief; the rules are the `clean-core` skill's `references/PROFILES.md`).
If it says **`public`**, this skill draws a screen the project cannot build: S/4HANA
Public Cloud has no Dynpro, no selection screen and no SE51 — the screen is a Fiori app.
Say that in one line and use **`fiori-mockup`** instead, which draws the Fiori elements
screen and hands over the `@UI` annotations a RAP developer needs.

Draw a GUI mock-up on a `public` project only if the person says, knowing this, that they
want one anyway (an on-premise side system, a training picture). Then write at the top of
the hand-over that it is not buildable on the Public Cloud system. No `clean_core:` line
→ ask once which platform the screen is for; a Fiori-only answer is `fiori-mockup`.

## 1 · Read the description, then say what you understood

**A Word or Excel document** (an FS, a TS, an analysis file) is read with `py <SCRIPTS>/doc_text.py "<file>" --out work/okunan/<name>.txt`, then the `.txt`: it also reads what Word embeds (HTML screen mock-ups, Excel field lists) that other readers drop; `--list` names them.

Before drawing anything, write back what you extracted — briefly, factually:

- the **workflow**: what the user is trying to finish, and in what order
- the **fields**: name, type, and for each one whether it is editable, read-only,
  **required**, calculated, or filled by the system
- the **controls**: buttons, value helps, tabs, the grid
- the **actions**: what each button does, and what Enter does

Then name what you are guessing. A requirement that says "material entry screen"
does not say whether the material is one field or a multi-line grid, and building
the wrong one wastes the review. **Ask before drawing, not after.**

## 2 · Draw it in the house style

Classic enterprise ERP, not a modern web dashboard. The style is a deliberate
choice: the mock-up has to look like the thing that will actually be built, or
the customer approves a screen they will never get.

**Start from `assets/skeleton.html`, never from an empty file.** The look lives
in `assets/sapgui.css` and the shared behaviour in `assets/sapgui.js`; the page
carries the two markers `<!-- @sapgui:css -->` / `<!-- @sapgui:js -->` and
`scripts/mockup.py` puts them in. Write only content: the screens, the fields,
the grid, the data, the rules. **Do not write a `<style>` block or restyle the
kit's classes** -- until 2026-09-28 every run drew its own CSS, and no two
mock-ups looked alike. What the markup must carry:

- every screen: `<div class="win" data-state="1" data-label="Seçim ekranı">`,
  every popup: `<div class="pop" data-state="2a" data-label="…" data-base="2">`
  -- the screen list at the top and the screenshots are built from these;
- the F8 / F3 buttons: `data-key="run"` / `data-key="back"`;
- `window.MOCKUP_PREPARE` -- how each state is reached the way a user would
  (`'2': () => run()`, `'2a': () => { pick(row); openHist(); }`), so the picture
  of a popup shows it over a real list, with a row selected.

Navigation helpers come from the kit: `goScreen(id)`, `openPop(id)`, `closePop()`,
`msg(barId, 's'|'w'|'e', text)`.

| | |
|---|---|
| **Layout** | title header → toolbar → status/message bar → framed group boxes → ALV-like grid → action buttons at the bottom |
| **Density** | compact and operational. Aligned labels, grid-placed fields, visible borders |
| **Colours** | SAP's light blue and grey, flat, subtle borders. No large shadows, no big rounded corners, no cards |
| **Type** | Tahoma / Arial, small sizes |
| **Structure** | selection/input area first, detail/process area second. Tabs **only** when one screen genuinely cannot hold it |

**Make it clickable.** Buttons should do the visible thing — reveal the detail
section, add a grid row, show the message bar, switch a tab. A static picture
answers "how does it look"; a clickable one answers "how does it *work*", and the
second question is the one that finds the missing requirement. Plain HTML, CSS
and a little JavaScript in one file; no frameworks, no CDN.

### The controls, as a checklist

Go through this list against the description rather than reaching for whatever
comes to mind. A forgotten value help or a radio group that should have been a
dropdown is the kind of thing nobody notices in review and everybody notices in
the built screen.

| | |
|---|---|
| Entry | text, numeric (right-aligned), date, **read-only** |
| Choice | dropdown, checkbox, **radio group** |
| Lookup | **value help button (`...`)** next to the field it serves |
| Action | toolbar buttons (compact, at the top), action buttons (at the bottom) |
| Data | ALV-like grid |
| Structure | tab strip — only when one screen genuinely cannot hold it |

For every field say which it is: editable, read-only, required, calculated, or
filled by the system. That list is section 3 of the handover, so collect it as
you draw rather than reconstructing it afterwards.

### The grid follows ALV conventions

Header row, visible column and row borders, numbers right-aligned, editable cells
visually different from read-only ones, alternating row shading when it helps,
and a checkbox or highlight for selectable rows. If a row's behaviour depends on
what is typed into it, say so on the page.

### A process that spans several screens

Some work does not fit one screen: a selection screen leads to a list, the list
leads to a detail screen. Draw **all of them, in order, in the same file** — one
section per screen, each with its own header and buttons, and say which button
moves to which screen. One file, because the flow is the thing being agreed and
three attachments cannot show it; and because the consultant forwards one link.

Make the navigation work where it is cheap to: the button that opens the detail
screen should actually show it. A flow whose steps only exist as separate
pictures hides exactly the question worth asking — what the user carries from
one screen to the next, and what happens on the way back.

Do not split a single screen into several just because it is busy. Tabs first,
and a second screen only when the process really has a second step.

### Annotate inside the HTML

Comments where a developer would otherwise have to guess: validation, conditional
visibility, what loads only after an action, which fields are calculated. The
mock-up is a handover document, not decoration.

## 3 · Finish it, photograph it, hand over the paths

Write `ekran-maketi-<konu>.src.html` into the `Mockup/<Module>/<development>/` folder of the
project's one docs layout ([`references/DOCS_LAYOUT.md`](references/DOCS_LAYOUT.md)) —
`py <SCRIPTS>/docs_layout.py dir --type Mockup --dev <ID> --jira <ID>` (or `--from <the FS>`)
prints it; exit 2 = no ID known, ask. Then:

```bash
py <SCRIPTS>/mockup.py "<Mockup folder>/ekran-maketi-<konu>.src.html" --fs-dir "<the FS folder>"
```

It writes `ekran-maketi-<konu>.html` -- one self-contained file, style and
behaviour inlined -- and `ekran-maketi-<konu>-<state>-<ad>.png` for every screen
and popup: the whole screen, the grid with every column. It prints the Markdown
image lines for the FS.

**The pictures belong in the FS — and in the TS.** ts-generator reuses them in
§2.6 (or asks for a mock-up when the FS has none), with `--fs-dir` pointed at the TS
output folder so the image lines are relative to the TS.

**The pictures belong in the FS.** A Word or PDF FS cannot hold a clickable page;
before 2026-09-28 section 7 only named the .html, so whoever read the FS never
saw the screen. Hand `fs-generator` the image lines for section 7, one per
screen, each followed by a sentence on what the screen is for; keep the .html
path beside them for the clickable version.

Screenshots need Playwright's Chromium (the one `office-pdf` uses). Without it the
.html is still written; say so rather than leaving the FS without pictures silently.
**Chromium** is installed by the kit (first setup and every update). If a script still reports it missing, ask the user one question, *"Chromium eksik, kurayım mı?"*, and on yes run `py -m pip install playwright` and then `py -m playwright install chromium` yourself. Never show these commands to the user or ask them to run anything.

**Do not print copy-and-paste instructions** — the agent has a file system.

## 4 · Say what you built and what you are unsure about

After the file, four short sections:

1. **Ne anladım** — the workflow and the assumed goals, in a few lines
2. **Ekranda ne var** — the sections, what each button does, and for a multi-screen flow, the order the screens come in
3. **Hangi alan ne** — editable / read-only / required / calculated, as a table
4. **Neyi netleştirmemiz lazım** — the specific questions, each one naming the
   field or rule it is about

Section 4 is the one that earns the skill its place. "Bazı kurallar net değil" is
not a question; **"Miktar girildiğinde tutar otomatik hesaplanacak mı, yoksa
kullanıcı mı girecek?"** is.

## 5 · Boundaries

- **A mock-up is not a specification.** It shows the layout; the rules behind it
  live in the FS. This skill fills section 7 of `FS_TEMPLATE.md`
  (*Girdi / Çıktı ve Ekran Tasarımı*) — `fs-generator` writes the rest.
- **Nothing here reaches SAP.** No connection, no transport, no object. When the
  layout is agreed, `screen-gen` builds the Dynpro and `sap-adt` the program.
- **Do not invent business rules to fill a gap.** An unanswered rule goes in
  section 4 as a question. A screen that quietly assumes a default gets approved
  with that default in it.
- **Accessibility, in proportion.** Label every input and keep the tab order
  sensible — those survive into the real screen as field labels and screen
  sequence. Do not spend effort on aria roles and contrast ratios for the HTML
  itself: the mock-up is thrown away and SAP GUI has no aria. If the target is a
  Fiori app rather than a Dynpro, that changes and the skill is the wrong one: use `fiori-mockup`.
- **No customer data.** Fill the mock-up with obviously fake values. It travels
  by email and lands in decks.

### Before you hand it over

- The main workflow is obvious in five seconds.
- The primary action button is easy to find.
- Editable and read-only fields look different.
- Every missing rule is a question in section 4, not a silent assumption.
