#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Drive the classic SAP GUI through SAP GUI Scripting and capture each screen.

The second way to an SAP screen, after WebGUI (capture.js). screen_route.py picks it when
the project's order says so and WebGUI cannot be used (2026-12-10: a system behind a
SAProuter with its HTTP port closed, a machine without Node).

    py sapgui_drive.py preflight --system DS4 --client 100
    py sapgui_drive.py run <walkthrough.json> <out dir> --system DS4 --client 100

It writes what capture.js writes, so the Word document and the test report read either:
<out>/<name>.png per screenshot (and <out>/review/<name>.png, long side <= 1500 px: the only
copy the agent looks at), markers.json, verifications.json, <name>.txt for readScreen,
plus run.json ({"driver": "sapgui-scripting", ...}).

Walkthrough JSON:
{
  "transaction": "SA38",
  "allowSave": false,                  # set by the skill only after a yes in chat
  "steps": [
    {"action": "dumpInputs", "name": "inputs-01"},                     # field ids, labels, values
    {"action": "set", "id": "wnd[0]/usr/ctxtP_VBELN", "text": "4711"},
    {"action": "file", "id": "wnd[0]/usr/ctxtP_FILE", "path": "work/<task>/upload/po.xlsx"},
                                       # a file field: the path goes in, no dialog (see below)
    {"action": "key", "key": "F8"},                                    # Enter, F1..F12, Shift+F1..
    {"action": "press", "id": "wnd[0]/tbar[1]/btn[8]"},
    {"action": "mark", "id": "wnd[0]/usr/ctxtP_VBELN", "label": 1, "shot": "step-01"},
    {"action": "readMessage", "name": "after-run"},
    {"action": "readScreen", "name": "result"},
    {"action": "screenshot", "name": "step-01"},
    {"action": "wait", "ms": 1000}
  ]
}

Rules this file enforces, not the agent:
- The SAP session must be on the system and client the project's connection names; a
  session on any other system is refused before anything is sent.
- It works in a NEW mode it opens (/o), never on the screen the person has open, and
  closes that mode at the end.
- Save is refused (Ctrl+S, the save button) unless the walkthrough carries "allowSave": true,
  and always on a production system (ADT_SAP_TIER=PRD in .conn_adt), whatever the walkthrough says.

Files (2026-12-12): a program that reads a file with GUI_UPLOAD (or writes one with
GUI_DOWNLOAD) gets its path straight into the selection field with a `file` step; the F4
dialog is never opened (it is the operating system's, scripting cannot reach it). The path
must be under the project's work/ or test-data/ folder ("direction": "download" for a file
SAP writes: it need not exist yet). SAP GUI may ask once whether it may read/write the file
("SAP GUI Security"); that popup is the person's to answer, the run waits for nobody.

Exit codes: 0 done, 1 a step failed (FAILED-step-<n>.png beside it), 2 usage, 3 refused.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_copy import write_review  # noqa: E402  the copy the agent looks at, never the original

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

DRIVER = "sapgui-scripting"

# GuiVKey numbers (SAP GUI Scripting API). Ctrl+S is 11; F11 is 11 on the standard toolbar too.
VKEYS = {"Enter": 0, "F1": 1, "F2": 2, "F3": 3, "F4": 4, "F5": 5, "F6": 6, "F7": 7, "F8": 8,
         "F9": 9, "F10": 10, "F11": 11, "F12": 12, "Shift+F1": 13, "Shift+F2": 14,
         "Shift+F3": 15, "Shift+F4": 16, "Shift+F5": 17, "Shift+F6": 18, "Shift+F7": 19,
         "Shift+F8": 20, "Shift+F9": 21, "Shift+F11": 23, "Shift+F12": 24, "Ctrl+S": 11,
         "Ctrl+F1": 25, "Ctrl+F2": 26, "Ctrl+F3": 27, "Ctrl+F4": 28, "Ctrl+F5": 29,
         "Ctrl+F6": 30, "Ctrl+F7": 31, "Ctrl+F8": 32, "Ctrl+F9": 33, "Ctrl+F10": 34,
         "Ctrl+F11": 35, "Ctrl+F12": 36, "PageUp": 80, "PageDown": 81}
SAVE_VKEYS = {11}
SAVE_BUTTONS = ("tbar[0]/btn[11]",)       # the disk on the system toolbar
SAVE_OKCODES = re.compile(r"^\s*(=\s*)?(SAVE|SICH|BU|/11)\s*$", re.I)      # as in desktop_drive.py
PRODUCTION_TIERS = {"PRD", "PROD", "PRODUCTION"}


class Refused(Exception):
    """The driver will not do this: wrong system, a save without a yes, a bad walkthrough."""


ALLOWED_DIRS = ("work", "test-data")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def project_root(walkthrough: Path) -> Path:
    """The parent of the nearest `work` folder above the walkthrough, else the current folder."""
    for parent in Path(walkthrough).resolve().parents:
        if parent.name.lower() == "work":
            return parent.parent
    return Path.cwd()


def project_file(path: str, root: Path, must_exist: bool) -> Path:
    """An absolute path under <root>/work or <root>/test-data, or Refused. The same rule as
    capture.js's file_transfer.js: no other file on the machine goes to SAP, and SAP writes
    nowhere else."""
    if not path:
        raise Refused("a file step needs \"path\"")
    target = (Path(root) / path).resolve()
    real_root = Path(root).resolve()
    if not any(target.is_relative_to(real_root / d) and target != real_root / d for d in ALLOWED_DIRS):
        raise Refused(f"only files under work/ or test-data/ of the project are used; {path} is outside them")
    if must_exist and not target.is_file():
        raise Refused(f"the file to upload does not exist: {path}")
    if must_exist and target.stat().st_size > MAX_UPLOAD_BYTES:
        raise Refused(f"{path} is larger than {MAX_UPLOAD_BYTES} bytes")
    return target


def check_files(spec: dict, root: Path) -> dict:
    """Every file step resolved before SAP GUI is touched: step index -> absolute path."""
    out = {}
    for i, st in enumerate(spec.get("steps") or []):
        if st.get("action") == "file":
            if st.get("direction", "upload") not in ("upload", "download"):
                raise Refused(f"step {i}: \"direction\" is upload or download, not {st.get('direction')!r}")
            out[i] = project_file(st.get("path", ""), root, must_exist=st.get("direction") != "download")
    return out


def attach_engine():
    """The running SAP GUI's scripting engine, or a Refused that says what is missing."""
    try:
        import win32com.client  # type: ignore
    except ImportError as exc:
        raise Refused("pywin32 is not installed: py -m pip install pywin32") from exc
    try:
        engine = win32com.client.GetObject("SAPGUI").GetScriptingEngine
    except Exception as exc:  # noqa: BLE001 - COM says many things; all mean "not attachable"
        raise Refused("SAP GUI is not running, or scripting is off on this machine "
                      f"({str(exc)[:80]})") from exc
    if engine is None:
        raise Refused("SAP GUI scripting is disabled (the engine answered nothing)")
    return engine


def sessions(engine):
    for i in range(engine.Children.Count):
        conn = engine.Children(i)
        for j in range(conn.Children.Count):
            yield conn, conn.Children(j)


def short_host(name: str) -> str:
    """'ns4app.corp.example:3200' -> 'ns4app': SAP Logon and .conn_adt rarely spell a host alike."""
    name = str(name or "").strip().lower()
    name = name.split("/")[-1].split(":")[0]
    return name.split(".")[0]


def session_matches(info, system: str, client: str, host: str = "") -> bool:
    """On the project's system: by its id when known, else by the server's host name. One of
    the two must be known; a client alone matches nothing (client 100 is on every system)."""
    if client and str(getattr(info, "Client", "")) != str(client):
        return False
    if system:
        return str(getattr(info, "SystemName", "")).upper() == system.upper()
    if host and client:
        servers = {short_host(getattr(info, a, "")) for a in ("ApplicationServer", "MessageServer")}
        return short_host(host) in servers - {""}
    return False


def find_session(engine, system: str, client: str, host: str = ""):
    """The first session on the project's system and client; None when there is none."""
    for conn, sess in sessions(engine):
        if session_matches(sess.Info, system, client, host):
            return conn, sess
    return None


def preflight(system: str, client: str, engine=None, host: str = "") -> dict:
    out = {"driver": DRIVER, "ok": False}
    if not sys.platform.startswith("win") and engine is None:
        out["reason"] = "SAP GUI scripting runs on Windows only"
        return out
    try:
        engine = engine or attach_engine()
    except Refused as exc:
        out["reason"] = str(exc)
        return out
    found = list(sessions(engine))
    if not found:
        out["reason"] = ("no scripting session: SAP GUI is open without a session, or "
                         "scripting is off on the server (sapgui/user_scripting)")
        return out
    if not system and not (host and client):
        out["reason"] = "neither the project's SAP system id nor its server and client are known"
        return out
    if not find_session(engine, system, client, host):
        seen = sorted({f"{s.Info.SystemName}/{s.Info.Client}" for _, s in found})
        out["reason"] = (f"no SAP GUI session on {system or short_host(host)}/{client or '?'}; open sessions: "
                         f"{', '.join(seen)}. Log on to that system in SAP GUI and try again")
        return out
    out["ok"] = True
    return out


def refuse_save(step: dict, allow_save: bool) -> None:
    if allow_save:
        return
    if step.get("action") == "key" and VKEYS.get(step.get("key", "")) in SAVE_VKEYS:
        raise Refused(f"{step['key']} saves: NTT Studio does not save in this driver; leave the step out")
    if step.get("action") == "press" and any(str(step.get("id", "")).endswith(b) for b in SAVE_BUTTONS):
        raise Refused("the save button: NTT Studio does not save in this driver; leave the step out")
    if (step.get("action") == "set" and str(step.get("id", "")).endswith("/okcd")
            and SAVE_OKCODES.match(str(step.get("text", "")))):
        raise Refused(f"OK-code {step['text']!r} saves: NTT Studio does not save in this driver; leave the step out")
    if step.get("save"):
        raise Refused("this step is marked as a save: NTT Studio does not save in this driver; leave the step out")


def open_mode(conn, sess):
    """A new mode for the run, so the person's open screen is never touched."""
    before = conn.Children.Count
    sess.CreateSession()
    for _ in range(50):
        if conn.Children.Count > before:
            return conn.Children(conn.Children.Count - 1)
        time.sleep(0.2)
    raise Refused("SAP GUI did not open a new mode (the session may be at its mode limit)")


def screen_text(node, out: list, depth: int = 0) -> None:
    """Every visible text on the screen, in tree order (labels, fields, list lines)."""
    if depth > 12:
        return
    text = str(getattr(node, "Text", "") or "").strip()
    if text:
        out.append(text)
    try:
        children = node.Children
    except Exception:  # noqa: BLE001 - leaf elements have no Children
        return
    for i in range(children.Count):
        screen_text(children(i), out, depth + 1)


def inputs(node, out: list, depth: int = 0) -> None:
    if depth > 12:
        return
    kind = str(getattr(node, "Type", ""))
    if kind in ("GuiTextField", "GuiCTextField", "GuiComboBox", "GuiCheckBox", "GuiRadioButton",
                "GuiPasswordField", "GuiButton"):
        value = "" if kind == "GuiPasswordField" else str(getattr(node, "Text", "") or "")
        out.append({"id": element_id(node.Id),
                    "type": kind, "name": str(getattr(node, "Name", "")),
                    "label": str(getattr(node, "Tooltip", "") or getattr(node, "DefaultTooltip", "")),
                    "value": value})
    try:
        children = node.Children
    except Exception:  # noqa: BLE001
        return
    for i in range(children.Count):
        inputs(children(i), out, depth + 1)


def png_size(path: Path) -> tuple[int, int]:
    """Width and height from a PNG's header (no Pillow on the consultant's machine needed)."""
    head = path.read_bytes()[:24]
    if head[:8] != b"\x89PNG\r\n\x1a\n" or len(head) < 24:
        return 0, 0
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def to_image(boxes: list, window: dict, image: tuple[int, int]) -> list:
    """Screen boxes -> boxes on the screenshot. HardCopy leaves out the window's frame, an
    equal border on every side (9 px on a maximised window at 100 %), so the picture's
    origin is the window's corner plus half the size difference."""
    img_w, img_h = image
    dx = window["left"] + max(0, (window["width"] - img_w) // 2) if img_w else window["left"]
    dy = window["top"] + max(0, (window["height"] - img_h) // 2) if img_h else window["top"]
    return [{"label": b["label"], "x": b["sx"] - dx, "y": b["sy"] - dy,
             "width": b["width"], "height": b["height"]} for b in boxes]


def element_id(raw: str) -> str:
    """Accept ids with or without the /app/con[..]/ses[..]/ prefix."""
    raw = str(raw)
    return raw[raw.index("wnd["):] if "wnd[" in raw else raw


def run(spec: dict, out_dir: Path, system: str, client: str, engine=None, tier: str = "",
        host: str = "", root: Path | None = None) -> int:
    # NTT Studio: kaydetme bu dağıtımda kapalı; "allowSave" yok sayılır (save_guard.js ile aynı).
    allow_save = False and bool(spec.get("allowSave"))
    if allow_save and tier.upper() in PRODUCTION_TIERS:
        raise Refused("this is a production system: nothing is saved here, whatever the walkthrough says")
    out_dir.mkdir(parents=True, exist_ok=True)
    steps = spec.get("steps") or []
    for st in steps:                       # refuse before anything is sent, not half way
        refuse_save(st, allow_save)
    files = check_files(spec, root or Path.cwd())
    transfers: list = []
    engine = engine or attach_engine()
    hit = find_session(engine, system, client, host)
    if not hit:
        raise Refused(f"no SAP GUI session on {system or '?'}/{client or '?'}: nothing was sent")
    conn, base = hit
    sess = open_mode(conn, base)
    if not session_matches(sess.Info, system, client, host):
        raise Refused("the new mode is not on the project's system: nothing was sent")
    markers: dict = {}
    pending: dict = {}                     # screen boxes per shot, placed when the shot is taken
    verifications: list = []
    wnd = sess.findById("wnd[0]")
    if spec.get("transaction"):
        sess.findById("wnd[0]/tbar[0]/okcd").Text = f"/n{spec['transaction']}"
        wnd.sendVKey(0)
    rc = 0
    for i, st in enumerate(steps):
        act = st.get("action")
        try:
            if act == "wait":
                time.sleep(max(0, int(st.get("ms", 500))) / 1000)
            elif act == "set":
                sess.findById(element_id(st["id"])).Text = str(st.get("text", ""))
            elif act == "file":
                target = files[i]
                if st.get("direction") == "download":
                    target.parent.mkdir(parents=True, exist_ok=True)
                sess.findById(element_id(st["id"])).Text = str(target)
                transfers.append({"step": i, "kind": st.get("direction") or "upload",
                                  "file": target.relative_to((root or Path.cwd()).resolve()).as_posix()})
            elif act == "key":
                if st.get("key") not in VKEYS:
                    raise Refused(f"unknown key {st.get('key')!r}; known: {', '.join(VKEYS)}")
                sess.findById(f"wnd[{int(st.get('window', 0))}]").sendVKey(VKEYS[st["key"]])
            elif act == "press":
                sess.findById(element_id(st["id"])).press()
            elif act == "mark":
                el = sess.findById(element_id(st["id"]))
                pending.setdefault(st.get("shot") or f"shot-{i}", []).append(
                    {"label": st.get("label"), "sx": int(el.ScreenLeft), "sy": int(el.ScreenTop),
                     "width": int(el.Width), "height": int(el.Height)})
            elif act == "readMessage":
                sbar = sess.findById("wnd[0]/sbar")
                verifications.append({"step": i, "name": st.get("name") or f"message-{i}",
                                      "text": str(getattr(sbar, "Text", "")),
                                      "type": str(getattr(sbar, "MessageType", "")),
                                      "source": "field"})
            elif act == "readScreen":
                parts: list = []
                screen_text(sess.findById("wnd[0]/usr"), parts)
                text = "\n".join(parts)
                name = st.get("name") or f"screen-{i}"
                (out_dir / f"{name}.txt").write_text(text, encoding="utf-8")
                verifications.append({"step": i, "name": name, "text": text[:2000], "source": "field"})
            elif act == "dumpInputs":
                found: list = []
                inputs(sess.findById("wnd[0]/usr"), found)
                (out_dir / f"{st.get('name') or 'inputs'}.json").write_text(
                    json.dumps(found, ensure_ascii=False, indent=2), encoding="utf-8")
            elif act == "screenshot":
                w = sess.findById("wnd[0]")
                shot = out_dir / f"{st['name']}.png"
                w.HardCopy(str(shot), 2)  # 2 = PNG
                write_review(shot)
                if st["name"] in pending:
                    win = {"left": int(w.Left), "top": int(w.Top), "width": int(w.Width), "height": int(w.Height)}
                    markers[st["name"]] = to_image(pending.pop(st["name"]), win, png_size(shot))
            else:
                raise Refused(f"unknown action {act!r}")
            print(f"  [{i}] {act} ok")
        except Refused:
            raise
        except Exception as exc:  # noqa: BLE001 - any COM failure stops the run with a picture
            print(f"  [{i}] {act} failed: {str(exc)[:200]}")
            try:
                sess.findById("wnd[0]").HardCopy(str(out_dir / f"FAILED-step-{i}.png"), 2)
                write_review(out_dir / f"FAILED-step-{i}.png")
            except Exception:  # noqa: BLE001 - the picture is a courtesy
                pass
            rc = 1
            break
    (out_dir / "markers.json").write_text(json.dumps({"scale": 1, "shots": markers}, indent=2),
                                         encoding="utf-8")
    (out_dir / "verifications.json").write_text(
        json.dumps(verifications, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "run.json").write_text(json.dumps({"driver": DRIVER, "system": system,
                                                 "client": client, "exit": rc,
                                                 "transfers": transfers}, indent=2),
                                      encoding="utf-8")
    try:                                    # close the mode this run opened
        sess.findById("wnd[0]/tbar[0]/okcd").Text = "/i"
        sess.findById("wnd[0]").sendVKey(0)
    except Exception:  # noqa: BLE001 - a closed mode is not worth failing a finished run
        pass
    return rc


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="sapgui_drive.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pf = sub.add_parser("preflight")
    rn = sub.add_parser("run")
    rn.add_argument("walkthrough")
    rn.add_argument("out_dir")
    for p in (pf, rn):
        p.add_argument("--system", default="")
        p.add_argument("--client", default="")
        p.add_argument("--host", default="", help="the server's host, when the system id is not known")
    a = ap.parse_args(argv)
    if a.cmd == "preflight":
        res = preflight(a.system, a.client, host=a.host)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 3
    try:
        spec = json.loads(Path(a.walkthrough).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"[FAIL] cannot read the walkthrough: {exc}")
        return 2
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from screen_route import read_conn  # noqa: E402 - sits next to this file
    tier = read_conn(Path.cwd()).get("ADT_SAP_TIER", "")
    try:
        return run(spec, Path(a.out_dir), a.system, a.client, tier=tier, host=a.host,
                   root=project_root(Path(a.walkthrough)))
    except Refused as exc:
        print(f"[REFUSED] {exc}")
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
