#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""What document types does this system ACTUALLY use, and how often?

    py scan_doc_types.py --module MM --cwd "C:\\project"
    py scan_doc_types.py --module SD --language T --json types.json

The evidence a test plan is built on. Test scenarios written from a module name
alone cover the document types someone remembered; scenarios written from this
cover the ones the system has. The difference shows up as the order type nobody
tested because nobody knew it was in use.

One row per document type, with its customising description and its record
count, ordered by count. The agent turns those rows into scenarios -- see the
skill's SKILL.md; that half is judgement and does not belong in a script.

REQUIRES `adt_sql` ON THE SERVER. Whether an agent may read business and
personal data out of any table the SAP user can see is the server's decision
(ADT_RO_ALLOW_SQL in the read-only wrapper's environment), and this script
asks the server rather than its own environment.

NTT Studio: the launcher sets that variable on the 8787 server only, not in the
agent's terminal (user decision 2026-10-15: table reads open on the read-only
surface). The old check read the script's own environment and refused even
where the server served `adt_sql`. The bearer token is ABAP_HTTP_TOKEN, the
name NTT Studio gives the agent; ADT_RO_TOKEN is still read as a fallback.
"""
from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# Measured against NS4 on 2026-09-04, not recalled. Every table, field, text
# table and join key below was probed before it was written down.
#
# The join key is the part that bites. A description table is keyed by LANGUAGE
# plus the type code -- and for MM, plus the document CATEGORY (BSTYP) as well.
# Joining T161T on BSART alone turned 13 purchase-order types into 18 rows on
# NS4, because one code carries a different description per category. With the
# full key it is 14, and that fourteenth row is real: RQ appears as an internal
# source request (13 documents) and an internal quotation (14), which are
# different things to test. The raw GROUP BY hides that distinction; the wrong
# join invents rows that are not there.
MODULES = {
    "MM": [
        {"what": "Satınalma talebi", "table": "EBAN", "code": "BSART",
         "text_table": "T161T", "text": "BATXT", "extra_key": "BSTYP"},
        {"what": "Satınalma siparişi", "table": "EKKO", "code": "BSART",
         "text_table": "T161T", "text": "BATXT", "extra_key": "BSTYP"},
    ],
    "SD": [
        {"what": "Satış belgesi", "table": "VBAK", "code": "AUART",
         "text_table": "TVAKT", "text": "BEZEI", "extra_key": None},
        {"what": "Teslimat", "table": "LIKP", "code": "LFART",
         "text_table": "TVLKT", "text": "VTEXT", "extra_key": None},
        {"what": "Fatura", "table": "VBRK", "code": "FKART",
         "text_table": "TVFKT", "text": "VTEXT", "extra_key": None},
    ],
    "FI": [
        {"what": "Muhasebe belgesi", "table": "BKPF", "code": "BLART",
         "text_table": "T003T", "text": "LTEXT", "extra_key": None},
    ],
}

# HR (2026-12-01), measured on NS4 the same way. The types are counted in the data table
# alone and their texts read in a second query: most HR text tables carry a grouping the
# data table does not (T554T is keyed by MOABW, T556B by MOPGK and MOZKO, T512T by MOLGA,
# T706B5 by MOREI), so a join would repeat a type once per grouping, and an INNER JOIN on a
# language with no text would drop a type that is in use. A code with several texts shows
# them side by side; a code with no text in the language falls back to English.
HR_MODULES = {
    "PA": [
        {"what": "Personel işlemi", "table": "PA0000", "code": "MASSN",
         "text_table": "T529T", "text": "MNTXT", "lang": "SPRSL"},
        {"what": "Bordro alanı (bugün)", "table": "PA0001", "code": "ABKRS", "where": "endda = '99991231'",
         "text_table": "T549T", "text": "ATEXT", "lang": "SPRSL"},
    ],
    "PT": [
        {"what": "Devamsızlık türü", "table": "PA2001", "code": "AWART",
         "text_table": "T554T", "text": "ATEXT", "lang": "SPRSL"},
        {"what": "Devam türü", "table": "PA2002", "code": "AWART",
         "text_table": "T554T", "text": "ATEXT", "lang": "SPRSL"},
        {"what": "Devamsızlık kotası", "table": "PA2006", "code": "KTART",
         "text_table": "T556B", "text": "KTEXT", "lang": "SPRSL"},
    ],
    "PY": [
        {"what": "Sürekli ödeme/kesinti (IT0014)", "table": "PA0014", "code": "LGART",
         "text_table": "T512T", "text": "LGTXT", "lang": "SPRSL"},
        {"what": "Ek ödeme (IT0015)", "table": "PA0015", "code": "LGART",
         "text_table": "T512T", "text": "LGTXT", "lang": "SPRSL"},
    ],
    "TV": [
        {"what": "Seyahat masraf türü (fiş)", "table": "PTRV_SREC", "code": "EXP_TYPE",
         "text_table": "T706B5", "text": "SPTXT", "lang": "SPRAS", "text_code": "SPKZL"},
    ],
}
ALL_MODULES = {**MODULES, **HR_MODULES}


def hr_count_query(spec: dict) -> str:
    where = f"WHERE {spec['where']} " if spec.get("where") else ""
    return (f"SELECT {spec['code']}, COUNT(*) AS cnt FROM {spec['table']} {where}"
            f"GROUP BY {spec['code']} ORDER BY cnt DESCENDING")


def hr_text_query(spec: dict, language: str, codes: list[str]) -> str:
    code = spec.get("text_code", spec["code"])
    listed = ", ".join("'" + c.replace("'", "''") + "'" for c in codes)
    return (f"SELECT DISTINCT {code}, {spec['text']} FROM {spec['text_table']} "
            f"WHERE {spec['lang']} = '{language}' AND {code} IN ({listed})")


def hr_texts(rows: list) -> dict[str, str]:
    """{code: 'text1 / text2'} from (code, text) rows; at most two texts per code."""
    out: dict[str, list[str]] = {}
    for r in rows:
        if len(r) < 2:
            continue
        code, text = str(r[0]).strip(), str(r[1] or "").strip()
        if text and text not in out.setdefault(code, []):
            out[code].append(text)
    return {c: " / ".join(t[:2]) for c, t in out.items()}


def scan_hr(client, spec: dict, language: str, max_types: int) -> list[dict]:
    res = client.run_sql_query(hr_count_query(spec), max_types)
    counted = [(str(r[0]).strip(), int(str(r[1]).strip() or 0))
               for r in (res or {}).get("data") or [] if len(r) >= 2 and str(r[0]).strip()]
    if not counted:
        return []
    codes = [c for c, _ in counted]
    texts = hr_texts((client.run_sql_query(hr_text_query(spec, language, codes), 1000) or {}).get("data") or [])
    missing = [c for c in codes if c not in texts]
    if missing and language != "E":
        texts.update({c: t for c, t in hr_texts(
            (client.run_sql_query(hr_text_query(spec, "E", missing), 1000) or {}).get("data") or []).items()})
    return [{"code": c, "text": texts.get(c, ""), "count": n} for c, n in counted]


def build_query(spec: dict, language: str) -> str:
    """ABAP Open SQL, not ANSI. Two differences that cost a round trip each.

    ORDER BY takes DESCENDING, not DESC ('"DESC" is not allowed here'), and a
    join uses the tilde form `a~field`; `a.field` with an alias answers "Only
    one SELECT statement is allowed", which reads like a parser giving up rather
    than the syntax note it is.

    LEFT OUTER with the language in the ON: a type with no text in it is still in use, and its
    English text stands in. One clause per line, so that no line is long enough to be cut.
    """
    d, t = spec["table"], spec["text_table"]
    keys = [k for k in (spec["code"], spec["extra_key"]) if k]

    def join(alias: str, lang: str) -> list[str]:
        first, *rest = [f"{alias}~{k} = d~{k}" for k in keys] + [f"{alias}~spras = '{lang}'"]
        return [f"LEFT OUTER JOIN {t} AS {alias} ON {first}"] + [f"AND {c}" for c in rest]
    return "\n".join([
        f"SELECT d~{spec['code']}, t~{spec['text']} AS text_own, e~{spec['text']} AS text_en, COUNT(*) AS cnt",
        f"FROM {d} AS d",
        *join("t", language), *join("e", "E"),
        f"GROUP BY d~{spec['code']}, t~{spec['text']}, e~{spec['text']}",
        "ORDER BY cnt DESCENDING"])


def merge_types(rows: list) -> list[dict]:
    """One entry per code and shown text from (code, own text, English text, count) rows."""
    out: dict[tuple[str, str], int] = {}
    for r in rows:
        if len(r) < 4:
            continue
        code = str(r[0] or "").strip()
        if not code:
            continue
        text = str(r[1] or "").strip() or str(r[2] or "").strip()
        out[(code, text)] = out.get((code, text), 0) + int(str(r[3]).strip() or 0)
    return [{"code": c, "text": t, "count": n} for (c, t), n in sorted(out.items(), key=lambda kv: -kv[1])]


class ReadOnlyHttpClient:
    """Yerel ADT kapısı (8787) — yalnızca standart kütüphane.

    Adı "read-only" ama kapının ardında hangi motorun durduğu role ve sisteme
    göre değişiyor: teknik danışman + DEV'de tam motor (`sap-adt`), aksi hâlde
    sarmalayıcı (`sap-adt-readonly`). Bu script'in umurunda değil — ikisi de
    `adt_sql`'i aynı adreste, aynı gövdeyle sunuyor.

    Kurucusu `/health`'i çağırıyor: sunucu ayakta değilse hata, ilk SQL'de
    değil BURADA çıksın. Aksi hâlde her belge türü için ayrı bir bağlantı
    hatası basılır ve tarama "kısmen boş" görünür.
    """

    def __init__(self, base: str, timeout: float = 120.0) -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.token = (os.environ.get("ABAP_HTTP_TOKEN") or os.environ.get("ADT_RO_TOKEN") or "").strip()
        health = self._call("GET", "/health", None)
        if not health.get("ok"):
            raise RuntimeError(f"/health: {health}")
        # Tablo okuma kararı sunucunun: araç listesinde yoksa kapalı.
        self.serves_sql = "adt_sql" in [str(t) for t in health.get("tools") or []]

    def run_sql_query(self, query: str, max_rows: int) -> dict:
        """Yukarı akışın motor istemcisiyle aynı yüz (2026-12-28 kit: `scan_hr` bunu çağırıyor)."""
        res = self.sql(query, max_rows)
        return {"columns": res.get("columns") or [], "data": res.get("rows") or res.get("data") or []}

    def sql(self, query: str, max_rows: int) -> dict:
        res = self._call("POST", "/tool/adt_sql", {"query": query, "max_rows": max_rows})
        if res.get("error") == "unknown_tool":
            # adt_sql izin listesinde ama ADT_RO_ALLOW_SQL kapalıyken sunulmuyor.
            raise RuntimeError("adt_sql bu sunucuda açık değil (ADT_RO_ALLOW_SQL).")
        if not res.get("ok", True):
            raise RuntimeError(res.get("message") or res.get("error") or "adt_sql failed")
        return res

    def _call(self, method: str, path: str, payload: dict | None) -> dict:
        import urllib.error
        import urllib.request

        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            # 404 = bilinmeyen/yazma aracı. Gövde JSON, sebebi orada yazıyor.
            body = exc.read().decode("utf-8", "replace")
        try:
            return json.loads(body)
        except ValueError:
            return {"ok": False, "error": "bad_response", "message": body[:300]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--module", required=True, choices=sorted(ALL_MODULES),
                    help="SAP module to scan (HR: PA actions and payroll areas, PT absences, "
                         "attendances and quotas, PY wage types in IT0014/IT0015, TV expense types)")
    ap.add_argument("--language", default="T",
                    help="description language key (default T = Turkish; E for English)")
    ap.add_argument("--max-types", type=int, default=200,
                    help="row cap per document kind (default 200)")
    ap.add_argument("--json", help="also write the result to this JSON file")
    ap.add_argument("--cwd", help="(NTT Studio: yok sayılır — oturum sunucuda)")
    ap.add_argument("--server", default=(os.environ.get("ADT_RO_URL") or os.environ.get("ABAP_HTTP_URL") or "http://127.0.0.1:8787"),
                    help="read-only ADT HTTP gate (default http://127.0.0.1:8787)")
    args = ap.parse_args()

    # NTT Studio uyarlaması: motoru import ETMİYORUZ, HTTP kapısına konuşuyoruz.
    # Yukarı akış burada `../../sap-adt/scripts`'i `sys.path`'e ekliyor. O yol bu
    # dağıtımda ASLA çözülmüyor: her üç ADT skill'i de projeye `scripts/` olmadan
    # kopyalanıyor (`excludeDirs`), motor `resources/sap-toolkit` altında kalıyor
    # ve sunucuyu oradan launcher başlatıyor. Kurulu ağaçta import edilse bile
    # yanlış olurdu — SAP oturumu sunucuda tek ve kalıcı; her script çağrısında
    # ayrı bir oturum açmak o tekliği bozar.
    try:
        client = ReadOnlyHttpClient(args.server)
    except Exception as exc:
        print("[FAIL] Read-only ADT sunucusuna ulaşılamadı.")
        print(f"[ERROR] {type(exc).__name__}: {exc}")
        print(f"[INFO] Beklenen adres: {args.server}")
        print("[INFO] Sunucuyu NTT Studio başlatır; SAP bağlantısı kurulu mu diye bak.")
        return 1
    if not client.serves_sql:
        print("[FAIL] adt_sql bu sunucuda açık değil.")
        print("[INFO] Bu tarama iş tablolarını okuyor. Açıp açmamak sunucunun")
        print("       kararı (ADT_RO_ALLOW_SQL); bu script onu kendisi veremez.")
        return 2

    out = {"module": args.module, "language": args.language, "kinds": []}
    for spec in ALL_MODULES[args.module]:
        try:
            if args.module in HR_MODULES:
                types = scan_hr(client, spec, args.language, args.max_types)
            else:
                res = client.run_sql_query(build_query(spec, args.language), args.max_types)
                types = merge_types((res or {}).get("data") or [])
        except Exception as exc:
            print(f"[WARN] {spec['what']} ({spec['table']}): {exc}")
            out["kinds"].append({**spec, "error": str(exc)[:300], "types": []})
            continue
        out["kinds"].append({"what": spec["what"], "table": spec["table"],
                             "code_field": spec["code"], "types": types})
        print(f"\n{spec['what']}  ({spec['table']}.{spec['code']})  "
              f"{len(types)} document type(s) in use")
        for t in types:
            print(f"   {t['code']:<8} {t['text'][:38]:<40} {t['count']:>8,}")

    total = sum(len(k.get("types") or []) for k in out["kinds"])
    print(f"\n{total} document type(s) across {len(out['kinds'])} document kind(s).")
    print("That number is the FLOOR for scenario count: one scenario per type, "
          "at minimum.")

    if args.json:
        Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
        print(f"written: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
