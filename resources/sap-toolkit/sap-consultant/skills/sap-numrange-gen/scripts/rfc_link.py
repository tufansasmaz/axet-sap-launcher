"""Reach the SOAP-RFC client that sap-tcode-tmg-gen already ships, instead of a fifth copy.

The four byte-equal soap_rfc.py copies (sap-classic-objects, sap-lock-release,
sap-tcode-tmg-gen, sap-badi-impl-gen) are held equal by scripts/test_write_gate_scripts.py;
a fifth would have to be kept equal as well. This skill imports the one next to it, the
way sap-translate-gen's rfc_link.py imports screen-gen's helpers.

In the repo and the installer's cache the skills of a plugin sit side by side; a project
copy of a skill holds its SKILL.md with a `> SCRIPTS_DIR: <path>` line, which is followed
when the folder next to this one has no scripts.
"""
from __future__ import annotations

import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
FG_NAME = "ZND_FG_AUTO_GEN"   # the generators' shared function group


def scripts_of(skill: str) -> Path | None:
    here = SKILLS / skill / "scripts"
    if here.is_dir():
        return here
    try:
        for line in (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("> SCRIPTS_DIR:"):
                p = Path(line.split(":", 1)[1].strip())
                return p if p.is_dir() else None
    except OSError:
        pass
    return None


def soap_rfc():
    """The soap_rfc module of sap-tcode-tmg-gen, or SystemExit with a [FAIL] line."""
    p = scripts_of("sap-tcode-tmg-gen")
    if p is None:
        raise SystemExit("[FAIL] the sap-tcode-tmg-gen skill was not found next to sap-numrange-gen; "
                         "install the technical-consultant role (it carries it).")
    if str(p) not in sys.path:
        sys.path.append(str(p))
    import soap_rfc as module
    return module


def bootstrap_command(cwd: str) -> str:
    """The one command that installs the generator FM (it writes to $TMP; tell the user first)."""
    here = Path(__file__).resolve().parent.parent
    screen = scripts_of("screen-gen")
    tool = (screen / "bootstrap_fm.py") if screen else Path("<skills>/screen-gen/scripts/bootstrap_fm.py")
    return (f'python "{tool}" --fm-name ZND_FM_NUMRANGE_GEN --fg-name {FG_NAME} '
            f'--source-file "{here / "bootstrap" / "ZND_FM_NUMRANGE_GEN.func.abap"}" '
            f'--description "Number range object generator (RFC)" --cwd "{cwd}"')
