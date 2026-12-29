#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""NTT Studio — hr_rfc.sql HTTP yolu testleri (SAP yok, ağ yok; yerel sahte sunucu).

    py -3 resources/sap-toolkit/sap-consultant/skills/hr-diagnose/scripts/test_ntt_hr_sql.py

Yakaladığı hata: SQL'in `adt_call.py`'ye (onaysız motoru kendisi başlatan dosya) dönmesi,
jetonsuz/sunucusuz çağrıda başka yoldan SAP'a gidilmesi, sunucunun reddinin başarı sayılması.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hr_rfc  # noqa: E402

SEEN = []
ANSWER = {"ok": True, "columns": ["PERNR", "ENAME"], "rows": [["00000001", "Kit Test "]]}


class H(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        SEEN.append((self.path, self.headers.get("Authorization"), json.loads(body)))
        data = json.dumps(ANSWER).encode("utf-8")
        self.send_response(200 if ANSWER.get("ok") else 403)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def main() -> int:
    global ANSWER
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["ABAP_HTTP_URL"] = f"http://127.0.0.1:{srv.server_address[1]}"
    os.environ["ABAP_HTTP_TOKEN"] = "t-test"
    fails = []
    r = hr_rfc.sql(".", "SELECT pernr, ename FROM pa0001", 5)
    if not (r["ok"] and r["rows"] == [{"PERNR": "00000001", "ENAME": "Kit Test"}]):
        fails.append(f"okuma: {r}")
    if SEEN != [("/tool/adt_sql", "Bearer t-test", {"query": "SELECT pernr, ename FROM pa0001", "max_rows": 5})]:
        fails.append(f"istek: {SEEN}")
    ANSWER = {"ok": False, "error": "guardrail_violation", "message": "GR_PII: pa0001 ..."}
    r = hr_rfc.sql(".", "SELECT * FROM pa0001", 5)
    if r["ok"] or "GR_PII" not in r["message"]:
        fails.append(f"ret başarı sayıldı: {r}")
    os.environ["ABAP_HTTP_TOKEN"] = ""
    n = len(SEEN)
    r = hr_rfc.sql(".", "SELECT 1 FROM t000", 1)
    if r["ok"] or len(SEEN) != n:
        fails.append(f"jetonsuz çağrı gitti: {r}")
    srv.shutdown()
    srv.server_close()
    os.environ["ABAP_HTTP_TOKEN"] = "t-test"
    r = hr_rfc.sql(".", "SELECT 1 FROM t000", 1)
    if r["ok"] or "did not answer" not in r["message"]:
        fails.append(f"sunucusuz: {r}")
    src = (Path(__file__).resolve().parent / "hr_rfc.py").read_text(encoding="utf-8")
    body = src[src.index("def sql("):]
    if "subprocess" in body or "adt_call.py\"" in body or "sys.executable" in body:
        fails.append("sql() hâlâ alt süreç çalıştırıyor")
    for f in fails:
        print("FAIL", f)
    print(f"{4 - len(fails) if len(fails) <= 4 else 0}/4 geçti" if not fails else f"{len(fails)} hata")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
