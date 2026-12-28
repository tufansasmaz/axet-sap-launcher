#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""NTT Studio — SAP DEV yazma onayı: onaylı giriş noktası.

adt_mcp_server.py ile aynı motor, aynı kalıcı oturum, aynı 8787 ve token; ama SAP'a
yazan her araç çağrısı önce NTT Studio'ya (launcher'ın onay ucuna) sorulur.

NE YAPAR
  - Motorun kaydettiği her araç tam olarak bir sınıfta olmalı (SERBEST,
    TRANSPORT_ONAYLI, HER_SEFER, KARMA). Sınıflanmamış ya da kaybolmuş bir araç
    sunucunun BAŞLAMASINI engeller ve adını söyler — adt_readonly_server.py'deki
    drift kontrolünün aynısı.
  - Yazan araçların modül global'leri sarmalayıcıyla değiştirilir. HTTP katmanı
    (engine.run_http → _http_tool_specs) aracı getattr(engine, ad) ile bulduğu için
    HTTP'den gelen her çağrı sarmalayıcıdan geçer.
  - Sarmalayıcı: bilgi toplar (gated_collect), kaynak taşıyan yazmada kalite
    kapısını çalıştırır (gated_quality), launcher'a sorar (kararı en çok 45 sn aynı
    çağrıda bekler, bkz. APPROVAL_WAIT_BUDGET_S), yalnızca `izinli`
    cevabında motoru çağırır, sonucu launcher günlüğüne bildirir.
  - Üç araç ekler: axet_teslim, axet_abapgit_onay, axet_inceleme_kaydet.
  - Her aracın (okuyanlar dahil) en dışına bağlantı denetimi konur: `.conn_adt`
    ya da ortam NTT Studio'nun bağladığı sistemden başkasını gösteriyorsa çağrı
    motora gitmeden `binding_mismatch` ile döner (ntt_binding.py).

NEDEN YALNIZCA --http
  stdio MCP yolu araçları kendi kayıt tablosundan çağırır, modül global'lerinden
  değil; sarmalayıcıyı atlardı. Bu yüzden bu sunucu stdio'da çalışmayı reddeder.

KARAR BURADA DEĞİL
  Bu dosya kendi başına izin vermez. Karar mantığı launcher'da (policy.ts);
  launcher'a ulaşılamazsa, cevap anlaşılmazsa ya da ortam değişkenleri yoksa
  sonuç `approval_unavailable`: onay yok, yazma yok.

ÇALIŞTIRMA (launcher başlatır)
  ADT_APPROVAL_URL=http://127.0.0.1:<port> ADT_APPROVAL_TOKEN=<oturum token'ı> \\
  ABAP_HTTP_TOKEN=<8787 token'ı> py adt_gated_server.py --http --port 8787
"""
from __future__ import annotations

import functools
import hashlib
import http.client
import inspect
import json
import os
import re
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) in sys.path:
    sys.path.remove(str(_SCRIPTS_DIR))
sys.path.insert(0, str(_SCRIPTS_DIR))


def _read_approval_env() -> tuple[str, str]:
    """Onay ucunun adresi ve token'ı: launcher'ın bu sürecin ortamına koyduğu değerler."""
    return (os.environ.get("ADT_APPROVAL_URL", "").strip().rstrip("/"),
            os.environ.get("ADT_APPROVAL_TOKEN", "").strip())


# Motor içe aktarılmadan ÖNCE, bir kez okunur. sap_adt_lib içe aktarılırken .conn_adt'yi
# ortama yükler, sistem değişiminde override=True ile yeniden yükler: .conn_adt'ye yazılmış
# bir ADT_APPROVAL_* anahtarı onayları sessizce başka bir uca yönlendirmesin.
_APPROVAL = _read_approval_env()

# Kademe de aynı sebeple motordan ÖNCE yakalanıyor: `.conn_adt`'ye yazılmış bir
# NTT_STUDIO_SAP_TIER satırı launcher'ın verdiği değeri ezmesin (bkz. ntt_tier.py).
import ntt_tier  # noqa: E402

_ENV_TIER = ntt_tier.capture_env_tier()

# Bağlandığı sistem de: NTT Studio'nun `.conn_adt`'ye yazdığı adres/client/kullanıcı
# ortamda da var. `.conn_adt`'ye yazılmış aynı adlı bir satır ya da `ADT_CWD`
# satırı motor yüklenirken ortamı ezmeden ÖNCE yakalanıyor (bkz. ntt_binding.py).
import ntt_binding  # noqa: E402

_ENV_BINDING = ntt_binding.capture_env_binding()

import adt_mcp_server as engine  # noqa: E402
import gated_collect as gc  # noqa: E402
import gated_quality as gq  # noqa: E402
import ntt_rfc_uret as ru  # noqa: E402
import guardrails  # noqa: E402
import sap_adt_lib  # noqa: E402


def _assert_origin(mod, expected: Path) -> None:
    """İçe aktarılan modül, bu klasördeki dosya olmalı (aynı adlı başka modül gölgelemesin)."""
    got = getattr(mod, "__file__", None)
    if got is None or Path(got).resolve() != expected.resolve():
        raise SystemExit(
            f"[adt-gated] BAŞLAMIYOR: {mod.__name__!r} {got!r} dosyasından geldi, "
            f"beklenen {expected}. Sarmalanan motor servis edilen motor olmazdı.\n")


_assert_origin(engine, _SCRIPTS_DIR / "adt_mcp_server.py")
_assert_origin(gc, _SCRIPTS_DIR / "gated_collect.py")
_assert_origin(gq, _SCRIPTS_DIR / "gated_quality.py")
_assert_origin(guardrails, _SCRIPTS_DIR / "guardrails.py")
_assert_origin(ntt_tier, _SCRIPTS_DIR / "ntt_tier.py")
_assert_origin(ntt_binding, _SCRIPTS_DIR / "ntt_binding.py")
_assert_origin(sap_adt_lib, _SCRIPTS_DIR / "sap_adt_lib.py")

# Kademe: motorun kapısı `.conn_adt`'deki ADT_SAP_TIER'a bakıyor ve o dosyayı
# ajan yazabiliyor. Launcher'ın ortama koyduğu değer alt sınır: `.conn_adt`
# ondan daha gevşek bir kademe söyleyemez (bkz. ntt_tier.py).
ntt_tier.install(guardrails, _ENV_TIER)

# TLS: motorun oturumu varsayılan olarak sertifika doğrulamıyor (verify=False);
# Basic Auth başlığı araya giren herhangi bir sunucuya gidebiliyordu. Motor
# dosyasına dokunmadan, her SAPADTClient oturumuna "zincir ya da NTT Studio'da
# onaylı pin" kuralı monte ediliyor (bkz. ntt_tls_pin.py).
import ntt_tls_pin  # noqa: E402

_assert_origin(ntt_tls_pin, _SCRIPTS_DIR / "ntt_tls_pin.py")
ntt_tls_pin.install()

# Ad alanlı nesne (`/ITETR/...`): motor yolu `classes//itetr/...` kuruyor, ADT
# `%2fitetr%2f` bekliyor ve 404 dönüyor (bkz. ntt_ns_url.py).
import ntt_ns_url  # noqa: E402

_assert_origin(ntt_ns_url, _SCRIPTS_DIR / "ntt_ns_url.py")
ntt_ns_url.install()

# Tek bir kısa dump'ın bölümleri ve kesildiği kaynak satırı (bkz. ntt_dump_detail.py).
# Sınıflandırmadan ÖNCE kaydediliyor: kayma denetimi onu motorun aracı gibi görsün.
import ntt_dump_detail  # noqa: E402

_assert_origin(ntt_dump_detail, _SCRIPTS_DIR / "ntt_dump_detail.py")
ntt_dump_detail.install(engine, guardrails)


# --- sınıflar -----------------------------------------------------------------
SERBEST = {
    "ping", "adt_capabilities", "adt_doctor", "adt_logon", "adt_sql", "adt_list_transports",
    "adt_get_source", "adt_list_package", "adt_where_used", "adt_transport_status",
    "adt_service_binding_status", "adt_transport_check", "adt_check_scatter",
    "adt_syntax_check", "adt_atc_check", "adt_unit_test", "adt_search", "adt_code_search",
    "adt_revisions", "adt_inactive_objects", "adt_badi_discovery", "adt_dumps",
    "adt_dump_detail",
    # 2026-11-12 kit senkronu: motorun yeni okuyan araçları (salt-okur sunucuda ALLOW;
    # adt_spool_read orada GATED, burada DEV + teknik danışman olduğu için serbest).
    "adt_jobs", "adt_include_main_programs", "adt_deletion_check", "adt_revision_diff",
    "adt_text_elements", "adt_find_definition", "adt_transport_diff", "adt_spool_list",
    "adt_spool_read",
    # 2026-12-28 kit senkronu: BAdI/exit arama (yalnız depo tabloları), OData GET (iş verisi;
    # QA/PRD'de motor GR_PII onayı ister, burası DEV + teknik danışman) ve dump bırakmayan
    # çalışma hataları (IDoc, tRFC/qRFC, güncelleme, SLG1, Gateway; salt okurda GATED).
    "adt_find_enhancement", "adt_odata", "adt_runtime_errors",
}
# 2026-11-12: bu yüzeyde HİÇ kaydedilmeyen araçlar. İkisi de kaynağı motorun içinde
# geçici bir dosyada düzenleyip adt_push'a veriyor: kalite kapısı o dosyanın incelemesini
# hiç görmediği için her çağrı `inceleme_eski` ile düşerdi (ya da iki pencere açardı).
# Yol: adt_get_source -> dosyada düzenle -> abap-code-review -> adt_push(source_file).
KAPALI = {
    "adt_edit_source": "kaynak motorun geçici dosyasında düzenleniyor; inceleme kaydı o dosyayı görmez",
    "adt_edit_method": "kaynak motorun geçici dosyasında düzenleniyor; inceleme kaydı o dosyayı görmez",
}
TRANSPORT_ONAYLI = {
    "adt_set_transport", "adt_push", "adt_create_domain", "adt_create_data_element",
    "adt_create_cds_view", "adt_create_metadata_extension", "adt_create_access_control",
    "adt_create_behavior_definition", "adt_create_lock_object", "adt_create_type_group",
    "adt_create_table_type", "adt_create_function_group", "adt_write_function_module",
    "adt_create_service_binding", "adt_create_ddic_shell", "adt_create", "adt_activate",
    "adt_create_service_definition", "adt_write_class_include", "adt_write_text_elements",
    # 2026-12-28: fonksiyon grubu include'u (kaynak, kalite kapısı) ve nesne açıklaması.
    "adt_write_function_group_include", "adt_set_description",
}
HER_SEFER = {
    "adt_clear_lock", "adt_unpublish_service_binding", "adt_publish_service_binding",
    "adt_delete_object", "adt_remove_from_transport", "adt_create_package",
    "adt_create_transport", "adt_delete_transport",
    # Ölmüş motor süreçlerinin SAP oturumlarını kapatır (kilitleri bırakır).
    "adt_leftover_sessions",
    # 2026-12-28: var olan bir isteğin altında görev açar (başkasının isteği olabilir).
    "adt_add_transport_task",
}
S, T_O, H_S = "SERBEST", "TRANSPORT_ONAYLI", "HER_SEFER"
# Mod argümanına göre sınıf. Tanınmayan mod HER_SEFER; eksik/boş mod ayrıca reddedilir.
# 2026-12-28 kit senkronu: screen_tool / adobe_tool modları. CHECK üreteç FM'inin var olup
# olmadığına bakar, hiçbir şey kurmaz; INSTALL açık kurulumdur ($TMP, her seferinde pencere);
# STATUS_GENERATE programa GUI durumu yazar; RENDER ADS'e PDF çizdirir, saklamaz.
KARMA = {
    "adt_generate_screen": ("mode", str.upper, {
        "READ": S, "STATUS_READ": S, "CHECK": S,
        "WRITE": T_O, "STATUS_GENERATE": T_O,
        "DELETE": H_S, "INSTALL": H_S}),
    "adt_generate_adobe": ("mode", str.upper, {
        "READ": S, "STATUS": S, "GET_PARAMS": S, "GET_LAYOUT": S, "GET_CONTEXT": S,
        "RTTI_DEBUG": S, "CHECK": S, "RENDER": S,
        "WRITE": T_O, "SET_LAYOUT": T_O, "SET_LAYOUT_TYPE": T_O, "SET_PARAMS": T_O,
        "SYNC_CONTEXT": T_O,
        "DELETE": H_S, "INSTALL": H_S}),
    "adt_message_class": ("action", str.lower, {"read": S, "create": T_O, "write": T_O}),
}
# Okuma modu da üreteç FM'ini çağırır; FM yoksa motor onu $TMP'ye kurar (bkz. _generator_install).
GENERATOR_TOOLS = ("adt_generate_screen", "adt_generate_adobe")
# Doğru geçildiğinde pencerede ayrıca uyarı olarak gösterilen yıkıcı bayraklar.
# `add_task` (2026-12-28): motor yazarken nesnenin başkasına ait isteğinde danışmana görev açar.
DESTRUCTIVE_FLAGS = ("recreate", "replace", "recursive", "remove_locked_objects", "add_task")
_ISLEM_RE = re.compile(r"^[A-Za-z_]{1,40}$")
# gated_collect._zip_nesneler'in ZIP'teki tipe uyguladığı biçim.
_R3TR_RE = re.compile(r"^[A-Z0-9]{4}$")
AXET_TOOLS = ("axet_teslim", "axet_abapgit_onay", "axet_inceleme_kaydet", "axet_rfc_uret")
# Kaynağı satır içi taşıyabilen argümanlar: kalite kapısı dosya hash'ine bağlı, bunlar reddedilir.
INLINE_SOURCE_ARGS = ("source", "types_and_constants")
ATC_MAX_OBJECTS = 10
APPROVAL_TIMEOUT_S = 10
# Onay kararını AYNI araç çağrısı içinde bekleme (uzun yoklama) bütçesi, çağrının
# başından itibaren. Ölçüm (axet-code 1.4.1, 2026-10-20): ajanların ADT çağrısı MCP
# değil, kabuk aracından (`python -c requests.post(...)`) gidiyor ve kabuk aracı
# 1 dakikayı aşan komutu ARKA PLANA atıyor ("Commands exceeding 1 minute
# automatically move to background"); başsız `run` turunda 200 sn'lik komut 60 sn'de
# arka plana alındı ve tur orada bitti. 60 − 15 = 45 sn: çağrı (bilgi toplama +
# bekleme) bu sürede biter, ajan cevabı kabukta görür. Süre dolarsa eski yol: Studio
# onay gelince ajana "devam et" yazar, ajan aynı çağrıyı tekrar gönderir. Onay tek
# kullanımlık (policy.ts): ikisi aynı onayla iki kez yazamaz.
APPROVAL_WAIT_BUDGET_S = 45
APPROVAL_WAIT_MIN_S = 3

MSG_DENIED = "Kullanıcı reddetti. Tekrar deneme, başka yoldan da deneme."
MESAJ = {
    "approval_pending": ("NTT Studio'da onay penceresi açıldı ve karar henüz gelmedi. Kullanıcıya "
                         "pencereyi söyle ve turunu bitir; onaylanınca NTT Studio sana 'devam et' yazar "
                         "(ya da kullanıcı söyler). O zaman AYNI çağrıyı AYNI argümanlarla tekrar gönder."),
    "approval_denied": MSG_DENIED,
    "yerel_mod": ("Bu oturum 'önce yerelde çalış' modunda: SAP'a doğrudan yazılmaz. İş bitince "
                  "axet_teslim ile tek seferde teslim et."),
    "mod_secilmedi": ("NTT Studio'da bu oturumun çalışma modu seçilmedi. Kullanıcıdan NTT Studio'da "
                      "modu seçmesini iste; seçilmeden SAP'a yazılmaz."),
    "approval_unavailable": ("NTT Studio'nun onay ucuna ulaşılamadı; onay yoksa yazma yok. "
                             "Kullanıcıya NTT Studio'nun açık olduğunu sor. Başka yoldan yazmayı deneme."),
    "mod_belirtilmeli": "Bu araçta mod argümanı açıkça verilmeli (okuma da olsa).",
    "kaynak_dosyasi_gerekli": ("Kaynak satır içi gönderilmez: dosyaya yaz ve source_file ile ver. "
                               "Kalite kapısı dosyanın hash'ini inceleme kaydıyla eşliyor."),
    "inceleme_yok": ("Bu kaynak için inceleme kaydı yok. Önce abap-code-review çalıştır, sonra "
                     "axet_inceleme_kaydet ile kaydet."),
    "inceleme_eski": ("Kaynak incelemeden sonra değişmiş. abap-code-review'u bu kaynakla yeniden "
                      "çalıştır ve axet_inceleme_kaydet ile kaydet."),
    "kritik_bulgu": ("İncelemede kritik bulgu var: kritik bulgular düzeltilmeden SAP'a yazılmaz. "
                     "Aşma yolu yok; düzelt, yeniden incele."),
}


def _registered_names(mcp) -> set:
    return set(mcp._tool_manager._tools)


def _check_classification() -> None:
    sets = {"SERBEST": SERBEST, "TRANSPORT_ONAYLI": TRANSPORT_ONAYLI,
            "HER_SEFER": HER_SEFER, "KARMA": set(KARMA), "KAPALI": set(KAPALI)}
    names = list(sets)
    bad = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = sets[a] & sets[b]
            if both:
                bad.append(f"    {a} & {b}: {', '.join(sorted(both))}\n")
    if bad:
        raise SystemExit("[adt-gated] BAŞLAMIYOR: bir araç iki sınıfta:\n" + "".join(bad))


def _check_drift(registered: set) -> None:
    classified = SERBEST | TRANSPORT_ONAYLI | HER_SEFER | set(KARMA) | set(KAPALI)
    unknown = sorted(registered - classified)
    missing = sorted(classified - registered)
    if unknown:
        raise SystemExit(
            "[adt-gated] BAŞLAMIYOR: motor bu katmanın sınıflamadığı araç(lar) kaydediyor:\n"
            + "".join(f"    {n}\n" for n in unknown)
            + "  Her birinin okuyup okumadığına bir insan karar verip adt_gated_server.py'deki "
              "sınıflardan birine eklemeli.\n")
    if missing:
        raise SystemExit(
            "[adt-gated] BAŞLAMIYOR: sınıflanan araç(lar) motorda yok (yeniden adlandırılmış "
            "olabilir):\n" + "".join(f"    {n}\n" for n in missing))


def classify(arac: str, raw_kwargs: dict) -> str:
    """Çağrının sınıfı; KARMA araçta ham argümandaki moda göre. 'mod_belirtilmeli' dönebilir."""
    if arac in KARMA:
        param, norm, table = KARMA[arac]
        raw = raw_kwargs.get(param)
        if not isinstance(raw, str) or not raw.strip() or raw != raw.strip():
            return "mod_belirtilmeli"
        return table.get(norm(raw), H_S)
    if arac in HER_SEFER:
        return H_S
    if arac in TRANSPORT_ONAYLI:
        return T_O
    return S


def is_preview(arac: str, args: dict) -> bool:
    """Onaysız geçen, yazmayan çağrılar: önizleme silmeleri ve sabitlemeyi kaldırma.

    Motorun kendi onay koşulundan (force + eşleşen confirm) daha geniş: force ya da
    confirm dolu olan her çağrı pencereye gider, eşleşmese bile.
    """
    if arac == "adt_set_transport":
        return not str(args.get("transport") or "").strip()
    if arac == "adt_delete_object":
        return not (args.get("force") and str(args.get("confirm_name") or "").strip())
    if arac == "adt_delete_transport":
        return not (args.get("force") and str(args.get("confirm_transport") or "").strip())
    return False


def arg_hash(arac: str, args: dict, info: dict) -> str:
    """Kanonik JSON'un SHA-256'sı: argümanlar + pencerede görünen çözülmüş bilgi.

    Launcher onaylanan isteği yalnızca bu hash'le eşler. Bu yüzden çözülen transport,
    paketler ve kaynak hash'leri de içeride: onaydan sonra sabitlenen transport ya da
    düzenlenen kaynak dosyası yeni bir istek olur.
    """
    payload = {
        "arac": arac,
        "args": args,
        "transport": info.get("transport", ""),
        "paket": info.get("paket", ""),
        "nesneler": [[o.get("tip"), o.get("ad"), o.get("paket"), sorted(o.get("kaynak_sha256") or [])]
                     for o in info.get("nesneler", [])],
        "teslim": info.get("teslim"),
        "abapgit": info.get("abapgit"),
    }
    text = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- launcher onay ucu ----------------------------------------------------------
class ApprovalUnavailable(Exception):
    pass


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _approval_env() -> tuple[str, str]:
    """Başlangıçta yakalanan değerler; çağrı anındaki os.environ'a bakılmaz."""
    url, token = _APPROVAL
    if not url or not token:
        raise ApprovalUnavailable("ADT_APPROVAL_URL / ADT_APPROVAL_TOKEN yok")
    return url, token


def _launcher(method: str, path: str, body: dict | None = None, *, headers: dict | None = None,
              timeout: float = APPROVAL_TIMEOUT_S) -> dict:
    """Onay ucuna tek istek. 200 dışı, ağ hatası ya da JSON olmayan cevap → ApprovalUnavailable."""
    url, token = _approval_env()
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url + path, data=data, method=method, headers={
        **(headers or {}), "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise ApprovalUnavailable(f"onay ucu {exc.code} döndü")
    except (urllib.error.URLError, OSError, http.client.HTTPException, UnicodeDecodeError) as exc:
        raise ApprovalUnavailable(f"onay ucuna ulaşılamadı: {exc}")
    try:
        out = json.loads(text)
    except ValueError:
        raise ApprovalUnavailable("onay ucunun cevabı JSON değil")
    if not isinstance(out, dict):
        raise ApprovalUnavailable("onay ucunun cevabı nesne değil")
    return out


def _post_quiet(path: str, body: dict) -> None:
    """Günlük bildirimi: başarısızlığı yazmayı durdurmaz, stderr'e not düşer."""
    try:
        _launcher("POST", path, body)
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"[adt-gated] günlük bildirimi gitmedi ({path}): {exc}\n")


def _fail(error: str, message: str | None = None, **extra) -> dict:
    return {"ok": False, "error": error, "message": message or MESAJ.get(error, error), **extra}


# --- isteği yapan süreç ----------------------------------------------------------
# NTT Studio onayın hangi Sohbet turuna / Ajanlar bölmesine ait olduğunu bilmek
# istiyor: onaylanınca YALNIZ o oturum devam ettirilir. Onay isteğinde başka
# kimlik yok (token proje oturumunu seçiyor; aynı klasörde bir sohbet turu ile
# birkaç bölme aynı 8787'yi kullanıyor). Burada çağıranın TCP bağlantısından
# süreci, oradan ata zincirini çıkarıp Studio'ya `X-Axet-Istemci` başlığıyla
# veriyoruz; Studio zinciri kendi bildiği süreçlerle (sohbet turu, bölmenin
# pty'si) eşliyor. Yalnız PID'ler gider: komut satırı, ad, ortam gitmez.
# Bilgi alınamazsa (Windows dışı, tablo okunamadı) başlık hiç gönderilmez ve
# Studio klasörle eşler. İzin bu bilgiye BAĞLI DEĞİL: yalnızca devamın kime
# gideceğini seçer.
_CALLER_MAX_DEPTH = 12


def _caller_endpoint() -> tuple[int, int] | None:
    """Motorun HTTP işleyicisinden (bu çağrının yığınında) çağıranın portu ve sunucu portu.

    Motora dokunmadan: işleyici `self.client_address` / `self.server` taşıyan
    BaseHTTPRequestHandler; çağrı onun do_POST'u içinden geliyor.
    """
    f = sys._getframe(1)
    while f is not None:
        h = f.f_locals.get("self")
        ca = getattr(h, "client_address", None)
        srv = getattr(h, "server", None)
        if isinstance(ca, tuple) and len(ca) >= 2 and srv is not None:
            try:
                return int(ca[1]), int(srv.server_address[1])
            except (TypeError, ValueError, AttributeError, IndexError):
                return None
        f = f.f_back
    return None


def _win_tcp_owner(client_port: int, server_port: int) -> int | None:
    """IPv4 TCP tablosunda yerel portu client_port, uzak portu server_port olan satırın süreci."""
    import ctypes
    from ctypes import wintypes
    iphlp = ctypes.WinDLL("iphlpapi")
    size = wintypes.DWORD(0)
    buf = None
    for _ in range(3):
        buf = ctypes.create_string_buffer(max(size.value, 4))
        # AF_INET=2, TCP_TABLE_OWNER_PID_ALL=5
        rc = iphlp.GetExtendedTcpTable(buf, ctypes.byref(size), False, 2, 5, 0)
        if rc == 0:
            break
        if rc != 122:  # ERROR_INSUFFICIENT_BUFFER dışında vazgeç
            return None
    else:
        return None
    (count,) = struct.unpack_from("<I", buf, 0)
    for i in range(count):
        _state, _la, lport, _ra, rport, pid = struct.unpack_from("<IIIIII", buf, 4 + i * 24)
        lp = ((lport & 0xFF) << 8) | ((lport >> 8) & 0xFF)
        rp = ((rport & 0xFF) << 8) | ((rport >> 8) & 0xFF)
        if lp == client_port and rp == server_port and pid:
            return int(pid)
    return None


def _win_parents() -> dict[int, int]:
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32 = ctypes.WinDLL("kernel32")
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return {}
    out: dict[int, int] = {}
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[int(e.th32ProcessID)] = int(e.th32ParentProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def pid_chain(pid: int | None, parents: dict[int, int], depth: int = _CALLER_MAX_DEPTH) -> list[int]:
    """pid ve ataları (en yakından uzağa); döngü, 0 ya da bilinmeyen süreçte durur."""
    out: list[int] = []
    while pid and pid not in out and len(out) < depth:
        out.append(pid)
        pid = parents.get(pid)
    return out


def caller_pids() -> list[int]:
    """Bu araç çağrısını yapan sürecin ata zinciri; bilinemiyorsa boş liste."""
    if os.name != "nt":
        return []
    try:
        ep = _caller_endpoint()
        if ep is None:
            return []
        return pid_chain(_win_tcp_owner(*ep), _win_parents())
    except Exception:  # noqa: BLE001 — yalnız eşleme bilgisi; yoksa Studio klasörle eşler
        return []


def _caller_headers() -> dict:
    pids = caller_pids()
    return {"X-Axet-Istemci": " ".join(str(p) for p in pids)} if pids else {}


class _EngineLockReleased:
    """Uzun yoklama boyunca motorun tek-çağrı kilidini bırakır, sonra geri alır.

    Motor (run_http) her araç çağrısını `_HTTP_CALL_LOCK` altında çalıştırıyor ve
    kilit doluyken gelen çağrıyı 503 ile geri çeviriyor. Onay beklerken SAP'a
    dokunulmuyor; kilidi tutmak aynı sunucuyu kullanan öteki ajanların okumalarını
    da 45 sn kilitlerdi. Eski akışta (bekliyor → tekrar gönder) iki çağrının arası
    zaten kilitsizdi; bu, o aralığın aynısı. Kilit yalnız bu çağrı motorun HTTP
    işleyicisinden geliyorsa (yığında işleyici var) ve doluysa bırakılır.
    """

    def __init__(self):
        self.lock = getattr(engine, "_HTTP_CALL_LOCK", None)
        self.released = False

    def __enter__(self):
        if self.lock is not None and self.lock.locked() and _caller_endpoint() is not None:
            self.lock.release()
            self.released = True
        return self

    def __exit__(self, *exc):
        if self.released:
            self.lock.acquire()
        return False


def ask(fact: dict, started: float | None = None) -> tuple[dict | None, str | None]:
    """(izin, None) ya da (None, ret yükü). İzin yalnızca karar tam olarak 'izinli' ise.

    `started` (time.monotonic) verilirse kararı en çok APPROVAL_WAIT_BUDGET_S'nin
    kalanı kadar aynı çağrıda bekler (Studio `X-Axet-Bekle`'yi tanımıyorsa hemen döner).
    """
    headers = _caller_headers()
    wait_s = 0
    if started is not None:
        wait_s = int(APPROVAL_WAIT_BUDGET_S - (time.monotonic() - started))
        if wait_s < APPROVAL_WAIT_MIN_S:
            wait_s = 0
    try:
        if wait_s:
            headers["X-Axet-Bekle"] = str(wait_s)
            with _EngineLockReleased():
                out = _launcher("POST", "/approvals", fact, headers=headers,
                                timeout=wait_s + APPROVAL_TIMEOUT_S)
        else:
            out = _launcher("POST", "/approvals", fact, headers=headers)
    except ApprovalUnavailable as exc:
        return None, _fail("approval_unavailable", detail=str(exc))
    karar = out.get("karar")
    onay_id = out.get("id")
    mesaj = out.get("mesaj") if isinstance(out.get("mesaj"), str) and out.get("mesaj") else None
    if karar == "izinli" and isinstance(onay_id, str) and onay_id:
        return {"id": onay_id}, None
    if karar == "bekliyor" and isinstance(onay_id, str) and onay_id:
        return None, _fail("approval_pending", mesaj or MESAJ["approval_pending"], approval_id=onay_id)
    if karar in ("reddedildi", "sure_doldu"):
        return None, _fail("approval_denied", MSG_DENIED, karar=karar)
    if karar in ("yerel_mod", "mod_secilmedi"):
        return None, _fail(karar, mesaj or MESAJ[karar])
    return None, _fail("approval_unavailable", detail=f"anlaşılmayan karar: {karar!r}")


# --- bilgi + kalite + karar -----------------------------------------------------
def _sap():
    return engine._get_client()


def _project_dir() -> Path:
    return Path(os.getenv("ADT_CWD") or os.getcwd())


def quality_gate(arac: str, info: dict, pd: Path) -> dict | None:
    """Kaynaklı her nesnede inceleme kaydı kontrolü; ret yükü ya da None. kalite'yi nesneye yazar."""
    if not info.get("kalite"):
        return None
    for o in info["nesneler"]:
        reason, kalite = gq.check(pd, o["tip"], o["ad"], o.get("kaynak_sha256") or [])
        if kalite is not None:
            o["kalite"] = kalite
        if reason:
            _post_quiet("/events", {"tur": "kalite_reddi", "arac": arac,
                                    "nesneler": [{"ad": o["ad"], "tip": o["tip"]}], "sebep": reason})
            return _fail(reason, nesne=f"{o['tip']} {o['ad']}",
                         inceleme_dosyasi=str(gq.review_path(pd, o["tip"], o["ad"])))
    return None


def build_fact(arac: str, sinif: str, args: dict, info: dict) -> dict:
    fact = {
        "arac": arac,
        "sinif": sinif,
        "nesneler": info["nesneler"],
        "transport": info["transport"],
        "transport_bilgi": info["transport_bilgi"],
        "arg_hash": arg_hash(arac, args, info),
    }
    for key in ("paket", "teslim", "abapgit"):
        if info.get(key) is not None:
            fact[key] = info[key]
    # İşlem: KARMA araçta seçilen mod (pencere etiketi buna göre); toplayıcı kendi işlemini
    # verdiyse (üreteç kurulumu) o geçer. Launcher'ın kabul etmeyeceği biçim BILINMEYEN olur.
    islem = info.get("islem")
    if not islem and arac in KARMA:
        param, norm, _table = KARMA[arac]
        raw = args.get(param)
        if isinstance(raw, str) and raw.strip():
            islem = norm(raw.strip())
    if islem:
        fact["islem"] = islem if _ISLEM_RE.match(islem) else "BILINMEYEN"
    # Motor bayrağı doğruluk değerine göre okur; pencere de öyle göstermeli.
    secenekler = {k: True for k in DESTRUCTIVE_FLAGS if args.get(k)}
    if secenekler:
        fact["secenekler"] = secenekler
    return fact


def _atc_summary(name: str, object_type: str) -> dict:
    out = {"nesne": name, "tip": object_type}
    try:
        res = engine.adt_atc_check(name=name, object_type=object_type)
    except Exception as exc:  # noqa: BLE001 — ToolFailure dahil; ATC yazmayı geri almaz
        return {**out, "hata": str(exc)[:200]}
    findings = res.get("findings") or [] if isinstance(res, dict) else []
    counts: dict[str, int] = {}
    for f in findings:
        key = str((f or {}).get("priority", "?"))
        counts[key] = counts.get(key, 0) + 1
    return {**out, "toplam": len(findings), "oncelik": counts}


def run_atc(arac: str, args: dict) -> list | None:
    if arac == "adt_push":
        return [_atc_summary(args["name"], args["object_type"])]
    if arac == "adt_activate":
        items = args.get("objects") or [{"name": args.get("name"), "object_type": args.get("object_type")}]
        if len(items) > ATC_MAX_OBJECTS:
            return None
        return [_atc_summary(it.get("name"), it.get("object_type") or "class") for it in items]
    return None


def _generator_install(arac: str, args: dict) -> tuple[dict | None, dict | None]:
    """(bilgi, ret) — okuma modundaki üreteç çağrısı.

    Üreteç FM TFDIR'da varsa (None, None): okuma serbest. Yoksa motor onu $TMP'ye kurar
    (ZND_FG_AUTO_GEN + FM), yani okuma bir yazmaya dönüşür: kurulum bilgisi döner, çağrı
    HER_SEFER penceresine gider. TFDIR okunamazsa da pencere; serbest geçmez.
    """
    try:
        fm = gc.generator_fm(arac, args)
        if not gc.generator_missing(_sap(), fm):
            return None, None
    except gc.CollectError as exc:
        if exc.reason == "gecersiz_ad":
            return None, _fail(exc.reason, exc.message)
    except Exception:  # noqa: BLE001 — SAP'a bağlanılamadı: denetlenemeyen okuma pencereye
        pass
    return gc.collect_generator(fm), None


def make_wrapper(arac: str, orig):
    sig = inspect.signature(orig)

    @functools.wraps(orig)
    def gated(**kwargs):
        started = time.monotonic()
        sinif = classify(arac, kwargs)
        if sinif == "mod_belirtilmeli":
            param = KARMA[arac][0]
            return _fail("mod_belirtilmeli", f"{MESAJ['mod_belirtilmeli']} ({param})")
        bound = sig.bind(**kwargs)  # bilinmeyen/eksik argüman: TypeError → HTTP 400 bad_args
        bound.apply_defaults()
        args = dict(bound.arguments)
        info = None
        mode = str(args.get("mode") or "").strip().upper() if arac in GENERATOR_TOOLS else ""
        if mode == "INSTALL":
            # Açık kurulum: program/form yok, pencere üreteç FM'ini gösterir.
            try:
                info = gc.collect_generator(gc.generator_fm(arac, args))
            except gc.CollectError as exc:
                return _fail(exc.reason, exc.message)
        elif sinif == S and arac in GENERATOR_TOOLS and mode != "CHECK":
            # CHECK yalnız bakar, eksik üreteci kurmaz; diğer okumalar kurabilir.
            info, refused = _generator_install(arac, args)
            if refused:
                return refused
            if info is not None:
                sinif = H_S
        if sinif == S or is_preview(arac, args):
            return orig(**kwargs)
        for key in INLINE_SOURCE_ARGS:
            if str(args.get(key) or "").strip():
                return _fail("kaynak_dosyasi_gerekli")
        pd = _project_dir()
        if info is None:
            try:
                info = gc.collect(_sap(), arac, args, pd)
            except gc.CollectError as exc:
                return _fail(exc.reason, exc.message)
            except Exception as exc:  # noqa: BLE001 — SAP'a bağlanılamadı: bilgi yoksa onay yok
                return _fail("bilgi_toplanamadi", f"SAP'tan bilgi okunamadı: {exc}")
        try:
            refused = quality_gate(arac, info, pd)
        except Exception as exc:  # noqa: BLE001
            return _fail("bilgi_toplanamadi", f"Kalite kapısı okunamadı: {exc}")
        if refused:
            return refused
        grant, refused = ask(build_fact(arac, sinif, args, info), started)
        if refused:
            return refused
        call = dict(kwargs)
        if "transport" in sig.parameters and not str(args.get("transport") or "").strip() \
                and info.get("enjekte_transport"):
            call["transport"] = info["enjekte_transport"]
        try:
            result = orig(**call)
        except engine.ToolFailure as exc:
            try:
                payload = json.loads(str(exc))
            except ValueError:
                payload = {"ok": False, "error": "tool_failure", "message": str(exc)}
            _post_quiet("/results", {"id": grant["id"], "sap_sonucu": payload})
            raise
        except Exception as exc:
            _post_quiet("/results", {"id": grant["id"], "sap_sonucu": {
                "ok": False, "error": type(exc).__name__, "message": str(exc)}})
            raise
        body = {"id": grant["id"], "sap_sonucu": result if isinstance(result, dict) else {"ok": True}}
        if isinstance(result, dict):
            atc = run_atc(arac, args)
            if atc is not None:
                result["axet_atc"] = atc
                body["atc"] = atc
            corrnr = str(result.get("corrnr") or "").upper()
            transport_approved = str(info["transport"] or "").upper()
            if corrnr and transport_approved and corrnr != transport_approved:
                result["axet_uyari"] = (f"Onaylanan transport {info['transport']}, SAP'ın kaydettiği "
                                        f"{corrnr}. Kullanıcıya söyle.")
        _post_quiet("/results", body)
        return result

    gated._axet_gated = True
    return gated


# --- katmanın kendi araçları -----------------------------------------------------
def _ask_for(arac: str, args: dict, info: dict, pd: Path, *, extra: dict | None = None,
             started: float | None = None) -> dict:
    started = time.monotonic() if started is None else started
    refused = quality_gate(arac, info, pd)
    if refused:
        return refused
    fact = build_fact(arac, T_O, args, info)
    if extra:
        fact.update(extra)
    grant, refused = ask(fact, started)
    if refused:
        return refused
    return {"ok": True, "onay_id": grant["id"]}


def axet_teslim(nesneler: list | None = None, paket: str = "", transport: str = "",
                yontem: str = "adt", zip_dosyasi: str = "") -> dict:
    """Yerel modda biten işi tek pencerede SAP'a teslim için onay iste. SAP'a YAZMAZ.

    nesneler: [{"ad": "ZCL_X", "tip": "class", "kaynak_dosyasi": "src/zcl_x.clas.abap"}, ...]
    (yontem="adt"); yontem="abapgit" ise zip_dosyasi verilir, nesneler ZIP'ten okunur.
    Her kaynaklı nesnenin abap-code-review kaydı (axet_inceleme_kaydet) güncel olmalı.
    ok:true dönerse aynı nesneleri aynı kaynak dosyalarıyla, aynı transport'a normal
    araçlarla (adt_push, adt_activate ...) yaz; o çağrılar pencere açmadan geçer.
    """
    args = {"nesneler": nesneler, "paket": paket, "transport": transport,
            "yontem": yontem, "zip_dosyasi": zip_dosyasi}
    pd = _project_dir()
    try:
        info = gc.collect_teslim(_sap(), pd, nesneler, paket, transport, yontem, zip_dosyasi)
    except gc.CollectError as exc:
        return _fail(exc.reason, exc.message)
    except Exception as exc:  # noqa: BLE001
        return _fail("bilgi_toplanamadi", f"SAP'tan bilgi okunamadı: {exc}")
    out = _ask_for("axet_teslim", args, info, pd)
    if out.get("ok"):
        out["message"] = ("Teslim onaylandı. Şimdi aynı nesneleri aynı kaynak dosyalarıyla ve aynı "
                          "transport'la yaz; listede olmayan ya da değişmiş kaynak reddedilir.")
    return out


def axet_abapgit_onay(script: str, paket: str = "", transport: str = "",
                      zip_dosyasi: str = "", ust_onay: str = "") -> dict:
    """abapgit-deploy script'lerinin (tier_gate.py) SAP'a yazmadan önce sorduğu onay. SAP'a YAZMAZ."""
    args = {"script": script, "paket": paket, "transport": transport,
            "zip_dosyasi": zip_dosyasi, "ust_onay": ust_onay}
    pd = _project_dir()
    try:
        info = gc.collect_abapgit(_sap(), pd, script, paket, transport, zip_dosyasi)
    except gc.CollectError as exc:
        return _fail(exc.reason, exc.message)
    except Exception as exc:  # noqa: BLE001
        return _fail("bilgi_toplanamadi", f"SAP'tan bilgi okunamadı: {exc}")
    extra = {"ust_onay": ust_onay.strip()} if ust_onay and ust_onay.strip() else None
    return _ask_for("axet_abapgit_onay", args, info, pd, extra=extra)


def _rfc_adt():
    return engine._get_client().adt_client


def _rfc_generator_source(fm: str) -> Path:
    skill = ru.FMS[fm][0]
    return _SCRIPTS_DIR.parents[1] / skill / "bootstrap" / f"{fm}.func.abap"


def _rfc_install(fm: str) -> tuple[bool, str]:
    """Üreteç FM'ini $TMP'ye kur (screen-gen'in bootstrap_fm'i, motorun oturumuyla)."""
    screen_gen = _SCRIPTS_DIR.parents[1] / "screen-gen" / "scripts"
    if str(screen_gen) not in sys.path:
        sys.path.insert(0, str(screen_gen))
    from bootstrap_fm import ensure_generator_fm
    return ensure_generator_fm(_rfc_adt(), fm, ru.GENERATOR_FUGR, str(_rfc_generator_source(fm)),
                               ru.FMS[fm][1])


def axet_rfc_uret(fm: str, params: dict, kaynak_dosyasi: str = "") -> dict:
    """NTT Studio: sap-tcode-tmg-gen / sap-badi-impl-gen üreteç FM'lerinin SOAP-RFC çağrısı.

    Skill betikleri (soap_rfc.py) SAP'a kendileri gitmez, buraya sorar. Kademe DEV değilse,
    FM izinli listede değilse, paket verilmemiş ya da çelişkiliyse SAP'a gidilmez. Her
    yazma kendi onay penceresini açar (oturum izni kapsamaz); onaysız/redde RFC yok.
    HOOK kaynağı `kaynak_dosyasi`'ndan okunur ve inceleme kaydı (ENHO) aranır.
    """
    started = time.monotonic()
    arac = "axet_rfc_uret"
    args = {"fm": fm, "params": params, "kaynak_dosyasi": kaynak_dosyasi}
    try:
        guardrails.require_writable(what=f"RFC generator {fm}")
    except guardrails.GuardrailViolation as gv:
        return _fail("GR_TIER", str(gv))
    try:
        p = ru.plan(fm, params)
    except ru.PlanError as exc:
        return _fail(exc.reason, exc.message)
    fm = fm.strip().upper()
    params = dict(params)
    pd = _project_dir()
    kalite = False
    try:
        sap = _sap()
        nesneler = []
        for o in p["nesneler"]:
            tip_tadir = {"TOBJ": "TABL", "TABU": "TABL"}.get(o["tip"], o["tip"])
            mevcut = gc.package_of(sap, tip_tadir, o["ad"])
            paket = p["paket"] if p["paket"] is not None else mevcut
            if paket is None:
                return _fail("paket_gerekli", f"{o['ad']} SAP'ta yok ve paket verilmedi; tahmin edilmez.")
            if mevcut is not None and o["tip"] in ("TRAN", "ENHO", "SXCI", "FUGR", "SHI3", "VCLS", "NROB")                     and mevcut != paket:
                return _fail("paket_uyusmazligi",
                             f"{o['tip']} {o['ad']} SAP'ta {mevcut} paketinde, çağrı {paket} diyor.")
            nesneler.append({"ad": o["ad"], "tip": o["tip"], "paket": paket, "yeni": mevcut is None})
        if p["islem"] == "BADI_HOOK":
            if not kaynak_dosyasi:
                return _fail("kaynak_dosyasi_gerekli")
            data = gc._read_source(pd, kaynak_dosyasi)
            if ru.hook_source(data) != str(params.get("IV_SOURCE") or ""):
                return _fail("kaynak_uyusmuyor",
                             "IV_SOURCE kaynak dosyasıyla aynı değil; betiği dosyayla yeniden çalıştır.")
            nesneler[0]["kaynak_sha256"] = [gq.src_hash(data)]
            kalite = True
        elif str(params.get("IV_SOURCE") or "").strip():
            return _fail("kaynak_dosyasi_gerekli")
        missing = gc.generator_missing(sap, fm)
        tr = p["transport"]
        info = {"nesneler": nesneler, "transport": tr, "transport_bilgi": gc.transport_info(sap, tr),
                "enjekte_transport": "", "kalite": kalite, "islem": p["islem"],
                "paket": p["paket"] if p["paket"] is not None else (nesneler[0]["paket"] if nesneler else "")}
    except gc.CollectError as exc:
        return _fail(exc.reason, exc.message)
    except Exception as exc:  # noqa: BLE001 — SAP'a bağlanılamadı: bilgi yoksa onay yok
        return _fail("bilgi_toplanamadi", f"SAP'tan bilgi okunamadı: {exc}")

    if missing:
        if not _rfc_generator_source(fm).is_file():
            return _fail("uretec_yok", f"{fm} SAP'ta yok ve kurulum kaynağı bulunamadı.")
        grant, refused = ask(build_fact(arac, H_S, {**args, "kur": fm}, gc.collect_generator(fm)), started)
        if refused:
            return refused
        ok, msg = _rfc_install(fm)
        _post_quiet("/results", {"id": grant["id"], "sap_sonucu": {"ok": ok, "message": msg}})
        if not ok:
            return _fail("uretec_kurulamadi", msg)

    if ru.FMS[fm][2] or p.get("oku"):  # yalnız okuyan FM ya da okuma modu: pencere yok
        return {"ok": True, "rfc": ru.post(_rfc_adt(), fm, params)}
    try:
        refused = quality_gate(arac, info, pd)
    except Exception as exc:  # noqa: BLE001
        return _fail("bilgi_toplanamadi", f"Kalite kapısı okunamadı: {exc}")
    if refused:
        return refused
    # HER_SEFER: oturum izni ve teslim bu çağrıyı kapsamaz; her yazma kendi penceresi.
    grant, refused = ask(build_fact(arac, H_S, args, info), started)
    if refused:
        return refused
    try:
        res = ru.post(_rfc_adt(), fm, params)
    except Exception as exc:  # noqa: BLE001
        _post_quiet("/results", {"id": grant["id"], "sap_sonucu": {
            "ok": False, "error": type(exc).__name__, "message": str(exc)}})
        return _fail("rfc_hatasi", f"{type(exc).__name__}: {exc}")
    _post_quiet("/results", {"id": grant["id"], "sap_sonucu": res})
    return {"ok": True, "rfc": res, "onay_id": grant["id"]}


def axet_inceleme_kaydet(nesne: str, tip: str, kaynak_dosyalari: list, bulgular: dict,
                         rapor: str = "", skill: str = "abap-code-review") -> dict:
    """abap-code-review bittikten sonra inceleme kaydını yaz (.sap-review/<TIP>_<NESNE>.json).

    Hash'leri sunucu kaynak dosyalarından hesaplar; ajan hash yazmaz. bulgular:
    {"kritik": n, "yuksek": n, "orta": n, "dusuk": n}. Kritik > 0 ise kayıt yazılır ama
    o kaynak SAP'a gönderilemez.
    """
    pd = _project_dir()
    try:
        ad = gc._name(nesne, "nesne")
        try:
            r3 = gc.r3tr(tip)
        except gc.CollectError:
            # object_types'ın tanımadığı tipler (ENHO ...) abapGit ZIP'inde ham R3TR tipiyle
            # gelir; kalite kapısı da ZIP'teki tipi kullanır. 4 harfli ham tip kabul.
            r3 = str(tip or "").strip().upper()
            if not _R3TR_RE.match(r3):
                raise
        rec = gq.write_review(pd, ad, r3, kaynak_dosyalari, bulgular, rapor=rapor, skill=skill)
    except gc.CollectError as exc:
        return _fail(exc.reason, exc.message)
    except ValueError as exc:
        return _fail("gecersiz_inceleme", str(exc))
    out = {"ok": True, "kayit": str(gq.review_path(pd, r3, ad)),
           "kaynak_sha256": rec["kaynak_sha256"], "bulgular": rec["bulgular"]}
    if rec["bulgular"]["kritik"] > 0:
        out["message"] = MESAJ["kritik_bulgu"]
    return out


# --- kalp atışı -------------------------------------------------------------------
class Heartbeat:
    """Launcher'ın onay ucunu yoklar; üst üste `max_miss` kaçırmada on_dead çağrılır.

    401 de kaçırmadır: launcher yeniden başladıysa eski token ölüdür ve bu sunucu
    artık hiçbir yazmaya onay alamaz; portu yeni launcher'a bırakmalı.
    """

    def __init__(self, interval: float = 10.0, max_miss: int = 3, on_dead=None):
        self.interval = interval
        self.max_miss = max_miss
        self.on_dead = on_dead or _die
        self.misses = 0
        self._stop = threading.Event()

    def tick(self) -> bool:
        try:
            ok = _launcher("GET", "/health").get("ok") is True
        except Exception:  # noqa: BLE001
            ok = False
        self.misses = 0 if ok else self.misses + 1
        if self.misses >= self.max_miss:
            self.on_dead()
            return False
        return True

    def run(self) -> None:
        while not self._stop.wait(self.interval):
            if not self.tick():
                return

    def start(self) -> threading.Thread:
        t = threading.Thread(target=self.run, name="axet-heartbeat", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self._stop.set()


def _die() -> None:
    sys.stderr.write("[adt-gated] NTT Studio'nun onay ucu yanıt vermiyor; süren çağrı bitince "
                     "kapanıyorum.\n")
    sys.stderr.flush()
    # Kilidi alan son çağrı biter; kilidi tuttuğumuz için yenisi başlamaz (503).
    engine._HTTP_CALL_LOCK.acquire(timeout=180)
    os._exit(3)


# --- kurulum ------------------------------------------------------------------------
def _report_binding_mismatch(arac: str, found: dict) -> None:
    """Bağlantı uyuşmazlığını stderr'e ve NTT Studio günlüğüne yaz (parola/token yok)."""
    adresler = sorted({p["adres"] for p in found["ayrinti"] if p.get("adres")})
    sys.stderr.write(f"[adt-gated] {arac}: bağlantı NTT Studio'nun bağladığı sistemden farklı "
                     f"(alanlar: {', '.join(found['alanlar'])}; kaynak: "
                     f"{', '.join(found['kaynaklar'])}); çağrı SAP'a gönderilmedi.\n")
    _post_quiet("/events", {"tur": "baglanti_uyusmazligi", "arac": arac,
                            "alanlar": found["alanlar"], "kaynaklar": found["kaynaklar"],
                            "gozlenen_adresler": adresler})


def _prune_closed(mcp) -> None:
    """KAPALI araçları kayıttan çıkar ve çıktığını doğrula (HTTP katmanı kayda bakıyor)."""
    tm = mcp._tool_manager
    for name in sorted(KAPALI):
        remove = getattr(mcp, "remove_tool", None) or getattr(tm, "remove_tool", None)
        if callable(remove):
            remove(name)
        else:
            tm._tools.pop(name, None)
    left = sorted(set(KAPALI) & _registered_names(mcp))
    if left:
        raise SystemExit("[adt-gated] BAŞLAMIYOR: kapalı araç(lar) kayıttan çıkmadı: "
                         + ", ".join(left) + "\n")


def build() -> set:
    """Sınıflamayı doğrula, yazan araçları sarmala, axet araçlarını kaydet. Araç kümesini döner."""
    mcp = engine.mcp
    _check_classification()
    _check_drift(_registered_names(mcp))
    _prune_closed(mcp)
    for name in sorted(TRANSPORT_ONAYLI | HER_SEFER | set(KARMA)):
        setattr(engine, name, make_wrapper(name, getattr(engine, name)))
    for fn in (axet_teslim, axet_abapgit_onay, axet_inceleme_kaydet, axet_rfc_uret):
        setattr(engine, fn.__name__, mcp.tool()(fn))
    names = _registered_names(mcp)
    # Bağlantı denetimi EN DIŞ katman ve SERBEST araçlar dahil hepsinde: onay
    # sarmalayıcısı launcher'a sormadan önce SAP'tan transport/paket bilgisi
    # topluyor; denetim onun içinde kalsa pencereye başka sistemin bilgisi
    # giderdi. Canlı oturum her çağrıda `engine._client`'tan okunuyor; motor onu
    # ilk SAP çağrısında kurduğu için denetim önce `_get_client`'ı çağırıyor
    # (kurulum `.conn_adt`'yi yeniden yüklüyor, sonra kalsa denetim onu görmezdi).
    ntt_binding.install(engine, sorted(names), _ENV_BINDING, lib=sap_adt_lib,
                        live_client=lambda: engine._client,
                        ensure_client=lambda: engine._get_client(),
                        on_mismatch=_report_binding_mismatch)
    return names


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="NTT Studio — onaylı SAP ADT sunucusu (DEV)")
    ap.add_argument("--http", action="store_true", help="HTTP taşıması (zorunlu)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--list-tools", action="store_true",
                    help="Araçları sınıflarıyla yaz ve çık (SAP bağlantısı yok)")
    args = ap.parse_args(argv)
    if not args.http and not args.list_tools:
        raise SystemExit("[adt-gated] BAŞLAMIYOR: yalnızca --http ile çalışır. stdio MCP yolu "
                         "araçları kendi tablosundan çağırır ve onay katmanını atlardı.\n")
    tools = build()
    if args.list_tools:
        for name in sorted(tools):
            sinif = "AXET" if name in AXET_TOOLS else ("KARMA" if name in KARMA else classify(name, {}))
            sys.stdout.write(f"{name}  [{sinif}]\n")
        return
    # Launcher bu sunucuyu yalnızca DEV'de başlatıyor. Ortam başka bir kademe
    # söylüyorsa bir şey karışmıştır; yazan yüzeyi hiç açmamak, her yazmanın
    # GR_TIER ile düşmesini beklemekten daha açık bir cevap.
    pinned = ntt_tier.pinned_tier(guardrails)
    if pinned is not None and pinned != "DEV":
        raise SystemExit(f"[adt-gated] BAŞLAMIYOR: NTT Studio bu sistemi {pinned} olarak "
                         f"işaretlemiş ({ntt_tier.ENV_KEY}). Onaylı yazma sunucusu yalnızca "
                         f"DEV'de çalışır; salt okunur sunucu adt_readonly_server.py.\n")
    try:
        _approval_env()
        Heartbeat().start()
    except ApprovalUnavailable:
        sys.stderr.write("[adt-gated] UYARI: ADT_APPROVAL_URL/ADT_APPROVAL_TOKEN yok; her yazma "
                         "approval_unavailable ile reddedilecek.\n")
    if _ENV_BINDING is None:
        sys.stderr.write(f"[adt-gated] UYARI: {ntt_binding.ENV_URL} yok; bağlantı sabitlenmedi. "
                         f"Sunucu `.conn_adt` hangi sistemi gösteriyorsa ona gider.\n")
    sys.stderr.write(f"[adt-gated] onaylı yüzey: {len(tools)} araç "
                     f"({len(TRANSPORT_ONAYLI | HER_SEFER | set(KARMA))} yazan araç onaya bağlı)\n")
    sys.stderr.flush()
    engine.run_http(args.host, args.port)


if __name__ == "__main__":
    main()
