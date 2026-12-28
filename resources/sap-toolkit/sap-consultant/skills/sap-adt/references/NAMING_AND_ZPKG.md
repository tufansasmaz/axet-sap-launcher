# Naming and the `<ZPKG>` placeholder

Read when a name or a package number is disputed. SKILL.md keeps the rules and the three
questions; this is the full text, moved on 2026-11-20, unchanged.

## Naming conventions and resolving <ZPKG> — the full text (from SKILL.md)

### Naming conventions — the corporate standard is the ONLY source

Object names are NOT invented here. **Every Z/Y name comes from the NTT DATA/TR
naming standard** — the same document `ts-generator` uses, so the names in a TS and
the objects you create from it always match:

- **Where to find it:** `${CLAUDE_PLUGIN_ROOT}/skills/ts-generator/references/NAMING_STANDARD.md`
  (an installed copy: `PLUGIN_ROOT` in the block at the top of the `sap-adt` SKILL.md).
- **Parameters come from the project brief** (`CLAUDE.md`): `<Prefix1>` (Z/Y) and
  `<PkgNo>`; the module code comes from the work item. On conflict the brief wins.
- **Working from a TS?** Use the names in its 2.1 Object List verbatim — they were
  already generated from the standard. Never "improve" them.

#### Before writing anything from a TS: resolve `<ZPKG>` (three questions)

A TS never carries a concrete package name. It writes `<ZPKG>_P_REQ_SOURCE`,
because the package is the next free number in the development system at the
moment work starts — not something knowable when the document was written
(NAMING_STANDARD §1.2). Angle brackets cannot occur in an ABAP name, so a
placeholder that reached the system by accident fails activation rather than
creating a wrongly-named object.

**Resolve it once, at the start, in this order. Do not begin creating objects
until all three are settled:**

| # | Question | How to answer it well |
|---|---|---|
| 1 | **Which module?** | Usually already in the TS / the WRICEF id (`MM019` → `MM`). State what you read and ask only for confirmation. |
| 2 | **Which package?** | **Do not just ask — look.** Read the existing packages for that module (`adt_sql`: `SELECT DEVCLASS FROM TDEVC WHERE DEVCLASS LIKE 'Z<MOD>%'`), then propose the next free number: *"ZMM000-012 var, sıradaki ZMM013 — bunu kullanayım mı?"* The user confirms or names another. Never invent a number without looking, and never reuse the WRICEF number as the package number — they are unrelated and matching once is a coincidence. |
| 3 | **Which transport request?** | List the user's modifiable requests (`adt_list_transports`) and let them choose. **Never fabricate one** (Critical Rule 2). If the package is new it must be created first, and package creation itself needs a request. |

Then substitute `<ZPKG>` **everywhere** — package, program, includes, classes,
structures — and repeat the resolved value back in one line before the first
write, so a wrong answer is caught before objects exist rather than after.

If the TS still contains a concrete package name instead of the placeholder, treat
it as suspect: it was either written before this rule or hand-edited. Check the
number is actually free before using it.

- **Two languages, one rule each** (§1.1 and §3.3): the technical **name** is always
  **English** UPPER_SNAKE, derived from what the object does — never a Turkish or
  transliterated stem, never the WRICEF id or the object type. The **description**
  and every user-visible text (DDIC labels, text elements, selection texts, message
  texts) go in the **login language** of the connection — `ADT_SAP_LANGUAGE`, shown
  by `setup_credentials.py --show`; if it is not set and the brief does not say, ask. A Turkish
  description is written with its real letters (`Seçim ekranı`), never ASCII-folded.
- **If the standard is unreachable** (file missing, ts-generator not installed): do NOT
  fall back to improvised conventions — ask the user, or mark the name
  `[teyit gerekli]` and say which formula you could not verify.

Mechanical rules that still apply regardless of formula:
- One type prefix per object — `ZSD001_T_D_TEST` is wrong for a domain
  (`_T_` is ONLY for tables); use the domain formula.
- Respect per-type MaxLen (tables 16, message class 20, …) — the standard lists
  them; ADT rejects overlong names late and ugly.
- Legacy `ZAI_*` example names in older references illustrate API mechanics only —
  they are NOT naming guidance.
