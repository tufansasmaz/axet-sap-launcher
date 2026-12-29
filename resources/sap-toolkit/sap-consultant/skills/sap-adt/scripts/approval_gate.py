#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A person's yes before a write reaches SAP, when AXET Studio watches the project.

axet-code 1.6.1 asks no permission: `axet-code run` writes files and runs commands under
"ask" rules too (measured 2026-12-23), so an agent's word that the consultant agreed is
not a gate. Studio is. While it has the project open it writes

    <project>/.axet-code/sap-approval.json   {"port": n, "token": "...", "pid": n}

and listens on 127.0.0.1:<port>. write_gate.refusal() calls ask() for every call that
would change SAP, after the read-only gate and the code rules have passed, so the
person is asked only about a write that could otherwise go. ask() blocks until Studio
answers, and a write without a yes is refused with `sent: False`: nothing has reached SAP.

What Studio is told (P17, 2026-12-23): the tool, its facts (object, package, transport,
source size), the operation kind (`op`: update, activate, unlock, create, delete,
transport, package, publish, mode, task, other), and the system (`system`: host:port of the
connection's ADT URL) and `client`. Studio decides from these whether the person's earlier
yes covers this call -- one approval per job, or per chat session when the person chose
that -- and otherwise shows its window. This side keeps no state: every write asks,
and whether a window opens is Studio's business. A delete, a transport operation and a
change of system, client or transport are never covered by an earlier yes (Studio's rule,
tested in its bench).

Since 2026-12-25 the engine looks up the object's request before it asks (foreign_task.plan,
reads only): `transport`, `task` and `owner` name where the write goes. A write that opens a
task for the logon user in someone else's request is op `task`, on its own line; the task is
opened after the yes, so a no leaves nothing in SAP. The person may answer that they want
another request (`other_transport`), which is a no with that reason.

adt_delete_object without force deletes nothing and is not asked about (only_checks, 2026-12-25).

Fail closed: a file that is there but unreadable, a Studio that is running but does not
answer, an answer that is not a plain yes -- each refuses. A file whose Studio process
had ended before the question is stale and ignored, so a project once opened in Studio keeps working from
the launcher afterwards. No file: nothing changes (the launcher's own AXET sessions).

An AXET a person runs in a terminal window is not asked in Studio (2026-12-25): the terminal and
Studio share the project's server, so Windows is asked whose call it is (callers.py). Only a
proven terminal goes on without a question; a Studio run and an unclear caller are asked.

A run Studio started is asked wherever it writes and for as long as it lives (2026-12-26, review of
PR 105). Studio leaves a record of each run, <LOCALAPPDATA>/AXET_Studio/runs/<pid>.json {"pid", "born",
"port", "token", "studio"}, and marks its environment (AXET_STUDIO_RUN). A caller with such a process
above it, or with the mark, is Studio's: no approval file in the target project, or a Studio that has
closed meanwhile, is then a no, never "nobody to ask".

There is no "approve" request in this protocol: the server only asks, and the answer is
the person's click in Studio (or Studio's own record of an earlier click). The token in
the file lets a process ask, never decide. Stdlib only; ASCII output.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import socket
import sys
import threading
from pathlib import Path

FILE = "sap-approval.json"
MARK = "AXET_STUDIO_RUN"           # a run's environment; adt_call.py passes it on to the server as a header
ASKS = 1                           # the server's /health says it: Studio replaces one that does not
WAIT_S = 11 * 60          # Studio gives the person 10 minutes; a little more here
_SHOWN_ARGS = ("object_type", "name", "object_name", "class_name", "program", "function_module",
               "function_group", "package", "transport", "corrnr", "description", "mode", "action",
               "source_file", "include", "method", "confirm", "force")


def _project_dirs(start=None) -> list[Path]:
    start = start or os.getenv("ADT_CWD") or os.getcwd()
    p = Path(start).resolve()
    return [p, *list(p.parents)[:2]]


def find_file(project_dir=None) -> Path | None:
    """The approval file of `project_dir` (a skill script's --cwd), else of the engine's own folder."""
    for d in [*(_project_dirs(project_dir) if project_dir else []), *_project_dirs()]:
        f = d / ".axet-code" / FILE
        if f.is_file():
            return f
    return None


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(h, ctypes.byref(code))
            return bool(ok) and code.value == 259    # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _wrote(pid: int, f: Path) -> bool:
    """False only when the process is younger than the file: Windows gave an ended Studio's number
    to another program, and every write was refused until somebody deleted the file (2026-12-26)."""
    try:
        import callers
        born = callers._born(pid)
        return born is None or (born - 116444736000000000) / 1e7 <= f.stat().st_mtime + 5
    except Exception:  # noqa: BLE001 -- not known: it counts as Studio, and the write waits
        return True


def _facts(name: str, bound: dict) -> dict:
    out = {}
    for k in _SHOWN_ARGS:
        v = bound.get(k)
        if v in (None, "", [], {}):
            continue
        if k == "source_file":
            try:
                text = Path(str(v)).read_text(encoding="utf-8", errors="replace")
                out["source_lines"] = text.count("\n") + 1
            except OSError:
                pass
            v = Path(str(v)).name
        out[k] = str(v)[:120]
    return out


# P17: the kind of change, for Studio's rule of which calls an earlier yes covers. Anything not
# named here is "other", which Studio always asks about.
_UPDATE = {"adt_push", "adt_edit_source", "adt_edit_method", "adt_write_class_include",
           "adt_write_text_elements", "adt_write_function_module",
           "adt_write_function_group_include", "adt_set_description"}
_TRANSPORT = {"adt_create_transport", "adt_delete_transport", "adt_remove_from_transport",
              "adt_release_transport", "adt_add_transport_task"}


def op_kind(name: str, bound: dict | None = None) -> str:
    n = name or ""
    if bound and bound.get("add_task") in (True, "true", "True", 1, "1"):
        return "task"
    if n in _UPDATE:
        return "update"
    if n == "adt_activate":
        return "activate"
    if n == "adt_clear_lock":
        return "unlock"
    if n in _TRANSPORT or "transport" in n:
        return "transport"
    if n == "adt_delete_object" or "delete" in n:
        return "delete"
    if n == "adt_create_package":
        return "package"
    if "publish" in n:
        return "publish"
    if n.startswith("adt_create") or n.startswith("adt_generate"):
        return "create"
    if bound and str(bound.get("mode") or "").strip():
        return "mode"
    return "other"


# 2026-12-25: adt_delete_object without force only asks SAP's deletion check (what the read tool
# adt_deletion_check asks) and answers confirmation_required, so one delete asked the person twice.
# The exact text of the two functions that were read for this: a kit whose text differs in any way
# is asked about as before. Changed one of them? Read it again, then put its new sha256 here
# (scripts/test_studio_gate.py says which).
_CHECK_ONLY = {"adt_delete_object": "269a37a781aa3542d57e9ad65071ea0cba863dcc5616d8d6bab5d3042d65c627",
               "_deletion_check": "641820d199af230d086f23d511ebf99bd36a767348cc2e2d19b4632d8c4db6ce"}


def only_checks(name: str, bound: dict | None, fn=None) -> bool:
    """True when this call provably deletes nothing: force is False itself (never a word, a number or
    a missing value: Python takes "false" for a yes) and the kit's code is the code that was read."""
    if name != "adt_delete_object" or not bound or bound.get("force") is not False:
        return False
    try:
        fn = inspect.unwrap(fn or getattr(sys.modules["__main__"], name, None)
                            or getattr(sys.modules["adt_mcp_server"], name))
        code = {name: fn, "_deletion_check": fn.__globals__["_deletion_check"]}
        return all(hashlib.sha256(inspect.getsource(f).encode("utf-8")).hexdigest() == _CHECK_ONLY[n]
                   for n, f in code.items())
    except Exception:  # noqa: BLE001 -- not proven: the person is asked
        return False


def _system(project_dir=None) -> tuple:
    """(host:port, client) of the connection the engine writes through; '' when not known.

    Read through guardrails (the engine's own .conn_adt reading); no password, no session."""
    try:
        import guardrails
        conn = guardrails._conn_in(project_dir) if project_dir else None
        url, client = ((guardrails._conn_value_with_source(k, conn)[0] if project_dir
                        else guardrails._conn_value(k)) or "" for k in ("ADT_SAP_URL", "ADT_SAP_CLIENT"))
        client = client.strip()
        return guardrails._host_port(url) if url else "", client
    except Exception:  # noqa: BLE001 -- unknown is sent as unknown, and Studio asks
        return "", ""


def _refuse(error: str, message: str, name: str) -> dict:
    return {"ok": False, "error": error, "message": message, "tool": name,
            "gate": "approval", "sent": False}


_call = threading.local()
_SERVER = False


def _runs_dir() -> Path:
    return Path(os.getenv("LOCALAPPDATA") or "") / "AXET_Studio" / "runs"


def _run_record(pids) -> dict | None:
    """The record of the Studio run one of these processes is. Its start time settles whose number it is."""
    if not pids:
        return None
    import callers
    for p in pids:
        try:
            r = json.loads((_runs_dir() / f"{p}.json").read_text(encoding="utf-8"))
            born = callers._born(p)
            if born is not None and abs(born - int(r["born"])) <= 10_000_000:      # 1 s, in 100 ns
                return {"port": int(r["port"]), "token": str(r["token"]), "pid": int(r["studio"])}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def _marked() -> bool:
    """The caller carries Studio's mark: in this process, or in the header of the call being answered.
    A server's own environment says nothing about who calls it."""
    return bool(getattr(_call, "marked", False)) if _SERVER else os.getenv(MARK) == "1"


def concerns(project_dir=None) -> bool:
    """Is there anyone to ask, or a Studio run that must not go on unasked?"""
    if find_file(project_dir) is not None or _marked():
        return True
    return _run_record([p for p, _ in _chain()]) is not None


def set_peer(client_port: int, server_port: int, marked: bool = False) -> None:
    """The HTTP server says, per request thread, who is connected."""
    global _SERVER
    _SERVER = True
    _call.peer = (client_port, server_port)
    _call.marked = marked


def _chain() -> list:
    """[(pid, exe)...] from the caller up, as Windows says it; [] when it is not known."""
    try:
        import callers
        peer = getattr(_call, "peer", None)
        pid = callers.client_pid(*peer) if peer else 0 if _SERVER else os.getpid()
        return callers.chain(pid) if pid else []
    except Exception:  # noqa: BLE001 -- not known who calls: it asks
        return []


def _who(chain: list, studio_pid: int) -> str:
    """studio | terminal | unclear"""
    if not chain:
        return "unclear"
    import callers
    return callers.verdict(chain, studio_pid)


_CLOSED = ("This job was started by AXET Studio, which is closed now, so nobody can approve the write. Nothing was "
           "written to SAP. Stop here; the consultant opens Studio and continues the session there.")


def _readable(f: Path) -> tuple | None:
    """(port, token, pid) of an approval file, None when it cannot be read."""
    try:
        cfg = json.loads(f.read_text(encoding="utf-8"))
        return int(cfg["port"]), str(cfg["token"]), int(cfg.get("pid") or 0)
    except Exception:  # noqa: BLE001 -- an unreadable approval file is no yes
        return None


def ask(name: str, bound: dict, project_dir=None, plan: dict | None = None) -> dict | None:
    """None when this write may go (no Studio concerned, or the person said yes), else a refusal.

    project_dir: the project folder of a skill script with its own SAP session (guardrails.write_refusal).
    plan: the request, task and owner this write goes to (foreign_task.plan)."""
    f = find_file(project_dir)
    chain = _chain()
    pids = [p for p, _ in chain]
    run = _run_record(pids)
    studios = run is not None or _marked()       # a run Studio started: asked, or refused
    if f is None and not studios:
        return None
    if only_checks(name, bound) and (f is None or _readable(f)):
        return None          # nothing is deleted: the delete itself (force) asks
    port, token, pid, stale_by = 0, "", 0, None
    if run is not None and _pid_alive(run["pid"]):
        port, token, pid = run["port"], run["token"], run["pid"]
    elif f is not None:
        # also for a run whose Studio has closed: another one may watch the project by now
        cfg = _readable(f)
        if cfg is None:
            return _refuse("approval_unavailable", "AXET Studio's approval file cannot be read; nothing was written to SAP.", name)
        port, token, pid = cfg
        stale_by = f
    if not studios and _who(chain, pid) == "terminal":
        return None          # the terminal's own rules apply, as without Studio
    if not port:
        return _refuse("studio_closed", _CLOSED, name)
    system, client = _system(project_dir)
    facts = _facts(name, bound)
    op = op_kind(name, bound)
    transport, owner = facts.get("transport") or facts.get("corrnr") or "", ""
    if op == "task":
        try:
            import foreign_task
            obj = str(bound.get("name") or bound.get("object_name") or bound.get("class_name") or "").strip().upper()
            p = foreign_task.PENDING.get(obj) or {}
            transport, owner = transport or p.get("request", ""), p.get("owner", "")
        except Exception:  # noqa: BLE001 -- the window then names no owner; it still asks
            pass
    plan = plan or {}
    if plan.get("request"):
        transport, owner = plan["request"], plan.get("owner") or owner
        op = "task" if plan.get("opens_task") else "update" if op == "task" else op
    target = _project_dirs(project_dir)
    project = f.parent.parent if f is not None and f.parent.parent in target else target[0]
    body = json.dumps({"tool": name, "facts": facts, "project": str(project), "op": op,
                       "system": system, "client": client, "transport": transport, "owner": owner,
                       "task": plan.get("task") or "", "planned": "1" if plan.get("request") else "",
                       "source": plan.get("source") or "",     # object: SAP holds the object there; named; pinned
                       "pids": pids},
                      ensure_ascii=True).encode("ascii")
    req = (f"POST /ask HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {token}\r\n"
           f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n").encode("ascii") + body
    reached = False
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            reached = True
            s.settimeout(WAIT_S)
            s.sendall(req)
            chunks = []
            while True:
                b = s.recv(65536)
                if not b:
                    break
                chunks.append(b)
        raw = b"".join(chunks).decode("utf-8", errors="replace")
    except OSError:
        # Only a Studio that had ended BEFORE the question is stale. One that ended with its window
        # open left the question unanswered, and that is a no (2026-12-25: it let the write go).
        if not reached and not (_pid_alive(pid) and (stale_by is None or _wrote(pid, stale_by))):
            if studios:
                return _refuse("studio_closed", _CLOSED, name)
            return None      # Studio has ended: its file is stale, the launcher's rules apply
        return _refuse("approval_unavailable", "AXET Studio did not answer the approval request; nothing was written to SAP.", name)
    head, _, payload = raw.partition("\r\n\r\n")
    try:
        ans = json.loads(payload)
    except ValueError:
        ans = {}
    if head.startswith("HTTP/1.1 200") and ans.get("approved") is True:
        return None
    if ans.get("other_transport") is True:
        return _refuse("other_transport_wanted", "The consultant wants another request for this write. Nothing was written "
                       "to SAP. Show their open requests (adt_list_transports), ask which one, and repeat the call with "
                       "transport=<that number>.", name)
    if ans.get("expired"):
        return _refuse("approval_expired", "Nobody answered the approval window in AXET Studio within 10 minutes. "
                       "Nothing was written to SAP. Ask the consultant before sending the same call again.", name)
    return _refuse("approval_denied", "The consultant did not approve this write in AXET Studio. Nothing was written "
                   "to SAP. Do not retry it or try another way; ask the consultant what they want instead.", name)
