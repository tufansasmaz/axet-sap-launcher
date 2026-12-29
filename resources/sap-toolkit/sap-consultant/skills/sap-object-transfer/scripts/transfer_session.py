"""Where the project's running SAP session answers: its port and token.

Stages 3 and 4 used to know only port 8786 and $ABAP_HTTP_TOKEN. In aXet the session is
started by `adt_call.py` or the launcher, on 8787 or the next free port with a random token,
and both are recorded in `.axet-code/adt-http.json`; the agent may not read that file, so it
could not pass them on and both stages stopped at "no token" (2026-12-22).

What the person passes still wins: a --token, or ABAP_HTTP_TOKEN, is used as given.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

STATE = Path(".axet-code") / "adt-http.json"
MANUAL_PORT = 8786
START_HINT = ("Run `adt_call.py --ensure-server` (the sap-adt skill) in the project folder: it "
              "starts the project's session, or finds the running one. Then run this again.")


def _read_state(start: Path) -> dict | None:
    """The nearest state file from `start` upwards that names a port and a token. Not past a folder
    with a SAP system of its own: the session of a folder above it is another system's."""
    for folder in (start, *start.parents):
        try:
            state = json.loads((folder / STATE).read_text(encoding="utf-8-sig"))
            return {**state, "port": int(state["port"]), "token": str(state["token"])}
        except (OSError, ValueError, KeyError, TypeError):
            if any((folder / name).is_file() for name in (".conn_adt", ".ntt-profile.yaml")):
                return None
    return None


def session_address(plan_path: Path, port: int | None, token: str | None,
                    *, writes: bool) -> tuple[int, str]:
    """(port, token) of the session to use. The plan's own project is asked, never the
    current folder: a plan must not reach another project's system. SystemExit with the
    next step when there is none, or when it is read-only and `writes` is needed."""
    given = token or os.environ.get("ABAP_HTTP_TOKEN", "")
    if given:
        return port or MANUAL_PORT, given
    state = _read_state(plan_path.resolve().parent)
    if state is None:
        raise SystemExit("[FAIL] no SAP session is recorded for this project. " + START_HINT)
    if port and port != state["port"]:
        raise SystemExit("[FAIL] --port %d is not this project's recorded session (port %d). Pass "
                         "--token with it, or leave --port out." % (port, state["port"]))
    if writes and state.get("kind") == "read":
        raise SystemExit("[FAIL] this project has the read-only SAP session, which cannot deploy. "
                         "The deploy is the developer role's, in the project's DEV folder.")
    return state["port"], state["token"]
