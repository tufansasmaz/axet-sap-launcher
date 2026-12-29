"""The bundled spec set (data/specs.db) and specs the consultant downloaded themselves.

specs.db holds one row per API with the OpenAPI JSON LZMA-compressed, so one API is
read without unpacking the other 1,175. A spec that is not bundled is never fetched:
the consultant downloads it with their own api.sap.com account and passes the path.
"""
from __future__ import annotations

import json
import lzma
import sqlite3
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "data" / "specs.db"
META = HERE / "data" / "_meta.json"

NOT_BUNDLED = (
    "{name} is not in the bundled spec set ({count} S/4HANA APIs, fetched {fetched}). "
    "Download it with YOUR OWN api.sap.com account: open the API's page on the SAP "
    "Business Accelerator Hub, choose the API specification download (JSON), save it, "
    "and pass the file with --spec-file <path>. Do not use a shared account or password."
)


class SpecError(Exception):
    pass


def meta() -> dict:
    try:
        return json.loads(META.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _connect() -> sqlite3.Connection:
    if not DB.is_file():
        raise SpecError(f"the bundled spec set is missing ({DB.name}); reinstall the skill")
    return sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)  # as_uri: spaces, non-ASCII, # in a path


def search(query: str = "", limit: int = 50, kinds: tuple = ()) -> list[dict]:
    """Name, title and short text contain every word of the query (case-insensitive)."""
    words = [w for w in query.lower().split() if w]
    sql = "SELECT name, title, short_text, kind, n_ops FROM api"
    cond, args = [], []
    for w in words:
        cond.append("(lower(name) LIKE ? OR lower(title) LIKE ? OR lower(short_text) LIKE ?)")
        args += [f"%{w}%"] * 3
    if kinds:
        cond.append("kind IN (%s)" % ",".join("?" * len(kinds)))
        args += list(kinds)
    if cond:
        sql += " WHERE " + " AND ".join(cond)
    with closing(_connect()) as con:
        rows = con.execute(sql, args).fetchall()
    exact = query.strip().upper()

    def rank(r: tuple) -> tuple:
        name = r[0].lower().replace("_", " ")
        in_name = all(w.replace("_", " ") in name for w in words)
        return (r[0].upper() != exact, not in_name, r[3] == "soap", len(r[0]), r[0])

    rows.sort(key=rank)
    return [dict(zip(("name", "title", "short_text", "kind", "n_ops"), r)) for r in rows[: int(limit)]]


def load(name: str) -> dict:
    with closing(_connect()) as con:
        row = con.execute("SELECT spec FROM api WHERE upper(name) = ?", (name.strip().upper(),)).fetchone()
    if not row:
        m = meta()
        raise SpecError(NOT_BUNDLED.format(name=name, count=m.get("count", "?"), fetched=m.get("fetched", "?")))
    return json.loads(lzma.decompress(row[0]).decode("utf-8"))


def load_file(path: str | Path) -> dict:
    p = Path(path)
    if not p.is_file():
        raise SpecError(f"no such file: {p}")
    if p.stat().st_size > 50 * 1024 * 1024:
        raise SpecError(f"{p.name} is over 50 MB; that is not an API spec")
    return parse(p.read_bytes(), p.name)


def parse(raw: bytes, label: str) -> dict:
    try:
        spec = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SpecError(f"{label} is not JSON ({exc}); download the JSON spec, not YAML or EDMX") from None
    if isinstance(spec, dict) and isinstance(spec.get("spec"), dict):
        spec = spec["spec"]
    if not isinstance(spec, dict) or "paths" not in spec or "info" not in spec:
        raise SpecError(f"{label} is not an OpenAPI document (no info/paths)")
    if str(spec.get("swagger", "")).startswith("2"):
        raise SpecError(f"{label} is Swagger 2.0; download the OpenAPI 3 JSON of the API")
    return spec
