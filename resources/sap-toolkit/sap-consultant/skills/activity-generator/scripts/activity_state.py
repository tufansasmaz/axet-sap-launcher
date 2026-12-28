#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""What a project keeps for activity-generator: its time-entry field settings and the
approved texts whose shape the reference examples do not show yet.

    py activity_state.py config                          # what applies here
    py activity_state.py config --limit 255 --prefix 15  # set the project's field
    py activity_state.py example list
    py activity_state.py example add --note "3 blok, yetki kontrolü" --file blocks.md

One folder per PROJECT, never the skill's own folder:

    <project root>/work/.state/activity-generator/settings.json
    <project root>/work/.state/activity-generator/EXAMPLES.json

An installed skill is a managed copy (the installer re-copies it and reports a hand-edited
one), a role agent may not edit `.axet-code/**`, and an approved text names the project's
own objects: it belongs to the project. Until 2026-11-26 the skill appended approved texts
to its own SKILL.md.

The project root is found as the kit's docs layout finds it: the nearest folder marked
`.ntt-project.yaml`, else the nearest with `.ntt-profile.yaml` or `.conn_adt`, else one
that holds docs/00-index.html, else the working folder.

Exit: 0 done, 2 bad input.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

DEFAULT_LIMIT = 175       # the field cuts at 200 (a real entry, cut mid-word); 175 leaves a margin
DEFAULT_PREFIX = 20       # "PROJ-1234:D:" and the like, typed by the consultant
PROJECT_MARKER = ".ntt-project.yaml"
SYSTEM_MARKERS = (".ntt-profile.yaml", ".conn_adt")
DOCS_INDEX = ("docs", "00-index.html")


def project_root(cwd: Path) -> Path:
    here = Path(cwd).resolve()
    chain = [here, *here.parents]
    for d in chain:
        if (d / PROJECT_MARKER).is_file():
            return d
    for d in chain:
        if any((d / m).is_file() for m in SYSTEM_MARKERS):
            return d
    for d in chain:
        if d.joinpath(*DOCS_INDEX).is_file():
            return d
    return here


def state_dir(cwd: Path) -> Path:
    return project_root(cwd) / "work" / ".state" / "activity-generator"


def _read(path: Path, empty):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def settings(cwd: Path) -> dict:
    """The field limit and prefix length that apply in this project."""
    raw = _read(state_dir(cwd) / "settings.json", {})
    out = {"limit": DEFAULT_LIMIT, "prefix": DEFAULT_PREFIX, "source": "default"}
    if not isinstance(raw, dict) or not raw:
        return out
    try:
        limit, prefix = int(raw.get("limit", DEFAULT_LIMIT)), int(raw.get("prefix", DEFAULT_PREFIX))
    except (TypeError, ValueError, AttributeError):
        return out
    if 0 <= prefix < limit:
        out.update(limit=limit, prefix=prefix, source="project")
    return out


def examples(cwd: Path) -> list[dict]:
    data = _read(state_dir(cwd) / "EXAMPLES.json", {})
    items = data.get("examples") if isinstance(data, dict) else None
    return [e for e in items or [] if isinstance(e, dict) and e.get("text")]


def add_example(cwd: Path, note: str, text: str) -> Path:
    path = state_dir(cwd) / "EXAMPLES.json"
    items = examples(cwd)
    items.append({"added": _dt.date.today().isoformat(), "note": note.strip(), "text": text.strip()})
    _write(path, {"examples": items})
    return path


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cwd", default=".", help="project folder (default: here)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("config")
    c.add_argument("--limit", type=int)
    c.add_argument("--prefix", type=int)
    e = sub.add_parser("example")
    esub = e.add_subparsers(dest="action", required=True)
    esub.add_parser("list")
    a = esub.add_parser("add")
    a.add_argument("--note", required=True, help="what this shape adds that the examples lack")
    a.add_argument("--file", required=True, help="the approved blocks, as shown")
    args = ap.parse_args(argv)
    cwd = Path(args.cwd)

    if args.cmd == "config":
        if args.limit is not None or args.prefix is not None:
            cur = settings(cwd)
            limit = args.limit if args.limit is not None else cur["limit"]
            prefix = args.prefix if args.prefix is not None else cur["prefix"]
            if not (0 <= prefix < limit):
                print(f"[FAIL] prefix {prefix} must be at least 0 and below the limit {limit}")
                return 2
            _write(state_dir(cwd) / "settings.json", {"limit": limit, "prefix": prefix})
        s = settings(cwd)
        print(f"limit {s['limit']}, prefix {s['prefix']}, text budget {s['limit'] - s['prefix']} "
              f"({s['source']}; {state_dir(cwd)})")
        return 0

    if args.action == "list":
        items = examples(cwd)
        if not items:
            print("No approved examples kept for this project yet; references/EXAMPLES.md applies.")
        for n, item in enumerate(items, 1):
            print(f"--- {n}. {item.get('note', '')} ({item.get('added', '')})\n{item['text']}\n")
        return 0

    try:
        text = Path(args.file).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"[FAIL] cannot read {args.file}: {exc.strerror or exc}")
        return 2
    if not text.strip() or not args.note.strip():
        print("[FAIL] an example needs its text and a note saying what is new in it")
        return 2
    path = add_example(cwd, args.note, text)
    print(f"[OK] kept as example {len(examples(cwd))} -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
