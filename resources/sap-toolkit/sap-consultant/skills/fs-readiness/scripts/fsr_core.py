"""fs-readiness core: everything that is code, not model.

Reading an FS into plain text, finding the places it stops short, building the
question sheet from the catalog, checking quotes against the FS, and turning the
model's closed answers into a verdict. Nothing here calls a model, so every
function gives the same result every time -- which is the point of the design:
the model answers narrow questions, this file decides.

Measured on a 15-FS pilot (2026-11-18, three versions): the verdict is stable
when the model never scores and never decides; see SKILL.md.

Since 2026-11-20 one principle orders the rules: the FS must become codable with the
answers. What blocks coding is asked (BLOCK, DEPEND); everything else is an assumption
the developer proceeds with (OPEN) and nobody is asked. On 100 FS of a customer project
the earlier rules listed 1,561 items, 15.6 per FS, 60 % of them such assumptions.
"""
from __future__ import annotations

import collections
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import doc_text  # noqa: E402  (this skill's copy of office-tools/lib/doc_text.py)

SKILL_DIR = Path(__file__).resolve().parent.parent
REFS = SKILL_DIR / "references"

# Answer classes. A quote the FS does not contain turns VAR into BELIRSIZ first.
OK, BLOCK, DEPEND, OPEN = "OK", "BLOCK", "DEPEND", "OPEN"
IADE, BAGIMLILIK, ACIK, HAZIR = "IADE", "BAGIMLILIK", "ACIK", "HAZIR"
VERDICT_TR = {IADE: "İade", BAGIMLILIK: "Bağımlılık bekliyor", ACIK: "Hazır, teyit önerilir", HAZIR: "Hazır"}
E_WEIGHT, A_WEIGHT = 3, 1
RETIRED = "X"           # a catalog line that keeps its number and is never asked (ids must not shift)
ADAPT_BLOCKS = 3        # the first run already shows this many blockers -> runs 2 and 3 add nothing
MAX_GAPS = 10

# Component types the detector may emit for a kind the catalog names differently.
TYPE_ALIASES = {
    "QUERY_SERVICE": "SYNC_SERVICE", "EXT_QUERY": "SYNC_SERVICE", "EXT_SERVICE_CALL": "SYNC_SERVICE",
    "DMS_DOC_CREATE_LINK": "DOC_ATTACH", "DMS_OBJECT_LINK": "DOC_ATTACH",
    "OTOMATIK_MUHASEBE_BELGESI": "AUTO_POSTING", "CDS_VIEW": "REPORT",
    "PUAN_HESAPLAMA": "LOGIC_ENH", "HESAPLAMA_PROGRAMI": "LOGIC_ENH", "ON_BEHALF_ENTRY": "LOGIC_ENH",
    "ARAMA_YARDIMI": "SCREEN_ENH",
}


# ----------------------------------------------------------------- reading

def read_fs(path: Path) -> str:
    """FS -> plain text with '## ' headings and '| a | b |' table rows, .docx, .md and .txt, by the
    kit's one document reader (doc_text.py, synced from office-tools/lib). What the Word file
    embeds -- HTML screen mock-ups, Excel field lists -- follows under '# Ekler', so a quote taken
    from an attachment verifies like any other (2026-11-20: 42 of 97 FS carried such attachments
    and the old reader dropped them, so the screens were judged missing)."""
    if path.suffix.lower() not in (".docx", ".md", ".txt"):
        raise ValueError(f"unsupported file type {path.suffix.lower()}: save it as .docx")
    return doc_text.read_text(path)


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def norm(s: str) -> str:
    s = s.replace("|", " ").replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().casefold()


_FOLD = str.maketrans("İIıÇçŞşĞğÜüÖö", "IIICCSSGGUUOO")


def fold(s: Any) -> str:
    """A model's enum value -> one spelling: 'gerçek engel ', 'GERÇEK_ENGEL' -> 'GERCEK_ENGEL'."""
    return re.sub(r"[\s-]+", "_", str(s or "").strip().translate(_FOLD).upper())


MIN_QUOTE_CHARS, MIN_QUOTE_WORDS = 12, 3


def quote_ok(quote: str, text_norm: str) -> bool:
    """Every part of a quote (CELISKI gives two, joined by '|||') must be in the FS, and be a
    real sentence: '.' or 'a' is in every text, and would turn any gap into an answer."""
    parts = [norm(p) for p in (quote or "").split("|||")]
    parts = [p for p in parts if p]
    return bool(parts) and all(len(p) >= MIN_QUOTE_CHARS and len(p.split()) >= MIN_QUOTE_WORDS
                               and p in text_norm for p in parts)


# ----------------------------------------------------------------- gaps (G5.n)

_MARK = re.compile(r"\b(TBD|netleş\w*|belirlenecek|belirtilecek|iletilecek|paylaşılacak|ileride|daha sonra)\b"
                   r"|\*\*\*|\?\?", re.I)
_TEMPLATE = re.compile(r"doldurulacakt|\(Saat/Gün/Ay\)|Bağlı İşlem Kodları", re.I)
_ANNOUNCE = re.compile(r"aşağıda(ki)?\b|following|below:", re.I)
_ORDER = {"YARIM": 0, "BOŞ BÖLÜM": 1, "İŞARET": 2}


def gap_candidates(text: str) -> list[str]:
    """Places where the FS stops short. The model only judges these (an open-ended
    'find what is missing' question split the runs 6 times in 10 in the pilot).

    YARIM      a paragraph ending with ':' or announcing a list that no table follows
    BOŞ BÖLÜM  a heading with nothing under it (template '(… doldurulacaktır)' lines skipped)
    İŞARET     an explicit placeholder: TBD, netleşecek, belirlenecek, ***, ??

    Only the FS's own body: a mock-up's 'Malzeme numarası:' label is not a sentence that stops short.
    """
    lines = [ln.strip() for ln in doc_text.body_of(text).splitlines()]
    real = [i for i, ln in enumerate(lines) if ln and ln != "[RESİM]" and not _TEMPLATE.search(ln)]

    def nxt(i: int) -> str:
        return next((lines[j] for j in real if j > i), "")

    found: list[tuple[str, str]] = []
    for i in real:
        s = lines[i]
        if s.startswith("# "):
            continue
        if s.startswith("## "):
            n = nxt(i)
            if not n or n.startswith("## "):
                found.append(("BOŞ BÖLÜM", s[3:]))
            continue
        if s.startswith("|"):
            found += [("İŞARET", c.strip()) for c in s.strip("|").split("|") if _MARK.search(c)]
            continue
        if (s.endswith(":") or _ANNOUNCE.search(s)) and len(s) > 15 and not nxt(i).startswith("|"):
            found.append(("YARIM", s))
        elif _MARK.search(s):
            found.append(("İŞARET", s))
    seen, out = set(), []
    for kind, c in sorted(found, key=lambda kc: _ORDER[kc[0]]):
        if c[:120] not in seen:
            seen.add(c[:120])
            out.append(f"{kind}: {c[:300]}")
    return out[:MAX_GAPS]


# ----------------------------------------------------------------- catalog and questions

def load_catalog(path: Path | None = None, retired: bool = False) -> dict[str, list[dict[str, str]]]:
    """references/CATALOG.md -> {"GENEL": [...], "<TYPE>": [...]}; the markdown is the one source.

    A part's question id is its position (`FORM.5`), and another tool stores answers under
    `<fs id>:<question id>`. So a question that is no longer asked is not deleted: its line becomes
    `- X:` (a general row gets kind `X`), it is counted for the numbering and left out of the result.
    `retired=True` returns those lines too (a test holds the numbering with it)."""
    md = (path or REFS / "CATALOG.md").read_text(encoding="utf-8")
    cat: dict[str, list[dict[str, str]]] = {"GENEL": []}
    for m in re.finditer(r"^\| (G\w+) \| (.+?) \| ([EAX]) \|$", md, re.M):
        if retired or m[3] != RETIRED:
            cat["GENEL"].append({"id": m[1], "q": m[2], "kind": m[3]})
    for block in re.split(r"^### ", md, flags=re.M)[1:]:
        head, *body = block.splitlines()
        code = head.split("—")[0].strip()
        qs = [(ln[2], ln[5:].strip()) for ln in body if re.match(r"^- [EAX]: ", ln)]
        cat[code] = [{"id": f"{code}.{i + 1}", "q": q, "kind": k} for i, (k, q) in enumerate(qs)
                     if retired or k != RETIRED]
    return cat


def part_types(components: list[dict[str, Any]], catalog: dict[str, Any]) -> list[str]:
    """Detected components -> catalog types, primary first, unknown and duplicate dropped."""
    ordered = sorted(components, key=lambda c: not c.get("primary"))
    out: list[str] = []
    for c in ordered:
        t = str(c.get("type", "")).upper().removeprefix("YENI:")
        t = TYPE_ALIASES.get(t, t)
        if t in catalog and t != "GENEL" and t not in out:
            out.append(t)
    return out


def question_sheet(text: str, types: list[str], catalog: dict[str, Any]) -> list[dict[str, str]]:
    general = catalog["GENEL"]
    gaps = [{"id": f"G5.{i + 1}", "kind": "E", "candidate": g,
             "q": "Betiğin bulduğu bu yer, kodlamaya başlamak için gereken bir iş bilgisini eksik mi "
                  "bırakıyor? (FS'in başka bir yerinde cevabı varsa VAR + o yerden alıntı; şablon metni ya da "
                  "önemsizse UYGULANMAZ) — " + g}
            for i, g in enumerate(gap_candidates(text))]
    return general[:4] + gaps + general[4:] + [q for t in types for q in catalog[t]]


# ----------------------------------------------------------------- scoring

ANSWERS = {"VAR", "EKSIK", "BELIRSIZ", "CELISKI", "UYGULANMAZ", "YOK"}
RESOLVERS = {"SISTEM", "GELISTIRICI", "PARAMETRE", "KARSI_TARAF", "VARSAYIM", "IS_BIRIMI"}
IMPACT_RANK = {"": 0, "DUSUK": 1, "ORTA": 2, "YUKSEK": 3}


def klass(q: dict[str, str], a: dict[str, Any], text_norm: str) -> str:
    """One answer -> OK / BLOCK / DEPEND / OPEN. Anything the model did not say in the agreed
    words (unanswered, 'N/A', a typo) is an OPEN point a person sees -- never a blocker and
    never a pass, so a formatting slip cannot decide an FS either way.

    IS_BIRIMI blocks on ANY question (2026-11-20; before, only on an E question): by EVAL.md's own
    definition it means no reasonable assumption exists or a wrong one reshapes the logic, and that
    stops coding whatever letter the catalog gave the question. Every BLOCK still goes to the check."""
    ans, by = fold(a.get("answer")), fold(a.get("resolvable_by"))
    if ans not in ANSWERS:
        return OPEN
    if ans == "VAR" and not quote_ok(a.get("quote", ""), text_norm):
        ans = "BELIRSIZ"
    if ans in ("VAR", "UYGULANMAZ", "YOK"):
        return OK
    if q["kind"] == "E" and ans == "CELISKI":
        return BLOCK
    if by == "KARSI_TARAF":
        return DEPEND
    if by == "IS_BIRIMI" or (q["kind"] == "E" and by == ""):
        return BLOCK
    return OPEN


def verdict(classes: dict[str, str], answers: dict[str, dict[str, Any]]) -> str:
    """No count decides: five harmless assumptions are the same HAZIR as none (the count rule on
    open points went on 2026-11-20, as the one on blockers had in the pilot)."""
    vals = list(classes.values())
    if BLOCK in vals:                       # how many is shown beside it; a count threshold flipped it
        return IADE
    if DEPEND in vals:
        return BAGIMLILIK
    if any(c == OPEN and fold(answers.get(q, {}).get("impact")) == "YUKSEK" for q, c in classes.items()):
        return ACIK
    return HAZIR


def asked(item: dict[str, Any]) -> bool:
    """An item a person is asked: coding cannot proceed without the answer (BLOCK) or without
    another system's / team's delivery (DEPEND). Everything else is the developer's assumption."""
    return item.get("class") in (BLOCK, DEPEND)


def confirm(item: dict[str, Any]) -> bool:
    """An assumption worth confirming before test: a wrong guess is expensive (impact YUKSEK), or it
    was a blocker the check lifted. Still not a question -- the developer proceeds."""
    return item.get("class") == OPEN and (fold(item.get("impact")) == "YUKSEK" or bool(item.get("judge")))


def items_verdict(items: list[dict[str, Any]]) -> str:
    """The verdict from a list of items alone (class, impact, judge): the rules of verdict() and the
    lifted-blocker rule of apply_judge, so a report can recompute it after a project standard has
    closed some items, without a model call."""
    classes = [it.get("class") for it in items]
    if BLOCK in classes:
        return IADE
    if DEPEND in classes:
        return BAGIMLILIK
    return ACIK if any(confirm(it) for it in items) else HAZIR


def score(classes: dict[str, str], kinds: dict[str, str]) -> int:
    w = {q: E_WEIGHT if kinds[q] == "E" else A_WEIGHT for q in classes}
    total = sum(w.values())
    return round(100 * sum(w[q] for q, c in classes.items() if c == OK) / total) if total else 0


def band(n: int) -> str:
    return "yüksek" if n >= 70 else "orta" if n >= 40 else "düşük"


MIN_COVERAGE = 0.9      # a run that answers fewer questions than this is asked again, then fails


def answer_list(raw: Any) -> list[dict[str, Any]]:
    items = raw.get("answers", []) if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    return [a for a in items if isinstance(a, dict)]


def coverage(questions: list[dict[str, str]], answers: list[dict[str, Any]]) -> float:
    got = {str(a.get("qid")) for a in answers if fold(a.get("answer")) in ANSWERS}
    return sum(q["id"] in got for q in questions) / len(questions) if questions else 1.0


def classify_run(questions: list[dict[str, str]], answers: list[dict[str, Any]], text: str) -> dict[str, str]:
    by_id = {str(a.get("qid")): a for a in answers}
    tn = norm(text)
    return {q["id"]: klass(q, by_id.get(q["id"], {}), tn) for q in questions}


def clear_after_one(classes: dict[str, str], answers: list[dict[str, Any]]) -> bool:
    """Adaptive runs: one run is enough when it is far from every boundary."""
    v = verdict(classes, {str(a.get("qid")): a for a in answers})
    return v == HAZIR or (v == IADE and list(classes.values()).count(BLOCK) >= ADAPT_BLOCKS)


def combine(questions: list[dict[str, str]], runs: list[list[dict[str, Any]]], text: str) -> dict[str, Any]:
    """Majority class per question over the runs. Without a majority the question is an OPEN
    point carrying the highest impact any run gave it, so a split cannot hide a risk."""
    qs = {q["id"]: q for q in questions}
    per_run = [classify_run(questions, r, text) for r in runs]
    answers = [{str(a.get("qid")): a for a in r} for r in runs]
    majority, split, pick = {}, [], {}
    for qid in qs:
        c = collections.Counter(pr[qid] for pr in per_run)
        top, n = c.most_common(1)[0]
        majority[qid] = top if n * 2 > len(runs) else OPEN
        if len(c) > 1:
            split.append(qid)
        same = [answers[i][qid] for i, pr in enumerate(per_run) if pr[qid] == majority[qid] and qid in answers[i]]
        every = [ans[qid] for ans in answers if qid in ans]
        chosen = dict(same[0]) if same else (dict(every[0]) if every else {})
        if every:
            chosen["impact"] = max((fold(a.get("impact")) for a in every), key=lambda x: IMPACT_RANK.get(x, 0))
        pick[qid] = chosen
    run_verdicts = [verdict(pr, answers[i]) for i, pr in enumerate(per_run)]
    kinds = {qid: q["kind"] for qid, q in qs.items()}
    return {
        "verdict": verdict(majority, pick), "run_verdicts": run_verdicts,
        "person_should_look": len(set(run_verdicts)) > 1,
        "score": score(majority, kinds), "run_scores": [score(pr, kinds) for pr in per_run],
        "classes": majority, "kinds": kinds,
        "items": [{"qid": qid, "class": c, "question": qs[qid]["q"], "kind": qs[qid]["kind"],
                   "missing": str(pick[qid].get("missing", "")), "quote": str(pick[qid].get("quote", "")),
                   "resolvable_by": fold(pick[qid].get("resolvable_by")), "impact": pick[qid].get("impact", ""),
                   "assume": str(pick[qid].get("assume", "") or "")}
                  for qid, c in majority.items() if c != OK],
        "split": split,
    }


JUDGE_KEEP, JUDGE_WAIT, JUDGE_LIFT, JUDGE_ANSWERED = "ENGEL", "BEKLE", "KALKAR", "FS_TE_VAR"


def judge_class(v: dict[str, Any], text_norm: str) -> str:
    """Only the two named lifts lift; anything unrecognised keeps the blocker, and 'it is in
    the FS' counts only with a quote the FS really contains."""
    kind = fold(v.get("verdict"))
    if kind == "FS_TE_VAR":
        return JUDGE_ANSWERED if quote_ok(v.get("quote", ""), text_norm) else JUDGE_KEEP
    if kind in ("ACIK_NOKTA", "SISTEM"):
        return JUDGE_LIFT
    if kind == "KARSI_TARAF":
        return JUDGE_WAIT
    return JUDGE_KEEP


def judge_list(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict):
        raw = next((v for v in raw.values() if isinstance(v, list)), [])
    return [v for v in raw if isinstance(v, dict)] if isinstance(raw, list) else []


def apply_judge(result: dict[str, Any], judge_runs: list[list[dict[str, Any]]], text: str) -> dict[str, Any]:
    """Majority of the judge runs per blocker; no majority keeps the blocker (a person decides)."""
    tn = norm(text)
    blocks = [it for it in result["items"] if it["class"] == BLOCK]
    split = False
    for n, it in enumerate(blocks, 1):
        mine = [next((v for v in jr if str(v.get("no")) == str(n)), {}) for jr in judge_runs]
        votes = collections.Counter(judge_class(v, tn) for v in mine)
        top, k = votes.most_common(1)[0] if votes else (JUDGE_KEEP, 0)
        it["judge"] = top if k * 2 > len(judge_runs) else JUDGE_KEEP
        split = split or len(votes) > 1
        it["judge_reason"] = next((str(v.get("reason", "")) for v in mine if v.get("reason")), "")
        it["class"] = {JUDGE_WAIT: DEPEND, JUDGE_LIFT: OPEN, JUDGE_ANSWERED: OK}.get(it["judge"], BLOCK)
        result["classes"][it["qid"]] = it["class"]
    result["answered_in_fs"] = [it for it in blocks if it["class"] == OK]
    result["items"] = [it for it in result["items"] if it["class"] != OK]
    # a blocker the check turned into an assumption still has to be confirmed before test: confirm()
    result["verdict"] = items_verdict(result["items"])
    result["score"] = score(result["classes"], result["kinds"])
    result["judged"] = len(blocks)
    result["person_should_look"] = result["person_should_look"] or split
    return result


# ----------------------------------------------------------------- project standards

STANDARDS_FILE = "Proje_Standartlari.md"


def table_rows(text: str) -> list[list[str]]:
    """The data rows of every Markdown table in the text: no separator row, and no header (the row
    right above a separator)."""
    rows: list[list[str]] = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in (ln[1:-1] if ln.endswith("|") and len(ln) > 1 else ln[1:]).split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            if rows:
                rows.pop()
            continue
        rows.append(cells)
    return rows


def parse_standards(text: str, catalog: dict[str, list[dict[str, str]]] | None = None
                    ) -> tuple[list[dict[str, Any]], list[str]]:
    """Proje_Standartlari.md -> ([{"qids": [...], "decision": "..."}], the ids it refused).

    One row answers a question for every FS of the project: FIRST cell the question id(s), comma
    separated; LAST cell the project's decision; a row with no decision is ignored. Only an `A`
    question of the catalog may be standardised: an E question, G5.n and anything unknown is what
    the FS itself has to say, so it is refused (and named to the user), never applied."""
    catalog = catalog or load_catalog()
    allowed = {q["id"] for qs in catalog.values() for q in qs if q["kind"] == "A"}
    standards: list[dict[str, Any]] = []
    refused: list[str] = []
    taken: set[str] = set()
    for cells in table_rows(text):
        if len(cells) < 2 or not cells[-1]:
            continue
        ids = [c.strip().strip("`") for c in cells[0].split(",") if c.strip()]
        good = [i for i in ids if i in allowed and i not in taken]
        refused += [i for i in ids if i not in allowed]
        taken.update(good)
        if good:
            standards.append({"qids": good, "decision": cells[-1]})
    return standards, refused


def apply_standards(rec: dict[str, Any], standards: list[dict[str, Any]]) -> dict[str, Any]:
    """A VIEW of a record for the reports; the record itself (and the cache) is never changed.
    Items whose question a standard answers leave `items` and are listed under `closed` with the
    decision; the verdict is recomputed from what remains; the score stays. `all_items` keeps the
    full list, so an item's export key does not move when a standard removes its neighbour."""
    by_qid = {q: n for n, s in enumerate(standards) for q in s["qids"]}
    items = rec.get("items") or []
    hit = [by_qid.get(str(it.get("qid"))) for it in items]
    if all(n is None for n in hit):
        return rec
    keep = [it for it, n in zip(items, hit) if n is None]
    closed = [{**it, "decision": standards[n]["decision"]} for it, n in zip(items, hit) if n is not None]
    per = []
    for n, s in enumerate(standards):
        qids = sorted({str(it.get("qid")) for it, m in zip(items, hit) if m == n})
        if qids:
            per.append({"qids": qids, "decision": s["decision"], "closed": hit.count(n)})
    view = {**rec, "items": keep, "all_items": items, "closed": closed, "standards": per}
    if rec.get("verdict") in VERDICT_TR:
        view["verdict"] = items_verdict(keep)
    return view


def catalog_version() -> str:
    """Changing the catalog, a prompt, the rules in this file or the document reader invalidates
    every cached result: a reader that now sees an FS's attachments gives the model another text.
    Line endings are normalised: a CRLF checkout and a SharePoint copy are the same version."""
    h = hashlib.sha256()
    for p in ([REFS / n for n in ("CATALOG.md", "DETECT.md", "EVAL.md", "JUDGE.md")]
              + [Path(__file__), Path(doc_text.__file__)]):
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:12]


def parse_model_json(raw: str) -> Any:
    """The model's final answer -> JSON (it may wrap the JSON in prose or a code fence)."""
    raw = raw.strip()
    try:                                   # plain JSON first: a quote may itself contain ```
        return json.loads(raw)
    except ValueError:
        pass
    fence = re.search(r"```(?:json)?\s*(.+?)```", raw, re.S)
    if fence:
        try:
            return json.loads(fence.group(1).strip())
        except ValueError:
            pass
    # the outermost JSON value starts at whichever bracket comes first
    pairs = sorted(((raw.find(o), o, c) for o, c in (("[", "]"), ("{", "}")) if raw.find(o) != -1))
    for i, _, closer in pairs:
        j = raw.rfind(closer)
        if j > i:
            try:
                return json.loads(raw[i:j + 1])
            except ValueError:
                continue
    raise ValueError("no JSON in the model's answer")
