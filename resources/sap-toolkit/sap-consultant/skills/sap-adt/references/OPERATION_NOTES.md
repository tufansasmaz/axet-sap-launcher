# Operation notes

Read when a guardrail verdict, a lock that will not clear or the naming check needs
explaining, and before reporting a defect. SKILL.md keeps the rules; this is the full
text, moved on 2026-11-20, unchanged.

## End of the tool palette: the function-module path, version check, no CLI fallback (from SKILL.md)

Omitting the group used to build `/sap/bc/adt/functions/modules/{name}`, a path that
exists on no system: a 404 that reads as "the module is missing". It is no longer
buildable — the call raises and names the argument.

**Version check:** `ping` returns `version`, `install_path`, `newest_installed` and
flags `stale_process` — if stale, restart the server; never hand-glob the plugin cache.

**No CLI fallback.** The old per-operation scripts (`push_object.py`,
`download_object.py`, `list_transports.py`, `run_sql_query.py`, `create_*.py`, …) were
removed from the kit on 2026-11-19. The `adt_*` tools — over MCP, or through
`adt_call.py` where the installer's block at the top of this file says so — are the
only path to SAP. If an old doc names a script, the tool of the same stem replaces it
(`download_object.py` → `adt_get_source`, `run_sql_query.py` → `adt_sql`, …; table in
[references/SCRIPTS_REFERENCE.md](SCRIPTS_REFERENCE.md)). When the server is
down, fix the server (see "When a connection/write FAILS"); do not write a script that
talks to SAP in its place.

Run directly when needed (not tools): `run_check_logon.py`, `sap_doctor.py`,
`login_saml_sso.py`, `setup_credentials.py`, `sapgui_landscape.py`.

## Operation notes and reporting bugs — the full text (from SKILL.md)

### Operation notes

**Guardrails (code-enforced, not just guidance).** `guardrails.py` runs BEFORE any
HTTP request; violations return `[BLOCKED]` (`error_type=GuardrailViolation`) without
touching SAP:
- **Customer namespace only** — create/push/delete refused for non-`Z`/`Y` objects
  (`/NSP/`-wrapped customer namespaces allowed).
- **`ADT_READONLY=true`** makes a QA/PRD `.conn_adt` safe: all mutations refused at
  call time. When the system must be unwriteable *by construction*, use the
  `sap-adt-readonly` entrypoint instead (write tools never registered).
- **One central write gate (2026-11-20).** Which tool writes is decided in ONE place,
  `scripts/write_gate.py`: every registered tool is READ, LOCAL (only this process's
  state: `adt_set_transport`), WRITE, or MODE (read or write by argument --
  `adt_generate_screen` mode, `adt_generate_adobe` mode, `adt_message_class` action,
  `adt_leftover_sessions` close; an unknown mode counts as a write). The tool wrapper
  every `@mcp.tool` passes through asks it before the tool body runs, so the stdio
  MCP path and the HTTP server behind `adt_call.py` are gated alike, and a WRITE call
  on a read-only connection is refused with nothing sent:
  `{ok:false, error:"guardrail_violation", code:"GR_READONLY"|"GR_TIER", gate:"central",
  sent:false, tool}`. Before this, 16 of 34 write tools (adt_create_domain,
  adt_activate, adt_clear_lock, adt_message_class, ...) had no check of their own. The
  per-tool checks stay. A new tool without a class counts as a write and fails
  `scripts/test_adt_engine.py`; the read-only surface may not expose a WRITE or MODE
  tool (same test).
- **Tier: what decides it.** `ADT_SAP_TIER` in `.conn_adt` always wins, the last filled
  line if there are several. One in the environment wins too, except that DEV there never
  opens a workspace marked QA or production. Without it, the workspace risk the installer wrote next to `.conn_adt`
  (`.ntt-profile.yaml`, `workspace:` / `risk:`) decides: customer-qa -> QA,
  customer-production -> PRD, customer-dev / internal-dev / sandbox -> DEV, a risk the
  engine does not know -> QA. Neither present -> DEV. The GR_TIER refusal names the
  source (`decided by .ntt-profile.yaml workspace risk: customer-qa`), and its context
  carries `tier` and `tier_source`.
- **Naming standard (WARNS, does not block).** Every CREATE checks the name
  against `ts-generator/references/NAMING_STANDARD.md` (`naming.py`) and the
  verdict rides back in the result as `naming`:
  `{conforms, expected, rule}`. `conforms` is three-valued and the three are
  different answers: `true` checked and fine, `false` in breach, `null` not
  checked (no rule for the type, or a name that is not freely chosen -- the
  `ZND_` tooling family, or the `ZZ`/`ZZ1_` objects whose names come from
  SAP's own). It catches what a linter cannot: a behaviour definition must carry
  the SAME name as its root view and a metadata extension the same name as the
  view it extends (v2.0; the older `_I_` and `_MX_` forms are still in the
  field). A wrong name is a convention breach, not damage, so the object IS
  created -- set **`ADT_NAMING=block`** in `.conn_adt` to refuse instead.
  Create paths only: a push would re-warn forever about a name settled long ago.
- **Auth-failure circuit breaker:** after the FIRST authentication failure every SAP
  call latches off (`error_type=AuthLockdown`) instead of retrying logon — this
  structurally prevents burning SAP's `login/fails_to_user_lock` attempts.
  `ping`/`adt_doctor` stay usable; fix `.conn_adt`, then `adt_logon` (one recovery
  attempt, clears the latch on success) or restart the MCP.
- **Actionable `hint` on errors:** structured errors carry the concrete recovery
  recipe (SE09 Include-Objects, SM12, SE03, re-read-then-push, …) for
  `GhostTransportPrevented`, `NoTransportResolved`, `SourceDriftDetected`, lock and
  already-exists cases.
- **Work in the project's transported `Z`/`Y` package.** Objects in a package that takes
  no request (`$TMP`, any `$...`, no change recording) are created, written and deleted
  without a transport (`$TMP` since 2026-09-03), but use `$TMP` only for a
  throwaway test or when the user asks for it. (The generator skills'
  bootstrap FMs are the deliberate exception and live in their own SKILL.md. Installing
  one once per dev system is NOT a breach of "every object in package X": those words
  cover what you build. Install, continue, and name the FM in the final report.)

**Activation.** `adt_push` auto-activates. Same-user stale locks are auto-cleared;
foreign locks are SM12. DDIC objects: no lock needed — create → activate immediately.
**A lock under your OWN user that will not clear.** `adt_clear_lock` (and the retry the
engine runs on a 403) locks and unlocks *its own* reference and reports success; it cannot
release a second, live session of the same user — usually a SAP GUI window in SE38/SE80/SE24/
SE11 in *change* mode, not display, or the ADT session of an engine process that was killed
(closed terminal, restarted launcher). The engine closes the second kind itself when it
starts; if "currently editing" still appears, run `adt_leftover_sessions` once. The 403
comes back unchanged for a GUI window. Close that window first.
Only then SM12, and filter by **USER**, never by object name: the enqueue argument rarely
matches a text search on the name (program text elements share the program's own enqueue).
Without SAP GUI, `sap-lock-release` is that SM12 step for your OWN locks (lists them, deletes
only what the user picks, never a pending update, re-reads after).
**Runtime buffer:** ADT activation may not flush a running app server's class buffer —
if activated changes don't take effect, re-activate via Eclipse/SE24 or run
`/$ABAP_BUFFER_RESET` (SM04), per app server on load-balanced systems.

**Push failed?** Do not blind-retry — each retry acquires a new lock and can spawn a new
auto-generated S-task (Critical Rule 2 item 5). What you do next depends on the error:

- **A content error in an object you created in THIS session** (syntax error, a line over
  255 characters, a type/name mistake, an activation message naming your own code): fix
  the source and push again, at most **twice**, and only if `lock_released` was true and
  `ghost_prevented` was false. Run `adt_syntax_check` between attempts. This is the
  normal edit loop, not a retry. Never leave an object INACTIVE and call the job done:
  after the last attempt either it is active or the report says exactly which message
  blocks it.
- **Anything else** — lock, transport, ghost, auth, drift, an object you did not create,
  or the third failure: STOP and report; do not retry without explicit confirmation.

**Build what you can, then name the gap.** If one part of a task has no tool, still create
and activate every part that does (tables, CDS, classes, service definition, …) and end
with a list of exactly what is missing and why. Refusing the whole task because one piece
is unsupported turns a 90 % result into a 0 % one; the 2026-11-11 comparison measured
this (RAP service refused up front, nothing created).

**Deletion.** Classes/interfaces/programs need the lock cycle — `adt_delete_object`
handles it. DDIC objects delete without a lock. Tables: use SE11.

**Error types.**

| Exception | Meaning / move |
|-----------|----------|
| `SAPConnectionError` | URL/VPN/timeouts — check `.conn_adt`, `adt_doctor` |
| `session_lost` | SAP no longer has the session (HTTP 400 "Session not found"). A read was already repeated; after a write, read the object again and repeat the change. When the message names https, the address in `ADT_SAP_URL` must be the https one |
| `SAPAuthenticationError` | Bad credentials → the AuthLockdown latch is now on; fix `.conn_adt`, restart or `adt_logon` |
| `SAPLockError` | Transport conflict or user lock — Critical Rule 2 items 4–5; NEVER take the transport number from the error message |
| `SAPTransportError` | `adt_list_transports` + ask |
| `SAPActivationError` | Run `adt_syntax_check` first |

Retry mechanics (media types, CSRF refresh, transport-parameter variants) are handled
inside the library — details in [references/WORKFLOWS.md](WORKFLOWS.md).

### Reporting bugs

```bash
gh issue create --repo global-innovation-lab/ntt-sap-agent-kit \
  --title "[Bug][sap-adt] <short description>" --label bug \
  --body "Steps, expected/actual, plugin version (from ping), OS, SAP system type"
```

Check first: `gh issue list --repo global-innovation-lab/ntt-sap-agent-kit --label bug --search "<keyword>"`

---

## Critical Rule 4, ASCII-only in print() (from SKILL.md)

#### 4. ASCII-only in Python `print()` — and NOWHERE else

Windows consoles (`cp1252`/`cp857`) cannot display Unicode: all `print()` output is
ASCII-only (`[OK]`, `[FAIL]`, `[WARNING]`; `to`/`from` instead of arrows).

> **This does not extend to what you write INTO SAP.** Descriptions, text elements,
> titlebars, message texts and ABAP comments go in the **login language with its own
> characters** (`İ ı ş ğ ü ö ç`) — `İhtiyaç Karşılama Takip Raporu`, never
> `Ihtiyac Karsilama Takip Raporu`. Object *names* stay ASCII; that is SAP's
> constraint. **Console = ASCII · payload = the user's language.**
> Full rules: [references/WINDOWS_ENCODING.md](WINDOWS_ENCODING.md)

## Routing: Adobe Forms (from SKILL.md)

- **Adobe Forms / Adobe Interfaces (`SFPF`/`SFPI`)**: absent from ADT's supported-type
  list — read, write and create all fail. Not "impossible", just "not through ADT". Use
  the **`adobe-gen`** skill / `adt_generate_adobe` (same generator-FM pattern, wrapping
  SAP's own `SAFPAPI`; verified end to end on S/4HANA 2023). It also moves layouts (XDP)
  in and out, adds interface parameters and syncs the context tree — designing the
  layout stays human work in LiveCycle. **Never believe a bare success message on these
  objects:** ADT cannot display them, so there is no second opinion — verify with
  `--mode STATUS` after any write. Triggers: Adobe Form, PDF form, print/output form,
  çıktı formu, fatura çıktısı.
