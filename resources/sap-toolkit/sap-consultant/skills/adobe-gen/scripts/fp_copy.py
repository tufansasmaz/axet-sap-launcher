#!/usr/bin/env python3
"""fp_copy.py - an Adobe form (SFPF) or interface (SFPI) copied whole, as SAP serialises it.

    python fp_copy.py export --cwd <source project> --kind interface --name ZPP_013_IF --out if.xml
    python fp_copy.py import --cwd <target project> --kind interface --name ZPH_PP013_IF --file if.xml \
        [--rename ZPP_013_S_HEAD=ZPH_PP013_S_HEAD ...] [--package ZPH_PP013 --transport <REQ>] [--yes]
    python fp_copy.py copy --source-cwd <src> --cwd <target> --kind form --from-name ZPP_013_AF \
        --name ZPH_PP013_AF --rename ZPP_013_IF=ZPH_PP013_IF ... [--package ... --transport ...] [--yes]

Why: generate_adobe.py builds a new interface with at most two parameters and no global
data, initialization code or context conditions, so a copy made with it loses what the
original does. This tool carries the object as SAP's own XML (CL_FP_HELPER, the way
abapGit does), through ZND_FM_FP_XFER.

Names: the XML names the interface of a form and the DDIC types an interface uses.
--rename OLD=NEW replaces whole names (never inside the base64 layout). What is still a
customer name afterwards is listed before anything is sent: each must exist on the
target, or be renamed.

Import is refused for a name that exists (never overwritten), outside Z/Y, and on a
connection the engine's write gate refuses. After the import the object is exported
again from the target and compared with what was sent; only then [VERIFIED].
Exit: 0 ok | 1 refused or SAP error | 2 plan only / FM not installed | 3 write gate refused.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import re
import sys
from pathlib import Path

FM = "ZND_FM_FP_XFER"
FG = "ZND_FG_FP_XFER"
HERE = Path(__file__).resolve().parent
SKILLS = HERE.parents[1]

NAME_RE = re.compile(r"^[A-Z0-9_/]{1,30}$")
# a whole name: not glued to another name character on either side
_TOKEN = r"(?<![A-Za-z0-9_/]){}(?![A-Za-z0-9_/])"
# the layout and other binary payloads travel as base64 inside these elements
_BINARY = re.compile(r"(<(LAYOUT|XSTRING|CACHE_INFO)>)(.*?)(</\2>)", re.S)
_CUSTOMER = re.compile(r"(?<![A-Za-z0-9_/])((?:Z|Y)[A-Z0-9]*_[A-Z0-9_]*|/[A-Z0-9_]+/[A-Z0-9_]+)(?![A-Za-z0-9_/])")
# what SAP fills on its own when an object is saved or generated: not part of a comparison
VOLATILE = ("CACHE_INFO", "GENERATED", "STATE", "FIRSTUSER", "FIRSTDATE", "FIRSTTIME",
            "LASTUSER", "LASTDATE", "LASTTIME", "DEVCLASS", "MASTERLANG")


def soap_rfc():
    """The SOAP-RFC client sap-tcode-tmg-gen ships (one copy for the kit, not another)."""
    p = SKILLS / "sap-tcode-tmg-gen" / "scripts"
    if not p.is_dir():
        try:
            for line in (SKILLS / "sap-tcode-tmg-gen" / "SKILL.md").read_text(encoding="utf-8").splitlines():
                if line.startswith("> SCRIPTS_DIR:"):
                    p = Path(line.split(":", 1)[1].strip())
        except OSError:
            pass
    if not p.is_dir():
        raise SystemExit("[FAIL] sap-tcode-tmg-gen was not found next to adobe-gen: install the "
                         "technical-consultant role (it carries it).")
    if str(p) not in sys.path:
        sys.path.append(str(p))
    import soap_rfc as module
    return module


def install_hint(cwd: str) -> str:
    return (f'python "{SKILLS / "screen-gen/scripts/bootstrap_fm.py"}" --fm-name {FM} --fg-name {FG} '
            f'--source-file "{HERE.parent / "bootstrap" / (FM + ".func.abap")}" '
            f'--description "Adobe form/interface export/import (RFC)" --cwd "{cwd}"')


def rfc(cwd: str, params: dict, write: bool) -> dict:   # replaced by the tests
    return soap_rfc().call_rfc(cwd, FM, params, timeout=600, write=write)


def gate(cwd: str, what: str) -> str | None:   # replaced by the tests
    """The engine's write gate, asked before anything is sent (QA/PRD/read-only refuse)."""
    return soap_rfc().write_refusal(cwd, what)


def _answer(res: dict, cwd: str) -> tuple[int, str, dict]:
    if res.get("refused"):
        return 3, res.get("fault") or "[REFUSED]", {}
    fault = (res.get("fault") or "").lower()
    if any(k in fault for k in ("not found", "not exist", "unknown function")):
        return 2, f"{FM} is not installed on this system. Install it once ($TMP, tell the user):\n  " \
                  + install_hint(cwd), {}
    if not res.get("ok"):
        return 1, f"SOAP-RFC (HTTP {res.get('http')}): {res.get('fault')}", {}
    out = res.get("out") or {}
    rc = int(out.get("EV_RC") or 0)
    return (0 if rc == 0 else 1 if rc >= 8 else 4), out.get("EV_MESSAGE", ""), out


# ---- the XML, offline ---------------------------------------------------------------
def _outside_binary(xml: str, fn) -> str:
    """Apply fn to the text outside the base64 payloads only."""
    out, last = [], 0
    for m in _BINARY.finditer(xml):
        out.append(fn(xml[last:m.start(3)]))
        out.append(m.group(3))
        last = m.end(3)
    out.append(fn(xml[last:]))
    return "".join(out)


def rename(xml: str, pairs: dict[str, str]) -> tuple[str, dict[str, int]]:
    counts = {old: 0 for old in pairs}

    def fn(text: str) -> str:
        for old, new in sorted(pairs.items(), key=lambda kv: -len(kv[0])):
            text, n = re.subn(_TOKEN.format(re.escape(old)), new, text)
            counts[old] += n
        return text
    return _outside_binary(xml, fn), counts


def customer_names(xml: str) -> list[str]:
    found: set[str] = set()
    _outside_binary(xml, lambda t: found.update(_CUSTOMER.findall(t)) or t)
    return sorted(found)


def language_of(xml: str) -> str:
    m = re.search(r"<LANGUAGE>([A-Za-z0-9])</LANGUAGE>", xml)
    return m.group(1) if m else ""


def comparable(xml: str) -> str:
    """The XML without what SAP sets itself on save: what a copy must keep equal."""
    for tag in VOLATILE:
        xml = re.sub(rf"<{tag}>.*?</{tag}>|<{tag}/>", "", xml, flags=re.S)
    return re.sub(r">\s+<", "><", xml).strip()


_TAG = re.compile(r"<([A-Z0-9_]+)[ />]")
_REF = re.compile(r'(?<=href="#)o\d+|(?<=id=")o\d+')


def _renumbered(xml: str) -> str:
    """asXML numbers its objects in the order the serializer met them: o28 on one system is o33 on
    another for the same form. Number them again by first appearance."""
    seen: dict[str, str] = {}
    return _REF.sub(lambda m: seen.setdefault(m.group(0), f"o{len(seen) + 1}"), xml)


def _drop(xml: str, tags) -> str:
    for tag in tags:
        xml = re.sub(rf"<{tag}>[^<]*</{tag}>|<{tag}/>", "", xml)
    return xml


def not_on_target(sent: str, got: str) -> list[str]:
    """Fields the target's release does not have at all (MIRRORING before 7.57)."""
    return sorted(set(_TAG.findall(sent)) - set(_TAG.findall(got)))


def differences(sent: str, got: str) -> list[str]:
    missing = not_on_target(sent, got)
    a, b = (_renumbered(re.sub(r"<[A-Z0-9_]+/>", "", _drop(comparable(x), missing)))
            for x in (sent, got))
    if a == b:
        return []
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return [f"first difference at {i}: sent ...{a[max(0, i - 60):i + 60]!r} / "
                    f"read back ...{b[max(0, i - 60):i + 60]!r}"]
    return [f"lengths differ: sent {len(a)}, read back {len(b)}"]


# ---- commands -----------------------------------------------------------------------
def export(cwd: str, kind: str, name: str) -> tuple[int, str, str]:
    code, msg, out = _answer(rfc(cwd, {"IV_MODE": "EXPORT", "IV_KIND": kind, "IV_NAME": name}, False), cwd)
    if code:
        return code, msg, ""
    try:
        return 0, msg, base64.b64decode(out.get("EV_XML_BASE64", "")).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError) as e:
        return 1, f"the export is not readable: {e}", ""


def parse_pairs(items: list[str]) -> tuple[dict[str, str], list[str]]:
    pairs, bad = {}, []
    for item in items or []:
        old, sep, new = item.partition("=")
        old, new = old.strip().upper(), new.strip().upper()
        if not sep or not NAME_RE.match(old) or not NAME_RE.match(new):
            bad.append(f"--rename {item!r}: OLD=NEW, names of up to 30 characters")
        else:
            pairs[old] = new
    return pairs, bad


def problems(a: argparse.Namespace) -> list[str]:
    out = []
    for label in ("name", "from_name"):
        v = getattr(a, label, None)
        if v is not None and not NAME_RE.match(v.upper()):
            out.append(f"--{label.replace('_', '-')} {v!r}: up to 30 characters, A-Z 0-9 _ /")
    if a.cmd in ("import", "copy"):
        if a.name.upper()[:1] not in ("Z", "Y"):
            out.append(f"only a Z/Y name is written: {a.name}")
        if a.package.upper() != "$TMP" and not a.transport:
            out.append(f"package {a.package} is transportable: pass --transport (ask the user, never invent one)")
        out += parse_pairs(a.rename)[1]
    return out


def do_import(a: argparse.Namespace, xml: str) -> int:
    pairs, _ = parse_pairs(a.rename)
    new_xml, counts = rename(xml, pairs)
    for old, n in counts.items():
        print(f"[RENAME] {old} -> {pairs[old]}: {n} place(s)" + ("  (not in the XML)" if not n else ""))
    left = [n for n in customer_names(new_xml) if n not in pairs.values()]
    if left:
        print("[CHECK] customer names still in the XML (each must exist on the target, or be renamed): "
              + ", ".join(left))
    lang = language_of(new_xml)
    params = {"IV_MODE": "IMPORT", "IV_KIND": a.kind.upper(), "IV_NAME": a.name.upper(),
              "IV_XML_BASE64": base64.b64encode(new_xml.encode("utf-8")).decode("ascii"),
              "IV_DEVCLASS": a.package.upper(), "IV_TRANSPORT": (a.transport or "").upper(),
              "IV_LANGUAGE": lang}
    print(f"[PLAN] IMPORT {a.kind.upper()} {a.name.upper()} into {a.package.upper()}"
          + (f" on {a.transport.upper()}" if a.transport else "") + f", language {lang or '(logon)'}, "
          f"{len(new_xml)} characters")
    if not a.yes:
        print("[PLAN] nothing sent. Add --yes to write.")
        return 2
    refused = gate(a.cwd, f"Adobe {a.kind.lower()} {a.name.upper()}")
    if refused:
        print(refused)
        return 3
    code, msg, _ = _answer(rfc(a.cwd, params, True), a.cwd)
    print(f"[{'OK' if code == 0 else 'WARN' if code == 4 else 'FAIL'}] {msg}")
    if code in (1, 2, 3):
        return code
    rc, rmsg, back = export(a.cwd, a.kind.upper(), a.name.upper())
    if rc:
        print(f"[FAIL] written, but the read-back failed: {rmsg}")
        return 1
    diff = differences(new_xml, back)
    missing = not_on_target(new_xml, back)
    if missing:
        print("[NOTE] fields this system's release does not have, left out of the comparison: "
              + ", ".join(missing))
    if diff:
        print("[FAIL] the target does not hold what was sent: " + "; ".join(diff))
        return 1
    print(f"[VERIFIED] {a.kind.upper()} {a.name.upper()}: exported again from the target, equal to what was sent"
          + ("" if code == 0 else " (see the warning: activate or generate it in SFP)"))
    return 0 if code == 0 else 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("export", "import", "copy"):
        p = sub.add_parser(name)
        p.add_argument("--cwd", default=".", help="project folder of the system written (import) or read (export)")
        p.add_argument("--kind", required=True, choices=["form", "interface", "FORM", "INTERFACE"])
        p.add_argument("--name", required=True, help="the object (export) or the new object (import, copy)")
        if name == "export":
            p.add_argument("--out", required=True)
            continue
        if name == "import":
            p.add_argument("--file", required=True, help="the XML an export wrote")
        else:
            p.add_argument("--source-cwd", required=True, help="project folder of the source system")
            p.add_argument("--from-name", required=True, help="the object on the source system")
            p.add_argument("--save", default="", help="also keep the source XML here")
        p.add_argument("--rename", action="append", default=[], help="OLD=NEW, repeatable")
        p.add_argument("--package", default="$TMP")
        p.add_argument("--transport", default="")
        p.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    a.kind = a.kind.upper()

    bad = problems(a)
    if bad:
        for b in bad:
            print(f"[FAIL] {b}")
        return 1

    if a.cmd == "export":
        code, msg, xml = export(a.cwd, a.kind, a.name.upper())
        print(f"[{'OK' if not code else 'FAIL'}] {msg}")
        if code:
            return code
        Path(a.out).write_text(xml, encoding="utf-8")
        print(f"[OK] written: {a.out}  (customer names in it: {', '.join(customer_names(xml)) or 'none'})")
        return 0

    if a.cmd == "import":
        try:
            xml = Path(a.file).read_text(encoding="utf-8")
        except OSError as e:
            print(f"[FAIL] cannot read {a.file}: {e}")
            return 1
        return do_import(a, xml)

    code, msg, xml = export(a.source_cwd, a.kind, a.from_name.upper())
    print(f"[{'OK' if not code else 'FAIL'}] source: {msg}")
    if code:
        return code
    if a.save:
        Path(a.save).write_text(xml, encoding="utf-8")
        print(f"[OK] source XML kept: {a.save}")
    return do_import(a, xml)


if __name__ == "__main__":
    sys.exit(main())
