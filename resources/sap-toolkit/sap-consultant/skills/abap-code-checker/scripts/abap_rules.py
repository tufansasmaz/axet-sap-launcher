#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The kit's ABAP coding rules, checked by code on a source file saved to disk.

    py abap_rules.py <file> [<file> ...] [--object ZNAME] [--namespace /ABC/]
    py abap_rules.py --rules            # the rule list, one line each
    py abap_rules.py --stats <project>/.axet-code/code-rules.jsonl
                                        # what the write gate did: refusals per rule, fixed or not

Run it on the source BEFORE it is written to SAP and activated. A BLOCKER means: do not
activate, fix it. A WARNING is shown to the consultant with the fix; it does not stop.

A rule is broken on purpose only with a person's yes (2026-12-16): the write gate takes
`rule_exceptions` ({rule, line, reason, approved_by}) with the call and records each one in
the project's docs/_Project/Rule-Exceptions/, never in the code -- a customer reading the
source should not meet the kit's rule numbers. SAP's own pseudo comments and pragmas count
as the exception they name, because the customer's ATC knows them:
    "#EC CI_SEL_NESTED (R001)   "#EC CI_ALL_FIELDS_NEEDED (R005)   ##NO_HANDLER (R006)
Code written before then may carry `"#Rnnn <reason>` on a statement's line; it still counts
(a tag without a reason does not), but nothing tells an agent to write one any more.
Either way a BLOCKER becomes a WARNING that names the reason, so it stays visible.

Rules live in RULES below, the checks in the functions named there. A new rule: one
entry, one function, one bad and one good example in scripts/test_abap_rules.py.

Exit: 0 no blocker · 1 at least one blocker · 2 nothing could be read.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

BLOCKER, WARNING = "BLOCKER", "WARNING"

# id: (severity, rule, fix)
RULES: dict[str, tuple[str, str, str]] = {
    "R001": (BLOCKER, "No SELECT inside a loop (LOOP, DO, WHILE, SELECT...ENDSELECT), "
                      "also not through a method or FORM called from the loop",
             "Read once before the loop (FOR ALL ENTRIES with an emptiness check, or a JOIN) "
             "into a SORTED/HASHED table, then READ TABLE inside the loop. When the SELECT sits "
             "in a method the loop calls: prefetch the rows before the loop into a buffer "
             "(an attribute) and let the method read the buffer -- ATC follows the call chain "
             "across methods and reports the SELECT as a DB read in a loop."),
    "R002": (BLOCKER, "FOR ALL ENTRIES only after the driver table is checked for emptiness",
             "Put `IF <itab> IS NOT INITIAL.` around the SELECT: on an empty table "
             "FOR ALL ENTRIES drops the WHERE and reads the whole table."),
    "R004": (BLOCKER, "READ TABLE ... BINARY SEARCH only on a table sorted by that key",
             "SORT the table by the same key right before, or declare it SORTED/HASHED and "
             "drop BINARY SEARCH. On an unsorted table it silently returns a wrong row. A "
             "table filled by SELECT ... ORDER BY the same fields (in the READ's key order, "
             "ascending) counts as sorted: on HANA the database order is ABAP's binary order."),
    "R005": (BLOCKER, "No SELECT * -- name the fields that are used",
             "List only the fields the code uses (or select from a CDS view that has them). "
             "Reading whole rows to write them back (MODIFY/UPDATE/INSERT dbtab FROM the same "
             "work area or table) is not reported."),
    "R006": (BLOCKER, "A CATCH block is never empty",
             "Handle the exception: log it, raise a message, or re-raise. An empty CATCH hides "
             "the failure."),
    "R008": (BLOCKER, "Only customer objects (Z, Y or the project namespace) are written",
             "Use an enhancement (BAdI, enhancement point) or a Z copy; never change a "
             "standard SAP object."),
    "R009": (WARNING, "The result of a call that can fail is checked",
             "Check sy-subrc (or IS ASSIGNED / the BAPI's RETURN table) right after "
             "SELECT SINGLE, READ TABLE, CALL FUNCTION ... EXCEPTIONS, AUTHORITY-CHECK "
             "(unchecked, it lets everyone through) and BAPI calls."),
    "R010": (WARNING, "A BAPI that writes is followed by BAPI_TRANSACTION_COMMIT or ROLLBACK",
             "Read RETURN; on success call BAPI_TRANSACTION_COMMIT (WAIT = 'X'), otherwise "
             "BAPI_TRANSACTION_ROLLBACK. Unless the caller commits -- then say so in a comment."),
    # R011 broadened 2026-12-12: ATC reports every LOOP inside a LOOP (P2), a SORTED inner
    # table or a secondary key included -- measured on a customer DEV, 13 findings.
    "R011": (WARNING, "No LOOP nested in a LOOP",
             "Build a HASHED lookup table once before the outer loop and use line_exists( ) / "
             "READ TABLE ... WITH TABLE KEY inside it (or rewrite as a real VALUE #( FOR ... ) / "
             "REDUCE when that is what the code does). ATC flags the inner LOOP even over a "
             "SORTED table or with USING KEY. FOR/REDUCE are not counted as loops -- never use "
             "them only to hide one."),
    "R012": (WARNING, "No hardcoded company code, plant, sales org, client or file path",
             "Read the value from a selection parameter, TVARVC or a Z configuration table; "
             "a client is sy-mandt, never a literal that breaks after a client copy."),
    # R013-R018 (2026-11-25). The write gate runs these before anything reaches SAP, so a
    # blocker that fires on correct code stops a developer: each fires only on a form that
    # cannot mean anything else, and the tests carry the look-alikes it must leave alone.
    "R013": (BLOCKER, "No BREAK-POINT or BREAK <user> left in the code",
             "Delete it. A breakpoint that must stay is BREAK-POINT ID <checkpoint group>, "
             "switched on in SAAB, never one that stops every user in QA and production."),
    "R014": (BLOCKER, "No direct UPDATE/INSERT/MODIFY/DELETE on a standard SAP table",
             "Change standard data through its BAPI, a released API or the standard "
             "transaction. A direct write skips the checks, change documents and follow-on "
             "updates SAP keeps with that table."),
    "R015": (BLOCKER, "No COMMIT WORK inside a BAdI, user exit or enhancement",
             "Remove it: the standard transaction that called this code commits its own unit "
             "of work. A commit here saves half a document when the standard part fails later."),
    "R016": (WARNING, "No logic that depends on one user name",
             "Remove the sy-uname comparison left from testing, or use an authorisation "
             "object or a Z configuration table for who may do what."),
    "R017": (WARNING, "CALL TRANSACTION checks the user's authority for the transaction",
             "Write CALL TRANSACTION ... WITH AUTHORITY-CHECK, or AUTHORITY-CHECK OBJECT "
             "'S_TCODE' before it; without either the user runs a transaction their role "
             "does not give them."),
    "R018": (WARNING, "No native SQL (EXEC SQL)",
             "Use ABAP SQL or a CDS view. Native SQL is written for one database and breaks "
             "on a database or release change (HANA)."),
    "R019": (WARNING, "No SELECT ... ENDSELECT loop",
             "Read the rows at once (SELECT ... INTO TABLE) and LOOP AT the table; "
             "PACKAGE SIZE with INTO TABLE stays when the volume really needs packages."),
    # R020-R021 (2026-12-02) live inside the R004 and R001 checks, which already know sorting
    # and loops: new rules extend an existing check rather than add another to this file.
    "R020": (WARNING, "DELETE ADJACENT DUPLICATES only on a table sorted by those fields",
             "SORT the table by the same fields right before, or declare it SORTED. On an "
             "unsorted table it keeps duplicates that are not next to each other."),
    "R021": (WARNING, "No COMMIT WORK or BAPI_TRANSACTION_COMMIT inside a loop",
             "Commit once after the loop, or per package on purpose (then say why to the developer). "
             "A commit per row is slow and leaves half the run saved when it stops."),
    # R022 (2026-12-12): an exception the caller did not list, or an E/A message inside the
    # FM, is a short dump; inside an RFC a Fiori app calls, the app just fails. Measured on
    # NS4 (SAP_BASIS 816) in docs/specs/2026-12-12-r022-call-function-exceptions/.
    "R022": (BLOCKER, "CALL FUNCTION catches everything: error_message = 98 and OTHERS = 99",
             "Write `EXCEPTIONS <the FM's own exceptions> = 1, 2, ... error_message = 98 "
             "OTHERS = 99`. With DESTINATION, or RECEIVE RESULTS, also `system_failure = n "
             "MESSAGE lv_msg communication_failure = n MESSAGE lv_msg`; with STARTING NEW TASK "
             "also `resource_failure = n`. Then check sy-subrc right after the call: on 98 "
             "report the FM's message (MESSAGE ID sy-msgid TYPE sy-msgty NUMBER sy-msgno WITH "
             "sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4, or into the log / RETURN), never drop it. "
             "IN UPDATE TASK and IN BACKGROUND TASK/UNIT take none. A function module whose "
             "interface declares class-based exceptions is called inside TRY ... CATCH; when "
             "the write gate has read that from SAP (FUPARAREF) the call is not reported. "
             "SAP's syntax check does not decide it: on NS4 (SAP_BASIS 816) it accepts "
             "`EXCEPTIONS error_message = 98 OTHERS = 99` on a class-based FM, as it accepts an "
             "unknown parameter -- CALL FUNCTION is checked against the interface only at run "
             "time."),
    # R023-R027 (2026-12-12): patterns ATC reported as P2 in agent-written code on a customer
    # DEV (first scan P1 49, P2 76; 74 of the P2 catchable at write time). All warnings: each
    # has a legitimate use the source alone cannot tell apart, and a fix that changes code.
    "R023": (WARNING, "Regular expressions are PCRE, not POSIX",
             "Write FIND/REPLACE PCRE instead of REGEX, `pcre = ` instead of `regex = ` in "
             "find( ) / matches( ) / replace( ) / count( ) ..., cl_abap_regex=>create_pcre( ) "
             "instead of create_posix( ) / NEW cl_abap_regex( ). Check the pattern: PCRE and POSIX "
             "differ in a few corners (longest-match, [[:classes:]]). PCRE needs ABAP 7.55 / "
             "S/4HANA 2021 or later; on an older system POSIX is the only choice -- write SAP's "
             "##REGEX_POSIX pragma on the statement."),
    "R024": (WARNING, "A key is not split by offset/length (lv(3), lv+3(25))",
             "Move the value into a structure whose components have the key's parts as fields "
             "(or a typed field per part) and read the components. Offset/length on a "
             "character field breaks silently when a part's length changes."),
    "R025": (WARNING, "A SELECT has a WHERE (or UP TO n ROWS, or is SELECT SINGLE)",
             "Restrict the read with WHERE. Reading a whole small customizing table on purpose: "
             "make the table fully buffered (SE11 technical settings: buffering allowed, fully "
             "buffered) -- ATC does not report a buffered table and no code changes. Approvers "
             "reject exemptions for this finding."),
    "R026": (WARNING, "No single-row INSERT/UPDATE/MODIFY/DELETE on a database table in a loop",
             "Collect the rows in an internal table inside the loop and write them once after "
             "it with the array form: INSERT/UPDATE/MODIFY/DELETE <dbtab> FROM TABLE @lt_rows."),
    "R027": (WARNING, "No TYPE <standard table>-<field>, no TABLES statement",
             "Type with the field's data element (TYPE matnr, not TYPE mara-matnr: the data "
             "element is the released, stable part). Replace a TABLES work area with a DATA "
             "declaration (a selection-screen FOR needs one: DATA gv_x TYPE <data element>)."),
    # R028-R029 (2026-12-18): the Fiori RFC contract, the part a DPC_EXT source shows. Both
    # warnings: mid-development code may not pass messages yet; odata_contract.py, run before
    # delivery, gives the verdict on the running service.
    "R028": (WARNING, "In a Gateway DPC_EXT, the RETURN messages of a called function module "
                      "reach the Fiori app",
             "Pass the RETURN table to the message container: "
             "mo_context->get_message_container( )->add_messages_from_bapi( it_bapi_messages = "
             "lt_return ... ). For an E or A message raise /iwbep/cx_mgw_busi_exception with "
             "message_container (the app gets a 4xx and its MessageManager shows it on the "
             "field); for W, I and S pass iv_add_to_response_header = abap_true (sap-message "
             "header). Dropped, the app shows success or a bare error."),
    "R029": (WARNING, "In a Gateway DPC_EXT a business error is a 4xx, not a technical 5xx",
             "Raise /iwbep/cx_mgw_busi_exception (with the message container) when the RETURN "
             "table carries an E or A message. /iwbep/cx_mgw_tech_exception is for a failure "
             "the user cannot fix (a dump, a missing configuration); it sends a 500."),
    "R030": (WARNING, "A Gateway exception carries the message the user reads",
             "RAISE EXCEPTION TYPE /iwbep/cx_mgw_busi_exception EXPORTING message_container = "
             "lo_mc (filled from the RETURN table), or textid + message / message_unlimited. "
             "Raised bare, the app gets an error with no text and the user cannot act on it."),
}

# ------------------------------------------------------------ the source ----
_TAG = re.compile(r'"\s*#(R\d{3})\b[\s:,-]*(.*)')
# SAP's own pseudo comments that say "on purpose" for a check one of the kit's rules mirrors.
# The customer's ATC knows them, so they are the exception a customer can read.
_EC = re.compile(r'"\s*#EC\s+([\w ]+)', re.I)
EC_RULES = {"CI_SEL_NESTED": "R001", "CI_ALL_FIELDS_NEEDED": "R005"}


@dataclass
class Stmt:
    first: int                      # 1-based line of the first character
    last: int
    code: str                       # literals kept, comments removed, one line
    bare: str                       # literals emptied, upper case: for keywords
    tags: dict[str, str] = field(default_factory=dict)   # rule -> reason

    @property
    def word(self) -> str:
        return self.bare.split(" ", 1)[0] if self.bare else ""


def statements(text: str) -> list[Stmt]:
    """Split ABAP into statements at '.' outside literals; drop `*` and `"` comments
    but keep the `"#Rnnn reason` tags of the lines a statement spans."""
    out: list[Stmt] = []
    code: list[str] = []
    bare: list[str] = []
    tags: dict[str, str] = {}
    first = 0
    for lineno, raw in enumerate(text.splitlines(), 1):
        if raw.startswith("*"):
            continue
        quote = ""
        i = 0
        while i < len(raw):
            ch = raw[i]
            if quote:
                code.append(ch)
                if ch == quote:
                    if i + 1 < len(raw) and raw[i + 1] == quote:   # '' inside a literal
                        code.append(quote)
                        i += 2
                        continue
                    quote = ""
                    bare.append(ch)
                i += 1
                continue
            if ch == '"':
                m = _TAG.search(raw[i:])
                if m:
                    tags[m.group(1)] = m.group(2).strip()
                m = _EC.search(raw[i:])
                for word in (m.group(1).upper().split() if m else []):
                    if word in EC_RULES:
                        tags.setdefault(EC_RULES[word], f'"#EC {word}')
                break
            if ch in "'`|":
                quote = ch
                code.append(ch)
                bare.append(ch)
                i += 1
                continue
            if ch == ".":
                if "".join(bare).strip():
                    out.append(_stmt(first or lineno, lineno, code, bare, tags))
                code, bare, tags, first = [], [], {}, 0
                i += 1
                continue
            if not first and not ch.isspace():
                first = lineno
            code.append(ch)
            bare.append(ch)
            i += 1
        if tags and not "".join(bare).strip() and out and out[-1].last == lineno:
            out[-1].tags.update(tags)       # a tag after the period belongs to that statement
            tags = {}
        code.append(" ")
        bare.append(" ")
    if "".join(bare).strip():
        out.append(_stmt(first or 1, len(text.splitlines()), code, bare, tags))
    return out


def _stmt(first, last, code, bare, tags) -> Stmt:
    norm = lambda s: re.sub(r"\s+", " ", "".join(s)).strip()   # noqa: E731
    return Stmt(first, last, norm(code), norm(bare).upper(), dict(tags))


_ROUTINE = {"METHOD", "FORM", "FUNCTION", "MODULE", "START-OF-SELECTION", "END-OF-SELECTION",
            "INITIALIZATION", "AT", "TOP-OF-PAGE", "LOAD-OF-PROGRAM"}


_GROUP_LEVEL = re.compile(r"AT\s+(?:NEW|END\s+OF|FIRST|LAST)\b")


def routines(stmts: list[Stmt]) -> list[int]:
    """The routine number of every statement: a new one starts at METHOD, FORM, an event."""
    n, out = 0, []
    for s in stmts:
        # AT NEW / END OF / FIRST / LAST is the group level of the LOOP it stands in, not an
        # event block: counting it hid the SORT before it and closed the loop (2026-12-22).
        if s.word in _ROUTINE and not _GROUP_LEVEL.match(s.bare):
            n += 1
        out.append(n)
    return out


def bounds(rout: list[int]) -> dict[int, tuple[int, int]]:
    """routine -> (first index, index after the last) in the statement list."""
    out: dict[int, tuple[int, int]] = {}
    for i, r in enumerate(rout):
        a, _ = out.get(r, (i, i))
        out[r] = (a, i + 1)
    return out


def _name(s: str) -> str:
    return re.sub(r"^(ME->|@)", "", s.strip().upper())


def declared_sorted(text_upper: str, itab: str) -> bool:
    """True when the source declares `itab` as SORTED or HASHED, directly or by a TYPES."""
    name = re.escape(_name(itab))
    m = re.search(rf"(?<![\w<>-]){name}\s+TYPE\s+(?:REF\s+TO\s+)?([\w/]+(?:\s+[\w/]+)*)", text_upper)
    if not m:
        return False
    decl = m.group(1)
    if re.match(r"(SORTED|HASHED)\b", decl):
        return True
    typ = decl.split()[0]
    return bool(re.search(rf"\b{re.escape(typ)}\s+TYPE\s+(SORTED|HASHED)\b", text_upper))


_BOUNDS: list = [None, None]          # [the routine list, its bounds]


def bounds_of(rout: list[int]) -> dict[int, tuple[int, int]]:
    """bounds() once per routine list.

    The cache holds the list itself and compares with `is`. It used to be keyed by id():
    once a file's list was freed, the next file's list could get the same id and read the
    old file's bounds (KeyError, found 2026-11-25 running the rules over 385 local sources).
    """
    if _BOUNDS[0] is not rout:
        _BOUNDS[0], _BOUNDS[1] = rout, bounds(rout)
    return _BOUNDS[1]


# ------------------------------------------------------------ the checks ----
_SQL = re.compile(r"^(SELECT|WITH)\b|^OPEN CURSOR\b")
_TABLE_TARGET = re.compile(r"\b(INTO|APPENDING)\s+(CORRESPONDING\s+FIELDS\s+OF\s+)?TABLE\b")
_AGGREGATE_ONLY = re.compile(r"^SELECT\s+(COUNT|SUM|MAX|MIN|AVG)\s*\(")


def _select_loop_openers(stmts: list[Stmt]) -> set[int]:
    """Indexes of SELECTs that open a SELECT ... ENDSELECT loop (matched to an ENDSELECT)."""
    stack, openers = [], set()
    for i, s in enumerate(stmts):
        b = s.bare
        if s.word == "SELECT" and not re.match(r"SELECT\s+SINGLE\b", b) \
                and not _TABLE_TARGET.search(b) \
                and not (_AGGREGATE_ONLY.match(b) and "GROUP BY" not in b):
            stack.append(i)
        elif s.word == "ENDSELECT" and stack:
            openers.add(stack.pop())
    return openers


_DEF = re.compile(r"^(METHOD|FORM)\s+([\w/~]+)")


def _callees(bare: str, defined: dict[str, int], classes: set[str]) -> list[str]:
    """Routines of THIS source a statement calls: me->m( ), m( ) (own method), CALL METHOD m,
    <class of this source>=>m( ), PERFORM f. A call on another object (lo_x->m( )) is not
    followed: the method may be another class's with the same name."""
    names = set()
    for m in re.finditer(r"(?:(?<![\w>~=-])|\bME->)([\w/]+)\(", bare):
        names.add(m.group(1))
    for m in re.finditer(r"\b([\w/]+)=>([\w/]+)\(", bare):
        if m.group(1) in classes:
            names.add(m.group(2))
    m = re.match(r"CALL\s+METHOD\s+(?:ME->)?([\w/]+)\b", bare)
    if m:
        names.add(m.group(1))
    m = re.match(r"PERFORM\s+([\w/]+)\b", bare)
    if m:
        names.add(m.group(1))
    return sorted(n for n in names if n in defined)


def _reads_through(stmts, rout) -> dict[str, str]:
    """routine name -> the call path to the first SELECT it runs, own or in a routine of this
    source it calls (ATC traces the call chain the same way). Absent: it reads nothing."""
    defined: dict[str, int] = {}
    for i, s in enumerate(stmts):
        m = _DEF.match(s.bare)
        if m:
            defined.setdefault(m.group(2).split("~")[-1], rout[i])
    classes = {m.group(1) for s in stmts
               for m in [re.match(r"CLASS\s+([\w/]+)\s+(?:IMPLEMENTATION|DEFINITION)\b", s.bare)] if m}
    own_select: set[int] = set()
    calls: dict[int, set[str]] = {}
    for i, s in enumerate(stmts):
        if _SQL.match(s.bare):
            own_select.add(rout[i])
        elif s.word not in ("METHOD", "FORM", "METHODS", "CLASS-METHODS", "FORM"):
            calls.setdefault(rout[i], set()).update(_callees(s.bare, defined, classes))
    out: dict[str, str] = {}

    def walk(name: str, seen: tuple) -> str | None:
        if name in out:
            return out[name]
        r = defined[name]
        if r in own_select:
            return name.lower()
        for callee in sorted(calls.get(r, ())):
            if callee in seen:
                continue
            path = walk(callee, seen + (callee,))
            if path:
                return f"{name.lower()} -> {path}"
        return None

    for name in defined:
        path = walk(name, (name,))
        if path:
            out[name] = path
    return out


def check_loops(stmts, rout, text_upper):
    """R001 SELECT in a loop (directly or through a routine the loop calls), R011 nested
    LOOP, R021 commit in a loop."""
    found = []
    openers = _select_loop_openers(stmts)
    reads = _reads_through(stmts, rout)
    defined_names = set(reads)
    classes = {m.group(1) for s in stmts
               for m in [re.match(r"CLASS\s+([\w/]+)\s+(?:IMPLEMENTATION|DEFINITION)\b", s.bare)] if m}
    stack: list[str] = []          # "LOOP:<itab>" | "DO" | "WHILE" | "SELECT"
    starts: list[int] = []         # where each open loop began, for R021
    current, call_at = None, -1
    for i, s in enumerate(stmts):
        if rout[i] != current:
            current, stack, starts = rout[i], [], []
        w = s.word
        if _SQL.match(s.bare) and stack:
            found.append(("R001", s, f"inside {stack[-1].split(':')[0]}"))
        elif stack and defined_names:
            for callee in _callees(s.bare, {n: 0 for n in defined_names}, classes):
                found.append(("R001", s, f"inside {stack[-1].split(':')[0]}, calls "
                                         f"{reads[callee]} which SELECTs (ATC follows the call)"))
                break
        # literals are blanked in bare, so the FM's name is read from the code itself. A commit
        # after an update FM or BAPI in the same loop is the per-document unit of work (one
        # document, its RETURN read, then saved): only a commit of the loop's own writes is R021.
        code = s.code.upper()
        if re.match(r"CALL\s+FUNCTION\s+'(?!BAPI_TRANSACTION_)", code):
            call_at = i
        elif stack and starts and _COMMIT.search(code) and call_at < starts[0]:
            found.append(("R021", s, f"commits inside {stack[-1].split(':')[0]}"))
        if w in ("LOOP", "DO", "WHILE") or i in openers:
            starts.append(i)
        elif w in ("ENDLOOP", "ENDDO", "ENDWHILE", "ENDSELECT") and starts:
            starts.pop()
        if w == "LOOP":
            m = re.match(r"LOOP\s+AT\s+(?:GROUP\s+)?([\w\-<>~]+)", s.bare)
            itab = m.group(1) if m else ""
            # LOOP AT SCREEN is a screen statement; LOOP AT GROUP walks the members of a
            # LOOP ... GROUP BY group, which is that loop's own second half.
            if any(x.startswith("LOOP") for x in stack) and itab and itab != "SCREEN" \
                    and not re.match(r"LOOP\s+AT\s+GROUP\b", s.bare):
                how = ("even SORTED/HASHED or USING KEY is reported by ATC"
                       if "USING KEY" in s.bare or declared_sorted(text_upper, itab)
                       else "STANDARD table")
                found.append(("R011", s, f"inner loop over {itab} ({how})"))
            stack.append("LOOP:" + itab)
        elif w in ("DO", "WHILE"):
            stack.append(w)
        elif i in openers:
            stack.append("SELECT")
        elif w in ("ENDLOOP", "ENDDO", "ENDWHILE", "ENDSELECT") and stack:
            stack.pop()
    return found


def check_fae(stmts, rout, _text_upper):
    """R002: FOR ALL ENTRIES IN itab with no emptiness check earlier in the routine."""
    found = []
    for i, s in enumerate(stmts):
        m = re.search(r"FOR\s+ALL\s+ENTRIES\s+IN\s+@?([\w\-<>~]+)", s.bare)
        if not m:
            continue
        itab = re.escape(_name(m.group(1)))
        guard = re.compile(rf"(?<![\w<>-]){itab}(?:\[\])?\s+IS\s+(NOT\s+)?INITIAL"
                           rf"|LINES\(\s*{itab}(?:\[\])?\s*\)")
        start = bounds_of(rout)[rout[i]][0]
        before = [t.bare for t in stmts[start:i]]
        # a SELECT that filled the table, with a sy-subrc check right after it, guards it too
        filled = re.compile(rf"\bINTO\s+(CORRESPONDING\s+FIELDS\s+OF\s+)?TABLE\s+@?(ME->)?{itab}\b")
        guarded_fill = any(filled.search(b) and k + 1 < len(before) and "SY-SUBRC" in before[k + 1]
                           for k, b in enumerate(before))
        if not guarded_fill and not any(guard.search(b.replace("ME->", "")) for b in before):
            found.append(("R002", s, f"no `IF {m.group(1).lower()} IS NOT INITIAL` before it"))
    return found


def check_binary_search(stmts, rout, text_upper):
    """R004 BINARY SEARCH, R020 DELETE ADJACENT DUPLICATES: each needs the table sorted
    (a SORT earlier in the routine, or a SORTED declaration)."""
    found = []
    for i, s in enumerate(stmts):
        if s.word == "READ" and "BINARY SEARCH" in s.bare:
            rule, m = "R004", re.match(r"READ\s+TABLE\s+([\w\-<>~]+)", s.bare)
        elif s.word == "DELETE" and "ADJACENT DUPLICATES" in s.bare:
            rule, m = "R020", re.match(r"DELETE\s+ADJACENT\s+DUPLICATES\s+FROM\s+([\w\-<>~]+)", s.bare)
        else:
            continue
        if not m:
            continue
        itab = _name(m.group(1))
        sort = re.compile(rf"^SORT\s+(ME->)?{re.escape(itab)}\b")
        start = bounds_of(rout)[rout[i]][0]
        before = [t.bare for t in stmts[start:i]]
        if any(sort.search(b) for b in before) or declared_sorted(text_upper, itab):
            continue
        if rule == "R004" and _ordered_fill(before, itab, _read_key(s.bare)):
            continue
        found.append((rule, s, f"no SORT {itab.lower()} before it in this routine"))
    return found


def _read_key(bare: str) -> list[str]:
    """The component names of READ TABLE ... WITH KEY c1 = v1 c2 = v2, in order."""
    m = re.search(r"\bWITH\s+KEY\s+(.*?)(?=\s+(?:BINARY\s+SEARCH|INTO|ASSIGNING|REFERENCE\s+INTO"
                  r"|TRANSPORTING)\b|$)", bare)
    if not m or re.match(r"(TABLE\s+KEY|\w+\s+COMPONENTS)\b", m.group(1)):
        return []
    return [k.split("~")[-1] for k in re.findall(r"(?:^|\s)([\w/~-]+)\s*=(?!=)", m.group(1))]


def _ordered_fill(before: list[str], itab: str, key: list[str]) -> bool:
    """R004: the last SELECT that filled `itab` in this routine sorted it by ORDER BY with
    `key` as its leading fields, ascending, and nothing appended to the table after it."""
    if not key:
        return False
    name = re.escape(itab)
    fill = re.compile(rf"\b(INTO|APPENDING)\s+(CORRESPONDING\s+FIELDS\s+OF\s+)?TABLE\s+@?(ME->)?"
                      rf"{name}\b")
    added = re.compile(rf"^(APPEND|INSERT)\b.*\b(TO|INTO)\s+(TABLE\s+)?(ME->)?{name}\b")
    for b in reversed(before):
        if added.search(b):
            return False
        if not fill.search(b):
            continue
        if not _SQL.match(b) or fill.search(b).group(1) == "APPENDING":
            return False
        m = re.search(r"\bORDER\s+BY\s+(.*?)(?=\s+(?:INTO|APPENDING|UP\s+TO|OFFSET|FOR\s+ALL"
                      r"|WHERE|GROUP)\b|$)", b)
        if not m or "DESCENDING" in m.group(1) or "PRIMARY KEY" in m.group(1):
            return False
        order = [f.split("~")[-1] for f in re.split(r"[\s,]+", m.group(1))
                 if f and f != "ASCENDING"]
        return order[:len(key)] == key
    return False


def check_select_star(stmts, rout, _text_upper):
    found = []
    for i, s in enumerate(stmts):
        if not _SQL.match(s.bare):
            continue
        if re.search(r"\bFROM\s+\(", s.bare):
            continue    # dynamic table name: the fields are not known when it is written
        if re.search(r"^SELECT\s+(SINGLE\s+)?(DISTINCT\s+)?\*|\bFIELDS\s+\*|\b\w+~\*", s.bare):
            if _written_back(stmts, rout, i):
                continue
            found.append(("R005", s, "selects every field"))
    return found


def _written_back(stmts, rout, i: int) -> bool:
    """R005: SELECT * FROM dbtab INTO <target>, then MODIFY/UPDATE/INSERT dbtab FROM [TABLE]
    <target> later in the same routine -- whole rows are read to be written back whole."""
    b = stmts[i].bare
    if re.search(r"\bJOIN\b", b):
        return False
    m = re.search(r"\bFROM\s+([\w/]+)", b)
    if not m:
        return False
    dbtab = m.group(1)
    t = re.search(r"\b(?:INTO|APPENDING)\s+(?:CORRESPONDING\s+FIELDS\s+OF\s+)?(?:TABLE\s+)?"
                  r"@?(?:DATA\(([\w/]+)\)|([\w\-<>~/]+))", b)
    target = _name((t.group(1) or t.group(2)) if t else dbtab)   # no INTO: the TABLES area
    write = re.compile(rf"^(MODIFY|UPDATE|INSERT)\s+{re.escape(dbtab)}(\s+FROM\s+(TABLE\s+)?@?"
                       rf"(ME->)?{re.escape(target)})?\s*$")
    end = bounds_of(rout)[rout[i]][1]
    for s in stmts[i + 1:end]:
        w = write.match(s.bare)
        if w and (w.group(2) or target == dbtab):
            return True
    return False


def check_empty_catch(stmts, _rout, _text_upper):
    found = []
    for i, s in enumerate(stmts[:-1]):
        if s.word == "CATCH" and stmts[i + 1].word in ("CATCH", "ENDTRY", "CLEANUP", "ENDCATCH"):
            if "##NO_HANDLER" in s.bare and "R006" not in s.tags:
                s.tags["R006"] = "##NO_HANDLER"    # SAP's own "empty on purpose": still shown
            found.append(("R006", s, "nothing between CATCH and " + stmts[i + 1].word))
    return found


_FAILS = re.compile(r"^SELECT\s+SINGLE\b|^READ\s+TABLE\b|^CALL\s+FUNCTION\b.*\bEXCEPTIONS\b"
                    r"|^RECEIVE\s+RESULTS\b.*\bEXCEPTIONS\b|^AUTHORITY-CHECK\b")
_BAPI = re.compile(r"^CALL\s+FUNCTION\s+'(BAPI_[\w/]+)'", re.I)
_BAPI_READS = re.compile(r"GET|LIST|DETAIL|READ|EXIST|CHECK|DISPLAY|SEARCH|F4|TRANSACTION_")


def check_results(stmts, rout, text_upper):
    """R009 the result of a failing call is checked; R010 a writing BAPI is committed."""
    found = []
    commits = re.search(r"BAPI_TRANSACTION_(COMMIT|ROLLBACK)|\bCOMMIT\s+WORK\b", text_upper)
    edges = bounds_of(rout)
    for i, s in enumerate(stmts):
        if not (s.word == "CALL" or _FAILS.search(s.bare)):
            continue
        later = [t.bare for t in stmts[i + 1:edges[rout[i]][1]]]
        bapi = _BAPI.match(s.code)
        if bapi:
            name = bapi.group(1).upper()
            if name.startswith("BAPI_TRANSACTION_"):
                continue
            ret = re.search(r"\bRETURN\s*=\s*([\w\-<>~]+)", s.bare)
            if not ret:
                found.append(("R009", s, f"{name}: its RETURN is not received"))
            elif not any(re.search(rf"(?<![\w<>-]){re.escape(_name(ret.group(1)))}\b", b)
                         for b in later):
                found.append(("R009", s, f"{name}: RETURN ({ret.group(1).lower()}) is never read"))
            # caught as 98/99, RETURN stays empty: reading RETURN alone takes that for success
            if " EXCEPTIONS " in f" {s.bare} " and not any("SY-SUBRC" in b for b in later[:3]):
                found.append(("R009", s, f"{name}: EXCEPTIONS caught, sy-subrc not checked"))
            if not _BAPI_READS.search(name) and not commits:
                found.append(("R010", s, f"{name} writes and nothing commits or rolls back"))
            continue
        if not _FAILS.search(s.bare):
            continue
        window = later[:3]
        ok = any("SY-SUBRC" in b or "IS ASSIGNED" in b or "IS BOUND" in b for b in window)
        target = re.search(r"\bINTO\s+(?:@?DATA\()?@?([\w\-<>~]+)", s.bare)
        if not ok and target:
            t = re.escape(_name(target.group(1)))
            ok = any(re.search(rf"(?<![\w<>-]){t}\s+IS\s+(NOT\s+)?INITIAL", b) for b in window)
        if not ok:
            found.append(("R009", s, "no sy-subrc check in the next statements"))
    return found


_ORG_FIELDS = r"BUKRS|WERKS|LGORT|VKORG|EKORG|KOKRS|VTWEG|SPART|BWKEY|GSBER|MANDT"
_ORG = re.compile(rf"(?<![\w])(?:[\w]+[-~])?({_ORG_FIELDS})\s*(?:=|EQ|<>|NE)\s*'[^']+'", re.I)
# a drive, a UNC share or a server directory -- not a lone backslash in a replace( )
_PATH = re.compile(r"'(?:[A-Za-z]:[\\/]|\\\\\w|/(?:usr|tmp|sapmnt|interface|data)/)")


def check_hardcoded(stmts, _rout, _text_upper):
    found = []
    for s in stmts:
        m = _ORG.search(s.code)
        if m:
            found.append(("R012", s, f"{m.group(1).upper()} compared with a literal"))
        elif re.search(r"\bUSING\s+CLIENT\s+'", s.code, re.I):
            found.append(("R012", s, "a client written as a literal (USING CLIENT)"))
        elif _PATH.search(s.code):
            found.append(("R012", s, "a file path written as a literal"))
    return found


def check_breakpoints(stmts, _rout, _text_upper):
    """R013: BREAK-POINT or BREAK <user>. BREAK-POINT ID <group> is SAAB's switchable one."""
    found = []
    for s in stmts:
        if s.word == "BREAK-POINT" and not re.match(r"BREAK-POINT\s+ID\b", s.bare):
            found.append(("R013", s, "a breakpoint stops every user who runs this"))
        elif s.word == "BREAK" and re.match(r"BREAK\s+[\w$]+\s*$", s.bare):
            found.append(("R013", s, f"BREAK {s.bare.split()[1].lower()} stops that user"))
    return found


# Only the forms that are database statements and nothing else. `MODIFY x FROM wa` and
# `DELETE x FROM wa` are also internal-table statements, so they are not flagged: a blocker
# that fires on a local table would teach the agent to tag the rule away.
_DB_WRITE = re.compile(
    r"^UPDATE\s+(?P<a>[\w/]+)\b"
    r"|^DELETE\s+FROM\s+(?P<b>[\w/]+)\b"
    r"|^INSERT\s+INTO\s+(?P<c>[\w/]+)\s+VALUES\b"
    r"|^(?:INSERT|MODIFY|DELETE)\s+(?P<d>[\w/]+)\s+FROM\s+TABLE\b"
    r"|^INSERT\s+(?P<e>[\w/]+)\s+FROM\s+(?!TABLE\b)")
_NOT_A_TABLE = {"REPORT", "TEXTPOOL", "DATASET", "SCREEN", "LINES", "TABLE", "ADJACENT",
                "INITIAL", "CURRENT", "FROM",
                # DELETE FROM MEMORY ID / DATABASE indx(..) / SHARED MEMORY|BUFFER: data clusters
                "MEMORY", "DATABASE", "SHARED"}


def _customer_table(name: str) -> bool:
    return name[:1] in ("Z", "Y") or name.startswith("/")   # a namespace is the project's


def check_db_writes(stmts, _rout, _text_upper):
    """R014: a database write whose target is a standard SAP table."""
    found = []
    for s in stmts:
        m = _DB_WRITE.match(s.bare)
        if not m:
            continue
        table = next(g for g in m.groups() if g)
        if table in _NOT_A_TABLE or _customer_table(table) or "<" in table:
            continue
        found.append(("R014", s, f"{s.word} on {table.lower()}"))
    return found


_EXIT_HEADER = re.compile(
    r"^METHOD\s+[\w/]*(IF_EX_|IF_BADI_|ZIF_EX_|YIF_EX_)[\w/]*~"
    r"|^FUNCTION\s+EXIT_"
    r"|^FORM\s+USEREXIT_")
_COMMIT = re.compile(r"^COMMIT\s+WORK\b|^CALL\s+FUNCTION\s+'BAPI_TRANSACTION_COMMIT'")


def check_exit_commits(stmts, _rout, _text_upper):
    """R015: COMMIT WORK (or BAPI_TRANSACTION_COMMIT) in a BAdI method, a function exit,
    a USEREXIT_ form or an ENHANCEMENT ... ENDENHANCEMENT block."""
    found = []
    in_exit = False
    enh = 0
    for s in stmts:
        if s.word in ("METHOD", "FUNCTION", "FORM"):
            in_exit = bool(_EXIT_HEADER.match(s.bare))
        elif s.word in ("ENDMETHOD", "ENDFUNCTION", "ENDFORM"):
            in_exit = False
        elif s.word == "ENHANCEMENT":
            enh += 1
        elif s.word == "ENDENHANCEMENT":
            enh = max(0, enh - 1)
        elif (in_exit or enh) and _COMMIT.match(s.code.upper()):   # code: the FM name is a literal
            where = "an enhancement" if enh else "a BAdI or user exit"
            found.append(("R015", s, f"commits inside {where}"))
    return found


_UNAME = re.compile(r"\bSY-UNAME\s*(=|EQ|<>|NE)\s*'|'\s*(=|EQ|<>|NE)\s*SY-UNAME\b")


def check_user_names(stmts, _rout, _text_upper):
    """R016: sy-uname compared with a literal."""
    return [("R016", s, "sy-uname compared with a literal") for s in stmts if _UNAME.search(s.bare)]


def check_call_transaction(stmts, rout, _text_upper):
    """R017: CALL TRANSACTION with neither WITH AUTHORITY-CHECK nor an AUTHORITY-CHECK on
    S_TCODE earlier in the routine."""
    found = []
    for i, s in enumerate(stmts):
        if not re.match(r"CALL\s+TRANSACTION\b", s.bare) or "WITH AUTHORITY-CHECK" in s.bare:
            continue
        start = bounds_of(rout)[rout[i]][0]
        if any(t.word == "AUTHORITY-CHECK" and "S_TCODE" in t.code.upper() for t in stmts[start:i]):
            continue
        how = "WITHOUT AUTHORITY-CHECK" if "WITHOUT AUTHORITY-CHECK" in s.bare else "no authority check"
        found.append(("R017", s, how))
    return found


def check_native_sql(stmts, _rout, _text_upper):
    """R018: EXEC SQL."""
    return [("R018", s, "native SQL") for s in stmts if re.match(r"EXEC\s+SQL\b", s.bare)]


def check_endselect(stmts, _rout, _text_upper):
    """R019: a SELECT that opens a row-by-row SELECT ... ENDSELECT loop."""
    return [("R019", stmts[i], "reads row by row until ENDSELECT")
            for i in sorted(_select_loop_openers(stmts))]


_CALL_FM = re.compile(r"^CALL\s+FUNCTION\b|^RECEIVE\s+RESULTS\s+FROM\s+FUNCTION\b")
# The call only registers the FM: it runs later, elsewhere, and nothing comes back to catch.
# BACKGROUND UNIT refuses EXCEPTIONS outright; UPDATE TASK and BACKGROUND TASK accept and
# ignore them (syntax check on NS4, 2026-12-12).
_REGISTERS = re.compile(r"\bIN\s+(UPDATE|BACKGROUND)\s+(TASK|UNIT)\b")
# The interface comes from a table filled at run time: nothing to read here.
_DYNAMIC = re.compile(r"\b(PARAMETER|EXCEPTION)-TABLE\b")


def _exc_value(bare: str, name: str) -> str | None:
    """The number given to exception `name` in the EXCEPTIONS list, '' if listed oddly."""
    m = re.search(rf"(?<![\w-]){name}\s*=\s*(\w+)", bare)
    return None if m is None else m.group(1)


_FM_LITERAL = re.compile(r"^CALL\s+FUNCTION\s+'([^']+)'", re.I)


def check_call_function(stmts, _rout, _text_upper, fm_class_based=None):
    """R022: every CALL FUNCTION (and RECEIVE RESULTS) lists error_message = 98 and
    OTHERS = 99; a remote call also system_failure / communication_failure with MESSAGE,
    an aRFC start also resource_failure.

    `fm_class_based(name) -> True | False | None` says whether a function module's
    interface declares class-based exceptions. Only a definite True, for a local call to a
    literal name, is quiet; False, None (offline, unknown, a failed read) and a name held in
    a variable fire as before -- a classic FM called without EXCEPTIONS dumps on RAISE."""
    found = []
    for s in stmts:
        b = s.bare
        if not _CALL_FM.match(b) or _REGISTERS.search(b) or _DYNAMIC.search(b):
            continue
        exc = b.split(" EXCEPTIONS ", 1)[1] if " EXCEPTIONS " in b else ""
        # the keyword right after the FM name, not a parameter that happens to be called so
        how = re.match(r"CALL\s+FUNCTION\s+\S+\s+(DESTINATION|STARTING\s+NEW\s+TASK)\b", b)
        lit = _FM_LITERAL.match(s.code)
        if fm_class_based and lit and not how and b.startswith("CALL"):
            try:
                known = fm_class_based(lit.group(1).upper())
            except Exception:   # noqa: BLE001 -- a resolver that fails knows nothing
                known = None
            if known is True:
                continue
        missing = []
        for name, want in (("ERROR_MESSAGE", "98"), ("OTHERS", "99")):
            got = _exc_value(exc, name)
            if got is None:
                missing.append(f"{name.lower()} = {want}")
            elif got != want:
                missing.append(f"{name.lower()} = {want} (not {got.lower()})")
        if b.startswith("RECEIVE") or how:
            for name in ("SYSTEM_FAILURE", "COMMUNICATION_FAILURE"):
                if not re.search(rf"(?<![\w-]){name}\s*=\s*\w+\s+MESSAGE\s+[\w\-<>~]+", exc):
                    missing.append(f"{name.lower()} = n MESSAGE lv_msg")
        if how and how.group(1).startswith("STARTING") \
                and _exc_value(exc, "RESOURCE_FAILURE") is None:
            missing.append("resource_failure = n")
        if missing:
            what = "no EXCEPTIONS" if not exc else "EXCEPTIONS lacks"
            found.append(("R022", s, f"{what}: add {', '.join(missing)}"))
    return found


# --- R023: POSIX regular expressions -------------------------------------------------
_STR_FUNCS = (r"FIND|FIND_END|MATCHES|MATCH|COUNT|REPLACE|CONTAINS|SUBSTRING_FROM|"
              r"SUBSTRING_AFTER|SUBSTRING_BEFORE|SUBSTRING_TO|SEGMENT")


def check_posix_regex(stmts, _rout, _text_upper):
    """R023: FIND/REPLACE ... REGEX, `regex = ` in a built-in string function, a POSIX
    cl_abap_regex. `regex = ` is only read inside those functions: a method of the project's
    own with a parameter called regex is not a regular expression call."""
    found = []
    for s in stmts:
        b = s.bare
        if "##REGEX_POSIX" in b:
            continue        # SAP's pragma: kept POSIX on purpose, ATC does not report it
        if re.match(r"(FIND|REPLACE)\s+(?:(?:ALL|FIRST)\s+OCCURRENCES?\s+OF\s+)?REGEX\s", b):
            found.append(("R023", s, f"{s.word} ... REGEX is POSIX: use {s.word} ... PCRE"))
        elif re.search(rf"\b({_STR_FUNCS})\(\s[^()]*\bREGEX\s*=", b):
            found.append(("R023", s, "regex = in a string function is POSIX: use pcre ="))
        elif re.search(r"\bCL_ABAP_REGEX=>CREATE_POSIX\(|\bNEW\s+CL_ABAP_REGEX\("
                       r"|\bCREATE\s+OBJECT\s+\S+\s+TYPE\s+CL_ABAP_REGEX\b", b):
            found.append(("R023", s, "a POSIX cl_abap_regex: use cl_abap_regex=>create_pcre( )"))
    return found


# --- R024: a key split by offset/length -----------------------------------------------
# `name(len)` and `name+off(len)` with no space before the parenthesis: in a statement whose
# literals are blanked, that is an offset/length access (a call needs `name( `).
_OFFLEN = re.compile(r"(?<![\w\-<>~/@])([A-Z_<][\w\-<>~]*?)(\+\d+)?\((\d+|\*)\)")


def check_offset_split(stmts, rout, _text_upper):
    """R024: the same field cut into adjacent pieces in one routine -- `(4)` and `+4(10)`, one
    piece ending where the next starts, each at least 2 long: a key taken apart. One
    `lv_text(10)` (a truncation), single characters (`lv(1)`, text scanning), `+n(*)` (the
    rest of a text) and sy-datum/sy-uzeit (the date idiom) are left alone."""
    found = []
    seen: dict[tuple[int, str], list[tuple[Stmt, str]]] = {}
    for i, s in enumerate(stmts):
        if s.word.rstrip(":") in _NO_OFFSET_WORDS:
            continue        # list output positions, old-style declarations `lv(10) TYPE c`
        for m in _OFFLEN.finditer(s.bare):
            name = m.group(1)
            if name.startswith("SY-") or name.startswith("SYST-") or name in _NOT_A_FIELD:
                continue
            if m.group(3) == "*":
                continue
            seen.setdefault((rout[i], name), []).append((s, (m.group(2) or "") + f"({m.group(3)})"))
    for (_r, name), uses in seen.items():
        cuts = {u for _s, u in uses}
        pieces = {(int(off or 0), int(ln)) for off, ln in
                  (re.match(r"\+?(\d*)\((\d+)\)", u).groups() for u in cuts)}
        pieces = {p for p in pieces if p[1] >= 2}
        starts = {off for off, _ln in pieces}
        if any(off + ln in starts for off, ln in pieces):     # one piece ends where one begins
            done = set()
            for s, _u in uses:
                if id(s) not in done:
                    done.add(id(s))
                    found.append(("R024", s, f"{name.lower()} split at {', '.join(sorted(cuts))}"))
    return found


_NOT_A_FIELD = {"TYPE", "LENGTH", "DECIMALS", "VALUE", "TIMES", "ROWS", "SIZE"}
_NO_OFFSET_WORDS = {"WRITE", "ULINE", "FORMAT", "SKIP", "NEW-LINE", "POSITION", "DATA", "TYPES",
                    "CONSTANTS", "STATICS", "PARAMETERS", "PARAMETER", "CLASS-DATA", "SELECT-OPTIONS",
                    "FIELD-SYMBOLS", "SELECTION-SCREEN"}


# --- R025: SELECT without WHERE -------------------------------------------------------
def check_select_no_where(stmts, _rout, _text_upper):
    """R025: a SELECT (or OPEN CURSOR) with no WHERE, not SINGLE, no UP TO n ROWS. A dynamic
    table name and a CTE are left alone: what they read is not in the statement."""
    found = []
    for s in stmts:
        b = s.bare
        if not re.match(r"SELECT(?![\w-])|OPEN\s+CURSOR\b", b):
            continue
        if re.match(r"SELECT\s+SINGLE\b", b) or re.search(r"\bUP\s+TO\b|\bWHERE\b", b):
            continue
        if re.search(r"\bFROM\s+\(", b) or _AGGREGATE_ONLY.match(b) and "GROUP BY" not in b:
            continue        # dynamic table; COUNT(*) and the like answer one number
        m = re.search(r"\bFROM\s+([\w/]+)", b)
        found.append(("R025", s, f"reads all of {m.group(1).lower() if m else 'the table'}"))
    return found


# --- R026: single-row database write in a loop ----------------------------------------
_ROW_WRITE = re.compile(
    r"^UPDATE\s+(?P<a>[\w/]+)\s+(SET|FROM)\b(?!\s+TABLE\b)"
    r"|^INSERT\s+INTO\s+(?P<b>[\w/]+)\s+VALUES\b"
    r"|^(?:INSERT|MODIFY|DELETE)\s+(?P<c>[\w/]+)\s+FROM\s+(?!TABLE\b)@?[\w\-<>~]+\s*$"
    r"|^DELETE\s+FROM\s+(?P<d>[\w/]+)\s+WHERE\b")


def check_row_writes_in_loop(stmts, rout, text_upper):
    """R026: INSERT/UPDATE/MODIFY/DELETE of one row (or one WHERE) on a database table inside
    LOOP/DO/WHILE. `MODIFY x FROM wa` is also an internal-table statement: it counts only when
    x is a customer table name that this source does not declare as data."""
    found = []
    depth, current = 0, None
    for i, s in enumerate(stmts):
        if rout[i] != current:
            current, depth = rout[i], 0
        if s.word in ("LOOP", "DO", "WHILE"):
            depth += 1
            continue
        if s.word in ("ENDLOOP", "ENDDO", "ENDWHILE"):
            depth = max(0, depth - 1)
            continue
        if not depth:
            continue
        m = _ROW_WRITE.match(s.bare)
        if not m:
            continue
        table = next(g for g in m.groups() if g and g not in ("SET", "FROM"))
        if table in _NOT_A_TABLE or "<" in table:
            continue
        if m.group("c") and (not _customer_table(table) or _declared_data(text_upper, table)):
            continue
        found.append(("R026", s, f"{s.word} on {table.lower()} once per loop pass"))
    return found


def _declared_data(text_upper: str, name: str) -> bool:
    n = re.escape(name)
    return bool(re.search(rf"\bDATA\s*:?\s*{n}\s+(TYPE|LIKE)\b|\bDATA\({n}\)|,\s*{n}\s+(TYPE|LIKE)\b",
                          text_upper))


# --- R027: TYPE <standard table>-<field>, TABLES -------------------------------------
_TYPE_FIELD = re.compile(r"\bTYPE\s+(?:(?:STANDARD\s+|SORTED\s+|HASHED\s+)?TABLE\s+OF\s+|RANGE\s+OF\s+"
                         r"|REF\s+TO\s+)?([A-Z][\w]*)-([A-Z][\w]*)\b")
_LOCAL_PREFIX = re.compile(r"^(L|G|M|P|S)?(TY|TT|TS|S|T|V|O|R)_|^(LS|GS|LV|GV|LT|GT|MS|MT|MV)_|^ME$")


def check_ddic_typing(stmts, _rout, text_upper):
    """R027: typing with <SAP table>-<field> (not a Z/Y/namespace table, not a type of this
    source, not SY/SYST), and the TABLES statement."""
    found = []
    local = set(re.findall(r"\bTYPES\s*:?\s*(?:BEGIN\s+OF\s+)?([\w/]+)", text_upper)) \
        | set(re.findall(r",\s*(?:BEGIN\s+OF\s+)?([\w/]+)\s+TYPE\b", text_upper))
    for s in stmts:
        if re.match(r"TABLES\s*:?\s*[\w/]", s.bare):
            found.append(("R027", s, "TABLES statement"))
            continue
        hits = [f"{m.group(1).lower()}-{m.group(2).lower()}" for m in _TYPE_FIELD.finditer(s.bare)
                if not (_customer_table(m.group(1)) or m.group(1) in ("SY", "SYST")
                        or m.group(1) in local or _LOCAL_PREFIX.match(m.group(1)))]
        if hits:        # one finding per statement, however many components it types
            found.append(("R027", s, f"TYPE {', '.join(dict.fromkeys(hits))}: use the data element"))
    return found


# --- R028-R029: a Gateway DPC_EXT and the RETURN of the RFC it calls ----------------------
_DPC_EXT = re.compile(r"\bCLASS\s+[\w/]+_DPC_EXT\s+(?:DEFINITION|IMPLEMENTATION)\b")
_RETURN_ARG = re.compile(r"\b\w*RETURN\w*\s*=\s*(?:DATA\()?([\w\-<>~]+)")
_ERROR_TYPE = re.compile(r"\bTYPE\s*(?:=|EQ|CA)\s*'(?:E|A|EA|AE)'")


def _section(bare: str, pos: int) -> str:
    """The CALL FUNCTION section (EXPORTING, IMPORTING, TABLES, ...) a position falls in."""
    found = re.findall(r"\b(EXPORTING|IMPORTING|TABLES|CHANGING|EXCEPTIONS)\b", bare[:pos])
    return found[-1] if found else ""


def check_gateway(stmts, rout, text_upper):
    """R028 a function module's RETURN in a DPC_EXT method goes nowhere the app sees;
    R029 an E/A message raised as /iwbep/cx_mgw_tech_exception (a 500);
    R030 a /iwbep/cx_mgw_busi_exception raised with nothing for the user to read."""
    if not _DPC_EXT.search(text_upper):
        return []
    found = []
    edges = bounds_of(rout)
    for i, s in enumerate(stmts):
        if not re.match(r"CALL\s+FUNCTION\b", s.bare):
            continue
        a, b = edges[rout[i]]
        body = [t.bare for t in stmts[a:b]]
        if any("ADD_MESSAGES_FROM_BAPI" in x or "/IWBEP/CX_MGW_BUSI_EXCEPTION" in x for x in body):
            continue
        m = next((x for x in _RETURN_ARG.finditer(s.bare) if _section(s.bare, x.start())
                  in ("IMPORTING", "TABLES", "CHANGING")), None)
        if not m:
            continue
        var = re.escape(_name(m.group(1)))
        passed = any(re.search(rf"(?<![\w<>-]){var}\b", x) and ("->" in x or "=>" in x or x.startswith("RAISE"))
                     for x in (t.bare for t in stmts[i + 1:b]))
        if not passed:
            found.append(("R028", s, f"{m.group(1).lower()} is never handed to the message container"))
    for i, s in enumerate(stmts):
        if not ("/IWBEP/CX_MGW_TECH_EXCEPTION" in s.bare and s.word == "RAISE"):
            continue
        a, b = edges[rout[i]]
        if any(_ERROR_TYPE.search(t.code.upper()) for t in stmts[a:i]):
            found.append(("R029", s, "an E/A message is sent back as a technical error (HTTP 500)"))
    for s in stmts:
        if (s.word == "RAISE" and "/IWBEP/CX_MGW_BUSI_EXCEPTION" in s.bare
                and not re.search(r"\bEXPORTING\b|\bMESSAGE\b", s.bare)):
            found.append(("R030", s, "raised with no message and no message container"))
    return found


CHECKS = (check_loops, check_fae, check_binary_search, check_select_star, check_empty_catch,
          check_results, check_hardcoded, check_breakpoints, check_db_writes, check_exit_commits,
          check_user_names, check_call_transaction, check_native_sql, check_endselect,
          check_call_function, check_posix_regex, check_offset_split, check_select_no_where,
          check_row_writes_in_loop, check_ddic_typing, check_gateway)


def check_object(name: str | None, namespaces: list[str]) -> list[str]:
    """R008 on the object's own name: a message line, or nothing."""
    if not name:
        return []
    up = name.upper()
    if up[:1] in ("Z", "Y") or any(up.startswith(ns.upper()) for ns in namespaces):
        return []
    return [f"R008  BLOCKER  {name}: not a customer object -- {RULES['R008'][2]}"]


# ------------------------------------------------------------ the report ----
def check_text(text: str, fm_class_based=None) -> list[tuple[str, str, Stmt, str]]:
    """(rule, severity, statement, detail) for every finding, a tag with a reason applied.

    `fm_class_based`: optional name -> True/False/None, see check_call_function (R022)."""
    stmts = statements(text)
    rout = routines(stmts)
    upper = text.upper()
    rows = []
    for fn in CHECKS:
        extra = {"fm_class_based": fm_class_based} if fn is check_call_function else {}
        for rule, s, detail in fn(stmts, rout, upper, **extra):
            severity = RULES[rule][0]
            reason = s.tags.get(rule)
            if reason:
                severity, detail = WARNING, f"{detail} (exception: {reason})"
            rows.append((rule, severity, s, detail))
    return sorted(rows, key=lambda r: (r[2].first, r[0]))


def apply_exceptions(rows: list, exceptions) -> tuple[list, list, list]:
    """A person's yes for one BLOCKER on one statement, given with the write call.

    `exceptions` is a list of {rule, line, reason, approved_by}. An entry turns the BLOCKER of
    that rule whose statement spans that line into a WARNING naming who approved it and why.
    Returns (rows, used, ignored): used = [(entry, rule, statement)], ignored = [(entry, why)].
    An entry without a reason or without approved_by, or with no such BLOCKER, changes
    nothing -- the call stays refused and `ignored` says why.
    """
    used: list = []
    ignored: list = []
    out = list(rows)
    for e in exceptions or []:
        if not isinstance(e, dict):
            ignored.append((e, "not an object {rule, line, reason, approved_by}"))
            continue
        rule = str(e.get("rule") or "").strip().upper().lstrip("#")
        reason = str(e.get("reason") or "").strip()
        who = str(e.get("approved_by") or "").strip()
        try:
            line = int(e.get("line"))
        except (TypeError, ValueError):
            line = 0
        if not reason or not who:
            ignored.append((e, "needs a reason and approved_by (the developer who said yes)"))
            continue
        hit = next((k for k, (r, sev, s, _d) in enumerate(out)
                    if r == rule and sev == BLOCKER and s.first <= line <= s.last), None)
        if hit is None:
            ignored.append((e, f"no BLOCKER {rule or '?'} on line {line or '?'}"))
            continue
        r, _sev, s, d = out[hit]
        out[hit] = (r, WARNING, s, f"{d} (exception approved by {who}: {reason})")
        used.append(({"rule": rule, "line": line, "reason": reason, "approved_by": who}, r, s))
    return out, used, ignored


def stats(lines: list[str]) -> dict:
    """Read the write gate's log: per rule how often it refused, and per refused object
    whether a later check of the same object passed (fixed) or not (still open)."""
    import json
    checks = refused = unreadable = 0
    per_rule: dict[str, dict[str, int]] = {}
    last: dict[str, bool] = {}          # object -> refused on its latest check
    ever: set[str] = set()
    for raw in lines:
        try:
            e = json.loads(raw)
            blockers, warnings = list(e.get("blockers") or []), list(e.get("warnings") or [])
        except (ValueError, AttributeError, TypeError):
            unreadable += 1
            continue
        checks += 1
        obj = str(e.get("object") or "?")
        if blockers:
            refused += 1
            ever.add(obj)
        last[obj] = bool(blockers)
        for rid in blockers:
            per_rule.setdefault(rid, {"blocker": 0, "warning": 0})["blocker"] += 1
        for rid in warnings:
            per_rule.setdefault(rid, {"blocker": 0, "warning": 0})["warning"] += 1
    fixed = sorted(o for o in ever if not last[o])
    still = sorted(o for o in ever if last[o])
    return {"checks": checks, "refused": refused, "unreadable": unreadable,
            "rules": per_rule, "fixed": fixed, "open": still}


def print_stats(path: Path) -> int:
    try:
        lines = [l for l in path.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except OSError:
        print(f"No log at {path}: the write gate has checked nothing here yet.")
        return 2
    st = stats(lines)
    print(f"{st['checks']} source(s) checked, {st['refused']} refused before SAP.")
    for rid in sorted(st["rules"]):
        c = st["rules"][rid]
        text = RULES[rid][1] if rid in RULES else "(rule no longer in the kit)"
        print(f"  {rid}  refused {c['blocker']:>3}  warned {c['warning']:>3}  {text}")
    print(f"Refused objects fixed later: {len(st['fixed'])}; still refused on their last check: {len(st['open'])}.")
    for o in st["open"]:
        print(f"  open  {o}")
    if st["unreadable"]:
        print(f"{st['unreadable']} unreadable line(s) left out.")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    if argv[0] == "--stats":
        return print_stats(Path(argv[1]) if len(argv) > 1 else Path(".axet-code/code-rules.jsonl"))
    if argv[0] == "--rules":
        for rid, (sev, rule, _fix) in RULES.items():
            print(f"{rid}  {sev:<7}  {rule}")
        return 0
    obj, namespaces, files = None, [], []
    it = iter(argv)
    for a in it:
        if a == "--object":
            obj = next(it, None)
        elif a == "--namespace":
            namespaces.append(next(it, ""))
        else:
            files.append(a)
    blockers = warnings = read = 0
    fired: set[str] = set()
    for line in check_object(obj, namespaces):
        print(line)
        blockers += 1
    for name in files:
        try:
            text = Path(name).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"NOT CHECKED  {name}: cannot read ({exc.strerror or exc})")
            continue
        read += 1
        rows = check_text(text)
        for rule, severity, s, detail in rows:
            print(f"{rule}  {severity:<7}  {name}:{s.first}  {RULES[rule][1]}: {detail}")
            print(f"      -> {s.code[:140]}")
        blockers += sum(r[1] == BLOCKER for r in rows)
        warnings += sum(r[1] == WARNING for r in rows)
        fired.update(r[0] for r in rows)
        if not rows:
            print(f"OK  {name}: no rule broken")
    if not read and not obj:
        print("\nNothing was read: record this as not checked, not as passed.")
        return 2
    print(f"\n{blockers} blocker(s), {warnings} warning(s).")
    for rid in sorted(fired):
        print(f"  fix {rid}: {RULES[rid][2]}")
    return 1 if blockers else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
