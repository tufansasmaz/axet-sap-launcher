# When a connection or a write fails

Read before concluding "SAP/Basis blocks this". SKILL.md keeps the four traps as one
line each; this is their full text, moved on 2026-11-20, unchanged.

## When a connection/write FAILS — the full text (from SKILL.md)

### When a connection/write FAILS — interpret it correctly

**How a failure reaches you depends on the transport, and both shapes are correct.**
A tool that fails raises, so on **stdio MCP** the response is marked `isError` and the
text is the full JSON payload. On the **local HTTP transport** (a client that does not
speak MCP) the same failure arrives as HTTP 200 with that payload as the JSON body,
`ok: false` and all — there is no error channel a non-MCP client reads, so the body is
the channel. Either way you get the same fields: `error`, `message`, usually a `hint`,
and `error_source: "log"` when the cause was recovered from the tool's own output.

Before 2026-08-19 a failing tool could answer `ok: true`: in one measured run **26 of
64 calls reported success while failing**. If you are reading an older transcript, do
not trust its successes.

Four traps cost real debugging time and one nearly locked a SAP account. Read this
BEFORE concluding "SAP/Basis blocks this" — usually the cause is tooling state, not SAP.

- **`adt_*` tools missing / "MCP not loaded"** → the server failed to start (wrong
  interpreter — see "Running the MCP server" above for the `ABAP_PYTHON` fix). **Do NOT
  drive SAP from a script of your own and then draw conclusions about SAP** — a fresh
  process per call loses the stateful session and produces false
  `NO_LOCK_SUPPORT`/403 that look like a system lockdown.

- **`401` / "Authentication failed" that won't go away** → the MCP caches ONE client for
  its whole lifetime; after editing `.conn_adt` the running server still holds the OLD
  credentials. FIX: restart the server (see "Restarting the server" above — from the
  launcher on aXet.code), then `ping`. **Do NOT retry logon to "see if it works"** — each
  failure counts toward SAP's `login/fails_to_user_lock` (often 5) and the circuit
  breaker latches after the first one anyway. Once the user says `.conn_adt` is
  corrected, `adt_logon` makes ONE recovery attempt and clears the latch on success;
  outside a session the user can run `run_check_logon.py --cwd <project>` themselves.
  Never test a password with a request of your own (curl or otherwise): it is one more
  failed logon against the same counter, and it puts the password on a command line.

- **`NO_LOCK_SUPPORT` / silent PUT / `403` on activate** → `NO_LOCK_SUPPORT` is a
  **catch-all**, not a system verdict: returned for a 404 lock endpoint, a stale
  same-user lock, and any other lock failure. CONFIRM with an MCP **`adt_push`** (atomic
  lock→PUT→activate in one stateful session, on a user-confirmed transport) before
  recommending SE24/SE80 or sapgui-scriptter. Only if the MCP push *also* fails is a
  system-policy conclusion justified.

- **`[500] ExceptionResourceSaveFailure` / "locked in request" on source-save — a
  `LIMU CPUB`/`CPRI`/`METH` E071K lock** (common on OLDER systems). Tell-tale: read,
  create, lock (real handle **and** a CORRNR) and delete all WORK — only the source PUT
  is refused, and the message names a **LIMU** sub-object. This is NOT a Basis lockdown:
  on older CTS, locking *with* `corrNr` (and/or the R3TR pre-registration) pre-locks the
  class includes in the request, which then blocks the PUT (proven live 2026-06-18).
  **Automatic fix (v1.4.11+):** `adt_push` catches this and retries the old-system path —
  re-lock **without** `corrNr`, then PUT with `corrNr` as a query parameter. If the
  fallback still fails (a genuinely stuck E071K from a prior interrupted edit):
  1. **SE03 → Transport Organizer Tools → "Unlock Objects (Expert Tool)"** → unlock;
     verify with `adt_transport_check`.
  2. Ensure the object is recorded as **`R3TR CLAS`** (whole class, not LIMU) — for an
     existing object that means **SE09 → Include Objects**. Then retry `adt_push`.

**Three identical failures on the same object: stop.** Report the error text and what was
tried. A fourth attempt with the same input changes nothing and can leave a lock or a
transport entry behind.
An error message you do not recognise: [`references/KNOWN_ERRORS.md`](KNOWN_ERRORS.md)
reads common ADT symptoms (412, 423, EU 510, "activated but not", false "not found").
