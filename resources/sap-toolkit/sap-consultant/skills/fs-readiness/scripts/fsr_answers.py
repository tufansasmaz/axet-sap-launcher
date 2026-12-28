"""The answers sheet of one FS: what was asked, with an empty cell for the answer.

Written by `fsr.py answers`, filled by a person (or by the agent from what the person said), read by
the FS writer's fs_revise.py, which puts each answer into the FS. A row is named by its question id
and not by the export key: a revised FS has a new content id, and the question that comes back must
be recognised as the one that was already answered.

A catalog question (NOTIFICATION.5) is the same question in every version of the FS. The gap
candidates (G5.1, G5.2) and a question asked twice (G7#2) are only counted through the text, so
after a revision the number can name another gap: there an answer stays with its row only when the
row still says the same words or quotes the same sentence. One that finds no row goes under "Kapananlar", where the writer does
not read it; it is never moved to a question it was not given for.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import fsr_core as core
import fsr_report as report

FOLDER = "cevaplar"
WHO_TR = {"IS_BIRIMI": "iş birimi", "KARSI_TARAF": "karşı taraf", "SISTEM": "geliştirici", "GELISTIRICI": "geliştirici",
          "VARSAYIM": "teyit", "PARAMETRE": "teyit"}
HEAD = """# Cevaplar — {stem}

FS: `{file}`

**Cevap** hücresi dolan satır FS'e işlenir; boş kalan açık kalır. Cevap iş biriminin sözüdür: değer
(limit, süre, sistem, mesaj metni) cevapta yazmıyorsa FS'e de yazılmaz. Hücrede `|` kullanmayın.

"""
COLUMNS = "| Madde | Eksik olan | FS'teki cümle | Kim | Cevap |\n|---|---|---|---|---|\n"
CLOSED = "\n## Kapananlar\n\nFS'e işlenmiş ya da artık sorulmayan sorular ve cevapları. Yeniden işlenmez.\n\n"
COUNTED = re.compile(r"G5(\.|$)|.*#\d+$")


def _one(text: Any) -> str:
    return " ".join(str(text or "").replace("|", "/").split())


def short_keys(rec: dict[str, Any]) -> list[str]:
    """The export keys without the FS id: NOTIFICATION.5, G5.1#2."""
    return [k.split(":", 1)[1] for k in report.item_keys(rec)]


def to_answer(rec: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """What a person is asked, then the assumptions worth confirming before test."""
    left = {id(it) for it in rec.get("items", [])}
    rows = [(k, it) for k, it in zip(short_keys(rec), rec.get("all_items") or rec.get("items", []))
            if id(it) in left and (core.asked(it) or core.confirm(it))]
    return sorted(rows, key=lambda r: (not core.asked(r[1]), r[1].get("class") != core.BLOCK))


def answered(text: str) -> list[list[str]]:
    """The filled rows of a sheet, the closed ones too: [item, missing, quote, who, answer]. A `|` typed
    into the answer is part of it: such a row must not be read as a row without one."""
    rows = [[c[0].strip("` "), *c[1:4], " / ".join(x for x in c[4:] if x)] for c in core.table_rows(text) if len(c) >= 5]
    return [r for r in rows if r[0] and r[-1]]


def _same(old: list[str], key: str, what: str, quote: str, counted: bool, quotes: list[str]) -> bool:
    """`quotes`: every quote of the old and the new rows; one that two gaps share proves nothing."""
    if not counted:
        return old[0] == key
    if old[0].split("#")[0].split(".")[0] != key.split("#")[0].split(".")[0]:
        return False
    if core.fold(old[1]) == core.fold(what):
        return True
    q = core.fold(quote)
    return bool(q) and core.fold(old[2]) == q and quotes.count(q) == 2


def sheet_path(out: Path, rel: str) -> Path:
    """One sheet per FS: a name another FS already took (a/b and a_b, two long names) gets a mark."""
    path = out / FOLDER / f"{report.safe_stem(rel)}.md"
    if path.is_file() and f"FS: `{rel}`" not in path.read_text(encoding="utf-8-sig"):
        path = path.with_name(f"{path.stem} [{hashlib.sha1(rel.encode('utf-8')).hexdigest()[:6]}].md")
    return path


def write(out: Path, rec: dict[str, Any]) -> dict[str, Any]:
    """Write or refresh one FS's sheet. A filled row is never lost: one whose question is still open
    after the FS was revised is reported (`again`), one whose question is gone is `closed`; a counted
    one that has just gone is named (`check`): the same gap in new words looks the same as a closed one."""
    path = sheet_path(out, rec["file"])
    before = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
    old = answered(before)
    waiting = [r[0] for r in answered(before.split("\n## Kapananlar")[0])]
    items = to_answer(rec)
    bases = [k.split("#")[0] for k, _ in items] + [o[0].split("#")[0] for o in old if "#" in o[0]]
    quotes = [core.fold(_one(it.get("quote"))[:300]) for _, it in items] + [core.fold(o[2]) for o in old]
    lines, fresh, again = [], [], []
    for key, it in items:
        what = _one(it.get("missing") or it.get("question"))
        if not core.asked(it) and it.get("assume"):
            what += f" (varsayım: {_one(it['assume'])})"
        who = WHO_TR.get(core.fold(it.get("resolvable_by")), "iş birimi" if core.asked(it) else "teyit")
        quote = _one(it.get("quote"))[:300]
        counted = bool(COUNTED.match(key)) or bases.count(key) > 1
        hit = next((o for o in old if _same(o, key, what, quote, counted, quotes)), None)
        if hit:
            old = [o for o in old if o is not hit]
        (again if hit else fresh).append(key)
        lines.append(f"| {key} | {what} | {quote} | {who} | {_one(hit[-1]) if hit else ''} |")
    text = HEAD.format(stem=Path(rec["file"]).stem, file=rec["file"]) + COLUMNS + "\n".join(lines) + "\n"
    if old:
        text += CLOSED + COLUMNS + "\n".join("| " + " | ".join(_one(c) for c in o) + " |" for o in old) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return {"path": path, "open": fresh, "again": again, "closed": [o[0] for o in old],
            "check": [o[0] for o in old if o[0] in waiting and COUNTED.match(o[0])]}
