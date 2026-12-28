#!/usr/bin/env python3
"""Join a blueprint's part files into the one Markdown document.

    py merge_parts.py <parts folder> <output .md>

The parts (`00-...md`, `01-purpose.md`, `10-...md`, ...) are written one chapter at a
time; this joins them in file-name order, UTF-8 in and out, one blank line between
parts. It exists so the agent neither re-types a long document through the file tool
nor builds a shell pipeline for it. Exit 1: no folder, no parts, or an empty part.
"""
from __future__ import annotations

import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def merge(parts_dir: Path, out: Path) -> tuple[int, int]:
    """Write `out` from the parts of `parts_dir`; return (parts, lines)."""
    if not parts_dir.is_dir():
        raise SystemExit(f"ERROR: parts folder not found: {parts_dir}")
    parts = sorted(p for p in parts_dir.glob("*.md") if p.resolve() != out.resolve())
    if not parts:
        raise SystemExit(f"ERROR: no .md parts in {parts_dir}")
    texts = []
    for part in parts:
        text = part.read_text(encoding="utf-8-sig").strip("\n")
        if not text.strip():
            raise SystemExit(f"ERROR: empty part, nothing written: {part.name}")
        texts.append(text)
    merged = "\n\n".join(texts) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(merged, encoding="utf-8", newline="\n")
    return len(parts), merged.count("\n")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("Usage: py merge_parts.py <parts folder> <output .md>")
        return 2
    count, lines = merge(Path(argv[1]), Path(argv[2]))
    print(f"[OK] {count} parts, {lines} lines -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
