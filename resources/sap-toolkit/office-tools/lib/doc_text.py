#!/usr/bin/env python3
"""A Word or Excel document -> plain text an agent or a script can read, attachments included.

    py doc_text.py <file> --out <file.txt>     the text, UTF-8, into a file (the console is cp1252)
    py doc_text.py <file>                      the text on stdout (UTF-8)
    py doc_text.py <file> --list               only what the document carries: attachments, pictures (ASCII)
    py doc_text.py <file> --no-attachments     the body only

Reads .docx/.docm/.dotx, .xlsx/.xlsm, .html/.htm/.mht and .md/.txt/.csv. Standard library only.

A .docx becomes '## ' headings, '| a | b |' table rows, '[RESİM]' where a picture sits (its content
is not read) and the text in text boxes and SmartArt. What Word EMBEDS -- an HTML screen mock-up
packed as an OLE "Package" object (word/embeddings/oleObject*.bin, the file inside its
\\x01Ole10Native stream), an Excel field list (word/embeddings/*.xlsx), a nested Word file, an
altChunk -- is marked where it sits ('[EK 2: maket.html]') and its text follows under '# Ekler',
one '## Ek <n>: <name> (<kind>)' each: HTML as its labels, fields (name, placeholder, value),
buttons, table cells and select options; a workbook as one '| ... |' row per line per sheet,
capped; a type this file cannot read as one line naming it, so the reader knows it exists.
A broken attachment is reported in the text and never fails the read.

Why (2026-11-20): of 97 FS .docx on one customer project, 42 carried attachments (55 HTML
mock-ups, 6 workbooks) and every kit reader dropped them, so an evaluation called the content
missing and a developer building from the TS never saw the screens.

The master is plugins/office-tools/lib/doc_text.py. scripts/sync_doc_text.py copies it, byte for
byte, into every skill that reads a document (a skill reaches aXet.code as loose files and cannot
import another plugin's lib); scripts/test_doc_text.py holds the copies equal. Change it HERE.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import email
import io
import json
import posixpath
import re
import struct
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

# Bump on any change to what the text looks like: fs-readiness keys its cache on this file.
READER_VERSION = "2026-11-20.1"

ATTACHMENTS_HEADING = "# Ekler"   # everything after this line is attachment text
PICTURE = "[RESİM]"
MAX_DEPTH = 3                      # a docx inside a docx inside a docx: deeper is not read
MAX_ATTACH_CHARS = 60_000          # one attachment's text
MAX_TOTAL_ATTACH_CHARS = 400_000   # all of them together
MAX_SHEET_ROWS = 400
MAX_COLS = 40
MAX_CELL = 400

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_O = "urn:schemas-microsoft-com:office:office"
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_PR = "http://schemas.openxmlformats.org/package/2006/relationships"
_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"


def _w(tag: str) -> str:
    return f"{{{_W}}}{tag}"


T, TAB, BR, CR, P, TBL, TR, TC, SDT, SDTC = (_w(x) for x in ("t", "tab", "br", "cr", "p", "tbl", "tr", "tc",
                                                            "sdt", "sdtContent"))
DRAWING, PICT, OBJECT, ALTCHUNK = _w("drawing"), _w("pict"), _w("object"), _w("altChunk")
FALLBACK = f"{{{_MC}}}Fallback"
OLEOBJ = f"{{{_O}}}OLEObject"
RID = f"{{{_R}}}id"
DGM_RELIDS = f"{{{_DGM}}}relIds"
CFB_SIG = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
TEXT_EXT = {".txt", ".csv", ".xml", ".json", ".sql", ".abap", ".md", ".log", ".ini", ".yaml", ".yml"}


# ------------------------------------------------------------------ small helpers

def _flat(s: str) -> str:
    return " ".join(s.split())


def _cap(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n[... metin {limit} karakterde kesildi, {len(text) - limit} karakter daha var]"


def _decode(data: bytes, hint: str = "") -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    for enc in ([hint] if hint else []) + ["utf-8"]:
        try:
            return data.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("cp1254", "replace")          # a Turkish Windows editor's default


def _rels(z: zipfile.ZipFile, rels_path: str, base: str) -> dict[str, tuple[str, str]]:
    """Relationship id -> (type's last word, package path)."""
    try:
        root = ET.fromstring(z.read(rels_path))
    except (KeyError, ET.ParseError):
        return {}
    out = {}
    for r in root.iter(f"{{{_PR}}}Relationship"):
        if r.get("TargetMode") == "External":
            continue
        target = r.get("Target", "")
        path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(base, target))
        out[r.get("Id", "")] = (r.get("Type", "").rsplit("/", 1)[-1], path)
    return out


# ------------------------------------------------------------------ OLE compound file (stdlib)

def cfb_streams(data: bytes) -> dict[str, bytes]:
    """Every stream of an OLE compound file (the format of oleObject*.bin), by name. A minimal
    reader of [MS-CFB]: enough for an embedded object, no write, no red-black tree walk."""
    if not data.startswith(CFB_SIG) or len(data) < 512:
        raise ValueError("not an OLE compound file")
    u32 = lambda off: struct.unpack_from("<I", data, off)[0]  # noqa: E731
    ssz = 1 << struct.unpack_from("<H", data, 0x1E)[0]
    msz = 1 << struct.unpack_from("<H", data, 0x20)[0]
    if ssz not in (512, 4096) or msz != 64:
        raise ValueError("unexpected sector size")
    n_sectors = (len(data) - ssz) // ssz + 1
    end, free = 0xFFFFFFFE, 0xFFFFFFFF

    def sector(i: int) -> bytes:
        if i >= n_sectors:
            raise ValueError("sector out of range")
        return data[ssz + i * ssz: ssz + (i + 1) * ssz]

    fat_sectors = [u32(0x4C + 4 * k) for k in range(109)]
    nxt, guard = u32(0x44), 0
    while nxt not in (end, free) and guard < n_sectors:
        block = sector(nxt)
        fat_sectors += list(struct.unpack_from(f"<{ssz // 4 - 1}I", block))
        nxt, guard = struct.unpack_from("<I", block, ssz - 4)[0], guard + 1
    fat: list[int] = []
    for s in fat_sectors[: u32(0x2C)]:
        if s not in (end, free):
            fat += struct.unpack(f"<{ssz // 4}I", sector(s))

    def chain(start: int, table: list[int]) -> list[int]:
        out, seen = [], set()
        while start not in (end, free) and start < len(table):
            if start in seen:
                raise ValueError("loop in the sector chain")
            seen.add(start)
            out.append(start)
            start = table[start]
        return out

    directory = b"".join(sector(s) for s in chain(u32(0x30), fat))
    entries = []
    for off in range(0, len(directory) - 127, 128):
        e = directory[off: off + 128]
        n = struct.unpack_from("<H", e, 64)[0]
        kind = e[66]
        if kind not in (1, 2, 5):
            continue
        name = e[: max(0, n - 2)].decode("utf-16-le", "replace")
        start, size = struct.unpack_from("<II", e, 116)
        entries.append((name, kind, start, size))
    if not entries or entries[0][1] != 5:
        raise ValueError("no root entry")
    cutoff = u32(0x38)
    ministream = b"".join(sector(s) for s in chain(entries[0][2], fat))
    minifat: list[int] = []
    for s in chain(u32(0x3C), fat):
        minifat += struct.unpack(f"<{ssz // 4}I", sector(s))
    streams: dict[str, bytes] = {}
    for name, kind, start, size in entries[1:]:
        if kind != 2 or name in streams:
            continue
        if size < cutoff:
            blob = b"".join(ministream[i * msz:(i + 1) * msz] for i in chain(start, minifat))
        else:
            blob = b"".join(sector(s) for s in chain(start, fat))
        streams[name] = blob[:size]
    return streams


def ole10native(stream: bytes) -> tuple[str, bytes]:
    """The \\x01Ole10Native stream of a Package object -> (file name, the file's bytes)."""
    size = struct.unpack_from("<I", stream, 0)[0]
    buf = stream[4: 4 + size] if 0 < size <= len(stream) - 4 else stream[4:]
    pos = 2                                            # a 2-byte header, always 2

    def cstr(p: int) -> tuple[bytes, int]:
        z = buf.index(b"\0", p)
        return buf[p:z], z + 1

    label, pos = cstr(pos)
    src, pos = cstr(pos)
    pos += 4                                           # two reserved words
    tlen = struct.unpack_from("<I", buf, pos)[0]
    pos += 4 + tlen
    dlen = struct.unpack_from("<I", buf, pos)[0]
    pos += 4
    if pos + dlen > len(buf):
        raise ValueError("Ole10Native: data runs past the stream")
    payload = buf[pos: pos + dlen]
    pos += dlen
    name = label.decode("cp1254", "replace") or Path(src.decode("cp1254", "replace").replace("\\", "/")).name
    try:                                               # Office 2007+ appends the names in UTF-16
        for _ in range(2):                             # temp path, then the label
            n = struct.unpack_from("<I", buf, pos)[0]
            value = buf[pos + 4: pos + 4 + 2 * n].decode("utf-16-le")
            pos += 4 + 2 * n
        if value.strip():
            name = value.strip()
    except (struct.error, UnicodeDecodeError, UnboundLocalError):
        pass
    return name.strip() or "ek", payload


# ------------------------------------------------------------------ HTML

class _Html(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "head", "object", "iframe"}
    BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
             "header", "footer", "nav", "aside", "form", "fieldset", "legend", "dt", "dd", "table", "hr",
             "main", "figure", "figcaption", "caption", "tbody", "thead", "tfoot", "pre", "blockquote"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.buf: list[str] = []
        self.skip = 0
        self.title: list[str] = []
        self.in_title = False
        self.tables: list[dict[str, Any]] = []          # stack: {"row": [...] | None, "cell": [...] | None}
        self.select: dict[str, Any] | None = None
        self.option: list[str] | None = None
        self.button: list[str] | None = None
        self.textarea: list[str] | None = None
        self.scripts: list[str] = []
        self.in_script = False

    def _sink(self) -> list[str]:
        for cur in (self.option, self.button, self.textarea):
            if cur is not None:
                return cur
        if self.tables and self.tables[-1]["cell"] is not None:
            return self.tables[-1]["cell"]
        return self.buf

    def _flush(self) -> None:
        if self.tables and self.tables[-1]["cell"] is not None:
            self.tables[-1]["cell"].append(" ")
            return
        text = _flat("".join(self.buf))
        self.buf = []
        if text:
            self.lines.append(text)

    def _put(self, text: str) -> None:
        self._sink().append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        if tag == "title":
            self.in_title = True
        if tag == "script":
            self.in_script = True
            self.scripts.append("")
        if tag in self.SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "table":
            self._flush()
            self.tables.append({"row": None, "cell": None, "rows": []})
        elif tag == "tr" and self.tables:
            self.tables[-1]["row"] = []
        elif tag in ("td", "th") and self.tables:
            t = self.tables[-1]
            if t["row"] is None:
                t["row"] = []
            if t["cell"] is not None:
                t["row"].append(_flat("".join(t["cell"])))
            t["cell"] = []
        elif tag in self.BLOCK:
            self._flush()
        if tag == "input":
            kind = a.get("type", "text").lower()
            if kind == "hidden":
                return
            if kind in ("submit", "button", "reset", "image"):
                self._put(f" [BUTON {a.get('value') or a.get('alt') or a.get('name') or kind}] ")
                return
            parts = [x for x in (a.get("name") or a.get("id"),) if x]
            if kind not in ("text", ""):
                parts.append(f"tür={kind}")
            if a.get("placeholder"):
                parts.append(f'ipucu="{a["placeholder"]}"')
            if a.get("value") and kind not in ("checkbox", "radio"):
                parts.append(f'değer="{a["value"]}"')
            if kind in ("checkbox", "radio"):
                parts.append("seçili" if "checked" in a else "seçili değil")
                if a.get("value"):
                    parts.append(f'değer="{a["value"]}"')
            if "readonly" in a or "disabled" in a:
                parts.append("salt okunur")
            self._put(" [ALAN " + " ".join(parts) + "] ")
        elif tag == "select":
            self.select = {"name": a.get("name") or a.get("id") or "", "options": []}
        elif tag == "option" and self.select is not None:
            self.option = []
            self.select["cur_sel"] = "selected" in a
        elif tag == "button":
            self.button = []
        elif tag == "textarea":
            self.textarea = []
            self.select_name = a.get("name") or a.get("id") or ""
        elif tag == "img":
            alt = a.get("alt") or a.get("title")
            self._put(f" [RESİM {alt}] " if alt else f" {PICTURE} ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        if tag == "script":
            self.in_script = False
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "option" and self.option is not None and self.select is not None:
            text = _flat("".join(self.option))
            if text:
                self.select["options"].append(("*" if self.select.get("cur_sel") else "") + text)
            self.option = None
        elif tag == "select" and self.select is not None:
            sel = self.select
            self.select = None
            self._put(f" [SEÇİM {sel['name']}: {' / '.join(sel['options'][:60])}] ".replace("  ", " "))
        elif tag == "button" and self.button is not None:
            text = _flat("".join(self.button))
            self.button = None
            self._put(f" [BUTON {text}] " if text else " [BUTON] ")
        elif tag == "textarea" and self.textarea is not None:
            text = _flat("".join(self.textarea))
            self.textarea = None
            name = getattr(self, "select_name", "")
            self._put(f" [METİN ALANI {name}" + (f' değer="{text}"' if text else "") + "] ")
        elif tag in ("td", "th") and self.tables and self.tables[-1]["cell"] is not None:
            t = self.tables[-1]
            if t["row"] is None:
                t["row"] = []
            t["row"].append(_flat("".join(t["cell"])))
            t["cell"] = None
        elif tag == "tr" and self.tables:
            self._end_row(self.tables[-1])
        elif tag == "table" and self.tables:
            t = self.tables.pop()
            self._end_row(t)
            if self.tables and self.tables[-1]["cell"] is not None:   # a table inside a cell: flatten
                self.tables[-1]["cell"].append(" " + " ".join(r.strip("| ") for r in t["rows"]) + " ")
            else:
                self.lines += t["rows"]
        elif tag in self.BLOCK:
            self._flush()

    def _end_row(self, t: dict[str, Any]) -> None:
        if t["cell"] is not None:
            t["row"] = (t["row"] or []) + [_flat("".join(t["cell"]))]
            t["cell"] = None
        row = t["row"]
        t["row"] = None
        if row and any(c for c in row):
            t["rows"].append("| " + " | ".join(c.replace("|", "/") for c in row) + " |")

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title.append(data)
        if self.in_script and self.scripts:
            self.scripts[-1] += data
        if self.skip:
            return
        self._put(data)

    def result(self) -> list[str]:
        while self.tables:
            t = self.tables.pop()
            self._end_row(t)
            self.lines += t["rows"]
        self._flush()
        out, prev = [], None
        title = _flat("".join(self.title))
        if title:
            out.append(f"Başlık: {title}")
        for ln in self.lines:
            if ln != prev:
                out.append(ln)
            prev = ln
        return out


# A screen drawn by script (a UI5 mock-up: `new Input({placeholder: "..."})`, an XML view in a
# <script> tag) has almost no HTML text; its words are control properties. 12 of 55 mock-ups on
# the 2026-11-20 customer set were UI5 pages like that.
UI_KEYS = ("text|title|placeholder|label|tooltip|headerText|footerText|description|info|value|subtitle|intro"
           "|number|numberUnit|emptyText|noDataText|header|valueStateText|buttonText|selectedKey|key|items")
_JS_STR = r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')"""
_JS_TOKEN = re.compile(r"new\s+(?:[a-z]\w*\.)*([A-Z]\w*)\s*\(|"
                       r"\b(?:MessageToast\.show|MessageBox\.\w+)\(\s*" + _JS_STR + "|"
                       r"\b(" + UI_KEYS + r")\s*:\s*" + _JS_STR)
_XML_TAG = re.compile(r"<([A-Za-z][\w.]*:)?([A-Z]\w*)\b([^<>]*?)/?>")
_XML_ATTR = re.compile(r"\b(" + UI_KEYS + r")\s*=\s*(\"[^\"]*\"|'[^']*')")
SCRIPT_TEXT_WORDS = 40          # below this many visible words, a page's script is read for its words


def _js_unquote(lit: str) -> str:
    inner = lit[1:-1]
    if lit[0] == "'":
        inner = inner.replace("\\'", "'").replace('"', '\\"')
    try:
        return json.loads(f'"{inner}"')
    except ValueError:
        return inner


def script_ui_text(script: str) -> list[str]:
    """The words a script-drawn screen shows: one line per control, its text properties beside it."""
    lines: list[str] = []
    cur: list[str] = []
    ctl = ""

    def close() -> None:
        if cur:
            lines.append((f"{ctl}: " if ctl else "") + "; ".join(cur))
            cur.clear()

    if script.lstrip().startswith("<"):                       # an XML view
        for m in _XML_TAG.finditer(script):
            props = [f"{k}={_flat(v[1:-1])}" for k, v in _XML_ATTR.findall(m.group(3)) if v[1:-1].strip()]
            if props:
                lines.append(f"{m.group(2)}: " + "; ".join(props))
        return lines
    for m in _JS_TOKEN.finditer(script):
        if m.group(1):
            close()
            ctl = m.group(1)
        elif m.group(2):
            close()
            lines.append(f"Mesaj: {_flat(_js_unquote(m.group(2)))}")
        else:
            value = _flat(_js_unquote(m.group(4)))
            if value:
                cur.append(f"{m.group(3)}={value}")
    close()
    out, seen = [], set()
    for ln in lines:
        if ln not in seen:
            seen.add(ln)
            out.append(ln)
    return out


def html_text(data: bytes | str) -> str:
    """An HTML page -> the words a person sees on it, plus its fields, buttons and options; for a
    screen drawn by script, the controls' text properties."""
    if isinstance(data, bytes):
        m = re.search(rb"""charset\s*=\s*["']?([A-Za-z0-9_\-]+)""", data[:4096], re.I)
        data = _decode(data, m.group(1).decode("ascii") if m else "")
    parser = _Html()
    parser.feed(data)
    parser.close()
    lines = parser.result()
    script = "\n".join(parser.scripts)
    if script and (len(" ".join(lines).split()) < SCRIPT_TEXT_WORDS or "sap.ui" in script or "sap/m/" in script):
        ui = list(dict.fromkeys(ln for s in parser.scripts for ln in script_ui_text(s)))
        if ui:
            lines += ["", "Betikteki ekran metinleri (ekran betikle çiziliyor):"] + ui
    return "\n".join(lines)


def mht_text(data: bytes) -> str:
    msg = email.message_from_bytes(data)
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            payload = part.get_payload(decode=True) or b""
            return html_text(_decode(payload, part.get_content_charset() or ""))
    return ""


# ------------------------------------------------------------------ Excel (stdlib)

_DATE_IDS = set(range(14, 23)) | {45, 46, 47}


def _col_index(ref: str) -> int:
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + (ord(ch.upper()) - 64)
    return n


def _date_styles(z: zipfile.ZipFile) -> set[int]:
    """Cell style indexes whose number format is a date: a date cell is a serial number otherwise."""
    try:
        root = ET.fromstring(z.read("xl/styles.xml"))
    except (KeyError, ET.ParseError):
        return set()
    custom = set()
    for nf in root.iter(f"{{{_S}}}numFmt"):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", nf.get("formatCode", "")).lower()
        if re.search(r"[dmy]", code) and not re.fullmatch(r"[#0.,%e+\- ]*", code):
            custom.add(int(nf.get("numFmtId", "0")))
    xfs = root.find(f"{{{_S}}}cellXfs")
    out = set()
    for i, xf in enumerate(xfs if xfs is not None else []):
        fid = int(xf.get("numFmtId", "0"))
        if fid in _DATE_IDS or fid in custom:
            out.add(i)
    return out


def _excel_date(v: str) -> str:
    try:
        f = float(v)
    except ValueError:
        return v
    d = _dt.datetime(1899, 12, 30) + _dt.timedelta(days=f)
    return d.strftime("%Y-%m-%d %H:%M") if abs(f - int(f)) > 1e-9 else d.strftime("%Y-%m-%d")


def _num(v: str) -> str:
    if re.fullmatch(r"-?\d+\.0+", v):
        return v.split(".")[0]
    return v


def xlsx_text(data: bytes, heading: str = "### ") -> str:
    """A workbook -> each sheet as '| ... |' rows, empty rows and columns left out, capped."""
    z = zipfile.ZipFile(io.BytesIO(data))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = _rels(z, "xl/_rels/workbook.xml.rels", "xl")
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{{{_S}}}si"):
            parts = [t.text or "" for t in si.findall(f"{{{_S}}}t")]
            parts += [t.text or "" for r in si.findall(f"{{{_S}}}r") for t in r.findall(f"{{{_S}}}t")]
            shared.append("".join(parts))
    dates = _date_styles(z)
    out: list[str] = []
    sheets = wb.find(f"{{{_S}}}sheets")
    for sh in (sheets if sheets is not None else []):
        name = sh.get("name", "?")
        state = " (gizli)" if sh.get("state") in ("hidden", "veryHidden") else ""
        target = rels.get(sh.get(RID, ""), ("", ""))[1]
        out.append(f"{heading}Sayfa: {name}{state}")
        try:
            root = ET.fromstring(z.read(target))
        except (KeyError, ET.ParseError) as exc:
            out += [f"[sayfa okunamadı: {type(exc).__name__}]", ""]
            continue
        rows: list[dict[int, str]] = []
        extra = 0
        for row in root.iter(f"{{{_S}}}row"):
            cells: dict[int, str] = {}
            for i, c in enumerate(row.findall(f"{{{_S}}}c"), 1):
                col = _col_index(c.get("r", "")) or i
                kind, v_el = c.get("t", "n"), c.find(f"{{{_S}}}v")
                v = v_el.text if v_el is not None and v_el.text is not None else ""
                if kind == "s":
                    v = shared[int(v)] if v.isdigit() and int(v) < len(shared) else v
                elif kind == "inlineStr":
                    v = "".join(t.text or "" for t in c.iter(f"{{{_S}}}t"))
                elif kind == "b":
                    v = {"1": "DOĞRU", "0": "YANLIŞ"}.get(v, v)
                elif kind == "n" and v:
                    v = _excel_date(v) if int(c.get("s", "0") or 0) in dates else _num(v)
                v = _flat(v)[:MAX_CELL]
                if v and col <= 16384:
                    cells[col] = v.replace("|", "/")
            if not cells:
                continue
            if len(rows) >= MAX_SHEET_ROWS:
                extra += 1
                continue
            rows.append(cells)
        used = sorted({c for r in rows for c in r})
        cut_cols = len(used) > MAX_COLS
        used = used[:MAX_COLS]
        out += ["| " + " | ".join(r.get(c, "") for c in used) + " |" for r in rows]
        if not rows:
            out.append("(boş sayfa)")
        if extra:
            out.append(f"[... {extra} satır daha var, ilk {MAX_SHEET_ROWS} satır gösterildi]")
        if cut_cols:
            out.append(f"[... {MAX_COLS} sütundan sonrası gösterilmedi]")
        out.append("")
    return "\n".join(out).rstrip("\n")


def pptx_text(data: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(data))
    slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                    key=lambda n: int(re.findall(r"\d+", n)[-1]))
    out = []
    for i, n in enumerate(slides, 1):
        root = ET.fromstring(z.read(n))
        paras = [_flat("".join(t.text or "" for t in p.iter(f"{{{_A}}}t"))) for p in root.iter(f"{{{_A}}}p")]
        out += [f"### Slayt {i}"] + [p for p in paras if p] + [""]
    return "\n".join(out).rstrip("\n")


# ------------------------------------------------------------------ attachments of any type

_PROGID_EXT = {"excel.sheet.12": ".xlsx", "excel.sheetmacroenabled.12": ".xlsm", "word.document.12": ".docx",
               "word.document.8": ".doc", "excel.sheet.8": ".xls", "powerpoint.show.12": ".pptx",
               "acroexch.document": ".pdf", "package": ""}


def _sniff(name: str, data: bytes) -> str:
    ext = Path(name).suffix.lower()
    head = data[:1024].lstrip().lower()
    if data.startswith(b"PK\x03\x04"):
        return "zip"
    if data.startswith(CFB_SIG):
        return "ole"
    if data.startswith(b"%PDF"):
        return "pdf"
    if ext in (".mht", ".mhtml") or head.startswith(b"mime-version"):
        return "mht"
    if ext in (".html", ".htm", ".xhtml") or head.startswith((b"<!doctype html", b"<html")) or b"<html" in head:
        return "html"
    if (data.startswith((b"\x89PNG", b"\xff\xd8", b"GIF8", b"BM", b"\xd7\xcd\xc6\x9a"))
            or data[40:44] == b" EMF" or ext in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".emf", ".wmf")):
        return "image"
    if ext in TEXT_EXT:
        return "text"
    return "unknown"


class _Reader:
    """One top-level document's attachments: numbered in the order they appear."""

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.total = 0

    def add(self, name: str, data: bytes, depth: int, progid: str = "", via: str = "") -> int:
        item = {"name": name, "kind": "?", "text": "", "error": ""}
        self.items.append(item)
        no = len(self.items)
        try:
            kind, text, nm = self.content(name, data, depth, progid)
            item.update(kind=kind, name=nm)
            if self.total >= MAX_TOTAL_ATTACH_CHARS:
                text = "[ekler için ayrılan metin sınırı doldu; bu ekin metni gösterilmedi]"
            text = _cap(text, MAX_ATTACH_CHARS)
            self.total += len(text)
            item["text"] = text
        except Exception as exc:  # noqa: BLE001 -- a broken attachment is reported, never fatal
            item.update(kind="okunamadı", error=f"{type(exc).__name__}: {exc}"[:300],
                        text=f"[EK okunamadı: {type(exc).__name__}: {str(exc)[:200]}]")
        if via:
            item["name"] = f"{via} > {item['name']}"
        return no

    def content(self, name: str, data: bytes, depth: int, progid: str) -> tuple[str, str, str]:
        """(kind, text, name) of one embedded file."""
        sniff = _sniff(name, data)
        if sniff == "ole":
            return self.ole(name, data, depth, progid)
        if sniff == "zip":
            z = zipfile.ZipFile(io.BytesIO(data))
            names = set(z.namelist())
            if "word/document.xml" in names:
                if depth >= MAX_DEPTH:
                    return "Word", "[iç içe Word belgesi; bu derinlikte okunmadı]", name
                lines = _docx_lines(z, self, depth + 1, via=name)
                return "Word", "\n".join(lines).strip("\n"), name
            if "xl/workbook.xml" in names:
                return "Excel", xlsx_text(data), name
            if "ppt/presentation.xml" in names:
                return "PowerPoint", pptx_text(data), name
            return "zip", f"[Sıkıştırılmış dosya, {len(names)} öğe; içeriği okunmadı]", name
        if sniff == "html":
            return "HTML", html_text(data), name
        if sniff == "mht":
            return "HTML (mht)", mht_text(data), name
        if sniff == "pdf":
            return "PDF", "[PDF eki; içeriği bu okuyucu okumaz. Dosya belgede var: ayrıca açılmalı.]", name
        if sniff == "image":
            return "resim", f"{PICTURE} (gömülü resim dosyası; içeriği okunmaz)", name
        if sniff == "text":
            return "metin", _decode(data), name
        return "bilinmiyor", f"[Tanınmayan ek türü ({len(data)} bayt); içeriği okunmadı. Dosya belgede var.]", name

    def ole(self, name: str, data: bytes, depth: int, progid: str) -> tuple[str, str, str]:
        streams = cfb_streams(data)
        if "\x01Ole10Native" in streams:
            inner, payload = ole10native(streams["\x01Ole10Native"])
            kind, text, nm = self.content(inner, payload, depth, "")
            return kind, text, nm
        ext = _PROGID_EXT.get(progid.lower(), "")
        if "Package" in streams:
            return self.content(Path(name).stem + (ext or ".bin"), streams["Package"], depth, "")
        if "CONTENTS" in streams and streams["CONTENTS"].startswith(b"%PDF"):
            return self.content(Path(name).stem + ".pdf", streams["CONTENTS"], depth, "")
        if "Workbook" in streams or "Book" in streams:
            return ("Excel 97-2003", "[Eski Excel (.xls) eki; okunmadı. Dosyayı açıp .xlsx olarak kaydedin.]",
                    Path(name).stem + ".xls")
        if "WordDocument" in streams:
            return ("Word 97-2003", "[Eski Word (.doc) eki; okunmadı. Dosyayı açıp .docx olarak kaydedin.]",
                    Path(name).stem + ".doc")
        what = progid or "OLE nesnesi"
        return what, f"[Gömülü nesne ({what}); içeriği okunmadı. Nesne belgede var.]", name


# ------------------------------------------------------------------ Word

def _texts(el: ET.Element, out: list[str]) -> None:
    """Every w:t under an element (tracked insertions, content controls, text boxes, nested
    tables), a space for a tab, a break and a paragraph end. Deleted text is w:delText and stays
    out; an mc:Fallback repeats its mc:Choice and stays out too."""
    for ch in el:
        tag = ch.tag
        if tag == FALLBACK:
            continue
        if tag == T:
            out.append(ch.text or "")
        elif tag in (TAB, BR, CR):
            out.append(" ")
        else:
            _texts(ch, out)
            if tag == P:
                out.append(" ")


def _blocks(parent: ET.Element) -> Any:
    """Body-level paragraphs, tables and altChunks, descending into content controls."""
    for el in parent:
        if el.tag in (SDT, _w("customXml")):
            content = el.find(SDTC) if el.tag == SDT else el
            if content is not None:
                yield from _blocks(content)
        elif el.tag in (P, TBL, ALTCHUNK):
            yield el


def _cells(tr: ET.Element) -> Any:
    for el in tr:
        if el.tag == TC:
            yield el
        elif el.tag in (SDT, _w("customXml")):
            content = el.find(SDTC) if el.tag == SDT else el
            if content is not None:
                yield from _cells(content)


def _rows(tbl: ET.Element) -> Any:
    for el in tbl:
        if el.tag == TR:
            yield el
        elif el.tag in (SDT, _w("customXml")):
            content = el.find(SDTC) if el.tag == SDT else el
            if content is not None:
                yield from _rows(content)


class _Doc:
    def __init__(self, z: zipfile.ZipFile, reader: _Reader, depth: int, via: str) -> None:
        self.z, self.reader, self.depth, self.via = z, reader, depth, via
        self.rels = _rels(z, "word/_rels/document.xml.rels", "word")
        self.done: dict[str, int] = {}
        self.styles: dict[str, str] = {}
        try:
            for s in ET.fromstring(z.read("word/styles.xml")).iter(_w("style")):
                nm = s.find(_w("name"))
                self.styles[s.get(_w("styleId"), "")] = (nm.get(_w("val"), "") if nm is not None else "")
        except (KeyError, ET.ParseError):
            pass

    def attach(self, rid: str, progid: str = "") -> str:
        """The inline marker of one embedded file, reading it the first time it is met."""
        kind, path = self.rels.get(rid, ("", ""))
        if not path:
            return ""
        if path not in self.done:
            try:
                data = self.z.read(path)
            except KeyError:
                return f"[EK eksik: {posixpath.basename(path)}]"
            self.done[path] = self.reader.add(posixpath.basename(path), data, self.depth, progid, self.via)
        item = self.reader.items[self.done[path] - 1]
        return f"[EK {self.done[path]}: {item['name']}]"

    def markers(self, el: ET.Element) -> list[str]:
        out, seen = [], set()
        for ob in el.iter(OLEOBJ):
            rid = ob.get(RID, "")
            if rid and rid not in seen:
                seen.add(rid)
                m = self.attach(rid, ob.get("ProgID", ""))
                if m:
                    out.append(m)
        return out

    def diagram(self, el: ET.Element) -> str:
        """SmartArt: its words live in word/diagrams/data*.xml, not in the paragraph."""
        words = []
        for rel in el.iter(DGM_RELIDS):
            path = self.rels.get(rel.get(f"{{{_R}}}dm", ""), ("", ""))[1]
            try:
                root = ET.fromstring(self.z.read(path))
            except (KeyError, ET.ParseError):
                continue
            words += [_flat("".join(t.text or "" for t in p.iter(f"{{{_A}}}t"))) for p in root.iter(f"{{{_A}}}p")]
        words = [w for w in words if w]
        return f"[DİYAGRAM: {' / '.join(words)}]" if words else ""

    def heading(self, p: ET.Element) -> bool:
        ppr = p.find(_w("pPr"))
        sid = ""
        if ppr is not None and ppr.find(_w("pStyle")) is not None:
            sid = ppr.find(_w("pStyle")).get(_w("val"), "")
        name = (self.styles.get(sid, "") or sid).lower()
        return name.startswith(("heading", "başlık", "baslik"))

    def para(self, p: ET.Element) -> list[str]:
        out = []
        if any(e.tag in (DRAWING, PICT) for e in p.iter()):
            out.append(PICTURE)
        diagram = self.diagram(p)
        buf: list[str] = []
        _texts(p, buf)
        text = _flat("".join(buf))
        marks = self.markers(p)
        if diagram:
            text = f"{text} {diagram}".strip()
        if text:
            out.append(("\n## " + text) if self.heading(p) else text)
        out += marks
        return out

    def table(self, tbl: ET.Element) -> list[str]:
        lines, above = [], {}
        for tr in _rows(tbl):
            col, cells = 0, []
            for tc in _cells(tr):
                pr = tc.find(_w("tcPr"))
                span, vm = 1, None
                if pr is not None:
                    gs = pr.find(_w("gridSpan"))
                    if gs is not None and (gs.get(_w("val")) or "1").isdigit():
                        span = max(1, int(gs.get(_w("val"))))
                    v = pr.find(_w("vMerge"))
                    if v is not None:
                        vm = v.get(_w("val")) or "continue"
                if vm == "continue":
                    text = above.get(col, "")
                else:
                    buf: list[str] = []
                    _texts(tc, buf)
                    extra = self.markers(tc)
                    if any(e.tag in (DRAWING, PICT) for e in tc.iter()):
                        extra.insert(0, PICTURE)
                    text = _flat(" ".join(["".join(buf)] + extra))
                    if vm == "restart":
                        above[col] = text
                    else:
                        above.pop(col, None)
                cells.append(text.replace("|", "/"))
                col += span
            if any(cells):
                lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
        return lines

    def body(self) -> list[str]:
        root = ET.fromstring(self.z.read("word/document.xml"))
        body = root.find(_w("body"))
        lines: list[str] = []
        for el in _blocks(body if body is not None else root):
            if el.tag == P:
                lines += self.para(el)
            elif el.tag == TBL:
                lines += self.table(el)
            else:                                         # altChunk: imported HTML/RTF/docx content
                m = self.attach(el.get(RID, ""))
                if m:
                    lines.append(m)
        # Embedded files no paragraph points at (a header, a chart's data): still listed
        for path in sorted(n for n in self.z.namelist() if n.startswith("word/embeddings/") and not n.endswith("/")):
            if path not in self.done:
                self.done[path] = self.reader.add(posixpath.basename(path), self.z.read(path), self.depth,
                                                  "", self.via)
        return lines


def _docx_lines(z: zipfile.ZipFile, reader: _Reader, depth: int, via: str = "") -> list[str]:
    return _Doc(z, reader, depth, via).body()


def _attachment_lines(reader: _Reader) -> list[str]:
    if not reader.items:
        return []
    out = ["", ATTACHMENTS_HEADING, "",
           f"Belgeye gömülü {len(reader.items)} ek; her biri belgede [EK n: ad] işaretinin olduğu yerdedir.", ""]
    for i, it in enumerate(reader.items, 1):
        out += [f"## Ek {i}: {it['name']} ({it['kind']})", "", it["text"] or "(boş)", ""]
    return out


# ------------------------------------------------------------------ the public face

WORD_EXT = {".docx", ".docm", ".dotx", ".dotm"}
EXCEL_EXT = {".xlsx", ".xlsm", ".xltx", ".xltm"}
HTML_EXT = {".html", ".htm", ".xhtml", ".mht", ".mhtml"}
PLAIN_EXT = {".md", ".txt", ".csv"}
SUPPORTED = WORD_EXT | EXCEL_EXT | HTML_EXT | PLAIN_EXT
OLD_BINARY = {".doc": ".docx", ".xls": ".xlsx", ".dot": ".dotx"}


class Unsupported(ValueError):
    """The file is a type this reader does not read (an old binary format, a PDF)."""


def _read(path: Path, with_attachments: bool) -> tuple[str, _Reader]:
    suffix = path.suffix.lower()
    reader = _Reader()
    if suffix in OLD_BINARY:
        raise Unsupported(f"{suffix} is the old binary format: open it in Word/Excel and save it as "
                          f"{OLD_BINARY[suffix]}")
    if suffix not in SUPPORTED:
        raise Unsupported(f"unsupported file type {suffix or '(none)'}")
    data = path.read_bytes()
    if suffix in PLAIN_EXT:
        return _decode(data), reader
    if suffix in HTML_EXT:
        text = mht_text(data) if suffix in (".mht", ".mhtml") else html_text(data)
        return f"# {path.stem}\n\n{text}\n", reader
    if suffix in EXCEL_EXT:
        return f"# {path.stem}\n\n{xlsx_text(data, heading='## ')}\n", reader
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        lines = [f"# {path.stem}", ""] + _docx_lines(z, reader, 0)
    if with_attachments:
        lines += _attachment_lines(reader)
    return "\n".join(lines).rstrip("\n") + "\n", reader


def read_text(path: Path | str, attachments: bool = True) -> str:
    """The document as plain text; Word attachments under ATTACHMENTS_HEADING unless attachments=False."""
    return _read(Path(path), attachments)[0]


def attachments(path: Path | str) -> list[dict[str, str]]:
    """What a Word document embeds: [{"name", "kind", "text", "error"}], in document order."""
    path = Path(path)
    if path.suffix.lower() not in WORD_EXT:
        return []
    return _read(path, False)[1].items


def body_of(text: str) -> str:
    """The text before the attachments: what the document itself says."""
    i = text.find("\n" + ATTACHMENTS_HEADING + "\n")
    return text if i == -1 else text[:i + 1]


def _ascii(s: str) -> str:
    return s.translate(str.maketrans("ıİşŞğĞüÜöÖçÇ", "iIsSgGuUoOcC")).encode("ascii", "replace").decode("ascii")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Word/Excel document -> plain text, embedded attachments included")
    ap.add_argument("file")
    ap.add_argument("--out", help="write the text here (UTF-8) instead of stdout")
    ap.add_argument("--list", action="store_true", help="only list what the document embeds (ASCII)")
    ap.add_argument("--no-attachments", action="store_true", help="the body only")
    args = ap.parse_args(argv)
    path = Path(args.file)
    if not path.is_file():
        print(f"not found: {_ascii(str(path))}", file=sys.stderr)
        return 2
    try:
        text, reader = _read(path, not args.no_attachments)
    except Unsupported as exc:
        print(_ascii(str(exc)), file=sys.stderr)
        return 2
    except (zipfile.BadZipFile, ET.ParseError, KeyError, OSError) as exc:
        print(f"could not read {_ascii(path.name)}: {type(exc).__name__}: {_ascii(str(exc))}", file=sys.stderr)
        return 2
    pictures = text.count(PICTURE)
    summary = (f"{len(text.split())} words, {pictures} picture(s) (content not read), "
               f"{len(reader.items)} attachment(s)")
    if args.list:
        print(_ascii(f"{path.name}: {summary}"))
        for i, it in enumerate(reader.items, 1):
            note = f"  ERROR {it['error']}" if it["error"] else f"  {len(it['text'].split())} words"
            print(_ascii(f"  Ek {i}: {it['name']} ({it['kind']}){note}"))
        return 0
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(_ascii(f"written {out} -- {summary}"))
        for i, it in enumerate(reader.items, 1):
            print(_ascii(f"  Ek {i}: {it['name']} ({it['kind']})" + (f" ERROR {it['error']}" if it["error"] else "")))
        return 0
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
