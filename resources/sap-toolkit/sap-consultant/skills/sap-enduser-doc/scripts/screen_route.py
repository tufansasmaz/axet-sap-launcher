#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Which way to the SAP screen: the project's order, the first driver that works.

    py screen_route.py [--cwd <project folder>] [--driver webgui|sapgui-scripting|desktop]

Called by sap-enduser-doc, process-test and abap-unit-test when they reach a screen step
(2026-12-10). Before this, capture.js (WebGUI) was the only way, and when WebGUI could not be
reached -- a SAProuter with the HTTP port closed, a machine without Node -- the work stopped.

The order comes from, first match wins:
  1. the brief's `systems` entry for this system: "screen_drivers": [...]
  2. the brief's front matter: screen_drivers: [webgui, sapgui-scripting, desktop]
  3. the default [webgui, sapgui-scripting]. `desktop` takes over the mouse and keyboard,
     so it runs only where the brief lists it, and only on DEV.

Each driver's preflight changes nothing. The first that passes is the answer:
  {"driver": "sapgui-scripting", "tried": [{"driver": "webgui", "ok": false, "reason": "..."},
   {"driver": "sapgui-scripting", "ok": true}], "system": "DS4", "client": "100", ...}

--driver checks one driver only (the skill asks again after a failed run).

The system id: the installer's pin, else the brief's systems entry, else SAP's own
/sap/public/info (answers without a logon), else the SAP GUI session's server name.

Reads from .conn_adt only the system's address, client and tier; never the user or the
password, and prints nothing from it but the address (scheme, host, port) and the client.

Exit codes: 0 a driver was found, 3 none works (each reason listed), 2 usage.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

HERE = Path(__file__).resolve().parent
DRIVERS = ("webgui", "sapgui-scripting", "desktop")
DEFAULT_ORDER = ["webgui", "sapgui-scripting"]
BRIEF_FILES = ("CLAUDE.md", "AGENTS.md")
CONN_KEYS = ("ADT_SAP_URL", "ADT_EXTERNAL_URL", "ADT_SAP_CLIENT", "ADT_SAP_TIER")
PROBE_TIMEOUT = 8
KEYS_OUT = ("order", "order_source", "system", "system_source", "client", "host", "web_url")


def up_from(start: Path):
    return [start, *start.parents]


def read_conn(start: Path) -> dict:
    """The non-secret keys of the nearest .conn_adt."""
    for d in up_from(start):
        f = d / ".conn_adt"
        if f.is_file():
            out = {"_dir": str(d)}
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                k, sep, v = line.strip().partition("=")
                if sep and k.strip() in CONN_KEYS:
                    out[k.strip()] = v.strip().strip('"').strip("'")
            return out
    return {}


def pinned_system(start: Path) -> str:
    """The system the installer pinned this workspace to (.ntt-profile.yaml `system:`)."""
    for d in up_from(start):
        f = d / ".ntt-profile.yaml"
        if f.is_file():
            m = re.search(r"(?m)^\s*system:\s*([A-Za-z0-9]{3})\s*$", f.read_text(encoding="utf-8",
                                                                             errors="replace"))
            return m.group(1).upper() if m else ""
    return ""


def brief_front_matter(start: Path) -> dict:
    """screen_drivers and systems from the nearest brief (CLAUDE.md / AGENTS.md)."""
    for d in up_from(start):
        for name in BRIEF_FILES:
            f = d / name
            if not f.is_file():
                continue
            head = f.read_text(encoding="utf-8", errors="replace")
            if not head.startswith("---") or head.count("---") < 2:
                continue
            block = head.split("---", 2)[1]
            out = {}
            for key in ("screen_drivers", "systems"):
                m = re.search(rf"(?m)^{key}:\s*(.+?)\s*$", block)
                if m:
                    out[key] = m.group(1)
            if out:
                return out
    return {}


def parse_order(raw) -> list:
    """`[webgui, sapgui-scripting]`, the JSON form, or a list. Unknown names and repeats raise."""
    if isinstance(raw, list):
        items = raw
    else:
        text = str(raw).strip()
        try:
            items = json.loads(text)
        except ValueError:
            items = [x.strip().strip('"').strip("'") for x in text.strip("[]").split(",") if x.strip()]
    items = [str(x).strip() for x in items]
    bad = [x for x in items if x not in DRIVERS]
    if bad:
        raise ValueError(f"unknown screen driver(s) {bad}; known: {list(DRIVERS)}")
    if len(set(items)) != len(items):
        raise ValueError(f"a screen driver is listed twice: {items}")
    if not items:
        raise ValueError("screen_drivers is empty")
    return items


def system_entry(systems_raw: str, sid: str, url: str, client: str) -> dict:
    try:
        systems = json.loads(systems_raw) if systems_raw else []
    except ValueError:
        return {}
    host = (urlparse(url).hostname or "").lower()
    for s in systems if isinstance(systems, list) else []:
        if not isinstance(s, dict):
            continue
        if sid and str(s.get("sid", "")).upper() == sid:
            return s
        if host and (urlparse(str(s.get("url", ""))).hostname or "").lower() == host \
                and (not client or str(s.get("client", "")) == str(client)):
            return s
    return {}


def insecure_ctx() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE           # an internal SAP certificate is the rule, not the exception
    return ctx


def public_info_sid(base: str) -> str:
    """The system id from SAP's /sap/public/info, which answers without a logon where it is
    active. '' when it is not (closed port, service off, a router bridge)."""
    host = (urlparse(base).hostname or "").lower()
    if not host or host in ("127.0.0.1", "localhost", "::1"):
        return ""
    try:
        with urllib.request.urlopen(f"{base.rstrip('/')}/sap/public/info", timeout=PROBE_TIMEOUT,
                                    context=insecure_ctx()) as r:
            body = r.read(20000).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - any failure means "this source does not know"
        return ""
    m = re.search(r"<RFCSYSID>\s*([A-Z0-9]{3})\s*<", body)
    return m.group(1) if m else ""


def resolve_context(start: Path, sid_lookup=public_info_sid) -> dict:
    conn = read_conn(start)
    fm = brief_front_matter(start)
    sid = pinned_system(start)
    url = conn.get("ADT_SAP_URL", "")
    client = conn.get("ADT_SAP_CLIENT", "")
    entry = system_entry(fm.get("systems", ""), sid, url, client)
    sid_source = "pin" if sid else ""
    if not sid and entry.get("sid"):
        sid, sid_source = str(entry["sid"]).upper(), "brief systems entry"
    if not sid and url:
        sid = sid_lookup(url)
        sid_source = "sap/public/info" if sid else ""
    if "screen_drivers" in entry:
        order, source = parse_order(entry["screen_drivers"]), "brief systems entry"
    elif "screen_drivers" in fm:
        order, source = parse_order(fm["screen_drivers"]), "brief"
    else:
        order, source = list(DEFAULT_ORDER), "default"
    tier = (conn.get("ADT_SAP_TIER") or str(entry.get("role", ""))).upper()
    return {"order": order, "order_source": source, "system": sid, "client": client,
            "tier": tier, "web_url": conn.get("ADT_EXTERNAL_URL") or url, "conn_found": bool(conn),
            "host": urlparse(url).hostname or "", "system_source": sid_source, "cwd": str(start)}


# ---------------------------------------------------------------- preflights

def probe_webgui(base: str, client: str) -> tuple[bool, str]:
    host = (urlparse(base).hostname or "").lower()
    if not host:
        return False, "no system address in .conn_adt"
    if host in ("127.0.0.1", "localhost", "::1"):
        return False, ("the connection is a local router bridge (" + host + "), not a web address; "
                       "WebGUI needs the system's HTTP(S) port, set ADT_EXTERNAL_URL if it has one")
    url = f"{base.rstrip('/')}/sap/bc/gui/sap/its/webgui" + (f"?sap-client={client}" if client else "")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=PROBE_TIMEOUT,
                                    context=insecure_ctx()):
            return True, ""
    except urllib.error.HTTPError as exc:     # 401, 403, 302: the service is there and answering
        if exc.code < 500 and exc.code != 404:
            return True, ""
        return False, f"WebGUI answered HTTP {exc.code} at {host}"
    except Exception as exc:  # noqa: BLE001 - every network failure means "not reachable"
        return False, f"WebGUI did not answer at {host} ({type(exc).__name__}): port closed or no route"


def preflight_webgui(ctx: dict) -> dict:
    if not shutil.which("node"):
        return {"driver": "webgui", "ok": False,
                "reason": "Node is not installed on this machine (capture.js needs it)"}
    try:
        pc = subprocess.run(["node", str(HERE / "precheck.js")], capture_output=True, text=True,
                            timeout=60, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"driver": "webgui", "ok": False, "reason": f"precheck.js did not run ({exc})"}
    if pc.returncode != 0:
        tail = [ln for ln in (pc.stdout + pc.stderr).splitlines() if "FAIL" in ln or "missing" in ln.lower()]
        return {"driver": "webgui", "ok": False,
                "reason": "capture.js is not ready: " + ("; ".join(tail[:3]) or "precheck.js failed")}
    ok, why = probe_webgui(ctx["web_url"], ctx["client"])
    return {"driver": "webgui", "ok": ok, **({} if ok else {"reason": why})}


def preflight_sapgui(ctx: dict) -> dict:
    sys.path.insert(0, str(HERE))
    import sapgui_drive  # noqa: E402 - sits next to this file
    res = sapgui_drive.preflight(ctx["system"], ctx["client"], host=ctx.get("host", ""))
    return {k: v for k, v in res.items() if k in ("driver", "ok", "reason")}


def preflight_desktop(ctx: dict, listed: bool) -> dict:
    if not listed:
        return {"driver": "desktop", "ok": False, "reason": "the project brief does not list desktop"}
    if ctx["tier"] not in ("DEV", ""):
        return {"driver": "desktop", "ok": False, "reason": f"desktop runs on DEV only; this is {ctx['tier']}"}
    sys.path.insert(0, str(HERE))
    import desktop_drive  # noqa: E402 - sits next to this file
    res = desktop_drive.preflight(Path(ctx.get("cwd") or "."))
    return {k: v for k, v in res.items() if k in ("driver", "ok", "reason")}


def shown(ctx: dict) -> dict:
    """What the answer says about the system. web_url is scheme, host and port only: capture.js's
    `baseUrl`. The host alone sent a run to port 443, which answered 503 (NS4, 2026-12-25)."""
    out = {k: ctx.get(k, "") for k in KEYS_OUT}
    u = urlparse(out["web_url"])
    out["web_url"] = f"{u.scheme}://{u.netloc.rpartition('@')[2]}" if u.scheme and u.hostname else ""
    return out


def route(ctx: dict, only: str = "", checks: dict | None = None) -> dict:
    checks = checks or {"webgui": preflight_webgui, "sapgui-scripting": preflight_sapgui,
                        "desktop": lambda c: preflight_desktop(c, "desktop" in c["order"])}
    order = [only] if only else ctx["order"]
    tried = []
    for name in order:
        res = checks[name](ctx)
        tried.append(res)
        if res.get("ok"):
            return {"driver": name, "tried": tried, **shown(ctx)}
    return {"driver": None, "tried": tried, **shown(ctx)}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="screen_route.py")
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--driver", choices=DRIVERS)
    a = ap.parse_args(argv)
    try:
        ctx = resolve_context(Path(a.cwd).resolve())
    except ValueError as exc:
        print(json.dumps({"driver": None, "error": str(exc)}, ensure_ascii=False))
        return 2
    res = route(ctx, a.driver or "")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res["driver"] else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
