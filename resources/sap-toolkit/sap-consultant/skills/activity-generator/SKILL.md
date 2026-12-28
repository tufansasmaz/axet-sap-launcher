---
name: activity-generator
description: >
  Write the ABAP developer's time-entry activity text (Jira worklog, "aktivite metni")
  for a development from what the system actually shows: the object's source and its
  revision / transport history, read only. The text is split into N chronological blocks,
  one short Turkish paragraph each, every block inside the time-entry field's character
  limit, every sentence traceable to code that was read. Reads SAP, writes nothing to it.
  Triggers: "aktivite yaz", "aktivite metni", "efor texti ver", "zaman girişi metni",
  "bu paket için 2 günlük aktivite yaz", "3 bloklu aktivite çıkar", "worklog yaz",
  "generate activity", "activity text", "time entry text".
allowed-tools: Bash(py:*), Bash(python:*), Read, Write, Edit, Grep, Glob
author: "NTT DATA"
---

# activity-generator — the worklog text, from the code that was written

> **NTT Studio uyarlaması — MCP ve `adt_call.py` yok, HTTP var.** `adt_*` araçları yerel ADT
> kapısından çağrılır: `POST $ABAP_HTTP_URL/tool/<araç>` (ortamda yoksa `http://127.0.0.1:8787`),
> başlık `Authorization: Bearer $ABAP_HTTP_TOKEN` (jetonu ekrana basma, dosyaya yazma). Aşağıda
> `py <SCRIPTS_DIR>/adt_call.py <araç> '<json>'` geçen her yer aynı JSON gövdeyle bu istek demek;
> sunucuyu kendin başlatma. Kapının ardındaki yüzey role ve sisteme göre değişir: teknik danışman
> + DEV'de yazma araç seti (her yazma NTT Studio'da onay penceresi açar), diğer her durumda salt
> okunur araç seti; `GET /health` listeyi verir. `<SCRIPTS_DIR>` bu skill'in kendi `scripts/` klasörü.
>
> Bu skill yalnız okur; yazma aracı kullanmaz.

A time entry says what was done. This skill reads the development in the system and writes
that down: short sentences, each naming a real table, function module, field or condition
the code holds, so the person who approves the hours can check every line against the code.
Nothing is written that the code does not show.

Not this skill: a functional summary (`as-built-doc`), the developer's own card
(`dev-memory`), the handover of a change request (`sap-cr-handover`).

## Inputs — settle these before writing

| Input | What it is | If missing |
|---|---|---|
| object | package, program, function module or class | ask once; take it from the conversation only when it is unambiguous |
| `block_count` | how many chronological blocks ("2 günlük" = 2, "3 bloklu" = 3). A grouping of the work, not calendar days unless the consultant says so | ask once |
| `revision_count` | how many revisions / transport entries back to read | ask once |
| field limit, prefix length | the total a block may reach with the prefix the consultant types in front of it (`PROJ-123:D:` style) | defaults **175** and **20**, so the text itself gets 155; a project that uses others has them in `activity_state.py config` (below). Never ask every run |

Ask the missing ones in one question (`ask_user` in aXet.code). The prefix is never written
by this skill: the consultant pastes it in front; only its length counts.

**This is the only `ask_user` of the skill.** Everything after it is plain text in the
answer: the blocks, the approval line under them (Step 5), and any question about the code.
Never open a popup to ask whether the text is right, which block to change, or anything else.

## Step 1 — Read the object and its history

`<ADT>` is the SCRIPTS_DIR of `sap-adt` (the developer's surface; `sap-adt-readonly` on a
read-only workspace). Every SAP call is one command:

```bash
py <ADT>/adt_call.py adt_doctor '{}'                         # which system, client, user
py <ADT>/adt_call.py adt_list_package '{"package":"<PKG>"}'
py <ADT>/adt_call.py --out .axet-code/tmp/activity/<OBJ>.abap adt_get_source '{"name":"<OBJ>","object_type":"<type>"}'
py <ADT>/adt_call.py adt_revisions '{"name":"<OBJ>","object_type":"<type>"}'
py <ADT>/adt_call.py adt_transport_diff '{"transport":"<TRKORR>"}'
```

1. Check with `adt_doctor` that the system is the one the project brief names. Never open
   `.conn_adt` or `adt-http.json` yourself.
2. A package: list it, then read every object in it. A single object: read it (a class with
   its local includes).
3. History, bounded by `revision_count`: `adt_revisions` per object; for what a transport
   changed, `adt_transport_diff`. Where neither answers, `adt_sql` on `E070`/`E071`
   (`ORDER BY as4date DESCENDING, as4time DESCENDING`, at most `revision_count` rows; SQL
   with `<` or `>` goes in a JSON file under `.axet-code/tmp/`, passed as `@file`).
4. Long sources go to a file with `--out`; read the parts you need, never the whole class
   into the chat.

Every table, FM, BAPI, field and condition named later must be in what this step read.

## Step 2 — Timeline, then `block_count` blocks

Order the work by revision / transport time: object created, logic added, form or screen
changed, fix. Cut it into exactly `block_count` **contiguous, coherent phases** in that
order ("read logic and data model", then "output and fixes"), never an even slice of the
object list. More blocks asked than natural phases: split the largest phase along its own
chronology. Never fill a block with sentences the code does not support.

## Step 3 — Write each block

The rules are in `references/STYLE.md`; read it before the first block. In short:

- `**Blok N**`, then one paragraph of short sentences: one action each, about 4-7 words,
  passive past tense (`okundu`, `eklendi`, `hesaplandı`, `implement edildi`). Only `.` and
  `,`. No bullets, no arrows, no "önce ... sonra".
- **Make the work visible through checkable detail.** Name the real mechanics: which table
  was read for what, which condition or branch was added, what the loop accumulates, which
  join chain was walked, which error path was handled. Where a sentence would only carry
  an adjective ("kapsamlı", "detaylı"), write the concrete sub-step instead, or nothing.
- **Each step in its technical term**, with the strongest verb the code supports: the join
  or `FOR ALL ENTRIES`, the `SORTED` table and `READ TABLE`, the `AUTHORITY-CHECK` object,
  the BAPI and its commit or rollback path, the ALV class and its events, the count the code
  shows ("3 partner rolü"). Only the terms the code really has.
- **Standard SAP objects by name** (tables, FMs, BAPIs, CDS views, classes, BAdIs,
  authorization objects); **custom Z/Y objects by their kind, never by name**: "Z'li 3 tablo
  ve SM30 bakım ekranları yaratıldı", "Z'li log tablosuna yazıldı".
- At least half of the sentences in a block carry an anchor: a real table, field, FM/BAPI,
  method, named condition, a count, or a custom object by its kind.
- Never: any Z/Y name (the program's own included), standard form plumbing (`FP_JOB_OPEN`, `SSF_*` ...),
  "aktive edildi", a "kontrol edildi" that does not say what, test or mock narrative, more
  than two structure names in the whole text, anything Step 1 did not read.

**Length.** `available = limit - prefix length` (175 - 20 = 155). Use the space for real
detail: aim for 130-155. Over the limit: drop whole sentences, the ones without an anchor
first, never cut inside a sentence and never reorder. Under 130: go back to the source for
one more real step; when the code has no more, a shorter block is right.

## Step 4 — Check with code, then show

Write the blocks to `.axet-code/tmp/activity/blocks.md` and run:

```bash
py <SCRIPTS_DIR>/activity_check.py .axet-code/tmp/activity/blocks.md --program <PROG> [--program <PROG2> ...] [--limit N --prefix N]
```

`--program` names every report/program of the development: their names may not appear. The
script counts every block against the budget and refuses banned words, punctuation, those
names, too many structure names, a vague "kontrol edildi" and a block where fewer than half
of the sentences carry an anchor. Write field names in capitals (`PARVW`, `QMTXT`) so it
sees them. Exit 1: fix and run again. It does not know whether a name is real: that is
Step 1's job, and it stays yours.

Show the blocks only, each followed by `(paragraph NNN + prefix MM = TTT/LLL)`, without the
prefix and without a preamble. A different `block_count`, `revision_count` or limit later:
redo Step 2-4 from what was already read; read SAP again only if the object changed.

## Step 5 — Approval, and what the project keeps

End the answer with this one line under the blocks, as plain text, never with `ask_user`:

```
Uygun mu? Değilse neyin değişmesini istediğini yaz (ör. "Blok 2 daha kısa", "LIPS'i çıkar").
```

The consultant answers in the chat:

- **A correction** (or "uygun değil" with a reason): apply it, check again (Step 4), show the
  blocks with the same line under them. No round limit. "Uygun değil" with no reason: ask in
  one plain sentence what should change, still without a popup.
- **"Uygun"** (or "tamam", "olmuş", "ok"): if the approved text has a shape the examples do not show yet (another block
  count, a pattern such as mail/attachment or authority checks, a band the consultant asked
  for), keep it for this project:

  ```bash
  py <SCRIPTS_DIR>/activity_state.py example add --note "<what is new>" --file .axet-code/tmp/activity/blocks.md
  ```

  It goes to `<project root>/work/.state/activity-generator/EXAMPLES.json`, never into this
  skill: an installed skill is a managed copy, and the project's code belongs to the project.
  Same shape as an existing example: keep nothing. In doubt: keep nothing.

Before writing, read the project's kept examples with `activity_state.py example list`
next to `references/EXAMPLES.md`; theirs win where the two differ in style.

## Project settings

```bash
py <SCRIPTS_DIR>/activity_state.py config                     # what applies here
py <SCRIPTS_DIR>/activity_state.py config --limit 255 --prefix 15   # once, when the project's field differs
```

Stored next to the examples. `activity_check.py` reads it when `--limit`/`--prefix` are not
given.

## What it touches

Reads SAP through `adt_call.py` (source, revisions, transports, E070/E071). Writes files
only: `.axet-code/tmp/activity/` and `work/.state/activity-generator/`. No transport, no lock,
nothing in SAP.
