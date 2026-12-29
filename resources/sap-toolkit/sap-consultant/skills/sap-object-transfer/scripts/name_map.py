#!/usr/bin/env python3
"""A project's name map: one file that renames every transfer of a project.

The single prefix rule of a plan (`naming.rule.prefix`) renames one package's own
objects. A project that moves many packages AND renumbers them -- ZPP_022 becomes
ZPH_PP059, ZPP_000 becomes ZPH_PP046 -- needs every plan to know every package's
new name: ZPP_022's code calls ZPP_000_T_MATTYP, which is not a row of ZPP_022's
plan, so the single rule left it pointing at the source system and the residue
scan, anchored on ZPP_022_, never saw it.

    # naming-map.yaml, in the project root -- the one source of names
    prefixes:
      - {from: ZPP_000_, to: ZPH_PP046_}
      - {from: ZPP_022_, to: ZPH_PP059_}
    names:                                   # exact names, win over prefixes
      - {from: ZPP_000, to: ZPH_PP046}       # a message class has no trailing _
      - {from: ZPP_000_T_MATTYP, to: ZPH_PP046_T_MTYP}   # shortened by hand
    residue_pattern: 'ZPP_?\\d{3}'           # optional; matched at a name's start
    substitutes:                             # optional; a NON-customer object recreated
      - {from: /IBP/ETS_IBP_SYSTEM_ID, to: ZPH_PP050_E_IBP_SYSID}   # under a Z/Y name
    descriptions:                            # optional; used ONLY where SAP has none
      - {name: ZPP_000_CL_WORKORDER_CONFIRM, text: Work order confirmation BAdI}

Each prefix also renames the names SAP derives from it: L... and SAPL... (function
group includes and main program) and E..., ENQUEUE_E..., DEQUEUE_E... (lock
objects and their modules). Without them LZPP_008_FG_001I01 would survive the
rename of ZPP_008_FG_001.

Used by transfer_extract.py (--name-map: the proposed `to:` of every row) and
transfer_rename.py (repoints references to objects of OTHER plans, and reports
any source name that survived). Stdlib + PyYAML; no SAP connection.
"""
from __future__ import annotations

import re
from pathlib import Path

# SAP-derived spellings of a name: function group includes / main program,
# lock object / its generated modules. Longest first so ENQUEUE_E wins over E.
DERIVED = ("ENQUEUE_E", "DEQUEUE_E", "SAPL", "L", "E")

LOCK_MODULES = ("ENQUEUE_", "DEQUEUE_")
# Any R3TR object name, an SAP namespace included (/IBP/ETS_IBP_SYSTEM_ID).
SAP_NAME = re.compile(r"^(?:/[A-Z0-9_]{1,10}/)?[A-Z][A-Z0-9_]{0,39}$")
MODE = "MODE_"

_NAME = re.compile(r"^[ZY][A-Z0-9_/]*$")


def _customer_name(v: str) -> bool:
    """Z/Y, or an SAP-derived spelling of one: EZMM_000_LO_BATC (lock object),
    LZPP_008_FG_001I01 / SAPLZPP_008_FG_001 (function group include / program)."""
    if _NAME.match(v):
        return True
    return any(v.startswith(d) and _NAME.match(v[len(d):]) for d in DERIVED)


class NameMapError(ValueError):
    pass


class NameMap:
    def __init__(self, prefixes, names=None, residue_pattern="", descriptions=None,
                 substitutes=None):
        self.prefixes = [(f.upper(), t.upper()) for f, t in prefixes]
        self.names = {f.upper(): t.upper() for f, t in (names or [])}
        # An SAP or add-on object the target does not have, recreated under a
        # customer name (DAD -> NR4, 2026-12-15: three /IBP/ data elements used by
        # ZCROSS_004's tables; NR4 has no IBP add-on). Kept apart from names: on
        # purpose -- names: refuses anything but a customer name, and that refusal
        # is what stops a map from renaming SAP's own objects by accident.
        self.substitutes = {f.upper(): t.upper() for f, t in (substitutes or [])}
        self.residue_pattern = residue_pattern or ""
        # Source name -> short text, for objects SAP holds without a description.
        # The plan is rebuilt on every extract, so a text typed into plan.yaml
        # was lost at the next one (DAD -> NR4, 2026-12-15: nine hook classes and
        # message classes with an empty text). Keyed by SOURCE name, like names:.
        self.descriptions = {str(k).upper(): str(v).strip()
                             for k, v in (descriptions or [])}
        self._residue_re = re.compile(self.residue_pattern) if residue_pattern else None
        self._validate()
        expanded = list(self.prefixes)
        for d in DERIVED:
            expanded += [(d + f, d + t) for f, t in self.prefixes]
        # Longest source prefix first: ZPP_000_ must win over a broader ZPP_.
        self._expanded = sorted(expanded, key=lambda p: len(p[0]), reverse=True)

    def _validate(self) -> None:
        seen = set()
        for f, t in self.prefixes + list(self.names.items()):
            for v in (f, t):
                if not _customer_name(v):
                    raise NameMapError("not a customer name: %r (must start with Z or Y, "
                                       "or be an L/SAPL/E spelling of one)" % v)
            if f in seen:
                raise NameMapError("%s is mapped twice" % f)
            seen.add(f)
        for f, t in self.substitutes.items():
            if _customer_name(f):
                raise NameMapError("substitutes: %s is a customer name - put it under "
                                   "names:" % f)
            if not SAP_NAME.match(f):
                raise NameMapError("substitutes: not an object name: %r" % f)
            if not _customer_name(t):
                raise NameMapError("substitutes: %s must become a customer (Z/Y) name, "
                                   "not %r" % (f, t))
            if f in seen:
                raise NameMapError("%s is mapped twice" % f)
            seen.add(f)
        # Two source prefixes may share a target (a renamed name group folded into
        # one package). Only two NAMES landing on one target is a collision, and
        # rename checks that on the names it actually meets.

    @classmethod
    def load(cls, path) -> "NameMap":
        import yaml
        p = Path(path)
        if not p.is_file():
            raise NameMapError("name map not found: %s" % p)
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}

        def pairs(key):
            out = []
            for row in data.get(key) or []:
                if not isinstance(row, dict) or not row.get("from") or not row.get("to"):
                    raise NameMapError("%s: every row needs from and to: %r" % (key, row))
                out.append((str(row["from"]), str(row["to"])))
            return out

        texts = []
        for row in data.get("descriptions") or []:
            if not isinstance(row, dict) or not row.get("name") or not str(row.get("text") or "").strip():
                raise NameMapError("descriptions: every row needs name and text: %r" % (row,))
            text = str(row["text"]).strip()
            if len(text) > 60:
                raise NameMapError("descriptions: %s is %d characters, SAP keeps 60"
                                   % (row["name"], len(text)))
            texts.append((str(row["name"]), text))
        return cls(pairs("prefixes"), pairs("names"), str(data.get("residue_pattern") or ""),
                   texts, pairs("substitutes"))

    def description(self, source_name: str) -> str:
        """The project's text for an object SAP holds without one, or ''."""
        return self.descriptions.get(str(source_name).upper(), "")

    def target(self, name: str):
        """The target name for a source name, or None when the map does not cover it."""
        up = name.upper()
        if up in self.substitutes:
            return self.substitutes[up]
        if up in self.names:
            return self.names[up]
        # A lock object named under `names:` must take its generated modules with
        # it; the prefix rule gave ENQUEUE_EZPH_PP050_VRSIO for a lock object the
        # map calls EZPH_PP050VRSIO (DAD ZPP_004, 2026-12-14).
        for pre in LOCK_MODULES:
            if up.startswith(pre) and up[len(pre):] in self.names:
                return pre + self.names[up[len(pre):]]
        # The lock module's MODE_<primary table> parameter follows the table.
        if up.startswith(MODE) and len(up) > len(MODE):
            t = self.target(up[len(MODE):])
            if t:
                return MODE + t
        for f, t in self._expanded:
            if up.startswith(f):
                return t + up[len(f):]
        return None

    def is_source(self, ref: str) -> bool:
        """True when `ref` still looks like a SOURCE name -- residue after a rename."""
        up = ref.upper()
        if up in self.names or up in self.substitutes:
            return True
        if any(up.startswith(p) and up[len(p):] in self.names for p in LOCK_MODULES):
            return True
        if any(up.startswith(f) for f, _ in self._expanded):
            return True
        if self._residue_re:
            bodies = [up] + [up[len(d):] for d in DERIVED if up.startswith(d)]
            return any(self._residue_re.match(b) for b in bodies)
        return False

    def describe(self) -> str:
        return "%d prefix(es), %d name(s)%s" % (
            len(self.prefixes), len(self.names),
            ", residue pattern %s" % self.residue_pattern if self.residue_pattern else "")


# Any identifier that may carry a mapped name, the derived spellings included
# (LZ..., SAPLZ..., EZ...). Filtered through NameMap.target, so breadth is safe.
TOKEN = re.compile(r"\b[A-Z][A-Z0-9_]{2,39}\b")


def tokens_to_map(text: str, nm: NameMap) -> dict[str, str]:
    """Every name in `text` the map renames, source -> target."""
    out = {}
    for tok in TOKEN.findall(text.upper()):
        if tok in out:
            continue
        t = nm.target(tok)
        if t and t != tok:
            out[tok] = t
    return out
