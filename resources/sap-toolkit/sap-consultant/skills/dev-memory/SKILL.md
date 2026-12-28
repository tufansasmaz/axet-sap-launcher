---
name: dev-memory
description: >
  A developer's memory of each development they shipped: one card per development, read in 30
  seconds, with the story of one record end to end and the deep map behind it. Use (1) when a
  development is finished -- activated, unit tests green -- offer "Bu geliştirmenin kartını
  oluşturayım mı?" EVERY time; (2) when feedback arrives on a development ("mail gitmedi",
  "yanlış tutar", "ekranda alan boş", "müşteri şunu söylüyor"): map it to a step, say where to look
  and where to put the breakpoint; (3) "bunu hatırlat", "neydi bu geliştirme", "remind me",
  "kartını aç", "bu kart güncel mi"; (4) "kart", "geliştirme kartı", "dev-memory", "what did we
  build", "where would I change it". Reads the system, changes no code and writes nothing to SAP.
  NOT the signed handover document (as-built-doc), NOT reviewing a TS before development
  (fs-readiness, spec-reviewer), NOT release readiness (abap-code-checker).
author: "NTT DATA SAP kit"
---

# dev-memory — so the developer still knows what they shipped

> **NTT Studio uyarlaması — MCP ve `adt_call.py` yok, HTTP var.** `adt_*` araçları yerel ADT
> kapısından çağrılır: `POST $ABAP_HTTP_URL/tool/<araç>` (ortamda yoksa `http://127.0.0.1:8787`),
> başlık `Authorization: Bearer $ABAP_HTTP_TOKEN` (jetonu ekrana basma, dosyaya yazma). Aşağıda
> `py <SCRIPTS_DIR>/adt_call.py <araç> '<json>'` geçen her yer aynı JSON gövdeyle bu istek demek;
> sunucuyu kendin başlatma. Kapının ardındaki yüzey role ve sisteme göre değişir: teknik danışman
> + DEV'de yazma araç seti (her yazma NTT Studio'da onay penceresi açar), diğer her durumda salt
> okunur araç seti; `GET /health` listeyi verir. `<SCRIPTS_DIR>` bu skill'in kendi `scripts/` klasörü.
>
> Bu skill yalnız okur; kart proje klasörüne yazılır, SAP'a hiçbir şey yazılmaz.

A TS that went to an agent comes back as working code the developer never wrote line by line.
When the feedback arrives a week later they do not know where to step in. The card gives that
back: **what, why, where it runs, the 3-5 objects, where it breaks** — and behind it the story of
one record and the map. It is built **from the system, not from the conversation**.

Reads only: `adt_call.py` of the `sap-adt` skill, or of `sap-adt-readonly` where that is the
installed surface (a customer-qa workspace). No code edit, no SAP write, in any mode. On the
read-only surface `adt_sql` is closed unless the project opened it: take the object list from
`adt_list_package` / `adt_search` there, or from `adt_transport_diff` for a transport. `<SCRIPTS_DIR>` below is this skill's scripts folder.

## Which mode

| They say | Mode |
|---|---|
| the development was just activated and its tests pass; "kart yap" | **A · make the card** |
| a complaint about a development ("mail gitmedi") | **B · feedback** |
| "hatırlat", "neydi bu", "kart güncel mi", opening a card | **C · refresh / staleness** |

Find an existing card first: `py <SCRIPTS_DIR>/docs_layout.py gather <ID>`; the card is
`docs/Card/<Module>/<development>/dev-memory.json`. No ID known: ask, never guess one.

## A · Make the card

**A Word or Excel document** (an FS, a TS, an analysis file) is read with `py <SCRIPTS>/doc_text.py "<file>" --out work/okunan/<name>.txt`, then the `.txt`: it also reads what Word embeds (HTML screen mock-ups, Excel field lists) that other readers drop; `--list` names them.

1. **IDs.** The development ID (and Jira ID if there is one). Folder:
   `py <SCRIPTS_DIR>/docs_layout.py dir --type Card --dev <ID> [--jira <ID>] --name "<short name>"`
   (exit 2 = no ID: ask; layout in [`references/DOCS_LAYOUT.md`](references/DOCS_LAYOUT.md)). A
   package with no development: `--type Walkthrough --scope <package>`.
2. **Read the system now** — even if you wrote the code in this session; it may have changed, or
   someone else wrote it. Into `work/dev-memory/<ID>/veri/`:
   - `nesneler.json`: the object list — `adt_list_package`, `adt_search`, or `adt_sql` on `E071` for
     a transport (more than one file is fine);
   - `kaynak/<OBJECT>.abap` (`.ddl` for a table): `adt_call.py --out work/dev-memory/<ID>/veri/kaynak/<OBJECT>.abap adt_get_source '<json>'`.
     The file goes to disk, not into the chat. Read from the file only what you need.
   When `work/as-built/<target>/veri/` already holds these (as-built-doc ran), use them.
3. **Write `dev-memory.json`** in the card folder — shape and rules in
   [`references/CARD.md`](references/CARD.md), a full example in
   [`references/example/dev-memory.json`](references/example/dev-memory.json). Turkish unless the
   project says otherwise; technical names exactly as the system spells them; no metaphors.
   Each line of `docs/_Project/Rule-Exceptions/rule-exceptions.jsonl` whose object is in the object
   list becomes one `deep.decisions` entry (what: the rule broken, why: its reason, source:
   `Rule-Exceptions <rule> <object>:<line>, onaylayan <approved_by>`).
4. **Render, check, stamp:**
   ```bash
   py <SCRIPTS_DIR>/memory.py render "<card folder>/dev-memory.json"
   py <SCRIPTS_DIR>/memory.py check  "<card folder>/dev-memory.json" --src work/dev-memory/<ID>/veri/kaynak --evidence work/dev-memory/<ID>/veri/nesneler.json
   py <SCRIPTS_DIR>/memory.py stamp  "<card folder>/dev-memory.json" --src work/dev-memory/<ID>/veri/kaynak
   py <SCRIPTS_DIR>/memory.py render "<card folder>/dev-memory.json"
   py <SCRIPTS_DIR>/docs_layout.py index
   ```
   `check` fails on a Z/Y name that is not in the evidence (an invented object is the commonest
   fault) and on a line reference that is not where the source has it (a wrong breakpoint line is
   worse than none). Exit 1 = fix the JSON; exit 2 = not checked, never a pass. `stamp` records a
   fingerprint of each source so a later change is noticed.
5. Tell the developer: open `dev-memory.html` (Card / Story / Deep tabs), and it is searchable from
   `docs/00-index.html` (what it writes, reads, where it runs).
6. **Offer the project store**, once: *"Kartı proje deposuna da kaydedeyim mi? Ekip görecek;
   kimin, ne zaman kaydettiği kayda geçer."* Only on a clear yes, from the project folder:
   `py <project-store SCRIPTS_DIR>/project_store.py save --kind Kart --item <ID> --file "<card folder>/dev-memory.html" --file "<card folder>/dev-memory.md" --skill dev-memory --approved`
   — the `project-store` skill's rules apply as they are (run `items` first; exit codes there).

## B · Feedback — a complaint arrived

1. Open the card. No card: offer to make one (mode A) — do not diagnose from memory.
2. **Is it still the code?** Re-read the sources into `work/dev-memory/<ID>/simdi/` and run
   `py <SCRIPTS_DIR>/memory.py stale "<card json>" --src work/dev-memory/<ID>/simdi`.
   Exit 4 = changed: say *"eski: <nesne> kart yapıldıktan sonra değişti"*, treat its line numbers as
   approximate, and offer to update the card after the answer.
3. `py <SCRIPTS_DIR>/memory.py feedback "<card json>" "<the complaint, as written>"` — the step it
   lands on, the object and the line for the breakpoint, where to look (a table, SOST, SM37, SLG1,
   ST22) and up to three likely causes. Exit 3 = no step matches: ask where they saw it.
4. Confirm the line in the system with one `adt_get_source` and `grep=`, then answer in five lines:
   step, where to look, breakpoint (object + line + the code on it), the three causes, what to check
   first. **Propose no code change**; if they then want a fix, that is their next request.

## C · Refresh and staleness

- "Hatırlat": `py <SCRIPTS_DIR>/memory.py refresh "<card json>"` — a two-minute summary. Then ask
  once *"Üç kısa soruyla yoklayayım mı?"*; on yes `refresh --questions 3`, ask one at a time and grade
  against the answer key it prints (the revision guide), never from memory. Nothing is kept: no
  score, no record about the person.
- Opening a card for any reason: run `stale` first (step B.2). Stale → offer to update: re-read,
  edit the JSON, then step A.4 again.

## Rules for every card

- `[BİLİNMİYOR]` where there is no source (a decision nobody wrote down), `[ÇIKARIM]` for what you
  worked out from code. Never invent a reason, a requester or an object.
- **No customer data**: no real order, material, customer or person in any text — a role and a test
  value ("bir satınalma siparişi, üç kalem"). The renderer refuses a 7-digit number in prose.
- The card fits one screen (the renderer enforces the budget). If it does not fit, it says too much.
- Code excerpts are what you read, 3-10 lines around the line that matters; never a whole class.

## Boundaries

- The formal, signed handover is `as-built-doc`; both may share the evidence folder. Reviewing a TS
  before anything is built is `fs-readiness` / `spec-reviewer`; "can this be released" is
  `abap-code-checker`; "why did production break" with dumps is `sap-incident`.
