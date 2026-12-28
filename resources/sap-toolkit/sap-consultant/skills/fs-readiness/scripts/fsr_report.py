"""fs-readiness outputs: one card per FS (Markdown) and one workbook for the whole folder.

The card is what goes back to the module consultant; the workbook is what the technical lead
assigns from. Since 2026-11-20 both keep two kinds of item apart: what a person is ASKED (blockers
and dependencies: coding cannot proceed without them) and the ASSUMPTIONS the developer proceeds
with (listed for objection, never a question). A project standard (Proje_Standartlari.md) closes a
question for every FS; it is applied here, on a view of the records, never to the cache.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import fsr_core as core

CLASS_TR = {core.BLOCK: "Engel", core.DEPEND: "Bağımlılık", core.OPEN: "Varsayım"}
WORKBOOK = "FS_Hazirlik.xlsx"
SUMMARY = "FS_Hazirlik.md"      # beside the workbook, same basename: what an agent reads
FAILED = "HATA"                 # no verdict: the evaluation itself failed (never "could not read")
NEXT_STEP = {
    core.IADE: "Modül danışmanına sorulacaklar listesiyle iade edilir; cevaplar gelince kodlanabilir.",
    core.BAGIMLILIK: "Karşı taraftan beklenen teslimat gelince atanır; FS'te düzeltme gerekmez.",
    core.ACIK: "Geliştiriciye atanır; işaretli varsayımlar testten önce teyit edilir.",
    core.HAZIR: "Geliştiriciye atanır; listedeki varsayımlarla ilerler, kimseye soru gitmez.",
    "OKUNAMADI": "Dosya okunamadı; .docx olarak yeniden kaydedip tekrar çalıştırın.",
}
# Why an evaluation failed, and what to do. A network failure is never "the file could not be read".
FAILURE_TR = {
    "network": ("Ağ/bağlantı hatası (VPN, proxy ya da bağlantı koptu) — belge okundu, sorun belgede değil",
                "Bağlantı gelince aynı komutu yeniden çalıştırın; değerlendirilmiş olanlar önbellekten gelir."),
    "timeout": ("Model süre sınırında cevap vermedi (bağlantı ya da model takıldı)",
                "Aynı komutu yeniden çalıştırın; tekrarlarsa bağlantıyı kontrol edin."),
    "limit": ("Model cevabı en küçük parçada bile çıktı sınırına takıldı",
              "Yeniden çalıştırın; tekrarlarsa bakımcıya bildirin (FS olağan dışı uzun ya da model çok yazıyor)."),
    "refused": ("Model boş ya da JSON'suz cevap verdi (reddetti)",
                "Yeniden çalıştırın; tekrarlarsa başka bir model deneyin."),
    "runner": ("aXet.code / claude çalıştırıcısı hata verdi",
               "Hata metnine bakın (oturum, lisans, model adı); düzelince yeniden çalıştırın."),
    "unparseable": ("Model cevabı çözümlenemedi (JSON bozuk)", "Yeniden çalıştırın; tekrarlarsa bakımcıya bildirin."),
    "coverage": ("Model soruların çoğunu cevaplamadı", "Yeniden çalıştırın; tekrarlarsa bakımcıya bildirin."),
    "error": ("Beklenmeyen hata", "Hata metnini bakımcıya iletin."),
}


DEVELOPER = "GELISTIRICI"


def developer_item(it: dict[str, Any]) -> bool:
    """An assumption that is the developer's own technical decision. A blocker the check lifted to
    an assumption is not one of them: it still has to be confirmed before test, so it always shows."""
    return (it.get("class") == core.OPEN and core.fold(it.get("resolvable_by")) == DEVELOPER
            and not it.get("judge"))


def shown(rec: dict[str, Any], hide_developer: bool) -> list[dict[str, Any]]:
    """The items a person sees. --hide-developer (asked for on 2026-11-20) leaves the developer's
    technical decisions out of the lists; the verdict and the score were decided with them and stay."""
    items = rec.get("items", [])
    return [it for it in items if not developer_item(it)] if hide_developer else list(items)


def asked_items(rec: dict[str, Any], hide_developer: bool = False) -> list[dict[str, Any]]:
    """What goes to a person as a question: blockers first, then dependencies."""
    items = [it for it in shown(rec, hide_developer) if core.asked(it)]
    return sorted(items, key=lambda it: it.get("class") != core.BLOCK)


def assumed_items(rec: dict[str, Any], hide_developer: bool = False) -> list[dict[str, Any]]:
    """What nobody is asked: the developer's assumptions, the ones to confirm before test first."""
    items = [it for it in shown(rec, hide_developer) if not core.asked(it)]
    return sorted(items, key=lambda it: not core.confirm(it))


ASKED_TITLE = "Sorulacaklar"
ASSUMED_TITLE = "Geliştiricinin varsayımları — sorulmaz; itirazın varsa yaz"
CLOSED_TITLE = "Proje standardıyla kapananlar"
CONFIRM_NOTE = "testten önce teyit önerilir"


def hidden(rec: dict[str, Any], hide_developer: bool) -> int:
    return len(rec.get("items", [])) - len(shown(rec, hide_developer))


HIDDEN_NOTE = ("Geliştiricinin kendi vereceği {n} teknik karar listede gösterilmedi "
               "(--hide-developer); karar ve puan onlarla verildi, değişmedi.")


def failure_tr(rec: dict[str, Any]) -> tuple[str, str]:
    return FAILURE_TR.get(rec.get("failure", ""), FAILURE_TR["error"])


def next_step(rec: dict[str, Any]) -> str:
    if rec.get("verdict") == FAILED:
        return failure_tr(rec)[1]
    return NEXT_STEP.get(rec.get("verdict", ""), "")


def verdict_tr(rec: dict[str, Any]) -> str:
    v = rec.get("verdict", "")
    if v == FAILED:
        return "Değerlendirilemedi"
    return core.VERDICT_TR.get(v, "Okunamadı" if v == "OKUNAMADI" else v or "?")


def flat(s: Any) -> str:
    return " ".join(str(s or "").split())


def safe_stem(rel: str, fs_id: str = "") -> str:
    """A card name Windows accepts and two FSs cannot share (a/b and a_b, long names cut short)."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", rel.rsplit(".", 1)[0])[:100].rstrip(" .")
    return f"{stem} [{fs_id[:6]}]" if fs_id else stem


def card(rec: dict[str, Any], hide_developer: bool = False) -> str:
    v = rec.get("verdict", "")
    lines = [f"# {Path(rec['file']).stem}", "",
             f"**Karar: {verdict_tr(rec)}**" + ("  — koşular ayrıştı, teknik lider baksın"
                                                 if rec.get("person_should_look") else ""),
             "", next_step(rec), ""]
    if v == "OKUNAMADI":
        return "\n".join(lines + [rec.get("note", ""), ""])
    if v == FAILED:
        return "\n".join(lines + [f"Neden: {failure_tr(rec)[0]}", "", f"Ayrıntı: {flat(rec.get('note'))}", ""])
    sc = rec.get("score", 0)
    lines += [f"- Hazırlık puanı: {sc} ({core.band(sc)}) — yalnız sıralama içindir, kararı vermez",
              f"- Parçalar: {', '.join(rec.get('parts', [])) or '-'}",
              f"- Özet: {flat(rec.get('summary'))}",
              f"- Koşu: {rec.get('runs_used', 0)} değerlendirme, {rec.get('judged', 0)} engel teyit edildi", ""]
    if hidden(rec, hide_developer):
        lines += [HIDDEN_NOTE.format(n=hidden(rec, hide_developer)), ""]
    asked, assumed = asked_items(rec, hide_developer), assumed_items(rec, hide_developer)
    if asked:
        lines += [f"## {ASKED_TITLE} — cevap gelmeden kodlanamaz", ""]
        for i, it in enumerate(asked, 1):
            lines.append(f"{i}. [{CLASS_TR[it['class']]}] {flat(it['missing'] or it['question'])}")
            if it.get("quote"):
                lines.append(f"   > FS: “{flat(it['quote'])[:300]}”")
            if it.get("judge_reason") and it["class"] != core.BLOCK:
                lines.append(f"   _Teyit: {flat(it['judge_reason'])[:300]}_")
        lines.append("")
    if assumed:
        lines += [f"## {ASSUMED_TITLE}", ""]
        for i, it in enumerate(assumed, 1):
            mark = f" **({CONFIRM_NOTE})**" if core.confirm(it) else ""
            lines.append(f"{i}. {flat(it['missing'] or it['question'])}{mark}")
            if it.get("assume"):
                lines.append(f"   Varsayım: {flat(it['assume'])[:300]}")
            if it.get("judge_reason"):
                lines.append(f"   _Teyit: {flat(it['judge_reason'])[:300]}_")
        lines.append("")
    if rec.get("closed"):
        lines += [f"## {CLOSED_TITLE}", ""]
        lines += [f"{i}. {flat(it.get('question') or it.get('missing'))} → {flat(it.get('decision'))}"
                  for i, it in enumerate(rec["closed"], 1)]
        lines.append("")
    extras = rec.get("extra_blockers") or []
    if extras:
        lines += ["## Doğrulanmamış ek engel önerileri — karara katılmadı, teknik lider bakar", ""]
        lines += [f"- {flat(e.get('topic'))}: {flat(e.get('missing'))}" for e in extras[:6]]
        lines.append("")
    return "\n".join(lines)


def write_cards(out: Path, records: list[dict[str, Any]], hide_developer: bool = False) -> None:
    folder = out / "kartlar"
    folder.mkdir(parents=True, exist_ok=True)
    for rec in records:
        (folder / card_name(rec)).write_text(card(rec, hide_developer), encoding="utf-8")
    set_aside_old_cards(out, records)


def card_name(rec: dict[str, Any]) -> str:
    return f"{safe_stem(rec['file'], rec.get('id', ''))}.md"


def set_aside_old_cards(out: Path, records: list[dict[str, Any]]) -> None:
    """A revised FS gets a new id and so a new card name; the card of its earlier revision, with the
    earlier verdict, must not stand beside it. Only cards the cache knows as the same FS move."""
    written = {card_name(r) for r in records}
    evaluated = {r["file"] for r in records if r.get("verdict") != FAILED}
    moved = []
    for path in sorted((out / ".fsr-cache").glob("*.json")):
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            name = card_name(old)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        src = out / "kartlar" / name
        if old["file"] in evaluated and name not in written and src.is_file():
            aside = out / ".fsr-work" / "eski-kartlar"
            aside.mkdir(parents=True, exist_ok=True)
            src.replace(aside / name)
            moved.append(name)
    if moved:
        print(f"{len(moved)} card(s) of an earlier revision moved to {out / '.fsr-work' / 'eski-kartlar'}; if they were "
              f"placed in docs/_Project/Readiness/ too, remove them there: {', '.join(moved)}")


def cell(s: Any) -> Any:
    """Every text cell: no control character openpyxl refuses (one would fail the whole workbook,
    run after run, from the cache), and never the start of a formula -- file names, folder names
    and model text all come from documents that are not ours."""
    if not isinstance(s, str):
        return s
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    s = ILLEGAL_CHARACTERS_RE.sub(" ", s)
    risky = s.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@") or s[:1] in ("\t", "\r")
    return "'" + s if risky else s


def closed_by(records: list[dict[str, Any]], standard: dict[str, Any]) -> int:
    return sum(1 for rec in records for it in rec.get("closed") or [] if str(it.get("qid")) in standard["qids"])


def write_workbook(out: Path, records: list[dict[str, Any]], hide_developer: bool = False,
                   standards: list[dict[str, Any]] | None = None) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    head_fill, head_font = PatternFill("solid", fgColor="1F3864"), Font(bold=True, color="FFFFFF")
    fills = {core.IADE: "F8CBAD", core.BAGIMLILIK: "FFE699", core.ACIK: "C6E0B4", core.HAZIR: "A9D08E", FAILED: "D9D9D9"}
    wb = Workbook()
    ws = wb.active
    ws.title = "Ozet"
    cols = [("Modül", 10), ("FS", 48), ("Karar", 20), ("Teknik lider baksın", 12), ("Puan", 7), ("Bant", 8),
            ("Ana parça", 16), ("Parçalar", 30), ("Engel", 7), ("Bağımlılık", 10), ("Varsayım", 10),
            ("Teyit önerilen", 10), ("Sonraki adım", 50), ("Özet", 60)]
    if hide_developer:
        cols.insert(12, ("Gizlenen (geliştirici)", 12))
    ws.append([c for c, _ in cols])
    for rec in records:
        items = shown(rec, hide_developer)
        count = lambda k: sum(1 for it in items if it["class"] == k)  # noqa: E731
        row = [rec.get("module", ""), rec["file"], verdict_tr(rec), "evet" if rec.get("person_should_look") else "",
               rec.get("score", ""), core.band(rec["score"]) if "score" in rec else "",
               (rec.get("parts") or [""])[0], ", ".join(rec.get("parts", [])),
               count(core.BLOCK), count(core.DEPEND), count(core.OPEN),
               sum(1 for it in items if core.confirm(it)), next_step(rec), flat(rec.get("summary") or (failure_tr(rec)[0] if rec.get("verdict") == FAILED
                                                            else ""))]
        if hide_developer:
            row.insert(12, hidden(rec, True))
        ws.append([cell(v) for v in row])
        fill = fills.get(rec.get("verdict", ""))
        if fill:
            ws.cell(ws.max_row, 3).fill = PatternFill("solid", fgColor=fill)
    ws2 = wb.create_sheet("Sorular")          # what a person is asked
    cols2 = [("Modül", 10), ("FS", 48), ("Tür", 12), ("Soru", 50), ("Eksik olan", 70), ("FS'teki cümle", 60),
             ("Kim çözer", 14), ("Teyit", 30)]
    ws2.append([c for c, _ in cols2])
    ws3 = wb.create_sheet("Varsayımlar")      # what nobody is asked: the developer proceeds
    cols3 = [("Modül", 10), ("FS", 48), ("Soru", 50), ("Eksik olan", 70), ("Varsayım", 60), ("Kim çözer", 14),
             ("Teyit önerilir", 10)]
    ws3.append([c for c, _ in cols3])
    for rec in records:
        for it in asked_items(rec, hide_developer):
            ws2.append([cell(v) for v in [
                rec.get("module", ""), rec["file"], CLASS_TR[it["class"]], it["question"], flat(it["missing"]),
                flat(it.get("quote")), it.get("resolvable_by", ""), flat(it.get("judge_reason"))]])
        for it in assumed_items(rec, hide_developer):
            ws3.append([cell(v) for v in [
                rec.get("module", ""), rec["file"], it["question"], flat(it["missing"]), flat(it.get("assume")),
                it.get("resolvable_by", ""), "evet" if core.confirm(it) else ""]])
    sheets = [(ws, cols), (ws2, cols2), (ws3, cols3)]
    if standards:                             # only when a standards file applied
        ws4 = wb.create_sheet("Standartlar")
        cols4 = [("Soru", 24), ("Proje kararı", 90), ("Kapanan madde", 12)]
        ws4.append([c for c, _ in cols4])
        for st in standards:
            ws4.append([cell(v) for v in [", ".join(st["qids"]), flat(st["decision"]), closed_by(records, st)]])
        sheets.append((ws4, cols4))
    for sheet, spec in sheets:
        for i, (_, width) in enumerate(spec, 1):
            sheet.column_dimensions[sheet.cell(1, i).column_letter].width = width
            c = sheet.cell(1, i)
            c.fill, c.font = head_fill, head_font
        for row in sheet.iter_rows(min_row=1):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.freeze_panes = "C2" if len(spec) > 3 else "A2"
        sheet.auto_filter.ref = sheet.dimensions
    path = out / WORKBOOK
    try:
        wb.save(path)
    except PermissionError:            # the workbook is open in Excel: keep the work, write beside it
        path = out / f"FS_Hazirlik_{time.strftime('%Y%m%d_%H%M%S')}.xlsx"
        wb.save(path)
        print(f"FS_Hazirlik.xlsx açık; sonuç {path.name} olarak yazıldı")
    return path


def md(s: Any) -> str:
    """One line of model or document text for the Markdown summary: the workbook's sanitizing
    (no control character, never the start of a formula), on one line, no backtick fences."""
    return str(cell(flat(s))).replace("`", "'")


def summary_md(records: list[dict[str, Any]], hide_developer: bool = False) -> str:
    """The whole run for an agent to read: an xlsx read through a tool came back with empty text
    cells (2026-11-18), this cannot. Per FS the decision, then what is asked (with the
    FS sentence it rests on), the developer's assumptions, and what a project standard closed."""
    counts: dict[str, int] = {}
    for rec in records:
        counts[verdict_tr(rec)] = counts.get(verdict_tr(rec), 0) + 1
    lines = ["# FS hazırlık özeti", "",
             f"{len(records)} FS, {time.strftime('%Y-%m-%d %H:%M')}. "
             + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())), "",
             "Karar betiğindir; puan yalnız sıralar. 'Değerlendirilemedi' bir karar değildir: değerlendirme "
             "yapılamadı, nedeni yanında yazar.", "",
             "Yalnız 'Sorulacaklar' bir kişiye soru olarak gider (cevap gelmeden kodlanamaz). Varsayımlar "
             "sorulmaz: geliştirici onlarla ilerler, itirazı olan yazar.", ""]
    total_hidden = sum(hidden(rec, hide_developer) for rec in records)
    if total_hidden:
        lines += [HIDDEN_NOTE.format(n=total_hidden), ""]
    for rec in records:
        lines += [f"## {md(rec['file'])}", "",
                  f"- Karar: **{verdict_tr(rec)}**" + (" (koşular ayrıştı, teknik lider baksın)"
                                                       if rec.get("person_should_look") else "")]
        if rec.get("module"):
            lines.append(f"- Modül: {md(rec['module'])}")
        if rec.get("verdict") == FAILED:
            lines += [f"- Neden: {failure_tr(rec)[0]}", f"- Ayrıntı: {md(rec.get('note'))}"]
        elif rec.get("verdict") == "OKUNAMADI":
            lines.append(f"- Not: {md(rec.get('note'))}")
        else:
            sc = rec.get("score", 0)
            lines += [f"- Puan: {sc} ({core.band(sc)})", f"- Parçalar: {md(', '.join(rec.get('parts', []))) or '-'}",
                      f"- Özet: {md(rec.get('summary'))}"]
        lines.append(f"- Sonraki adım: {next_step(rec)}")
        if hidden(rec, hide_developer):
            lines.append(f"- Gizlenen (geliştiricinin teknik kararları): {hidden(rec, hide_developer)}")
        asked, assumed = asked_items(rec, hide_developer), assumed_items(rec, hide_developer)
        if asked:
            lines += ["", f"### {ASKED_TITLE} ({len(asked)})", ""]
            for i, it in enumerate(asked, 1):
                by = f" [{md(it['resolvable_by'])}]" if it.get("resolvable_by") else ""
                lines.append(f"{i}. [{CLASS_TR.get(it.get('class'), '')}] "
                             f"{md(it.get('missing') or it.get('question'))}{by} (soru {md(it.get('qid'))})")
                if it.get("quote"):
                    lines.append(f"   - FS: \"{md(it['quote'])[:300]}\"")
        if assumed:
            lines += ["", f"### {ASSUMED_TITLE} ({len(assumed)})", ""]
            for i, it in enumerate(assumed, 1):
                by = f" [{md(it['resolvable_by'])}]" if it.get("resolvable_by") else ""
                mark = f" — {CONFIRM_NOTE}" if core.confirm(it) else ""
                lines.append(f"{i}. {md(it.get('missing') or it.get('question'))}{by} "
                             f"(soru {md(it.get('qid'))}){mark}")
                if it.get("assume"):
                    lines.append(f"   - Varsayım: {md(it['assume'])[:300]}")
        if rec.get("closed"):
            lines += ["", f"### {CLOSED_TITLE} ({len(rec['closed'])})", ""]
            lines += [f"{i}. {md(it.get('question') or it.get('missing'))} (soru {md(it.get('qid'))}) → "
                      f"{md(it.get('decision'))}" for i, it in enumerate(rec["closed"], 1)]
        lines.append("")
    return "\n".join(lines)


def write_summary(path: Path, records: list[dict[str, Any]], hide_developer: bool = False) -> Path:
    text = summary_md(records, hide_developer)
    try:
        path.write_text(text, encoding="utf-8")
    except PermissionError:
        path = path.with_name(f"{path.stem}_{time.strftime('%Y%m%d_%H%M%S')}.md")
        path.write_text(text, encoding="utf-8")
    return path


EXPORT_SCHEMA = "fs-readiness/1"
EXPORT_FILE = "FS_Hazirlik.json"
ASSUMPTION_RESOLVERS = {"VARSAYIM", "PARAMETRE"}   # the items whose `assume` is exported as `assumption`


def item_keys(rec: dict[str, Any]) -> list[str]:
    """`<fs id>:<question id>` -- and `#2`, `#3` for a question the FS answers missing more than once
    (the gap candidates share one question), numbered in the record's own order, so the same record
    always gives the same keys. A revised FS has a new id, so its items get new keys. Numbered over
    the record's FULL item list (`all_items` on a view): a project standard that removes an item
    does not move its neighbour's key."""
    seen: dict[str, int] = {}
    keys = []
    for it in rec.get("all_items") or rec.get("items", []):
        qid = str(it.get("qid") or "?")
        seen[qid] = seen.get(qid, 0) + 1
        keys.append(f"{rec.get('id', '')}:{qid}" + (f"#{seen[qid]}" if seen[qid] > 1 else ""))
    return keys


def export_record(rec: dict[str, Any], hide_developer: bool) -> dict[str, Any]:
    left = {id(it) for it in rec.get("items", [])}
    items = []
    for key, it in zip(item_keys(rec), rec.get("all_items") or rec.get("items", [])):
        if id(it) not in left or (hide_developer and developer_item(it)):
            continue                      # closed by a project standard, or hidden
        items.append({"key": key, "qid": it.get("qid", ""), "kind": it.get("class", ""),
                      "kind_tr": CLASS_TR.get(it.get("class"), ""), "question": it.get("question", ""),
                      "missing": flat(it.get("missing")), "quote": flat(it.get("quote")),
                      "resolvable_by": it.get("resolvable_by", "") or "", "impact": it.get("impact", "") or "",
                      "check_note": flat(it.get("judge_reason")), "developer": developer_item(it),
                      "ask": core.asked(it), "confirm": core.confirm(it), "assume": flat(it.get("assume"))})
        # 2026-11-30, asked for Trace Lens: the behaviour the developer goes ahead with unless told
        # otherwise, named, and only where the item IS an assumption (VARSAYIM, PARAMETRE). Read from
        # the cached record, so no model call; a developer item --hide-developer leaves out above
        # never reaches this line.
        if core.fold(it.get("resolvable_by")) in ASSUMPTION_RESOLVERS and flat(it.get("assume")):
            items[-1]["assumption"] = flat(it.get("assume"))
    failed = rec.get("verdict") == FAILED
    return {"id": rec.get("id", ""), "file": rec["file"], "module": rec.get("module", "") or "",
            "verdict": rec.get("verdict", ""), "verdict_tr": verdict_tr(rec),
            "person_should_look": bool(rec.get("person_should_look")), "score": rec.get("score"),
            "band": core.band(rec["score"]) if isinstance(rec.get("score"), int) else "",
            "main_part": (rec.get("parts") or [""])[0], "parts": rec.get("parts", []),
            "summary": flat(rec.get("summary")), "next_step": next_step(rec),
            "counts": {CLASS_TR[c]: sum(1 for it in rec.get("items", []) if it.get("class") == c) for c in CLASS_TR},
            "asked": sum(1 for it in rec.get("items", []) if core.asked(it)),
            "standards": rec.get("standards") or [],
            "hidden_developer": hidden(rec, hide_developer), "evaluated": rec.get("evaluated", ""),
            "catalog": rec.get("catalog", ""), "failure": rec.get("failure", "") if failed else "",
            "items": items}


def write_export(path: Path, records: list[dict[str, Any]], hide_developer: bool = False,
                 standards: list[dict[str, Any]] | None = None) -> Path:
    """One JSON for another tool (Trace Lens reads it, 2026-11-20): every FS, every item with a key that
    stays the same while the FS stays the same. The workbook has no such key; it is for people.
    `records` are already the views (with_standards); `standards` is the project's list for the top."""
    data = {"schema": EXPORT_SCHEMA, "written": time.strftime("%Y-%m-%d %H:%M"), "catalog": core.catalog_version(),
            "hide_developer": hide_developer,
            "standards": [{"qids": st["qids"], "decision": st["decision"], "closed": closed_by(records, st)}
                          for st in standards or []],
            "fs": [export_record(r, hide_developer) for r in records]}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    return path


def with_standards(records: list[dict[str, Any]], standards: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """The records as the reports show them: a project standard closes its questions' items and the
    verdict is recomputed from the rest. Views only; the cache records are never rewritten."""
    return [core.apply_standards(r, standards) for r in records] if standards else list(records)


def write_all(out: Path, records: list[dict[str, Any]], hide_developer: bool = False,
              standards: list[dict[str, Any]] | None = None) -> tuple[Path, Path]:
    """Cards, the workbook, and the Markdown summary beside it under the workbook's basename."""
    records = with_standards(records, standards)
    write_cards(out, records, hide_developer)
    book = write_workbook(out, records, hide_developer, standards)
    write_export(out / EXPORT_FILE, records, hide_developer, standards)
    return book, write_summary(book.with_suffix(".md"), records, hide_developer)
