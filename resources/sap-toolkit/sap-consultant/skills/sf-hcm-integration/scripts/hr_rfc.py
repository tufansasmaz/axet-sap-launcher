"""The HR skills' one way to SAP: the kit's SOAP-RFC client and the engine's write gate.

hr-config and hr-test-data ship this file byte for byte (scripts/test_hr_skills.py holds
them equal). It reaches the SOAP-RFC client that sap-tcode-tmg-gen already ships instead
of a sixth copy, the way sap-numrange-gen's rfc_link.py does: in the repo and the
installer's cache the skills of a plugin sit side by side, and a project copy of a skill
holds its SKILL.md with a `> SCRIPTS_DIR: <path>` line, which is followed when the folder
next to this one has no scripts.

Every write goes through soap_rfc.call_rfc(write=True), which asks the sap-adt engine's
write gate first (guardrails.write_refusal: DEV only, the tier from .conn_adt or the
workspace risk). A refusal comes back as `refused` and nothing was sent.

The two function modules answer a CODE and its arguments (CODE|arg|arg), never a
sentence, and their lines are TAB-separated: `HDR <part> <fields...>` then rows tagged
with the part (ZND_FM_HR_DATA), or KEY / COL / ROW / OLD / NEW / REQ (ZND_FM_CUST_DATA).
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
FG_NAME = "ZND_FG_AUTO_GEN"   # the kit generators' shared function group
ROLLED_BACK = " (rolled back, nothing was kept)"


def scripts_of(skill: str) -> Path | None:
    here = SKILLS / skill / "scripts"
    if here.is_dir():
        return here
    try:
        for line in (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("> SCRIPTS_DIR:"):
                p = Path(line.split(":", 1)[1].strip())
                return p if p.is_dir() else None
    except OSError:
        pass
    return None


def soap_rfc():
    """The soap_rfc module of sap-tcode-tmg-gen, or SystemExit with a [FAIL] line."""
    p = scripts_of("sap-tcode-tmg-gen")
    if p is None:
        raise SystemExit("[FAIL] the sap-tcode-tmg-gen skill was not found next to the HR skills; "
                         "the kit install is incomplete (it ships in the sap-consultant plugin).")
    if str(p) not in sys.path:
        sys.path.append(str(p))
    import soap_rfc as module
    return module


def what_for(fm: str, params: dict) -> str:
    """What this write does, for the person's approval in AXET Studio. The function module's name alone
    hid a delete behind an ordinary write (2026-12-28), so the action is always in it."""
    action = str(params.get("IV_ACTION") or "").strip().upper()
    names = [str(params[k]).strip() for k in ("IV_TABLE", "IV_PERNR", "IV_INFTY") if params.get(k)]
    verb = "delete " if action.split("_")[-1] == "DEL" else ""
    return " ".join([f"{verb}{action}".strip(), *names, f"({fm})"]) if action else fm


def call(cwd: str, fm: str, params: dict, write: bool) -> dict:
    """One FM call. A call that can write asks the engine's write gate here first (soap_rfc
    asks it again): a refusal comes back as `refused` and nothing is sent."""
    module = soap_rfc()
    if write:
        refusal = module.write_refusal(cwd, what_for(fm, params))
        if refusal:
            return {"ok": False, "http": 0, "fault": refusal, "out": {}, "refused": True}
    return module.call_rfc(cwd, fm, {k: v for k, v in params.items() if v not in (None, "")},
                           write=write)


def answer_raw(res: dict) -> tuple[bool, str, str, bool]:
    """(ok, raw message, lines, rolled back), or the transport failure as the message."""
    if res.get("refused"):
        return False, res.get("fault") or "[REFUSED]", "", False
    if not res.get("ok"):
        return False, f"HTTP {res.get('http')}: {res.get('fault') or 'no response'}", "", False
    out = res.get("out", {})
    return (out.get("EV_OK") == "X", out.get("EV_MESSAGE", "") or "", out.get("EV_LINES", "") or "",
            out.get("EV_ROLLED_BACK") == "X")


def code_of(raw: str) -> str:
    return (raw or "").split("|", 1)[0].strip()


def render(raw: str, messages: dict, rolled: bool = False) -> str:
    """A CODE|arg|arg message in words; anything else (a transport fault, [REFUSED]) as it is."""
    code = code_of(raw)
    text = raw or ""
    if code in messages:
        pieces = raw.split("|")[1:] if raw else []
        need = max([int(m) for m in re.findall(r"\{(\d+)\}", messages[code])] + [-1]) + 1
        if len(pieces) > need > 0:                 # a message text from SAP may hold a bar
            pieces = pieces[:need - 1] + ["|".join(pieces[need - 1:])]
        args = [x.strip() for x in pieces] + [""] * max(0, need - len(pieces))
        text = messages[code].format(*args)
    return text + (ROLLED_BACK if rolled else "")


def parse_parts(lines: str) -> dict[str, list[dict]]:
    """ZND_FM_HR_DATA lines: {part: [row as {field: value}]} from `HDR part f1 f2` + rows."""
    heads: dict[str, list[str]] = {}
    out: dict[str, list[dict]] = {}
    for raw in (lines or "").splitlines():
        f = raw.split("\t")
        if f[0] == "HDR" and len(f) >= 2:
            heads[f[1]] = f[2:]
            out.setdefault(f[1], [])
        elif f[0] in heads:
            out[f[0]].append({h: (v.strip() if i else v) for i, (h, v) in enumerate(zip(heads[f[0]], f[1:]))})
        elif f[0] and len(f) >= 2:
            out.setdefault(f[0], []).append({"_": [x.strip() for x in f[1:]]})
    return out


def parse_table(lines: str) -> dict:
    """ZND_FM_CUST_DATA lines: {"key": [...], "cols": [...], "rows": [{..}], "old": {..} | None,
    "new": {..} | None, "req": [task, request, tabkey] | None}."""
    d: dict = {"key": [], "cols": [], "rows": [], "old": None, "new": None, "req": None}
    for raw in (lines or "").splitlines():
        f = raw.split("\t")
        tag, vals = f[0], f[1:]
        if tag == "KEY":
            d["key"] = vals
        elif tag == "COL":
            d["cols"] = vals
        elif tag in ("ROW", "OLD", "NEW"):
            row = dict(zip(d["cols"], vals))
            if tag == "ROW":
                d["rows"].append(row)
            else:
                d[tag.lower()] = row
        elif tag == "REQ":
            d["req"] = vals
    return d


def show_stored(typed: dict, stored: dict) -> None:
    """Name every value SAP keeps in another form than it was typed in (5000 -> 5000.00)."""
    for name, value in typed.items():
        if stored.get(name, value).strip() != value.strip():
            print(f"  SAP stored {name}={stored[name]} for the typed {value.strip()}")


def save_backup(cwd: str, prefix: str, text: str, required: bool = False) -> str | None:
    """The state before a write, in <project>/tmp/backups/ (the folder the agent may write).
    `required`: the write replaces something, so a backup that cannot be saved stops it here."""
    folder = Path(cwd) / "tmp" / "backups"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", prefix)[:80]
        stem, n = f"{safe}_{time.strftime('%Y%m%d_%H%M%S')}", 1
        path = folder / f"{stem}.txt"
        while path.exists():                       # several rows of one run fall into one second
            n += 1
            path = folder / f"{stem}_{n}.txt"
        path.write_text(text or "", encoding="utf-8")
        return str(path)
    except OSError as exc:
        if required:
            raise SystemExit(f"[FAIL] the state before the change could not be saved under {folder} "
                             f"({exc}). Nothing was written to SAP.")
        return None


def bootstrap_command(cwd: str, fm: str, source: Path, description: str) -> str:
    """The one command that installs a generator FM (it writes to $TMP; the developer runs it)."""
    screen = scripts_of("screen-gen")
    tool = (screen / "bootstrap_fm.py") if screen else Path("<skills>/screen-gen/scripts/bootstrap_fm.py")
    return (f'py "{tool}" --fm-name {fm} --fg-name {FG_NAME} --source-file "{source}" '
            f'--description "{description}" --cwd "{cwd}"')


def missing_hint(cwd: str, fm: str, message: str, source: Path, description: str) -> None:
    """Point at the developer's one-time install when the FM looks absent."""
    # Only when SAP says the module is not there: an HTTP 500 also carries ordinary SAP
    # messages from inside the call ("Schema ZR00 is not allowed for this country", NS4
    # 2026-11-27), and pointing at the developer then sends the consultant the wrong way.
    low = message.lower()
    absent = ("HTTP 404" in message or (fm.lower() in low and any(
        w in low for w in ("not found", "does not exist", "not exist", "nicht vorhanden", "unknown"))))
    if absent:
        print(f"[INFO] {fm} may be missing on this system. It is the kit's own function module, "
              f"installed once per system by the project's DEVELOPER (it writes ABAP to $TMP, group "
              f"{FG_NAME}, local, no transport). This role does not install it. Hand them:\n  "
              f"{bootstrap_command(cwd, fm, source, description)}")


def console_utf8() -> None:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError):
                pass

# ---- free SQL through the project's own ADT surface (read only) -----------------------
def sql(cwd: str, query: str, max_rows: int = 50000) -> dict:
    """One SELECT through the project's ADT server. Read only: adt_sql is a READ tool, and a
    server that does not serve it (gate closed) or refuses it (GR_PII on QA/PRD) answers with
    that refusal, which is passed on as it is. Returns {"ok", "columns", "rows", "message"}.

    NTT Studio uyarlaması (2026-12-28): yukarı akışta bu, `adt_call.py`'yi alt süreç olarak
    çalıştırıyordu; o dosya cevap veren sunucu bulamayınca onay katmanı olmayan motoru kendisi
    başlatıyor ve bu dağıtımda YOK. Burada aynı çağrı NTT Studio'nun başlattığı sunucuya HTTP
    ile gider: `$ABAP_HTTP_URL` (yoksa http://127.0.0.1:8787), jeton `$ABAP_HTTP_TOKEN`.
    `cwd` kullanılmıyor: sunucu çalışma klasörünün sistemine bağlı."""
    import json
    import os
    import urllib.error
    import urllib.request
    del cwd
    token = os.environ.get("ABAP_HTTP_TOKEN", "").strip()
    if not token:
        return {"ok": False, "rows": [], "columns": [],
                "message": "ABAP_HTTP_TOKEN is not set: run this from the agent terminal NTT Studio opened"}
    base = (os.environ.get("ABAP_HTTP_URL") or "").strip().rstrip("/") or "http://127.0.0.1:8787"
    req = urllib.request.Request(
        base + "/tool/adt_sql", data=json.dumps({"query": query, "max_rows": max_rows}).encode("utf-8"),
        method="POST", headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=600) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 -- no server: say so, never start one
        return {"ok": False, "rows": [], "columns": [],
                "message": f"the project's ADT server did not answer ({type(exc).__name__}); "
                           "NTT Studio starts it when the system is connected"}
    try:
        reply = json.loads(body)
    except ValueError:
        return {"ok": False, "rows": [], "columns": [], "message": body[-400:]}
    if not reply.get("ok"):
        return {"ok": False, "rows": [], "columns": [], "message": reply.get("message") or str(reply)[:400]}
    cols = reply.get("columns") or []
    rows = [{c: ("" if v is None else str(v).strip()) for c, v in zip(cols, r)} for r in reply.get("rows") or []]
    return {"ok": True, "columns": cols, "rows": rows, "message": ""}
