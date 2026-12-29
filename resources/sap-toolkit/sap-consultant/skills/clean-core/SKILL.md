---
name: clean-core
description: Check ABAP Cloud Clean Core compliance and release status for SAP objects, for a given SAP product and release (public cloud, BTP, Private Cloud / on-premise by S4CORE release) and for the project's Clean Core profile (public, s4-strict, s4-balanced, s4-legacy, ecc). Use when verifying if objects like MARA, BSEG, CL_GUI_ALV_GRID are allowed on this project, finding the successor of a not-released SAP object or the RAP/OData alternative of a BAPI, or asking what a project's Clean Core profile permits.
version: 1.5.0
author: Claude Code
---

# ABAP Cloud Clean Core Checker

Answers, for a list of standard SAP objects: may this be used at this Clean Core
level, **on this product and release** — and says where the answer came from.

## The project's profile decides

A level is SAP's statement about an object. What the **project** does with it — use it,
use it with a written reason, list it, refuse it — is the project's **Clean Core
profile**, one line in the brief's front matter (`clean_core: s4-balanced`). The five
profiles, what each permits per level and per extension technique, the wording a
document uses for each decision, and what to do when the brief has no profile:
**[references/PROFILES.md](references/PROFILES.md)**. It is the single source for
`ts-generator`, `fs-generator`, `abap-code-review`, `abap-code-checker` and
`spec-reviewer`.

When the brief names a profile, call the checker with `--profile` instead of `--level`:

```bash
py <SCRIPTS_DIR>/clean_core_checker.py MARA EKKO BAPI_PO_CREATE1 --profile s4-balanced --s4core 109 --sp 1 --json
py <SCRIPTS_DIR>/clean_core_checker.py I_PRODUCT CL_SALV_TABLE --profile public --json
```

Each result then carries `decision` (`free`, `reason`, `approval`, `note`, `forbidden`,
`no_new`, `blocked`, `unverified`, `not_measured`) next to `verdict` and `verified`.
`--list-profiles` prints the table as JSON. A profile that does not fit the product
(`s4-legacy` with `--system-type public_cloud`) is refused, exit 2. On `ecc` nothing is
asked and nothing is claimed: SAP publishes no release list for ECC.

A **Public Cloud** project changes more than the object list:
[references/PUBLIC_CLOUD.md](references/PUBLIC_CLOUD.md).

## Data source

One: **the bundled index** (`<SCRIPTS_DIR>/data/release.db`, `_meta.json` beside it),
SAP's official **Cloudification Repository**
([github.com/SAP/abap-atc-cr-cv-s4hc](https://github.com/SAP/abap-atc-cr-cv-s4hc),
Apache-2.0) at one commit — every release list and the classification file. Nothing is
sent anywhere; there is no network call.

The index is refreshed with the kit, never on this machine. A run more than 120 days past
its SAP commit says so in a warning; it still answers. When the file is **missing or
unreadable**, the kit install is incomplete: the run says so (`NO INDEX ...`), verifies
nothing, and the fix is to update the kit — never to answer from memory.

## Running it

The script is `<SCRIPTS_DIR>/clean_core_checker.py` (materialized installs name
`SCRIPTS_DIR` in a preamble at the top of this file; in a Claude Code plugin install it
is `${CLAUDE_PLUGIN_ROOT}/skills/clean-core/scripts`). One call for the whole list:

```bash
py <SCRIPTS_DIR>/clean_core_checker.py MARA EKKO SAP_WAPI_START_WORKFLOW
py <SCRIPTS_DIR>/clean_core_checker.py MARA,EKKO --system-type private_cloud --s4core 108 --sp 3
py <SCRIPTS_DIR>/clean_core_checker.py MARA --system-type private_cloud --version 2023_3 --level B --json
```

Reviewing code rather than a list of names: save the source to `.tmp/` and add
`--from-source <file>` -- it reads the tables, function modules and classes the code refers to
statically. A dynamic `FROM (lv_tab)` or `CALL FUNCTION lv_fm` is not seen, nor is a direct write to a
standard table (`abap-code-checker` finds it, rule R014); say so in the report.

**Always pass the project's target** when a brief names one. Read it from the brief's
target platform: `--system-type` is `public_cloud`, `btp`, `private_cloud` or
`on_premise`; for the last two, `--s4core <release> --sp <support package>` (107 =
S/4HANA 2022, 108 = 2023, 109 = 2025) or `--version 2023_3` directly; `--profile` is
the brief's `clean_core` line, and without one `--level` is the highest acceptable Clean
Core level (default A = released APIs only). Without a target
the answer is for **S/4HANA Cloud Public Edition** and the output says so — that answer
does not hold for a Private Cloud or on-premise project. A release the index has no
list for is refused with the list it does have (exit 2) — pick the highest one not
above the system's support package.

## Reading the answer

Every object asked for appears, with one of three verdicts:

| verdict | meaning |
|---|---|
| `ALLOWED` | the repository puts it at or below the target level |
| `NOT ALLOWED` | the repository puts it above the target level; successors listed when SAP names any |
| `NOT VERIFIED` | the repository has no entry for it on this target, or the index is missing — it is **unknown**, not allowed |

Each run prints its **Source** line — `index` with SAP's commit and its date, or
`NO INDEX` — and its **Target** line.

On Private Cloud and on-premise two files speak about an object: the release list of the
release, and the classification file (`classicAPI` = B, `noAPI` = D). When **both** hold
it and disagree — `BAPI_GOODSMVT_CREATE` is `notToBeReleased` (C) in the list and
`classicAPI` (B) in the classification — the run shows both, each with its file, and the
**stricter one decides** the verdict and the profile's decision. `released` in the list
with `classicAPI` in the classification is **not** a disagreement — a released object is
usable in classic ABAP too — so it is level A; both answers are still shown, with a note.
When only one holds it,
that one answers and the run names the list that did not (`not in
objectReleaseInfo_PCELatest.json; level from objectClassifications_SAP.json`). Public
Cloud and BTP read their release list only.

**For callers** (ts-generator, fs-generator, abap-code-checker): an object is verified
only when its `verified` field is `true` (JSON) — i.e. SAP's repository, through the
index, answered for exactly this target. In a document the source reads e.g.
*SAP Cloudification Repository, 2026-11-18 (kit index)*. The exit code summarizes the run: **0** every object
verified, **3** at least one not verified (the report is complete either way), **2**
the request was wrong (unknown target, no objects). Anything not verified goes into a
document as *Doğrulanamadı*, never as a release claim.

## Finding the alternative

```bash
py <SCRIPTS_DIR>/clean_core_checker.py alternative BAPI_GOODSMVT_CREATE
py <SCRIPTS_DIR>/clean_core_checker.py alternative BAPI_PO_CREATE1 --profile s4-balanced --s4core 108 --sp 3 --json
```

It lists what replaces one table, BAPI, FM or class, in three kinds that are never mixed:

| kind | what it is | how it is written |
|---|---|---|
| `SAP-named` | the successor SAP's repository names **for this object** | as SAP's successor |
| `inferred` | a successor SAP names for **another FM of the same function group** | *aday — aynı fonksiyon grubundan çıkarım, SAP teyidi yok*; never as SAP's successor |
| `unknown` | no entry on the lists asked | *Doğrulanamadı*; never "allowed", never "no alternative" |
| `keyword candidate` | only with `--words "<business words>"` and only when SAP names no successor: up to 5 hub artifacts whose name or text matches | *aday — anahtar kelime eşleşmesi, SAP ikame demiyor*; check it like any object |

SAP names the RAP object (`BDEF`, CDS), not the OData service. A service name goes into
a document only when it was looked up (the hub search below, the system's service
bindings); never derive one from the object name.

## Searching the hub catalog

```bash
py <SCRIPTS_DIR>/clean_core_checker.py search "sales order" --type api
py <SCRIPTS_DIR>/clean_core_checker.py search "business partner address" --type badi --limit 5
```

Searches the bundled copy of the public SAP Business Accelerator Hub catalog
(`<SCRIPTS_DIR>/data/hub.db`: APIs, CDS views, BAdIs) by name, display name and
description. Ranking: exact name, then all the words, then some; within each, a name
that looks like an S/4HANA artifact (`API_*`, `*_SRV`, `CE_/OP_*_0001`, CDS `I_*`, `C_*`...)
comes before the rest, and deprecated artifacts come last. Every row is a **keyword candidate** — the words
match, nothing more. It is not a successor SAP named and not a release status: the
`State` column is the hub's word. Before a candidate goes into a document, run it
through the ordinary check with the project's profile.

## Proposing an alternative

At the start of any new development that touches a standard object — a TS or FS, an
enhancement, a fix that reaches a new table or BAPI — check the objects with the
project's profile. A TS or FS naming an old object does not change the answer; the
profile does.

- **A table gets one recommendation.** When its decision is anything but `free` or
  `note`, write the design on the SAP-named successor and say so; the only open point
  is whether that waits for a review (`reason`, `approval`, `blocked`). No "keep the
  table or switch" menu. `free` / `note`: carry on, and list it.
- **A BAPI, FM, class or interface gets two options when SAP names a successor**, even
  when its own decision is `free`: (A) the classic object with its decision, (B) the
  successor with the concrete name `alternative` printed. On `public` and `s4-strict` B
  is the recommended one; on `s4-balanced` and `s4-legacy` B may be recommended and A
  stays a real option. **The human chooses**; never pick for them, never drop A.
- **An inferred candidate** is offered only under its label, as something to check —
  never as option B on its own authority.
- **No successor named** (`none_named`): no question; the object's own decision stands.
- **Unknown**: no recommendation; say it is not verified and leave it to the human.
- Close the turn with one line: *Clean Core kontrolü: N nesne, M karar bekliyor.*
- Z/Y objects are the project's own and out of scope; a dynamic `FROM (lv_tab)` or
  `CALL FUNCTION lv_fm` is not seen — say so.

## Clean Core levels (as the repository states them)

| Level | Typical state | Meaning |
|---|---|---|
| **A** | `released` | released API — usable in ABAP Cloud |
| **B** | `classicAPI` | classic API — allowed on Private Cloud / on-premise, not in ABAP Cloud |
| **C** | `notToBeReleased`, internal | not an API; read through the successor where one exists |
| **D** | `deprecated`, `noAPI` | do not use |

## Reference Documentation

| Topic | Reference |
|-------|-----------|
| **Profiles** | [references/PROFILES.md](references/PROFILES.md) — what a project does with each level; the single source for the document skills |
| **Public Cloud** | [references/PUBLIC_CLOUD.md](references/PUBLIC_CLOUD.md) — what replaces reports, Dynpros, exits and transports on `public` |
| **Clean Core Levels** | [references/CLEAN_CORE_LEVELS.md](references/CLEAN_CORE_LEVELS.md) |
| **Common Replacements** | [references/COMMON_REPLACEMENTS.md](references/COMMON_REPLACEMENTS.md) — worked examples; the successor the checker returns wins |
| **CDS in place of a table read** | [references/CDS_SUCCESSORS.md](references/CDS_SUCCESSORS.md) — AUSP, INOB, TCURC/TCURT, JEST: contract, access control, what a switch changes |
| **API Reference** | [references/API_REFERENCE.md](references/API_REFERENCE.md) |
| **Writing standard data** | [references/WRITE_API.md](references/WRITE_API.md) — which API to write a standard business object with, in which order, and what each step must prove |
