"""The title of a request SAP opened by itself, in every logon language we have seen.

SAP opens a request of its own when an object in no open request is written without a
request number. Its title is a translated text (text symbol RQG of function group STRD),
written in the LOGON language, so comparing with the English title alone let a German or a
Turkish logon's generated request pass for one the user chose.

Every title below was read back from E07T on NS4 (SAP_BASIS 816, 2026-12-23) after such a
write in that language. Turkish has no translation there: SAP falls back to the literal in
its code, which differs from the English title in upper/lower case only.

Standard library only; nothing here talks to SAP.
"""
from __future__ import annotations

GHOST_TITLES = (
    "Generated Request for Change Recording",               # EN; TR and other untranslated ones
    "Generierter Auftrag für Änderungsaufzeichnung",        # DE
    "Ordre généré pour enregistrement des modifications",   # FR
    "Orden generada para grabación de modificación",        # ES
    "Ordem gerada p/registro de modificações",              # PT
    "Ordine generato per registrazione di modifica",        # IT
)
_KNOWN = frozenset(title.casefold() for title in GHOST_TITLES)


def is_ghost_title(title: str | None) -> bool:
    """True when `title` is the one SAP gives a request it opened by itself."""
    return (title or "").strip().casefold() in _KNOWN
