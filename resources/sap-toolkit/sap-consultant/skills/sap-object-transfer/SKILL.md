---
name: sap-object-transfer
description: >
  Move ABAP objects between two SAP systems, optionally renaming them to a
  different standard. Use for a customer's old system to their new one
  (ECC -> S/4), NTT's reusable library into a customer system, or one customer
  system to another. Builds a reviewable transfer plan, applies a naming map,
  writes through the persistent ADT session and then reconciles against the
  target. Triggers: obje taşıma, sistemler arası aktarım, başka sisteme kopyala,
  kütüphaneden al, yeniden adlandırarak taşı, ECC'den S/4'e taşı, paketi taşı,
  cross-system transfer, object transfer, rename objects, migrate package.
allowed-tools: Bash(py:*), Bash(python:*), Read, Write, Edit, Grep, Glob
---

# Cross-system object transfer

Four stages. The middle two never touch SAP; the artifacts between them are the
point.

```
1 extract     source (read-only)  -> plan.yaml + payload/
2 rename      files only          -> out/ + residue / external / changes reports
3 deploy      target (MCP session)-> runs/<UTC>.yaml
4 reconcile   target (read-only)  -> reports/reconcile.md
```

> **NTT Studio uyarlaması — MCP değil, HTTP.** Bu sayfada "MCP session" denen şey,
> NTT Studio'nun bağlanırken başlattığı `http://127.0.0.1:8787` sunucusu. Kendin
> başlatma. `transfer_deploy.py`'nin varsayılan portu 8786 — burada **her zaman
> `--port 8787` ver**. Token `ABAP_HTTP_TOKEN` olarak ortamda duruyor ve script onu
> kendisi okuyor; `--token` ile komut satırına yazma. Yazma yalnızca DEV'de açık: hedef
> DEV değilse deploy reddedilir, bu bir arıza DEĞİL.
>
> `adt_call.py` bu dağıtımda yok: `py <ADT>/adt_call.py <araç> '<json>'` (ya da `<sap-adt SCRIPTS_DIR>`)
> geçen her yer `POST $ABAP_HTTP_URL/tool/<araç>` aynı JSON gövdeyle, `Authorization: Bearer
> $ABAP_HTTP_TOKEN` başlığıyla demek; `--ensure-server` / `--restart` yok, sunucuyu NTT Studio yönetir.

Everything lives in `.transfer/<slug>/` in the project. That whole tree is
gitignored: `payload/` holds one customer's source code, and a repo is the last
place it should be able to reach another customer.

## The plan is the contract, and the human approval step

`plan.yaml` is INTENT — what moves, what each object is called on the far side,
what cannot travel this way. A human reads it and edits it before anything is
written. That review is not a formality: the riskiest moment of a transfer is
approving several dozen new object names, and it deserves a reviewable file
rather than a scrollback.

Outcomes go to `runs/<UTC>.yaml`, never back into the plan. A partial failure is
normal and the fix is to edit the plan and re-run; a run that rewrote the plan
would clobber the edit it was meant to execute.

## The two connections are asymmetric on purpose

```
<project>/.conn_adt                    TARGET  (written to, via the MCP session)
<project>/.transfer/source/.conn_adt   SOURCE  (read only, by transfer_extract)
```

The source is never written to, and that is structural rather than a rule to
follow: `transfer_extract.py` has no write code path at all. The target is
written to only through the persistent MCP session — a transfer is dozens of
writes in a row, which is exactly the workload the "no one-shot writes" house
rule protects.

**The plan records which systems it was built against, and every later stage
re-checks it.** A plan aimed at one system, run against another, stops before
the first write.

### Stage 0 — the source connection, and who fills which line

The target file already exists: the consultant has been connecting to the target
all along. The SOURCE one is new every time, so **scaffold it for them** rather
than describing a file format and waiting.

Create `.transfer/source/`, write `.conn_adt` there with everything that is not a
secret filled in, and leave exactly two lines empty:

```env
ADT_SAP_URL=https://<source>:44300
ADT_SAP_USER=
ADT_SAP_PASSWORD=
ADT_SAP_CLIENT=100
ADT_SAP_LANGUAGE=EN
```

Then ask them to fill those two lines **in the file** and say when they have.

**Never ask for the password in the conversation** and never accept one offered
there — see the same rule, and the `setup_credentials.py --json` trap it names, in
`../sap-adt/SKILL.md` under "Configuration". The whole point of leaving blanks is
that the transcript never has to hold the credential.

`.conn_adt.*` is already gitignored, so the file cannot reach a repo. The
installer never creates a real `.conn_adt` — only `.conn_adt.example` — which is
why this stage exists at all.

## Running it

Paths below are written `scripts/…`. On an **installed** copy the managed block at
the top of this file carries a `SCRIPTS_DIR` line — run `<SCRIPTS_DIR>/…` instead,
because the project copy is documentation only and the scripts live in the catalog
cache. In this repo they are `plugins/sap-consultant/skills/sap-object-transfer/scripts/`.

```bash
# 1 — read the source, propose names, write the plan
py scripts/transfer_extract.py --source .transfer/source --target . \
   --package ZREA_DENEME --to-package ZCMTEST --transport NS4K900135 \
   --prefix-from ZREA_ --prefix-to ZKIB_ --created 2026-08-11 \
   --out .transfer/zrea/plan.yaml

# 2 — READ THE PLAN. Fix names, deselect what should not travel. Then:
py scripts/transfer_rename.py --plan .transfer/zrea/plan.yaml

# 3 — read reports/residue.md. Only then, with the MCP session running:
py scripts/transfer_deploy.py --plan .transfer/zrea/plan.yaml [--dry-run] [--only NAME1,TYPE:NAME2]
#   a bare name two rows share (a table and its SE54 group) stops: give TYPE:NAME

# 4 — ask the target, not the run file
py scripts/transfer_reconcile.py --plan .transfer/zrea/plan.yaml
```

Each object keeps its **source description**: extract writes it on the row
(`description:`), rename renames the names inside it and residue-scans it, deploy
sets it (and corrects it on an object already on the target). A row without one
is listed in `reports/descriptions.md` and the deploy stops on it; write the text
in the name map's `descriptions:` (`{name: <source name>, text: ...}`, at most 60
characters; used only where SAP holds none, so it survives every re-extract) and
re-run extract and rename.

An SAP or add-on object the target does not have (DAD's `/IBP/ETS_*` data
elements, no IBP on NR4) is recreated under a customer name: list it under the
name map's `substitutes:` (`{from: /IBP/ETS_IBP_SYSTEM_ID, to: ZPH_..._E_...}`) and
pass it with `--also-object`. Rename then rewrites every reference, and any other
name of that namespace left in the code is reported as residue: each is another
substitute to add or a reference that will break. A data element on a built-in
type takes SAP's `CHAR<n>`/`NUMC<n>` domain. `names:` still refuses a non-customer
name, so a map cannot rename SAP's own objects by accident. Objects deployed before 2026-12-14 carry
"Migrated from <source name>": re-run extract and rename, then
`transfer_deploy.py --plan ... --descriptions-only`.

**A project of several packages that are renumbered** (ZPP_022 → ZPH_PP059,
ZPP_000 → ZPH_PP046) uses ONE `naming-map.yaml` in the project root instead of a
prefix pair per run: `prefixes:` (one row per package), `names:` (exact names —
a message class without a trailing `_`, a table shortened by hand, a t-code) and
an optional `residue_pattern`. Pass `--name-map naming-map.yaml` to every extract
(it replaces `--prefix-from/--prefix-to`). Rename then repoints references to
objects of the OTHER packages, renames the `L…`/`SAPL…`/`E…` spellings SAP derives,
and lists any project source name that survived in `residue.md`. A single prefix
pair cannot do this: package A's code calling package B's table kept the source
name, and residue, anchored on A's prefix, read clean. Transfer the package others
depend on first. On a target shared with other customers add `--on-exists block`:
a name already there marks the row `blocked` and rename stops, instead of the
default, which deselects the row and maps references onto the existing object.

**Sources with a blank line after every line.** A run extracted before 2026-12-15 wrote
every source in `payload/` and `out/` that way, and deploy carries it to the target.
Repair the files in place instead of re-running extract and rename, so edits made in
`out/` by hand survive:

```bash
py scripts/transfer_normalize.py --plan .transfer/zrea/plan.yaml          # dry run: lists what it would repair
py scripts/transfer_normalize.py --plan .transfer/zrea/plan.yaml --apply  # backup under .normalize-backup/, then write
py scripts/transfer_deploy.py --plan .transfer/zrea/plan.yaml             # writes the repaired source to the target
```

It changes a file only when every other line is blank and the file ends in a blank
line; anything else is left alone. A file it is unsure of is named, not changed; a
"mixed pattern" file (doubled regions plus lines typed in later) needs a hand repair.

**Deploy compares with the target first.** `out/` is not always where the target's
source came from: a later run, a hand fix in SE80 or another plan may have written
the object since. Before the first write, deploy reads every source object off the
target (`deploy_check.py`) and decides per object: not there → written; the same
text → skipped ("already on target"); only blank lines differ → written; exactly
what this plan sent last time (`runs/deployed.json`, recorded after each object
lands) → written. Anything else **stops the run before any write** (exit 3) and
lists each object with its first difference. Do not decide this yourself: show the
person the list, and only on their yes for an object re-run with
`--overwrite NAME` (or `TYPE:NAME`; `--overwrite-all` when they say all of them).
`--dry-run` prints the same comparison without writing. Domains, data elements,
table types, message classes and bindings have no source text and are listed as
"not compared".

Stage 1 is the one stage that does **not** use the session: it opens its own
read-only connection to the source. That is the house rule kept, not broken — the
rule is about writes, and `transfer_extract.py` has no write path to strand a lock
with.

### The session for stages 3–4

They use the project's own SAP session, the one every `adt_*` call goes through, and find
its port and token themselves. Make sure it runs, from the project folder:

```bash
py <sap-adt SCRIPTS_DIR>/adt_call.py --ensure-server
```

It starts the session or finds the running one. Never start a server any other way: **a
second server is a second SAP session**, which is the ghost transport this rule exists to
prevent. "No MCP session on port …" means the recorded one has stopped: run the same
command once and repeat the stage.

Only in Claude Code without an installed kit: start `adt_mcp_server.py --http` yourself with
`ADT_CWD` set to the project, and pass that session's `--port` and `--token`; what you pass wins.

## Driving this from a conversation

The consultant says *obje taşıma* and answers questions. They do not type the
commands above — you run them. What that asks of you:

**Ask four things, once, before stage 1:** source system + package, target system +
package, the prefix rule, the transport. Nothing else needs asking; the rest of the
decisions are in the plan, where they can be seen.

**Stop three times. The stops are the skill, not friction in it.**

| after | put in front of the human | do not continue until |
|---|---|---|
| extract | the plan — counts by type, every proposed name, what rides along (Rule 9), what is routed `via: request` | they approve, or edit `plan.yaml` themselves |
| rename | `reports/residue.md`, `reports/descriptions.md`, then `reports/external.md` | residue is empty and every object has a description |
| deploy | the run file's failures, by object and by step | they say what to re-run |

**Do not edit `plan.yaml` for them once they have reviewed it, and do not re-run
extract "to refresh it" — that overwrites the review.** Fix a name by editing the
plan, and say which line you changed.

**Read the artifacts, not your memory of the run.** Every stage's state is on disk:
`plan.yaml`, `reports/`, `runs/<UTC>.yaml`. A transfer outlives a context window and
usually a working day, so the disk is the only thing both of you can still see
tomorrow.

**One call at a time.** The HTTP transport answers `503 sap_session_busy` to a
concurrent call. While `transfer_deploy.py` is running, do not also call `adt_*`
tools to check on it — wait for the exit code and read the run file.

**Exit codes are the answer, not the console text:** `0` every attempted object
landed, `1` at least one failed and the run file names which and at which step,
`2` blocked before anything was written (name collision or a `blocked` row —
see `reports/collisions.md`; a name over its SAP limit — `reports/lengths.md`;
a plan naming a name map that is not there).

**Four things you never decide.** The transport (Rule 2); the target names, once
reviewed; whether a dirty residue report is "close enough"; and anything requiring
credentials — the source `.conn_adt` is written by the consultant, not by you.

## Rules

1. **Never deploy with a dirty residue report.** `reports/residue.md` lists names
   that still carry the SOURCE prefix after the transform. Each one is either an
   object missing from the plan or a reference that has to be repointed by hand.
   An empty table is the result you want; anything else means the transfer would
   ship code pointing back at the source system.

2. **The transport is the user's answer, never yours** (sap-adt Critical Rule 2).
   One open request for the whole transfer. Do not invent one, do not take one
   from an error message.

3. **Do not classify a service binding — copy it.** Object names do not reliably
   say V2 or V4 (measured: a `..._O4` binding that is V2, a `..._V2` that is V4),
   and `contract` varies by SYSTEM rather than by binding kind. `extract` reads
   the source object's own triple into the plan; deploy reproduces it.

4. **Activation is not delivery for SRVB.** An activated but unpublished binding
   looks complete in every object list while its OData service does not exist.
   Publish runs as a gate at the END of a run — "Service Definition … not yet
   active" is the normal answer while the rest of the RAP stack is still
   activating — and reconcile checks `srvb:published` on the object itself.

5. **`select` decides what travels, not what gets renamed.** An object already on
   the target is deselected so it is not overwritten; references to it are still
   repointed. Both are true at once.

6. **Objects ADT cannot carry stay in the plan**, routed with `via: request` (or
   `manual`). Dropping them would make the inventory look complete when it is
   not. Reconcile reports them as open items, never as successes.

   Extract also routes three kinds there that ADT could copy but must not, each
   with its reason on the row: `ZZ1_` key-user objects (the Custom Fields /
   Custom Logic app recreates them), table-maintenance function groups
   (`sap-tcode-tmg-gen` regenerates them) and SAP's customer-exit groups
   (`XCCA`, `XCSA` - already on the target).

   A customer search help a carried table field or data element uses (DD35L,
   DD04L) is added the same way even from another package: ADT cannot write
   it, and the table does not activate without it. Create it first
   (`sap-classic-objects shlp-create`, simple ones only, or SE11).
   A search help whose selection method is the table that uses it cannot go
   first: the deploy writes that table without the value help (a `warning`
   row, step `value-help`); create the search help, then `--only TABL:<name>`
   writes the full definition. A carried data element's customer domain from
   another package enters the plan too, unless the name map already has it.

   A row may name its own target package (`package:`), e.g. exit includes and
   BAdI classes for the project's hook package in the same run:
   `--package-of "ZPH_PP000:ZX*,ZCL_IM_*"` (source names, wildcards, repeatable).

   Two different notes appear on those rows and they are not the same claim. A
   type in `NOT_VIA_ADT` carries **its reason and its route** ("transaction
   code", "Adobe form - use adobe-gen") — somebody decided how it travels. A type
   the tool does not classify at all says **"NOT transferred and NOT assessed"**;
   `TOBJ`, the table-maintenance object, was the first found in the field, and a
   table arriving without its SM30 dialog is exactly the gap that note exists to
   keep visible. When you summarise a plan, repeat the distinction — "handled by
   transport" and "nobody has looked at this" read the same to a reviewer only
   if you flatten them.

7. **`reports/external.md` is a pre-flight, not noise.** It lists customer
   objects the transferred code references but that are NOT in the transfer. If
   one is missing on the target, everything activates and then fails at runtime.

8. **A message-class lock is not a retry.** ADT's REST layer mistakes its own
   enqueue for a foreign one, so a class created seconds ago answers *"user X is
   currently editing"*. Retrying makes it worse. Report the object name and ask
   for SM12 (or an open/close in SE91), then re-run once.

9. **Say what rides along.** When you summarise a plan for a human, name the
   function modules a group carries. They are not rows and the object count does
   not include them, so "20 objects, 20 selected" is an incomplete sentence if a
   module is going too — and the review it is asking for is worth less than it
   looks.

10. **Function modules travel with their group, never alone.** They are not TADIR
   objects and never appear as plan rows; a FUGR carries them, with its own
   includes (TOP, F01...; not the generated Unn/Vnn/UXX) and each module's
   processing type (rfc / update). Group, includes and modules activate together.
   A group with a module that could not be read is left out (`select: false`, the
   module named on its row): run extract again, or ask before sending it without.

## What travels, and how

| | |
|---|---|
| DOMA, DTEL, TTYP | XML metadata → `adt_create` |
| TABL, STRU, DDLS, BDEF, SRVD | source-bearing → empty shell (`adt_create_ddic_shell`) then a source push, so keys, foreign keys and `.INCLUDE`s survive |
| CLAS, INTF, PROG, INCL, FUGR, FUNC | `adt_create` + push |
| MSAG | `adt_message_class` create, then write the texts (SAP drops messages passed to the create) |
| SRVB | `adt_create_service_binding` from the source's triple → activate → publish |
| dynpro, Adobe/Smartform, **table contents**, TRAN, ENHO | **not via ADT** — transport export/import, or `screen-gen` / `adobe-gen` |

**Ordering is not alphabetical and not obvious.** Two tiers exist because SAP
refuses otherwise, both found by measurement:

- a function-group include deploys after its parent FG and before the FMs (8.5);
- a **RAP behaviour pool class** deploys after its behaviour definition (13.5),
  not with ordinary classes — SAP answers *"is not a root entity or is not
  released for BEHAVIOR implementations"*. The class is identified from the
  BDEF's own `implementation in class …` declaration, not from a `ZBP_` name.

## Before an ECC → S/4 transfer

Release gaps surface at activation, which is late and ugly. Run the source
objects through `abap-code-checker` and `clean-core` (same plugin) BEFORE
deploying, not after.

## Naming

Target names come from the corporate standard the TS generator uses:
`${CLAUDE_PLUGIN_ROOT}/skills/ts-generator/references/NAMING_STANDARD.md`
(an installed copy: `PLUGIN_ROOT` in the block at the top). The
`--prefix-from/--prefix-to` rule only PROPOSES; the `to:` fields in the plan are
the contract, and once a human has reviewed them nothing re-derives them.

Names that do not match the source prefix are flagged, not guessed. Names that
would exceed a type's MaxLen are flagged rather than truncated — SAP truncates
silently, and that is how a wrongly-named object reaches a system without anyone
typing it.

## Tests

`py plugins/sap-consultant/skills/sap-object-transfer/scripts/test_transfer.py`
— no SAP system, no network.
