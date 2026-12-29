/**
 * Salt okunur ADT araç çağrıları — yerel sunucuya HTTP POST yapar.
 *
 * Güvenlik kuralı: port + token yalnız bu modülde kullanılır. Jeton
 * asla döndürülmez, günlüğe yazılmaz, renderer'a gitmez.
 * Yalnız FREE sınıfı araçlar çağrılır (adt_list_transports, adt_sql,
 * adt_get_source) — yazma sunucusunun onay kapısını atlatacak hiçbir
 * yol açılmaz.
 */

import { request as httpRequest } from "node:http";
import type {
  ListTransportsResult,
  TransportObjectsResult,
  ObjectSourceResult,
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
