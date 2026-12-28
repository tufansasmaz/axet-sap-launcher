#!/usr/bin/env python3
"""Repair sources an older extract wrote with a blank line after every line.

Before 2026-12-15 (fd3bb2bf) extract wrote SAP's CRLF source with Path.write_text on
Windows, which made each line end CR CR LF; rename's universal-newline read then saw
two line breaks there, so every file in payload/ and out/ carried an empty line after
each line (DAD zpp_007: a 14-line group main program arrived as 28). Deploying such a
file writes that shape to the target.

Re-extracting and renaming fixes it, but rename rewrites out/ and so drops any edit
made there by hand. This repairs the files where they are, so those edits survive:

    py transfer_normalize.py --plan .transfer/zrea/plan.yaml            # dry run
    py transfer_normalize.py --plan .transfer/zrea/plan.yaml --apply    # write
    py transfer_normalize.py --dir .transfer/zrea/out [--apply]         # one folder

A file is repaired only when it has the damage exactly: two lines or more, EVERY
even-numbered line empty, and a blank last line (the damage doubled the final line
break too; a source that merely alternates code and blank lines does not end in one,
and is reported, not changed). Then the odd lines are kept, which gives SAP's lines
back byte for byte (a blank line of the source arrived as two and comes back as one).

A file that is not an exact match but where half or more of its code lines are
followed by a blank one (doubled regions with lines typed in later) is reported as
"mixed pattern" and never changed: repair it by hand. Any other file is left as it
is; if it only carries CR line endings, those become LF and it is reported apart. Nothing is deleted: --apply first copies every
file it changes under <dir>/.normalize-backup/<UTC>/.

Exit 0 = nothing to change, or changes applied. Exit 1 = a dry run that would change
something. Exit 2 = error. ASCII output only (cp1252 console).
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

# A Turkish path or file name reaches print() through a variable; on a cp1254 console
# that would kill the run after the work is done (see scripts/test_skill_scripts.py).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# The files extract and rename write as source or object XML; descriptions.json and
# the reports are written by this kit in one piece and never carried the damage.
SOURCE_SUFFIXES = (".src", ".xml", ".abap")
BACKUP_DIR = ".normalize-backup"

REPAIR = "repair"
ENDINGS = "endings"
UNCHANGED = "unchanged"
AMBIGUOUS = "ambiguous"
MIXED = "mixed"

# A file that is not an exact match but where at least this share of its code lines
# is followed by an empty line: doubled regions with lines typed in afterwards (a peer
# found 30 such files among 140 hand-repaired ones, 2026-12-16). Too uncertain to
# repair, too likely damaged to pass in silence. A normal ABAP source stays far below.
MIXED_SHARE = 0.5
MIXED_MIN_LINES = 4


def classify(raw: bytes) -> tuple[str, bytes, int, int]:
    """(kind, new bytes, lines before, lines after) for one file's bytes."""
    text = raw.decode("utf-8")
    lf = text.replace("\r\n", "\n").replace("\r", "\n")
    body = lf[:-1] if lf.endswith("\n") else lf
    lines = body.split("\n")
    if len(lines) >= 2 and all(line == "" for line in lines[1::2]):
        kept = lines[0::2]
        if len(lines) % 2 == 0:
            # The damage doubles the last line break too, so a damaged file ends in a
            # blank line. A source that merely alternates code and blank lines does not,
            # which is what keeps a second run from cutting it in half.
            new = "\n".join(kept) + ("\n" if lf.endswith("\n") else "")
            return REPAIR, new.encode("utf-8"), len(lines), len(kept)
        return AMBIGUOUS, raw, len(lines), len(lines)
    code = [i for i, line in enumerate(lines[:-1]) if line != ""]
    if len(code) >= MIXED_MIN_LINES:
        doubled = sum(1 for i in code if lines[i + 1] == "")
        if doubled >= MIXED_SHARE * len(code):
            return MIXED, raw, len(lines), len(lines)
    if "\r" in text:
        return ENDINGS, lf.encode("utf-8"), len(lines), len(lines)
    return UNCHANGED, raw, len(lines), len(lines)


def source_files(folder: Path):
    for f in sorted(folder.rglob("*")):
        if f.is_file() and f.suffix.lower() in SOURCE_SUFFIXES \
                and BACKUP_DIR not in f.relative_to(folder).parts:
            yield f


def normalize(folder: Path, apply: bool, stamp: str) -> tuple[int, int, int, int]:
    """Report (and with apply, fix) every source file under folder.

    Returns (repaired, endings only, errors, mixed)."""
    repaired = endings = errors = mixed = 0
    backup = folder / BACKUP_DIR / stamp
    for f in source_files(folder):
        rel = f.relative_to(folder).as_posix()
        try:
            kind, new, before, after = classify(f.read_bytes())
        except (OSError, UnicodeDecodeError) as exc:
            errors += 1
            print("  [ERROR] %s: %s" % (rel, type(exc).__name__))
            continue
        if kind == UNCHANGED:
            continue
        if kind == AMBIGUOUS:
            print("  left as is %s: every other line is blank but the file does not end in "
                  "one, so it may be the source itself -- compare with SAP by hand" % rel)
            continue
        if kind == MIXED:
            mixed += 1
            print("  mixed pattern %s: many lines are followed by a blank one, but not all "
                  "-- not changed; remove the doubled blank lines by hand" % rel)
            continue
        verb = "repaired" if apply else "would repair"
        if kind == REPAIR:
            repaired += 1
            print("  %s %s: %d -> %d lines" % (verb, rel, before, after))
        else:
            endings += 1
            print("  %s %s: line endings only (CR -> LF)" % ("fixed" if apply else "would fix", rel))
        if apply:
            dst = backup / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            f.write_bytes(new)
    return repaired, endings, errors, mixed


def folders(args) -> list[Path]:
    if args.dir:
        return [Path(args.dir).resolve()]
    base = Path(args.plan).resolve().parent
    return [d for d in (base / "payload", base / "out") if d.is_dir()]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--plan", help="plan.yaml: repairs payload/ and out/ beside it")
    where.add_argument("--dir", help="one folder, searched recursively")
    ap.add_argument("--apply", action="store_true",
                    help="write the repairs (default: report only)")
    args = ap.parse_args()

    dirs = folders(args)
    if not dirs:
        print("[FAIL] no payload/ or out/ folder beside %s" % args.plan)
        sys.exit(2)
    missing = [d for d in dirs if not d.is_dir()]
    if missing:
        print("[FAIL] not a folder: %s" % missing[0])
        sys.exit(2)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    total_r = total_e = total_x = total_m = 0
    for d in dirs:
        print("NORMALIZE %s%s" % (d, "" if args.apply else "  (dry run)"))
        r, e, x, m = normalize(d, args.apply, stamp)
        total_r, total_e, total_x, total_m = total_r + r, total_e + e, total_x + x, total_m + m
        if args.apply and (r or e):
            print("  backup: %s" % (d / BACKUP_DIR / stamp))
    print("%d file(s) with a blank line after every line, %d with CR line endings only, "
          "%d mixed (by hand), %d unreadable" % (total_r, total_e, total_m, total_x))
    if total_x:
        sys.exit(2)
    if not args.apply and (total_r or total_e):
        print("dry run: nothing written. Re-run with --apply, then deploy.")
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
