#!/usr/bin/env python3
"""Repair an aXet.code session whose stored history rejects every request.

The symptom is a 400 on every message to one session:

    unexpected `tool_use_id` found in `tool_result` blocks: toolu_...
    Each `tool_result` block must have a corresponding `tool_use` block

Cause (established 2026-09-21 by SQLite forensics on two independently broken
sessions, Dogukan Durak): aXet.code stores a turn as an assistant message
carrying `tool_call` parts, then a `tool` message carrying the matching
`tool_result`. When the gateway errors mid-stream the client can run the tool
and persist its result while DROPPING the assistant message that held the
matching call. What is left is an orphaned `tool_result`. Every later request
replays the whole history, so the session is stuck for good -- the damage is on
disk, not in live state.

**Not caused by parallel tool-calls or by interrupting a call.** That was the
first theory and the forensics disproved it. Those are real but separate.

Repair: insert a synthetic assistant message carrying a `tool_call` with the
orphan's id, placed BEFORE it. Nothing is deleted; the tool output itself is
kept, which an earlier fix that deleted the orphan did not manage.

This script WRITES to the agent host's own database -- the only thing in this
kit that does. So it backs up first, refuses a schema it does not recognise,
and reports rather than guesses.

Python stdlib only.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

DB_NAME = "axet-code.db"
HOST_DIR = ".axet-code"
EXIT_OK, EXIT_USAGE, EXIT_NO_DB, EXIT_SCHEMA, EXIT_INCOMPLETE = 0, 2, 3, 4, 5

# What this script understands. The schema belongs to aXet.code and can change
# in any release; a repair that guesses at an unfamiliar shape would write
# nonsense into a store holding every session the consultant has. So the shape
# is asserted, and an unknown one stops the run.
NEEDED_TABLES = {"messages", "sessions"}
NEEDED_COLUMNS = {"id", "session_id", "role", "parts", "created_at", "updated_at"}


def console() -> None:
    """cp1254/cp857 consoles cannot print a Turkish path; see ntt_setup."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def die(msg: str, code: int) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def find_db(explicit: str | None, project: str | None) -> Path:
    """The session store: named, else this project's, else the user's own."""
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            die(f"{p} does not exist", EXIT_NO_DB)
        return p
    here = Path(project or os.getcwd()) / HOST_DIR / DB_NAME
    if here.is_file():
        return here
    local = os.environ.get("LOCALAPPDATA")
    if local:
        glob = Path(local) / "axet-code" / DB_NAME
        if glob.is_file():
            return glob
    die(f"no {DB_NAME} found. Looked in {here} and the user's axet-code folder. "
        f"Pass --db with the path.", EXIT_NO_DB)


def check_schema(conn: sqlite3.Connection) -> None:
    names = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    missing = NEEDED_TABLES - names
    if missing:
        die(f"this database has no {', '.join(sorted(missing))} table, so it is "
            f"not an aXet.code session store this script understands. Nothing "
            f"was changed.", EXIT_SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
    missing = NEEDED_COLUMNS - cols
    if missing:
        die(f"the messages table is missing {', '.join(sorted(missing))}. The "
            f"aXet.code schema has changed and this repair no longer matches "
            f"it. Nothing was changed -- report it rather than forcing it.",
            EXIT_SCHEMA)


def find_orphans(conn: sqlite3.Connection, session_id: str) -> list[dict]:
    """tool_result parts whose tool_call_id no EARLIER message opened.

    Walked in the order the client replays: created_at, then rowid. A result
    that precedes its own call is exactly as broken as one with no call at all,
    and this ordering catches both.
    """
    rows = conn.execute(
        "SELECT rowid, id, role, created_at, parts FROM messages "
        "WHERE session_id=? ORDER BY created_at ASC, rowid ASC",
        (session_id,)).fetchall()
    known: set[str] = set()
    orphans: list[dict] = []
    prev_created_at = None
    for rowid, msg_id, role, created_at, parts_raw in rows:
        try:
            parts = json.loads(parts_raw)
        except (TypeError, ValueError):
            parts = []
        if not isinstance(parts, list):
            parts = []
        if role == "tool":
            for part in parts:
                if not isinstance(part, dict) or part.get("type") != "tool_result":
                    continue
                data = part.get("data") or {}
                tcid = data.get("tool_call_id")
                if tcid and tcid not in known:
                    orphans.append({"rowid": rowid, "msg_id": msg_id,
                                    "tool_call_id": tcid, "name": data.get("name"),
                                    "created_at": created_at,
                                    "prev_created_at": prev_created_at})
        for part in parts:
            if isinstance(part, dict) and part.get("type") == "tool_call":
                tid = (part.get("data") or {}).get("id")
                if tid:
                    known.add(tid)
        prev_created_at = created_at
    return orphans


def repair(conn: sqlite3.Connection, session_id: str, orphans: list[dict]) -> int:
    c = conn.cursor()
    done = 0
    for o in orphans:
        # `created_at` is whole seconds and the client orders by
        # (created_at, rowid). A row inserted now always takes the HIGHER
        # rowid, so the placeholder can only win on created_at -- one second
        # earlier does it.
        #
        # Unless the previous message already sits in that second: then there
        # is no room below and the ORPHAN is nudged one second forward instead.
        # That rewrites one integer on one row and never its content, and it is
        # the case that actually occurs -- the original script placed the
        # placeholder in the SAME second every time, lost the rowid tiebreak,
        # and silently repaired nothing (measured 2026-09-22).
        synth = o["created_at"] - 1
        if o["prev_created_at"] is not None and synth < o["prev_created_at"]:
            synth = o["created_at"]
            c.execute("UPDATE messages SET created_at=? WHERE rowid=?",
                      (o["created_at"] + 1, o["rowid"]))
        parts = [{"type": "tool_call",
                  "data": {"id": o["tool_call_id"], "name": o["name"] or "unknown",
                           "input": json.dumps({"note": "recovered placeholder - "
                                                "the original tool_call arguments "
                                                "were lost when the assistant "
                                                "message failed to persist"}),
                           "provider_executed": False, "finished": True}}]
        c.execute(
            "INSERT INTO messages (id, session_id, role, parts, model, created_at,"
            " updated_at, finished_at, provider, is_summary_message)"
            " VALUES (?, ?, 'assistant', ?, NULL, ?, ?, ?, NULL, 0)",
            (str(uuid.uuid4()), session_id, json.dumps(parts), synth, synth, synth))
        done += 1
        print(f"  placeholder for {o['tool_call_id']} (tool={o['name']}) at {synth}")
    return done


# ----------------------------------------------------------------- 429: a session too big to send
#
# The other failure consultants hit most (Can, 2026-11): every message to one session answers
# `429 Too Many Requests {"message":"Too many tokens, please wait before trying again."}`. The
# gateway counts tokens per minute, and the session replays its whole history on every request:
# ~111k tokens, most of it OLD tool output (one 48 KB view result three times, metadata copies of
# results). The cure aXet's own note applied by hand, and this does: shorten long tool results
# except in the last messages, empty the metadata copies, keep every message, every pairing and
# every id. A small session that still gets 429 is the shared quota -- wait, cut nothing.
#
# Reasoning parts are never touched: they carry a signature the API verifies. Tool-call inputs
# are never touched: they must stay valid JSON.
KEEP_LAST = 12          # the newest messages stay whole: the work in hand lives there
LONG = 1500             # a tool result longer than this is shortened ...
HEAD, TAIL = 700, 300   # ... to its first 700 and last 300 characters (Can's measured cut)
META_KEEP = 200         # metadata values longer than this are copies of the output: dropped
BYTES_PER_TOKEN = 4.4   # measured: 484 KB of history sent as ~111k tokens
SWOLLEN_TOKENS = 60000  # above this a 429 is this session's size; below, the shared quota
RECENT_SECONDS = 120    # a session written to this recently may still be open: refuse


def session_rows(conn: sqlite3.Connection, session_id: str) -> list[tuple]:
    return conn.execute("SELECT rowid, id, role, parts FROM messages WHERE session_id=? "
                        "ORDER BY created_at ASC, rowid ASC", (session_id,)).fetchall()


def estimate_tokens(rows: list[tuple]) -> int:
    return int(sum(len(r[3] or "") for r in rows) / BYTES_PER_TOKEN)


def _slim_metadata(raw: str) -> str:
    try:
        meta = json.loads(raw)
    except (TypeError, ValueError):
        return raw if len(raw or "") <= META_KEEP else ""
    if not isinstance(meta, dict):
        return raw if len(raw) <= META_KEEP else ""
    kept = {k: v for k, v in meta.items() if len(json.dumps(v, ensure_ascii=False)) <= META_KEEP}
    return json.dumps(kept, ensure_ascii=False)


def slim_parts(parts_raw: str) -> str | None:
    """A tool message's parts with long results shortened; None when nothing changes."""
    try:
        parts = json.loads(parts_raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(parts, list):
        return None
    changed = False
    for part in parts:
        if not isinstance(part, dict) or part.get("type") != "tool_result":
            continue
        data = part.get("data")
        if not isinstance(data, dict):
            continue
        content = data.get("content")
        if isinstance(content, str) and len(content) > LONG:
            cut = len(content) - HEAD - TAIL
            data["content"] = (content[:HEAD] + f"\n[... {cut} karakter kırpıldı: oturum küçültüldü "
                               "(session-recovery --slim). Gerekirse aracı yeniden çalıştır ...]\n"
                               + content[-TAIL:])
            changed = True
        meta = data.get("metadata")
        if isinstance(meta, str) and len(meta) > META_KEEP:
            slim = _slim_metadata(meta)
            if slim != meta:
                data["metadata"] = slim
                changed = True
    return json.dumps(parts, ensure_ascii=False) if changed else None


def plan_slim(conn: sqlite3.Connection, session_id: str) -> dict:
    rows = session_rows(conn, session_id)
    edits = []
    for rowid, msg_id, role, parts in rows[:-KEEP_LAST] if len(rows) > KEEP_LAST else []:
        if role != "tool":
            continue
        new = slim_parts(parts)
        if new is not None:
            edits.append({"rowid": rowid, "id": msg_id, "old": parts, "new": new})
    before = estimate_tokens(rows)
    saved = sum(len(e["old"]) - len(e["new"]) for e in edits)
    return {"session": session_id, "messages": len(rows), "edits": edits,
            "tokens_before": before, "tokens_after": int(before - saved / BYTES_PER_TOKEN)}


def count_unanswered(conn: sqlite3.Connection, session_id: str) -> int:
    """Tool calls with no result anywhere: the opposite 400, which this script does not repair.
    0 for a session just written to, where the call may still be running."""
    if recently_written(conn, session_id):
        return 0
    seen: dict[str, set] = {"tool_call": set(), "tool_result": set()}
    for _, _, _, raw in session_rows(conn, session_id):
        try:
            parts = json.loads(raw)
        except (TypeError, ValueError):
            continue
        for part in parts if isinstance(parts, list) else []:
            if isinstance(part, dict) and part.get("type") in seen:
                data = part.get("data") or {}
                seen[part["type"]].add(data.get("id" if part["type"] == "tool_call" else "tool_call_id"))
    return len(seen["tool_call"] - seen["tool_result"] - {None})


TOO_BIG_TOKENS = 150_000    # after slim and picture removal; a request is ~200k tokens at most


def diagnose(conn: sqlite3.Connection, session_id: str) -> dict:
    """Which one it is: 400 (unpaired results), 400 (an oversized picture), too big for any repair (a new
    session with a hand-over), 429 swollen session, a call without a result (400, not repaired here), or the shared quota."""
    orphans = find_orphans(conn, session_id)
    plan = plan_slim(conn, session_id)
    strip = plan_strip(conn, session_id)
    images = strip["images"]
    # what a request would still carry after both cuts (a picture's text stays out of both counts)
    saved = sum(len(e["old"]) - len(e["new"]) for e in strip["edits"]) / BYTES_PER_TOKEN
    left = max(0, int(plan["tokens_after"] - saved))
    unanswered = count_unanswered(conn, session_id)
    if orphans:
        kind = "orphans"
    elif left >= TOO_BIG_TOKENS:
        kind = "too_big"             # no cut keeps the conversation: --handover, then a new session
    elif images:
        kind = "images"              # 400 "image dimensions exceed max allowed size"
    elif plan["tokens_before"] >= SWOLLEN_TOKENS and plan["edits"]:
        kind = "swollen"
    elif plan["tokens_before"] >= SWOLLEN_TOKENS:
        kind = "swollen_recent"      # big, but the bulk is in the newest messages: nothing safe to cut
    elif unanswered:
        kind = "unanswered"
    else:
        kind = "quota"
    return {"session": session_id, "kind": kind, "orphans": len(orphans), "images": len(images),
            "unanswered": unanswered, "messages": plan["messages"], "tokens_before": plan["tokens_before"],
            "tokens_after": plan["tokens_after"], "tokens_left": left, "edits": len(plan["edits"])}


def _when(ts) -> str:
    if not isinstance(ts, (int, float)) or ts <= 0:
        return ""
    return datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts).strftime("%Y-%m-%d %H:%M")


def _texts(parts_raw: str) -> list[str]:
    out = []
    try:
        parts = json.loads(parts_raw)
    except (TypeError, ValueError):
        return out
    for p in parts if isinstance(parts, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("data"), dict):
            continue
        d = p["data"]
        if p.get("type") == "text" and isinstance(d.get("text"), str) and d["text"].strip():
            out.append(d["text"].strip())
        elif p.get("type") == "binary":
            out.append(f"[ek: {d.get('Path') or d.get('MIMEType') or 'dosya'}]")
    return out


# A call that changed something in SAP: an adt_* write, a kit generator, an FM bootstrap. Matched on
# the tool's name and on the command a shell call ran -- not on any word in a file path.
WRITE_CALL = re.compile(r"\badt_(push|activate|create\w*|write\w*|delete\w*|set_transport|edit\w*|"
                        r"remove_from_transport|publish\w*|generate\w*)\b|\bbootstrap_fm\b|\bgen_\w+\.py|"
                        r"\btable_buffer_set\b|\brelease_locks\b", re.IGNORECASE)


def handover(conn: sqlite3.Connection, session_id: str, users: int = 40, assistants: int = 10) -> str:
    """A hand-over note from one session, read only: what was asked, decided, written, left open.
    Tool output and images stay out -- they are what made the session too big."""
    rows = conn.execute("SELECT role, parts, created_at FROM messages WHERE session_id=? "
                        "ORDER BY created_at ASC, rowid ASC", (session_id,)).fetchall()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
    want = [c for c in ("title", "todos", "created_at", "updated_at") if c in cols]
    meta = dict(zip(want, conn.execute(f"SELECT {', '.join(want)} FROM sessions WHERE id=?",
                                       (session_id,)).fetchone() or [])) if want else {}
    user_msgs = [(ts, t) for role, parts, ts in rows if role == "user" for t in ["\n\n".join(_texts(parts))] if t]
    asst_msgs = [(ts, t) for role, parts, ts in rows if role == "assistant" for t in ["\n\n".join(_texts(parts))] if t]
    calls, writes = {}, []
    for role, parts, ts in rows:
        if role != "assistant":
            continue
        try:
            ps = json.loads(parts)
        except (TypeError, ValueError):
            continue
        for p in ps if isinstance(ps, list) else []:
            if isinstance(p, dict) and p.get("type") == "tool_call" and isinstance(p.get("data"), dict):
                name = str(p["data"].get("name") or "?")
                calls[name] = calls.get(name, 0) + 1
                raw = p["data"].get("input") or ""
                if isinstance(raw, str):
                    try:
                        raw = json.loads(raw)
                    except ValueError:
                        pass
                if isinstance(raw, dict) and isinstance(raw.get("command"), str):
                    raw = raw["command"]          # a shell call: its command, without JSON escapes
                raw = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
                if WRITE_CALL.search(name) or (name in ("bash", "shell", "powershell") and WRITE_CALL.search(raw)):
                    flat = " ".join(raw.split())
                    m = WRITE_CALL.search(flat) if name in ("bash", "shell", "powershell") else None
                    writes.append((ts, name, flat[max(0, m.start() - 20):m.start() + 220] if m else flat[:240]))
    L = [f"# Devir notu: oturum {session_id}", ""]
    if meta.get("title"):
        L.append(f"- Başlık: {meta['title']}")
    L += [f"- Mesaj: {len(rows)} (kullanıcı {len(user_msgs)}, asistan {len(asst_msgs)}), "
          f"~{estimate_tokens([(0, 0, 0, p) for _, p, _ in rows]):,} token",
          f"- Zaman: {_when(rows[0][2]) if rows else ''} - {_when(rows[-1][2]) if rows else ''}",
          f"- Üretildi: {datetime.now().strftime('%Y-%m-%d %H:%M')}, session-recovery --handover "
          "(eski oturum yalnız okundu, değiştirilmedi)", "",
          "Bu not, büyüdüğü için kullanılamayan bir oturumun yerine açılan yeni oturum içindir. Araç "
          "çıktıları ve resimler bilerek dışarıda: gerekirse aracı yeniden çalıştır. Kaldığın yerden devam "
          "etmeden önce son durumu sistemden doğrula (aktif sürüm, transport, ATC).", ""]
    if meta.get("todos"):
        L += ["## Açık yapılacaklar (oturumun kendi listesi)", "", "```", str(meta["todos"])[:4000], "```", ""]
    L += [f"## Kullanıcının mesajları (son {users})", ""]
    for ts, t in user_msgs[-users:]:
        L += [f"**{_when(ts)}**", "", t[:3000], ""]
    L += [f"## Asistanın son mesajları (son {assistants})", ""]
    for ts, t in asst_msgs[-assistants:]:
        L += [f"**{_when(ts)}**", "", t[:3000], ""]
    L += ["## Kullanılan araçlar", ""] + [f"- {n}: {c}" for n, c in sorted(calls.items(), key=lambda x: -x[1])] + [""]
    L += ["## Yazma / aktivasyon / transport çağrıları (son 60)", ""]
    L += [f"- {_when(ts)} `{n}` {i}" for ts, n, i in writes[-60:]] or ["- yok"]
    return "\n".join(L) + "\n"


def recently_written(conn: sqlite3.Connection, session_id: str) -> bool:
    row = conn.execute("SELECT updated_at FROM sessions WHERE id=?", (session_id,)).fetchone()
    if not row or row[0] is None:
        return False
    ts = row[0] / 1000 if row[0] > 1e11 else row[0]
    return time.time() - ts < RECENT_SECONDS


def write_slim(conn: sqlite3.Connection, db: Path, plan: dict, kind: str = "slim") -> Path:
    """Back up exactly the rows it changes (one session, never the whole store: restoring a
    whole-store copy would also roll back every other session), then write in one transaction.
    --strip-images writes through here too, with its own name on the backup."""
    backup = db.with_name(f"{db.name}.{kind}-{plan['session'][:8]}-{int(time.time())}.json")
    backup.write_text(json.dumps({"db": str(db), "session": plan["session"],
                                  "rows": [{"id": e["id"], "parts": e["old"]} for e in plan["edits"]]},
                                 ensure_ascii=False), encoding="utf-8")
    with conn:
        for e in plan["edits"]:
            conn.execute("UPDATE messages SET parts=? WHERE rowid=? AND id=?", (e["new"], e["rowid"], e["id"]))
    return backup


def restore(conn: sqlite3.Connection, backup: Path) -> int:
    data = json.loads(backup.read_text(encoding="utf-8"))
    with conn:
        for r in data["rows"]:
            conn.execute("UPDATE messages SET parts=? WHERE id=? AND session_id=?", (r["parts"], r["id"], data["session"]))
    return len(data["rows"])


def pair_ids(conn: sqlite3.Connection, session_id: str) -> list[str]:
    out = []
    for _, _, _, parts in session_rows(conn, session_id):
        try:
            for p in json.loads(parts):
                if isinstance(p, dict) and p.get("type") in ("tool_call", "tool_result"):
                    d = p.get("data") or {}
                    out.append(p["type"] + ":" + str(d.get("id") or d.get("tool_call_id")))
        except (TypeError, ValueError):
            continue
    return out


def run_slim(conn: sqlite3.Connection, db: Path, args) -> int:
    if not args.session:
        die("--slim needs --session <id>: it changes one session, never a whole store", EXIT_USAGE)
    plan = plan_slim(conn, args.session)
    report = {"schema": 1, "session": args.session, "messages": plan["messages"], "shortened": len(plan["edits"]),
              "tokens_before": plan["tokens_before"], "tokens_after": plan["tokens_after"], "applied": False}
    if not plan["edits"]:
        report["note"] = "nothing long enough outside the last messages: nothing to cut"
    elif args.apply:
        if recently_written(conn, args.session) and not args.force:
            die(f"session {args.session} was written to less than {RECENT_SECONDS} s ago -- it may still be "
                f"open in aXet. Close that session (or aXet) first; nothing was changed.", EXIT_USAGE)
        before_pairs = pair_ids(conn, args.session)
        report["backup"] = str(write_slim(conn, db, plan))
        report["applied"] = True
        if pair_ids(conn, args.session) != before_pairs or find_orphans(conn, args.session):
            restore(conn, Path(report["backup"]))
            die("the slimmed session no longer pairs every tool call with its result -- restored from the "
                "backup, nothing is changed. Report it.", EXIT_INCOMPLETE)
    if args.json:
        print(json.dumps(report, ensure_ascii=True))
    else:
        print(f"session {args.session}: {plan['messages']} messages, about {plan['tokens_before']:,} tokens per "
              f"request -> about {plan['tokens_after']:,} after shortening {len(plan['edits'])} old tool result(s).")
        print(f"backup: {report['backup']}  (undo: --restore \"{report['backup']}\")" if report["applied"]
              else "Nothing written. Re-run with --apply." if plan["edits"] else report.get("note", ""))
    return EXIT_OK


# ----------------------------------------------------------------- 400: an image too large to resend
#
# The third failure (2026-12-18, a session running sap-enduser-doc): every message answers
# `400 ... image.source.base64.data: At least one of the image dimensions exceed max allowed size
# for many-image requests: 3000 pixels`. The agent had viewed a 2880 px screenshot; with many
# images in one request the provider allows less per side than for a single one, and every retry
# replays the history with that picture in it. The cure: replace the oversized picture with one
# line of text saying it was there. Everything else stays as it is.
#
# aXet keeps a picture in two shapes (read in a real store, 2026-12-18): a tool result of `view`
# ({"content": "Loaded image/png content", "data": <base64>, "mime_type": "image/png"}; a text
# result carries "" in both) and a part a person attached ({"type": "binary", "data": {"MIMEType":
# "image/png", "Data": <base64>}}). The size is read from the picture's own header (PNG, JPEG,
# GIF, WebP), no library. A picture whose header cannot be read is treated as too large: it
# cannot be shown to be safe.
MAX_SIDE = 2000         # the 400 quoted 3000 px for many-image requests; 2000 is the stricter limit
                        # some providers apply, and a review copy (<= 1500) stays under both


def image_size(raw: bytes) -> tuple[int, int] | None:
    """(width, height) from a PNG, JPEG, GIF or WebP header; None when it is none of them."""
    if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) >= 24:
        return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
    if raw[:6] in (b"GIF87a", b"GIF89a") and len(raw) >= 10:
        return int.from_bytes(raw[6:8], "little"), int.from_bytes(raw[8:10], "little")
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and len(raw) >= 30:
        kind = raw[12:16]
        if kind == b"VP8X":
            return 1 + int.from_bytes(raw[24:27], "little"), 1 + int.from_bytes(raw[27:30], "little")
        if kind == b"VP8 ":
            return (int.from_bytes(raw[26:28], "little") & 0x3FFF,
                    int.from_bytes(raw[28:30], "little") & 0x3FFF)
        if kind == b"VP8L":
            b = int.from_bytes(raw[21:25], "little")
            return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
        return None
    if raw[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xFF:
                i += 1
                continue
            marker = raw[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
                i += 1 if marker == 0xFF else 2
                continue
            seg = int.from_bytes(raw[i + 2:i + 4], "big")
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                return int.from_bytes(raw[i + 7:i + 9], "big"), int.from_bytes(raw[i + 5:i + 7], "big")
            i += 2 + seg
    return None


def _decoded(b64: str) -> bytes:
    if b64.startswith("data:"):
        b64 = b64.split(",", 1)[-1]
    try:
        return base64.b64decode(b64 + "=" * (-len(b64) % 4), validate=False)
    except (ValueError, TypeError):
        return b""


def _too_big(b64: str, max_side: int, everything: bool) -> tuple[bool, str]:
    size = image_size(_decoded(b64))
    label = f"{size[0]}x{size[1]}" if size else "?x?"    # ASCII: it is printed too
    return everything or size is None or max(size) > max_side, label


def _note(label: str) -> str:
    return (f"[görüntü kaldırıldı: {label}. Oturum onarıldı (session-recovery --strip-images); "
            "gerekirse küçük bir kopyasına yeniden bak]")


def strip_parts(parts_raw: str, max_side: int, everything: bool) -> tuple[str | None, list[str]]:
    """A message's parts with oversized pictures replaced by a line of text; (None, []) when
    nothing changes. Returns the sizes it removed, for the report."""
    try:
        parts = json.loads(parts_raw)
    except (TypeError, ValueError):
        return None, []
    if not isinstance(parts, list):
        return None, []
    removed: list[str] = []
    out = []
    for part in parts:
        data = part.get("data") if isinstance(part, dict) else None
        if not isinstance(data, dict):
            out.append(part)
            continue
        if part.get("type") == "tool_result" and str(data.get("mime_type") or "").startswith("image/") \
                and isinstance(data.get("data"), str) and data["data"]:
            big, label = _too_big(data["data"], max_side, everything)
            if big:
                data.update(content=_note(label), data="", mime_type="")
                removed.append(label)
        elif part.get("type") == "binary":
            mime = str(data.get("MIMEType") or data.get("mime_type") or "")
            b64 = data.get("Data") if isinstance(data.get("Data"), str) else data.get("data")
            if mime.startswith("image/") and isinstance(b64, str) and b64:
                big, label = _too_big(b64, max_side, everything)
                if big:
                    out.append({"type": "text", "data": {"text": _note(label)}})
                    removed.append(label)
                    continue
        out.append(part)
    return (json.dumps(out, ensure_ascii=False), removed) if removed else (None, [])


def plan_strip(conn: sqlite3.Connection, session_id: str, max_side: int = MAX_SIDE,
               everything: bool = False) -> dict:
    rows = session_rows(conn, session_id)
    edits = []
    for rowid, msg_id, role, parts in rows:
        new, removed = strip_parts(parts, max_side, everything)
        if new is not None:
            edits.append({"rowid": rowid, "id": msg_id, "old": parts, "new": new, "removed": removed})
    return {"session": session_id, "messages": len(rows), "edits": edits,
            "images": [s for e in edits for s in e["removed"]]}


def run_strip(conn: sqlite3.Connection, db: Path, args) -> int:
    if not args.session:
        die("--strip-images needs --session <id>: it changes one session, never a whole store", EXIT_USAGE)
    plan = plan_strip(conn, args.session, args.max_side, args.all_images)
    report = {"schema": 1, "session": args.session, "messages": plan["messages"], "max_side": args.max_side,
              "images": plan["images"], "removed": len(plan["images"]), "applied": False}
    if not plan["edits"]:
        report["note"] = f"no picture larger than {args.max_side} px on a side: nothing to remove"
    elif args.apply:
        if recently_written(conn, args.session) and not args.force:
            die(f"session {args.session} was written to less than {RECENT_SECONDS} s ago -- it may still be "
                f"open in aXet. Close that session (or aXet) first; nothing was changed.", EXIT_USAGE)
        before_pairs = pair_ids(conn, args.session)
        report["backup"] = str(write_slim(conn, db, plan, "strip"))
        report["applied"] = True
        if pair_ids(conn, args.session) != before_pairs or find_orphans(conn, args.session):
            restore(conn, Path(report["backup"]))
            die("the session no longer pairs every tool call with its result -- restored from the "
                "backup, nothing is changed. Report it.", EXIT_INCOMPLETE)
    if args.json:
        print(json.dumps(report, ensure_ascii=True))
    else:
        print(f"session {args.session}: {len(plan['images'])} picture(s) over {args.max_side} px"
              + (f" ({', '.join(plan['images'])})" if plan["images"] else "") + ".")
        print(f"backup: {report['backup']}  (undo: --restore \"{report['backup']}\")" if report["applied"]
              else "Nothing written. Re-run with --apply." if plan["edits"] else report["note"])
    return EXIT_OK


def backup_store(conn: sqlite3.Connection, db: Path) -> Path:
    """The whole store as one file, taken before the repair writes. Through SQLite, not a file
    copy: aXet runs in WAL mode, so while it is open the newest messages are in the -wal file
    beside the .db and a copied .db misses them (2026-12-22)."""
    backup = Path(f"{db}.bak-{int(time.time())}")
    try:
        with contextlib.closing(sqlite3.connect(backup)) as out:
            conn.backup(out)
    except (sqlite3.Error, OSError) as exc:
        die(f"the backup {backup} could not be written ({exc}); nothing was changed", EXIT_USAGE)
    return backup


def run_handover(conn: sqlite3.Connection, args) -> int:
    """Read one session (never write) and save a hand-over note for a new session."""
    if not args.session:
        die("--handover needs --session <id>", EXIT_USAGE)
    if not conn.execute("SELECT 1 FROM messages WHERE session_id=? LIMIT 1", (args.session,)).fetchone():
        die(f"session {args.session} has no messages in this store", EXIT_USAGE)
    text = handover(conn, args.session)
    out = Path(args.out) if args.out else (Path(args.project or os.getcwd()) / "work" /
                                          f"handover-{args.session[:8]}-{datetime.now():%Y%m%d-%H%M}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    if args.json:
        print(json.dumps({"schema": 1, "session": args.session, "handover": str(out)}, ensure_ascii=True))
    else:
        print(f"hand-over note: {out}\nOpen a new session and start it with: "
              f"\"{out.name} dosyasını oku, kaldığımız yerden devam et.\"")
    return EXIT_OK


def orphans_as_json(conn: sqlite3.Connection, db: Path, found: dict, args) -> int:
    rep = {"schema": 1, "orphans": sum(len(v) for v in found.values()), "applied": False}
    if found and args.apply:
        if args.session and recently_written(conn, args.session) and not args.force:
            rep["error"] = "session was written to in the last two minutes; close it in aXet first"
            print(json.dumps(rep))
            return EXIT_USAGE
        backup = backup_store(conn, db)
        with contextlib.redirect_stdout(io.StringIO()):
            for sid, orphans in found.items():
                repair(conn, sid, orphans)
        conn.commit()
        left = sum(len(o) for s in found for o in [find_orphans(conn, s)])
        rep.update(applied=True, backup=str(backup), left=left)
        print(json.dumps(rep))
        return EXIT_INCOMPLETE if left else EXIT_OK
    print(json.dumps(rep))
    return EXIT_OK


def main() -> int:
    console()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", help="session store; default: this project's, then the user's")
    ap.add_argument("--project", help="project folder to look in (default: cwd)")
    ap.add_argument("--session", help="one session id; default: the recent ones")
    ap.add_argument("--scan-last", type=int, default=8,
                    help="how many recently used sessions to scan (default 8)")
    ap.add_argument("--apply", action="store_true",
                    help="write the repair; without it nothing is changed")
    ap.add_argument("--slim", action="store_true",
                    help="429 'Too many tokens': shorten old tool results of --session (dry run without --apply)")
    ap.add_argument("--strip-images", action="store_true",
                    help="400 'image dimensions exceed max allowed size': replace pictures larger than "
                         "--max-side in --session with a line of text (dry run without --apply)")
    ap.add_argument("--max-side", type=int, default=MAX_SIDE,
                    help=f"--strip-images: a side longer than this is too large (default {MAX_SIDE})")
    ap.add_argument("--all-images", action="store_true", help="--strip-images: every picture, whatever its size")
    ap.add_argument("--handover", action="store_true",
                    help="too big to repair: write a hand-over note of --session for a new session (reads only)")
    ap.add_argument("--out", help="--handover: the note's path (default <project>/work/handover-<id>-<time>.md)")
    ap.add_argument("--diagnose", action="store_true",
                    help="say which failure a session has: orphans (400), images (400), too_big (hand-over), swollen (429), "
                         "unanswered (a call without a result, not repaired) or quota (429, wait)")
    ap.add_argument("--restore", metavar="BACKUP", help="undo one --slim or --strip-images from its backup file")
    ap.add_argument("--force", action="store_true",
                    help="--slim/--strip-images --apply even if the session was just used")
    ap.add_argument("--json", action="store_true", help="one JSON object (the launcher reads it)")
    args = ap.parse_args()

    db = find_db(args.db, args.project)
    if not args.json:
        print(f"session store: {db}")
    try:
        # --handover only reads: open the store read-only, so it cannot write even by mistake
        conn = (sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=10) if args.handover
                else sqlite3.connect(db, timeout=10))
    except sqlite3.Error as exc:
        die(f"cannot open {db}: {exc}", EXIT_NO_DB)
    check_schema(conn)
    if args.handover:
        return run_handover(conn, args)
    if args.restore:
        n = restore(conn, Path(args.restore))
        print(json.dumps({"schema": 1, "restored": n}) if args.json else f"restored {n} message(s) from {args.restore}")
        return EXIT_OK
    if args.diagnose:
        sessions = [args.session] if args.session else [r[0] for r in conn.execute(
            "SELECT id FROM sessions ORDER BY updated_at DESC LIMIT ?", (args.scan_last,))]
        found = [diagnose(conn, s) for s in sessions]
        if args.json:
            print(json.dumps({"schema": 1, "sessions": found}, ensure_ascii=True))
        else:
            for d in found:
                print(f"{d['session']}: {d['kind']} -- {d['messages']} messages, ~{d['tokens_before']:,} tokens"
                      f"{', ' + str(d['orphans']) + ' orphan(s)' if d['orphans'] else ''}"
                      f"{', ' + str(d['images']) + ' oversized picture(s)' if d['images'] else ''}"
                      f"{', ' + str(d['unanswered']) + ' call(s) without a result (not repaired here)' if d['unanswered'] else ''}"
                      f"{', ~' + format(d['tokens_left'], ',') + ' left after slim + strip-images' if d['kind'] == 'too_big' else ''}")
        return EXIT_OK
    if args.strip_images:
        return run_strip(conn, db, args)
    if args.slim:
        return run_slim(conn, db, args)

    if args.session:
        sessions = [args.session]
    else:
        sessions = [r[0] for r in conn.execute(
            "SELECT id FROM sessions ORDER BY updated_at DESC LIMIT ?",
            (args.scan_last,))]

    found = {s: o for s in sessions for o in [find_orphans(conn, s)] if o}
    if args.json:                       # the launcher's "Oturumu onar": one object, nothing else on stdout
        return orphans_as_json(conn, db, found, args)
    if not found:
        print("no orphaned tool_result rows found - nothing to repair.")
        return EXIT_OK

    total = 0
    for sid, orphans in found.items():
        print(f"session {sid}: {len(orphans)} orphan(s)")
        for o in orphans:
            print(f"  rowid={o['rowid']} {o['tool_call_id']} tool={o['name']}")
        total += len(orphans)
    if not args.apply:
        print(f"{total} orphan(s). Nothing written. Re-run with --apply.")
        return EXIT_OK

    backup = backup_store(conn, db)
    print(f"backup: {backup}")
    for sid, orphans in found.items():
        print(f"repairing {sid} ...")
        repair(conn, sid, orphans)
    conn.commit()

    # Verify against the SAME walk the client uses. The original script never
    # did this, so a repair that placed the placeholder on the wrong side
    # reported success.
    left = {s: o for s in found for o in [find_orphans(conn, s)] if o}
    if left:
        print(f"STILL BROKEN: {sum(len(v) for v in left.values())} orphan(s) "
              f"remain after the repair. The backup above is the state before "
              f"this run. Do not retry blindly - report it.", file=sys.stderr)
        return EXIT_INCOMPLETE
    print(f"repaired: {total} placeholder(s) inserted, 0 orphans left. "
          f"The session can be used again.")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
