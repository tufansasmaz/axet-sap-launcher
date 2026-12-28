#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Drive a classic SAP GUI window with the mouse and keyboard, and capture it.

The third way to an SAP screen (2026-12-10), for when WebGUI cannot be reached and SAP GUI
scripting is switched off. It moves the person's own mouse and types on their own keyboard,
so it runs only where the project's brief lists `desktop`, only on DEV, and only in a window
it opened itself.

    py desktop_drive.py preflight --cwd <project>
    py desktop_drive.py open --cwd <project> --system DS4 --client 100 [--entry "<SAP Logon entry>"]
                             [--transaction SE38] --state <out>/desktop-session.json
    py desktop_drive.py run <walkthrough.json> <out dir> --cwd <project> --state <...> [--consent]

`open` starts a NEW SAP GUI window with SAP's own sapshcut.exe and records it. If it asks
for a logon, the person signs in there; the kit never types a password. `run` drives only
that window.

Walkthrough JSON (coordinates are pixels on the REVIEW copy of a screenshot this run took,
<out>/review/<name>.png, long side <= 1500 px -- the only picture the agent looks at; "on": its name):
{ "allowSave": false, "steps": [
    {"action": "screenshot", "name": "s01"},
    {"action": "okcode", "value": "/nSE16"},
    {"action": "click", "x": 230, "y": 250, "on": "s01"},
    {"action": "type", "text": "MARA"},
    {"action": "key", "key": "Enter"},
    {"action": "mark", "x": 160, "y": 238, "width": 300, "height": 24, "label": 1, "on": "s01"},
    {"action": "wait", "ms": 1500} ] }

Enforced here, not left to the agent (PLAN section 4, desktop):
1. its own window: the one `open` started; a window it did not open is never touched;
2. the window must be in front before every click and every character, else it stops;
3. no save without a yes: Ctrl+S, F11, a save OK-code and a step marked "save" are refused
   unless the walkthrough has "allowSave": true;
4. consent per run: without --consent it prints how long it will hold the mouse and stops;
5. coordinates are converted here, from the review copy they were read on to the screen
   (and to the original's pixels for markers.json), and a point outside the window is refused;
6. DEV only: ADT_SAP_TIER in .conn_adt, else the workspace risk; nothing stated is refused.

Output as capture.js and sapgui_drive.py: <name>.png, markers.json, verifications.json
(empty: values are read from the pictures), run.json with "values_from": "image".

Exit codes: 0 done, 1 a step failed or the window lost the front, 2 usage, 3 refused,
4 consent needed (the estimate is printed).
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_copy import fit, write_review  # noqa: E402  the agent reads coordinates on the review copy

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

DRIVER = "desktop"
SAP_CLASS = "SAP_FRONTEND_SESSION"
LOGON_TITLES = {"SAP", ""}
SAPSHCUT = (r"C:\Program Files (x86)\SAP\FrontEnd\SAPgui\sapshcut.exe",
            r"C:\Program Files\SAP\FrontEnd\SAPGUI\sapshcut.exe")
OPEN_TIMEOUT_S = 240     # SAP GUI's security prompt and a logon are a person's pace
STEP_SETTLE_MS = 1500
CHAR_MS = 40

# The engine's tier rule (sap-adt/scripts/guardrails.py), one difference: nothing stated is
# refused here, not DEV. test_screen_drivers.py holds the two tables equal.
TIER_ALIASES = {
    "DEVELOPMENT": "DEV", "DEV": "DEV", "SANDBOX": "DEV", "SBX": "DEV",
    "QUALITY": "QA", "QA": "QA", "QAS": "QA", "TEST": "QA",
    "INTEGRATION": "QA", "STAGING": "QA", "TRAINING": "QA",
    "PRODUCTION": "PRD", "PRD": "PRD", "PROD": "PRD", "P": "PRD",
}
RISK_TIERS = {"customer-production": "PRD", "customer-qa": "QA",
              "customer-dev": "DEV", "internal-dev": "DEV", "sandbox": "DEV"}

VK = {"ENTER": 0x0D, "TAB": 0x09, "ESCAPE": 0x1B, "BACKSPACE": 0x08, "DELETE": 0x2E,
      "HOME": 0x24, "END": 0x23, "PAGEUP": 0x21, "PAGEDOWN": 0x22, "UP": 0x26, "DOWN": 0x28,
      "LEFT": 0x25, "RIGHT": 0x27, **{f"F{n}": 0x6F + n for n in range(1, 13)}}
MODS = {"SHIFT": 0x10, "CTRL": 0x11, "ALT": 0x12}
SAVE_KEYS = {"CTRL+S", "F11"}
SAVE_OKCODES = re.compile(r"^\s*(=\s*)?(SAVE|SICH|BU|/11)\s*$", re.I)


class Refused(Exception):
    """Not done, and nothing was sent: the reason is the message."""


class LostFront(Exception):
    """The window left the front mid-run; nothing more is typed."""


# ------------------------------------------------------------------ rules (no Windows needed)

def tier_of(cwd: Path) -> tuple[str, str]:
    """(DEV|QA|PRD|'', what decided it), from the project folder's .conn_adt and pin."""
    for d in [cwd, *cwd.parents]:
        conn = d / ".conn_adt"
        if not conn.is_file():
            continue
        for line in conn.read_text(encoding="utf-8", errors="replace").splitlines():
            k, sep, v = line.strip().partition("=")
            if sep and k.strip() == "ADT_SAP_TIER" and v.strip():
                raw = v.strip().strip('"').strip("'").upper()
                return TIER_ALIASES.get(raw, raw), ".conn_adt ADT_SAP_TIER"
        pin = d / ".ntt-profile.yaml"
        if pin.is_file():
            m = re.search(r"(?m)^\s*risk:\s*([a-z-]+)\s*$", pin.read_text(encoding="utf-8", errors="replace"))
            if m:
                return RISK_TIERS.get(m.group(1), "QA"), f".ntt-profile.yaml risk {m.group(1)}"
        return "", "no ADT_SAP_TIER and no workspace risk"
    return "", "no .conn_adt"


def require_dev(cwd: Path) -> None:
    tier, why = tier_of(cwd)
    if tier != "DEV":
        raise Refused(f"the desktop driver runs on DEV only; this is {tier or 'not stated'} ({why})")


def norm_key(name: str) -> str:
    return "+".join(p.strip().upper() for p in str(name).split("+"))


def check_key(name: str) -> list[int]:
    parts = norm_key(name).split("+")
    mods, key = parts[:-1], parts[-1]
    if any(m not in MODS for m in mods) or key not in VK and not (len(key) == 1 and key.isalnum()):
        raise Refused(f"unknown key {name!r}: Enter, Tab, Escape, F1..F12, arrows, Shift/Ctrl/Alt+...")
    return [MODS[m] for m in mods] + [VK.get(key) or ord(key)]


def refuse_save(step: dict, allow_save: bool) -> None:
    if allow_save:
        return
    act = step.get("action")
    if act == "key" and norm_key(step.get("key", "")) in SAVE_KEYS:
        raise Refused(f"{step['key']} saves: NTT Studio does not save in this driver; leave the step out")
    if act == "okcode" and SAVE_OKCODES.match(str(step.get("value", ""))):
        raise Refused(f"OK-code {step['value']!r} saves: NTT Studio does not save in this driver; leave the step out")
    if step.get("save"):
        raise Refused("this step is marked as a save: NTT Studio does not save in this driver; leave the step out")


def validate(spec: dict) -> list:
    """Every refusal before anything moves: saves, unknown keys and actions, a point on a
    screenshot the run has not taken yet."""
    # NTT Studio: kaydetme bu dağıtımda kapalı; "allowSave" yok sayılır (save_guard.js ile aynı).
    allow_save = False and bool(spec.get("allowSave"))
    steps = spec.get("steps") or []
    taken: set = set()
    for i, st in enumerate(steps):
        act = st.get("action")
        refuse_save(st, allow_save)
        if act == "key":
            check_key(st.get("key", ""))
        elif act in ("click", "mark") or (act == "type" and "x" in st):
            on = st.get("on")
            if on not in taken:
                raise Refused(f"step {i}: \"on\": {on!r} is not a screenshot taken before it; "
                              "coordinates are read on a picture this run took")
        elif act == "screenshot":
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", str(st.get("name", ""))):
                raise Refused(f"step {i}: a screenshot needs a plain name")
            taken.add(st["name"])
        elif act not in ("okcode", "type", "wait"):
            raise Refused(f"step {i}: unknown action {act!r}")
    return steps


def estimate_s(steps: list) -> int:
    total = 0.0
    for st in steps:
        total += int(st.get("ms", STEP_SETTLE_MS)) / 1000
        total += len(str(st.get("text", st.get("value", "")))) * CHAR_MS / 1000
    return int(total) + 5


def to_screen(x: float, y: float, rect: tuple, image: tuple) -> tuple[int, int]:
    """A point on a screenshot of this window -> the screen. The picture is the whole window
    rectangle (PrintWindow), so it is a scale and an offset; a point outside is refused."""
    left, top, right, bottom = rect
    img_w, img_h = image
    if not (0 <= x < img_w and 0 <= y < img_h):
        raise Refused(f"point {x},{y} is outside the {img_w}x{img_h} screenshot")
    return (left + round(x * (right - left) / img_w), top + round(y * (bottom - top) / img_h))


def png_bytes(width: int, height: int, bgrx: bytes) -> bytes:
    """A PNG from a 32-bit BGRX bottom-up-free bitmap, stdlib only (no Pillow)."""
    rows = bytearray()
    stride = width * 4
    for y in range(height):
        rows.append(0)
        line = bgrx[y * stride:(y + 1) * stride]
        rgb = bytearray(width * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]
        rows += rgb

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


# ------------------------------------------------------------------ Windows

class Desk:
    """The Win32 calls, in one place so the rules above can be tested without them."""

    def __init__(self):
        import ctypes
        import win32gui  # type: ignore
        import win32process  # type: ignore
        self.ct, self.gui, self.proc = ctypes, win32gui, win32process
        self.u32 = ctypes.windll.user32
        try:
            self.u32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001 - older Windows; coordinates then follow the scaling
            pass

    def sap_windows(self) -> dict:
        found = {}

        def cb(h, _):
            if self.gui.GetClassName(h) == SAP_CLASS and self.gui.IsWindowVisible(h):
                found[h] = self.gui.GetWindowText(h)
        self.gui.EnumWindows(cb, None)
        return found

    def alive(self, h: int) -> bool:
        return bool(self.gui.IsWindow(h)) and self.gui.GetClassName(h) == SAP_CLASS

    def title(self, h: int) -> str:
        return self.gui.GetWindowText(h)

    def rect(self, h: int) -> tuple:
        return tuple(self.gui.GetWindowRect(h))

    def front(self, h: int) -> bool:
        return self.u32.GetForegroundWindow() == h

    def bring_front(self, h: int) -> bool:
        try:
            self.gui.ShowWindow(h, 9)          # SW_RESTORE
            self.gui.SetForegroundWindow(h)
        except Exception:  # noqa: BLE001 - Windows may refuse; front() answers below
            pass
        time.sleep(0.3)
        return self.front(h)

    def root_at(self, x: int, y: int) -> int:
        h = self.gui.WindowFromPoint((x, y))
        return self.u32.GetAncestor(h, 2) if h else 0   # GA_ROOT

    def _send(self, vk: int = 0, scan: int = 0, flags: int = 0) -> None:
        self.u32.keybd_event(vk, scan, flags, 0)

    def keys(self, codes: list) -> None:
        for c in codes:
            self._send(c)
        for c in reversed(codes):
            self._send(c, flags=2)             # KEYEVENTF_KEYUP

    def char(self, ch: str) -> None:
        from ctypes import wintypes as w

        class KI(self.ct.Structure):
            _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                        ("time", w.DWORD), ("extra", w.WPARAM)]

        class INP(self.ct.Structure):
            _fields_ = [("type", w.DWORD), ("ki", KI), ("pad", self.ct.c_ubyte * 8)]
        for up in (0, 2):
            inp = INP(1, KI(0, ord(ch), 4 | up, 0, 0))          # KEYEVENTF_UNICODE
            self.u32.SendInput(1, self.ct.byref(inp), self.ct.sizeof(INP))

    def click(self, x: int, y: int) -> None:
        self.u32.SetCursorPos(x, y)
        time.sleep(0.12)
        self.u32.mouse_event(2, 0, 0, 0, 0)
        self.u32.mouse_event(4, 0, 0, 0, 0)

    def capture(self, h: int, path: Path) -> tuple[int, int]:
        import win32ui  # type: ignore
        left, top, right, bottom = self.rect(h)
        w, hgt = right - left, bottom - top
        hdc = self.gui.GetWindowDC(h)
        mdc = win32ui.CreateDCFromHandle(hdc)
        sdc = mdc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(mdc, w, hgt)
        sdc.SelectObject(bmp)
        ok = self.u32.PrintWindow(h, sdc.GetSafeHdc(), 2)    # PW_RENDERFULLCONTENT
        bits = bmp.GetBitmapBits(True)
        self.gui.DeleteObject(bmp.GetHandle())
        sdc.DeleteDC()
        mdc.DeleteDC()
        self.gui.ReleaseDC(h, hdc)
        if not ok:
            raise RuntimeError("PrintWindow failed (window minimised?)")
        path.write_bytes(png_bytes(w, hgt, bits))
        return w, hgt


def find_sapshcut() -> str:
    return next((p for p in SAPSHCUT if Path(p).is_file()), "")


def preflight(cwd: Path, desk_factory=Desk) -> dict:
    out = {"driver": DRIVER, "ok": False}
    tier, why = tier_of(cwd)
    if tier != "DEV":
        out["reason"] = f"DEV only; this is {tier or 'not stated'} ({why})"
    elif not sys.platform.startswith("win"):
        out["reason"] = "Windows only"
    elif not find_sapshcut():
        out["reason"] = "SAP GUI's sapshcut.exe is not on this machine"
    else:
        try:
            desk_factory()
            out["ok"] = True
        except ImportError:
            out["reason"] = "pywin32 is not installed: py -m pip install pywin32"
    return out


def open_window(cwd: Path, system: str, client: str, entry: str, tcode: str, state: Path,
                desk=None, launch=subprocess.Popen, timeout_s: int = OPEN_TIMEOUT_S) -> dict:
    require_dev(cwd)
    if not system or not client:
        raise Refused("--system and --client are needed: the window is opened on them, nothing else")
    exe = find_sapshcut() if launch is subprocess.Popen else "sapshcut.exe"
    if not exe:
        raise Refused("SAP GUI's sapshcut.exe is not on this machine")
    desk = desk or Desk()
    before = set(desk.sap_windows())
    args = [exe, f"-system={system}", f"-client={client}"]
    if entry:
        args.append(f"-sysname={entry}")
    if tcode:
        args += [f"-command={tcode}", "-type=Transaction"]
    launch(args)
    print("[WAIT] SAP GUI may ask to allow this connection (\"SAP GUI security\"): the person "
          "allows it there, without \"remember my decision\". Waiting for the new window...", flush=True)
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        new = [h for h in desk.sap_windows() if h not in before]
        if new:
            rec = {"hwnd": new[0], "before": sorted(before), "system": system, "client": client,
                   "opened": int(time.time())}
            state.parent.mkdir(parents=True, exist_ok=True)
            state.write_text(json.dumps(rec), encoding="utf-8")
            return rec
        time.sleep(0.5)
    raise Refused(f"no new SAP GUI window appeared within {timeout_s}s (is SAP Logon running, "
                  f"and does it have an entry for {system}?)")


def own_window(desk, rec: dict) -> int:
    """The window `open` started. After a logon SAP GUI closes the logon window and opens the
    session's own, so the handle changes: then it is the one window that was not there
    before `open`. Two such windows, and which is ours cannot be told: refused."""
    h = int(rec["hwnd"])
    if desk.alive(h):
        return h
    if not isinstance(rec.get("before"), list):
        raise Refused("the window `open` started is gone: run `open` again")
    new = [w for w in desk.sap_windows() if w not in set(rec["before"])]
    if len(new) == 1:
        return new[0]
    if not new:
        raise Refused("the window `open` started is gone: run `open` again")
    raise Refused(f"{len(new)} SAP GUI windows appeared since `open`; which one is the driver's "
                  "cannot be told. Close the extra ones, or run `open` again")


def run(spec: dict, out_dir: Path, cwd: Path, state: Path, consent: bool, desk=None) -> int:
    require_dev(cwd)
    steps = validate(spec)
    if not consent:
        print(f"[CONSENT] this run uses the mouse and keyboard for about {estimate_s(steps)} s. "
              "Ask the person to leave them alone; after a yes, run again with --consent.")
        return 4
    try:
        rec = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"no window opened by this driver ({state}): run `open` first") from exc
    desk = desk or Desk()
    h = own_window(desk, rec)
    if h != rec["hwnd"]:
        state.write_text(json.dumps({**rec, "hwnd": h}), encoding="utf-8")
    if desk.title(h).strip() in LOGON_TITLES:
        raise Refused("the window is still at the logon screen: the person signs in there first")
    out_dir.mkdir(parents=True, exist_ok=True)
    images: dict = {}       # name -> review copy size: the picture coordinates are read on
    originals: dict = {}    # name -> the original's size: markers.json is in its pixels
    markers: dict = {}
    rc = 0

    def ensure_front() -> None:
        if not desk.front(h) and not desk.bring_front(h):
            raise LostFront("the driver's SAP window could not be brought to the front")

    def guarded_type(text: str) -> None:
        for ch in text:
            if not desk.front(h):
                raise LostFront("another window came to the front while typing")
            desk.char(ch)
            time.sleep(CHAR_MS / 1000)

    def point(st: dict) -> tuple[int, int]:
        x, y = to_screen(float(st["x"]), float(st["y"]), desk.rect(h), images[st["on"]])
        if desk.root_at(x, y) != h:
            raise LostFront(f"the point {st['x']},{st['y']} is covered by another window")
        return x, y

    try:
        for i, st in enumerate(steps):
            act = st["action"]
            if act == "wait":
                time.sleep(int(st.get("ms", STEP_SETTLE_MS)) / 1000)
                continue
            if act == "mark":
                (ow, _), (rw, _) = originals[st["on"]], images[st["on"]]
                k = ow / rw
                markers.setdefault(st["on"], []).append({n: round(st[n] * k) if k != 1 else st[n]
                                                         for n in ("x", "y", "width", "height")}
                                                        | {"label": st.get("label")})
                continue
            if act == "screenshot":
                shot = out_dir / f"{st['name']}.png"
                originals[st["name"]] = desk.capture(h, shot)
                images[st["name"]] = fit(*originals[st["name"]])
                write_review(shot)
                print(f"  [{i}] screenshot {st['name']} ok")
                continue
            ensure_front()
            if act == "okcode":
                desk.keys([MODS["CTRL"], 0x6F])          # Ctrl + numpad '/': the command field
                time.sleep(0.2)
                guarded_type(str(st["value"]))
                ensure_front()
                desk.keys([VK["ENTER"]])
            elif act == "click":
                desk.click(*point(st))
            elif act == "type":
                if "x" in st:
                    desk.click(*point(st))
                    time.sleep(0.2)
                guarded_type(str(st.get("text", "")))
            elif act == "key":
                desk.keys(check_key(st["key"]))
            time.sleep(int(st.get("ms", STEP_SETTLE_MS)) / 1000)
            print(f"  [{i}] {act} ok")
    except LostFront as exc:
        print(f"[STOPPED] {exc}. Nothing more was typed; the mouse and keyboard are free.")
        rc = 1
    except Exception as exc:  # noqa: BLE001 - one failed step stops the run with what it had
        print(f"[FAIL] step failed: {str(exc)[:200]}")
        rc = 1
    (out_dir / "markers.json").write_text(json.dumps({"scale": 1, "shots": markers}, indent=2), encoding="utf-8")
    (out_dir / "verifications.json").write_text("[]", encoding="utf-8")
    (out_dir / "run.json").write_text(json.dumps({"driver": DRIVER, "system": rec.get("system"),
                                                 "client": rec.get("client"), "values_from": "image",
                                                 "exit": rc}, indent=2), encoding="utf-8")
    return rc


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="desktop_drive.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pf, op, rn = sub.add_parser("preflight"), sub.add_parser("open"), sub.add_parser("run")
    for p in (pf, op, rn):
        p.add_argument("--cwd", default=".")
    for p in (op, rn):
        p.add_argument("--state", required=True)
    op.add_argument("--system", required=True)
    op.add_argument("--client", required=True)
    op.add_argument("--entry", default="", help="the SAP Logon entry's description")
    op.add_argument("--transaction", default="")
    rn.add_argument("walkthrough")
    rn.add_argument("out_dir")
    rn.add_argument("--consent", action="store_true", help="only after the person's yes in chat")
    a = ap.parse_args(argv)
    cwd = Path(a.cwd).resolve()
    try:
        if a.cmd == "preflight":
            res = preflight(cwd)
            print(json.dumps(res))
            return 0 if res["ok"] else 3
        if a.cmd == "open":
            rec = open_window(cwd, a.system, a.client, a.entry, a.transaction, Path(a.state))
            print(f"[OK] SAP GUI window opened on {rec['system']}/{rec['client']}. If it shows a "
                  "logon screen, the person signs in there; then `run`.")
            return 0
        spec = json.loads(Path(a.walkthrough).read_text(encoding="utf-8"))
        return run(spec, Path(a.out_dir), cwd, Path(a.state), a.consent)
    except Refused as exc:
        print(f"[REFUSED] {exc}")
        return 3
    except (OSError, ValueError) as exc:
        print(f"[FAIL] {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
