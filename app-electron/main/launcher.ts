import { execFile } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync, appendFileSync } from "node:fs";
import { Socket } from "node:net";
import path from "node:path";
import type { AppConfig, CertTrustPrompt, ConnectRequest, ConnectResult, SystemCredentials, SystemTier } from "../shared/types";
import {
  assessEndpointCertificate,
  discoverAdtEndpoint,
  verifyCredentials,
  verifyWithCookies,
  normalizeAdtBaseUrl,
  guessInstanceNumber
} from "./adtDiscovery";
import { buildAdtToolScript } from "./adtToolScript";
import { pinForUrl } from "./tlsPin";
import { performSamlLogin, type SamlLoginResult } from "./samlLogin";
import { saveSamlIdpOrigin } from "./store";
import { getGlobalAxetRoot, installSkillsIntoProject, skillCountForNotice, type SkillInstallResult } from "./sapToolkit";
import { startRfcBridge, stopRfcBridge } from "./rfcBridgeManager";
import { isRouterPermissionDeniedMessage } from "./sapRouter";
import { startReadonlyServer } from "./adtReadonlyServerManager";
import { appLog } from "./appLog";
import { withAgentAccess } from "./connectAgentAccess";
import { sapBindingFor, type SapBinding } from "./sapBinding";
import { closeWriteSession, openWriteSession } from "./sapWrite/server";
import { ADT_DEFAULT_PORT, RFC_DEFAULT_PORT, allocatePort, withAdtPort, setSystemAdtPort, setSystemRfcPort, upsertSystem } from "./sapSystems";
import type { Identity } from "./sapWrite/policy";
import { getEmbeddedRfcRuntime } from "./embeddedRuntime";
import { syncBriefIntoContext } from "./projectBrief";
import { mt } from "./i18n";
import { pickServerScript } from "./serverScriptPath";
import { setSystemRestarter } from "./systemSleep";
import { ADT_READONLY_TOOL_COUNT, ADT_WRITE_TOOL_COUNT } from "../shared/adtSurface";

const NOTES_MARKER = "<!-- axet-sap-launcher:notes -->";
const INVALID_CHARS = /[<>:"/\\|?*]/g;
// Windows: CON, PRN, AUX, NUL, COM1-9, COM¹-³, LPT1-9, LPT¹-³
// (uzantısız veya uzantılı: "CON.txt" da geçersiz)
const RESERVED_NAMES = /^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(\..*)?$/i;
const DEFAULT_CLOUD_CLIENT = "100";

// connectToSystem()'ın en tepe seviye ConnectResult.message'ı doğrudan
// renderer'da toast/hata metni olarak görünür — bu yüzden config.language'a
// göre iki dilde tutuluyor. allNotes/sap-context.md içeriği bu kapsamda
// DEĞİL, o hâlâ Türkçe (axet.code'un okuduğu teknik günlük, kullanıcıya
// gösterilmiyor).
function connectMsg(
  language: "tr" | "en",
  key:
    | "projectDirFailed"
    | "missingHostOrUrl"
    | "connAdtWriteFailed"
    | "contextWriteFailed"
    | "rfcBridgeVerified"
    | "rfcBridgeRunningUnverified"
    | "rfcBridgeAutoStartFailed"
    | "samlSetupNeeded"
    | "samlAutoVerified"
    | "samlAutoVerifiedSilent"
    | "verifiedOpening"
    | "verifiedButSelfTestFailed"
    | "certChanged"
    | "certUntrusted",
  params?: { error?: string; skillNote?: string; url?: string; detail?: string }
): string {
  const skillNote = params?.skillNote ?? "";
  const detail = params?.detail ?? "";
  const tr = {
    projectDirFailed: `Proje klasörü oluşturulamadı: ${params?.error}`,
    missingHostOrUrl: "Bu sistem için host veya ADT URL bilgisi eksik.",
    connAdtWriteFailed: `.conn_adt yazılamadı: ${params?.error}`,
    contextWriteFailed: `Bağlam dosyası yazılamadı: ${params?.error}`,
    rfcBridgeVerified: `Router raw HTTPS'i reddetti — RFC bridge otomatik başlatıldı ve kimlik bilgileri RFC üzerinden doğrulandı${skillNote}, sohbet açılıyor.`,
    rfcBridgeRunningUnverified: `RFC köprüsü başlatıldı${skillNote} ama kimlik doğrulanamadı (${detail}) — sohbet yine de açılıyor, ayrıntıyı sohbette sorabilirsin.`,
    rfcBridgeAutoStartFailed: `Router düz HTTPS'i reddetti, RFC köprüsü başlatılamadı (${detail})${skillNote} — sohbet yine de açılıyor, ayrıntıyı sohbette sorabilirsin.`,
    samlSetupNeeded: `Bu sistem SAML SSO gerektiriyor, otomatik giriş tamamlanamadı (${detail})${skillNote} — sohbet yine de açılıyor, ayrıntıyı sohbette sorabilirsin.`,
    samlAutoVerified: `SAML SSO girişi tamamlandı ve oturum çereziyle doğrulandı${skillNote}, sohbet açılıyor (${params?.url})`,
    samlAutoVerifiedSilent: `SAML SSO girişi arka planda kendiliğinden tamamlandı (kimlik sağlayıcı oturumun zaten açıktı) ve oturum çereziyle doğrulandı${skillNote}, sohbet açılıyor (${params?.url})`,
    verifiedOpening: `Bağlantı doğrulandı, sohbet açılıyor${skillNote} (${params?.url})`,
    // Kullanıcı için ÖNEMLİ OLAN: bağlantı çalışıyor. Bozuk olan, Python
    // olmayan makineler için duran YEDEK yol; ADT erişimi ondan geçmiyor.
    // Eski metin ("adt-tool.ps1 self-test başarısız — sap-context.md'de detay
    // var") iki dosya adı sayıp ne olduğunu söylemiyordu (kullanıcı,
    // 2026-09-07: *"sapcontext ne alaka onu anlamadım"*).
    verifiedButSelfTestFailed: `Bağlantı doğrulandı, sohbet açılıyor${skillNote} — yedek PowerShell aracı bu makinede çalışmadı, ADT erişimi bundan etkilenmiyor.`,
    certChanged: `${params?.url} sunucusunun sertifikası bu sistem için daha önce onaylanandan farklı — kimlik bilgileri gönderilmedi, onayınız bekleniyor.`,
    certUntrusted: `${params?.url} sunucusunun sertifikası doğrulanamadı — kimlik bilgileri gönderilmedi, onayınız bekleniyor.`
  };
  const en = {
    projectDirFailed: `Could not create project folder: ${params?.error}`,
    missingHostOrUrl: "Host or ADT URL information is missing for this system.",
    connAdtWriteFailed: `Failed to write .conn_adt: ${params?.error}`,
    contextWriteFailed: `Failed to write context file: ${params?.error}`,
    rfcBridgeVerified: `Router rejected raw HTTPS — RFC bridge auto-started and credentials verified over RFC${skillNote}, opening chat.`,
    rfcBridgeRunningUnverified: `RFC bridge started${skillNote} but credentials could not be verified (${detail}) — opening chat anyway, just ask in the chat for details.`,
    rfcBridgeAutoStartFailed: `Router rejected plain HTTPS, RFC bridge could not start (${detail})${skillNote} — opening chat anyway, just ask in the chat for details.`,
    samlSetupNeeded: `This system requires SAML SSO and the automatic login could not be completed (${detail})${skillNote} — opening chat anyway, just ask in the chat for details.`,
    samlAutoVerified: `SAML SSO login completed and verified with the session cookie${skillNote}, opening chat (${params?.url})`,
    samlAutoVerifiedSilent: `SAML SSO login completed in the background (your identity provider session was already open) and verified with the session cookie${skillNote}, opening chat (${params?.url})`,
    verifiedOpening: `Connection verified, opening chat${skillNote} (${params?.url})`,
    verifiedButSelfTestFailed: `Connection verified, opening chat${skillNote} — the fallback PowerShell tool did not run on this machine; ADT access is unaffected.`,
    certChanged: `The certificate of ${params?.url} differs from the one previously approved for this system — credentials were not sent, waiting for your approval.`,
    certUntrusted: `The certificate of ${params?.url} could not be verified — credentials were not sent, waiting for your approval.`
  };
  return (language === "en" ? en : tr)[key];
}

function skillNoteFor(language: "tr" | "en", count: number): string {
  return language === "en" ? `, ${count} skills installed` : `, ${count} skill kuruldu`;
}
// Proje klasörüne göreli sabit ad. `login_saml_sso.py` host'a göre değişen bir
// ad üretiyordu (`.saml_cookies_<host>.json`) ve o yüzden `.conn_adt` satırını
// da elle kopyalatmak zorundaydı. Klasör zaten sisteme özel olduğu için
// sabit ad hem yeter hem de .gitignore'a tek satırla girer.
const SAML_COOKIES_FILENAME = ".saml_cookies.json";

// sap-context.md'nin SAML durumunu anlatabilmesi için gereken bilgi. Tek bir
// boolean yetmiyordu: artık üç ayrı sonuç var (SAML değil / SAML + giriş
// başarılı / SAML + giriş tutmadı) ve ajanın hangisinde olduğunu bilmesi
// gerekiyor — "önce şu adımı yap" ile "hiçbir şey yapma, bağlısın" arasındaki
// fark bu.
interface SamlContextInfo {
  system: boolean;
  verified: boolean;
  interactive: boolean;
  failureDetail: string;
}

interface RfcBridgeConfig {
  ashost: string;
  sysnr: string;
  saprouter: string;
  bridgePort: number;
}

// Gerçek tespit mantığı sapRouter.ts'te (isRouterPermissionDeniedMessage) —
// orası tek doğruluk kaynağı: -94/NIEROUT_PERM_DENIED VE router metninde
// "permission denied" geçen ama farklı bir return_code (canlı bulgu: -93)
// dönen sistemleri de kapsıyor, kod numarasına göre kırılgan bir kontrol
// burada tekrarlanmıyor.
const isRouterPermissionDenied = isRouterPermissionDeniedMessage;

// bridgeVerify.message artık adt_rfc_bridge.py'nin 502 gövdesindeki gerçek
// pyrfc/RFC istisna metnini de içeriyor (bkz. adtDiscovery.ts
// unexpectedStatusMessage) — bu, RFC bridge ayakta ama SAP'a gerçek RFC
// bağlantısı kuramadığında (Basis'in saprouttab'ında RFC/gateway trafiği
// için de ayrı bir izin satırı gerekebilir, raw HTTPS izni RFC'yi
// kapsamıyor) kök sebebi tahmin etmek zorunda kalmadan doğrudan gösteriyor.
// Burada yaygın kalıpları tanıyıp elle teşhis yapmadan aynı sonuca (Basis/
// saprouttab RFC izni mi, ağ/parametre hatası mı, yoksa RFC logon hatası mı)
// otomatik ulaşan kısa bir not ekliyoruz.
function describeRfcEndpointFailure(message: string): string {
  if (/NIEROUT_PERM_DENIED|route permission denied/i.test(message)) {
    return mt("launcher.rfcRouteDeniedHint");
  }
  // "Zaman aşımı"/"Timed out" burada AYRI ve ÖNCELİKLİ bir dal — bu router'ın
  // NI_RTERR ile AÇIKÇA reddettiği (-94/-93, üstteki dal) durumdan farklı:
  // paket sessizce DÜŞÜRÜLÜYOR (ne kabul ne ret), bu genelde router'ın DIAG
  // (32<instance no>, örn. 3200) için izin verdiği ama RFC/CPIC istemcisinin
  // GERÇEKTE bağlandığı GATEWAY portu (33<instance no>, örn. 3300 — DIAG'dan
  // FARKLI bir port) için hiç izin VERMEDİĞİ bir durumun işaretidir — router
  // bu porta ait bir kural bulamayıp paketi TCP/firewall seviyesinde
  // sessizce yutuyor olabilir (yanıt yok, ne NI_PONG ne NI_RTERR). Eskiden bu
  // dal sadece İngilizce "timed? ?out" arıyordu, launcher varsayılan dili
  // Türkçe ("Zaman aşımı") olduğu için bu bulgu (müşteri D/SID-D canlı test)
  // hiçbir zaman tetiklenmiyordu — kullanıcı "Zaman aşımı" mesajını hiçbir
  // ek açıklama/yönlendirme olmadan görüyordu.
  // Kalıp artık İngilizce karşılığını da tanıyor. Mesajın kendisi çevrildiği
  // için tek dile bakan bir kontrol, arayüz İngilizce'yken bu ÖZEL (gateway
  // portu) dalı hiç tetiklemez ve aşağıdaki genel dala düşerdi — üstteki notta
  // anlatılan hatanın aynısı, yalnızca ters yönde.
  if (/zaman aşımı|timed? ?out|WSAETIMEDOUT/i.test(message)) {
    return mt("launcher.rfcTimeoutHint");
  }
  if (/RFC_COMMUNICATION_FAILURE|partner.*not reached|connection refused|econnrefused|timed? ?out|WSAETIMEDOUT/i.test(message)) {
    return mt("launcher.rfcCommFailureHint");
  }
  if (/logon (failed|denied)|name or password is incorrect|user.*locked/i.test(message)) {
    return mt("launcher.rfcLogonRejectedHint");
  }
  return "";
}

// Ham TCP connect denemesi (HTTP/TLS YOK) — sadece "bu portta bir dinleyici
// var mı" sorusuna cevap arıyor. Router'sız sistemlerde tüm ADT/HTTPS
// portları ağ/firewall seviyesinde tamamen engelliyken bile SAP'ın kendi
// native gateway portu (DIAG portu + 100, SAP'ın kendi 32xx/33xx kuralı)
// açık kalabiliyor — canlı kanıt: Eclipse ADT'nin "SAP GUI connection"
// tabanlı projeleri HTTPS yerine tam olarak bu porttan (netstat ile
// doğrulandı) RFC/SADT_REST_RFC_ENDPOINT üzerinden bağlanıyor. Bu fonksiyon
// o kararı (RFC bridge'i denemeye değer mi) vermek için kullanılıyor.
function probeTcpPort(host: string, port: number, timeoutMs = 3000): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = new Socket();
    let settled = false;
    const finish = (ok: boolean) => {
      if (settled) return;
      settled = true;
      socket.destroy();
      resolve(ok);
    };
    socket.setTimeout(timeoutMs);
    socket.once("connect", () => finish(true));
    socket.once("timeout", () => finish(false));
    socket.once("error", () => finish(false));
    socket.connect(port, host);
  });
}

interface RfcBridgeOutcome {
  started: boolean;
  verified: boolean;
  credentialsInvalid: boolean;
  detailNote: string;
  verifyMessage: string;
}

// Router -94/NIEROUT_PERM_DENIED tespit edilince kullanıcıya elle
// "py adt_rfc_bridge.py --port ..." çalıştırmasını söylemek yerine launcher
// bunu kendisi yapar: proje klasörüne kopyalanan adt_rfc_bridge.py'yi spawn
// eder (rfcBridgeManager.ts), /health ile ayakta olduğunu doğrular, sonra
// bridge üzerinden GERÇEK bir kimlik doğrulama isteği (verifyCredentials,
// http://127.0.0.1:<port>) atarak RFC/router zincirinin uçtan uca çalıştığını
// kanıtlar — müşteri E sisteminde elle izlenen adımların (bkz. PROJE-BILGI.md)
// otomatikleştirilmiş hali.
async function attemptRfcBridgeAutoStart(
  skillInstall: SkillInstallResult,
  projectDir: string,
  rfcBridge: RfcBridgeConfig,
  credentials: SystemCredentials,
  pythonPath: string,
  language: "tr" | "en",
  sapnwrfcHome?: string
): Promise<RfcBridgeOutcome> {
  // Yukarı akış 2026-09'da bu script'i `sap-adt-readonly`'den `sap-adt-router-bridge`
  // skill'ine taşıdı (ADT motoru üçe bölündü). Eski yol artık hiçbir kurulumda yok.
  const scriptRel = ["sap-adt-router-bridge", "scripts", "adt_rfc_bridge.py"];
  const scriptPath = pickServerScript(projectDir, skillInstall.toolkitRoot, scriptRel);

  if (!scriptPath) {
    return {
      started: false,
      verified: false,
      credentialsInvalid: false,
      verifyMessage: "",
      detailNote: mt("launcher.rfcScriptMissing")
    };
  }

  const startResult = await startRfcBridge({ projectDir, scriptPath, pythonPath, bridgePort: rfcBridge.bridgePort, sapnwrfcHome });
  if (!startResult.ok) {
    return {
      started: false,
      verified: false,
      credentialsInvalid: false,
      verifyMessage: "",
      detailNote: mt("launcher.rfcStartFailed", { detail: startResult.message })
    };
  }

  const bridgeUrl = `http://127.0.0.1:${rfcBridge.bridgePort}`;
  // 20s'ten 45s'e çıkarıldı — SAProuter üzerinden ilk RFC bağlantısının
  // açılması (pyrfc.Connection(), TCP connect + native NI_ROUTE + RFC logon)
  // düz HTTPS'ten belirgin şekilde daha uzun sürebiliyor (canlı bulgu:
  // müşteri D/SID-D). Eski 20s'lik süre, bağlantı aslında yavaş-ama-çalışır
  // durumdayken bile bizim tarafımızda erken "Zaman aşımı" üretebiliyordu —
  // bu da adt_rfc_bridge.py'deki tek global lock'un ARKASINDA sıraya giren
  // sıradaki isteğin de aynı yanıltıcı sonucu almasına yol açıyordu (bkz.
  // adt_rfc_bridge.py _ensure_connection() lock timeout notu).
  const bridgeVerify = await verifyCredentials(bridgeUrl, credentials.username, credentials.password, credentials.client, 45000, undefined, language);

  if (bridgeVerify.ok) {
    return {
      started: true,
      verified: true,
      credentialsInvalid: false,
      verifyMessage: bridgeVerify.message,
      detailNote: mt("launcher.rfcStartedVerified", { url: bridgeUrl })
    };
  }
  if (bridgeVerify.status === 401) {
    return {
      started: true,
      verified: false,
      credentialsInvalid: true,
      verifyMessage: bridgeVerify.message,
      detailNote: mt("launcher.rfcStartedAuthFailed", { url: bridgeUrl, detail: bridgeVerify.message })
    };
  }
  return {
    started: true,
    verified: false,
    credentialsInvalid: false,
    verifyMessage: bridgeVerify.message,
    detailNote: mt("launcher.rfcStartedUnverified", {
      url: bridgeUrl,
      detail: bridgeVerify.message,
      hint: describeRfcEndpointFailure(bridgeVerify.message) ? ` ${describeRfcEndpointFailure(bridgeVerify.message)}` : ""
    })
  };
}

interface ReadonlyServerOutcome {
  started: boolean;
  /** Sunucunun (ya da denenen) portu — sistem başına (sapSystems.ts). */
  port: number;
  alreadyRunning: boolean;
  detailNote: string;
  /** Başlatılamadıysa kullanıcıya gösterilecek sebep (bağlantı sonucu ve rozet için). */
  failure?: string;
}

// `.conn_adt` yazıldıktan (ve varsa RFC bridge ayağa kalktıktan) SONRA
// çağrılır — router'lı VEYA router'sız HER başarılı bağlantıda ADT skill'inin
// arka planındaki gerçek Python sunucusunu (port 8787) launcher kendisi
// başlatır. Önceden kullanıcı/agent her bağlanışta terminalde elle
// "ADT_CWD=$(pwd) py <sunucu>.py --http --port 8787" çalıştırmak zorundaydı
// (bkz. sap-context.md "Yöntem 1")
// — artık RFC bridge otomatik başlatmasıyla (attemptRfcBridgeAutoStart)
// birebir aynı desenle, sohbet açıldığında sunucu zaten canlıdır.
// Bu sunucu pyrfc/SAP NW RFC SDK gerektirmediği için gömülü RFC runtime'ı
// KULLANILMIYOR — sistemdeki "py" çalıştırıcısı kullanılıyor (mevcut elle
// kurulum dokümantasyonuyla aynı varsayım; requests/mcp/python-dotenv
// kurulu olmalı, bkz. sap-toolkit/requirements.txt).
// HANGİ SUNUCU — hem tier'a hem ROLE göre.
//
// Karar burada verilmiyor, `skillInstall.adtWriteSurface`'ten OKUNUYOR: aynı
// karar skill listesini de üretiyor (planSkills), böylece ikisi ayrışamıyor.
// Bir zamanlar bu fonksiyon yalnızca tier'a bakıyordu ve sonucu şuydu: modül
// danışmanı DEV'e bağlandığında listesinde `sap-adt-readonly` yazarken 8787'de
// `adt_push` servis eden sunucu dinliyordu. Skill listesi ajana neyin VAR
// olduğunu anlatır; portta ne dinlediğini belirlemez. Gerçek yüzey bu.
//
// İkisi de aynı `.conn_adt`'ı okuyup aynı 127.0.0.1:8787 sözleşmesini
// (`GET /health`, `POST /tool/<ad>`) sunuyor: sohbet bağlamındaki komutlar
// değişmiyor, yalnızca /health'in saydığı araç sayısı değişiyor (53'e karşı
// 19).
//
// DEV'de açılan motorun kendisi (`adt_mcp_server.py`) DEĞİL, onu içeri alıp 28
// yazan aracını sarmalayan onay katmanı (`adt_gated_server.py`): her yazma
// launcher'ın onay ucuna sorulur, NTT Studio'da pencere açılır (bkz.
// sapWrite/server.ts). Motoru doğrudan açan bir yol kalmadı.
//
// Yazan motor SADECE teknik danışman + DEV birlikteliğinde açılıyor. Bu, skill
// kurulumundaki kapının ikizi — biri kalkarsa diğeri hâlâ duruyor. Üçüncü kapı
// motorun kendi `require_writable()`'ı, o da `.conn_adt`'taki ADT_SAP_TIER'a
// bakıyor; o kapı rolü görmüyor, o yüzden rol kapısının burada olması şart.
// `.conn_adt`'yi ajan düzenleyebildiği için sarmalayıcılar kademeyi ayrıca
// çocuğun ortamından (`NTT_STUDIO_SAP_TIER`, bkz. attemptReadonlyServerAutoStart)
// alıyor ve ikisinin daha kısıtlayıcı olanını kullanıyor (`ntt_tier.py`).
function adtServerScriptFor(writeSurface: boolean): { rel: string[]; label: string } {
  return writeSurface
    ? { rel: ["sap-adt", "scripts", "adt_gated_server.py"], label: `ADT sunucusu (onaylı yazma, ${ADT_WRITE_TOOL_COUNT} araç)` }
    : { rel: ["sap-adt-readonly", "scripts", "adt_readonly_server.py"], label: `ADT read-only sunucusu (${ADT_READONLY_TOOL_COUNT} araç)` };
}

/** 8787'de yabancı/kanıtlanamayan süreç: başka porta geçmeyi haklı kılan sebepler. */
const PORT_TAKEN_REASONS = new Set(["portBusyOther", "foreignToken", "foreignTokenGated", "gatedPortBusy", "surfaceMismatch", "portInUse", "previousStillRunning"]);

async function attemptReadonlyServerAutoStart(
  skillInstall: SkillInstallResult,
  projectDir: string,
  port: number,
  identity: Identity,
  tier: SystemTier,
  binding: SapBinding,
  token: string
): Promise<ReadonlyServerOutcome> {
  const writeSurface = skillInstall.adtWriteSurface;
  const { rel: scriptRel, label } = adtServerScriptFor(writeSurface);
  // Proje kopyasına hiçbir ADT script'i gitmiyor (`excludeDirs: ["scripts"]`);
  // toolkit'inki önce, bkz. serverScriptPath.ts.
  const scriptPath = pickServerScript(projectDir, skillInstall.toolkitRoot, scriptRel);

  if (!scriptPath) {
    return {
      started: false,
      port,
      alreadyRunning: false,
      detailNote: `${scriptRel[scriptRel.length - 1]} bulunamadı (SAP toolkit kurulu değil gibi görünüyor) — ${label} otomatik başlatılamadı, elle kuruluma bak.`
    };
  }

  // Çoklu sistem (2026-11-12): her sistemin kendi sunucusu ve kendi onay
  // oturumu var. Eskiden 8787 tek olduğu için burada BÜTÜN oturumlar
  // kapanıyordu; şimdi `openWriteSession` yalnız bu klasörün eskisini kapatıyor.
  let gate: { url: string; token: string } | undefined;
  if (writeSurface) {
    try {
      const session = await openWriteSession(projectDir, identity);
      gate = { url: session.url, token: session.token };
    } catch (err) {
      appLog("adt.sunucu", { sonuc: "basarisiz", yuzey: "onayli", sebep: "onayUcu" });
      // Onay ucu yoksa DEV'e onaysız yazan bir sunucu açmıyoruz.
      return {
        started: false,
        port,
        alreadyRunning: false,
        detailNote: `${label} başlatılmadı: NTT Studio'nun onay ucu açılamadı (${(err as Error).message}). DEV'e yazma onaysız açılmaz; sisteme yeniden bağlan.`,
        failure: (err as Error).message
      };
    }
  }

  const startOn = (p: number) =>
    startReadonlyServer({ projectDir, scriptPath, pythonPath: "py", port: p, expectWritable: writeSurface, gate, tier, binding, token });
  let startResult = await startOn(port);
  // 8787'yi sahibi olmadığımız (ya da kanıtlayamadığımız) bir süreç tutuyorsa
  // bağlantı artık düşmüyor: bu sistem dinamik bir porta geçiyor. Ajan portu
  // ortamdan (ABAP_HTTP_URL) ve sap-context.md'den öğreniyor.
  if (!startResult.ok && port === ADT_DEFAULT_PORT && PORT_TAKEN_REASONS.has(startResult.reason ?? "")) {
    try {
      port = await allocatePort(ADT_DEFAULT_PORT, "adt", projectDir, { avoidPreferred: true });
      appLog("adt.sunucu", { sonuc: "port-degisti", port: String(port), sebep: startResult.reason ?? "-" });
      startResult = await startOn(port);
    } catch {
      /* aralık dolu: ilk hata söylenir */
    }
  }
  setSystemAdtPort(projectDir, startResult.ok ? port : null);
  // Günlükte iz yoktu (R5, 2026-11-12): "8787 erişilemiyor" raporlarında
  // neden açılmadığı hiçbir yerde görünmüyordu. Ham çıktı değil, sebebin adı.
  appLog("adt.sunucu", {
    sonuc: startResult.ok ? (startResult.alreadyRunning ? "zaten" : "basladi") : "basarisiz",
    yuzey: writeSurface ? "onayli" : "salt-okunur",
    ...(startResult.ok ? {} : { sebep: startResult.reason ?? "bilinmiyor" })
  });
  if (!startResult.ok) {
    if (gate) closeWriteSession(projectDir);
    return {
      started: false,
      port,
      alreadyRunning: false,
      detailNote: `${label} otomatik başlatılamadı: ${startResult.message}`,
      failure: startResult.message
    };
  }

  return {
    started: true,
    port,
    alreadyRunning: startResult.alreadyRunning,
    detailNote: startResult.alreadyRunning
      ? `${label} (http://127.0.0.1:${port}) zaten çalışıyordu.`
      : `${label} otomatik başlatıldı (http://127.0.0.1:${port}) ✓.`
  };
}

function sanitizeSegment(segment: string): string {
  // 1. Geçersiz karakterleri temizle.
  let cleaned = segment.replace(INVALID_CHARS, "_").trim();
  // 2. Yalnızca nokta olan parçalar dizin traversalı sağlar.
  if (cleaned === "." || cleaned === "..") cleaned = "_";
  // 3. Windows ayrılmış isimler (CON, NUL, COM1 … vb.).
  if (RESERVED_NAMES.test(cleaned)) cleaned = `_${cleaned}`;
  // 4. Sondaki noktaları kaldır (Windows bunları görmezden gelir; "NUL." = NUL).
  cleaned = cleaned.replace(/\.+$/, "");
  return cleaned.length > 0 ? cleaned : "adsiz";
}

// connectToSystem()'daki proje klasörü hesaplama mantığının aynısı — Dosya
// Gezgini panelinin bir sisteme HENÜZ bağlanmadan (veya bağlandıktan sonra
// yeniden hesaplayarak) o sistemin proje klasör yolunu bilmesi gerekiyor.
// Gerçek bağlantı/doğrulama yapmadan, saf bir path hesaplama fonksiyonu.
export function computeProjectDir(config: AppConfig, customerPath: string[], service: { systemId: string; name: string }): string {
  const segments = customerPath.map(sanitizeSegment);
  const systemSegment = sanitizeSegment(service.systemId || service.name || "sistem");
  return path.join(config.projectsBaseDir, ...segments, systemSegment);
}

// `binding`: adres/client/kullanıcı satırları buradan yazılıyor, sunucunun
// ortamına da aynı nesne gidiyor (bkz. sapBinding.ts). İkisi burada ayrı ayrı
// hesaplansaydı biri değişip öbürü değişmediğinde meşru bağlantı da reddedilirdi.
function buildConnAdt(
  req: ConnectRequest,
  credentials: SystemCredentials,
  binding: SapBinding,
  verifiedUrl: string,
  rfcBridge?: RfcBridgeConfig | null,
  samlCookiesFile?: string | null,
  tier?: SystemTier | null,
  certPin?: string | null
): string {
  const { service } = req;
  const clientLine = binding.client ? `ADT_SAP_CLIENT=${binding.client}\n` : "";
  const clientComment = binding.client
    ? ""
    : "# Bu sistemde client belirtilmedi (BTP/Cloud sistemlerde genelde gerekmez).\n# Bir SAP server bunu isterse: SU01/SICF'te veya sistem yöneticisinden öğrenip\n# NTT Studio'da sistemin client alanına yaz ve yeniden bağlan (buraya elle\n# eklenen client'ı 8787'deki ADT sunucusu bağlantı uyuşmazlığı sayar).\n";

  // RFC köprüsünde yerel köprü adresi, değilse doğrulanan adres (sapBindingFor).
  const effectiveUrl = binding.url;

  // ADT_SAP_TIER artık YORUM DEĞİL, gerçek satır.
  //
  // Neden değişti (kullanıcı, 2026-09-23: *"artık sap sistemlerindeki readonly
  // modu kaldırabiliriz dev sistemde geliştirme, deploy gibi işlemleri
  // yapabiliriz"*): ADT motorunun kendi kapısı `ADT_SAP_TIER`'a bakıyor
  // (guardrails.py, `_WRITABLE_TIERS = {"DEV"}`) ve satır YOKSA DEV varsayıyor.
  // Yani yorum bırakmak "yazmayı kapalı tutmak" değil, tam tersine hiç karar
  // vermeden AÇIK bırakmaktı; kimse fark etmiyordu çünkü o güne kadar zaten
  // yazabilen bir motor kurulmuyordu. Motor geldiğine göre satırın yazılması
  // şart.
  //
  // Tier bilinmiyorsa QA yazılıyor (kullanıcı kararı, aynı gün): kullanıcı
  // sistemi DEV olarak işaretleyene kadar SAP'a yazılamaz. Ters yön —
  // işaretlenmemiş sistemde yazmaya izin vermek — yanlış sisteme yazmanın
  // maliyetini kullanıcının fark etmediği bir varsayıma bağlardı.
  const effectiveTier: SystemTier = tier ?? "QA";
  const tierBlock = `
# ============================================================================
# SİSTEM ÖNEM DERECESİ — ADT motorunun yazma kapısı buna bakıyor.
# DEV: geliştirme/deploy serbest. QA/PRD: her yazma reddedilir, ayrıca
# KVKK/PII tablolarında okuma da onaya bağlanır.
${
  tier
    ? `# Bu değeri NTT Studio'da sistemin önem derecesinden aldık.`
    : `# Bu sistem NTT Studio'da işaretlenmemiş; güvenli taraf seçildi (QA).
# Gerçekten bir geliştirme sistemiyse sistemi DEV olarak işaretle — elle
# DEV yazmak da çalışır ama bir sonraki bağlanışta bu dosya yeniden üretilir.`
}
# ============================================================================
ADT_SAP_TIER=${effectiveTier}
`;

  const rfcBlock = rfcBridge
    ? `
# ============================================================================
# RFC BRIDGE MODU — ${
        rfcBridge.saprouter
          ? `bu sistemin SAProuter'ı raw/native HTTPS tünellemeyi
# REDDETTİ (izin tablosunda kayıt yok — router sürümüne göre -94/NIEROUT_PERM_DENIED
# veya -93 gibi farklı bir return_code ile bildirilebilir, ikisi de aynı anlama gelir)
# ama native SAP protokolü (DIAG/RFC)
# trafiğine izin veriyor (SAP Logon'un neden çalıştığı budur).`
          : `bu sistemde SAProuter YOK ama ADT/HTTPS portlarının TÜMÜ ağ/firewall
# seviyesinde erişilemez durumda — SAP'ın native gateway portu (DIAG portu + 100)
# hâlâ açık olduğu için doğrudan (router'sız) RFC bridge kullanılıyor. Bu, Eclipse
# ADT'nin "SAP GUI connection" tabanlı bağlantılarda kullandığı AYNI mekanizma.`
      }
# ADT_SAP_URL
# yukarıda yerel bir RFC bridge'e (adt_rfc_bridge.py) işaret ediyor — o script
# SADT_REST_RFC_ENDPOINT üzerinden gerçek SAP'a RFC ile bağlanıyor. Kurulum ve
# kullanım: %sap-adt-router-bridge skill'inin SKILL.md'sine bak. Bu bridge bir
# TAŞIMA katmanı — motorun altında duruyor, motorun kapılarını değiştirmiyor.
# Gerçek keşfedilen HTTPS URL (izin
# verilirse ileride doğrudan kullanılabilir): ${verifiedUrl}
# ============================================================================
ADT_RFC_MODE=true
ADT_RFC_ASHOST=${rfcBridge.ashost}
ADT_RFC_SYSNR=${rfcBridge.sysnr}
ADT_RFC_SAPROUTER=${rfcBridge.saprouter}
ADT_RFC_BRIDGE_PORT=${rfcBridge.bridgePort}
`
    : "";

  // SAML çerez dosyası — sap_adt_lib.py bu satırı okuyup (`ADT_SAML_COOKIES_FILE`)
  // çerezleri isteklerine ekliyor. Eskiden bu satırı kullanıcının ELLE
  // eklemesi gerekiyordu (login_saml_sso.py'nin ekrana bastığı satırı kopyala-
  // yapıştır); artık girişi launcher yaptığı için satırı da o yazıyor.
  const samlBlock = samlCookiesFile
    ? `
# ============================================================================
# SAML SSO MODU — kimlik doğrulama Basic Auth ile DEĞİL, aşağıdaki dosyadaki
# oturum çerezleriyle yapılıyor. Çerezleri NTT Studio bağlanma sırasında
# açtığı giriş penceresinden aldı; süresi dolarsa sistemden çıkıp yeniden
# bağlan (pencere gerekirse yeniden açılır). ADT_SAP_PASSWORD yukarıda
# duruyor ama bu sistemde işe yaramıyor — SAP kimlik bilgilerine hiç bakmadan
# giriş sayfası döndürüyor.
# ============================================================================
ADT_SAML_COOKIES_FILE=${samlCookiesFile}
`
    : "";

  // Satır pin YOKKEN de boş değerle yazılıyor: Python motoru `.conn_adt`'yi
  // `override=True` ile ortama yüklüyor; satır hiç olmasaydı aynı süreçte
  // önceki bir bağlantıdan kalan eski pin ortamda yaşamaya devam ederdi.
  // RFC köprüsünde (http://127.0.0.1) TLS yok, satırın anlamı da yok.
  const certBlock = rfcBridge
    ? ""
    : `
# Sunucu sertifikasının NTT Studio'da onaylanmış SHA-256 parmak izi (DER).
# adt-tool.ps1 ve ADT sunucusu zincir doğrulanmıyorsa YALNIZCA bu sertifikayı
# kabul ediyor; boşsa yalnızca zinciri doğrulanan sertifika kabul ediliyor.
ADT_SAP_CERT_SHA256=${certPin ?? ""}
`;

  return `# ============================================================================
# .conn_adt — NTT Studio tarafından doğrulanmış bağlantıyla oluşturuldu/güncellendi (${new Date().toISOString()})
# Sistem: ${service.name} (${service.systemId}) — aXet.code'un yerel ADT connector'ı bunu okur.
# NEVER commit — bu dosyada düz metin şifre var, .gitignore'a eklendi.
# ============================================================================

# ADT_SAP_URL ${rfcBridge ? "yerel RFC bridge'e işaret ediyor (bkz. aşağıdaki RFC BRIDGE MODU notu)" : "otomatik keşif + kimlik doğrulama testiyle (HTTP 200) DOĞRULANDI"}.
ADT_SAP_URL=${effectiveUrl}
ADT_SAP_USER=${binding.user}
ADT_SAP_PASSWORD=${credentials.password}
# Şifre Basic Auth'ta UTF-8 baytlarıyla taşınır (launcher ve Python motoru aynı).
# ÖLÇÜLDÜ 2026-09-23 (DS4): ASCII dışı karakter içeren bir şifreyle SAP GUI
# giriyordu, aynı şifre HTTP/ADT kanalında hem UTF-8 hem ISO-8859-9 baytlarıyla
# 401 aldı — yani kod sayfasını değiştirmek bu sorunu ÇÖZMÜYOR, şifrenin sadece
# ASCII karakterlerden oluşması gerekiyor. Başka bir kodlamayı ölçümle
# gerekçelendiren bir sistem çıkarsa aşağıdaki satırın yorumunu kaldır:
# ADT_SAP_PW_CHARSET=iso-8859-9
${clientComment}${clientLine}ADT_SAP_LANGUAGE=${(req.credentials.language ?? "EN").toUpperCase()}
${certBlock}${rfcBlock}${samlBlock}${tierBlock}`;
}

function testAdtToolScript(projectDir: string, timeoutMs = 15000): Promise<{ ok: boolean; detail: string }> {
  return new Promise((resolve) => {
    execFile(
      "powershell.exe",
      ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "adt-tool.ps1", "-Action", "ping"],
      { cwd: projectDir, timeout: timeoutMs, windowsHide: true },
      (error, stdout, stderr) => {
        if (error) {
          resolve({ ok: false, detail: (stderr || error.message).trim().slice(0, 300) });
          return;
        }
        const out = stdout.trim();
        if (out.includes("PING_OK")) {
          resolve({ ok: true, detail: out });
        } else {
          resolve({ ok: false, detail: (out || stderr).slice(0, 300) });
        }
      }
    );
  });
}

function buildContextMarkdown(
  req: ConnectRequest,
  verifiedUrl: string,
  discoveryNotes: string[],
  toolTest: { ok: boolean; detail: string },
  skillInstall: SkillInstallResult,
  rfcBridge?: RfcBridgeConfig | null,
  rfcOutcome?: RfcBridgeOutcome | null,
  readonlyOutcome?: ReadonlyServerOutcome | null,
  saml?: SamlContextInfo | null,
  tier?: SystemTier | null
): string {
  const { customerPath, service } = req;
  // Bu dosyayı ajan okuyor. Rol + tier'a göre değişen tek şey bir bayrak değil,
  // ajanın elindeki araçların LİSTESİ — o yüzden metin de değişmek zorunda.
  // Üçü de `skillInstall.adtWriteSurface`'ten türüyor ki metnin adlandırdığı
  // skill, gerçekten kurulan (planSkills) ve gerçekten başlatılan
  // (adtServerScriptFor) aynı olsun. `tier` hâlâ parametre çünkü metnin başka
  // yerlerinde sistemin önem derecesi de yazıyor.
  const writable = skillInstall.adtWriteSurface;
  // SAP'a yazan ve kapısı kendi kodunda duran skill'ler (bkz. skillProfiles
  // `planSkills`, tests/tierWriteGates.test.ts). DEV dışında da kuruluyorlar;
  // ajan bir `GR_TIER` reddini arıza sanıp etrafından dolaşmaya kalkmasın diye
  // burada adıyla anılıyorlar.
  const writeSkillsInstalled = skillInstall.installed.filter((n) =>
    [
      "screen-gen",
      "adobe-gen",
      "abapgit-deploy",
      "sap-object-transfer",
      "sap-tcode-tmg-gen",
      "sap-badi-impl-gen",
      "sap-numrange-gen",
      "abap-unit-test"
    ].includes(n)
  );
  const adtSkillName = writable ? "sap-adt" : "sap-adt-readonly";
  const adtServerScript = adtServerScriptFor(writable).rel.join("/");
  const breadcrumb = customerPath.join(" / ");
  const router = service.routerString ? service.routerString : "Yok (doğrudan bağlantı)";
  const host = service.host ?? "bilinmiyor";
  const port = service.port ?? "bilinmiyor";
  const notesBlock = discoveryNotes.map((n) => `  - ${n}`).join("\n");
  const toolStatusBlock = toolTest.ok
    ? `- **adt-tool.ps1 self-test: BAŞARILI ✓** (${toolTest.detail}) — script doğru çalışıyor, güvenle kullan.`
    : `- **adt-tool.ps1 self-test: BAŞARISIZ ✗** — script bir HTTP isteğini tamamlayamadı. **Ham hata: ${toolTest.detail}**

  SEBEBİ TAHMİN ETME, yukarıdaki ham hatayı oku. Bağlantının kendisi Node.js tarafında zaten doğrulandı (bu satırın yazılabilmesi ona bağlı), yani sorun neredeyse hiçbir zaman SAP'ta, ağda ya da kimlikte değil — PowerShell'in bu makinedeki hâlinde.

  Ölçülmüş örnek (2026-09-07): hata \`The 'ConvertTo-SecureString' command was found in the module 'Microsoft.PowerShell.Security', but the module could not be loaded\` idi. Sebep, makinede PowerShell 7'nin de kurulu olması: PS7'nin modül klasörleri \`PSModulePath\`'e giriyor, Windows PowerShell 5.1 oradaki tip dosyasını okuyor ve \`ObjectSecurity ... member is already present\` çakışmasıyla modülü açamıyor. TLS ile ilgisi yoktu; "401/TLS/DNS" yönüne sapmak tam bir zaman kaybı olurdu.

  Bu yol zaten YEDEK. Önce \`%${adtSkillName}\` skill'ini dene; ADT erişimi ondan geçiyor ve bu self-test'ten etkilenmiyor.`;

  const skillsBlock = skillInstall.toolkitRoot
    ? `- SAP Toolkit kaynağı: \`${skillInstall.toolkitRoot}\`
- Bu proje klasörüne kurulan skill sayısı: **${skillInstall.installed.length}** (\`.axet-code/skills/\` altında, \`%skill-adı\` ile çağrılır)
- SAP'a **yazmayan** skiller ayrıca genel klasörde duruyor: \`${getGlobalAxetRoot()}\\skills\` — orada olanlar bu projede de geçerli, ikinci kez kurulmaları gerekmez. Bir skill'i burada göremiyorsan önce orada ara.
${
        writable
          ? `- **\`%sap-adt\`** — bu sistem **DEV** olarak işaretli, yani ADT sunucusu **onaylı yazma** ile çalışıyor: ${ADT_WRITE_TOOL_COUNT} araç (motorun araçlarından \`adt_edit_source\`/\`adt_edit_method\` dışındakiler + \`adt_dump_detail\` + \`axet_teslim\`, \`axet_abapgit_onay\`, \`axet_inceleme_kaydet\`, \`axet_rfc_uret\`). Okuyan araçlar serbest (karma araçlarda — \`adt_generate_*\`, \`adt_message_class\` — modu açıkça ver, yoksa \`mod_belirtilmeli\`); SAP'a yazan her çağrı NTT Studio'da kullanıcının önüne bir **onay penceresi** açar. Bu klasördeki \`.conn_adt\` zaten bu server ile **aynı formatta ve doğrulanmış** — doğrudan kullanılabilir, tekrar kimlik/URL sormaya gerek yok.
  - **Çalışma modunu kullanıcı seçer** (NTT Studio, oturum başına): "doğrudan DEV'e yaz" ya da "önce yerelde çalış, sonra teslim et". Mod seçilmeden yazma \`mod_secilmedi\` ile reddedilir — kullanıcıdan NTT Studio'da seçmesini iste, modu sen seçme.
  - Yazan bir çağrı \`approval_pending\` dönerse: kullanıcıya NTT Studio'daki onay penceresini söyle; onayladıktan sonra **AYNI çağrıyı AYNI argümanlarla** tekrar gönder. \`approval_denied\` → dur, başka bir yoldan deneme, kullanıcıya ne istediğini sor. \`approval_unavailable\` → NTT Studio'nun açık olduğunu sor; onay yoksa yazma yok.
  - \`yerel_mod\` → bu oturum yerelde çalışıyor: \`src/\` altında geliştir, iş bitince \`axet_teslim\` ile tek pencerede teslim onayı iste, sonra aynı nesneleri aynı kaynak dosyalarıyla ve aynı transport'la yaz.
  - **Kod yazan her işte önce \`%abap-code-review\`**, ardından \`axet_inceleme_kaydet\` ile kaydet (hash'i sunucu hesaplar). Kaynak satır içi gönderilmez: dosyaya yaz, \`source_file\` ile ver. \`inceleme_yok\` / \`inceleme_eski\` → incelemeyi bu kaynakla yeniden çalıştır. \`kritik_bulgu\` **kesin engel**: aşma yolu yok, kodu düzelt ve yeniden incele.
  - \`transport_belirsiz\` → hangi transport olduğunu kullanıcıya SOR (\`adt_list_transports\` ile göster). Paket adını asla tahmin etme, sor.
  - \`adt-tool.ps1\` ile SAP'a YAZMA (zaten salt okunur: yalnızca GET/HEAD gönderir, başka yöntemi istek göndermeden reddeder); kabuktan, \`generate_screen.py\`/\`generate_adobe.py\` script'lerini doğrudan çalıştırarak ya da SAP GUI'den dolanarak da yazma. Ekran/Adobe üretimi DEV'de 8787'deki \`adt_generate_screen\`/\`adt_generate_adobe\` araçlarından geçer — onay penceresinin amacı her yazmayı kullanıcının görmesi.
  - Motorun kademe kapısı kademeyi NTT Studio'nun sunucuya verdiği değerden alıyor; \`.conn_adt\`'taki \`ADT_SAP_TIER\` onu yalnızca daha kısıtlayıcı yöne çekebilir. Bir yazma "GR_TIER" ile reddedilirse bu bir arıza değil: bağlı olduğun sistem DEV değil demektir, \`.conn_adt\`'ı düzeltmeye kalkma, kullanıcıya söyle.
  - Sunucu yalnızca NTT Studio'nun bağlandığı sisteme (adres, client, kullanıcı) gider. \`.conn_adt\` başka bir sistemi gösterirse her araç \`binding_mismatch\` ile reddedilir; başka bir sisteme geçmek için kullanıcı NTT Studio'da o sisteme bağlanır, sen \`.conn_adt\`'ı değiştirme.`
          : `- **\`%sap-adt-readonly\`** — bu sistem **${tier ?? "işaretlenmemiş"}**, yani ADT motoru **salt okunur** yüzeyle çalışıyor: yazan araçlar MCP kaydına hiç girmiyor. ${ADT_READONLY_TOOL_COUNT} araç var (adt_get_source, adt_search, adt_where_used, adt_syntax_check, adt_atc_check, adt_list_package, adt_revisions, adt_list_transports, vb.); \`adt_sql\` (tablo okuma), \`adt_dumps\` (ST22 listesi) ve \`adt_dump_detail\` (bir dump'ın içi) açık, ABAP çalıştıran \`adt_unit_test\` kapalı. **Bir dump görünce** \`adt_dumps\`'ın verdiği \`uri\`'yi \`adt_dump_detail\` ile oku: hata analizi, kaynak kod alıntısı ve hatanın düştüğü include + satır gelir; sonra o include'u \`adt_get_source\` ile aç. Alan değerleri (\`include_variables\`) QA/PRD'de GR_PII ister: kullanıcıya sor, onayı kendin verme. Bu klasördeki \`.conn_adt\` zaten bu server ile **aynı formatta ve doğrulanmış** — doğrudan kullanılabilir.
  - QA/PRD'de kişisel veri taşıyan bir tablo (KNA1, LFA1, BSEG, PA*, TCKN/VKN alanlı…) \`GR_PII\` ile reddedilir. Onayı KENDİN verme: kullanıcıya hangi tabloyu neden okuyacağını söyle, açık bir "onay" cevabı gelirse aynı sorguyu \`acknowledge_risk=true\` ve kullanıcının cevabıyla (\`approval_text\`) tekrar gönder. Gereken sütunları seç, \`max_rows\`'u küçük tut.
  - Bir push/activate aracı ARAMA: yok. Kullanıcı bu sistemde geliştirme istiyorsa yapılacak şey sistemi NTT Studio'da DEV olarak işaretlemesi, senin bir yolunu bulman değil.
  - Sunucu yalnızca NTT Studio'nun bağlandığı sisteme gider; \`.conn_adt\` başka bir sistemi gösterirse araçlar \`binding_mismatch\` ile reddedilir. Başka sisteme geçmek için kullanıcı NTT Studio'da o sisteme bağlanır.`
      }
- \`%clean-core\`, \`%sap-docs\` — ABAP Cloud/Clean Core ve SAP dokümantasyon referans skilleri (SAP'a bağlanmaz, salt bilgi).
- \`%abapgit-workflow\` ve kardeşleri — abapGit ZIP döngüsü${
        writable
          ? " (geliştirici SAPGUI'de import eder). DEV'de doğrudan yazmak mı, yerelde çalışıp teslim etmek mi — bunu NTT Studio'da kullanıcının seçtiği çalışma modu belirler; ekibin teslim akışı senin tercihin değil."
          : ". Bu sistemde SAP'a doğrudan yazma yolu zaten yok."
      }${
        writeSkillsInstalled.length === 0
          ? ""
          : writable
            ? `
- Yazan skill'ler: ${writeSkillsInstalled.map((n) => `\`%${n}\``).join(", ")} — bu sistem DEV, yazma açık ama onaylı. Her yazmadan önce transport'u ve paketi kullanıcıya doğrulat. \`%abapgit-deploy\` script'leri SAP GUI'ye dokunmadan önce NTT Studio onayı ister: \`approval_pending:\` satırı ve çıkış kodu 3 → kullanıcıya pencereyi söyle, onaydan sonra AYNI komutu yeniden yazdır (sen çalıştırma); \`REFUSED [GR_APPROVAL]\` ve çıkış kodu 2 → yazılmadı, ardından gelen kod nedeni söyler: \`inceleme_*\` → yeniden incele ve kaydet; ret ya da ulaşılamıyor → dur, başka yoldan deneme.`
            : `
- Yazan skill'ler (${writeSkillsInstalled.map((n) => `\`%${n}\``).join(", ")}) kurulu ama bu sistem DEV değil: SAP'a yazmaya kalktıkları anda \`REFUSED [GR_TIER]\` / \`guardrail_violation\` ile reddederler. Bu bir arıza DEĞİL, bilinçli kapı (kullanıcı kararı: yazma yalnızca DEV sistemde). Kapıyı aşmaya, \`.conn_adt\`'ı düzenlemeye ya da aynı işi genel SAP GUI komutlarıyla yapmaya KALKMA. Okuyan modlar (ör. screen-gen/adobe-gen \`READ\`) serbest. Kullanıcı bu sistemde geliştirme istiyorsa sistemi NTT Studio'da DEV olarak işaretlemesi gerekir.`
      }
- \`%office-*\` skilleri (excel, pdf, pptx + slayt, docx, manual) — Office doküman üretimi/analizi. Kurulan kopyadan çalıştırılabilirler: paylaşılan \`lib/\` ve \`scripts/\` klasörleri artık skill'lerin yanına kuruluyor, yani göreli \`lib/redact.py\` çağrısı kurulu yolda da çözülüyor. (\`--redact-pii\` bu yüzden sessizce devre dışı kalmıyor; TCKN/vergi no maskelemesi ona bağlı.)
- Python bağımlılıkları kurulu değilse (\`ModuleNotFoundError\`), kullanıcıya \`pip install -r "${skillInstall.toolkitRoot}\\requirements.txt"\` çalıştırmasını söyle.`
    : `- SAP Toolkit bulunamadı — skill kurulumu atlandı. Sadece \`.conn_adt\` + \`adt-tool.ps1\` (PowerShell tabanlı, sınırlı, salt okunur) kullanılabilir; SAP'a yazma yolu yok.`;

  // adt_readonly_server.py artık RFC bridge ile aynı desende launcher
  // tarafından OTOMATIK başlatılıyor (attemptReadonlyServerAutoStart) —
  // bu blok agent'a körlemesine "elle başlat" komutu vermek yerine gerçek
  // durumu (başlatıldı/zaten çalışıyordu/başarısız) söylüyor.
  const readonlyServerStatusLine = (() => {
    if (!readonlyOutcome) return "- Otomatik başlatma durumu bilinmiyor (beklenmeyen akış) — elle başlatman gerekebilir.";
    if (readonlyOutcome.started) {
      return readonlyOutcome.alreadyRunning
        ? "- **Sunucu zaten çalışıyordu ✓** (http://127.0.0.1:8787) — hiçbir şey başlatmana gerek yok, doğrudan `POST /tool/<ad>` çağır. Her istekte `Authorization: Bearer $ABAP_HTTP_TOKEN` başlığı gerekiyor (`/health` dahil; değer ortamda, asla dosyaya yazma)."
        : "- **Sunucu OTOMATİK başlatıldı ✓** (http://127.0.0.1:8787, launcher tarafından — bu klasördeki `adt-readonly.log`'a bak) — hiçbir şey başlatmana gerek yok, doğrudan `POST /tool/<ad>` çağır. Her istekte `Authorization: Bearer $ABAP_HTTP_TOKEN` başlığı gerekiyor (`/health` dahil; değer ortamda, asla dosyaya yazma).";
    }
    if (writable) {
      return `- **Otomatik başlatma BAŞARISIZ**: ${readonlyOutcome.detailNote}\n  Bu sistem DEV: sunucuyu elle başlatma (onay ucu olmadan her yazma reddedilir). Kullanıcıdan sistemi NTT Studio'da yeniden bağlamasını iste.`;
    }
    return `- **Otomatik başlatma BAŞARISIZ**: ${readonlyOutcome.detailNote}\n  Elle başlatman gerekiyor (aşağıdaki bash bloğuna bak) — Python bağımlılıkları kurulu değilse önce \`pip install -r "${skillInstall.toolkitRoot ?? "<sap-toolkit>"}\\requirements.txt"\` çalıştır.`;
  })();


  // SADECE tipe bakılıyor. Eskiden `manualAdtUrl` varlığı da cloud sayılıyordu;
  // bu, elle eklenen cloud sistemlerin zaten `type: "BTP/CLOUD"` aldığı için
  // gereksizdi ve artık YANLIŞ: on-prem bir sisteme ADT adresi girilebildiğinden,
  // o sistemin sap-context.md'sine SAML/BTP notları enjekte ederdi.
  const isCloudSystem = service.type === "BTP/CLOUD";
  const cloudNoteBlock = isCloudSystem
    ? `

## Cloud / BTP Sistem Notları
- Bu sistem manuel eklenmiş bir **cloud/BTP** sistemi — client kavramı genelde gerekmez (SAML SSO ve BTP service-key kimlik doğrulamasında client yoktur). Kullanıcı bağlanırken client alanını boş bıraktıysa \`.conn_adt\`'a otomatik olarak varsayılan \`${DEFAULT_CLOUD_CLIENT}\` yazıldı — bu ADT endpoint'lerinin sap-client parametresi bekleyip 400/404 dönmesini önlemek içindir, sistemin gerçek client'ı olduğu anlamına gelmez.
- Bu sistem **SAML SSO** kullanıyorsa (401/403 yerine ADT XML değil **HTML login sayfası** dönmesi bunun kanıtıdır) giriş akışını **NTT Studio bağlanma sırasında kendisi çalıştırır** — kendi başına \`login_saml_sso.py\` çalıştırma, Playwright kurmaya kalkışma. Yukarıdaki "ADT Bağlantısı" bölümü bu sistemde SAML girişinin tamamlanıp tamamlanmadığını söylüyor; oradaki duruma güven.
- Giriş tamamlandıysa çerezler bu klasördeki \`${SAML_COOKIES_FILENAME}\` dosyasında ve \`.conn_adt\` içindeki \`ADT_SAML_COOKIES_FILE\` satırı oraya işaret ediyor. Çerezin süresi dolarsa (ADT çağrıları yine HTML dönmeye başlarsa) doğru adım kullanıcıdan **NTT Studio'da sisteme yeniden bağlanmasını** istemek.
- Otomatik giriş tamamlanamadıysa ve yeniden bağlanmak da işe yaramadıysa, SON ÇARE elle akış: \`pip install playwright && playwright install chromium\` (~200MB), sonra \`python "${skillInstall.toolkitRoot ?? "<toolkit>"}\\sap-consultant\\skills\\sap-adt\\scripts\\login_saml_sso.py" --cwd "."\` ve script'in bastığı \`ADT_SAML_COOKIES_FILE=...\` satırını bu klasördeki \`.conn_adt\`'a ekle. Bunu ancak kullanıcı onaylarsa yap.
- Kullanıcıya "kimlik bilgisi yanlış" deme — SAML'li bir sistemde kullanıcı adı/şifre doğru da olsa yanlış da olsa yanıt aynıdır.`
    : "";

  const rfcAutoStartLines = (() => {
    if (!rfcBridge) return "";
    if (!rfcOutcome) return "- Otomatik başlatma durumu bilinmiyor (beklenmeyen akış).";
    if (rfcOutcome.verified) {
      return `- **Bridge OTOMATİK başlatıldı ve kimlik bilgileri RFC üzerinden doğrulandı ✓** — launcher bu process'i arka planda ayakta tutuyor (uygulama kapanana kadar), \`%${adtSkillName}\` doğrudan kullanılabilir, ekstra kurulum adımı YOK.
- Log: bu klasördeki \`rfc-bridge.log\`.`;
    }
    if (rfcOutcome.started) {
      return `- **Bridge başlatıldı** (\`http://127.0.0.1:${rfcBridge.bridgePort}\`, süreç çalışıyor) ama kimlik doğrulama denemesi tamamlanamadı: ${rfcOutcome.verifyMessage || rfcOutcome.detailNote}. Bridge çalışır durumda kalıyor — \`%${adtSkillName}\` ile tekrar dene; sorun sürerse bu klasördeki \`rfc-bridge.log\`'a ve elle \`adt_rfc_probe.py\` çalıştırmaya bak.`;
    }
    return `- **Otomatik başlatma BAŞARISIZ**: ${rfcOutcome.detailNote}
- RFC bridge için gereken Python + pyrfc + SAP NW RFC SDK NTT Studio'a **gömülü** olarak geliyor — normalde ekstra bir kurulum adımı gerekmez. Bu hata genelde şu ikisinden biri:
  1. Uygulama kurulumu bozuk/eksik (\`resources/rfc-runtime\` klasörü paketlenmemiş) — uygulamayı yeniden kur.
  2. Ayarlar'da elle bir "Python çalıştırıcısı" yolu girilmiş ve o Python'da pyrfc/SDK yok — Ayarlar'dan bu alanı boşaltıp uygulamanın kendi gömülü runtime'ını kullanmasına izin ver.
- Sorun sürerse bu klasördeki \`rfc-bridge.log\`'a bak; elle tanılamak için \`%sap-adt-router-bridge\` skill'inin SKILL.md'sine bak ("Prove the path before wiring anything on top" — \`adt_rfc_bridge.py selftest\`), ek olarak \`adt_rfc_probe.py\` ile RFC_PING/arayüz doğrulaması yapılabilir.`;
  })();

  const rfcNoteBlock = rfcBridge
    ? `

## ${rfcBridge.saprouter ? "SAProuter RFC Bridge Modu — HTTPS bu sistemde ENGELLİ" : "Doğrudan RFC Bridge Modu (SAProuter YOK) — HTTPS bu sistemde ağ seviyesinde erişilemez"}
${
  rfcBridge.saprouter
    ? `- Bu sistemin SAProuter'ı (${service.routerString ?? "?"}) native/raw HTTPS tünellemeyi **REDDETTİ** (izin tablosunda kayıt yok — router sürümüne göre -94/NIEROUT_PERM_DENIED veya -93 gibi farklı bir return_code ile bildirilebilir, ikisi de aynı anlama gelir) — SAP Logon'un DIAG bağlantısı çalışıyor çünkü o native SAP protokolü, ama ADT'nin düz HTTPS'i router tarafından engelleniyor. Bu bir kimlik/ağ hatası **değil**, router'ın izin tablosu (\`saprouttab\`) kısıtı.`
    : `- Bu sistemde SAProuter TANIMLI DEĞİL ama tüm ADT/HTTPS candidate portları (443/8443/44300/50000/4443 vb.) bu makineden ağ/firewall seviyesinde **tamamen erişilemez** (zaman aşımı) — SAP'ın native gateway portu (DIAG portu + 100) ise erişilebilir olduğu için doğrudan RFC bridge'e geçildi. Canlı kanıt: Eclipse ADT'nin "SAP GUI connection" tabanlı bağlantıları tam olarak bu yüzden HTTPS değil RFC/SADT_REST_RFC_ENDPOINT kullanıyor (netstat ile doğrulandı). Bu bir kimlik hatası **değil**, ağ/firewall kısıtı — kalıcı çözüm network/Basis ekibinin bu makineden ilgili HTTPS portuna erişim açması.`
}
- Bu yüzden \`.conn_adt\`'taki \`ADT_SAP_URL\` gerçek SAP'a değil, yerel bir **RFC bridge**'e (\`http://127.0.0.1:${rfcBridge.bridgePort}\`) işaret ediyor — bu bridge \`SADT_REST_RFC_ENDPOINT\` üzerinden ${rfcBridge.saprouter ? "router'ın izin verdiği RFC kanalıyla" : "doğrudan (router'sız) RFC bağlantısıyla"} gerçek SAP'a bağlanıyor, \`%${adtSkillName}\` tamamen **değişmeden** çalışıyor.
${rfcAutoStartLines}
- Gerçek keşfedilen (ama şu an erişilemeyen) HTTPS URL: **${verifiedUrl}** — ${rfcBridge.saprouter ? "Basis ekibi ileride \`saprouttab\`'a bu makinenin IP'sinden yukarıdaki URL'in host:port'una bir \`P\` (permit, native değil) satırı eklerse" : "network/Basis ekibi bu makinenin IP'sinden yukarıdaki URL'in host:port'una firewall/VPN'de erişim açarsa"}, kullanıcı NTT Studio'da sisteme yeniden bağlansın: bağlanma HTTPS'i yeniden dener ve \`.conn_adt\`'ı kendisi yazar. \`.conn_adt\`'taki \`ADT_SAP_URL\`/\`ADT_RFC_MODE\`'u elle değiştirme — 8787'deki ADT sunucusu NTT Studio'nun bağlandığı adresten farklı bir adresi \`binding_mismatch\` ile reddeder.
- Aktivasyon gibi çok-adımlı stateful akışlar RFC bridge üzerinden güvenilir çalışmaz${
  writable
    ? " — bu sistemde yazma açık olsa bile (`adt_push`/`adt_activate` var) bir push'u bridge üzerinden denemeden önce kullanıcıya bunu SÖYLE: lock/PUT/activate zinciri yarıda kalabilir ve nesne inaktif kalır. Okuma araçları sorunsuz."
    : " (zaten bu salt okunur sunucuda aktivasyon yok) — sadece okuma araçlarını (`adt_get_source`, `adt_search`, `adt_sql`, vb.) bekle."
}`
    : "";

  const connectionStatusBlock = rfcBridge
    ? `## ADT Bağlantısı — ${rfcOutcome?.verified ? "RFC BRIDGE ÜZERİNDEN DOĞRULANDI ✓" : rfcOutcome?.started ? "RFC BRIDGE ÇALIŞIYOR (kimlik doğrulaması tamamlanamadı)" : "RFC BRIDGE GEREKLİ (otomatik başlatma başarısız)"}
- ${rfcBridge.saprouter ? "Router doğrudan HTTPS'i reddetti" : "Bu sistemde SAProuter yok ama HTTPS ağ seviyesinde tamamen erişilemez"}, bkz. aşağıdaki "${rfcBridge.saprouter ? "SAProuter RFC Bridge Modu" : "Doğrudan RFC Bridge Modu"}" bölümü.
- adt-tool.ps1 bu modda yazılmadı/çalıştırılmadı (o script düz HTTPS kullanır, bu sistemde işe yaramaz).
- Keşif/doğrulama adımları (referans):
${notesBlock}`
    : saml?.system
      ? saml.verified
        ? `## ADT Bağlantısı — SAML SSO ile DOĞRULANDI ✓
- ADT URL: **${verifiedUrl}** — bu sistem Basic Auth kabul etmiyor (kimlik bilgilerine hiç bakmadan HTML giriş sayfası döndürüyor), kimlik doğrulama **SAML SSO** ile yapıldı.
- Giriş akışını NTT Studio **kendisi çalıştırdı** (${saml.interactive ? "kullanıcıya bir giriş penceresi açıldı ve giriş yapıldı" : "kimlik sağlayıcı oturumu zaten açık olduğu için arka planda, pencere gösterilmeden tamamlandı"}) ve alınan oturum çerezi gerçek bir ADT çağrısıyla doğrulandı.
- Çerezler bu klasördeki \`${SAML_COOKIES_FILENAME}\` dosyasında, \`.conn_adt\` içindeki \`ADT_SAML_COOKIES_FILE\` satırı oraya işaret ediyor — \`%${adtSkillName}\` bunu otomatik okur, **senin yapman gereken hiçbir kurulum adımı YOK**.
- \`login_saml_sso.py\`'yi ÇALIŞTIRMA ve Playwright kurmaya kalkışma — o yol artık gereksiz, giriş zaten yapıldı.
- Çerezin süresi dolarsa ADT çağrıları yeniden HTML giriş sayfası döndürmeye başlar; çözüm kullanıcıdan NTT Studio'da sisteme **yeniden bağlanmasını** istemek (gerekirse pencere yeniden açılır), elle script çalıştırmak değil.
- adt-tool.ps1 bu sistemde yazılmadı (o script Basic Auth kullanıyor, burada işe yaramaz) — ADT erişimi için read-only server'ı kullan.
- Keşif/doğrulama adımları (referans):
${notesBlock}`
        : `## ADT Bağlantısı — SAML SSO GEREKLİ, OTOMATİK GİRİŞ TAMAMLANAMADI
- ADT discovery isteği HTTP 200 döndürdü ama gövde bir ADT XML'i değil, bir **SAML/SSO giriş sayfası (HTML)** — bu, kullanıcı adı/şifre doğru olsun olmasın DEĞİŞMEYEN bir davranış, kimlik bilgileri Basic Auth ile hiçbir zaman kontrol edilmedi.
- NTT Studio SAML giriş akışını otomatik çalıştırdı ama tamamlanamadı: **${saml.failureDetail || "sebep bilinmiyor"}**.
- **Sohbet bilerek açıldı** (ok:true) ama bağlantı DOĞRULANMADI (verified:false) — bu bir hata durumu değil, bu sistemin normal/beklenen kimlik doğrulama şekli SAML SSO.
- adt-tool.ps1 bu durumda yazılmadı (o da aynı şekilde Basic Auth kullanır, aynı HTML sayfasını alır).
- **Doğru ilk adım kullanıcıdan sisteme yeniden bağlanmasını istemek** — giriş penceresi yeniden açılır (kapatıldıysa/zaman aşımına uğradıysa çoğu durumda sebep budur). Kendi başına script çalıştırma.
- Bu tekrar tekrar başarısız olursa son çare olarak aşağıdaki "Cloud / BTP Sistem Notları"ndaki elle SAML giriş akışı var.
- Keşif/doğrulama adımları (referans):
${notesBlock}`
      : `## ADT Bağlantısı — DOĞRULANDI ✓
- ADT URL: **${verifiedUrl}** (HTTP 200 ile kimlik doğrulaması onaylandı, sohbet bu bağlantıyla açıldı)
- Sertifika ve DNS/SID doğrulaması otomatik yapıldı ve geçti — **bu oturumda TLS/DNS/host:port keşfini tekrar deneme, sonuç zaten kanıtlanmış**.
- Keşif/doğrulama adımları (referans, tekrar çalıştırma):
${notesBlock}
${toolStatusBlock}`;

  return `# SAP Sistem Bağlantı Bağlamı

Bu dosya NTT Studio tarafından otomatik oluşturulmuştur/güncellenmiştir. Session başında bu bilgileri referans al.

## Sen Şu An Bir SAP ABAP Sistemine Bağlısın
Bu klasör bir SAP sisteminin proxy çalışma alanıdır — normal bir dosya sistemi/repo değil. ABAP nesneleri (paket, sınıf, CDS view, vs.) yerel diskte yok, uzak SAP sunucusunda ADT REST API üzerinden erişilir.

## SAP Toolkit Skilleri — OTOMATIK KURULDU
${skillsBlock}${cloudNoteBlock}${rfcNoteBlock}

## Müşteri / Sistem
- **Müşteri**: ${breadcrumb}
- **Sistem ID**: ${service.systemId || "?"}
- **Sistem Adı**: ${service.name}
- **Bağlantı Tipi**: ${service.type}
- **SAPGUI Dispatcher (DIAG) Host:Port**: ${host}:${port}
- **SAProuter**: ${router}
- **Güncelleme**: ${new Date().toISOString()}

${connectionStatusBlock}

## SAP İçeriğini Nasıl Araştırırsın (ÖNEMLİ — rastgele HTTP denemesi yapma)

**Tercih sırası: önce \`%${adtSkillName}\` skill'i, o çalışmazsa (Python/bağımlılık yoksa) \`adt-tool.ps1\` fallback.**

### Yöntem 1 — \`%${adtSkillName}\` (tercih edilen, tam özellikli)
Python tabanlı gerçek ADT engine${
        writable
          ? `, ${ADT_WRITE_TOOL_COUNT} tool (okuma + onaylı yazma: adt_push, adt_activate, adt_create*, adt_create_transport, … + axet_teslim, axet_abapgit_onay, axet_inceleme_kaydet)`
          : `, ${ADT_READONLY_TOOL_COUNT} read-only tool (adt_get_source, adt_search, adt_where_used, adt_syntax_check, adt_atc_check, adt_list_package, adt_revisions, adt_list_transports, vb.)`
      }. Detaylar için \`%${adtSkillName}\` skill'ini oku (SKILL.md).

**Otomatik başlatma durumu (launcher tarafından, bu bağlanışta):**
${readonlyServerStatusLine}

\`\`\`bash
# Her istek token ister (/health dahil) — token ortamda: $ABAP_HTTP_TOKEN. Değerini ASLA bir dosyaya yazma.
# Sunucu ayakta mı? (yukarıdaki durum "BAŞARISIZ" değilse zaten ayakta olmalı)
python -c "import os, requests; print(requests.get('http://127.0.0.1:8787/health', headers={'Authorization': 'Bearer ' + os.environ['ABAP_HTTP_TOKEN']}).json())" 2>/dev/null || echo "NOT RUNNING"
# SADECE yukarıdaki durum "BAŞARISIZ" ise ve sistem DEV DEĞİLSE elle başlat (run_in_background: true).
# --http ŞART: bayraksız çalıştırırsan stdio MCP modunda açılır ve /health olmaz.
# Token ortamdan kalıtımla geçer; ABAP_HTTP_TOKEN'ı değiştirme ya da silme.
ADT_CWD=$(pwd) py "${skillInstall.toolkitRoot ?? "<sap-toolkit bulunamadı>"}/sap-consultant/skills/${adtServerScript}" --http --port 8787
# Kullan:
python -c "import os, requests; print(requests.post('http://127.0.0.1:8787/tool/adt_list_package', json={'package':'ZPM003'}, headers={'Authorization': 'Bearer ' + os.environ['ABAP_HTTP_TOKEN']}).json())"
\`\`\`
${
        writable
          ? `Bu sistem DEV: server yazma araçlarını da sunuyor, her yazma NTT Studio'nun onayından geçer (yukarıdaki \`%sap-adt\` maddesine bak). **DEV'de sunucuyu ELLE BAŞLATMA**: onay ucunun adresi ve anahtarı yalnızca NTT Studio'nun başlattığı sunucuya verilir; elle açılan sunucu her yazmayı \`approval_unavailable\` ile reddeder. Otomatik başlatma başarısızsa kullanıcıdan sistemi NTT Studio'da yeniden bağlamasını iste. QA/PRD'ye bağlıyken bu server hiç açılmaz — onun yerine salt okunur araç setiyle sarmalayıcı açılır.`
          : `Bu server SAP'a yazmayı **yüzeyden** engelliyor: yazan araçlar MCP kaydına hiç girmiyor, yani 404 bile dönmüyor — öyle bir araç yok. Bir yolunu arama.`
      }

### Yöntem 2 — \`adt-tool.ps1\` (basit fallback, Python yoksa — SALT OKUNUR)
Bu klasörde hazır bir PowerShell script var: **\`adt-tool.ps1\`**. Kimlik doğrulama, Accept header, sertifika doğrulaması (zincir ya da NTT Studio'da onaylanan parmak izi) gibi detayları o halleder — sen tekrar icat etmeye çalışma.

**Script yalnızca OKUR: yalnızca GET/HEAD gönderir.** Başka bir \`-Method\` ya da bir \`-Body\` verirsen hiçbir istek göndermeden çıkış kodu 2 ile durur — bu bir arıza değil, bilinçli kapı. SAP'a yazma yalnızca 8787 üzerinden, DEV'de onay penceresiyle yapılır; bu sistemde o yol yoksa yazma yoktur, kullanıcıya söyle.

1. **Bir paketteki (DEVC) nesneleri listelemek** için:
   \`\`\`
   powershell -NoProfile -ExecutionPolicy Bypass -File "adt-tool.ps1" -Action package -Package "ZPM003"
   \`\`\`
   Çıktı ADT arama sonucu XML'idir: her nesne bir \`<adtcore:objectReference>\` (\`adtcore:type\`, \`adtcore:name\`, \`adtcore:description\`, \`adtcore:uri\`). Varsayılan en çok 200 sonuç; gerekirse \`-MaxResults 500\`.

2. **Herhangi bir ADT endpoint'ini okumak** için (örn. bir sınıfın kaynak kodu, bir CDS view tanımı vs.):
   \`\`\`
   powershell -NoProfile -ExecutionPolicy Bypass -File "adt-tool.ps1" -Action raw -Path "/sap/bc/adt/oo/classes/ZPM003_CL_AVLB_AMDP/source/main"
   \`\`\`
   \`-Path\` "/" ile başlamalı. Sorgu dizesi için \`-QueryString "a=1&b=2"\`; yalnızca durum kodu için \`-Method HEAD\`.

3. Script'in okuduğu bilgiler bu klasördeki \`.conn_adt\` dosyasından gelir — kullanıcıdan tekrar host/port/kimlik bilgisi isteme, zaten doğrulanmış durumda.
4. 401/403 alırsan kullanıcıya "kimlik bilgileri artık geçersiz, yeniden bağlan" de — TLS/DNS/port kombinasyonlarını rastgele denemeye başlama, bu sorun değil.

## Talimatlar
- \`.conn_adt\` içindeki kullanıcı adı/şifreyi asla loglama, ekrana basma veya başka bir dosyaya kopyalama.
- SAP'a yazma yalnızca 8787'deki ADT sunucusu üzerinden, yalnızca DEV sistemde ve NTT Studio'nun onay penceresiyle yapılır. \`.conn_adt\`'taki parolayla kendi HTTP isteğini kurma (Invoke-WebRequest, curl, requests…) — onaysız yazma yolu aramak da bu kapıyı aşmaktır.
- ABAP Cloud / Clean Core prensiplerine göre çalış (bkz. ana kimlik dosyası).
- Bu sistemle ilgili ADT REST API, RAP/CDS nesneleri veya diğer teknik detaylar hakkında kullanıcı soru sorarsa bu bağlam bilgisini kullan.

${NOTES_MARKER}

## Notlar
<!-- Bu bölümün altına serbestçe not ekleyebilirsin, yeniden bağlanınca korunur. -->
`;
}

function mergeWithExistingNotes(newContent: string, existingFilePath: string): string {
  if (!existsSync(existingFilePath)) return newContent;
  try {
    const existing = readFileSync(existingFilePath, "utf-8");
    const idx = existing.indexOf(NOTES_MARKER);
    if (idx === -1) return newContent;
    const preservedNotes = existing.slice(idx + NOTES_MARKER.length);
    const newIdx = newContent.indexOf(NOTES_MARKER);
    return newContent.slice(0, newIdx + NOTES_MARKER.length) + preservedNotes;
  } catch {
    return newContent;
  }
}

// `.saml_cookies.json` da en az `.conn_adt` kadar gizli: içindeki
// SAP_SESSIONID, süresi dolana kadar parolanın yerine geçen canlı bir oturum
// anahtarı. Tek girdilik liste iki girdiye çıktığı için döngüye çevrildi.
const GITIGNORE_ENTRIES = [".conn_adt", SAML_COOKIES_FILENAME];

function ensureGitignore(projectDir: string): void {
  const gitignorePath = path.join(projectDir, ".gitignore");
  try {
    if (!existsSync(gitignorePath)) {
      writeFileSync(gitignorePath, `${GITIGNORE_ENTRIES.join("\n")}\n`, "utf-8");
      return;
    }
    const content = readFileSync(gitignorePath, "utf-8");
    const lines = content.split(/\r?\n/).map((line) => line.trim());
    const missing = GITIGNORE_ENTRIES.filter((entry) => !lines.includes(entry));
    if (missing.length > 0) {
      appendFileSync(gitignorePath, `\n${missing.join("\n")}\n`, "utf-8");
    }
  } catch {
    // .gitignore best-effort, sessizce devam
  }
}

export async function connectToSystem(config: AppConfig, req: ConnectRequest): Promise<ConnectResult> {
  const language = config.language ?? "tr";
  const projectDir = computeProjectDir(config, req.customerPath, req.service);

  try {
    mkdirSync(projectDir, { recursive: true });
  } catch (err) {
    return { ok: false, verified: false, projectDir, message: connectMsg(language, "projectDirFailed", { error: (err as Error).message }) };
  }

  const host = req.service.host;
  const manualUrl = req.service.manualAdtUrl;

  if (!host && !manualUrl) {
    return {
      ok: false,
      verified: false,
      projectDir,
      message: connectMsg(language, "missingHostOrUrl")
    };
  }

  // Cloud/BTP sistemlerde client kavramı yok (SAML SSO / service-key ile
  // kimlik doğrulanır) ama bazı ADT endpoint'leri sap-client parametresi
  // olmadan 400/404 dönebiliyor. Kullanıcı client'ı boş bıraktıysa
  // varsayılan bir değer ata — kullanıcıya tekrar sormaya gerek yok.
  const isCloudSystem = req.service.type === "BTP/CLOUD";
  const credentials =
    isCloudSystem && !req.credentials.client.trim()
      ? { ...req.credentials, client: DEFAULT_CLOUD_CLIENT }
      : req.credentials;

  let finalUrl: string;
  const allNotes: string[] = [];
  let trustedCertificatesUpdate: Record<string, string> | undefined;
  let verify: Awaited<ReturnType<typeof verifyCredentials>>;

  // Sertifika sorusu kimlik bilgisi GÖNDERİLMEDEN dönülüyor: kullanıcı
  // onaylarsa (index.ts `certs:approve`) pin yazılıyor ve renderer bağlanmayı
  // baştan tekrarlıyor; ikinci turda pin eşleştiği için soru çıkmıyor.
  const certPromptResult = (prompt: CertTrustPrompt): ConnectResult => ({
    ok: false,
    verified: false,
    projectDir,
    message: connectMsg(language, prompt.kind === "changed" ? "certChanged" : "certUntrusted", { url: `${prompt.host}:${prompt.port}` }),
    trustedCertificates: trustedCertificatesUpdate,
    certPrompt: prompt
  });

  if (manualUrl) {
    const normalizedUrl = normalizeAdtBaseUrl(manualUrl);
    if (normalizedUrl !== manualUrl) {
      allNotes.push(`ADT URL normalize edildi (Fiori/UI path'i temizlendi): ${manualUrl} → ${normalizedUrl}`);
    }
    allNotes.push(`Manuel tanımlanan ADT URL doğrudan kullanılıyor: ${normalizedUrl}`);
    finalUrl = normalizedUrl;
    // Router BU DALDA DA geçirilmek zorunda. Eskiden `undefined` gidiyordu ve
    // bu doğruydu, çünkü `manualAdtUrl` yalnızca cloud sistemlerde dolabilir,
    // cloud sistemde de router yoktur. Artık on-prem sistemlere de ADT adresi
    // girilebiliyor: router arkasındaki böyle bir sisteme adres girildiği anda
    // doğrulama tüneli atlayıp doğrudan URL'e gider ve kurumsal ağ dışından
    // her zaman başarısız olurdu — üstelik hata "bağlantı hatası" olarak
    // görünür, router'ın atlandığına dair hiçbir iz bırakmazdı.
    const manualRouterString = req.service.routerString;
    if (manualRouterString) {
      allNotes.push(`SAProuter tanımlı: ${manualRouterString} — manuel ADT URL'i router üzerinden tünellenecek.`);
    }
    // Keşif bu dalda çalışmıyor, sertifika değerlendirmesi de onunla birlikte
    // atlanıyordu: manuel URL'li sistemlerde pin hiç yazılmıyor ve
    // karşılaştırılmıyordu. Artık iki dal aynı değerlendirmeden geçiyor.
    let manualParsed: URL | null = null;
    try {
      manualParsed = new URL(normalizedUrl);
    } catch {
      manualParsed = null;
    }
    if (manualParsed && manualParsed.protocol === "https:") {
      const assessment = await assessEndpointCertificate(
        manualParsed.hostname,
        manualParsed.port ? Number(manualParsed.port) : 443,
        config.trustedCertificates,
        manualRouterString
      );
      allNotes.push(...assessment.notes);
      trustedCertificatesUpdate = assessment.trustedCertificates;
      if (assessment.prompt) return certPromptResult(assessment.prompt);
    }
    verify = await verifyCredentials(
      normalizedUrl,
      credentials.username,
      credentials.password,
      credentials.client,
      undefined,
      manualRouterString,
      language,
      trustedCertificatesUpdate ?? config.trustedCertificates
    );
  } else {
    const routerString = req.service.routerString;
    if (routerString) {
      allNotes.push(`SAProuter tanımlı: ${routerString} — bağlantı router üzerinden tünellenecek.`);
    }
    const discovery = await discoverAdtEndpoint(
      host!,
      req.service.port,
      req.service.systemId || "",
      config.trustedCertificates,
      routerString
    );
    allNotes.push(...discovery.notes);
    trustedCertificatesUpdate = discovery.trustedCertificates;
    finalUrl = discovery.url;
    if (discovery.certPrompt) return certPromptResult(discovery.certPrompt);

    verify = await verifyCredentials(
      discovery.url,
      credentials.username,
      credentials.password,
      credentials.client,
      undefined,
      routerString,
      language,
      trustedCertificatesUpdate
    );

    // Sertifikası reddedilen birincil adres "ağ hatası" sayılmıyor: kullanıcı
    // alternatif adresin ilgisiz hatasını değil, sertifika mesajını görmeli.
    // Alternatif denendiğinde de aynı kabul kuralından geçiyor (o adresin
    // pin'i yoksa yalnızca zinciri doğrulanırsa bağlanılıyor).
    if (!verify.ok && verify.status !== 401 && !verify.tlsRejected && discovery.alternateUrl && !routerString) {
      allNotes.push(`Birincil URL (${discovery.url}) ağ seviyesinde başarısız oldu, alternatif deneniyor: ${discovery.alternateUrl}`);
      const altVerify = await verifyCredentials(
        discovery.alternateUrl,
        credentials.username,
        credentials.password,
        credentials.client,
        undefined,
        undefined,
        language,
        trustedCertificatesUpdate
      );
      if (altVerify.ok || altVerify.status === 401) {
        verify = altVerify;
        finalUrl = discovery.alternateUrl;
      }
    }
  }

  allNotes.push(verify.ok ? `Kimlik doğrulama başarılı (${finalUrl})` : `Kimlik doğrulama başarısız: ${verify.message}`);

  const routerString = req.service.routerString;
  let rfcBridge: RfcBridgeConfig | null = null;
  // SAML/SSO login sayfası tespit edilen sistemler (bkz. adtDiscovery.ts
  // looksLikeSamlLoginPage) için ayrı bir dal — RFC bridge GEREKMİYOR, çözüm
  // tarayıcı tabanlı bir SAML akışı. Önceden bu durumda da diğer TÜM
  // "!verify.ok" durumlarıyla aynı jenerik dala düşülüp .conn_adt/
  // sap-context.md HİÇ yazılmıyordu (canlı bulgu, 2026-09-02, "test"/SID-H
  // S/4HANA Cloud sistemi); sonra dosyalar yazılır oldu ama giriş akışını
  // kullanıcının/ajanın ELLE çalıştırması bekleniyordu. 2026-09-06'dan beri
  // akışı launcher'ın kendisi çalıştırıyor (performSamlLogin) — Playwright
  // yok, Python yok, elle kopyalanan .conn_adt satırı yok.
  //
  // `samlSystem` = bu sistem SAML kullanıyor; `samlVerified` = girişi de tuttu.
  // İkisi ayrı, çünkü Basic Auth'a dayanan adımlar (adt-tool.ps1 self-test)
  // giriş BAŞARILI olsa bile atlanmalı — o script hâlâ kullanıcı adı/şifre
  // gönderiyor ve bu sistemde kaçınılmaz olarak HTML giriş sayfası alacak.
  let samlSystem = false;
  let samlLogin: SamlLoginResult | null = null;
  let samlCookiesFile: string | null = null;
  let samlVerified = false;
  let samlFailureDetail = "";

  if (!verify.ok && routerString && !manualUrl && isRouterPermissionDenied(verify.message)) {
    const instanceNr = guessInstanceNumber(req.service.port) ?? "00";
    let ashost = host!;
    try {
      ashost = new URL(finalUrl).hostname;
    } catch {
      // finalUrl kullanılamıyorsa orijinal host'u kullan
    }
    rfcBridge = {
      ashost,
      sysnr: instanceNr,
      saprouter: routerString,
      bridgePort: await allocatePort(RFC_DEFAULT_PORT, "rfc", projectDir)
    };
    allNotes.push(
      "Router raw/native HTTPS'i reddetti ama native SAP protokolüne (DIAG/RFC) izin veriyor — " +
        "RFC bridge moduna geçiliyor (bkz. sap-context.md). Kimlik bilgileri bu launcher tarafından " +
        "HTTP ile doğrulanamadı; gerçek doğrulama RFC bridge kurulumu sırasında yapılmalı."
    );
  } else if (!verify.ok && !routerString && verify.status === null && !verify.tlsRejected && host) {
    // `!tlsRejected`: sertifikası reddedilen sunucu "erişilemez" DEĞİL; aynı
    // şifreyi başka bir kanaldan (RFC) denemek, kullanıcıya sertifika
    // sorununu göstermek yerine üstünü örterdi.
    // SAProuter YOK ama tüm ADT/HTTPS portları ağ/firewall seviyesinde
    // tamamen erişilemez (verify.status===null → hiçbir port HTTP yanıtı
    // vermedi, sadece 401/başka status DEĞİL). Canlı kanıt (müşteri F/SID-F,
    // 2026-09-02): bu durumda SAP'ın DIAG portu (host+diagPort) VE gateway
    // portu (aynı + 100, SAP'ın kendi 32xx/33xx kuralı) hâlâ açık olabiliyor
    // — Eclipse ADT'nin "SAP GUI connection" tabanlı projeleri tam olarak bu
    // yüzden RFC/SADT_REST_RFC_ENDPOINT üzerinden bağlanıyor (netstat ile
    // doğrulandı: eclipse.exe bu sisteme sadece gateway portundan bağlı,
    // HTTP(S) portlarına hiç bağlı değil). Gateway portu gerçekten açıksa
    // (ucuz bir TCP probe ile doğrulanıyor — VPN tamamen kapalıysa bu da
    // başarısız olur, boşuna RFC bridge denenmez) doğrudan/router'sız RFC
    // bridge moduna geçiyoruz.
    //
    // Koşuldan `!manualUrl` kaldırıldı: o guard "URL veren kullanıcı cloud
    // sistemi ekliyordur, DIAG portu yoktur" varsayımına dayanıyordu ve artık
    // on-prem sistemlere de ADT adresi girilebiliyor. Cloud sistemlerin `host`u
    // zaten null olduğu için bu dala hiç giremiyorlar — yani guard gereksizdi
    // ve sadece "URL'ini verdiğim on-prem sistem" durumunda RFC kaçış yolunu
    // sessizce kapatıyordu.
    const gatewayPort = req.service.port ? req.service.port + 100 : null;
    const gatewayReachable = gatewayPort ? await probeTcpPort(host, gatewayPort, 3000) : false;
    if (gatewayReachable) {
      const instanceNr = guessInstanceNumber(req.service.port) ?? "00";
      rfcBridge = {
        ashost: host,
        sysnr: instanceNr,
        saprouter: "",
        bridgePort: await allocatePort(RFC_DEFAULT_PORT, "rfc", projectDir)
      };
      allNotes.push(
        `Tüm ADT/HTTPS portları ağ seviyesinde erişilemez durumda (zaman aşımı/bağlantı hatası) ama SAP'ın native gateway portu (${host}:${gatewayPort}) erişilebilir — SAProuter YOK, doğrudan (router'sız) RFC bridge moduna geçiliyor. Bu, Eclipse ADT'nin "SAP GUI connection" tabanlı bağlantılarda kullandığı AYNI mekanizma (SADT_REST_RFC_ENDPOINT, canlı netstat ile doğrulandı). Kimlik bilgileri bu launcher tarafından HTTP ile doğrulanamadı; gerçek doğrulama RFC bridge kurulumu sırasında yapılmalı.`
      );
    } else {
      return {
        ok: false,
        verified: false,
        projectDir,
        message: verify.message,
        trustedCertificates: trustedCertificatesUpdate
      };
    }
  } else if (!verify.ok && verify.samlDetected) {
    samlSystem = true;
    allNotes.push(
      "Bu sistem SAML SSO gerektiriyor — Basic Auth ile atılan doğrulama isteği kimlik bilgilerini hiç kontrol etmeden bir HTML giriş sayfası döndürdü. " +
        "RFC bridge gerekmez; launcher SAML giriş akışını kendisi çalıştırıyor (Electron'un kendi Chromium penceresi, bkz. samlLogin.ts)."
    );

    // Kullanıcı isteği (2026-09-06): *"bu şekildeki sistemlerde otomatik
    // olarak bana dediği adımları kendi yapmalı ... arkada kendi tarayıcıyı
    // açsın otomatik halletsin"*. Önceden burada sadece bir NOT bırakılıyor,
    // giriş akışını kullanıcı (aslında ajan) elle çalıştırıyordu.
    samlLogin = await performSamlLogin({
      baseUrl: finalUrl,
      username: credentials.username,
      password: credentials.password,
      // İstemci giriş akışına da veriliyor: oturum, aşağıdaki doğrulamanın
      // soracağı istemcide açılsın (bkz. SamlLoginOptions.client).
      client: credentials.client,
      partitionKey: req.service.uuid,
      language,
      trustedCertificates: trustedCertificatesUpdate ?? config.trustedCertificates,
      knownIdpOrigins: config.samlIdpOrigins?.[req.service.uuid]
    });
    // Başarılı girişte SAP'nin yönlendirdiği IdP kaydediliyor: sonraki
    // girişlerde otomatik doldurmanın izin listesi bu (bkz. samlPolicy.ts).
    // `ok` yalnızca ADT'nin çerezi kabul ettiği hâlde true, yani IdP'nin
    // gerçekten bu sistemin oturumunu açtığı biliniyor.
    if (samlLogin.ok && samlLogin.idpOrigin) {
      try {
        saveSamlIdpOrigin(req.service.uuid, samlLogin.idpOrigin);
      } catch (err) {
        allNotes.push(`SAML IdP adresi kaydedilemedi: ${(err as Error).message}`);
      }
    }

    if (samlLogin.ok && samlLogin.jar) {
      const jar = samlLogin.jar;
      try {
        writeFileSync(path.join(projectDir, SAML_COOKIES_FILENAME), JSON.stringify(jar, null, 2), "utf-8");
        samlCookiesFile = SAML_COOKIES_FILENAME;
      } catch (err) {
        samlCookiesFile = null;
        samlFailureDetail = `çerez dosyası yazılamadı: ${(err as Error).message}`;
      }

      if (samlCookiesFile) {
        // Çerez ALINDI ≠ çerez GEÇERLİ. Bu doğrulama 2026-09-06'dan beri
        // giriş akışının İÇİNDE de yapılıyor (samlLogin.ts, `verifyWithCookies`
        // yoklaması) — yani buraya gelen bir çerezin ADT tarafından kabul
        // edildiği zaten biliniyor. Buradaki çağrı yine de duruyor: diskteki
        // jar'ın gerçekten yazıldığı hâliyle çalıştığını doğruluyor ve iki
        // dosya arasındaki sözleşme bozulursa (jar'ın şekli, çerez adları)
        // bunu sohbet açılmadan ÖNCE yakalıyor.
        const cookieHeader = Object.entries(jar.cookies)
          .map(([name, value]) => `${name}=${value}`)
          .join("; ");
        const cookieVerify = await verifyWithCookies(
          finalUrl,
          cookieHeader,
          credentials.client,
          undefined,
          language,
          trustedCertificatesUpdate ?? config.trustedCertificates
        );
        if (cookieVerify.ok) {
          samlVerified = true;
          allNotes.push(
            `SAML SSO girişi ${samlLogin.interactive ? "giriş penceresi üzerinden" : "arka planda (IdP oturumu zaten açıktı)"} tamamlandı ve oturum çerezi ADT'ye karşı doğrulandı — .conn_adt'a ADT_SAML_COOKIES_FILE=${SAML_COOKIES_FILENAME} yazıldı.`
          );
        } else {
          samlFailureDetail = `giriş tamamlandı ama oturum çerezi ADT'ye karşı doğrulanamadı: ${cookieVerify.message}`;
        }
      }
    } else if (samlLogin) {
      samlFailureDetail = samlLogin.message;
    }

    if (!samlVerified) {
      allNotes.push(
        `SAML SSO otomatik girişi tamamlanamadı (${samlFailureDetail}). .conn_adt yine de yazılıyor — sisteme yeniden bağlanmayı dene; sürerse %sap-adt skill'indeki login_saml_sso.py ile elle giriş yapılabilir.`
      );
    }
  } else if (!verify.ok) {
    return {
      ok: false,
      verified: false,
      projectDir,
      message: verify.message,
      trustedCertificates: trustedCertificatesUpdate
    };
  }

  // Tier tek yerden okunuyor: hem `.conn_adt`'a yazılan satır hem de hangi ADT
  // skill'inin kurulacağı (yazan motor mu, sarmalayıcı mı) aynı değerden
  // çıksın diye. İkisi ayrı okunsaydı biri DEV diğeri QA diyebilirdi.
  const systemTier: SystemTier | null = config.systemTiers?.[req.service.uuid] ?? null;

  // Beklenen bağlantı tek yerden: `.conn_adt`'ye yazılan adres/client/kullanıcı
  // ile 8787'deki sunucunun ortamına verilen değer bu nesnenin kendisi. Sunucu
  // her araç çağrısında ikisini karşılaştırıyor (`ntt_binding.py`); ayrı
  // hesaplansalardı meşru bir bağlantıda da farklı çıkabilirlerdi.
  const sapBinding = sapBindingFor(credentials, finalUrl, rfcBridge?.bridgePort);

  // Sistem kaydı (sapSystems.ts): jeton ve portlar sistem başına. Aynı klasöre
  // yeniden bağlanmak jetonu koruyor; açık bölmelerin ortamı geçerli kalıyor.
  const system = upsertSystem(projectDir, {
    uuid: req.service.uuid,
    systemId: req.service.systemId || req.service.name,
    client: credentials.client.trim(),
    user: credentials.username.trim().toUpperCase(),
    tier: systemTier
  });
  setSystemRfcPort(projectDir, rfcBridge?.bridgePort ?? null);

  const connAdtPath = path.join(projectDir, ".conn_adt");
  try {
    const certPin = pinForUrl(trustedCertificatesUpdate ?? config.trustedCertificates, finalUrl);
    writeFileSync(connAdtPath, buildConnAdt(req, credentials, sapBinding, finalUrl, rfcBridge, samlCookiesFile, systemTier, certPin), "utf-8");
  } catch (err) {
    return { ok: false, verified: verify.ok, projectDir, message: connectMsg(language, "connAdtWriteFailed", { error: (err as Error).message }) };
  }
  ensureGitignore(projectDir);

  // Skill kurulumu, otomatik başlatmalardan ÖNCE yapılıyor: aşağıdaki iki
  // başlatıcı da önce proje kopyasına, sonra toolkit köküne bakıyor.
  //
  // Rol + sistem önem derecesi burada devreye giriyor. Rol neyin kurulacağını
  // belirliyor; tier yalnızca ADT motorunun hangisi olacağını (yazan /
  // salt okunur) ve katalog skill'lerini. Yazma skill'leri 2026-09-23'ten beri
  // her sistemde kuruluyor ve DEV dışında yazmayı KENDİLERİ reddediyor (bkz.
  // `planSkills`). Rol seçilmemişse en dar profil (modül danışmanı) kullanılır —
  // varsayılan geniş olursa kimse daraltmaz.
  const skillInstall = installSkillsIntoProject(projectDir, {
    profile: config.skillProfile ?? undefined,
    tier: systemTier
  });

  // Çoklu sistem: başka sistemlerin köprülerine dokunulmuyor. Bu sistem
  // önceki bağlantısında köprü kullanıp artık kullanmıyorsa yalnız onunki kapanır.
  if (!rfcBridge) stopRfcBridge(projectDir);

  let toolTest = { ok: false, detail: "RFC bridge modunda adt-tool.ps1 self-test atlandı" };
  let rfcOutcome: RfcBridgeOutcome | null = null;

  if (rfcBridge) {
    const embedded = getEmbeddedRfcRuntime();
    const pythonPath = embedded?.pythonPath || "py";
    const sapnwrfcHome = embedded?.sapnwrfcHome;
    rfcOutcome = await attemptRfcBridgeAutoStart(skillInstall, projectDir, rfcBridge, credentials, pythonPath, language, sapnwrfcHome);
    allNotes.push(rfcOutcome.detailNote);
  } else if (samlSystem) {
    // adt-tool.ps1 self-test'i burada da atlanıyor — bu script de aynı
    // Basic Auth + finalUrl'i kullanıyor, SAML sistemde o da kaçınılmaz
    // olarak HTML sayfası alıp "self-test BAŞARISIZ" diyecekti; bu yanıltıcı
    // "TLS/sertifika sorunu" notunu (gerçek sebep SAML olduğu için) hiç
    // üretmemek için hiç çalıştırılmıyor.
    toolTest = { ok: false, detail: "Bu sistem SAML SSO gerektiriyor — adt-tool.ps1 self-test atlandı (aynı sebep, Basic Auth çalışmıyor)." };
  } else {
    try {
      writeFileSync(path.join(projectDir, "adt-tool.ps1"), buildAdtToolScript(), "utf-8");
      toolTest = await testAdtToolScript(projectDir);
    } catch {
      // yardımcı script best-effort, kritik değil ama toolTest.ok=false kalır ve context'e not düşülür
    }
  }

  // ADT sunucusu (DEV'de %sap-adt, aksi hâlde %sap-adt-readonly; port 8787) — RFC bridge
  // kimlik doğrulaması kesin başarısız olduysa (credentialsInvalid, sohbet
  // hiç açılmayacak) başlatmaya çalışmanın anlamı yok; diğer tüm durumlarda
  // (router'lı/router'sız, doğrulanmış/doğrulanamamış) başlatılır.
  let readonlyOutcome: ReadonlyServerOutcome | null = null;
  if (!rfcBridge || !rfcOutcome?.credentialsInvalid) {
    readonlyOutcome = await attemptReadonlyServerAutoStart(skillInstall, projectDir, await allocatePort(ADT_DEFAULT_PORT, "adt", projectDir), {
      sid: req.service.systemId,
      client: credentials.client.trim(),
      user: credentials.username.trim().toUpperCase()
    }, systemTier ?? "QA", sapBinding, system.token);
    // Boştaki sistemi uyutma (systemSleep.ts): uyanınca AYNI ayarlarla, aynı
    // portta ve yeni jetonla yeniden açılsın. Köprü doğrulaması (45 sn) burada
    // tekrarlanmıyor: bağlantı bir kez doğrulandı, köprü yalnız yeniden başlıyor.
    if (readonlyOutcome.started) {
      const adtPort = readonlyOutcome.port;
      const identity = { sid: req.service.systemId, client: credentials.client.trim(), user: credentials.username.trim().toUpperCase() };
      setSystemRestarter(projectDir, async (token) => {
        if (rfcBridge) {
          const scriptPath = pickServerScript(projectDir, skillInstall.toolkitRoot, ["sap-adt-router-bridge", "scripts", "adt_rfc_bridge.py"]);
          const embedded = getEmbeddedRfcRuntime();
          if (scriptPath) {
            const r = await startRfcBridge({ projectDir, scriptPath, pythonPath: embedded?.pythonPath || "py", bridgePort: rfcBridge.bridgePort, sapnwrfcHome: embedded?.sapnwrfcHome });
            if (!r.ok) return false;
          }
        }
        const out = await attemptReadonlyServerAutoStart(skillInstall, projectDir, adtPort, identity, systemTier ?? "QA", sapBinding, token);
        return out.started && out.port === adtPort;
      });
    }
    // Kademe `.conn_adt`'deki satırla aynı kuraldan (`buildConnAdt`: işaretsiz
    // sistem QA) ama sunucuya ortamdan gidiyor: `.conn_adt`'yi ajan
    // düzenleyebiliyor, sunucunun ortamını düzenleyemiyor.
    allNotes.push(readonlyOutcome.detailNote);
  }

  const contextFile = path.join(projectDir, "sap-context.md");
  const generated = buildContextMarkdown(req, finalUrl, allNotes, toolTest, skillInstall, rfcBridge, rfcOutcome, readonlyOutcome, {
    system: samlSystem,
    verified: samlVerified,
    interactive: samlLogin?.interactive ?? false,
    failureDetail: samlFailureDetail
  }, systemTier);
  const finalContent = mergeWithExistingNotes(withAdtPort(generated, readonlyOutcome?.port ?? system.adtPort ?? ADT_DEFAULT_PORT), contextFile);

  try {
    writeFileSync(contextFile, finalContent, "utf-8");
    // Reçete bloğu yeniden üretilen dosyaya geri basılıyor: reçete ayrı bir
    // dosyada (project-brief.json) duruyor ama sap-context.md her bağlanışta
    // sıfırdan yazıldığı için yansıması burada tazelenmezse ikinci bağlanışta
    // kaybolurdu.
    syncBriefIntoContext(projectDir);
  } catch (err) {
    return { ok: false, verified: verify.ok, projectDir, message: connectMsg(language, "contextWriteFailed", { error: (err as Error).message }) };
  }

  const skillNote = skillInstall.toolkitRoot ? skillNoteFor(language, skillCountForNotice(skillInstall)) : "";
  // SAP'ye ulaşıldı ama 8787 açılmadıysa sonuç bunu söylemeli (rozet, ilk balon).
  const finish = (r: ConnectResult): ConnectResult =>
    withAgentAccess(r, readonlyOutcome ? { started: readonlyOutcome.started, failure: readonlyOutcome.failure ?? readonlyOutcome.detailNote } : null, language);

  if (rfcBridge && rfcOutcome) {
    if (rfcOutcome.credentialsInvalid) {
      return finish({
        ok: false,
        verified: false,
        projectDir,
        message: rfcOutcome.verifyMessage,
        trustedCertificates: trustedCertificatesUpdate
      });
    }
    return finish({
      ok: true,
      verified: rfcOutcome.verified,
      projectDir,
      message: rfcOutcome.started
        ? rfcOutcome.verified
          ? connectMsg(language, "rfcBridgeVerified", { skillNote })
          : connectMsg(language, "rfcBridgeRunningUnverified", { skillNote, detail: rfcOutcome.verifyMessage || rfcOutcome.detailNote })
        : connectMsg(language, "rfcBridgeAutoStartFailed", { skillNote, detail: rfcOutcome.detailNote }),
      trustedCertificates: trustedCertificatesUpdate,
      effectiveClient: credentials.client
    });
  }

  if (samlSystem) {
    if (samlVerified) {
      return finish({
        ok: true,
        verified: true,
        projectDir,
        message: connectMsg(language, samlLogin?.interactive ? "samlAutoVerified" : "samlAutoVerifiedSilent", {
          skillNote,
          url: finalUrl
        }),
        trustedCertificates: trustedCertificatesUpdate,
        effectiveClient: credentials.client
      });
    }
    return finish({
      ok: true,
      verified: false,
      projectDir,
      message: connectMsg(language, "samlSetupNeeded", { skillNote, detail: samlFailureDetail }),
      trustedCertificates: trustedCertificatesUpdate,
      effectiveClient: credentials.client
    });
  }

  return finish({
    ok: true,
    verified: true,
    projectDir,
    message: toolTest.ok
      ? connectMsg(language, "verifiedOpening", { skillNote, url: finalUrl })
      : connectMsg(language, "verifiedButSelfTestFailed", { skillNote, url: finalUrl }),
    trustedCertificates: trustedCertificatesUpdate,
    effectiveClient: credentials.client
  });
}
