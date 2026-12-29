#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Review copies of screenshots, stdlib only: the pictures the agent looks at.

    py review_copy.py <shots dir>

The originals stay as they are, for the Word document. Beside them, <shots>/review/<name>.png
with its long side at most 1500 px. The agent views ONLY these: a 2880 px original in the
conversation killed a session for good on 2026-12-18 (400 "image dimensions exceed max allowed
size for many-image requests: 3000 pixels", resent on every retry).

review.js does the same with sharp after capture.js and annotate.js (and tiles a very tall
page). This one is for the two Python drivers, which may run where there is no Node:
sapgui_drive.py and desktop_drive.py call write_review() after every screenshot. They capture
a window, never a long page, so a picture is only shrunk to fit, never cut. Nearest-neighbour
is enough for a copy that is read, not printed.

*.full.png (a debugging page, never viewed) is skipped.
"""
from __future__ import annotations

import re
import struct
import sys
import zlib
from pathlib import Path

MAX_SIDE = 1500
PNG_SIG = b"\x89PNG\r\n\x1a\n"


def fit(w: int, h: int, max_side: int = MAX_SIDE) -> tuple[int, int]:
    """The review size: the long side at most max_side. Rounds as review.js does (Math.round)."""
    s = min(1.0, max_side / max(w, h, 1))
    return max(1, int(w * s + 0.5)), max(1, int(h * s + 0.5))


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != PNG_SIG or len(data) < 24:
        return 0, 0
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def png_decode(data: bytes):
    """(width, height, bytes per pixel, rows) of an 8-bit RGB/RGBA, non-interlaced PNG; None
    for anything else (the caller then copies or reports)."""
    if data[:8] != PNG_SIG:
        return None
    pos, idat, hdr = 8, bytearray(), None
    while pos + 8 <= len(data):
        n = int.from_bytes(data[pos:pos + 4], "big")
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif tag == b"IDAT":
            idat += body
        elif tag == b"IEND":
            break
        pos += 12 + n
    if not hdr:
        return None
    w, h, depth, ctype, _, _, interlace = hdr
    if depth != 8 or interlace or ctype not in (2, 6):
        return None
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(bytes(idat))
    stride = w * bpp
    rows, prev = [], bytearray(stride)
    for y in range(h):
        base = y * (stride + 1)
        ftype = raw[base]
        line = bytearray(raw[base + 1:base + 1 + stride])
        if ftype == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ftype == 2:
            line = bytearray((a + b) & 0xFF for a, b in zip(line, prev))
        elif ftype == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                up_left = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, prev[i], up_left)) & 0xFF
        rows.append(line)
        prev = line
    return w, h, bpp, rows


def png_encode(w: int, h: int, bpp: int, rows) -> bytes:
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    raw = b"".join(b"\0" + bytes(r) for r in rows)
    ctype = 2 if bpp == 3 else 6
    return (PNG_SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def shrink(w: int, h: int, bpp: int, rows, nw: int, nh: int):
    """Nearest-neighbour to nw x nh."""
    xs = [min(w - 1, int((x + 0.5) * w / nw)) * bpp for x in range(nw)]
    out = []
    for y in range(nh):
        src = rows[min(h - 1, int((y + 0.5) * h / nh))]
        line = bytearray(nw * bpp)
        for k in range(bpp):
            line[k::bpp] = bytes(src[x + k] for x in xs)
        out.append(line)
    return out


def write_review(src: Path, review_dir: Path | None = None) -> tuple[int, int] | None:
    """Write <shots>/review/<name>.png for one screenshot; its size, or None when it could not
    be made (an unusual PNG over the limit: review.js makes it, or the picture is not viewed)."""
    src = Path(src)
    if src.name.endswith(".full.png"):
        return None
    review_dir = Path(review_dir) if review_dir else src.parent / "review"
    review_dir.mkdir(parents=True, exist_ok=True)
    stale = re.compile(re.escape(src.stem) + r"(-p\d+)?\.(png|jpg)")
    for old in review_dir.iterdir():                   # a .jpg or tiles left by review.js are stale
        if stale.fullmatch(old.name):
            old.unlink()
    data = src.read_bytes()
    w, h = png_size(data)
    if not w:
        return None
    nw, nh = fit(w, h)
    dest = review_dir / (src.stem + ".png")
    if (nw, nh) == (w, h):
        dest.write_bytes(data)
        return w, h
    try:
        decoded = png_decode(data)
    except (struct.error, zlib.error, ValueError, IndexError):
        decoded = None              # a damaged picture never fails the run that took it
    if not decoded:
        print(f"[REVIEW] {src.name}: {w}x{h}, a PNG this script cannot shrink -- "
              f"run node scripts/review.js on the folder before looking at it")
        return None
    dest.write_bytes(png_encode(nw, nh, decoded[2], shrink(*decoded, nw, nh)))
    return nw, nh


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if len(argv) != 1 or not Path(argv[0]).is_dir():
        print("usage: py review_copy.py <shots dir>")
        return 2
    shots = Path(argv[0])
    made = [p for p in sorted(shots.glob("*.png")) if write_review(p)]
    print(f"Review copies: {len(made)} in {shots / 'review'} (long side <= {MAX_SIDE} px) -- view only these")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
