# The server on Claude Code

Read before restarting the server on Claude Code, and when the plugin shows 0 `adt_*`
tools. On aXet.code the launcher owns the server and none of this applies. Moved out of
SKILL.md on 2026-11-20, text unchanged.

## Architecture, running and restarting the MCP server (from SKILL.md)

### Architecture

```
adt_mcp_server.py  @mcp.tool   (ONE long-lived process; persistent SAPClient)
        |
sap_client.py   (high-level ops + guardrails)
        |
sap_adt_lib.py  (lock / PUT / activate / CSRF / cookies)
        |
SAP ADT REST API  (/sap/bc/adt/*)  ->  SAP system
```

The server keeps ONE `SAPClient` alive for the whole session — HTTP session,
`sap-contextid` cookie, CSRF token and lock handles persist across calls — and returns
typed `{ok, ...}` results. A class push is **atomic** within one tool call
(lock → PUT → activate → unlock), so session/lock state never drifts between calls.
All tools honor the same guardrails (`guardrails.py`: Z/Y namespace, `ADT_READONLY`).

Everything about transports — ghost transports, their root cause, the automatic guard,
recovery — lives in **Critical Rule 2** below. That section is the single source; do not
look for transport rules anywhere else in this document.

#### Running the MCP server

Registered via `plugins/sap-consultant/.mcp.json`; Claude Code starts it automatically when the
plugin is enabled and the tools appear as `adt_*`. It needs `mcp` installed
(`pip install -r requirements.txt`) and resolves `.conn_adt` from `ADT_CWD` (set to the
project dir). **Interpreter:** the command is `${ABAP_PYTHON:-python3}`, expanded against
Claude Code's own process env.

> **0 `adt_*` tools after enabling the plugin?** The server launched under the wrong
> interpreter (usually the Windows-Store `python3` stub, which lacks `mcp`). Confirm by
> **calling `ping`** — don't trust an empty tool list. **Canonical fix:** add an `env`
> block to your **user-scope** `~/.claude/settings.json` (applies to every
> session/project/launch method, unlike `setx` or a project settings file):
> `{ "env": { "ABAP_PYTHON": "C:\\…\\.venv\\Scripts\\python.exe" } }` — an absolute path
> to a Python that has `mcp`. Full restart, re-probe with `ping`. Self-diagnose
> checklist: `docs/SAP_ADT_MCP_SERVER.md` (repository only; not on a consultant machine).

> **Restarting the server** (new code after an update, or an edited `.conn_adt` — the
> server holds ONE client, with the credentials it started with, for its whole life).
> How depends on the host:
>
> - **aXet.code:** `adt_call.py --restart`, after the consultant agrees, or the launcher's
>   "Restart SAP server"; the open session carries on. Never start or stop
>   `adt_mcp_server.py` any other way.
> - **Claude Code:** `/reload-plugins` does NOT reliably restart the running process —
>   it can re-bind to the old one. Clear `__pycache__` under `skills/sap-adt/scripts/`,
>   kill the `adt_mcp_server.py` process(es) (often TWO), then `/reload-plugins` or fully
>   restart Claude Code. The plugin runs from the installed cache
>   (`~/.claude/plugins/cache/...`), not the repo working copy; background in
>   `docs/abaper/ARCHITECTURE.md` §6 (repository only).
>
> Either way **verify with `ping`** — it returns `version` + `install_path` and flags
> `stale_process` / `update_hint` itself.

---

## Read-only entrypoint (from SKILL.md)

#### Read-only entrypoint — the `sap-adt-readonly` skill

For a system that must be unwriteable: a second entrypoint onto **this same engine**
that never registers the write tools (**28 tools instead of 70**; `ADT_READONLY` alone
is only a call-time belt). `adt_unit_test`, `adt_sql`, `adt_dumps`, `adt_spool_read` and `adt_runtime_errors` are additionally
gated behind individual opt-in variables. Surface table, rationale and fail-closed
matrix: [`../sap-adt-readonly/SKILL.md`](../../sap-adt-readonly/SKILL.md).

> **If you add a tool to `adt_mcp_server.py`, classify it in the read-only allowlist
> too** — that server refuses to start on a tool it has never seen, by design, so an
> unclassified addition breaks it loudly rather than silently exposing a write.
