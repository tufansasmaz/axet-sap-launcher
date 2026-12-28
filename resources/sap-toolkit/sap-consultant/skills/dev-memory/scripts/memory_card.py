#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dev-memory: the card's shape, its structural rules and its Markdown form. Imported by memory.py.

A card is ONE JSON file (`dev-memory.json`) in the project's Card folder. Three layers:

  card   30 seconds, one screen: what, why, where it is triggered, 3-5 main objects, where it
         breaks most often. Held to a size budget, because a card that scrolls is a TS again.
  story  5 minutes: one example record followed end to end, each step with the object, the code
         excerpt read from the system, the line, what it reads and writes, the breakpoint, and
         the complaints that land on it ("symptoms") with where to look and the likely causes.
  deep   the object map, the read/write matrix, decisions with their reasons, a code map with
         line references, and the revision guide ("if X is asked -> these objects and tests").

The shape is in references/CARD.md; references/example/dev-memory.json is a full example.
Standard library only: the file reaches aXet.code as a loose skill script.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

# A customer-namespace name: Z or Y and at least three more of A-Z 0-9 _, with a digit or an
# underscore in it -- upper-cased Turkish words (YAPAR, YAZAR) start with Y or Z too.
NAME = re.compile(r"(?<![A-Za-z0-9_/])(?=[ZY][A-Z0-9_]*[0-9_])[ZY][A-Z0-9_]{3,}(?![A-Za-z0-9_/])")
# Seven digits or more in prose is a record number (an order, a material, a customer). A card
# names a role ("bir satınalma siparişi"), never a real one. Code excerpts are not prose.
RECORD_NO = re.compile(r"(?<![0-9A-Za-z])[0-9]{7,}(?![0-9])")
TR_FOLD = str.maketrans("ıİşŞğĞüÜöÖçÇâÂîÎûÛ", "iIsSgGuUoOcCaAiIuU")

# The card is read in thirty seconds or it is not read. Characters, measured on the rendered card.
BUDGET = {"what": 180, "why": 180, "trigger": 140, "break": 170, "card_total": 1000,
          "objects_min": 3, "objects_max": 5, "breaks_min": 1, "breaks_max": 3}
STEPS_MIN, STEPS_MAX = 2, 9
FILES = {"json": "dev-memory.json", "html": "dev-memory.html", "md": "dev-memory.md",
         "terms": ".index-terms.txt"}

HEAD = {
    "tr": {"card": "Kart", "story": "Hikâye", "deep": "Derin", "map": "Nesne haritası",
           "rw": "Okuma / yazma", "dec": "Kararlar", "code": "Kod haritası", "rev": "Revizyon rehberi",
           "unk": "Bilinmeyenler", "what": "Ne yapar", "why": "Neden var", "trigger": "Nerede tetiklenir",
           "objects": "Ana nesneler", "breaks": "En sık nerede bozulur", "example": "Örnek kayıt",
           "reads": "okur", "writes": "yazar", "bp": "Breakpoint", "look": "Nereye bak",
           "causes": "Olası nedenler", "symptoms": "Şikâyetler", "obj": "Nesne", "type": "Tür",
           "purpose": "Ne işe yarar", "by": "Çağıran", "chg": "Değişirse", "table": "Tablo",
           "role": "Rol", "keys": "Anahtar", "dwhat": "Karar", "dwhy": "Neden", "src": "Kaynak",
           "where": "Yer", "lines": "Satır", "anchor": "O satırda", "cwhat": "Ne yapar",
           "ask": "Bu istenirse", "objs": "Değişecek nesneler", "tabs": "Dokunulan tablo",
           "test": "Yeniden test", "dont": "Dokunma", "who": "Kim bilir", "none": "Yok.",
           "read": "Kod okundu", "versions": "Kayıtlı sürüm"},
    "en": {"card": "Card", "story": "Story", "deep": "Deep", "map": "Object map",
           "rw": "Reads / writes", "dec": "Decisions", "code": "Code map", "rev": "Revision guide",
           "unk": "Unknowns", "what": "What it does", "why": "Why it exists", "trigger": "Where it is triggered",
           "objects": "Main objects", "breaks": "Where it breaks most often", "example": "Example record",
           "reads": "reads", "writes": "writes", "bp": "Breakpoint", "look": "Where to look",
           "causes": "Likely causes", "symptoms": "Complaints", "obj": "Object", "type": "Type",
           "purpose": "What it is for", "by": "Called by", "chg": "If it changes", "table": "Table",
           "role": "Role", "keys": "Keys", "dwhat": "Decision", "dwhy": "Why", "src": "Source",
           "where": "Where", "lines": "Lines", "anchor": "On that line", "cwhat": "What it does",
           "ask": "If this is asked", "objs": "Objects to change", "tabs": "Tables touched",
           "test": "Re-test", "dont": "Do NOT touch", "who": "Who knows", "none": "None.",
           "read": "Code read", "versions": "Recorded versions"},
}
SECTIONS = {lang: [h["card"], h["story"], h["deep"], h["map"], h["rw"], h["dec"], h["code"], h["rev"], h["unk"]]
            for lang, h in HEAD.items()}


def lst(x) -> list:
    if isinstance(x, list):
        return x
    return [] if x in (None, "") else [x]


def txt(x) -> str:
    return str(x if x is not None else "").strip()


def words(d: dict) -> dict:
    return HEAD["en" if d.get("lang") == "en" else "tr"]


def load(path: Path) -> dict:
    d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(d, dict):
        raise ValueError("the card JSON must be one object")
    return d


def save(path: Path, d: dict) -> None:
    Path(path).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def fold(text: str) -> str:
    return str(text).translate(TR_FOLD).lower()


def mark(m) -> str:
    if not m:
        return ""
    return " [BİLİNMİYOR]" if re.search(r"bil|unk", str(m), re.I) else " [ÇIKARIM]"


def parts(d: dict) -> tuple[dict, dict, dict]:
    return (d.get("card") or {}), (d.get("story") or {}), (d.get("deep") or {})


def card_chars(card: dict) -> int:
    n = sum(len(txt(card.get(k))) for k in ("what", "why", "trigger"))
    n += sum(len(txt(o)) for o in lst(card.get("objects")))
    n += sum(len(txt(b.get("where"))) + len(txt(b.get("why"))) for b in lst(card.get("breaks")) if isinstance(b, dict))
    return n


def prose(d: dict) -> list[tuple[str, str]]:
    """(where, text) of every human-written text field -- not code excerpts, not names lists."""
    card, story, deep = parts(d)
    out = [("title", txt(d.get("title")))]
    out += [(f"card.{k}", txt(card.get(k))) for k in ("what", "why", "trigger")]
    out += [("card.breaks", txt(b.get("where")) + " " + txt(b.get("why"))) for b in lst(card.get("breaks")) if isinstance(b, dict)]
    out.append(("story.example", txt(story.get("example"))))
    for i, s in enumerate(lst(story.get("steps")), 1):
        if isinstance(s, dict):
            out += [(f"step {i}", " ".join(txt(s.get(k)) for k in ("title", "detail", "breakpoint")))]
            out += [(f"step {i}", txt(x)) for x in lst(s.get("causes")) + lst(s.get("look")) + lst(s.get("symptoms"))]
    for o in lst(deep.get("objects")):
        if isinstance(o, dict):
            out.append((f"object {o.get('name')}", txt(o.get("purpose")) + " " + txt(o.get("if_changed"))))
    for x in lst(deep.get("decisions")):
        if isinstance(x, dict):
            out.append(("decision", " ".join(txt(x.get(k)) for k in ("what", "why", "source"))))
    for r in lst(deep.get("revisions")):
        if isinstance(r, dict):
            out.append(("revision", txt(r.get("ask")) + " " + " ".join(txt(t) for t in lst(r.get("tests")))))
    for u in lst(d.get("unknowns")):
        if isinstance(u, dict):
            out.append(("unknown", txt(u.get("what")) + " " + txt(u.get("who"))))
    return [(w, t) for w, t in out if t]


def _validate_card(card: dict, n_objects: int, out: list[str]) -> None:
    for key in ("what", "why", "trigger"):
        if not txt(card.get(key)):
            out.append(f"card: '{key}' is empty")
        elif len(txt(card[key])) > BUDGET[key]:
            out.append(f"card: '{key}' is {len(txt(card[key]))} characters, budget {BUDGET[key]} -- say it shorter")
    objs = lst(card.get("objects"))
    low = min(BUDGET["objects_min"], max(1, n_objects))
    if not low <= len(objs) <= BUDGET["objects_max"]:
        out.append(f"card: {len(objs)} main objects -- name {low} to {BUDGET['objects_max']}, the ones a fix starts in")
    brk = [b for b in lst(card.get("breaks")) if isinstance(b, dict)]
    if not BUDGET["breaks_min"] <= len(brk) <= BUDGET["breaks_max"]:
        out.append(f"card: {len(brk)} 'breaks' -- give 1 to 3 places it breaks most often")
    for b in brk:
        if not txt(b.get("where")):
            out.append("card: a 'breaks' row without 'where'")
        elif len(txt(b.get("where"))) + len(txt(b.get("why"))) > BUDGET["break"]:
            out.append(f"card: the 'breaks' row '{txt(b.get('where'))[:30]}' is over {BUDGET['break']} characters")
    total = card_chars(card)
    if total > BUDGET["card_total"]:
        out.append(f"card: {total} characters in all, budget {BUDGET['card_total']} -- it must fit one screen")


def _validate_steps(steps: list, out: list[str]) -> None:
    if not STEPS_MIN <= len(steps) <= STEPS_MAX:
        out.append(f"story: {len(steps)} steps -- follow the example record in {STEPS_MIN} to {STEPS_MAX} steps")
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict):
            out.append(f"story step {i}: not an object")
            continue
        if not txt(s.get("title")) or not txt(s.get("object")):
            out.append(f"story step {i}: needs 'title' and 'object'")
        code = s.get("code") if isinstance(s.get("code"), dict) else None
        unknown = bool(mark(s.get("mark")).strip() == "[BİLİNMİYOR]")
        if not unknown and not (code and txt(code.get("text"))):
            out.append(f"story step {i}: no code excerpt -- read it from the system (method=/grep=) or mark it 'bilinmiyor'")
        if code and s.get("line") is not None:
            try:
                start, line = int(code.get("from")), int(s["line"])
                n = len(str(code.get("text", "")).split("\n"))
                if not start <= line < start + n:
                    out.append(f"story step {i}: line {line} is outside its excerpt (lines {start}-{start + n - 1})")
            except (TypeError, ValueError):
                out.append(f"story step {i}: 'line' and 'code.from' must be numbers")
        elif code and not unknown:
            out.append(f"story step {i}: 'line' is missing -- the breakpoint line the developer sets")
        if not lst(s.get("causes")):
            out.append(f"story step {i}: no 'causes' -- what usually goes wrong at this step (feedback mode reads them)")
        if not lst(s.get("look")):
            out.append(f"story step {i}: no 'look' -- where to look when it goes wrong (a table, SOST, SM37, SLG1, ST22)")


def _validate_names(d: dict, out: list[str]) -> None:
    card, story, deep = parts(d)
    described = {txt(o.get("name")).upper() for o in lst(deep.get("objects")) if isinstance(o, dict)}
    described |= {txt(t.get("name")).upper() for t in lst(deep.get("tables")) if isinstance(t, dict)}
    used: dict[str, str] = {}

    def use(where: str, values) -> None:
        for v in lst(values):
            for n in NAME.findall(txt(v).upper()):
                used.setdefault(n, where)
    use("card.objects", card.get("objects"))
    for s in lst(story.get("steps")):
        if isinstance(s, dict):
            use("story", [s.get("object")] + lst(s.get("reads")) + lst(s.get("writes")))
    for o in lst(deep.get("objects")):
        if isinstance(o, dict):
            use(f"object {o.get('name')}", lst(o.get("calls")) + lst(o.get("called_by")) + lst(o.get("reads")) + lst(o.get("writes")))
    for c in lst(deep.get("code_map")):
        if isinstance(c, dict):
            use("code map", c.get("object"))
    for r in lst(deep.get("revisions")):
        if isinstance(r, dict):
            use("revision guide", lst(r.get("objects")) + lst(r.get("tables")))
    for n, where in sorted(used.items()):
        if n not in described and not any(x.startswith(n + "_") for x in described):
            out.append(f"{where}: {n} is used but not described under deep.objects or deep.tables")


def validate(d: dict) -> list[str]:
    """Structural findings. An empty list means the page can be drawn."""
    out: list[str] = []
    card, story, deep = parts(d)
    if not txt(d.get("title")):
        out.append("missing: 'title'")
    if not (txt(d.get("dev")) or txt(d.get("jira")) or txt(d.get("scope"))):
        out.append("missing: 'dev' (or 'jira'; 'scope' for a package card) -- the card is found by it")
    for key, part in (("card", card), ("story", story), ("deep", deep)):
        if not isinstance(d.get(key), dict):
            out.append(f"missing: '{key}' -- every card has the three layers")
    for key in ("objects", "tables", "decisions", "code_map", "revisions"):
        if not isinstance(deep.get(key), list):
            out.append(f"missing: 'deep.{key}' (a list; [] only when there is honestly nothing)")
    if not isinstance(d.get("unknowns"), list):
        out.append("missing: 'unknowns' (a list; [] when nothing is unknown)")
    if isinstance(deep.get("objects"), list) and not deep["objects"]:
        out.append("empty: 'deep.objects' -- a card with no objects explains nothing")
    for i, o in enumerate(lst(deep.get("objects")), 1):
        if not isinstance(o, dict) or not o.get("name") or not o.get("type"):
            out.append(f"deep object {i}: needs name and type")
    _validate_card(card, len(lst(deep.get("objects"))), out)
    if not txt(story.get("example")):
        out.append("story: no 'example' -- the one record followed end to end, as a role and a test value")
    _validate_steps(lst(story.get("steps")), out)
    for i, c in enumerate(lst(deep.get("code_map")), 1):
        if not isinstance(c, dict) or not txt(c.get("object")) or c.get("line") is None or not txt(c.get("anchor")):
            out.append(f"code map {i}: needs 'object', 'line' and 'anchor' (the text on that line)")
    for i, r in enumerate(lst(deep.get("revisions")), 1):
        if not isinstance(r, dict) or not txt(r.get("ask")):
            out.append(f"revision {i}: no 'ask'")
        elif not lst(r.get("objects")) and not mark(r.get("mark")).strip():
            out.append(f"revision {i}: no objects -- fill them from the code or mark it 'bilinmiyor'")
    _validate_names(d, out)
    for where, text in prose(d):
        for m in RECORD_NO.findall(text):
            out.append(f"{where}: '{m}' looks like a record number -- write the role ('bir sipariş'), not the number")
    return out


# --------------------------------------------------------------------------- the text form
def cell(x) -> str:
    return txt(x).replace("|", "\\|").replace("\n", " ")


def _md_card(d: dict, W: dict) -> list[str]:
    card = parts(d)[0]
    out = [f"## {W['card']}", "", f"- **{W['what']}:** {txt(card.get('what'))}",
           f"- **{W['why']}:** {txt(card.get('why'))}", f"- **{W['trigger']}:** {txt(card.get('trigger'))}",
           f"- **{W['objects']}:** " + ", ".join(f"`{o}`" for o in lst(card.get("objects"))),
           f"- **{W['breaks']}:**"]
    out += [f"  - {txt(b.get('where'))} — {txt(b.get('why'))}" for b in lst(card.get("breaks")) if isinstance(b, dict)]
    return out + [""]


def _md_story(d: dict, W: dict) -> list[str]:
    story = parts(d)[1]
    out = [f"## {W['story']}", "", f"**{W['example']}:** {txt(story.get('example'))}", ""]
    for i, s in enumerate(lst(story.get("steps")), 1):
        if not isinstance(s, dict):
            continue
        where = f"`{txt(s.get('object'))}`" + (f" {txt(s.get('where'))}" if s.get("where") else "")
        line = f", {W['lines'].lower()} {s['line']}" if s.get("line") is not None else ""
        out.append(f"{i}. **{txt(s.get('title'))}**{mark(s.get('mark'))} — {where}{line}")
        if s.get("detail"):
            out.append(f"   {txt(s['detail'])}")
        rw = []
        if lst(s.get("reads")):
            rw.append(f"{W['reads']}: " + ", ".join(f"`{x}`" for x in lst(s["reads"])))
        if lst(s.get("writes")):
            rw.append(f"{W['writes']}: " + ", ".join(f"`{x}`" for x in lst(s["writes"])))
        if rw:
            out.append("   " + "; ".join(rw))
        code = s.get("code") if isinstance(s.get("code"), dict) else None
        if code and txt(code.get("text")):
            out += ["", "   ```abap"] + [f"   {x}" for x in str(code["text"]).split("\n")] + ["   ```", ""]
        if s.get("breakpoint"):
            out.append(f"   {W['bp']}: {txt(s['breakpoint'])}")
        if lst(s.get("look")):
            out.append(f"   {W['look']}: " + "; ".join(txt(x) for x in s["look"]))
        if lst(s.get("causes")):
            out.append(f"   {W['causes']}: " + "; ".join(txt(x) for x in s["causes"]))
    return out + [""]


def _md_deep(d: dict, W: dict) -> list[str]:
    deep = parts(d)[2]
    out = [f"## {W['deep']}", "", f"### {W['map']}", "",
           f"| {W['obj']} | {W['type']} | {W['purpose']} | {W['by']} | {W['chg']} |", "|---|---|---|---|---|"]
    out += [f"| `{cell(o.get('name'))}`{mark(o.get('mark'))} | {cell(o.get('type'))} | {cell(o.get('purpose'))} | "
            f"{cell(', '.join(lst(o.get('called_by'))))} | {cell(o.get('if_changed'))} |"
            for o in lst(deep.get("objects")) if isinstance(o, dict)]
    out += ["", f"### {W['rw']}", ""]
    tabs = [t for t in lst(deep.get("tables")) if isinstance(t, dict)]
    if tabs:
        out += [f"| {W['table']} | {W['role']} | {W['keys']} | {W['reads']} | {W['writes']} |", "|---|---|---|---|---|"]
        for t in tabs:
            name = txt(t.get("name")).upper()
            r = [o["name"] for o in lst(deep.get("objects")) if isinstance(o, dict) and name in map(str.upper, map(str, lst(o.get("reads"))))]
            w = [o["name"] for o in lst(deep.get("objects")) if isinstance(o, dict) and name in map(str.upper, map(str, lst(o.get("writes"))))]
            out.append(f"| `{cell(t.get('name'))}` | {cell(t.get('role'))} | {cell(', '.join(lst(t.get('keys'))))} | "
                       f"{cell(', '.join(r))} | {cell(', '.join(w))} |")
    else:
        out.append(W["none"])
    out += ["", f"### {W['dec']}", ""]
    if lst(deep.get("decisions")):
        out += [f"| {W['dwhat']} | {W['dwhy']} | {W['src']} |", "|---|---|---|"]
        out += [f"| {cell(x.get('what'))}{mark(x.get('mark'))} | {cell(x.get('why') or '[BİLİNMİYOR]')} | "
                f"{cell(x.get('source') or '[BİLİNMİYOR]')} |" for x in deep["decisions"] if isinstance(x, dict)]
    else:
        out.append(W["none"])
    out += ["", f"### {W['code']}", ""]
    if lst(deep.get("code_map")):
        out += [f"| {W['obj']} | {W['where']} | {W['lines']} | {W['anchor']} | {W['cwhat']} |", "|---|---|---|---|---|"]
        for c in deep["code_map"]:
            if isinstance(c, dict):
                span = f"{c.get('line')}" + (f"-{c['to']}" if c.get("to") else "")
                out.append(f"| `{cell(c.get('object'))}` | {cell(c.get('where'))} | {span} | `{cell(c.get('anchor'))}` | {cell(c.get('what'))} |")
    else:
        out.append(W["none"])
    out += ["", f"### {W['rev']}", ""]
    if lst(deep.get("revisions")):
        out += [f"| {W['ask']} | {W['objs']} | {W['tabs']} | {W['test']} | {W['dont']} |", "|---|---|---|---|---|"]
        out += [f"| {cell(r.get('ask'))}{mark(r.get('mark'))} | {cell(', '.join(lst(r.get('objects'))))} | "
                f"{cell(', '.join(lst(r.get('tables'))))} | {cell('; '.join(lst(r.get('tests'))))} | "
                f"{cell(', '.join(lst(r.get('dont_touch'))))} |" for r in deep["revisions"] if isinstance(r, dict)]
    else:
        out.append(W["none"])
    return out + [""]


def to_markdown(d: dict) -> str:
    W = words(d)
    out = [f"# {txt(d.get('title'))}", ""]
    meta = [f"{k}: {d[k]}" for k in ("dev", "jira", "scope", "system", "package", "transport", "date") if d.get(k)]
    if meta:
        out += ["_" + " · ".join(meta) + "_", ""]
    out += _md_card(d, W) + _md_story(d, W) + _md_deep(d, W)
    out += [f"## {W['unk']}", ""]
    unk = [u for u in lst(d.get("unknowns")) if isinstance(u, dict)]
    if unk:
        out += [f"| {W['unk']} | {W['who']} |", "|---|---|"] + [f"| {cell(u.get('what'))} | {cell(u.get('who'))} |" for u in unk]
    else:
        out.append(W["none"])
    vers = d.get("versions") or {}
    if vers:
        out += ["", f"_{W['versions']}: " + "; ".join(f"{k} {str(v.get('sha256', ''))[:10]} ({v.get('read', '')})"
                                                     for k, v in sorted(vers.items()) if isinstance(v, dict)) + "_"]
    return "\n".join(out).rstrip() + "\n"


def index_terms(d: dict) -> str:
    """One line the project's docs/00-index.html searches: what it writes and reads, where it runs.

    So "which development writes MSEG" and "which runs on PO save" are one search away."""
    card, story, deep = parts(d)
    writes, reads = [], []
    for o in lst(deep.get("objects")):
        if isinstance(o, dict):
            writes += [txt(x).upper() for x in lst(o.get("writes"))]
            reads += [txt(x).upper() for x in lst(o.get("reads"))]
    for s in lst(story.get("steps")):
        if isinstance(s, dict):
            writes += [txt(x).upper() for x in lst(s.get("writes"))]
            reads += [txt(x).upper() for x in lst(s.get("reads"))]
    uniq = lambda xs: " ".join(dict.fromkeys(x for x in xs if x))  # noqa: E731
    objs = uniq(txt(o.get("name")).upper() for o in lst(deep.get("objects")) if isinstance(o, dict))
    bits = [f"yazar {uniq(writes)}" if writes else "", f"okur {uniq(reads)}" if reads else "",
            f"tetik {txt(card.get('trigger'))}" if card.get("trigger") else "", f"nesne {objs}" if objs else ""]
    line = " | ".join(b for b in bits if b)
    return re.sub(r"[`*]|\[(ÇIKARIM|BİLİNMİYOR)\]", "", line).replace("\n", " ").strip() + "\n"
