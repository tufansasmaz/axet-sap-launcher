---
name: sap-numrange-gen
description: >
  Create a Z/Y number range object (SNRO) without SAP GUI: the object, its text, its first
  interval, and later more intervals, through one Remote-Enabled FM over SOAP-RFC that runs
  SAP's own NUMBER_RANGE_* sequence in a single call. ADT has no endpoint for number range
  objects and SAP's API is not RFC-enabled and keeps its state in function-group memory.
  `read` shows an object (read-only), `plan` shows what a create would send, `create` and
  `add-interval` need --yes; a backup before an interval is added, a read-back after.
  Use when a development needs `NUMBER_GET_NEXT` on its own object (ZND_..., a document or
  request number) and nobody wants to open SNRO. Triggers: SNRO, sayı aralığı, number range,
  NUMBER_GET_NEXT, nesne için numara aralığı, numaratör, "sayı aralığı nesnesi oluştur",
  "aralık ekle", interval, nrrangenr.
allowed-tools: Bash(python:*), Bash(py:*), Read, Write, Grep, Glob
author: "NTT DATA SAP kit"
---

# sap-numrange-gen: number range objects (SNRO) without SAP GUI

> **NTT Studio uyarlaması — onaylı RFC üretimi.** `soap_rfc.py` `sap-tcode-tmg-gen`'inki:
> parola okumaz, SAP'a kendisi gitmez. Çağrı NTT Studio'nun onaylı ADT sunucusunun `axet_rfc_uret`
> aracına gider; yalnız teknik danışman rolünde ve DEV sisteminde açık. `create` / `add-interval`
> her seferinde NTT Studio'da onay penceresi açar (nesne, paket, transport); `read` penceresiz.
> Paket ve transport'u kullanıcıya sor, tahmin etme. Çıkışlar: `approval_pending:` + 3 → kullanıcı
> onaylayınca AYNI komutu tekrar çalıştır; `REFUSED [GR_TIER]` / `[GR_ROLE]` / `[GR_APPROVAL]` + 2 →
> dur, nedeni kullanıcıya söyle. Üreteç FM'i yoksa sunucu ayrı bir kurulum penceresi açar;
> `screen-gen/scripts/bootstrap_fm.py`'yi elle ÇALIŞTIRMA.

Same generator-FM pattern as `sap-tcode-tmg-gen` and `sap-translate-gen`: ADT cannot do it, SAP's
API is there but not Remote-Enabled, so one thin wrapper FM, `ZND_FM_NUMRANGE_GEN`, is installed
once per system and called over SOAP-RFC (`/sap/bc/soap/rfc`).

> **Status: run on NS4 (DEV, 26.11.2026) for `$TMP` and for a transportable package with a request.** The first
> transportable run (the maintainer's review) answered `[OK]` and `[VERIFIED]` with the object on NO request: the
> request call (`TRINT_OBJECTS_CHECK_AND_INSERT` without a dialog) returned 0 and recorded nothing. The FM now records
> it with `RS_CORR_INSERT` (no dialog, as the view and search help generators do), proves it from E071 before the
> commit (`E_NOTONREQ` and a rollback otherwise), and `read` lists the request (`REQ|task|request`), which the
> script requires before `[VERIFIED]`.
> Create, a refused create (missing domain, existing object), add-interval and an overlapping interval (refused and
> rolled back) were run twice: on the first FM (which needed three fixes) and again after it was rewritten to return
> codes so that ATC ZZNDBS_ATC finds 0 in it (it found 53). Both rounds were checked against TADIR/TNRO/TNROT/NRIV by
> independent SELECTs. **Not measured: a released or foreign request, a warning from
> `NUMBER_RANGE_OBJECT_UPDATE`, a CREATE that fails after the TADIR entry, the SNRO screen of a created object, the
> error codes no input reached (`E_OBJCHK`, `E_TADIR`, `E_REQINS`, `E_SAVE`, `E_IVINIT`, `E_IVSAVE`, `E_LOCKED`, the two
> authorisation codes).** Say so in every report. Results: `plugins/sap-consultant/tests/sap-numrange-gen/ACCEPTANCE.md`.

## Why a wrapper FM, and why one call

| Need | Standard API | Problem (read on NS4) |
|---|---|---|
| object + text | `NUMBER_RANGE_OBJECT_UPDATE` `'I'` then `NUMBER_RANGE_OBJECT_CLOSE` | not Remote-Enabled; UPDATE only fills function-group memory (`g_tnro_act`), CLOSE does the `INSERT` into TNRO/TNROT |
| interval | `NUMBER_RANGE_INTERVAL_INIT` / `_UPDATE` / `NUMBER_RANGE_UPDATE_CLOSE` | same: memory first, DB at CLOSE |
| the dialog | `NUMBER_RANGE_OBJECT_MAINTAIN` | `CALL SCREEN 1200`: a dialog, no RFC |
| object directory + request | the dialog does it (`edit_check`) | `OBJECT_CLOSE` does not: the FM does `TR_TADIR_INTERFACE` (+ `TRINT_OBJECTS_CHECK_AND_INSERT` for a request) itself |

State lives in memory between the calls, so a wrapper has to do the whole sequence inside ONE RFC
call: lock (`ENQUEUE_ESTNRO`) -> UPDATE (checks) -> TADIR/request -> CLOSE -> interval -> `COMMIT WORK`.
Any failure ends in `ROLLBACK WORK` and `DEQUEUE_ESTNRO`: nothing is kept.

## Rules (non-negotiable)

1. **Z/Y objects only**, refused in the script and again in the FM. The name is Z/Y plus up to 9 characters.
2. **Writes TNRO/TNROT (and NRIV) only through SAP's own function modules.** The FM has no `INSERT`,
   `UPDATE`, `MODIFY` or `DELETE` of its own on a table (a test pins it). Those tables are SAP's: that
   is the point of using the API. The agent does NOT run `create`/`add-interval` itself; it writes the
   call, shows `plan`, and the consultant runs it (a skill that writes SAP's own tables is run by a person).
3. **A transportable package needs `--transport`**: ask the user, never invent one, never create one. The FM
   checks the request exists and is modifiable. The object (`R3TR NROB`) goes on that request, and the FM and the
   read-back both check E071 for it: a package without the object on its request is a failure. **Intervals
   (NRIV) are client-dependent customizing and are not put on a request**; an interval for another system
   is created there (this skill again) or transported from SNUM by hand.
4. **No change of an existing object.** `create` over an existing object stops: nothing written. v1 has
   no delete and no change of attributes; `add-interval` adds one interval and nothing else.
5. **DEV / sandbox only.** `create` and `add-interval` ask the sap-adt engine's write gate FIRST, before even
   the read; a QA/PRD tier, `ADT_READONLY` or a customer-qa workspace gets `[REFUSED]`, exit 3, nothing sent.
6. **Say that you are installing the FM** before the first use on a system: one function module, `$TMP`,
   group `ZND_FG_AUTO_GEN`, local, no transport. The script does not install it itself: it prints the exact
   command when the FM is missing.
7. **`[VERIFIED]` only after a read-back** that holds the object, its text, its package and the interval
   that was asked for. A write that answers OK and a read-back that differs is a failure.

## Install (once per system, tell the user it writes to `$TMP`)

When a call finds the FM missing, the script prints the command; by hand:
`<PLUGIN_ROOT>` is in the managed block at the top; under Claude Code it is `${CLAUDE_PLUGIN_ROOT}`.

```
py <PLUGIN_ROOT>/skills/screen-gen/scripts/bootstrap_fm.py --fm-name ZND_FM_NUMRANGE_GEN --fg-name ZND_FG_AUTO_GEN --source-file <PLUGIN_ROOT>/skills/sap-numrange-gen/bootstrap/ZND_FM_NUMRANGE_GEN.func.abap --description "Number range object generator (RFC)" --cwd <project>
```

## Use

```
# read (read-only; also the way to see what the DEV system already has)
python scripts/gen_numrange.py read --cwd . --name ZND_NRDEMO

# what a create would send; writes nothing
python scripts/gen_numrange.py plan --cwd . --name ZND_NRDEMO --domain NUMC10 \
    --short "Demo number" --long "Demo document number" --from 0000000001 --to 0999999999

# create: object + text + first interval, then read back  (the consultant runs this)
python scripts/gen_numrange.py create --cwd . --name ZND_NRDEMO --domain NUMC10 \
    --short "Demo number" --long "Demo document number" --from 0000000001 --to 0999999999 \
    --buffer 10 --package '$TMP' --yes

# one more interval later (state before is saved to tmp/backups/NUMRANGE_<obj>_<time>.txt)
python scripts/gen_numrange.py add-interval --cwd . --name ZND_NRDEMO --range 02 \
    --from 1000000000 --to 1999999999 --yes
```

- `--domain`: a domain that exists and is active, NUMC or CHAR, at most 20 long (it gives the number length;
  SNRO's "Length domain"). `--from`/`--to` are padded to that length by you; the script checks only that both
  have the same length, from <= to, 20 characters at most.
- The text is written in the calling user's logon language (`--langu` sets another one).
- `--range` two characters (`01`); `--external` makes it an external-numbering interval.
- `--buffer N` buffers N numbers in main memory (SNRO's "No. of numbers in buffer"); 0 (default) is none.
  Choose it with the development: a buffered object can skip numbers.
- `--percentage` (default 10) is SNRO's warning threshold; `--year-dependent` is SNRO's "To-year".
  An interval of a year-dependent object needs its year, `--toyear 2026` (one interval per range
  and year); an object that is not year-dependent refuses one. `read` names each interval's year.
- Exit codes: 0 ok, 1 failed, 2 nothing sent (plan, or `--yes` missing), 3 refused by the write gate.

## What v1 does not do (say it up front, do not design around it)

- No delete, no change of an existing object, no change or delete of an interval.
- No sub-objects (`SUBOBJECT` stays blank), no number range groups.
- No transport of intervals; no transaction code for the object (SE93 is `sap-tcode-tmg-gen`).
- No test of `NUMBER_GET_NEXT` itself: that CONSUMES a number and writes `NRIV-NRLEVEL`. A development's own
  unit test takes the number from a test double.

## The FM answers in codes

`ev_message` is `CODE|arg|arg`, never a sentence (ATC "strings without text elements are not translated" otherwise: the
first version had 50 of them). `gen_numrange.py` holds the words (`MESSAGES`); a code the script does not know is
printed as it is. `ev_rolled_back = X` marks a failure that was rolled back. A new FM message means a new code in both
places; `test_sap_numrange_gen.py` fails when the two lists differ.

## Gotchas learned reading NS4

- `TNRO-DOMLEN` holds a **domain name** (`NUMC10`), not a length.
- `NRIV` has the object, `INRIV` (the FM's interval row) does not: the object is a parameter of the call.
- `TNRO-BUFFER` is `X` (main memory) or `S` (local file); `NOIVBUFFER` is NUMC8.
- `NUMBER_RANGE_OBJECT_UPDATE` returns warnings in `ERRORS` and takes the object into memory after a warning only
  when `g_dialog = no` (read in the source, not measured: what `no` is in an RFC call is open). If it does not,
  CLOSE answers `object_not_initialized`. The FM surfaces the first message either way and rolls back.
- `NUMBER_RANGE_OBJECT_CLOSE` reads the package from TADIR: the FM writes TADIR first.
