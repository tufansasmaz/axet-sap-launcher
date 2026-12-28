#!/usr/bin/env python3
"""The system's external web address, read from SAP itself, and a direct route past the router bridge.

SICF "Test Service" gives the server's INTERNAL name and ICM port. The address /UI2/FLP opens is the
one in table HTTPURLLOC (not verified in SAP's code; the two matched on two systems). This reads it
with a SELECT, builds the Fiori Launchpad link, and, when the connection goes through the RFC bridge
and the address proves to be the same system, points .conn_adt at it: the direct address needs
no bridge process, no JVM or RFC library, and it is SAP's own SOAP-RFC handler that answers.

    py external_url.py --cwd <project>            what would be written; nothing is
    py external_url.py --cwd <project> --write    write ADT_EXTERNAL_URL and ADT_FLP_URL; on a
                                                  bridge connection also switch, if every check passes

Switching (bridge connection, DEV only) needs every one of these, in order; the first that fails
leaves .conn_adt as it is:
  1. an HTTPS address in HTTPURLLOC (a password is never sent over plain HTTP);
  2. without any password: /sap/bc/adt/discovery and /sap/bc/soap/rfc answer 401 with SAP's logon
     realm naming THIS system id and client, over a certificate this PC trusts;
  3. a person has named the host: BRIDGE_DIRECT_HOST=<host> in .env (or the environment), or
     --trust-host <host>. The 401 realm in step 2 is text any server can send, so it narrows the
     address down but proves nothing about who runs it; the password is not sent to a host nobody named;
  4. one logon (no retry; a refused one is remembered and not tried again until .conn_adt changes);
  5. the same T000 row and latest transports read through the bridge and through the address.
Then .conn_adt.bak is written, ADT_SAP_URL becomes the address (ADT_BRIDGE_URL keeps the bridge) and
the new connection is checked: a running project server is restarted and asked; with none running, one
read through the engine's own client built from the new file (its certificate setting included). If that
check fails the old file is put back. Opt out with BRIDGE_DIRECT=off (.env or environment).

SAP is only read. The password is read from .conn_adt and printed nowhere.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from sapgui_landscape import merge_kv, read_kv  # noqa: E402  (.conn_adt read and merged one way)

FLP_PATH = "/sap/bc/ui2/flp"
PROBE_PATHS = ("/sap/bc/adt/discovery", "/sap/bc/soap/rfc")
REALM_RE = re.compile(r"\[([A-Z][A-Z0-9]{2})(?:/(\d{3}))?\]")
STATE = Path(".tmp") / "external_url.json"       # refused logons, next to the bridge's log
ROWS_SQL = "SELECT mandt, sort_key, protocol, applicatn, for_domain, host, port FROM httpurlloc"
LATEST_TR_SQL = ("SELECT trkorr, as4date, as4time FROM e070 "
                 "ORDER BY as4date DESCENDING, as4time DESCENDING, trkorr DESCENDING")
PROBE_TIMEOUT_S = 8     # no password: an address that does not answer soon is not waited for
LOGON_TIMEOUT_S = 30    # a first logon on a cold system loads code before it answers


def say(text: str) -> None:
    print(f"[EXTERNAL] {text}")


# --- HTTPURLLOC ------------------------------------------------------------------------

def _text(value) -> str:
    return "" if value is None else str(value).strip()


def _generic(row: dict) -> bool:
    """APPLICATN and FOR_DOMAIN blank or '*': both mean 'every'. Cloud systems send them empty."""
    return _text(row.get("APPLICATN")) in ("", "*") and _text(row.get("FOR_DOMAIN")) in ("", "*")


def ranked(rows: list[dict], client: str) -> list[dict]:
    """The rows for this client (else the client-independent ones), best first: general rows,
    then HTTPS before HTTP, then the smallest SORT_KEY."""
    own = [r for r in rows if _text(r.get("MANDT")) == client]
    mine = own or [r for r in rows if _text(r.get("MANDT")) in ("", "000")]

    def rank(r: dict) -> tuple:
        key = _text(r.get("SORT_KEY"))
        return (0 if _generic(r) else 1, 0 if _text(r.get("PROTOCOL")).upper() == "HTTPS" else 1,
                int(key) if key.isdigit() else 0)

    return sorted(mine, key=rank)


def origin_of(row: dict) -> str | None:
    """protocol://host[:port]; the default port is left out. None for a row without a host."""
    proto = _text(row.get("PROTOCOL")).lower() or "https"
    host = _text(row.get("HOST")).lower()
    port = _text(row.get("PORT")).lstrip("0")
    if proto not in ("http", "https") or not re.fullmatch(r"[a-z0-9.\-]+", host) or (port and not port.isdigit()):
        return None
    default = {"http": "80", "https": "443"}[proto]
    return f"{proto}://{host}" + ("" if not port or port == default else f":{port}")


def origins(rows: list[dict], client: str) -> list[str]:
    out: list[str] = []
    for row in ranked(rows, client):
        origin = origin_of(row)
        if origin and origin not in out:
            out.append(origin)
    return out


def flp_link(origin: str, client: str, language: str) -> str:
    return f"{origin}{FLP_PATH}?sap-client={client}&sap-language={language}"


# --- the checks ------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the logon to another host: it is an answer, not followed."""

    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url: str, headers: dict, timeout: float = PROBE_TIMEOUT_S) -> tuple[int, dict, bytes]:
    """GET over a certificate the PC's own store trusts. (status, lower-cased headers, body);
    status 0 with the reason in the body when nothing answered."""
    context = ssl.create_default_context()
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(4000)
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, b""
    except (urllib.error.URLError, OSError, ValueError) as e:
        return 0, {}, str(getattr(e, "reason", e)).encode("utf-8", "replace")


def probe(origin: str, sid: str, client: str, get=None) -> str | None:
    """Without a password: both services published, behind SAP's logon of this SID and client.
    None when so, else the reason."""
    get = get or fetch
    for path in PROBE_PATHS:
        status, headers, body = get(f"{origin}{path}?sap-client={client}", {})
        if status == 0:
            return f"no answer ({body.decode('utf-8', 'replace')[:120]})"
        if status != 401:
            return f"{path} answers HTTP {status}, not SAP's logon (401)"
        found = REALM_RE.search(headers.get("www-authenticate", ""))
        if not found:
            return f"{path} asks for a logon that does not name the system; nothing to compare before a password"
        if found.group(1) != sid.upper() or (found.group(2) and found.group(2) != client):
            return f"it is system {found.group(1)} client {found.group(2) or '?'}, not {sid.upper()} client {client}"
    return None


def logon(origin: str, user: str, password: str, client: str, get=None) -> str | None:
    """ONE request with the password. None when SAP takes it, else the reason; never retried."""
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    get = get or (lambda url, headers: fetch(url, headers, LOGON_TIMEOUT_S))
    status, headers, body = get(f"{origin}{PROBE_PATHS[0]}?sap-client={client}",
                                {"Authorization": f"Basic {token}", "Accept": "application/atomsvc+xml"})
    if status == 200 and b"service" in body:
        return None
    if status in (401, 403):
        return "refused"
    return f"HTTP {status}"


def fingerprint(query, client: str) -> tuple:
    """What a copy of a system does not share for long: the client's T000 row and the latest requests.
    query(sql, max_rows) -> rows; an empty answer is a failure, not a match."""
    t000 = query(f"SELECT mandt, logsys, cccategory FROM t000 WHERE mandt = '{client}'", 1)
    latest = query(LATEST_TR_SQL, 5)
    if not t000 or not latest:
        raise RuntimeError("T000 or E070 could not be read")
    return tuple(tuple(_text(v) for v in row) for row in t000 + latest)


def engine_client(url: str | None, conn: dict, trust_system_store: bool):
    """The engine's client: the project's own connection (url None, whatever its logon type), or `url`
    with this project's user and password."""
    from sap_adt_lib import SAPADTClient
    if url is None:
        return SAPADTClient()
    adt = SAPADTClient(url=url, user=conn["ADT_SAP_USER"], password=conn["ADT_SAP_PASSWORD"],
                       client=conn["ADT_SAP_CLIENT"], language=conn.get("ADT_SAP_LANGUAGE", "EN"),
                       auth_type="basic")
    if trust_system_store:
        from requests.adapters import HTTPAdapter

        class _Trusted(HTTPAdapter):
            def init_poolmanager(self, *a, **k):
                k["ssl_context"] = ssl.create_default_context()
                return super().init_poolmanager(*a, **k)

        adt.session.mount("https://", _Trusted(max_retries=0))
        adt.session.verify = True
    return adt


def engine_query(adt):
    """query(sql, max_rows) -> rows as lists, through the engine's own data-preview parser."""
    from types import SimpleNamespace
    from sap_client import SAPClient

    def query(sql: str, max_rows: int) -> list:
        reply = SAPClient.run_sql_query(SimpleNamespace(adt_client=adt), sql, max_rows)
        return (reply or {}).get("data") or []

    return query


def read_rows(query) -> list[dict]:
    names = ("MANDT", "SORT_KEY", "PROTOCOL", "APPLICATN", "FOR_DOMAIN", "HOST", "PORT")
    return [dict(zip(names, row)) for row in query(ROWS_SQL, 100)]


# --- the project -------------------------------------------------------------------------

def bridge_url(url: str) -> bool:
    return urlsplit(url or "").hostname in ("127.0.0.1", "localhost")


def tier(project: Path) -> str:
    import guardrails
    return guardrails.tier_and_source(project)[0]


def opted_out(project: Path) -> bool:
    value = os.environ.get("BRIDGE_DIRECT") or read_kv(project / ".env").get("BRIDGE_DIRECT", "")
    return value.strip().strip("\"'").lower() in ("off", "0", "false", "no")


def confirmed_host(project: Path, origin: str, trust_host: str = "") -> bool:
    """The password goes only to a host a person named: --trust-host, or BRIDGE_DIRECT_HOST (comma list)."""
    host = (urlsplit(origin).hostname or "").lower()
    named = trust_host or os.environ.get("BRIDGE_DIRECT_HOST") or read_kv(project / ".env").get("BRIDGE_DIRECT_HOST", "")
    return bool(host) and host in {h.strip().lower() for h in named.split(",") if h.strip()}


def _state(project: Path) -> dict:
    try:
        return json.loads((project / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def refused_before(project: Path, origin: str) -> bool:
    stamp = (project / ".conn_adt").stat().st_mtime_ns
    return _state(project).get("refused", {}).get(origin) == stamp


def remember_refusal(project: Path, origin: str) -> None:
    data = _state(project)
    data.setdefault("refused", {})[origin] = (project / ".conn_adt").stat().st_mtime_ns
    (project / STATE).parent.mkdir(parents=True, exist_ok=True)
    (project / STATE).write_text(json.dumps(data, indent=1), encoding="utf-8")


def write_keys(project: Path, updates: dict) -> None:
    conn = project / ".conn_adt"
    conn.with_name(".conn_adt.bak").write_bytes(conn.read_bytes())
    conn.write_text(merge_kv(conn, updates, "set by external_url.py"), encoding="utf-8")


def restart_server(project: Path) -> bool | None:
    """Restart the project's ADT server if one answers: it read the old address once, at start.
    None when none was running; else whether the new one came up."""
    import adt_call
    try:
        state = json.loads((project / adt_call.STATE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not state.get("port") or not adt_call.healthy(state):
        return None
    return not adt_call.start_server(project, restart=True).get("error")


def server_logon(project: Path) -> bool:
    run = subprocess.run([sys.executable, str(_HERE / "adt_call.py"), "adt_logon", "{}"], cwd=project,
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         stdin=subprocess.DEVNULL, timeout=300)
    try:
        return bool(json.loads(run.stdout).get("ok"))
    except ValueError:
        return False


def engine_logon(project: Path, client: str, make_client, make_query) -> bool:
    """With no server running: one read through the engine's own client built from the new .conn_adt, so
    what is checked (the certificate setting included) is what the next server start will use."""
    use_project(project)
    try:
        query = make_query(make_client(None, {}, False))
        return bool(query(f"SELECT mandt FROM t000 WHERE mandt = '{client}'", 1))
    except Exception as exc:  # noqa: BLE001 -- said, and the old file goes back
        say(f"the engine could not use the new connection: {str(exc)[:160]}")
        return False


def switch(project: Path, origin: str, conn: dict, link: str, *, make_client, make_query, restart=None,
           check=None) -> bool:
    """Point .conn_adt at the verified address; put the old file back if the new connection fails."""
    path = project / ".conn_adt"
    before = path.read_bytes()
    write_keys(project, {"ADT_SAP_URL": origin, "ADT_BRIDGE_URL": conn["ADT_SAP_URL"],
                         "ADT_EXTERNAL_URL": origin, "ADT_FLP_URL": link})
    restarted = (restart or restart_server)(project)
    if restarted is None:
        ok = engine_logon(project, conn["ADT_SAP_CLIENT"], make_client, make_query)
    else:
        ok = restarted and (check or server_logon)(project)
    if not ok:
        path.write_bytes(before)
        use_project(project)
        if restarted is not None:
            (restart or restart_server)(project)
        say("the new connection did not check out: .conn_adt is back to the bridge")
        return False
    say(f"switched: ADT_SAP_URL is now the external address (the bridge stays in ADT_BRIDGE_URL; .conn_adt.bak "
        f"has the previous file){'; the project server was restarted' if restarted else ''}")
    say("the bridge is no longer needed: stop it if it runs (that ends its SAP session and any lock held through it)")
    say("an agent session that holds its own MCP server (Claude Code) must reconnect it now")
    return True


def run(project: Path, *, write: bool, query_url: str = "", sid: str = "", get=None, make_client=None,
        make_query=None, restart=None, check=None, trust_host: str = "") -> int:
    """0: link written/shown (and switched, when asked and possible); 1: nothing usable; 2: not attempted."""
    conn = read_kv(project / ".conn_adt")
    bridged = bridge_url(conn.get("ADT_SAP_URL", ""))
    needed = ("ADT_SAP_URL", "ADT_SAP_CLIENT") + (("ADT_SAP_USER", "ADT_SAP_PASSWORD") if bridged else ())
    missing = [k for k in needed if not conn.get(k)]
    if missing:
        say(f"not attempted: .conn_adt lacks {', '.join(missing)}")
        return 2
    if tier(project) != "DEV":
        say(f"not attempted: tier {tier(project)}; free SQL on a QA/production system is the project's to open")
        return 2
    make_client = make_client or engine_client
    make_query = make_query or engine_query
    client = conn["ADT_SAP_CLIENT"]
    here = make_query(make_client((query_url or conn["ADT_SAP_URL"]) if bridged else None, conn, False))
    try:
        rows = read_rows(here)
    except Exception as exc:  # noqa: BLE001 -- said, not raised: the connection itself keeps working
        say(f"HTTPURLLOC could not be read: {str(exc)[:160]}")
        return 1
    found = origins(rows, client)
    if not found:
        say("HTTPURLLOC has no row for this client: no link is made up (SMICM > Services, or ask Basis)")
        return 1
    language = (conn.get("ADT_SAP_LANGUAGE") or "EN").upper()
    link = flp_link(found[0], client, language)
    say(f"HTTPURLLOC: {len(rows)} row(s); Fiori Launchpad: {link}")

    if not bridged:
        if write:
            write_keys(project, {"ADT_EXTERNAL_URL": found[0], "ADT_FLP_URL": link})
            say("written to .conn_adt (ADT_EXTERNAL_URL, ADT_FLP_URL); ADT_SAP_URL unchanged")
        else:
            say("nothing written (--write adds ADT_EXTERNAL_URL and ADT_FLP_URL)")
        return 0

    if opted_out(project):
        say("BRIDGE_DIRECT=off: the bridge stays")
        return 2
    sid = sid or conn.get("ADT_SAP_SID", "")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{2}", sid):
        say("no system id to compare the address with (ADT_SAP_SID): the bridge stays")
        return 1
    reasons = []
    for origin in [o for o in found if o.startswith("https://")]:
        why = probe(origin, sid, client, get)
        if why is None and refused_before(project, origin):
            why = "a logon there was refused before; not tried again until .conn_adt changes"
        if why is None and not write:
            say(f"{origin} answers as {sid} client {client}; --write checks the logon, compares the data and switches")
            return 0
        if why is None and not confirmed_host(project, origin, trust_host):
            host = urlsplit(origin).hostname
            why = (f"{host} answers as {sid} client {client}, but that text proves nothing about who runs the "
                   f"server, so the password is not sent there until a person names it: if {host} is this "
                   f"customer's own address, add BRIDGE_DIRECT_HOST={host} to .env (or run once with "
                   f"--trust-host {host})")
        if why is None:
            why = logon(origin, conn["ADT_SAP_USER"], conn["ADT_SAP_PASSWORD"], client, get)
            if why == "refused":
                remember_refusal(project, origin)
                why = "the logon was refused there: not tried again (a wrong password locks accounts)"
        if why is None:
            try:
                there = make_query(make_client(origin, conn, True))
                if fingerprint(here, client) != fingerprint(there, client):
                    why = "its T000 row or latest transports differ from the bridge's: another system or a copy"
            except Exception as exc:  # noqa: BLE001
                why = f"the comparison could not be read: {str(exc)[:160]}"
        if why is None:
            return 0 if switch(project, origin, conn, flp_link(origin, client, language), make_client=make_client,
                               make_query=make_query, restart=restart, check=check) else 1
        reasons.append(f"{origin}: {why}")
    if not reasons:
        reasons = ["HTTPURLLOC has no HTTPS address; a password is never sent over plain HTTP"]
    for reason in reasons:
        say(reason)
    say("the bridge stays; ADT and SOAP-RFC both go through it")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The external web address from HTTPURLLOC: Fiori link, direct route.")
    ap.add_argument("--cwd", default=".", help="the project folder (holds .conn_adt)")
    ap.add_argument("--write", action="store_true", help="write the keys and, on a bridge connection, switch")
    ap.add_argument("--trust-host", default="", help="the host the password may go to (as BRIDGE_DIRECT_HOST)")
    a = ap.parse_args(argv)
    project = Path(a.cwd).resolve()
    if not (project / ".conn_adt").is_file():
        say(f"no .conn_adt in {project}")
        return 2
    use_project(project)
    return run(project, write=a.write, trust_host=a.trust_host)


def use_project(project: Path) -> None:
    """Point the engine's configuration at this project's .conn_adt."""
    from sap_adt_lib import set_explicit_working_dir
    set_explicit_working_dir(str(project))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
