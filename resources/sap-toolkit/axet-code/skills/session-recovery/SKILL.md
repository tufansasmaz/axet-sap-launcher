---
name: session-recovery
description: >
  Use when an aXet.code session is dead — every message to it comes back as a
  400 saying `unexpected tool_use_id found in tool_result blocks ... Each
  tool_result block must have a corresponding tool_use block`. Repairs the
  session's stored history in place so the session can be used again; deletes
  nothing.
  Triggers in Turkish or English: "session öldü", "oturum bozuldu", "önceki
  session'u kurtar", "session'u onar", "bad request alıyorum", "tool_use
  hatası", "recover the previous session", "fix broken session", or a pasted
  400. Also for a session that answers every message with
  `429 Too Many Requests ...`
  ("429 alıyorum", "too many tokens", "oturum çok büyüdü"), or a 400 saying
  `image dimensions exceed max allowed size` ("resim çok büyük"), and
  for a session too big for any repair, which gets a hand-over note for a new
  session ("devir notu çıkar", "handover").
  Run it from a DIFFERENT session — the broken one cannot run anything.
author: "Dogukan Durak <dogukan.durak@nttdata.com>"
---

# session-recovery — bringing a dead aXet.code session back

## What broke

aXet.code stores a turn as an assistant message carrying `tool_call` parts,
then a `tool` message carrying the matching `tool_result`. When the gateway
errors mid-stream the client can run the tool and save its result while
**dropping the assistant message that held the call**. What is left on disk is
an orphaned `tool_result`.

Every later request replays the whole history, the API rejects the unpaired
result, and the session is stuck permanently. "Continue where we left off"
does not help: the damage is in the stored history, not in live state.

**It is not caused by parallel tool-calls, and not by interrupting a call.**
That was the first theory; SQLite forensics on two independently broken
sessions (2026-09-21) disproved it. Those are real but different failures — do
not conflate them, and do not accept a rule that bans parallel calls on this
basis.

**The opposite 400, `tool_use ids were found without tool_result`, is not repaired
here.** There a call has no result, and this script looks for results that have no
call: it finds nothing to repair, which does not mean the session is healthy. Say so,
and suggest a new session.

## Before you touch anything

- **Run this from another session.** The broken one cannot execute a tool.
- This is the only thing in the kit that **writes to the agent host's own
  database**. Treat it accordingly: dry run first, show the person what was
  found, get an explicit yes, and only then `--apply`.
- The script backs the database up before writing and never deletes a row.

```bash
py <SCRIPTS>/repair_session.py                      # dry run, this project
py <SCRIPTS>/repair_session.py --session <id> --apply
py <SCRIPTS>/repair_session.py --db "<path to axet-code.db>" --scan-last 20
```

The store is found in the project's `.axet-code/` first, then the user's own
`axet-code` folder. `--db` overrides both.

## What the repair does

For each orphan it inserts a synthetic assistant message carrying a
`tool_call` with the orphan's id and tool name, placed **before** it. The
original `tool_result` is kept, so the tool's actual output survives — an
earlier ad-hoc fix deleted the orphan and lost it.

Placement is the whole trick and it is where the first version failed.
`created_at` is whole seconds and the client orders by `(created_at, rowid)`;
a row inserted now always takes the higher rowid, so the placeholder can only
win on `created_at`. It therefore goes **one second earlier** — and when the
previous message already occupies that second, the orphan is nudged one second
**forward** instead. That rewrites one integer on one row, never its content.

Measured 2026-09-22: the original script placed the placeholder in the *same*
second every time, lost the rowid tiebreak, and repaired nothing — while
reporting success to anyone who did not re-scan. If you are handed that
version, do not use it.

## Reading the result

| exit | meaning | what to say |
|---|---|---|
| 0 | repaired, or nothing was wrong | which session, how many placeholders; the session is usable again |
| 3 | no session store found | ask for the path, pass `--db` |
| 4 | **the schema is not one this script knows** | aXet.code changed its store. Nothing was touched. Report it — do not force it |
| 5 | **repair ran but orphans remain** | the backup named in the output is the state before the run. Do not retry blindly |

Exit 4 and 5 are the two that matter. The script re-verifies after writing,
using the same walk the client uses, because a repair that lands on the wrong
side of the orphan otherwise looks like a success.

## 429 "Too many tokens": a session too big to send

The gateway limits tokens per minute and a session replays its whole history on
every message. A long session full of old tool output (one case: ~111k tokens a
request, most of it old `view` results, one 48 KB file read three times) gets a 429
on every message. Find out which case it is first; the launcher's **Oturumu onar**
button does the same three steps:

```bash
py <SCRIPTS>/repair_session.py --session <id> --diagnose          # orphans | too_big | images | swollen | swollen_recent | unanswered | quota
py <SCRIPTS>/repair_session.py --session <id> --slim               # dry run: how much smaller
py <SCRIPTS>/repair_session.py --session <id> --slim --apply       # after the person said yes
py <SCRIPTS>/repair_session.py --restore "<backup .json the run printed>"
```

- **quota** — the session is small; the 429 is the shared limit. Say "wait a minute
  or two and send again". Cut nothing.
- **unanswered** — a small session with a tool call that has no result. With a 400
  `tool_use ids were found without tool_result`: not repaired here, suggest a new
  session. With a 429: the shared limit, wait as above.
- **swollen** — `--slim` shortens tool results longer than 1,500 characters to their
  first 700 and last 300 (with a note saying so), and drops metadata values that are
  copies of the output. The last 12 messages stay whole, every message and every
  call/result pairing stays, reasoning (signed) and tool-call inputs are never
  touched. Measured on a copy of an NS4 session: ~39k tokens a request -> ~9.5k, and
  aXet carried on in it.
- **swollen_recent** — big, but the bulk is in the newest messages: nothing safe to
  cut. Advise a new session.
- The backup holds exactly the changed rows of that one session; restoring a copy of
  the whole store would also roll back every other session.
- Refused when the session was written to in the last two minutes: it may be open in
  aXet, which would keep sending its old history. Ask for it to be closed first.
- aXet's own `usage.prompt_tokens` does not measure this (it stayed the same with every
  tool output blanked, measured); the script's estimate counts the stored bytes.

## 400 "image dimensions exceed max allowed size": a picture too large to resend

`messages.N.content.0.image.source.base64.data: At least one of the image dimensions
exceed max allowed size for many-image requests: 3000 pixels` (2026-12-18, a session that
had viewed full-size 2880 px screenshots). With many pictures in one request the provider
allows less per side, and every retry resends the history with that picture in it.
`--diagnose` names it `images`.

```bash
py <SCRIPTS>/repair_session.py --session <id> --strip-images            # dry run: which pictures, by size
py <SCRIPTS>/repair_session.py --session <id> --strip-images --apply    # after the person said yes
```

Each picture with a side over `--max-side` (default 2000) becomes one line of text,
`[görüntü kaldırıldı: 2880x1800 ...]`; `--all-images` takes every picture. The size is read
from the picture's own header; one whose header cannot be read counts as too large. Text,
reasoning, tool-call inputs and every pairing stay; the backup and `--restore`, and the
two-minute refusal, are the same as `--slim`'s.

## Too big for any repair: a new session with a hand-over note

The same session had 7,710 messages and ~16.5M tokens; `--slim` would have left ~13.4M and image
removal ~5M. A request carries about 200k tokens, so no cut that keeps the conversation can save
it. `--diagnose` says **too_big** when what would remain after slim and image removal is still
above 150k tokens. Do not slim it: write a hand-over note and continue in a new session.

```bash
py <SCRIPTS>/repair_session.py --session <id> --handover               # -> <project>/work/handover-<id>-<time>.md
py <SCRIPTS>/repair_session.py --session <id> --handover --out <file>
```

- Reads only: the store is opened read-only and is byte for byte the same afterwards (tested).
  It may run while the session is open.
- The note holds:
  - the session's own todo list
  - the person's last 40 messages, word for word with their times
  - the assistant's last 10 answers
  - how often each tool ran
  - the last 60 calls that wrote to SAP: `adt_push` / `adt_activate` / `adt_create*` /
    `adt_write*` / `adt_delete*`, transport calls, `bootstrap_fm`, the kit's `gen_*.py`,
    `table_buffer_set`, `release_locks`. Each is shown with its command, so the objects and
    requests are visible.
- Tool output and images are left out on purpose: they are what made it too big. Measured on the
  7,710-message session: a ~30 KB note.
- Show the note to the person. Then they open a new session and start it with "<note> dosyasını
  oku, kaldığımız yerden devam et". The new session checks the system's current state (active
  version, transport, ATC) before it goes on.

## Things that bite

- **The schema is not ours.** It belongs to aXet.code and can change in any
  release. The script refuses an unfamiliar shape rather than guessing, which
  is why exit 4 exists. A guess here would write nonsense into the store that
  holds every session the consultant has.
- **This is a workaround, not a fix.** The bug is in aXet.code's own
  persistence and cannot be fixed from a skill or a `CLAUDE.md`. It should be
  reported to the aXet team; this skill only heals the symptom afterwards.
- **A locked database.** If aXet.code is writing at that instant you get
  `database is locked`. Retry once; closing the other session helps.
- **Placeholder arguments are lost.** Only the call's *id* and *name* can be
  recovered — what the assistant actually asked for is gone with the dropped
  message. The tool's output is intact, so the conversation still reads.
