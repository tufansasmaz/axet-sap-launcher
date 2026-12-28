#!/usr/bin/env python3
"""Apply a plan's rename map to the extracted payloads and report what it did.

Stage 2 of a cross-system object transfer. No SAP connection: it reads plan.yaml
and payload/, writes out/, and produces three reports. Everything it needs was
saved by transfer_extract.py, so the transform can be re-run and reviewed without
touching the source system again.

    py transfer_rename.py --plan .transfer/zrea/plan.yaml

Writes, next to the plan:
    out/<TYPE>/<NEW_NAME>.<ext>   the transformed payloads
    reports/residue.md            source-prefix names that SURVIVED the rename
    reports/external.md           customer objects referenced but not transferred
    reports/changes.md            every replacement site, file and line
    reports/collisions.md         two objects proposing the same target name, or a
                                  row extract marked `blocked` (name already on a
                                  shared target)
    reports/lengths.md            a target name over its SAP limit

With `naming.map` in the plan (extract --name-map), the project's name map also
repoints references to objects of OTHER plans and the residue scan covers every
source prefix of the project, not only this plan's.

Exit 0 = transform written (check residue.md before deploying).
Exit 2 = blocked (collision, blocked row, over-long name, missing name map);
         nothing was written.
ASCII output only (cp1252 console).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# The console on a Turkish Windows machine is cp1254. Anything printed that is
# not plain ASCII kills the process there -- including text this file never sees
# in its own source, because a Turkish path or object name arrives through a
# variable. The work is finished by then, so the output lands on disk and the
# consultant still reads a traceback and reports the tool as broken.
# See scripts/test_skill_scripts.py for the three times this was found and
# locally fixed before it was made an invariant.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

try:
    import yaml
except ImportError:
    sys.exit("[FAIL] PyYAML is required:  py -m pip install pyyaml")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from name_map import LOCK_MODULES, MODE, TOKEN, NameMap, NameMapError, tokens_to_map  # noqa: E402
from transfer_types import too_long  # noqa: E402

# CDS SQL view names are DDIC view names: 16 characters, and nothing else checks
# them because they live inside the DDLS source rather than in a plan row.
SQLVIEW_RE = re.compile(r"@AbapCatalog\.sqlViewName\s*:\s*'([^']+)'", re.IGNORECASE)
SQLVIEW_MAX = 16

ZREF = re.compile(r"\b[ZY][A-Z0-9_]{2,29}\b")
# A source name glued to a local prefix: MS_ZPP_004_T_MRP_LG, a class attribute
# whose type was renamed and whose own name was not (NR4, 2026-12-14). \b never
# sees it -- the underscore is a word character -- so the residue scan read clean.
# Reported only, never renamed: the name is the developer's, not an object's.
EMBEDDED = re.compile(r"(?<=_)[ZY][A-Z0-9_]{2,29}\b")
WORD = re.compile(r"\b[A-Z0-9_]+\b")
OPTS_NAMES = ("domain", "row_type", "service_definition")
NSREF = re.compile(r"(?<![A-Z0-9_/])/[A-Z0-9_]{1,10}/[A-Z0-9_]+")

# SAP's own include names for a function group: L<FG><suffix>. A word-boundary
# rename of the FUGR alone never reaches them -- in LZREA_FG01TOP the characters
# around the group name are word characters, so there is no boundary to match.
# They have to be enumerated. Suffix set carried over from the cross-migration
# module of the internal ADT app.
#   TOP global declarations   UXX FM signature registry   SAP reserved
#   T99 ABAP Unit wrapper     F.. subroutines             O.. PBO modules
#   I.. PAI modules           E.. events                  P.. local class impls
#   U.. one per function module
def fugr_include_suffixes() -> list[str]:
    out = ["TOP", "UXX", "SAP", "T99"]
    for i in range(1, 100):
        n = "%02d" % i
        out += ["F" + n, "O" + n, "I" + n, "E" + n, "P" + n, "U" + n]
    return out


def package_names(objs: list[dict], src_package: str = "") -> set[str]:
    """Every source package the plan names: its own and each row's owner."""
    names = {str(o.get("from_package") or "").upper() for o in objs}
    names.add(str(src_package or "").upper())
    return names - {""}


def name_clashes(mapping: dict[str, str], packages: set[str]) -> dict[str, set]:
    """Target names two different source names would both become.

    Packages are left out: several source packages landing in one target
    package is the normal case (--also-object pulls rows from ZMM_000 and
    ZMM_009 into a ZPP_000 delivery, DAD -> NR4 2026-12-14), and it was
    blocking the run as a name collision."""
    by_dst: dict[str, set] = {}
    for src, dst in mapping.items():
        if src != dst and src not in packages:
            by_dst.setdefault(dst, set()).add(src)
    return {d: s for d, s in by_dst.items() if len(s) > 1}


def build_map(objs: list[dict], src_package: str = "", dst_package: str = "") -> dict[str, str]:
    """source name -> target name, for selected objects that actually change."""
    m = {}
    # The PACKAGE is a name too, and it travels inside the payloads: a service
    # binding carries adtcore:packageRef, and program headers name it. Measured on
    # the first clean run -- every remaining residue row was the source package.
    # The plan already knows both sides, so leaving this to a human to notice was
    # simply a gap.
    if src_package and dst_package and src_package.upper() != dst_package.upper():
        m[src_package.upper()] = dst_package.upper()
    # ...and so does every OTHER package an object was pulled in from. They are all
    # landing in one target package, so a packageRef still naming its old owner is
    # a reference to a package that does not exist on the far side. Mapping only
    # the plan's own source package left those behind.
    if dst_package:
        for o in objs:
            owner = str(o.get("from_package") or "").upper()
            if owner and owner != dst_package.upper():
                m.setdefault(owner, dst_package.upper())
    # EVERY object in the plan is mapped, selected or not. `select` decides whether
    # the OBJECT travels; it says nothing about whether REFERENCES to it should be
    # repointed. An object already present on the target is deselected (rightly --
    # nobody wants it silently overwritten), and a transferred program that still
    # calls it by its SOURCE name is broken. Keying the map off `select` produced
    # exactly that: ten residue rows, every one a reference to an object already
    # sitting on the target under its new name.
    #
    # `via: skip` rows carry no usable target name and are excluded -- there is
    # nothing to rename them to.
    for o in objs:
        src, dst = str(o["from"]).upper(), str(o.get("to") or "").upper()
        if dst and dst != "-" and src != dst:
            m[src] = dst
        # Function modules are carried by their group rather than being plan rows,
        # but their names still travel and still have to be repointed everywhere
        # they are CALLed -- including from objects outside the group.
        for fm in ((o.get("opts") or {}).get("function_modules") or []):
            a, b = str(fm.get("from", "")).upper(), str(fm.get("to", "")).upper()
            if a and b and a != b:
                m[a] = b
        # A lock object's generated modules carry its name, and their MODE_<table>
        # parameter the primary table's. Neither is a plan row, and a word-boundary
        # rename of EZPP_004_VRSIO never reaches ENQUEUE_EZPP_004_VRSIO.
        if dst and dst != "-" and src != dst:
            if o.get("type") == "ENQU":
                for pre in LOCK_MODULES:
                    m.setdefault(pre + src, pre + dst)
            if o.get("type") in ("TABL", "STRU"):
                m.setdefault(MODE + src, MODE + dst)

    # Derive the function group's include names. Never clobber an explicit entry:
    # a human who renamed one include by hand meant it.
    for o in objs:
        if o.get("type") != "FUGR":
            continue
        src, dst = str(o["from"]).upper(), str(o.get("to") or "").upper()
        if src == dst:
            continue
        for suf in fugr_include_suffixes():
            m.setdefault("L" + src + suf, "L" + dst + suf)
    return m


# SAP's short-text field (TRDIRT, TFTIT, DD02T ...) holds 60 characters, and
# A `via: request` row is not created by the deploy, so it needs none.
DESCRIPTION_MAX = 60


def name_pattern(name: str) -> str:
    """A whole-name match. \\b cannot open a namespaced name: there is no word
    boundary between a space and '/' (/IBP/ETS_IBP_SYSTEM_ID)."""
    if name.startswith("/"):
        return r"(?<![A-Za-z0-9_/])%s(?![A-Za-z0-9_])" % re.escape(name)
    return r"\b%s\b" % re.escape(name)


def apply_map(text: str, mapping: dict[str, str]) -> tuple[str, list[tuple[int, str, str]]]:
    """Rename every mapped token. Returns the new text and the sites touched.

    Longest name first: overlapping names must not be half-replaced by a shorter
    entry that happens to be a prefix of a longer one.

    Every name is renamed once: a target that is also a source (001 -> 002 beside
    002 -> 003) is not renamed again. Until 2026-12-23 both ended as 003. Such a map
    is not refused, because renumbering inside one scheme is a normal request.

    Replacement runs inside string literals too, and that is deliberate --
    CALL FUNCTION 'Z_OLD', SUBMIT ZOLD and dynamic CREATE OBJECT all carry object
    names as text, and a migration that skipped them would ship code pointing back
    at the source system. Every site is reported so the breadth stays reviewable
    rather than silent.
    """
    sites: list[tuple[int, str, str]] = []
    lines = text.splitlines(keepends=True)
    names = sorted(mapping, key=len, reverse=True)
    patterns = [(n, re.compile(name_pattern(n), re.IGNORECASE)) for n in names]

    out_lines = []
    for idx, line in enumerate(lines, start=1):
        # A mark stands for each replaced name until the whole line is done, so the
        # next pattern never reads a new name. NUL does not occur in a source.
        new, done = line, []
        for name, pat in patterns:
            if pat.search(new):
                new = pat.sub("\0%d\0" % len(done), new)
                done.append(mapping[name])
                sites.append((idx, name, mapping[name]))
        out_lines.append(re.sub("\0(\\d+)\0", lambda m: done[int(m.group(1))], new) if done else new)
    return "".join(out_lines), sites


def md_table(rows: list[list[str]], head: list[str]) -> list[str]:
    out = ["| " + " | ".join(head) + " |",
           "|" + "|".join(["---"] * len(head)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return out


def length_problems(objs: list[dict], out_texts: dict[str, str]) -> list[list[str]]:
    """Every selected target name over its SAP limit: rows, function modules and
    the SQL view names inside transformed CDS sources."""
    rows = []
    for o in objs:
        if not o.get("select"):
            continue
        flag = too_long(str(o.get("to") or ""), o["type"])
        if flag:
            rows.append([o["type"], str(o["to"]), flag])
        for fm in ((o.get("opts") or {}).get("function_modules") or []):
            flag = too_long(str(fm.get("to") or ""), "FUNC")
            if flag:
                rows.append(["FUNC", str(fm["to"]), flag])
    for name, text in sorted(out_texts.items()):
        for view in SQLVIEW_RE.findall(text):
            if len(view) > SQLVIEW_MAX:
                rows.append(["SQL view", view.upper(), "%d chars, max %d (in %s)"
                             % (len(view), SQLVIEW_MAX, name)])
    return rows


def load_plan_map(plan: dict, base: Path):
    """The plan's project name map, or None. A plan that names a map file which is
    not there stops the run: renaming without it would quietly fall back to the
    single prefix and leave every cross-package reference behind."""
    ref = (plan.get("naming") or {}).get("map")
    if not ref:
        return None
    path = Path(str(ref))
    if not path.is_absolute():
        path = (base / path).resolve()
    try:
        return NameMap.load(path)
    except NameMapError as exc:
        print("  [BLOCKED] %s" % exc)
        sys.exit(2)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True)
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    base = plan_path.parent
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    objs = plan.get("objects") or []
    prefix_from = ((plan.get("naming") or {}).get("rule") or {}).get("prefix", {}).get("from", "")
    prefix_from = (prefix_from or "").upper()

    print("=" * 66)
    print("RENAME  %s" % plan_path)
    print("=" * 66)
    nm = load_plan_map(plan, base)
    if nm is not None:
        print("  name map %s" % nm.describe())

    # --- collisions first: nothing is written if two objects want one name ---
    by_target: dict[tuple[str, str], list[str]] = {}
    for o in objs:
        if not o.get("select"):
            continue
        by_target.setdefault((o["type"], str(o["to"]).upper()), []).append(str(o["from"]).upper())
    collisions = {k: v for k, v in by_target.items() if len(v) > 1}

    reports = base / "reports"
    reports.mkdir(parents=True, exist_ok=True)

    blocked = [o for o in objs if o.get("blocked")]
    if blocked:
        rows = [[o["type"], str(o["to"]), str(o["from"]), str(o["blocked"])] for o in blocked]
        (reports / "collisions.md").write_text(
            "\n".join(["# Blocked rows", "",
                       "extract marked these rows `blocked`: the target name already",
                       "exists on the target system (--on-exists block), or could not be",
                       "looked up there (see the reason; run extract again). On a shared",
                       "system that object is someone else's. Give the row another",
                       "`to:` (or a `names:` entry in the name map), remove `blocked`,",
                       "and re-run. Nothing was transformed.", ""]
                      + md_table(rows, ["type", "target name", "source", "reason"])) + "\n",
            encoding="utf-8")
        print("  [BLOCKED] %d row(s) already on the target, or not checked -> reports/collisions.md"
              % len(blocked))
        sys.exit(2)

    if collisions:
        rows = [[t, n, ", ".join(sorted(srcs))] for (t, n), srcs in sorted(collisions.items())]
        (reports / "collisions.md").write_text(
            "\n".join(["# Name collisions", "",
                       "Two or more selected objects propose the SAME target name and type.",
                       "Nothing was transformed. Fix the names in plan.yaml and re-run.", ""]
                      + md_table(rows, ["type", "target name", "sources"])) + "\n",
            encoding="utf-8")
        print("  [BLOCKED] %d collision(s) -> reports/collisions.md" % len(collisions))
        sys.exit(2)

    mapping = build_map(objs,
                        (plan.get("source") or {}).get("package", ""),
                        (plan.get("target") or {}).get("package", ""))
    explicit_count = len(mapping)
    if nm is not None:
        # References to objects that are rows of ANOTHER plan of the project:
        # the map knows their new names even though this plan does not.
        texts = []
        for o in objs:
            if o.get("select") and o.get("payload") and (base / o["payload"]).is_file():
                texts.append((base / o["payload"]).read_text(encoding="utf-8"))
            for fm in ((o.get("opts") or {}).get("function_modules") or []):
                f = base / "payload" / "FUNC" / (str(fm.get("from", "")).upper() + ".src")
                if o.get("select") and f.is_file():
                    texts.append(f.read_text(encoding="utf-8"))
            for inc in ((o.get("opts") or {}).get("includes") or []):
                f = base / "payload" / "FINC" / (str(inc).upper() + ".src")
                if o.get("select") and f.is_file():
                    texts.append(f.read_text(encoding="utf-8"))
        for text in texts:
            for src, dst in tokens_to_map(text, nm).items():
                mapping.setdefault(src, dst)
        # Substitutes carry '/', which no token pattern sees; apply_map only
        # touches the ones a text actually holds.
        for src, dst in nm.substitutes.items():
            mapping.setdefault(src, dst)
        # Two source prefixes may share a target prefix; two NAMES must not share a
        # target. Checked on the names this run actually renames.
        clash = name_clashes(mapping, package_names(
            objs, (plan.get("source") or {}).get("package", "")))
        if clash:
            (reports / "collisions.md").write_text("\n".join(
                ["# Name collisions through the name map", "",
                 "Two source names would get the same target name. Give one of them",
                 "its own entry under `names:` in the name map and re-run. Nothing",
                 "was transformed.", ""]
                + md_table([[d, ", ".join(sorted(s))] for d, s in sorted(clash.items())],
                           ["target name", "source names"])) + "\n", encoding="utf-8")
            print("  [BLOCKED] %d target name(s) claimed twice -> reports/collisions.md"
                  % len(clash))
            sys.exit(2)
        print("  map      %d entries from the name map for other plans' objects"
              % (len(mapping) - explicit_count))
    print("  map      %d entries (%d explicit, rest derived FUGR includes)"
          % (len(mapping), sum(1 for o in objs if o.get("select")
                               and str(o["from"]).upper() != str(o["to"]).upper())))

    mapped_names = set(mapping)
    all_sources = {str(o["from"]).upper() for o in objs}
    for o in objs:
        for fm in ((o.get("opts") or {}).get("function_modules") or []):
            all_sources.add(str(fm["from"]).upper())
        for inc in ((o.get("opts") or {}).get("includes") or []):
            all_sources.add(str(inc).upper())
    def is_residue(ref: str) -> bool:
        if prefix_from and ref.startswith(prefix_from):
            return True
        if ref.startswith("/") and ref.split("/")[1] in sub_spaces:
            return True
        return nm is not None and nm.is_source(ref)

    # A source name inside its own TARGET name is not residue: exit include
    # ZXCIFU02 travels as ZPH_PP046_I_ZXCIFU02, and every line naming the new
    # include was reported as a leftover (DAD ZPP_000, 10 rows).
    targets = {str(o.get("to") or "").upper() for o in objs} | set(mapping.values())

    sub_spaces = {f.split("/")[1] for f in (nm.substitutes if nm is not None else {})
                  if f.startswith("/")}

    def scan_refs(line: str) -> list[str]:
        up = line.upper()
        refs = ZREF.findall(up)
        bare = WORD.sub(lambda w: " " if w.group(0) in targets else w.group(0), up)
        refs += [t for t in EMBEDDED.findall(bare) if t not in refs and is_residue(t)]
        if nm is not None:
            # LZ... / SAPLZ... / EZ... are source names too once a map says so.
            refs += [t for t in TOKEN.findall(up) if t not in refs and nm.is_source(t)]
            refs += [s for s in nm.substitutes if s not in refs
                     and re.search(name_pattern(s), up)]
            # Other names of a namespace the map substitutes from: the target has
            # no such add-on, so each one is either another substitute to add or a
            # reference that breaks (ZCROSS_004 also reads table /IBP/ETS_TIMEPRF).
            refs += [t for t in NSREF.findall(up) if t not in refs
                     and t.split("/")[1] in sub_spaces]
        return refs

    # Names over their SAP limit stop the run before anything is written: SAP
    # truncates rather than refuses, and a truncated name reaches a transport
    # without anyone having typed it. CDS sources are transformed in memory first
    # because their SQL view name only exists inside the text.
    ddls_texts = {}
    for o in objs:
        if o.get("select") and o["type"] == "DDLS" and o.get("payload") \
                and (base / o["payload"]).is_file():
            ddls_texts[str(o["to"]).upper()] = apply_map(
                (base / o["payload"]).read_text(encoding="utf-8"), mapping)[0]
    too_long_rows = length_problems(objs, ddls_texts)
    if too_long_rows:
        (reports / "lengths.md").write_text("\n".join(
            ["# Names over their SAP limit", "",
             "Shorten each in plan.yaml `to:` (or the name map's `names:`) and re-run.",
             "Nothing was transformed.", ""]
            + md_table(too_long_rows, ["type", "target name", "problem"])) + "\n",
            encoding="utf-8")
        print("  [BLOCKED] %d name(s) over the SAP limit -> reports/lengths.md"
              % len(too_long_rows))
        sys.exit(2)

    out_dir = base / "out"
    residue_rows, external, change_rows = [], {}, []
    written = 0

    # A group's modules and includes are transformed alongside it: same map, same
    # reports; the deploy finds them at out/FUNC/<new name>.src and
    # out/FINC/L<new group><suffix>.src.
    fm_pairs = []
    for o in objs:
        if not o.get("select"):
            continue
        for fm in ((o.get("opts") or {}).get("function_modules") or []):
            fm_pairs.append(("FUNC", str(fm["from"]).upper(), str(fm["to"]).upper()))
        grp_from, grp_to = str(o["from"]).upper(), str(o.get("to") or o["from"]).upper()
        for inc in ((o.get("opts") or {}).get("includes") or []):
            inc = str(inc).upper()
            fm_pairs.append(("FINC", inc, "L" + grp_to + inc[len("L" + grp_from):]))

    for kind, src_fm, dst_fm in fm_pairs:
        f = base / "payload" / kind / (src_fm + ".src")
        if not f.is_file():
            continue
        text = f.read_text(encoding="utf-8")
        new_text, sites = apply_map(text, mapping)
        dst = out_dir / kind / (dst_fm + ".src")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(new_text, encoding="utf-8", newline="\n")   # LF, as extract writes
        written += 1
        for line_no, old, new in sites:
            change_rows.append([dst_fm, "%s:%d" % (dst.name, line_no), old, new])

        # Scanned like any other payload. An earlier version transformed function
        # modules but left them OUT of the residue scan, and the report said
        # "clean" while a module still referenced a table type from another
        # package -- the transfer then failed at activation with "Type ... is
        # unknown". A safety net with a hole in it is worse than none, because it
        # is believed.
        scan_fm = re.sub(r"<atom:link[^>]*/?>", "", new_text)
        for line_no, line in enumerate(scan_fm.splitlines(), start=1):
            for ref in scan_refs(line):
                if ref in mapping.values() or ref == dst_fm:
                    continue
                if is_residue(ref):
                    residue_rows.append([dst_fm, "%s:%d" % (dst.name, line_no), ref])
                elif ref not in all_sources and "_" in ref:
                    external.setdefault(ref, set()).add(dst_fm)

    for o in objs:
        if not o.get("select") or not o.get("payload"):
            continue
        src_file = base / o["payload"]
        if not src_file.is_file():
            print("  [WARN] payload missing for %s" % o["from"])
            continue
        text = src_file.read_text(encoding="utf-8")
        new_text, sites = apply_map(text, mapping)

        dst = out_dir / o["type"] / (str(o["to"]).upper() + src_file.suffix)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(new_text, encoding="utf-8", newline="\n")   # LF, as extract writes
        written += 1

        for line_no, old, new in sites:
            change_rows.append([o["to"], "%s:%d" % (dst.name, line_no), old, new])

        # What is still pointing at the source system after the transform?
        #
        # atom:link elements are stripped first. They are SAP's own navigation URLs
        # in the READ representation -- a message class carries one long-text link
        # per message, spelling the class name and the number as a single token
        # (.../object_name/ZGNL_PP_001000). Nothing in them is written back, and
        # leaving them in produced nine false residue rows for one message class:
        # a residue report that cries wolf is a residue report nobody reads.
        scan_text = re.sub(r"<atom:link\b[^>]*/?>", "", new_text)
        for line_no, line in enumerate(scan_text.splitlines(), start=1):
            for ref in scan_refs(line):
                if ref in mapping.values() or ref == str(o["to"]).upper():
                    continue
                if is_residue(ref):
                    # Anchored on the source prefix, so this list stays precise.
                    # It is the dangerous one; precision matters more than brevity.
                    residue_rows.append([o["to"], "%s:%d" % (dst.name, line_no), ref])
                elif ref not in all_sources and "_" in ref:
                    # The underscore is a HEURISTIC and the report says so. Without
                    # it, uppercase Turkish words in comments and text elements
                    # (YAKALAMA, YAZILDI, YOK) match the Z/Y pattern and bury the
                    # real references -- measured on the first run. External refs
                    # are informational, so a missed exotic name costs less than a
                    # list nobody reads.
                    external.setdefault(ref, set()).add(str(o["to"]).upper())

    # Descriptions travel through the same map and the same scan as the code: a
    # source name inside a short text reaches the target too, where nothing reads
    # it again (DAD -> NR4, 2026-12-14: every include said "Migrated from ZPP_...").
    # The deploy reads out/descriptions.json and stops on a row that has none.
    descriptions, desc_problems = {}, []
    desc_items = []
    for o in objs:
        if not o.get("select") or (o.get("via") or "adt") != "adt":
            continue
        desc_items.append(("%s/%s" % (o["type"], str(o["to"]).upper()),
                           str(o["to"]).upper(), o.get("description") or ""))
        for fm in ((o.get("opts") or {}).get("function_modules") or []):
            desc_items.append(("FUNC/%s" % str(fm["to"]).upper(), str(fm["to"]).upper(),
                               fm.get("description") or ""))
    # Names inside opts are what the deploy builds from (a data element's domain,
    # a table type's row type, a binding's service definition) and no payload
    # scan sees them: a source domain survived on DTEL ZPH_PP050_E_YIELD with
    # residue reported as 0 (DAD -> NR4, 2026-12-15).
    for o in objs:
        if not o.get("select"):
            continue
        for key in OPTS_NAMES:
            ref = str((o.get("opts") or {}).get(key) or "").upper()
            if ref and ref not in mapping.values() and is_residue(ref):
                residue_rows.append([str(o["to"]).upper(), "opts." + key, ref])

    for key, target, desc in desc_items:
        if not str(desc).strip():
            desc_problems.append([key, "no description in plan.yaml"])
            continue
        new_desc, sites = apply_map(str(desc).strip(), mapping)
        for _, old, new in sites:
            change_rows.append([target, "description", old, new])
        for ref in scan_refs(new_desc):
            if ref not in mapping.values() and ref != target and is_residue(ref):
                residue_rows.append([target, "description", ref])
        if len(new_desc) > DESCRIPTION_MAX:
            desc_problems.append([key, "%d characters after the rename (SAP keeps %d)"
                                  % (len(new_desc), DESCRIPTION_MAX)])
        descriptions[key] = new_desc
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "descriptions.json").write_text(
        json.dumps(descriptions, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8")
    (reports / "descriptions.md").write_text("\n".join(
        ["# Descriptions the deploy cannot use", "",
         "The deploy stops on these rows rather than invent a text. Write a",
         "`description:` on the row in plan.yaml (or shorten it) and re-run the rename.", ""]
        + (md_table(sorted(desc_problems), ["object", "problem"])
           if desc_problems else ["_Every selected object has a description. Clean._"]))
        + "\n", encoding="utf-8")

    # --- reports ---
    (reports / "residue.md").write_text("\n".join(
        ["# Residue - source names that survived the rename", "",
         "Every name here still carries the SOURCE prefix `%s` after the transform."
         % (prefix_from or "(none set)")
         + (" The project name map's source names count too (%s)." % nm.describe()
            if nm is not None else ""), "",
         "This is the dangerous list. A name in it means the migrated object still",
         "points at something in the source system: either it belongs in the transfer",
         "and is missing from the plan, or the reference has to be repointed by hand.",
         "An empty table here is the result you want.", ""]
        + (md_table(sorted(residue_rows), ["object", "site", "surviving name"])
           if residue_rows else ["_No source-prefix names survived. Clean._"])) + "\n",
        encoding="utf-8")

    ext_rows = [[ref, ", ".join(sorted(users))] for ref, users in sorted(external.items())]
    (reports / "external.md").write_text("\n".join(
        ["# External references - must already exist on the target", "",
         "Customer objects the transferred code references but that are NOT part of",
         "this transfer. They are not errors: shared utilities, global classes and",
         "central tables are meant to live outside a delivery.",
         "",
         "They are, however, the list nobody produces today. If one of these is",
         "missing on the target, the transfer activates and then fails at runtime.",
         "Check them before deploying.",
         "",
         "_Heuristic: only names containing an underscore are listed. Uppercase",
         "words in comments and text elements match the Z/Y pattern too, and an",
         "unfiltered list is long enough that nobody reads it. A customer object",
         "without an underscore will be missed here -- residue.md is the precise one._",
         ""]
        + (md_table(ext_rows, ["referenced object", "used by"])
           if ext_rows else ["_No external customer references._"])) + "\n",
        encoding="utf-8")

    (reports / "changes.md").write_text("\n".join(
        ["# Every replacement site", "",
         "One row per (line, name) touched, string literals included. This is the",
         "breadth of the transform made reviewable -- scan it for anything renamed",
         "that should not have been.", "",
         "%d replacements across %d objects." % (len(change_rows), written), ""]
        + md_table(change_rows, ["object", "site", "from", "to"])) + "\n",
        encoding="utf-8")

    print("  written  %d objects -> out/" % written)
    print("  changes  %d replacement sites" % len(change_rows))
    print()
    if residue_rows:
        print("  [ATTENTION] %d surviving source-prefix name(s) -> reports/residue.md"
              % len(residue_rows))
    else:
        print("  residue  clean - no source-prefix name survived")
    if desc_problems:
        print("  [ATTENTION] %d object(s) without a usable description"
              " -> reports/descriptions.md" % len(desc_problems))
    print("  external %d object(s) must already exist on the target"
          " -> reports/external.md" % len(ext_rows))
    print()
    print("  NEXT: read reports/residue.md. Nothing has been deployed.")


if __name__ == "__main__":
    main()
