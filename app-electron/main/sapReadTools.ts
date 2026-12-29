/**
 * Salt okunur ADT araç çağrıları — yerel sunucuya HTTP POST yapar.
 *
 * Güvenlik kuralı: port + token yalnız bu modülde kullanılır. Jeton
 * asla döndürülmez, günlüğe yazılmaz, renderer'a gitmez.
 * Yalnız FREE sınıfı araçlar çağrılır (adt_list_transports, adt_sql,
 * adt_get_source, adt_dumps, adt_list_package, adt_search, adt_where_used,
 * adt_revisions) — yazma sunucusunun onay kapısını atlatacak hiçbir
 * yol açılmaz.
 */

import { request as httpRequest } from "node:http";
import type {
  ListTransportsResult,
  TransportObjectsResult,
  ObjectSourceResult,
  AdtDumpsResult,
  AdtJobsResult,
  AdtPackageResult,
  AdtSearchResult,
  AdtWhereUsedResult,
  AdtRevisionsResult,
  AdtSingleSourceResult,
} from "../shared/sapReadTypes";

const TOOL_TIMEOUT_MS = 20_000;
const SQL_MAX_ROWS = 500;

// Geçerli SAP transport numarası: <3 karakter SID>K<6 rakam>
// Örn: DEVK123456, TRSPK900001
const TRANSPORT_RE = /^[A-Z0-9]{3}K\d{6}$/;

export function isSafeTransportNumber(s: string): boolean {
  return TRANSPORT_RE.test(s);
}

/**
 * Yerel ADT sunucusuna POST /tool/<name> ile çağrı yapar.
 * Token asla sonuç nesnesine konmaz; yalnızca Authorization başlığında kullanılır.
 */
export async function callAdtTool(
  port: number,
  token: string,
  toolName: string,
  params: Record<string, unknown>,
  timeoutMs = TOOL_TIMEOUT_MS
): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    const body = JSON.stringify(params);
    const req = httpRequest(
      {
        host: "127.0.0.1",
        port,
        path: `/tool/${toolName}`,
        method: "POST",
        timeout: timeoutMs,
        headers: {
          "Content-Type": "application/json",
          "Content-Length": Buffer.byteLength(body),
          // Token bellekte kalır; günlüğe yazılmaz, renderer'a dönmez
          Authorization: `Bearer ${token}`,
        },
      },
      (res) => {
        const chunks: Buffer[] = [];
        res.on("data", (chunk: Buffer) => chunks.push(chunk));
        res.on("end", () => {
          try {
            const text = Buffer.concat(chunks).toString("utf8");
            const json = JSON.parse(text) as Record<string, unknown>;
            if (res.statusCode === 503 && json.error === "sap_session_busy") {
              reject(new Error("SAP oturumu meşgul — kısa süre sonra tekrar deneyin"));
              return;
            }
            resolve(json);
          } catch (e) {
            reject(new Error(`ADT sunucusundan geçersiz JSON: ${e}`));
          }
        });
      }
    );

    req.on("timeout", () => {
      req.destroy();
      reject(new Error("ADT sunucusu isteği zaman aşımına uğradı"));
    });
    req.on("error", (e) => reject(e));
    req.write(body);
    req.end();
  });
}

/** SQL satırlarını nesne dizisi olarak döndürür. Hata durumunda boş dizi. */
async function sqlRows(
  port: number,
  token: string,
  query: string,
  maxRows = SQL_MAX_ROWS
): Promise<Record<string, string>[]> {
  const res = await callAdtTool(port, token, "adt_sql", { query, max_rows: maxRows });
  if (!res.ok) return [];
  const cols = (res.columns as string[]) ?? [];
  const rows = (res.rows as string[][]) ?? [];
  return rows.map((row) =>
    Object.fromEntries(cols.map((c, i) => [c, (row[i] as string) ?? ""]))
  );
}

/** Bağlantı hatası mı? (sunucu kapalı veya bağlı değil) */
function isServerDown(err: unknown): boolean {
  const msg = err instanceof Error ? err.message : String(err);
  return (
    msg.includes("ECONNREFUSED") ||
    msg.includes("ECONNRESET") ||
    msg.includes("ENOTFOUND") ||
    msg.includes("zaman aşımına uğradı") ||
    msg.includes("timed out")
  );
}

/**
 * Verilen sistem için açık (değiştirilebilir) transportları listeler.
 * adt_list_transports + SQL zenginleştirmesi (sahip, hedef).
 */
export async function listTransportsForSystem(
  port: number,
  token: string
): Promise<ListTransportsResult> {
  try {
    const res = await callAdtTool(port, token, "adt_list_transports", {
      modifiable_only: true,
    });

    if (!res.ok) {
      return { ok: false, error: String(res.error ?? "adt_list_transports başarısız") };
    }

    const raw = (res.transports as Array<{ number: string; description: string; status: string }>) ?? [];
    if (raw.length === 0) {
      return { ok: true, transports: [] };
    }

    // SQL ile sahip ve hedef bilgisi zenginleştirmesi
    const safeNums = raw.map((t) => t.number).filter(isSafeTransportNumber);
    let ownerMap: Record<string, { owner: string; target: string }> = {};

    if (safeNums.length > 0) {
      try {
        // Yalnız isSafeTransportNumber geçenler kullanılıyor (SQL enjeksiyonu yok)
        const whereClause = safeNums.map((n) => `trkorr = '${n}'`).join(" OR ");
        const enrichRows = await sqlRows(
          port,
          token,
          `SELECT trkorr, as4user, tarssystem FROM e070 WHERE (${whereClause}) AND trfunction = 'K'`,
          safeNums.length * 2
        );
        for (const row of enrichRows) {
          if (row.trkorr) {
            ownerMap[row.trkorr] = {
              owner: row.as4user ?? "",
              target: row.tarssystem ?? "",
            };
          }
        }
      } catch {
        // SQL zenginleştirmesi başarısız — kısmi veriyle devam
      }
    }

    return {
      ok: true,
      transports: raw.map((t) => ({
        number: t.number,
        description: t.description,
        status: t.status,
        owner: ownerMap[t.number]?.owner,
        target: ownerMap[t.number]?.target,
      })),
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

/**
 * Verilen transport numarasının görevlerini ve kayıtlı nesnelerini getirir.
 * e070 (görevler) + e071 (nesneler) SQL sorguları.
 */
export async function getTransportObjects(
  port: number,
  token: string,
  transportNumber: string
): Promise<TransportObjectsResult> {
  if (!isSafeTransportNumber(transportNumber)) {
    return { ok: false, error: "Geçersiz transport numarası biçimi" };
  }

  try {
    // Başlık: sahip ve hedef
    const headerRows = await sqlRows(
      port,
      token,
      `SELECT as4user, tarssystem FROM e070 WHERE trkorr = '${transportNumber}' AND trfunction = 'K'`,
      5
    );
    const owner = headerRows[0]?.as4user ?? "";
    const target = headerRows[0]?.tarssystem ?? "";

    // Görevler: bu transport'un alt görev trkorr'ları
    const taskRows = await sqlRows(
      port,
      token,
      `SELECT trkorr FROM e070 WHERE strkorr = '${transportNumber}' AND trfunction = 'S'`,
      50
    );
    const taskNums = taskRows
      .map((r) => r.trkorr)
      .filter((n) => n && isSafeTransportNumber(n));

    // e071: transport + tüm görevlerdeki nesneler
    const allNums = [transportNumber, ...taskNums];
    const whereClause = allNums.map((n) => `trkorr = '${n}'`).join(" OR ");
    const objRows = await sqlRows(
      port,
      token,
      `SELECT pgmid, object, obj_name, trkorr FROM e071 WHERE ${whereClause}`,
      500
    );

    return {
      ok: true,
      transport: transportNumber,
      owner,
      target,
      taskCount: taskNums.length,
      objects: objRows.map((r) => ({
        pgmid: r.pgmid ?? "",
        object: r.object ?? "",
        name: r.obj_name ?? "",
        trkorr: r.trkorr ?? "",
      })),
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

/**
 * Belirtilen nesnenin aktif kaynağını getirir.
 * adt_get_source çağrısı: sınıf, program, fonksiyon modülü, CDS, tablo yapısı.
 * Token asla döndürülmez.
 */
export async function getObjectSource(
  port: number,
  token: string,
  systemUuid: string,
  name: string,
  objectType: string,
  include?: string,
  functionGroup?: string
): Promise<ObjectSourceResult> {
  const params: Record<string, unknown> = {
    name,
    object_type: objectType,
  };
  if (include) params.include = include;
  if (functionGroup) params.function_group = functionGroup;

  try {
    const res = await callAdtTool(port, token, "adt_get_source", params);

    if (!res.ok) {
      // Nesne bu sistemde yok
      const errMsg = String(res.error ?? "");
      const isMissing =
        errMsg.includes("404") ||
        errMsg.includes("not found") ||
        errMsg.includes("bulunamadı");
      return {
        ok: false,
        systemUuid,
        missing: isMissing,
        error: errMsg || "adt_get_source başarısız",
      };
    }

    return {
      ok: true,
      systemUuid,
      source: (res.source as string) ?? "",
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        systemUuid,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return {
      ok: false,
      systemUuid,
      error: err instanceof Error ? err.message : String(err),
    };
  }
}

// ---------------------------------------------------------------------------
// Nesne / paket adı doğrulama
// ---------------------------------------------------------------------------

/**
 * SAP nesne adı: harf, rakam, _, /, $ içerebilir; en fazla 60 karakter.
 * SQL enjeksiyonuna karşı: tırnak/boşluk/özel karakterlere izin verilmiyor.
 */
const OBJECT_NAME_RE = /^[A-Z0-9_$/][A-Z0-9_$/.-]{0,59}$/;

export function isSafeObjectName(s: string): boolean {
  return OBJECT_NAME_RE.test(s.trim().toUpperCase()) && s.length <= 60;
}

/**
 * SAP paket adı: harf, rakam, _ içerebilir; en fazla 30 karakter.
 */
const PACKAGE_NAME_RE = /^[A-Z$][A-Z0-9_]{0,29}$/;

export function isSafePackageName(s: string): boolean {
  return PACKAGE_NAME_RE.test(s.trim().toUpperCase());
}

// ---------------------------------------------------------------------------
// Monitör: Son kısa dump'lar (adt_dumps)
// ---------------------------------------------------------------------------

/**
 * Son kısa dump listesini getirir.
 * DEĞER (stack/veri) alanları asla döndürülmez; yalnız başlık + tarih + URI.
 * Kullanıcı adı bilinçli olarak çıkarılıyor (gizlilik).
 */
export async function getRecentDumps(
  port: number,
  token: string,
  maxResults = 10
): Promise<AdtDumpsResult> {
  try {
    const res = await callAdtTool(port, token, "adt_dumps", { max_results: maxResults });
    if (!res.ok) {
      return { ok: false, error: String(res.error ?? "adt_dumps başarısız") };
    }
    // Yalnızca listeleme alanları — değer/stack/kullanıcı alanları atılıyor
    const raw = (res.dumps as Array<Record<string, unknown>>) ?? [];
    return {
      ok: true,
      dumps: raw.map((d) => ({
        title: String(d.title ?? d.exception ?? ""),
        date: String(d.date ?? ""),
        uri: typeof d.uri === "string" ? d.uri : undefined,
        categories: Array.isArray(d.categories)
          ? (d.categories as unknown[]).map(String)
          : undefined,
      })),
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

// ---------------------------------------------------------------------------
// Monitör: İptal edilen arka plan işleri (TBTCO)
// ---------------------------------------------------------------------------

/** Dün ve bugünün SAP tarihini döndürür (YYYYMMDD biçimi). */
function sapDateYesterday(): string {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}${m}${day}`;
}

/**
 * Son 24 saatte iptal olan arka plan iş listesi.
 * SABIT sorgu — kullanıcı girdisi SQL'e girmiyor.
 * Kullanıcı adı (SDLUNAME) bilinçli olarak seçilmiyor.
 */
export async function getRecentCancelledJobs(
  port: number,
  token: string
): Promise<AdtJobsResult> {
  const since = sapDateYesterday();
  // Sabit sorgu — parametre yok, SQL enjeksiyonu riski yok
  const query =
    `SELECT jobname, strtdate, strttime FROM tbtco ` +
    `WHERE status = 'A' AND strtdate >= '${since}' ` +
    `ORDER BY strtdate DESC, strttime DESC`;
  try {
    const res = await callAdtTool(port, token, "adt_sql", {
      query,
      max_rows: 50,
    });
    if (!res.ok) {
      return { ok: false, error: String(res.error ?? "TBTCO sorgusu başarısız") };
    }
    const cols = (res.columns as string[]) ?? [];
    const rows = (res.rows as string[][]) ?? [];
    const jobIdx = cols.indexOf("jobname");
    const dateIdx = cols.indexOf("strtdate");
    const timeIdx = cols.indexOf("strttime");
    return {
      ok: true,
      jobs: rows.map((row) => ({
        jobname: row[jobIdx] ?? "",
        startDate: row[dateIdx] ?? "",
        startTime: row[timeIdx] ?? "",
      })),
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

// ---------------------------------------------------------------------------
// Gezgin: Paket içeriği (adt_list_package)
// ---------------------------------------------------------------------------

/**
 * Verilen paketin nesne listesini döndürür.
 * Girdi doğrulaması: yalnız güvenli paket adları kabul edilir.
 */
export async function listPackage(
  port: number,
  token: string,
  packageName: string
): Promise<AdtPackageResult> {
  if (!isSafePackageName(packageName.trim().toUpperCase())) {
    return { ok: false, error: "Geçersiz paket adı biçimi" };
  }
  const safeName = packageName.trim().toUpperCase();
  try {
    const res = await callAdtTool(port, token, "adt_list_package", { package: safeName });
    if (!res.ok) {
      return { ok: false, error: String(res.error ?? "adt_list_package başarısız") };
    }
    const raw = (res.objects as Array<Record<string, unknown>>) ?? [];
    return {
      ok: true,
      package: safeName,
      count: typeof res.count === "number" ? res.count : raw.length,
      objects: raw.map((o) => ({
        name: String(o.name ?? ""),
        type: String(o.type ?? ""),
        uri: typeof o.uri === "string" ? o.uri : undefined,
        description: typeof o.description === "string" ? o.description : undefined,
      })),
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

// ---------------------------------------------------------------------------
// Gezgin: Nesne arama (adt_search)
// ---------------------------------------------------------------------------

/**
 * Nesne adına göre arama yapar.
 * Girdi: en fazla 50 karakter, yalnız güvenli karakterler.
 */
const SEARCH_QUERY_RE = /^[A-Z0-9_$/*?][A-Z0-9_$/*?.-]{0,49}$/;

export function isSafeSearchQuery(s: string): boolean {
  return SEARCH_QUERY_RE.test(s.trim().toUpperCase());
}

export async function searchObjects(
  port: number,
  token: string,
  query: string,
  objType?: string
): Promise<AdtSearchResult> {
  const safeQuery = query.trim().toUpperCase();
  if (!isSafeSearchQuery(safeQuery)) {
    return { ok: false, error: "Geçersiz arama sorgusu" };
  }
  const params: Record<string, unknown> = { query: safeQuery, max_results: 50 };
  if (objType) params.obj_type = objType;
  try {
    const res = await callAdtTool(port, token, "adt_search", params);
    if (!res.ok) {
      return { ok: false, error: String(res.error ?? "adt_search başarısız") };
    }
    const raw = (res.objects as Array<Record<string, unknown>>) ?? [];
    return {
      ok: true,
      count: typeof res.count === "number" ? res.count : raw.length,
      objects: raw.map((o) => ({
        name: String(o.name ?? ""),
        type: String(o.type ?? ""),
        uri: typeof o.uri === "string" ? o.uri : undefined,
        description: typeof o.description === "string" ? o.description : undefined,
      })),
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

// ---------------------------------------------------------------------------
// Gezgin: Nerede kullanılıyor (adt_where_used)
// ---------------------------------------------------------------------------

export async function getWhereUsed(
  port: number,
  token: string,
  name: string,
  objectType: string
): Promise<AdtWhereUsedResult> {
  if (!isSafeObjectName(name)) {
    return { ok: false, error: "Geçersiz nesne adı biçimi" };
  }
  try {
    const res = await callAdtTool(port, token, "adt_where_used", {
      name: name.trim().toUpperCase(),
      object_type: objectType,
    });
    if (!res.ok) {
      return { ok: false, error: String(res.error ?? "adt_where_used başarısız") };
    }
    const raw = (res.usages as Array<Record<string, unknown>>) ?? [];
    return {
      ok: true,
      usages: raw.map((u) => ({
        name: String(u.name ?? ""),
        type: String(u.type ?? ""),
        uri: typeof u.uri === "string" ? u.uri : undefined,
        description: typeof u.description === "string" ? u.description : undefined,
      })),
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

// ---------------------------------------------------------------------------
// Gezgin: Sürüm geçmişi (adt_revisions)
// ---------------------------------------------------------------------------

export async function getRevisions(
  port: number,
  token: string,
  name: string,
  objectType: string
): Promise<AdtRevisionsResult> {
  if (!isSafeObjectName(name)) {
    return { ok: false, error: "Geçersiz nesne adı biçimi" };
  }
  try {
    const res = await callAdtTool(port, token, "adt_revisions", {
      name: name.trim().toUpperCase(),
      object_type: objectType,
    });
    if (!res.ok) {
      return { ok: false, error: String(res.error ?? "adt_revisions başarısız") };
    }
    const raw = (res.revisions as Array<Record<string, unknown>>) ?? [];
    return {
      ok: true,
      revisions: raw.map((r) => ({
        uri: typeof r.uri === "string" ? r.uri : undefined,
        date: String(r.date ?? ""),
        // Kullanıcı adı gizlilik gereği author alanında SAP'dan gelir; salt metadata
        author: typeof r.author === "string" ? r.author : undefined,
        version: typeof r.version === "string" ? r.version : undefined,
        versionTitle: typeof r.versionTitle === "string" ? r.versionTitle : undefined,
      })),
    };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

// ---------------------------------------------------------------------------
// Gezgin: Tek sistemde nesne kaynağı (adt_get_source) — sarmalayıcı
// ---------------------------------------------------------------------------

/**
 * Tek sistem için kaynak getirme — systemUuid olmadan, basit sarmalayıcı.
 * ObjectSourceResult'tan farklı: systemUuid bulunmaz (Gezgin tek sistemle çalışır).
 */
export async function getSingleObjectSource(
  port: number,
  token: string,
  name: string,
  objectType: string,
  include?: string,
  functionGroup?: string
): Promise<AdtSingleSourceResult> {
  if (!isSafeObjectName(name)) {
    return { ok: false, error: "Geçersiz nesne adı biçimi" };
  }
  const params: Record<string, unknown> = {
    name: name.trim().toUpperCase(),
    object_type: objectType,
  };
  if (include) params.include = include;
  if (functionGroup) params.function_group = functionGroup.trim().toUpperCase();
  try {
    const res = await callAdtTool(port, token, "adt_get_source", params);
    if (!res.ok) {
      const errMsg = String(res.error ?? "");
      const isMissing =
        errMsg.includes("404") ||
        errMsg.includes("not found") ||
        errMsg.includes("bulunamadı");
      return { ok: false, missing: isMissing, error: errMsg || "adt_get_source başarısız" };
    }
    return { ok: true, source: (res.source as string) ?? "" };
  } catch (err) {
    if (isServerDown(err)) {
      return {
        ok: false,
        serverDown: true,
        error: err instanceof Error ? err.message : String(err),
      };
    }
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}
