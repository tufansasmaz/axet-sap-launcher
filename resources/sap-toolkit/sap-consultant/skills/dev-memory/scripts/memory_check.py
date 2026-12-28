#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dev-memory: what is checked against the system's own text, and the three read-only modes.

  evidence   every Z/Y name in the card is in the object list read from the system (or --allow),
             and every line reference stands where the card says: a step's excerpt is the source's
             own lines, its breakpoint line inside the excerpt, a code-map anchor on its line.
  stamp      record a fingerprint of each object's source as it was read for the card.
  stale      compare a fresh read with that fingerprint: "this object changed since the card".
  feedback   map a complaint ("mail gitmedi") to a step of the story: where to look, where to put
             the breakpoint, the likely causes. It proposes no code change, ever.
  refresh    a two-minute reminder and up to three questions drawn from the revision guide.

Imported by memory.py. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from memory_card import NAME, fold, lst, parts, txt

SOURCE_SUFFIXES = (".abap", ".ddl", ".asddls", ".txt", ".src")
# Words a complaint uses for the same thing the card says another way. Folded (no Turkish letters).
SYNONYMS = {
    "mail": ["e-posta", "eposta", "email", "mesaj", "bildirim", "sost", "bcs"],
    "tutar": ["netwr", "fiyat", "deger", "toplam", "amount", "miktar", "para"],
    "bos": ["gorunmuyor", "gelmiyor", "eksik", "empty", "blank", "yok", "cikmiyor"],
    "hata": ["dump", "st22", "error", "kirmizi", "mesaj"],
    "kayit": ["log", "tablo", "yazilmadi", "insert", "modify", "save"],
    "ekran": ["alan", "liste", "rapor", "cikti", "screen", "field", "write", "alv"],
    "job": ["arka", "background", "sm37", "zamanlanmis"],
    "yetki": ["auth", "authority", "su53", "izin"],
}
STOP = {"bir", "ve", "ile", "icin", "ama", "cok", "daha", "gibi", "olan", "oldu", "olmadi", "the", "and",
        "is", "not", "does", "did", "neden", "niye", "nasil", "hic", "her", "bu", "su", "o",
        # words every complaint carries: they say something is wrong, not where
        "bozuk", "yanlis", "hatali", "sorun", "problem", "calismiyor", "olmuyor", "wrong", "broken"}
# One weak hit (a word of a title or a cause) is chance, not a match: a symptom or a table is 2+.
MIN_SCORE = 2
WRITE_TOOLS = re.compile(r"adt_(push|edit|write|create|activate|delete|set_transport|generate)")


# --------------------------------------------------------------------------- sources
def norm_lines(text: str) -> list[str]:
    return [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def source_files(src: Path | None) -> dict[str, Path]:
    """OBJECT NAME (upper) -> the file the agent saved it to (`<NAME>.abap` and the like)."""
    out: dict[str, Path] = {}
    if src and src.is_dir():
        for p in sorted(src.iterdir()):
            if p.is_file() and p.suffix.lower() in SOURCE_SUFFIXES:
                out.setdefault(p.stem.upper(), p)
    return out


def fingerprint(path: Path) -> tuple[str, int]:
    lines = norm_lines(path.read_text(encoding="utf-8-sig", errors="replace"))
    while lines and not lines[-1]:
        lines.pop()
    body = "\n".join(lines).encode("utf-8")
    return hashlib.sha256(body).hexdigest(), len(lines)


def evidence_names(path: Path) -> set[str]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = data.get("objects", []) if isinstance(data, dict) else data
    out: set[str] = set()
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict):
            low = {str(k).lower(): v for k, v in row.items()}
            for key in ("name", "obj_name", "object_name"):
                if low.get(key):
                    out.add(str(low[key]).strip().upper())
    return out


def check_names(d: dict, allowed: set[str]) -> list[str]:
    text = json.dumps(d, ensure_ascii=False).upper()
    known = lambda n: n in allowed or any(e.startswith(n + "_") for e in allowed)  # noqa: E731
    return [f"name not in the evidence: {n} -- invented, misspelled, or the object list is incomplete"
            for n in sorted({n for n in NAME.findall(text) if not known(n)})]


def check_lines(d: dict, files: dict[str, Path]) -> tuple[list[str], int]:
    """(findings, number of references verified). A reference whose source was not read is a finding:
    an unverified line is exactly the breakpoint a developer sets in the wrong place."""
    story, deep = parts(d)[1], parts(d)[2]
    found: list[str] = []
    verified = 0
    cache: dict[str, list[str]] = {}

    def lines_of(obj: str) -> list[str] | None:
        key = txt(obj).upper()
        if key not in files:
            return None
        if key not in cache:
            cache[key] = norm_lines(files[key].read_text(encoding="utf-8-sig", errors="replace"))
        return cache[key]

    for i, s in enumerate(lst(story.get("steps")), 1):
        if not isinstance(s, dict) or not isinstance(s.get("code"), dict) or not txt(s["code"].get("text")):
            continue
        src = lines_of(s.get("object"))
        if src is None:
            found.append(f"story step {i}: no source of {s.get('object')} was saved -- its excerpt and line cannot be verified")
            continue
        start = int(s["code"].get("from") or 1)
        excerpt = norm_lines(str(s["code"]["text"]))
        for k, ln in enumerate(excerpt):
            n = start + k
            if n > len(src) or squash(src[n - 1]) != squash(ln):
                have = src[n - 1].strip() if n <= len(src) else "(past the end)"
                found.append(f"story step {i}: excerpt line {n} is not the source's line {n} of {s.get('object')} "
                             f"(source has: {have[:70]!r})")
                break
        else:
            verified += 1
    for i, c in enumerate(lst(deep.get("code_map")), 1):
        if not isinstance(c, dict):
            continue
        src = lines_of(c.get("object"))
        if src is None:
            found.append(f"code map {i}: no source of {c.get('object')} was saved -- line {c.get('line')} cannot be verified")
            continue
        try:
            a = int(c.get("line"))
            b = int(c.get("to") or a)
        except (TypeError, ValueError):
            found.append(f"code map {i}: 'line' is not a number")
            continue
        if not 1 <= a <= b <= len(src):
            found.append(f"code map {i}: lines {a}-{b} do not exist in {c.get('object')} ({len(src)} lines)")
        elif not any(squash(txt(c.get("anchor"))) in squash(src[n - 1]) for n in range(a, b + 1)):
            found.append(f"code map {i}: '{txt(c.get('anchor'))[:50]}' is not on line {a}"
                         + (f"-{b}" if b != a else "") + f" of {c.get('object')} (it has: {src[a - 1].strip()[:60]!r})")
        else:
            verified += 1
    return found, verified


# --------------------------------------------------------------------------- staleness
def stamp(d: dict, files: dict[str, Path], date: str, revisions: dict | None = None) -> list[str]:
    """Write d['versions'] from the sources read for the card. Returns the objects stamped."""
    deep = parts(d)[2]
    vers = {}
    for o in lst(deep.get("objects")):
        name = txt(o.get("name")).upper() if isinstance(o, dict) else ""
        if name in files:
            sha, n = fingerprint(files[name])
            rec = {"sha256": sha, "lines": n, "read": date}
            rev = (revisions or {}).get(name)
            if rev:
                rec["revision"] = rev
            vers[name] = rec
    d["versions"] = vers
    return sorted(vers)


def stale(d: dict, files: dict[str, Path]) -> tuple[list[str], list[str], list[str]]:
    """(changed, unchanged, unchecked) object names, comparing a fresh read with the card's stamp."""
    changed, same, unchecked = [], [], []
    for name, rec in sorted((d.get("versions") or {}).items()):
        if name not in files or not isinstance(rec, dict):
            unchecked.append(name)
            continue
        sha, _ = fingerprint(files[name])
        (same if sha == rec.get("sha256") else changed).append(name)
    return changed, same, unchecked


# --------------------------------------------------------------------------- feedback
def tokens(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9_]+", fold(text).replace("-", "")):
        if len(w) >= 3 and w not in STOP:
            out.add(w)
            for head, alts in SYNONYMS.items():
                if w.startswith(head[:4]) or any(w.startswith(a[:5]) for a in alts):
                    out.add(head)
    return out


def _hit(a: set[str], b: set[str]) -> int:
    return sum(1 for x in a if any(y == x or (len(x) >= 4 and len(y) >= 4 and (y.startswith(x[:4]) or x.startswith(y[:4])))
                                   for y in b))


def feedback(d: dict, complaint: str) -> list[dict]:
    """The steps ordered by how well they match the complaint; score 0 means no match."""
    want = tokens(complaint)
    ranked = []
    for i, s in enumerate(lst(parts(d)[1].get("steps")), 1):
        if not isinstance(s, dict):
            continue
        score = 3 * _hit(want, tokens(" ".join(map(str, lst(s.get("symptoms"))))))
        score += 2 * _hit(want, tokens(" ".join(map(str, lst(s.get("writes")) + lst(s.get("reads")) + lst(s.get("look"))))))
        score += _hit(want, tokens(" ".join([txt(s.get("title")), txt(s.get("detail"))] + list(map(str, lst(s.get("causes")))))))
        ranked.append({"step": i, "score": score, "s": s})
    ranked.sort(key=lambda r: (-r["score"], r["step"]))
    return ranked


def breakpoint_line(s: dict) -> str:
    code = s.get("code") if isinstance(s.get("code"), dict) else None
    if not code or s.get("line") is None:
        return ""
    try:
        k = int(s["line"]) - int(code.get("from") or 1)
        return norm_lines(str(code.get("text", "")))[k].strip()
    except (IndexError, TypeError, ValueError):
        return ""


def feedback_text(d: dict, complaint: str, tr: bool = True) -> tuple[str, int]:
    ranked = feedback(d, complaint)
    head = "Şikâyet" if tr else "Complaint"
    lines = [f"{head}: {complaint.strip()}", ""]
    if not ranked or ranked[0]["score"] < MIN_SCORE:
        lines.append("Kartta bu şikâyete uyan bir adım yok. Tahmin etme: danışmana hangi ekranda ya da adımda "
                     "gördüğünü sor. Adımlar:" if tr else
                     "No step of the card matches. Do not guess: ask where it was seen. The steps:")
        lines += [f"  {r['step']}. {txt(r['s'].get('title'))} ({txt(r['s'].get('object'))})" for r in ranked]
        return "\n".join(lines) + "\n", 3
    best = ranked[0]
    s = best["s"]
    where = txt(s.get("object")) + (f" {txt(s.get('where'))}" if s.get("where") else "")
    lines += [("Adım" if tr else "Step") + f" {best['step']}: {txt(s.get('title'))}",
              ("Nesne" if tr else "Object") + f": {where}"]
    bp_line = breakpoint_line(s)
    if s.get("line") is not None:
        inc = f" (include {txt(s.get('include'))})" if s.get("include") else ""
        lines.append(f"Breakpoint: {txt(s.get('object'))}{inc} " + ("satır" if tr else "line") + f" {s['line']}"
                     + (f"  ->  {bp_line}" if bp_line else ""))
    if s.get("breakpoint"):
        lines.append(("  Ne izlenir" if tr else "  Watch") + f": {txt(s.get('breakpoint'))}")
    lines.append(("Nereye bak" if tr else "Where to look") + ": " + "; ".join(txt(x) for x in lst(s.get("look"))))
    causes = [txt(x) for x in lst(s.get("causes"))][:3]
    for r in ranked[1:]:
        if len(causes) >= 3 or r["score"] < MIN_SCORE:
            break
        causes += [f"{txt(x)} ({'adım' if tr else 'step'} {r['step']})" for x in lst(r["s"].get("causes"))][: 3 - len(causes)]
    lines.append(("Olası nedenler" if tr else "Likely causes") + ":")
    lines += [f"  {n}. {c}" for n, c in enumerate(causes, 1)]
    if len(ranked) > 1 and ranked[1]["score"] >= MIN_SCORE and ranked[1]["score"] >= best["score"] - 1:
        alt = ranked[1]["s"]
        lines.append(("Yakın ikinci aday" if tr else "Close second") + f": {('adım' if tr else 'step')} {ranked[1]['step']}, "
                     f"{txt(alt.get('title'))} ({txt(alt.get('object'))})")
    vers = d.get("versions") or {}
    if vers:
        dates = sorted({str(v.get("read")) for v in vers.values() if isinstance(v, dict) and v.get("read")})
        lines.append("")
        lines.append((f"Kart {dates[-1] if dates else '?'} tarihli koda göre. Satırlara güvenmeden önce kaynağı "
                      f"yeniden oku ve `stale` çalıştır." if tr else
                      f"The card is from code read on {dates[-1] if dates else '?'}. Re-read the source and run "
                      f"`stale` before trusting the lines."))
    lines += ["", "Kod değiştirilmedi; bu bir teşhis yolu. Düzeltme ayrı bir istek." if tr else
              "No code was changed; this is a way to diagnose. A fix is a separate request."]
    text = "\n".join(lines) + "\n"
    assert not WRITE_TOOLS.search(text), "feedback must never name a write tool"
    return text, 0


# --------------------------------------------------------------------------- refresh
def refresh_text(d: dict, questions: int = 0, tr: bool = True) -> str:
    card, story, deep = parts(d)
    out = [f"# {txt(d.get('title'))}", "", txt(card.get("what")), txt(card.get("why")),
           ("Tetik" if tr else "Trigger") + f": {txt(card.get('trigger'))}", "",
           ("Akış" if tr else "Flow") + f" ({txt(story.get('example'))}):"]
    for i, s in enumerate(lst(story.get("steps")), 1):
        if isinstance(s, dict):
            w = ", ".join(lst(s.get("writes")))
            out.append(f"  {i}. {txt(s.get('title'))} — {txt(s.get('object'))}" + (f" (" + ("yazar" if tr else "writes") + f" {w})" if w else ""))
    out += ["", ("En sık bozulduğu yer" if tr else "Where it breaks most often") + ":"]
    out += [f"  - {txt(b.get('where'))}: {txt(b.get('why'))}" for b in lst(card.get("breaks")) if isinstance(b, dict)]
    revs = [r for r in lst(deep.get("revisions")) if isinstance(r, dict) and lst(r.get("objects"))]
    if questions and revs:
        out += ["", ("Sorular (birer birer sor; cevaplar saklanmaz)" if tr else "Questions (one at a time; answers are not kept)") + ":"]
        picked = revs[: max(0, min(questions, 3))]
        out += [f"  {n}. " + (f"\"{txt(r.get('ask'))}\" istenirse hangi nesnelere dokunursun?" if tr else
                              f"If \"{txt(r.get('ask'))}\" is asked, which objects do you touch?")
                for n, r in enumerate(picked, 1)]
        out += ["", ("Ajan için cevap anahtarı (revizyon rehberinden; danışmana gösterme, karşılaştır)" if tr else
                     "Answer key for the agent (from the revision guide; compare, do not show)") + ":"]
        out += [f"  {n}. {', '.join(lst(r.get('objects')))}" + (f"; dokunma: {', '.join(lst(r.get('dont_touch')))}" if lst(r.get("dont_touch")) else "")
                for n, r in enumerate(picked, 1)]
    return "\n".join(out).rstrip() + "\n"
