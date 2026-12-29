# QA and production systems: read-only, always

Read before any work on a system that is, or may be, QA or production. SKILL.md keeps the
rules; this is the full text with the reasoning.

The kit writes on DEV only. Every write tool passes one gate (`scripts/write_gate.py`), and
the gate refuses when the workspace's tier is QA or PRD. A yes in chat does not open it, and
there is no switch for "just this once". Until 2026-12-22 this page said the opposite (no
lock, write on a yes); the gate had already been refusing since 2026-11-20.

The tier comes from `ADT_SAP_TIER`, else from the risk chosen at setup. **A workspace that
states neither counts as DEV**, so the gate cannot protect a production system nobody
declared as one. That is why the first step is yours:

## Establish which system you are on, before the first write

| what you have | what to do |
|---|---|
| a `CLAUDE.md` brief with a landscape | compare the connected SID/URL from `adt_logon` against it (see "Project brief first" above) |
| no brief, or an empty landscape | ask ONE question and believe the answer: *"Bağlandığın sistem üretim mi (PRD), yoksa geliştirme/test mi?"* |
| no answer | treat it as production |

**Do not infer production from the SID or the hostname.** `PRD`, `PS4`, `P01` are
conventions, not guarantees — naming has been wrong on real customer landscapes, and
guessing "this looks like dev" is exactly the guess that writes to the wrong system.

## What read-only conduct means

- Use the palette in "Analyst workflow" below. It is the same job: read the code, read
  the data, find the cause, and **say what the fix is** — being read-only costs the
  answer nothing.
- Deliver the fix as a proposal — the object, the change, the reasoning — and route it
  through DEV and the transport path like any other change. That is not you being
  unhelpful: an unrecorded change on PRD is what the customer's audit finds later.
- If the user asks for a write there, say that the kit writes only on DEV and offer that
  route. Do not change `ADT_SAP_TIER`, the workspace's risk or a read-only pin to get past
  the refusal, and do not write through another tool (SE16N, an RFC, SAP GUI scripting).
- If the system turns out to be QA or production while the workspace says DEV, stop writing
  and say so: the tier is wrong, and the person who set the workspace up has to correct it.

## When SAP itself refuses

`system not modifiable`, `client is locked`, or a request type the system won't create is
**the customer's policy — not a bug, not a tooling fault**. Report it in one line and
route the change to DEV. Do not hunt for a bypass, do not retry, do not try a different
transport type to see whether that one slips through. This is the one refusal that is
*not* covered by "When a connection/write FAILS" above: those four traps are tooling
state that merely looks like a lockdown, this is a real one — and the tell is that reads
keep working perfectly throughout.
