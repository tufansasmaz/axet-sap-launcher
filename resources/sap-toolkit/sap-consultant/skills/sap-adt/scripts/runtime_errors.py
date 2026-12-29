"""What SAP recorded when something failed at run time and left no short dump.

Five places a support consultant opens by hand: failed IDocs (WE02), stuck RFC queues
(SM58, SMQ1, SMQ2), aborted updates (SM13), the application log (SLG1) and the SAP Gateway
error log (/IWFND/ERROR_LOG). Everything here READS: tables through the data preview, the
two logs through SAP's own services. The callers hand in `rows(sql, n)` (rows as dicts,
raises when SAP refuses) and `get(path)` (HTTP response), so the module runs without SAP
in the tests. Tables, columns and both services were read on NS4 on 2026-12-22.

One clause per SQL line: the data preview cuts long lines, and a literal cut in two is a
syntax error.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from urllib.parse import quote

KINDS = ("idoc", "queue", "update", "applog", "odata")
MAX_ROWS = 500

# SAP's status numbers: 01-49 outbound, 50-75 inbound. "waiting" is not an error to SAP
# and is what a stuck interface looks like: nothing ever picks the IDoc up.
IDOC_ERROR = ("02", "04", "05", "20", "26", "29", "34", "37", "40",
              "51", "56", "60", "61", "63", "65")
IDOC_WAITING = ("30", "64", "66", "69", "75")

_APPLOG = "/sap/opu/odata/sap/APL_LOG_MANAGEMENT_SRV/ApplicationLogOverviewSet"
_GW_LOG = "/sap/bc/adt/gw/errorlog"
_ATOM = "{http://www.w3.org/2005/Atom}"


def _q(value: object) -> str:
    return str(value or "").strip().upper().replace("'", "''")


def _like(field: str, value: str) -> str:
    """`field = 'X'`, or LIKE when the value carries SAP's `*` / `+` wildcards."""
    v = _q(value)
    if "*" in v or "+" in v:
        return f"{field} LIKE '{v.replace('*', '%').replace('+', '_')}'"
    return f"{field} = '{v}'"


def _sql(select: str, table: str, where: list[str], tail: str = "") -> str:
    lines = [f"SELECT {select}", f"FROM {table}"]
    if where:
        lines.append("WHERE " + "\nAND ".join(where))
    if tail:
        lines.append(tail)
    return "\n".join(lines)


def _in(values: tuple[str, ...]) -> str:
    return "( " + ", ".join(f"'{v}'" for v in values) + " )"


def fill_message(text: str, *values: str) -> str:
    """SAP message text with its variables put in: `&1`..`&4`, then the bare `&` in order."""
    vals = [str(v or "").strip() for v in values]
    out = re.sub(r"&([1-4])", lambda m: vals[int(m[1]) - 1] if int(m[1]) <= len(vals) else "", text or "")
    left = iter(vals)
    return re.sub(r"\s{2,}", " ", re.sub("&", lambda m: next(left, ""), out)).strip()


def _since(days: int) -> str:
    return (dt.date.today() - dt.timedelta(days=max(0, int(days)))).strftime("%Y%m%d")


def _refused(status: int) -> str:
    """401/403 is about the person, not about the system: never "the system does not have it"."""
    return {401: "SAP did not accept the logon for this service (HTTP 401)",
            403: "the SAP user is not authorized for this service (HTTP 403)"}.get(status, "")


def _list(kind: str, rows: list[dict], limit: int, **extra: object) -> dict:
    return {"ok": True, "kind": kind, "count": len(rows), "entries": rows,
            "truncated": len(rows) >= limit, **extra}


# ---------------------------------------------------------------------- IDocs

def idocs(rows: Callable, key: str, name: str, user: str, days: int, limit: int) -> dict:
    if key:
        return _idoc(rows, key)
    since = _since(days)
    where = [f"status IN {_in(IDOC_ERROR + IDOC_WAITING)}", f"upddat >= '{since}'"]
    if name:
        where.append(_like("mestyp", name))
    found = rows(_sql("docnum, status, direct, mestyp, mescod, sndprn, rcvprn, upddat, updtim",
                      "edidc", where, "ORDER BY upddat DESCENDING, updtim DESCENDING"), MAX_ROWS if user else limit)
    last = _last_status(rows, [r["DOCNUM"] for r in found])
    out = [{"idoc": r["DOCNUM"].lstrip("0"), "status": r["STATUS"],
            "state": "error" if r["STATUS"] in IDOC_ERROR else "waiting",
            "direction": "outbound" if r["DIRECT"] == "1" else "inbound",
            "message_type": r["MESTYP"], "message_code": r.get("MESCOD", ""),
            "sender": r["SNDPRN"], "receiver": r["RCVPRN"],
            "date": r["UPDDAT"], "time": r["UPDTIM"], **last.get(r["DOCNUM"], {})} for r in found]
    if user:
        out = [e for e in out if e.get("user", "").upper() == user.strip().upper()]
    res = _list("idoc", out[:limit], limit, since=since, transaction="WE02",
                hint="key=<idoc> gives one IDoc's whole status history")
    if user and len(found) >= MAX_ROWS:       # the user is in the status record, not in the header
        res.update(truncated=True, searched=f"only the newest {MAX_ROWS} IDocs were searched for this user: "
                                            "an empty or short list is not proof. Narrow with name or days")
    return res


def _status_text(r: dict) -> str:
    return fill_message(r.get("STATXT", ""), *(r.get(f"STAPA{i}", "") for i in range(1, 5)))


_EDIDS = ("docnum, countr, credat, cretim, status, uname, repid, statxt, stamid, stamno, "
          "stapa1, stapa2, stapa3, stapa4")


def _last_status(rows: Callable, docs: list[str]) -> dict:
    """The newest status record's message of each IDoc: the sentence WE02 shows in red."""
    last: dict[str, tuple] = {}
    for i in range(0, len(docs), 40):
        keys = "\nOR ".join(f"docnum = '{_q(d)}'" for d in docs[i:i + 40])
        for r in rows(_sql(_EDIDS.replace(", ", ",\n", 1), "edids", [f"( {keys} )"]), 2000):
            order = (r["CREDAT"], r["CRETIM"], r["COUNTR"])
            if r["DOCNUM"] not in last or order > last[r["DOCNUM"]][0]:
                last[r["DOCNUM"]] = (order, r)
    return {d: {"message": _status_text(r), "message_id": f"{r['STAMID']} {r['STAMNO']}".strip(),
                "user": r["UNAME"]} for d, (_, r) in last.items()}


def _idoc(rows: Callable, key: str) -> dict:
    num = re.sub(r"\D", "", key).zfill(16)
    head = rows(_sql("docnum, status, direct, mestyp, idoctp, cimtyp, sndprn, rcvprn, rcvpor, credat, cretim",
                     "edidc", [f"docnum = '{num}'"]), 1)
    if not head:
        return {"ok": False, "error": "not_found", "message": f"No IDoc {key} in this client."}
    hist = rows(_sql(_EDIDS.replace(", ", ",\n", 1), "edids", [f"docnum = '{num}'"]), 200)
    hist.sort(key=lambda r: (r["CREDAT"], r["CRETIM"], r["COUNTR"]))
    h = head[0]
    return {"ok": True, "kind": "idoc", "idoc": key, "status": h["STATUS"],
            "direction": "outbound" if h["DIRECT"] == "1" else "inbound",
            "message_type": h["MESTYP"], "basic_type": h["IDOCTP"], "extension": h["CIMTYP"],
            "sender": h["SNDPRN"], "receiver": h["RCVPRN"], "port": h["RCVPOR"],
            "created": f"{h['CREDAT']} {h['CRETIM']}",
            "history": [{"status": r["STATUS"], "date": r["CREDAT"], "time": r["CRETIM"],
                         "user": r["UNAME"], "program": r["REPID"], "message": _status_text(r),
                         "message_id": f"{r['STAMID']} {r['STAMNO']}".strip()} for r in hist],
            "not_read": "the segments (EDID4): business data; WE02 shows them"}


# --------------------------------------------------------------------- queues

def queues(rows: Callable, key: str, name: str, user: str, days: int, limit: int) -> dict:
    """tRFC and qRFC entries that did not go through, one row per distinct failure.

    Grouped by SAP: a dead destination leaves hundreds of identical rows (696 on NS4), and
    a list of them says less than one line with a count.
    """
    since = _since(days)
    out = []
    for table, label, tcode in (("arfcsstate", "tRFC", "SM58"), ("trfcqin", "qRFC inbound", "SMQ2"),
                                ("trfcqout", "qRFC outbound", "SMQ1")):
        trfc = table == "arfcsstate"
        f = (dict(dest="arfcdest", fm="arfcfnam", state="arfcstate", msg="arfcmsg",
                  day="arfcdatum", user="arfcuser", queue="") if trfc else
             dict(dest="dest", fm="qrfcfnam", state="qstate", msg="errmess",
                  day="qrfcdatum", user="qrfcuser", queue="qname"))
        where = [f"{f['day']} >= '{since}'"]
        if trfc:
            where.append("arfcstate <> 'EXECUTED'")
        if name:
            where.append(_like(f["fm"], name))
        if user:
            where.append(_like(f["user"], user))
        if key:
            where.append(_like(f["queue"] or f["dest"], key))
        group = [f["dest"], f["fm"], f["state"], f["msg"]]
        found = rows(_sql(", ".join(group) + ",\nCOUNT( * ) AS cnt,\n"
                          f"MIN( {f['day']} ) AS first_day, MAX( {f['day']} ) AS last_day"
                          + (f",\nMIN( {f['queue']} ) AS queue" if f["queue"] else ""),
                          table, where, "GROUP BY " + ",\n".join(group)), limit)
        out += [{"queue_type": label, "transaction": tcode, "destination": r[f["dest"].upper()],
                 "function": r[f["fm"].upper()], "state": r[f["state"].upper()],
                 "message": r[f["msg"].upper()], "count": int(r["CNT"] or 0),
                 "first": r["FIRST_DAY"], "last": r["LAST_DAY"],
                 **({"queue_example": r["QUEUE"]} if f["queue"] else {})} for r in found]
    out.sort(key=lambda e: (e["last"], e["count"]), reverse=True)
    return _list("queue", out[:limit], limit, since=since,
                 not_read="bgRFC (SBGRFCMON) and the call's own data")


# -------------------------------------------------------------------- updates

def updates(rows: Callable, key: str, name: str, user: str, days: int, limit: int) -> dict:
    where = [f"vbdate >= '{_since(days)}000000'"]
    if key:
        where = [f"vbkey = '{_q(key)}'"]
    if name:
        where.append(f"( {_like('vbtcode', name)}\nOR {_like('vbreport', name)} )")
    if user:
        where.append(_like("vbusr", user))
    heads = rows(_sql("vbkey, vbusr, vbreport, vbtcode, vbrc, vbstate, vbdate", "vbhdr", where,
                      "ORDER BY vbdate DESCENDING"), limit)
    errors: dict[str, list] = {}
    for i in range(0, len(heads), 40):
        keys = "\nOR ".join(f"vbkey = '{_q(h['VBKEY'])}'" for h in heads[i:i + 40])
        for r in rows(_sql("vbkey, vbmodcnt, vbfunc, vbreport, vbline, arbgb, msgnr", "vberror",
                           [f"( {keys} )"]), 1000):
            errors.setdefault(r["VBKEY"], []).append(
                {"function": r["VBFUNC"], "program": r["VBREPORT"], "line": r["VBLINE"],
                 "message_id": f"{r['ARBGB']} {r['MSGNR']}".strip()})
    out = [{"key": h["VBKEY"], "user": h["VBUSR"], "transaction": h["VBTCODE"], "program": h["VBREPORT"],
            "date": h["VBDATE"], "state": h["VBSTATE"], "return_code": h["VBRC"],
            "failed_modules": errors.get(h["VBKEY"], [])} for h in heads]
    return _list("update", out, limit, since=_since(days), opened_with="SM13",
                 note="SAP deletes an update record once it has run: what is listed is unfinished or failed. "
                      "The short dump of a failed one is in adt_dumps at the same time.")


# ------------------------------------------------------------ application log

def applog(rows: Callable, get: Callable, key: str, name: str, user: str, days: int, limit: int,
           text: str = "") -> dict:
    if key:
        return _applog_messages(rows, get, key, limit)
    since = _since(days)
    where = [f"aldate >= '{since}'", "( msg_cnt_e > 0\nOR msg_cnt_a > 0 )"]
    if name:
        obj, _, sub = name.partition("/") if not name.startswith("/") else (name, "", "")
        where.append(_like("object", obj))
        if sub:
            where.append(_like("subobject", sub))
    if text:
        where.append(_like("extnumber", text))
    if user:
        where.append(_like("aluser", user))
    found = rows(_sql("lognumber, log_handle, object, subobject, extnumber,\naldate, altime, aluser, "
                      "altcode, alprog, msg_cnt_a, msg_cnt_e, msg_cnt_w", "balhdr", where,
                      "ORDER BY aldate DESCENDING, altime DESCENDING"), limit)
    out = [{"key": r["LOG_HANDLE"], "log_number": r["LOGNUMBER"].lstrip("0"), "object": r["OBJECT"],
            "subobject": r["SUBOBJECT"], "external_id": r["EXTNUMBER"], "date": r["ALDATE"], "time": r["ALTIME"],
            "user": r["ALUSER"], "transaction": r["ALTCODE"], "program": r["ALPROG"],
            "aborts": int(r["MSG_CNT_A"] or 0), "errors": int(r["MSG_CNT_E"] or 0),
            "warnings": int(r["MSG_CNT_W"] or 0)} for r in found]
    return _list("applog", out, limit, since=since, transaction="SLG1",
                 hint="key=<key> gives one log's messages")


def _applog_messages(rows: Callable, get: Callable, key: str, limit: int) -> dict:
    handle = key.strip()
    if handle.isdigit():       # a log number, as SLG1 shows it
        head = rows(_sql("log_handle", "balhdr", [f"lognumber = '{handle.zfill(20)}'"]), 1)
        if not head:
            return {"ok": False, "error": "not_found", "message": f"No application log {key}."}
        handle = head[0]["LOG_HANDLE"]
    path = (f"{_APPLOG}('{quote(handle, safe='')}')/ApplicationLogMessageSet"
            f"?$format=json&$top={limit}")
    r = get(path)
    if _refused(r.status_code):
        return {"ok": False, "error": "not_authorized", "http_status": r.status_code,
                "message": f"The log's messages were not read: {_refused(r.status_code)}. "
                           "Service APL_LOG_MANAGEMENT_SRV; SLG1 shows the same log."}
    if r.status_code != 200:
        return {"ok": False, "error": "service_not_available", "http_status": r.status_code,
                "message": "The messages of an application log are read through SAP's service "
                           "APL_LOG_MANAGEMENT_SRV, which this system does not offer "
                           f"(HTTP {r.status_code}). Open SLG1 with this log."}
    items = (json.loads(r.text).get("d") or {}).get("results") or []
    msgs = [{"no": m.get("MessageNumber", "").lstrip("0"), "type": m.get("Type", ""),
             "text": m.get("Text", ""), "has_long_text": bool(m.get("HasLongText"))} for m in items]
    return {"ok": True, "kind": "applog", "key": handle, "count": len(msgs),
            "errors": [m for m in msgs if m["type"] in ("A", "E", "X")], "messages": msgs,
            "truncated": len(msgs) >= limit}


# ---------------------------------------------------------- Gateway error log

def _plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).replace("\xa0", " ").strip(" –-")


def gateway_chapters(summary: str) -> dict:
    """SAP's HTML of one entry as {chapter id: [(name, value)] or text}."""
    out: dict = {}
    for part in re.split(r'(?=<h4 id=")', summary or "")[1:]:
        cid = re.match(r'<h4 id="(\w+)"', part)[1]
        if cid in ("HEADER", "SERVICE", "CONTEXT"):
            pairs = [(_plain(a), _plain(b)) for a, b in
                     re.findall(r"<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*</tr>", part, re.S)]
            out[cid] = [(a, b) for a, b in pairs if a and b]
        elif cid == "STACK":
            out[cid] = [_plain(x) for x in re.findall(r"<tr>(.*?)</tr>", part, re.S)][:25]
    return out


def _full(got: int, asked: int) -> bool:
    """SAP may cap the feed below what was asked, at a round number."""
    return got >= asked or (got >= 50 and got % 50 == 0)


def odata(get: Callable, key: str, name: str, user: str, days: int, limit: int) -> dict:
    # The feed takes no date and no service: read enough entries, then filter here.
    asked = MAX_ROWS if key or name or user else limit
    r = get(f"{_GW_LOG}?$top={asked}")
    if _refused(r.status_code):
        return {"ok": False, "error": "not_authorized", "http_status": r.status_code,
                "message": f"The Gateway error log was not read: {_refused(r.status_code)}. "
                           "It is not proof that there is no error; /IWFND/ERROR_LOG shows it."}
    if r.status_code != 200:
        return {"ok": False, "error": "not_available", "http_status": r.status_code,
                "message": f"This system does not offer the Gateway error log over ADT (HTTP {r.status_code}). "
                           "Open /IWFND/ERROR_LOG on the Gateway system."}
    raw = r.content if isinstance(getattr(r, "content", None), bytes) else r.text.encode("utf-8")
    since = _since(days)
    out = []
    entries = ET.fromstring(raw).findall(_ATOM + "entry")
    for e in entries:
        eid = (e.findtext(_ATOM + "id") or "").strip()
        when = (e.findtext(_ATOM + "updated") or "").strip()
        ch = gateway_chapters(e.findtext(_ATOM + "summary") or "")
        ctx = ch.get("CONTEXT", [])
        fact = dict(ch.get("HEADER", []) + ch.get("SERVICE", []))
        if key and key.strip() in (eid, eid.split("/")[-1]):
            return {"ok": True, "kind": "odata", "key": eid, "date": when,
                    "header": dict(ch.get("HEADER", [])), "service": dict(ch.get("SERVICE", [])),
                    "context": [{"name": a, "value": b} for a, b in ctx], "calls": ch.get("STACK", [])}
        if key or when[:10].replace("-", "") < since:
            continue
        service = fact.get("Service Name", "")
        who = fact.get("Username", "").split(" ")[0]
        if name and not re.fullmatch(re.escape(name.strip()).replace(r"\*", ".*"), service, re.I):
            continue
        if user and who.upper() != user.strip().upper():
            continue
        out.append({"key": eid, "date": when, "type": fact.get("Type", ""),
                    "text": fact.get("Short Text", "") or (e.findtext(_ATOM + "title") or "").strip(),
                    "service": service, "user": who,
                    "request": next((b for a, b in ctx if a == "REQUEST_URI"), "")})
    if key:
        return {"ok": False, "error": "not_found", "message": f"No entry {key} among the newest {len(entries)}."}
    res = _list("odata", out[:limit], limit, since=since, transaction="/IWFND/ERROR_LOG",
                hint="key=<key> gives the error context and the call stack")
    oldest = min((e.findtext(_ATOM + "updated") or "" for e in entries), default="")[:10].replace("-", "")
    if oldest >= since and entries and _full(len(entries), asked):
        res.update(truncated=True, searched=f"SAP gave its newest {len(entries)} entries, back to {oldest}: "
                                            "older ones of the asked days were not searched")
    return res


def read(kind: str, rows: Callable, get: Callable, key: str = "", name: str = "", user: str = "",
         text: str = "", days: int = 2, max_rows: int = 50) -> dict:
    kind = (kind or "").strip().lower()
    if kind not in KINDS:
        return {"ok": False, "error": "bad_argument",
                "message": f"kind must be one of {', '.join(KINDS)}, not {kind!r}."}
    limit = max(1, min(int(max_rows), MAX_ROWS))
    if kind == "applog":
        return applog(rows, get, key, name, user, days, limit, text)
    if kind == "odata":
        return odata(get, key, name, user, days, limit)
    return {"idoc": idocs, "queue": queues, "update": updates}[kind](rows, key, name, user, days, limit)
