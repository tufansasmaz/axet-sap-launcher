import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { app } from "electron";
import type { Database as SqliteDatabase } from "better-sqlite3";

// ---------------------------------------------------------------------------
// axet-code'un KENDİ oturum veritabanı (salt-okunur)
// ---------------------------------------------------------------------------
// axetChat.ts cevabı EKRANDAN okumak yerine bu veritabanından okuyor. Neden:
// axet-code'un TUI'si tam ekran bir Bubble Tea arayüzü; canlı ölçümde ANSI
// dizileri temizlendikten sonra bile cevap, kenarlıklar/yan panel/spinner
// artıklarıyla iç içe geçmiş okunamaz bir metin olarak çıkıyordu (2026-09-04
// pty denemesi). Aynı cevap ise bu veritabanında tertemiz duruyor:
//
//   messages(id, session_id, role, parts TEXT, model, created_at, ...)
//   parts = [{"type":"text","data":{"text":"..."}},
//            {"type":"tool_call","data":{"name":"view","input":"{...}"}},
//            {"type":"finish","data":{"reason":"stop"}}]
//
// Yani hem cevap metni hem de ARAÇ ÇAĞRILARI burada — kullanıcının istediği
// "arkada ne yapıyor" bilgisi de (`run -v` stderr'inde hiç düşmeyen o bilgi)
// buradan geliyor.
//
// ÖLÇÜM (2026-09-04, 281 MB'lık gerçek proje veritabanı, Electron içinde):
// açılış 15 ms, oturum sorgusu 5 ms, artımlı mesaj sorgusu 0 ms. Yani 250 ms
// aralıklı yoklama serbest.
//
// NEDEN better-sqlite3 (native): axet-code veritabanlarını WAL kipinde tutuyor
// (header baytı 18/19 = 2). Saf JS/WASM sqlite okuyucuları (denendi:
// node-sqlite3-wasm) WAL için gereken paylaşımlı belleği kuramadığından her
// dosyada "unable to open database file" veriyor. Native sürüm gerekiyordu.
// ---------------------------------------------------------------------------

/** `parts` dizisindeki tek bir öğe. Sadece kullandığımız alanlar. */
export interface AxetPart {
  type: string;
  data?: {
    /** `tool_call` için çağrı kimliği (`toolu_bdrk_...`). Tekrar bildirimi bununla önleniyor. */
    id?: string;
    /**
     * `tool_result` için, ait olduğu çağrının kimliği. Alan adı çağrı
     * tarafındakinden FARKLI (`id` değil) — canlı veriyle doğrulandı; sonucu
     * `id` ile aramak sessizce hiçbir şey bulmuyordu.
     */
    tool_call_id?: string;
    text?: string;
    name?: string;
    input?: string;
    /**
     * `tool_call` için: argümanlar TAMAMLANDI mı?
     *
     * Araç çağrısı veritabanına AKARKEN yazılıyor — ilk gördüğümüz hâlinde
     * `input` yarım bir JSON metni olabiliyor (`{"question": "Sevdi`). Girdiyi
     * okuması gereken her yer bunu beklemeli (bkz. axetHeadless.ts yoklaması).
     */
    finished?: boolean;
    reason?: string;
    /**
     * `finish` için, `reason: "error"` olduğunda sağlayıcının kısa hata
     * başlığı (`"Bad Request"`) ve ayrıntısı. Ayrıntı bazen düz metin,
     * bazen nesne geliyor — bozuk geçmiş teşhisi (bkz. axetChatRecovery.ts)
     * ikisini de tarıyor.
     */
    message?: string;
    details?: unknown;
    is_error?: boolean;
    /**
     * `tool_result` için aracın döndürdüğü ham gövde. `is_error` GÜVENİLİR
     * DEĞİL: canlı ölçümde (2026-09-04) bir MCP çağrısı "HTTP error 500 …
     * Integration … is in state 'ERROR'" döndürdüğü hâlde `is_error: false`
     * yazıyordu. Bozuk entegrasyon teşhisi bu yüzden metne bakıyor
     * (connectorHealth.ts).
     */
    content?: string;
  };
}

/**
 * Bu `finish` parçası, oturumun GEÇMİŞİNİN artık kullanılamaz olduğunu mu
 * söylüyor?
 *
 * Sağlayıcı, cevabı gelmemiş bir `tool_use` bloğu taşıyan geçmişi topluca
 * reddediyor:
 *
 *   400 Bad Request  `tool_use` ids were found without `tool_result`
 *                    blocks immediately after: toolu_…
 *
 * Ayrım kritik: bu hata TURA değil GEÇMİŞE ait. Sıradan bir sağlayıcı
 * hatasında (403, EOF) tekrar denemek işe yarıyor; burada aynı oturuma
 * yazılan HER sonraki mesaj da aynı 400'ü alıyor. Kullanıcının gördüğü tek
 * şey ardarda boş cevaplar oluyor (2026-09-08 ölçümü).
 *
 * Ölçüt iki anahtar kelimenin BİRLİKTE geçmesi. Tek başına `tool_use` bir
 * araç adında da geçebilir; ikisi birden yalnızca bu hatada bir araya
 * geliyor. Ayrıntı alanı bazen düz metin bazen nesne geldiği için ikisi de
 * metne çevriliyor.
 */
export function finishPoisonsHistory(part: AxetPart | undefined): boolean {
  const text = finishErrorText(part);
  return text.includes("tool_use") && text.includes("tool_result");
}

/**
 * Bir hata `finish`'inin okunabilir metni — `finish` değilse boş.
 *
 * Ayrı bir işlev, çünkü iki teşhis de (`finishPoisonsHistory`,
 * `finishAuthFailure`) aynı iki alana bakıyor ve `details` bazen düz metin
 * bazen nesne geliyor. Kopyalanmış bir düzleştirici, birinde düzeltilen bir
 * eksiğin diğerinde yaşamaya devam etmesi demekti.
 */
function finishErrorText(part: AxetPart | undefined): string {
  if (!part || part.type !== "finish") return "";
  const details = part.data?.details;
  return `${part.data?.message ?? ""} ${
    typeof details === "string" ? details : details === undefined ? "" : JSON.stringify(details)
  }`;
}

/**
 * Bu `finish` parçası, taşıyıcının KİMLİĞİNİN düştüğünü mü söylüyor?
 *
 * 2026-09-09 ölçümü: sohbet 13:15:59'a kadar 14 tur sorunsuz çalıştı, sonra
 * her tur şu `finish` ile bitti ve veritabanında o andan sonra tek bir
 * başarılı tur kalmadı:
 *
 *   reason: "error"  message: "Forbidden"
 *   details: POST ".../invoke-with-response-stream/v1/messages": 403 Forbidden
 *
 * Arıza SÜRECE yapışık, oturuma değil: yeni bir axet-code oturumu açmak (ki
 * kullanıcı "yeniden üret" ile tam olarak bunu yaptı, dört kez) hiçbir şey
 * değiştirmiyor, çünkü jeton aynı süreçte duruyor. Kurtarma yolu bunu zaten
 * biliyor — `AxetFailureKind` "auth" görünce süreci yeniliyor. Eksik olan tek
 * şey arızanın oraya ULAŞMASIYDI: turun kendi 403'ü axet-code'un günlüğüne
 * ERROR satırı olarak hiç düşmüyor, yalnızca burada, veritabanında duruyor.
 *
 * Ölçüt `axetCodeLog.ts` `RE_AUTH` ile bilinçli olarak AYNI: iki kapı da aynı
 * arızayı arıyor, biri günlükte biri veritabanında, ve birinde genişletilen
 * bir ölçütün diğerinde dar kalması sessiz bir kör nokta olurdu.
 */
export function finishAuthFailure(part: AxetPart | undefined): boolean {
  if (part?.data?.reason !== "error") return false;
  const text = finishErrorText(part);
  // Politika engeli de 403 dönüyor ama kimlikle ilgisi yok: süreci yenileyip
  // aynı içeriği tekrar göndermek onu kaldırmaz (bkz. `finishPolicyBlock`).
  if (RE_POLICY_BLOCK.test(text)) return false;
  return RE_FINISH_AUTH.test(text);
}

/**
 * Portalın güvenlik politikası bu isteği İÇERİĞİ yüzünden mi reddetti?
 *
 *   403 Forbidden {"error":"request_blocked","message":"This request is not
 *   allowed under the current security policy. The event has been logged for
 *   review."}
 *
 * Ölçülen olay (2026-10-06, DA8): uygulama bunu yetki hatası sayıp süreci
 * yeniledi ve aynı içeriği bir kez daha gönderdi — yine engellendi, yine
 * incelemeye kaydedildi. Engel içeriğe bağlı; tekrar denemek kaldırmıyor.
 */
export function finishPolicyBlock(part: AxetPart | undefined): boolean {
  if (part?.data?.reason !== "error") return false;
  return RE_POLICY_BLOCK.test(finishErrorText(part));
}

/** Bkz. `axetCodeLog.ts` — ölçüt bilerek aynı. */
const RE_POLICY_BLOCK = /request_blocked|not allowed under the current security policy/i;

/** Bkz. `axetCodeLog.ts` `RE_AUTH` — ölçüt bilerek aynı. */
const RE_FINISH_AUTH =
  /\b(?:401|403)\s+[A-Z]|\bforbidden\b|\bunauthorized\b|invalid[_ ]grant|token (?:has )?expired|authentication failed/i;

export interface AxetDbMessage {
  id: string;
  role: string;
  parts: AxetPart[];
  /** Unix saniye. Şemadaki "milliseconds" yorumu YANLIŞ — canlı veriyle doğrulandı. */
  createdAt: number;
}

interface MessageRow {
  id: string;
  role: string;
  parts: string;
  created_at: number;
}

// ---------------------------------------------------------------------------
// Modülün yüklenmesi
// ---------------------------------------------------------------------------
// Paketlenmiş uygulamada .node dosyası app.asar İÇİNDE değil, electron-builder
// `asarUnpack` ile açtığı app.asar.unpacked altındadır. Normalde better-sqlite3
// kendi yolunu bulur; bulamazsa ikinci denemede yolu açıkça veriyoruz —
// aksi hâlde hata, "sqlite yüklenemedi" değil, anlamsız bir MODULE_NOT_FOUND
// olarak çıkar.
type DatabaseCtor = new (path: string, options?: Record<string, unknown>) => SqliteDatabase;

// STATİK import DEĞİL, bilinçli olarak: ikili eksik ya da yüklenemezse (bkz.
// build/ensureSqlite.cjs) statik bir import main process'i AÇILIŞTA düşürürdü.
// Burada ise yalnızca bu özellik kapanıyor ve sohbet `run` yoluna düşüyor.
//
// `createRequire` açıkça çağrılıyor: derleme çıktısı ESM ve oradaki `require`,
// electron-vite'ın enjekte ettiği bir uyumluluk kabuğu. Ona yaslanmak, bir
// derleme aracı ayarının bu özelliği sessizce kapatabilmesi demekti.
const nodeRequire = createRequire(import.meta.url);

let ctor: DatabaseCtor | null = null;
let loadError = "";

// better-sqlite3 13'ten beri ikili N-API'li ve paketin İÇİNDE geliyor
// (`prebuilds/<platform>-<mimari>.node`); `build/Release` artık hiç oluşmuyor.
function unpackedBindingPath(): string {
  return join(
    app.getAppPath().replace("app.asar", "app.asar.unpacked"),
    "node_modules",
    "better-sqlite3",
    "prebuilds",
    `${process.platform}-${process.arch}.node`
  );
}

function loadCtor(): DatabaseCtor | null {
  if (ctor || loadError) return ctor;
  try {
    ctor = nodeRequire("better-sqlite3") as DatabaseCtor;
  } catch (error) {
    loadError = error instanceof Error ? error.message : String(error);
    ctor = null;
  }
  return ctor;
}

/** Yükleme başarısızsa sebebi — çağıran tarafın `run` kipine düşebilmesi için. */
export function sessionDbLoadError(): string {
  loadCtor();
  return loadError;
}

// ---------------------------------------------------------------------------
// Veritabanının YERİ
// ---------------------------------------------------------------------------
// axet-code `.axet-code` klasörünü cwd'den YUKARI DOĞRU arıyor; cwd'de yoksa
// üst dizindekini kullanıyor. Canlı doğrulama (2026-09-04): cwd
// `...\Temp\axprobe` iken oturumlar `...\Temp\.axet-code` altına yazıldı.
// Bunu birebir taklit etmezsek boş/yanlış bir veritabanını yoklarız ve cevap
// hiç gelmemiş gibi görünür.
//
// KLASÖR VARSA YUKARI ÇIKILMIYOR — dosya henüz yazılmamış olsa bile.
// Ölçülmüş arıza (2026-09-07, SID-J): proje klasörü 14:11'de açıldı, skiller
// `<cwd>/.axet-code/skills/` altına 14:12'de kuruldu, ama axet-code kendi
// `axet-code.db` dosyasını ancak spawn olunca (14:14:24) yarattı. Oturum
// kurulumu ondan ÖNCE çözdüğü için tarama yukarı çıkıp ortak ata klasördeki
// (`...\aXet SAP Projects\.axet-code`) ÜÇ HAFTALIK veritabanına bağlandı.
// Kanıt: o klasörün `.db` ve `-wal` dosyaları 18 Ağustos'tan beri
// yazılmamışken `-shm` damgası 14:14:28 — yani oraya yalnızca OKUYUCU
// bağlandı, o okuyucu da bizdik. Cevap 7 saniyede hazırdı, kılıf beş dakikalık
// zaman aşımını doldurdu ve turu yeniden gönderdi. Ata klasörde `.axet-code`
// bulunan HER yeni sistemin ilk mesajı bu tuzağa düşüyordu.
//
// Klasörün varlığı yeterli işaret: skill kurulumu (sapToolkit.ts) onu bizim
// açtığımız için axet-code veritabanını oraya yazacak. Dosya yokken de yol
// döndürülüyor; `openDb` o aralıkta sessizce `null` veriyor (bkz. aşağısı).
export function resolveSessionDb(cwd: string): string | null {
  let dir = cwd;
  for (let depth = 0; depth < 24; depth += 1) {
    const home = join(dir, ".axet-code");
    const candidate = join(home, "axet-code.db");
    if (existsSync(candidate)) return candidate;
    if (existsSync(home)) return candidate;
    const parent = dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return null;
}

// Aynı dosyaya her yoklamada yeniden bağlanmak, 281 MB'lık bir WAL
// veritabanında gereksiz iş. Tutamak yol başına önbellekleniyor.
const handles = new Map<string, SqliteDatabase>();

function openDb(dbPath: string): SqliteDatabase | null {
  const cached = handles.get(dbPath);
  if (cached) return cached;
  const Ctor = loadCtor();
  if (!Ctor) return null;
  // Dosya HENÜZ yoksa bu bir yükleme arızası DEĞİL: `resolveSessionDb` artık
  // axet-code'un yazacağı yolu, o yazmadan önce de döndürüyor. Denemeye
  // girseydik `fileMustExist` patlar, `loadError` dolar ve
  // `sessionDbLoadError()` TUI kipini kalıcı olarak kapatırdı — halbuki
  // beklenen şey, birkaç saniye sonra dosyanın belirmesi.
  if (!existsSync(dbPath)) return null;
  const attempts: Array<Record<string, unknown>> = [
    { readonly: true, fileMustExist: true },
    { readonly: true, fileMustExist: true, nativeBinding: unpackedBindingPath() }
  ];
  for (const options of attempts) {
    try {
      const db = new Ctor(dbPath, options);
      handles.set(dbPath, db);
      return db;
    } catch (error) {
      loadError = error instanceof Error ? error.message : String(error);
    }
  }
  return null;
}

export function closeSessionDbs(): void {
  for (const db of handles.values()) {
    try {
      db.close();
    } catch {
      // Kapatılamayan tutamak sürecin sonunda zaten serbest kalıyor.
    }
  }
  handles.clear();
}

function parseParts(raw: string): AxetPart[] {
  try {
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as AxetPart[]) : [];
  } catch {
    return [];
  }
}

/**
 * İki metni KARŞILAŞTIRILABİLİR biçime indirger: harf ve rakam dışındaki her
 * şey tek boşluğa iniyor.
 *
 * NEDEN GEREKLİ — ölçülmüş, tahmin değil (2026-09-04). Prompt'u pty'ye
 * yazıyoruz, ama axet-code'un veritabanına düşen metin YAZDIĞIMIZIN AYNISI
 * DEĞİL: bazı karakterler yolda düşüyor. Gönderilen
 *
 *   "KURAL — uygulama bağlantısı araçları: ... outlook → df6566e3-…"
 *
 * veritabanına
 *
 *   "KURAL  uygulama bağlantısı araçları: ... outlook  df6566e3-…"
 *
 * olarak indi: em-dash (—) ve ok (→) yok oldu, Türkçe harfler (ç, ğ, ş, ı)
 * sağ salim geçti. Yani süzgeç Latin dışındaki noktalama işaretlerine takılıyor.
 *
 * Sonucu ciddiydi: turun bittiğini anlamak için gönderdiğimiz metinden
 * türetilen bir iğneyi veritabanında arıyoruz, iğne eşleşmeyince tur hiç
 * "başladı" sayılmadı ve cevap 189 saniyedir hazır beklerken arayüz beş
 * dakikalık zaman aşımını doldurdu. Aynı kilit, KULLANICI kendi mesajında bir
 * tire ya da emoji kullansa da oluşurdu.
 *
 * Bu yüzden eşleştirme artık hiçbir noktalama işaretine güvenmiyor. Harf ve
 * rakam yeter: 80 karakterlik bir iğnede yanlış eşleşme için fazlasıyla sinyal
 * var.
 */
export function matchKey(text: string): string {
  return text.replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

/**
 * Gönderdiğimiz prompt'u İÇEREN kullanıcı mesajını bulup oturum kimliğini
 * döndürür. `needle` `matchKey`'den GEÇMİŞ olmalı — karşılaştırma iki tarafta
 * da o biçimde yapılıyor.
 *
 * Neden metinle eşleştiriyoruz da "en yeni oturum"u almıyoruz: aynı klasörde
 * aynı anda birden fazla sohbet açık olabilir (uygulama buna izin veriyor) ve
 * "en yeni" yanlış sohbetin oturumunu verip iki konuşmayı birbirine karıştırır.
 */
export function findSessionByPrompt(dbPath: string, sinceEpochSec: number, needle: string): string | null {
  const db = openDb(dbPath);
  if (!db) return null;
  try {
    const rows = db
      .prepare(
        "SELECT id, session_id, parts FROM messages WHERE role='user' AND created_at>=? ORDER BY created_at DESC LIMIT 40"
      )
      .all(sinceEpochSec) as Array<{ session_id: string; parts: string }>;
    for (const row of rows) {
      const text = parseParts(row.parts)
        .filter((p) => p.type === "text")
        .map((p) => p.data?.text ?? "")
        .join("");
      if (matchKey(text).includes(needle)) return row.session_id;
    }
  } catch {
    return null;
  }
  return null;
}

/**
 * Verilen andan sonra açılmış EN YENİ oturum.
 *
 * `findSessionByPrompt` metin eşleşmesine dayanıyor ve TUI prompt'u yazarken
 * kırpabiliyor (uzun satırlar, otomatik tamamlama); bu yüzden bir yedek
 * gerekiyor. Tek başına kullanılmıyor — yalnızca metin eşleşmesi tutmadığında.
 */
export function newestSessionSince(dbPath: string, sinceEpochSec: number): string | null {
  const db = openDb(dbPath);
  if (!db) return null;
  try {
    const row = db
      .prepare("SELECT id FROM sessions WHERE created_at>=? ORDER BY created_at DESC LIMIT 1")
      .get(sinceEpochSec) as { id: string } | undefined;
    return row?.id ?? null;
  } catch {
    return null;
  }
}

/**
 * Bir oturumun bağlam büyüklüğü — SON isteğin girdi + çıktı jeton sayısı.
 *
 * `sessions.prompt_tokens` KÜMÜLATİF DEĞİL: axet-code her asistan cevabından
 * sonra o isteğin kullanımını yazıyor, yani alan "bu oturum toplam ne harcadı"
 * değil "en son istekte bağlam ne kadar doluydu" sorusunun cevabı. Jeton
 * sınırını ilgilendiren de tam olarak budur.
 *
 * ÖLÇÜM (2026-09-04, canlı veritabanı): bağlayıcılar açıkken tek soruluk bir
 * mail turu bile `prompt_tokens ≈ 153.000` ile başlıyor — 92 araçlık katalog
 * bağlamın altıda birini daha ilk mesajda dolduruyor. Yani sınıra, uzun bir
 * sohbette sanılandan çok daha çabuk yaklaşılıyor.
 */
export function sessionTokens(dbPath: string, sessionId: string): number {
  const db = openDb(dbPath);
  if (!db) return 0;
  try {
    const row = db
      .prepare("SELECT prompt_tokens, completion_tokens FROM sessions WHERE id=?")
      .get(sessionId) as { prompt_tokens: number | null; completion_tokens: number | null } | undefined;
    if (!row) return 0;
    return (row.prompt_tokens ?? 0) + (row.completion_tokens ?? 0);
  } catch {
    return 0;
  }
}

/**
 * Bir oturumun başlığı — `sessions.title`. Oturum yoksa `null`.
 *
 * Sohbet–oturum bağının DOĞRULAMASI bu (bkz. axetSessionBinding.ts): bağ
 * diskte duruyor, ama oturum aradan silinmiş ya da başkası tarafından yeniden
 * adlandırılmış olabilir. Başlık beklediğimiz değilse bağa güvenilmiyor.
 */
export function sessionTitle(dbPath: string, sessionId: string): string | null {
  const db = openDb(dbPath);
  if (!db) return null;
  try {
    const row = db.prepare("SELECT title FROM sessions WHERE id=?").get(sessionId) as
      | { title: string | null }
      | undefined;
    if (!row) return null;
    return row.title ?? "";
  } catch {
    return null;
  }
}

export interface SessionPeriodStats {
  /** prompt_tokens + completion_tokens toplamı (son tur bağlam büyüklüğü proxy'si). */
  tokens: number;
  /** Dönemde açılmış oturum sayısı (kaba "tur" sayacı). */
  sessions: number;
  /** Oturum başına ortalama süre (sn) — first/last mesaj farkından; veri yoksa null. */
  avgDurationSec: number | null;
}

/**
 * Verilen zaman aralığında açılmış oturumların özet istatistikleri.
 *
 * NOT: `sessions.prompt_tokens` SON isteğin bağlam büyüklüğü; kümülatif
 * harcama değil. Yine de "bu oturumda ne kadar bağlam kullanıldı" sorusuna
 * iyi bir proxy. Dashboard token kartı bunu yaklaşık değer olarak gösteriyor.
 */
export function sessionPeriodStats(dbPath: string, fromEpochSec: number, toEpochSec: number): SessionPeriodStats {
  const db = openDb(dbPath);
  if (!db) return { tokens: 0, sessions: 0, avgDurationSec: null };
  try {
    const rows = db
      .prepare("SELECT id, prompt_tokens, completion_tokens FROM sessions WHERE created_at>=? AND created_at<?")
      .all(fromEpochSec, toEpochSec) as Array<{ id: string; prompt_tokens: number | null; completion_tokens: number | null }>;
    if (rows.length === 0) return { tokens: 0, sessions: 0, avgDurationSec: null };
    let tokens = 0;
    for (const r of rows) tokens += (r.prompt_tokens ?? 0) + (r.completion_tokens ?? 0);
    // Ortalama süre: her oturumun first/last mesajı arasındaki fark.
    const durations: number[] = [];
    for (const r of rows) {
      try {
        const range = db
          .prepare("SELECT MIN(created_at) AS mn, MAX(created_at) AS mx FROM messages WHERE session_id=?")
          .get(r.id) as { mn: number | null; mx: number | null } | undefined;
        if (range?.mn != null && range.mx != null && range.mx > range.mn) {
          durations.push(range.mx - range.mn);
        }
      } catch {
        // oturum mesajı yoksa atla
      }
    }
    const avgDurationSec = durations.length > 0
      ? Math.round(durations.reduce((a, b) => a + b, 0) / durations.length)
      : null;
    return { tokens, sessions: rows.length, avgDurationSec };
  } catch {
    return { tokens: 0, sessions: 0, avgDurationSec: null };
  }
}

/**
 * Bir oturumu yeniden adlandırır. Başardıysa `true`.
 *
 * TEK YAZMA İŞLEMİ. Bu dosyanın geri kalanı salt okur ve öyle kalmalı;
 * axet-code'un veritabanına yazmak, başka bir sürecin canlı deposuna
 * dokunmak demek. Yalnızca `title` sütunu, yalnızca kimliğe göre tek satır —
 * ajanın gördüğü hiçbir veri (mesajlar, jetonlar, todos) etkilenmiyor.
 *
 * NEDEN TUI'DEN DEĞİL: `ctrl+s` ekranındaki `ctrl+r` SEÇİLİ satırı
 * adlandırıyor ve hangi satırın seçili olduğunu ekrandan güvenilir
 * okuyamıyoruz. Yanlış satırı adlandırmak, kullanıcının kendi oturum
 * başlığını sessizce bozmak olurdu. Buradaki `WHERE id=?` bu riski tamamen
 * kaldırıyor.
 *
 * Tutamak ÖNBELLEĞE ALINMIYOR ve hemen kapanıyor: `openDb`'nin tuttuğu
 * tutamaklar salt okunur ve öyle kalmalı, yazma yetkisi de bu çağrı
 * boyunca yaşamalı.
 */
export function renameSession(dbPath: string, sessionId: string, title: string): boolean {
  if (!sessionId || !title) return false;
  const Ctor = loadCtor();
  if (!Ctor || !existsSync(dbPath)) return false;
  const attempts: Array<Record<string, unknown>> = [
    { fileMustExist: true },
    { fileMustExist: true, nativeBinding: unpackedBindingPath() }
  ];
  for (const options of attempts) {
    let db: SqliteDatabase | null = null;
    try {
      db = new Ctor(dbPath, options);
      // axet-code aynı dosyayı AÇIK tutuyor. WAL kipinde okuyucu ile yazıcı
      // birbirini engellemiyor, ama iki yazıcı engelliyor; kilitli bir ana
      // beklemeden vazgeçmek, bağın kurulamaması demek olurdu.
      db.pragma("busy_timeout = 3000");
      const info = db.prepare("UPDATE sessions SET title=? WHERE id=?").run(title, sessionId);
      return info.changes > 0;
    } catch (error) {
      loadError = error instanceof Error ? error.message : String(error);
    } finally {
      try {
        db?.close();
      } catch {
        // Kapatılamayan tutamak sürecin sonunda serbest kalıyor.
      }
    }
  }
  return false;
}

/**
 * Ajanın kendi yapılacaklar listesi — `sessions.todos`.
 *
 * BİZ ÜRETMİYORUZ. axet-code'un `todos` aracı çalıştığında listeyi bu sütuna
 * JSON olarak yazıyor; burada yalnızca okunuyor. Terminaldeki arayüzde bu
 * liste turun ortasında görünür ve "ajan planının neresinde" sorusunun tek
 * doğrudan cevabı — kılıfta hiç gösterilmiyordu.
 *
 * ÖLÇÜLEN ŞEKİL (2026-09-05, canlı veritabanı, todos taşıyan 8 oturum):
 *   [{"content":"...","status":"completed","active_form":"..."}]
 * `status` üç değerden biri: `pending` | `in_progress` | `completed`.
 * `active_form` ("...yapılıyor" kipi) OKUNMUYOR: ekranda içeriğin iki farklı
 * çekimini yan yana göstermek karışıklıktan başka bir şey vermiyor.
 *
 * Sütun bozuk/yarım yazılmışsa boş dizi dönüyor — bu bilgi süs, turu
 * düşürmesine izin yok.
 */
export interface AxetTodo {
  content: string;
  status: "pending" | "in_progress" | "completed";
}

export function sessionTodos(dbPath: string, sessionId: string): AxetTodo[] {
  const db = openDb(dbPath);
  if (!db) return [];
  try {
    const row = db.prepare("SELECT todos FROM sessions WHERE id=?").get(sessionId) as
      | { todos: string | null }
      | undefined;
    const raw = row?.todos;
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    const out: AxetTodo[] = [];
    for (const item of parsed) {
      if (!item || typeof item !== "object") continue;
      const t = item as Record<string, unknown>;
      const content = typeof t.content === "string" ? t.content.trim() : "";
      if (!content) continue;
      const status =
        t.status === "completed" ? "completed" : t.status === "in_progress" ? "in_progress" : "pending";
      out.push({ content, status });
      // Terminaldeki listeler de bu civarda kalıyor; daha uzunu ekranda
      // okunmuyor ve her yoklamada IPC'den geçmesi gereksiz.
      if (out.length >= 30) break;
    }
    return out;
  } catch {
    return [];
  }
}

/** Bir oturumun, verilen andan sonraki mesajları (eskiden yeniye). */
/**
 * Geçmişte sonucu GELMEMİŞ bir araç çağrısı var mı?
 *
 * Varsa sağlayıcı bu geçmişi topluca reddediyor (bkz. `finishPoisonsHistory`)
 * ve oturuma yazılan HER mesaj 400 alıyor. En sık sebep ajanın `ask_user`
 * sorusuyla biten tur: soru cevaplanmadan süreç kapatılıyor (bkz.
 * axetHeadless.ts `ask_user` ağı), ya da uygulama soru açıkken kapanıyor.
 *
 * Sıraya bakılmıyor, kimlikler eşleniyor: `created_at` saniye çözünürlüklü ve
 * sonuç çağrıyla aynı saniyede, ondan önce sıralanabiliyor. Kimliği olmayan
 * bir çağrı (bozuk kayıt) eşlenemeyeceği için sayılmıyor — yanlış alarm,
 * işleyen bir oturumu boşuna bırakmak demek.
 *
 * Yalnızca TAMAMLANMIŞ (`finished: true`) çağrılar sayılıyor. Akarken kesilen
 * çağrı sonucsuz kalıyor ama axet-code onu sağlayıcıya göndermiyor: canlı
 * veride (2026-09-24) böyle iki `ask_user` taşıyan oturum günlerce sorunsuz
 * kullanıldı. 400'ü doğuran olayda çağrı tamamlanmıştı.
 */
export function hasUnansweredToolCall(messages: AxetDbMessage[]): boolean {
  const calls = new Set<string>();
  const results = new Set<string>();
  for (const message of messages) {
    for (const part of message.parts) {
      if (part.type === "tool_call" && part.data?.id && part.data.finished === true) calls.add(part.data.id);
      else if (part.type === "tool_result" && part.data?.tool_call_id) results.add(part.data.tool_call_id);
    }
  }
  for (const id of calls) if (!results.has(id)) return true;
  return false;
}

/** `hasUnansweredToolCall`'un veritabanı üstündeki hâli; okunamazsa `false`. */
export function sessionHasUnansweredToolCall(dbPath: string, sessionId: string): boolean {
  return hasUnansweredToolCall(readMessagesSince(dbPath, sessionId, 0));
}

export function readMessagesSince(dbPath: string, sessionId: string, sinceEpochSec: number): AxetDbMessage[] {
  const db = openDb(dbPath);
  if (!db) return [];
  try {
    const rows = db
      .prepare("SELECT id, role, parts, created_at FROM messages WHERE session_id=? AND created_at>=? ORDER BY created_at ASC")
      .all(sessionId, sinceEpochSec) as MessageRow[];
    return rows.map((row) => ({
      id: row.id,
      role: row.role,
      parts: parseParts(row.parts),
      createdAt: row.created_at
    }));
  } catch {
    return [];
  }
}

/**
 * Ajan Alanı eşlemesi: kullanıcı mesajı istemle BAŞLIYOR mu (iki taraf da
 * `matchKey` biçiminde). TUI'de kullanıcı mesajı yazılan satırın kendisi;
 * "içeriyor" denseydi sohbet ekranının istemi içeren uzun mesajı da eşleşir,
 * ajan yabancı oturuma bağlanabilirdi.
 */
export function promptStartsWith(text: string, needle: string): boolean {
  return matchKey(text).startsWith(needle);
}

/**
 * `findSessionByPrompt`'un çoğul hâli: iğneyle BAŞLAYAN kullanıcı mesajlarının
 * oturumları, tekrarsız. Ajan Alanı belirsizliği görmek zorunda (spec
 * 2026-10-17 ajan-alani §6.1): iki oturum eşleşiyorsa hiçbirine bağlanılmıyor.
 * Okunamazsa `null` — boş liste "eşleşme yok" demek, ikisi ayrı şeyler.
 */
export function findSessionsByPrompt(dbPath: string, sinceEpochSec: number, needle: string): string[] | null {
  const db = openDb(dbPath);
  if (!db) return null;
  try {
    const rows = db
      .prepare("SELECT session_id, parts FROM messages WHERE role='user' AND created_at>=? ORDER BY created_at DESC LIMIT 200")
      .all(sinceEpochSec) as Array<{ session_id: string; parts: string }>;
    const found = new Set<string>();
    for (const row of rows) {
      const text = parseParts(row.parts)
        .filter((p) => p.type === "text")
        .map((p) => p.data?.text ?? "")
        .join("");
      if (promptStartsWith(text, needle)) found.add(row.session_id);
    }
    return [...found];
  } catch {
    return null;
  }
}

/** `readMessagesSince`'in arızayı ayırt eden hâli: okunamazsa `null`. */
export function readSessionMessages(dbPath: string, sessionId: string, sinceEpochSec: number): AxetDbMessage[] | null {
  const db = openDb(dbPath);
  if (!db) return null;
  try {
    const rows = db
      .prepare("SELECT id, role, parts, created_at FROM messages WHERE session_id=? AND created_at>=? ORDER BY created_at ASC")
      .all(sessionId, sinceEpochSec) as MessageRow[];
    return rows.map((row) => ({ id: row.id, role: row.role, parts: parseParts(row.parts), createdAt: row.created_at }));
  } catch {
    return null;
  }
}
