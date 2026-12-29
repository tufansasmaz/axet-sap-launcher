# Transports: ghosts, conflicts, cleanup

Read before diagnosing a ghost transport or a lock conflict and before cleaning up
requests. SKILL.md (Critical Rule 2) keeps the six rules and the guard and stays the
source for the rules; this is the full text with the proof, moved on 2026-11-20. SKILL.md's
rule 0 (2026-12-25: the source writers find the object's own request and open the user's task
there) comes before the rules below.

## Critical Rule 2, transport discipline — the full text (from SKILL.md)

#### 2. Transport discipline — the single source for everything CTS

> **🔴 ROOT CAUSE OF GHOST TRANSPORTS (proven live 2026-06-09).** A "ghost" /
> *"Generated Request for Change Recording"* is created when you **change an object
> whose transport was already RELEASED**. CTS can't record into the released request,
> so it auto-generates a new one for the lone include. Raw ADT cannot reassign a
> released-owned object (lock/PUT `corrNr` is ignored) — the ONLY prevention is
> workflow: **one open transport, never change released-owned objects.**

**The discipline:**

1. **ONE open transport per workstream**, provided/confirmed by the user. Within an
   open transport, multi-object pushes and public-signature changes do **not** ghost
   (proven). **Pin it once per session with `adt_set_transport`** (after the user
   confirms) — every subsequent `adt_push`/`adt_delete_object` defaults to it. The pin
   lives only in MCP process memory: a new session forces re-confirmation. With no
   transport resolvable, the push REFUSES (`error_type=NoTransportResolved`) with the
   eligible-request list — it never auto-creates or guesses. `adt_transport_status`
   shows the pin + its task + recorded objects.
2. **ALWAYS `adt_list_transports` first**, present the **modifiable `[D]`** ones, and
   **ASK which to use** — never pick one yourself. `[R]` = released — NEVER push there.
3. **NEVER auto-create a transport.** `adt_create_transport` runs ONLY after the user
   explicitly approves name/description. *(AI yaratmaz.)*
4. **NEVER reuse a transport from memory or prior context** — it may be released,
   foreign, or on the wrong system. Re-list and re-confirm. (Real bug: transport
   from memory → 403; the correct one was another number.) A number **CTS reports
   live for this object right now** is not memory and is not a guess — see rule 5.
5. **On a 409 / lock conflict → diagnose, do not retry.** Each blind retry spawns a
   fresh ghost. Run **`adt_transport_check`**: it asks SAP which request actually
   holds the object.
   - **Held by one of your own requests** — the ordinary case, and it is not a
     fault. An object can sit in only one modifiable request at a time; if it is
     already in yours, use that one (`transport=<that>`), and nothing needs
     repairing. This is what the pin cannot see: the pin is your intent, the
     binding is SAP's fact, and the fact wins.
   - **Your own TASK under that request is the same request.** SAP always reports the
     K request (CORRNR), so passing the number of your task in it (the shared-request
     case: the lead's request, your task under it) is accepted and the change lands in
     your task. Any OTHER request still stops. On a push, an object already held in
     another request is no longer added to the one you named as well — it would sit in
     both and travel in halves; the answer says `transport_diverged` and where it went.
   - **Held by someone else** — the request stays theirs. The source writers open a task
     for the user under it and write there (SE09 "Add User"; SAP decides whether they
     may). Any other tool stops, and the user talks to the owner.
   - **A stale ENQUEUE lock** (a different thing) — `adt_clear_lock`, own locks
     only; foreign ones are SM12. A CTS binding is **not** cleared by SM12; moving
     an object between requests is SE03 → Unlock Objects, and it is the expensive
     path, not the first one.
   Then ONE deliberate call with the transport the check named.
6. **Do NOT change released-owned objects.** If the change must go to a new transport,
   the reassignment is the user's move in SE09 (or via the ZIP bridge / SAP-side
   abapGit, whose internal CTS APIs handle it).

> **🟢 AUTOMATIC GUARD — `GhostTransportPrevented`.** `adt_push` refuses to upload when
> the lock returns **no CORRNR** (SAP did not attribute the object to the requested
> transport — the released-owned case). It releases the lock and returns before the
> source PUT, so no ghost is created at all. The R3TR pre-registration can't save an
> *existing* object: the ADT add-to-transport POST returns 200 but writes **no E071
> row** (verified live). To proceed: assign the object in **SE09 → Include Objects**
> and retry, deliver via the ZIP bridge, or — only on systems that never echo CORRNR —
> set `ABAP_ALLOW_NO_CORRNR=true`.

**Pre-write check:** `adt_transport_check` (read-only, Eclipse's pre-lock check) tells
you whether the object needs recording and which OPEN requests already hold it — run it
before a push when ownership is unclear.

**S-type child tasks are NORMAL:** a successful push makes SAP create S-type tasks
under your K-type workbench request; they release together. The lock always returns the
K-type CORRNR, so subsequent pushes work. If a push fails with "object already in
XXXK9015xx", check `SELECT STRKORR FROM E070 WHERE TRKORR = 'XXXK9015xx'` — STRKORR =
your K-type → safe child; empty/different → foreign transport, stop and ask.

**`IS_LINK_UP='X'` in a lock response = FOREIGN transport** (from
`CL_ADT_CTS_MANAGEMENT`): the object sits in a transport where the current user has no
task — another developer's. The engine raises `SAPLockError` automatically.

**Scatter & cleanup:** `adt_check_scatter` (read-only) shows whether a class's includes
are spread across modifiable requests — run it before pushing a fragmented class.
`adt_remove_from_transport` removes an object's entry from the request or task you name (the
inverse of pre-registration; `object_type` may be SAP's own code, `CLSD`, `METH`) and reads
the request again before it says `removed`; moving **LIMU** entries between requests is
still SE09-only. `adt_delete_transport` deletes a modifiable transport you OWN, double-
confirmed, and only when it is **empty** — SAP refuses while objects remain (HTTP 400
*"bloke edilen nesneler"*). Cleanup order: move/remove the objects first, then delete
the empty ghost.

**A task under someone else's request:** `adt_add_transport_task(transport, user="")` opens a
task under an existing modifiable request, the same as SE09 / Eclipse "Add User" (POST
`/cts/transportrequests/<request>/tasks`, `useraction="newtask"`). Empty `user` = you. If you
already have a modifiable task there it is returned, not duplicated. The new task is read back
from E070. Whether a non-owner may add a task is SAP's call (S_TRANSPRT); on a refusal, show
SAP's text and ask the request owner, never route around it.

**A new object in someone else's request** (2026-12-26): every creating tool (`write_gate.CREATE_TOOLS`
and `adt_create_package`) looks at the request it was given before the person is asked. When it is
another user's and the logon user has no modifiable task in it, the approval window says so, and the
task is opened after the yes and read back from E070 before the object is sent. A request only the
call names needs `add_task=True` (else `needs_task`, nothing sent); the pinned one does not. A no
leaves nothing in SAP. If the create itself fails afterwards the task stays, and the answer says so
(`task_added`). Before this, SAP refused the first new object with HTTP 409 and the agent had
no way on. **Not yet run against a live system**: the calls are the ones of `adt_add_transport_task`.

## A ghost from a create with no transport (2026-12-02)

The root cause above is a change to a released-owned object. There is a second way to get the
same request: **create an object in a package that records changes and pass no transport.** SAP does
not refuse; it opens a request and a task of its own ("Generated Request for Change Recording") and
records the object there. If the create then fails half way (an HTTP 500 after the registry entry
exists), the object is in that request while the tool believes it was never made, and the next
`adt_push` meets it as a ghost redirect. Reported from a customer DEV by a consultant's agent
session; **not reproduced by the kit**, which is why the check below keys on the cause (no
transport, a package that records changes) and not on the symptom.

What the engine does since then (`write_gate.create_transport_decision`, called from the tool
wrapper after the read-only gate): a creating tool called with no `transport`
1. in a package that takes no request (`$TMP`, a package starting with `$`, or no change
   recording: `TDEVC-KORRFLAG` blank): untouched;
2. in a package that records changes, with a **pinned** session transport: the pin is passed as `transport`;
3. in a package that records changes, with **no pin**: refused, `error_type=NoTransportResolved`,
   `gate=transport`, `sent=false`, with the fix (`adt_list_transports`, `adt_set_transport`);
4. in a package SAP does not have: left to the tool, whose own error is the useful one;
5. when the package could not be asked about (no logon, free SQL closed): left to the tool, and the
   answer, success or failure, carries `transport_check` -- no request was chosen (the pin neither);
   check where the object landed.

Which tools: `write_gate.CREATE_TOOLS` (`adt_generate_adobe` only in mode `WRITE`). Not covered:
`adt_create_transport` (it makes the request) and `adt_create_package` (it always asks for one).
`scripts/test_adt_engine.py` fails when a creating tool is missing from the table.

The transport layer does not decide it: a package without a layer but with change recording still
records new objects, into a local request (measured on a sandbox with `cts/transportchecks`:
`recording_required` true for such packages, false for `$TMP` and for a package with no recording).
The software component does not decide it either: a package that records changes takes a request
even when its component is `LOCAL`.

### Writes into an existing object

`SAPClient.resolve_write_transport` is asked before anything is sent by `adt_write_function_module`,
`adt_message_class action=write`, the rewrite of an existing data element or table type,
`adt_generate_screen`'s writing modes and `adt_generate_adobe`'s modes other than `WRITE`/`INSTALL`:
local objects (the rule above) take none; else the passed `transport` > the request that already
holds the object or its function group (ghost-checked, as for push; another type's object of the same
name does not count) > the session pin > refused (`NoTransportResolved`, `sent=false`).
The hand-built locks (FM source, message class, data element, table type) send `corrNr` and stop
before the PUT only when SAP names another request. A lock that names none goes on, and SAP records
the PUT in the given request: measured on SAP_BASIS 816 (2026-12-04) for a message class and a data
element whose requests were all released, with no request of SAP's own. Not measured: a table type or
a module source under such a lock, and a package with a transport layer. `ABAP_ALLOW_NO_CORRNR`
plays no part in these four writers.

Push, delete and class-include writes use the same rule (`sap_client._is_local_object`): TADIR gives
the object's package for its own type (a name is unique per type only), and only a package that takes
no request lets them lock without a transport. An answer the lookup cannot read counts as recording.

If a ghost like this already exists: `adt_transport_check` and E071 (`SELECT trkorr, obj_name FROM e071
WHERE trkorr IN (<request>, <task>)`) show what it holds; the object is moved or removed with
`adt_remove_from_transport` and the empty request deleted with `adt_delete_transport`, only your own,
only after the user confirms.
