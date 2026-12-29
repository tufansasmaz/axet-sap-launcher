#!/usr/bin/env python3
"""Quality-gate run + scoreboard for `abap-code-checker`.

Sibling of case.py. Same doctrine, different shape: a code review is not an
open-ended investigation, it is a FIXED set of gates that each end in a
verdict. So the ledger here is keyed by gate, and the primary output is a
scoreboard — because "standardise code quality" fails the moment two
consultants render the result two different ways.

    py quality.py new    --object ZCL_SD_DELIVERY_ADDR --type class --system DEV/100
    py quality.py gate   --run quality/ZCL_... --gate atc --status pass --raw .tmp/atc.txt
    py quality.py finding --run quality/ZCL_... --severity major --gate atc --where "..." --what "..."
    py quality.py limit  --run quality/ZCL_... --what "..." --why "..." --where "..."
    py quality.py board  --run quality/ZCL_...      # the deliverable table
    py quality.py check  --run quality/ZCL_...      # exit 1 = do not release

Design rules that must not regress:

  * A gate that was never run is NOT a pass. `not-run` is a distinct status and
    it renders in the scoreboard as its own row. The failure mode this exists to
    stop is a green board produced by skipping four of six checks.

  * `--status pass` on a MACHINE gate (syntax / atc / unit) REQUIRES --raw. The
    same load-bearing rule as case.py's `observed`: without it the row records
    that the model said a check passed, not that a check ran.

  * `--gate unit --tests 0` can never be `pass`. It is coerced to `warn`.
    "passed 0, failed 0" is the most dangerous green in the ABAP toolchain — it
    reads as a pass to every junior who has ever seen it, and it means nothing
    ran: there are no tests, or SAP skipped them (risk level above the client's
    limit). A raw result with a `warning` or `skipped_classes` cannot be `pass`
    either, however many other tests ran, and the board names the classes.

  * An ATC run on variant DEFAULT is flagged. DEFAULT is SAP's variant, not the
    customer's; a clean DEFAULT run says nothing about the customer's rules.

  * Append-only. Nothing here rewrites a line.
  * All I/O pins encoding="utf-8" — Windows cp1252 mangles Turkish silently.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except (AttributeError, OSError):  # pragma: no cover
        pass

# The six gates, in board order. Three are machine-run and reproducible; three
# are judgment, read off source that a tool returned. Both kinds are recorded
# the same way — the difference is that the machine ones cannot be passed
# without an artifact.
GATES = {
    "syntax": ("Sözdizimi", "adt_syntax_check", True),
    "atc": ("ATC", "adt_atc_check", True),
    "unit": ("Birim testi", "adt_unit_test", True),
    "cleancore": ("Clean Core", "adt_get_source + clean-core", False),
    "conventions": ("Standartlar", "adt_get_source", False),
    "impact": ("Etki alanı", "adt_where_used", False),
}
MACHINE_GATES = {k for k, v in GATES.items() if v[2]}

STATUS = ("pass", "warn", "fail", "not-run")
SEVERITY = ("blocker", "major", "minor")

# ATC priority → our severity. Recorded explicitly so nobody quietly downgrades
# a priority-1 finding into a "minor" to get a green board.
ATC_PRIORITY = {1: "blocker", 2: "major", 3: "minor", 4: "minor"}

# A no-break space ties each mark to its word: in a narrow column the square
# printed on one line and "ÇALIŞMADI" on the next.
MARK = {"pass": "✅\u00a0GEÇTİ", "warn": "⚠️\u00a0UYARI", "fail": "❌\u00a0KALDI",
        "not-run": "⬜\u00a0ÇALIŞMADI"}

# The board in two languages (--lang tr|en, default tr). The fixed words are the master's
# "board" table in plugins/office-tools/lib/doc_language.json; scripts/test_doc_language.py holds
# this table equal to it. The stored run (run.json, gates.jsonl) is language-free: only the
# printed board is translated, so one run prints in either language.
LANGS = ("tr", "en")
TEXT = {
    "tr": {
        "title": "Kod Kalite Karnesi", "result": "SONUÇ", "gate": "Kapı", "outcome": "Sonuç",
        "source": "Kaynak", "note": "Not", "findings": "Bulgular", "severity": "Önem",
        "where": "Nerede", "what": "Ne", "fix": "Öneri", "limits": "Neleri kontrol edemedim",
        "limit_what": "Kontrol edilemedi", "limit_why": "Neden", "limit_where": "Nereye bakılmalı",
        "no_limit": "hiçbir sınır kaydedilmedi — bu, her şeyin kontrol edildiği anlamına gelmez",
        "pass": "GEÇTİ", "warn": "UYARI", "fail": "KALDI", "not-run": "ÇALIŞMADI",
        "v_no": "RELEASE EDİLEMEZ", "v_incomplete": "EKSİK — KARAR VERİLEMEZ",
        "v_cond": "ŞARTLI — UYARILAR OKUNMALI", "v_ok": "RELEASE EDİLEBİLİR",
        "g_syntax": "Sözdizimi", "g_atc": "ATC", "g_unit": "Birim testi", "g_cleancore": "Clean Core",
        "g_conventions": "Standartlar", "g_impact": "Etki alanı",
        "n_zero": "0 test çalıştı — bu bir GEÇTİ değil.",
        "n_no_tests": "0 test çalıştı — bu bir GEÇTİ değil. Nesnenin birim testi yok ya da SAP testleri atladı.",
        "n_skipped": "SAP'nin çalıştırmadığı test sınıfları",
        "n_warned": "SAP bu test koşusu için uyarı verdi — araç çıktısındaki warning okunmalı.",
        "n_default": "ATC varyantı DEFAULT — müşterinin kendi varyantı değil. "
                     "Temiz sonuç, müşteri kurallarına uygunluğu kanıtlamaz.",
    },
    "en": {
        "title": "Code Quality Board", "result": "RESULT", "gate": "Gate", "outcome": "Result",
        "source": "Source", "note": "Note", "findings": "Findings", "severity": "Severity",
        "where": "Where", "what": "What", "fix": "Suggestion", "limits": "What I could not check",
        "limit_what": "Not checked", "limit_why": "Why", "limit_where": "Where to look",
        "no_limit": "no limit was recorded — that does not mean everything was checked",
        "pass": "PASSED", "warn": "WARNING", "fail": "FAILED", "not-run": "NOT RUN",
        "v_no": "CANNOT BE RELEASED", "v_incomplete": "INCOMPLETE — NO DECISION POSSIBLE",
        "v_cond": "CONDITIONAL — READ THE WARNINGS", "v_ok": "READY TO RELEASE",
        "g_syntax": "Syntax", "g_atc": "ATC", "g_unit": "Unit test", "g_cleancore": "Clean Core",
        "g_conventions": "Standards", "g_impact": "Impact",
        "n_zero": "0 tests ran — this is not a PASS.",
        "n_no_tests": "0 tests ran — this is not a PASS. The object has no unit tests, or SAP skipped them.",
        "n_skipped": "Test classes SAP did not run",
        "n_warned": "SAP warned about this test run — read the warning in the tool output.",
        "n_default": "ATC variant DEFAULT — not the customer's own variant. "
                     "A clean result does not prove the customer's rules are met.",
    },
}
_ICON = {"pass": "✅", "warn": "⚠️", "fail": "❌", "not-run": "⬜"}


def _t(lang: str, key: str) -> str:
    return TEXT[lang][key]


def _mark(lang: str, status: str) -> str:
    return f"{_ICON[status]}\u00a0{_t(lang, status)}"


def _notes(lang: str, row: dict) -> list[str]:
    """A gate row's notes in the board's language, with the skipped classes named.

    Notes are stored as their Turkish text; one this table does not know (an older run)
    is printed as stored."""
    keys = {TEXT["tr"][k]: k for k in TEXT["tr"] if k.startswith("n_")}
    out = []
    for note in row.get("notes") or []:
        key = keys.get(note)
        text = _t(lang, key) if key else note
        if key == "n_skipped":
            text += ": " + ", ".join(row.get("skipped_classes") or [])
        out.append(text)
    return out


SAFE_ID = re.compile(r"[^A-Za-z0-9._-]+")


def _utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(text: str) -> str:
    return SAFE_ID.sub("-", text).strip("-") or "run"


def _read_state(run: Path) -> dict:
    return json.loads((run / "run.json").read_text(encoding="utf-8"))


def _write_state(run: Path, state: dict) -> None:
    (run / "run.json").write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def _append(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _store_raw(run: Path, raw: str, name: str) -> tuple[str | None, str | None]:
    """Copy a tool artifact into the run and hash it. Returns (relpath, sha256)."""
    if not raw:
        return None, None
    src = Path(raw)
    if not src.exists():
        print(f"--raw not found: {src}", file=sys.stderr)
        raise SystemExit(2)
    blob = src.read_bytes()
    if not blob.strip():
        print(
            f"--raw is empty: {src}\n"
            "  An empty artifact proves nothing. If the check returned no findings, write\n"
            "  the actual response — including the query and 'no findings' — into the file.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    dest = run / "raw" / f"{name}{src.suffix or '.txt'}"
    dest.write_bytes(blob)
    return str(dest.relative_to(run)).replace("\\", "/"), hashlib.sha256(blob).hexdigest()


def cmd_new(args: argparse.Namespace) -> int:
    run = Path(args.dir) / _slug(args.object)
    if run.exists() and not args.force:
        print(f"refusing to overwrite existing run: {run}\n"
              "  --force starts an empty run and keeps the old one beside it.", file=sys.stderr)
        return 2
    if run.exists():
        # A new run is about the code as it is NOW: a gate passed on the old version must be
        # run again, so nothing of the old folder may stay in the new one (2026-12-22).
        old = run.with_name(f"{run.name}.{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}")
        try:
            run.rename(old)
        except OSError as exc:
            print(f"the old run could not be moved aside, nothing was changed: {exc}\n"
                  "  Close what has a file of it open and try again.", file=sys.stderr)
            return 2
        print(f"old run kept: {old}", file=sys.stderr)
    (run / "raw").mkdir(parents=True, exist_ok=True)
    _write_state(
        run,
        {
            "object": args.object,
            "object_type": args.type,
            "system": args.system,
            "transport": args.transport,
            "package": args.package,
            "scope": args.scope,  # object | transport | package
            "reviewer": args.reviewer,
            "opened": _utcnow(),
            "verdict": None,  # set by `check`
        },
    )
    for f in ("gates.jsonl", "findings.jsonl", "limits.jsonl"):
        (run / f).touch()
    print(run)
    return 0


def _unit_answer(raw: str) -> tuple[bool, list[str]]:
    """(SAP warned, test classes it did not run) from a saved adt_unit_test answer.

    Both keys are there only when they hold something. Read with patterns, not a JSON
    parser: the file may be JSON or the answer pasted as text."""
    path = Path(raw) if raw else None
    if path is None or not path.is_file():
        return False, []
    text = path.read_text(encoding="utf-8", errors="replace")
    listed = re.search(r"""["']?skipped_classes["']?\s*:\s*\[(.*?)\]""", text, re.S)
    skipped = []
    for item in re.findall(r"\{(.*?)\}", listed.group(1), re.S) if listed else []:
        found = dict(re.findall(r"""["']?(name|risk_level)["']?\s*:\s*["']([^"']*)["']""", item))
        name, risk = found.get("name") or "?", found.get("risk_level")
        skipped.append(f"{name} ({risk})" if risk else name)
    warned = bool(re.search(r"""["']warning["']\s*:\s*["']""", text))
    return warned or bool(skipped), skipped


def cmd_gate(args: argparse.Namespace) -> int:
    run = Path(args.run)
    if args.gate not in GATES:
        print(f"--gate must be one of {tuple(GATES)}", file=sys.stderr)
        return 2
    if args.status not in STATUS:
        print(f"--status must be one of {STATUS}", file=sys.stderr)
        return 2

    status, notes = args.status, []

    # "passed 0, failed 0" is a pass-shaped result that means nothing ran.
    # Coerce it before it ever reaches a board a human will read as green. The same for a
    # run SAP warned about: some classes passed, others never ran, and the count alone
    # would hide the second half.
    warned, skipped = _unit_answer(args.raw) if args.gate == "unit" else (False, [])
    if args.gate == "unit" and args.tests is not None and args.tests == 0:
        if status == "pass" or skipped:
            notes.append(_t("tr", "n_zero" if skipped else "n_no_tests"))
    if skipped:
        notes.append(_t("tr", "n_skipped"))
    elif warned:
        notes.append(_t("tr", "n_warned"))
    if args.gate == "unit" and status == "pass" and (warned or args.tests == 0):
        status = "warn"

    # A machine gate cannot be passed on the model's word.
    if args.gate in MACHINE_GATES and status == "pass" and not args.raw:
        print(
            f"--gate {args.gate} --status pass requires --raw <file> holding the tool output.\n"
            "  Write the adt_* result to a file and pass it here; it is copied and hashed.\n"
            "  If you did not run the check, the status is `not-run`, not `pass`.",
            file=sys.stderr,
        )
        return 2

    # SAP's DEFAULT variant is not the customer's variant. A clean DEFAULT run
    # is evidence about SAP's rules, not about the ones this customer agreed to.
    if args.gate == "atc":
        variant = (args.variant or "").strip()
        if not variant or variant.casefold() == "default":
            notes.append(_t("tr", "n_default"))
            if status == "pass":
                status = "warn"

    rel, sha = _store_raw(run, args.raw, f"gate-{args.gate}")
    _append(
        run / "gates.jsonl",
        {
            "ts": _utcnow(),
            "gate": args.gate,
            "status": status,
            "detail": args.detail,
            "variant": args.variant,
            "tests": args.tests,
            "notes": notes,
            "skipped_classes": skipped,
            "raw": rel,
            "sha256": sha,
        },
    )
    print(f"{args.gate}: {status}" + (f"  ({args.status} → {status})" if status != args.status else ""))
    for n in _notes("tr", {"notes": notes, "skipped_classes": skipped}):
        print(f"  ⚑ {n}")
    return 0


def cmd_finding(args: argparse.Namespace) -> int:
    run = Path(args.run)
    if args.severity not in SEVERITY:
        print(f"--severity must be one of {SEVERITY}", file=sys.stderr)
        return 2
    rows = _rows(run / "findings.jsonl")
    row = {
        "id": f"F{len(rows) + 1}",
        "ts": _utcnow(),
        "gate": args.gate,
        "severity": args.severity,
        "rule": args.rule,
        "where": args.where,
        "what": args.what,
        "fix": args.fix,
        "atc_priority": args.atc_priority,
    }
    # If it came from ATC with a priority, the mapping is fixed. Silently
    # accepting a hand-typed severity that contradicts it is how a priority-1
    # becomes a "minor" on the way to a green board.
    if args.atc_priority is not None:
        expected = ATC_PRIORITY.get(args.atc_priority)
        if expected and expected != args.severity:
            print(
                f"ATC priority {args.atc_priority} maps to `{expected}`, not `{args.severity}`.\n"
                "  Record the mapped severity. If you disagree, say why in --what — do not\n"
                "  change the number.",
                file=sys.stderr,
            )
            return 2
    _append(run / "findings.jsonl", row)
    print(row["id"])
    return 0


def cmd_limit(args: argparse.Namespace) -> int:
    """What this review could NOT check. Same role as case.py's limits.

    A code review reads static text. It cannot see runtime behaviour at real
    data volume, whether a green test actually asserts anything, whether the
    authorisation concept is right for this customer, or what a dynamic call
    does. Naming those is what stops a passing board being read as "safe".
    """
    run = Path(args.run)
    rows = _rows(run / "limits.jsonl")
    row = {
        "id": f"L{len(rows) + 1}",
        "ts": _utcnow(),
        "what": args.what,
        "why": args.why,
        "where": args.where,
    }
    _append(run / "limits.jsonl", row)
    print(row["id"])
    return 0


def _gate_state(run: Path) -> dict[str, dict]:
    """Last recorded row per gate; gates never run are `not-run`."""
    latest: dict[str, dict] = {}
    for r in _rows(run / "gates.jsonl"):
        latest[r["gate"]] = r
    return {
        g: latest.get(g, {"gate": g, "status": "not-run", "detail": "", "notes": []})
        for g in GATES
    }


def _verdict(gates: dict[str, dict], findings: list[dict], lang: str = "tr") -> tuple[str, list[str]]:
    reasons = []
    failed = [g for g, r in gates.items() if r["status"] == "fail"]
    blockers = [f for f in findings if f["severity"] == "blocker"]
    notrun = [g for g, r in gates.items() if r["status"] == "not-run"]
    en = lang == "en"
    if failed:
        reasons.append(f"{len(failed)} gate{'s' if len(failed) > 1 else ''} FAILED: {', '.join(failed)}" if en
                       else f"{len(failed)} kapı KALDI: {', '.join(failed)}")
    if blockers:
        reasons.append(f"{len(blockers)} blocker finding{'s' if len(blockers) > 1 else ''}: "
                       f"{', '.join(f['id'] for f in blockers)}" if en
                       else f"{len(blockers)} blocker bulgu: {', '.join(f['id'] for f in blockers)}")
    if failed or blockers:
        return _t(lang, "v_no"), reasons
    if notrun:
        reasons.append(f"{len(notrun)} gate{'s' if len(notrun) > 1 else ''} not run: {', '.join(notrun)}" if en
                       else f"{len(notrun)} kapı çalışmadı: {', '.join(notrun)}")
        return _t(lang, "v_incomplete"), reasons
    warns = [g for g, r in gates.items() if r["status"] == "warn"]
    if warns:
        reasons.append(f"{len(warns)} gate{'s' if len(warns) > 1 else ''} warned: {', '.join(warns)}" if en
                       else f"{len(warns)} kapı uyarı verdi: {', '.join(warns)}")
        return _t(lang, "v_cond"), reasons
    return _t(lang, "v_ok"), reasons


def cmd_board(args: argparse.Namespace) -> int:
    """The deliverable. Scoreboard FIRST, always — findings are detail."""
    run = Path(args.run)
    state = _read_state(run)
    gates = _gate_state(run)
    findings = _rows(run / "findings.jsonl")
    limits = _rows(run / "limits.jsonl")
    lang = getattr(args, "lang", "tr") or "tr"
    verdict, reasons = _verdict(gates, findings, lang)

    # `#` and title case: the first line is the document's title, which the
    # renderers turn into the title block (render with --eyebrow "KOD KALİTE
    # KARNESİ"). A `##` in capitals printed as a shouting heading under no title.
    print(f"# {_t(lang, 'title')} — {state['object']}\n")
    print(
        f"{state['system']} · {state.get('object_type') or ''} · "
        f"{(state.get('transport') or state.get('package') or '')} · {state.get('reviewer') or ''}\n"
    )
    print(f"| # | {_t(lang, 'gate')} | {_t(lang, 'outcome')} | {_t(lang, 'source')} | {_t(lang, 'note')} |")
    print("|---|---|---|---|---|")
    for i, (key, (label, source, _)) in enumerate(GATES.items(), start=1):
        label = _t(lang, "g_" + key)
        row = gates[key]
        note = (row.get("detail") or "").replace("|", "\\|")
        for n in _notes(lang, row):
            note = (note + " · " if note else "") + n.replace("|", "\\|")
        print(f"| G{i} | {label} | {_mark(lang, row['status'])} | `{source}` | {note} |")

    print(f"\n**{_t(lang, 'result')}: {verdict}**")
    for r in reasons:
        print(f"- {r}")

    if findings:
        print(f"\n## {_t(lang, 'findings')}\n")
        print(f"| ID | {_t(lang, 'severity')} | {_t(lang, 'where')} | {_t(lang, 'what')} | {_t(lang, 'fix')} |")
        print("|---|---|---|---|---|")
        order = {"blocker": 0, "major": 1, "minor": 2}
        for f in sorted(findings, key=lambda x: order[x["severity"]]):
            cells = [
                f["id"],
                {"blocker": "🔴\u00a0blocker", "major": "🟠\u00a0major",
                 "minor": "🟡\u00a0minor"}[f["severity"]],
                (f.get("where") or "").replace("|", "\\|"),
                (f.get("what") or "").replace("|", "\\|"),
                (f.get("fix") or "").replace("|", "\\|"),
            ]
            print("| " + " | ".join(cells) + " |")

    print(f"\n## {_t(lang, 'limits')}\n")
    if limits:
        print(f"| ID | {_t(lang, 'limit_what')} | {_t(lang, 'limit_why')} | {_t(lang, 'limit_where')} |")
        print("|---|---|---|---|")
        for r in limits:
            cells = [
                r["id"],
                (r.get("what") or "").replace("|", "\\|"),
                (r.get("why") or "").replace("|", "\\|"),
                (r.get("where") or "").replace("|", "\\|"),
            ]
            print("| " + " | ".join(cells) + " |")
    else:
        print(f"_({_t(lang, 'no_limit')})_")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    run = Path(args.run)
    state = _read_state(run)
    gates = _gate_state(run)
    findings = _rows(run / "findings.jsonl")
    limits = _rows(run / "limits.jsonl")
    verdict, reasons = _verdict(gates, findings)

    problems, warnings = [], []

    # A machine gate marked pass with no artifact — backstop for anything that
    # appends to gates.jsonl without going through `gate`.
    for g in MACHINE_GATES:
        row = gates[g]
        if row["status"] == "pass" and not row.get("raw"):
            problems.append(f"gate `{g}` passed with no stored tool output")

    if not limits:
        warnings.append(
            "nothing in limits.jsonl — the board will imply the review saw everything. "
            "`quality.py limit` what static review cannot reach (runtime volume, whether "
            "the green test asserts anything, dynamic calls, the authorisation concept)"
        )

    for g, r in gates.items():
        if r["status"] == "not-run":
            warnings.append(f"gate `{g}` never ran — it renders as ⬜, never as a pass")

    state["verdict"] = verdict
    _write_state(run, state)

    for p in problems:
        print(f"FAIL  {p}")
    for w in warnings:
        print(f"WARN  {w}")
    print(f"\n{verdict}  — {state['object']} on {state['system']}")
    for r in reasons:
        print(f"      {r}")

    blocked = verdict in ("RELEASE EDİLEMEZ", "EKSİK — KARAR VERİLEMEZ")
    return 1 if (problems or blocked) else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("new", help="open a quality run")
    p.add_argument("--object", required=True)
    p.add_argument("--type", default="class", help="class, program, interface, table, ...")
    p.add_argument("--system", required=True, help="e.g. DEV/100")
    p.add_argument("--scope", default="object", choices=["object", "transport", "package"])
    p.add_argument("--transport", default="")
    p.add_argument("--package", default="")
    p.add_argument("--reviewer", default="")
    p.add_argument("--dir", default="quality")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("gate", help="record a gate result")
    p.add_argument("--run", required=True)
    p.add_argument("--gate", required=True, choices=list(GATES))
    p.add_argument("--status", required=True, choices=list(STATUS))
    p.add_argument("--detail", default="", help="one line, renders in the board")
    p.add_argument("--variant", default="", help="atc only — the ATC variant actually used")
    p.add_argument("--tests", type=int, default=None, help="unit only — how many tests RAN")
    p.add_argument("--raw", default="", help="file holding the tool output; REQUIRED to pass a machine gate")
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("finding", help="record one finding")
    p.add_argument("--run", required=True)
    p.add_argument("--gate", required=True, choices=list(GATES))
    p.add_argument("--severity", required=True, choices=list(SEVERITY))
    p.add_argument("--where", required=True, help="object → method : line")
    p.add_argument("--what", required=True, help="what is wrong, one line")
    p.add_argument("--fix", default="", help="the concrete change, or a diff reference")
    p.add_argument("--rule", default="", help="ATC check id or NTT rule name")
    p.add_argument("--atc-priority", type=int, default=None, dest="atc_priority")
    p.set_defaults(func=cmd_finding)

    p = sub.add_parser("limit", help="record something this review could NOT check")
    p.add_argument("--run", required=True)
    p.add_argument("--what", required=True)
    p.add_argument("--why", required=True)
    p.add_argument("--where", default="")
    p.set_defaults(func=cmd_limit)

    p = sub.add_parser("board", help="print the scoreboard deliverable")
    p.add_argument("--lang", choices=LANGS, default="tr",
                   help="language of the printed board (the stored run has none); default tr")
    p.add_argument("--run", required=True)
    p.set_defaults(func=cmd_board)

    p = sub.add_parser("check", help="gate the run; exit 1 = do not release")
    p.add_argument("--run", required=True)
    p.set_defaults(func=cmd_check)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
