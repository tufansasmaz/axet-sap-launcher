# Clean Core Checker API Reference

`scripts/clean_core_checker.py` — command line and Python. Both return the same
result; the command line prints it as text or, with `--json`, as the dict below.

## Command line

```bash
py clean_core_checker.py OBJ [OBJ ...] [--system-type T] [--version V | --s4core R --sp N] [--level L] [--json]
```

| option | values | default |
|---|---|---|
| `--system-type` | `public_cloud`, `btp`, `private_cloud`, `on_premise` | `public_cloud` |
| `--version` | `latest`, or a repository release such as `2023_3` (private_cloud / on_premise only) | `latest` |
| `--s4core` + `--sp` | S4CORE release (107, 108, 109) and support package, instead of `--version` | — |
| `--level` | highest acceptable Clean Core level, `A`–`D` | `A` |

Objects may be separated by spaces or commas; a leading word `compliance` is ignored.

**Exit code:** `0` every object verified · `3` at least one not verified (the
report is still complete) · `2` the request was wrong (unknown target, a release the
index has no list for, no objects).

```
Clean Core check
============================================================
Source: index -- SAP Cloudification Repository @ c6ab2158eb36 (2026-11-18), bundled with the kit
Target: private_cloud / 2023_3 / level B
Objects: 5 -- allowed 2, not allowed 2, not verified 1; verified 4/5

  MARA: NOT ALLOWED (TABL, level C, notToBeReleased) [index]
    Successors: I_PRODUCT, I_PRODUCTQM, I_PRODUCTSALES ... and 2 more
  EKKO: NOT ALLOWED (TABL, level C, notToBeReleased) [index]
    Successors: I_PURCHASEORDERAPI01
  CL_GUI_ALV_GRID: ALLOWED (CLAS, level B, classicAPI) [index]
    not in this release list; level from SAP's classification file
  SAP_WAPI_START_WORKFLOW: ALLOWED (FUNC, level B, classicAPI) [index]
  MBEW: NOT VERIFIED [index]
    SAP's repository has no entry for this object on this target
```

The **Source** line is `index -- ...` (the bundled release index and its SAP commit).
Without a readable index it is `NO INDEX -- ... The kit installation is incomplete: update
the kit ...`, every object is `NOT VERIFIED [none]` and the run adds *"Nothing below is
verified."* When the release list and the classification disagree, the object's lines
add both answers:

```
  BAPI_GOODSMVT_CREATE: NOT ALLOWED (FUNC, level C, notToBeReleased) [index]
    the files disagree -- objectReleaseInfo_PCELatest.json: notToBeReleased (C), objectClassifications_SAP.json: classicAPI (B); the stricter (C) decides
    release list (objectReleaseInfo_PCELatest.json): notToBeReleased, level C
    classification (objectClassifications_SAP.json): classicAPI, level B
```

## Alternatives

```bash
py clean_core_checker.py alternative BAPI_GOODSMVT_CREATE [--json] [target options]
```

Without a target it reads the public-cloud and the private-cloud `latest` lists; with
one (`--profile`, `--s4core/--sp`, ...) only that list, and it adds the object's own
decision as `check`. JSON:

```python
{"object": "BAPI_GOODSMVT_CREATE", "status": "sap_named",   # | inferred_only | none_named | unknown
 "known": True, "object_type": "FUNC", "function_group": "MB_BUS2017", "component": "MM-IM",
 "facts": [{"target": "public_cloud / latest", "known": True, "state": "notToBeReleased",
            "level": "C", "origin": "release list"}],
 "sap_named": [{"object": "I_MATERIALDOCUMENTTP", "object_type": "BDEF",
                "label": "SAP-named successor", "targets": ["public_cloud / latest"]}],
 "successor_concepts": [],
 "inferred": [{"object": "...", "label": "sibling candidate -- INFERRED ...", "via": ["<other FM>"],
               "function_group": "...", "targets": ["..."]}],
 "note": "...not the OData service...", "exit_code": 0, "source": {"mode": "index", "text": "..."}}
```

Exit `0` the object is known, `3` it is unknown (or the index is missing), `2` usage.

`--words "<business words>"` adds `keyword_words`, `keyword_candidates` (up to 5 rows in
the `search` shape below) and `keyword_note`. The search runs only when SAP names no
successor; otherwise `keyword_candidates` is empty and the note says so.

## Search

```bash
py clean_core_checker.py search "<words>" [--type api|cds|badi] [--limit N] [--json]
```

Reads `scripts/data/hub.db`, the public SAP Business Accelerator Hub listing (APIs, CDS
views, BAdIs; built by `scripts/sync_clean_core_hub.py`, refreshed on the release cycle,
SAP's terms of use apply). Order: exact name, then FTS5 matches of all the words (bm25:
name, then display name, then description), then, when none match all, matches of
some, labelled so. Within each tier: deprecated and decommissioned last, and before
relevance a name that looks like an S/4HANA artifact first (`API_*`, `OP_API_*`,
`CE_API_*`, `*_SRV`, `*_SRV_0001`, `CE_/OP_*_0001`; CDS `I_*`, `C_*`, `R_*`, `A_*`,
`PCE_I_*` -- `S4_NAMES` in `hub_search.py`), a plain tie-break so Ariba / Business
Network APIs that share the words do not outrank it. A sqlite without FTS5 answers
through LIKE (`engine: "like"`). JSON:

```python
{"words": "sales order", "engine": "fts5", "error": "", "terms": "https://...", "exit_code": 0,
 "results": [{"type": "API", "name": "API_SALES_ORDER_SRV", "display": "Sales Order (A2X)",
              "subtype": "ODATA", "version": "1.0.0", "state": "ACTIVE", "modified": "2026-10-30",
              "description": "...", "match": "exact name" | "all words" | "some words",
              "label": "keyword candidate -- ... NOT a successor SAP named, NOT a release-status answer"}]}
```

Exit `0` something matched, `3` nothing matched or the catalog is missing (`error`
says which; the text says the kit install is incomplete), `2` usage.
`CLEAN_CORE_HUB=<path>` points at another copy.

## Python

```python
from clean_core_checker import check_compliance, get_object_details, get_successor, TargetError

run = check_compliance(["MARA", "EKKO"], system_type="private_cloud", s4core="108", sp="3", level="B")
```

`check_compliance(object_names, system_type=None, version=None, level=None, s4core=None, sp=None, profile=None)`
raises `TargetError` for a request it cannot answer as asked, and otherwise returns:

```python
{
  "source": {"mode": "index" | "none", "endpoint": "", "date": "2026-11-18", "text": "...",
             "index": {...},             # commit, commit_date, built -- mode index
             "error": "..."},            # why the index could not be read -- mode none
  "target": {"system_type": "private_cloud", "version": "2023_3", "level": "B"},
  "target_is_default": False,       # True -> answered for public cloud, see "warnings"
  "all_verified": False,
  "exit_code": 3,
  "counts": {"allowed": 2, "not_allowed": 2, "not_verified": 1, "total": 5, "verified": 4},
  "warnings": [],
  "results": [                      # every requested object, in the order given
    {"object": "MARA", "verdict": "not_allowed", "verified": True, "source": "index",
     "object_type": "TABL", "level": "C", "state": "notToBeReleased",
     "successors": [{"object": "I_PRODUCT", "object_type": "CDS_STOB"}], "note": "",
     "answers": [{"file": "objectReleaseInfo_PCE2023_3.json", "kind": "release list",
                  "state": "notToBeReleased", "level": "C"}],
     "conflict": False},              # answers/conflict: when the repository holds the object
  ],
}
```

- `verdict` — `allowed`, `not_allowed` or `not_verified`.
- `verified` — `True` only when SAP's repository, through the index, answered for
  exactly the requested target. A caller that writes a release status into a document
  tests this.
- `source` per object — `index`, or `none` when the index could not be read.
- `answers` — each file that holds the object with its state and level. `conflict` is
  true when the files really disagree (one says not-an-API -- `notToBeReleased`, `noAPI`,
  `deprecated` -- the other that it is); then `level`, `state` and the decision are the
  stricter answer's. `released` with `classicAPI` is no conflict: level A, `conflict`
  false, both answers kept.

`get_object_details(name, **target)` returns one object's entry plus `source_text` and
`target`. `get_successor(name, **target)` returns the first successor as
`{"object", "object_type", "verified", "source"}`, or `None`.

## The index

`scripts/data/release.db` (SQLite, about 6 MB) with `_meta.json` beside it: SAP's
Cloudification Repository at one commit, every release list (public cloud, BTP, each
private-cloud FPS and `latest`) and the classification file. Built by the maintainer
script `scripts/sync_clean_core_index.py` in the kit's repository, refreshed on the
release cycle; nothing is fetched on a consultant's machine. Levels: the target's
release list (`released` A, `deprecated` D, `notToBeReleased` and any other state C) and,
on private cloud and on-premise only, the classification (`classicAPI` B, `noAPI` D);
when both hold the object and disagree the stricter decides, except `released` with
`classicAPI`, which is A. A name that is two object types answers
with the stricter; `TYPE:NAME` chooses.
`CLEAN_CORE_INDEX=<path>` points one run (or one project's shell) at another copy.

## Documentation Links

- [SAP Cloudification Repository](https://github.com/SAP/abap-atc-cr-cv-s4hc)
