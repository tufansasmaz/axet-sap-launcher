/**
 * Salt okunur SAP araçları — IPC işleyicileri.
 *
 * Renderer yalnızca `projectDir` gönderir; port ve token main process'te
 * kalır, asla renderer'a gitmez (sapReadTools.ts güvenlik kuralı).
 *
 * Üç kanal:
 *   sapRead:listTransports   — açık transportları listele
 *   sapRead:transportObjects — transport nesnelerini getir
 *   sapRead:compareSource    — iki sistemde kaynak karşılaştır
 */

import type { IpcMain } from "electron";
import { getSystem } from "./sapSystems";
import {
  listTransportsForSystem,
  getTransportObjects,
  getObjectSource,
  getRecentDumps,
  getRecentCancelledJobs,
  listPackage,
  searchObjects,
  getWhereUsed,
  getRevisions,
  getSingleObjectSource,
} from "./sapReadTools";
import type {
  ListTransportsResult,
  TransportObjectsResult,
  CompareSourceParams,
  CompareSourceResult,
  AdtDumpsResult,
  AdtJobsResult,
  AdtPackageResult,
  AdtSearchResult,
  AdtWhereUsedResult,
  AdtRevisionsResult,
  AdtSingleSourceResult,
  ListPackageParams,
  SearchObjectsParams,
  GetWhereUsedParams,
  GetRevisionsParams,
  GetSingleSourceParams,
} from "../shared/sapReadTypes";

export function registerSapReadIpc(ipcMain: IpcMain): void {
  /**
   * Verilen sistemin açık transportlarını döndürür.
   * projectDir → sistem kaydı → port + token (renderer'a gitmez).
   */
  ipcMain.handle(
    "sapRead:listTransports",
    async (_event, projectDir: string): Promise<ListTransportsResult> => {
      const rec = getSystem(projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return listTransportsForSystem(rec.adtPort, rec.token);
    }
  );

  /**
   * Transport numarasının görevlerini ve nesnelerini döndürür.
   */
  ipcMain.handle(
    "sapRead:transportObjects",
    async (
      _event,
      projectDir: string,
      transportNumber: string
    ): Promise<TransportObjectsResult> => {
      const rec = getSystem(projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return getTransportObjects(rec.adtPort, rec.token, transportNumber);
    }
  );

  /**
   * İki sistemde bir nesnenin aktif kaynağını karşılaştırır.
   * Her sistem kendi projectDir'inden port+token'ını alır.
   */
  ipcMain.handle(
    "sapRead:compareSource",
    async (_event, params: CompareSourceParams): Promise<CompareSourceResult> => {
      const leftRec = getSystem(params.leftProjectDir);
      const rightRec = getSystem(params.rightProjectDir);

      const [left, right] = await Promise.all([
        leftRec?.adtPort && leftRec.token
          ? getObjectSource(
              leftRec.adtPort,
              leftRec.token,
              params.leftUuid,
              params.name,
              params.objectType,
              params.include,
              params.functionGroup
            )
          : Promise.resolve({
              ok: false as const,
              systemUuid: params.leftUuid,
              serverDown: true,
              error: "Sol sistem bağlı değil veya ADT sunucusu çalışmıyor",
            }),
        rightRec?.adtPort && rightRec.token
          ? getObjectSource(
              rightRec.adtPort,
              rightRec.token,
              params.rightUuid,
              params.name,
              params.objectType,
              params.include,
              params.functionGroup
            )
          : Promise.resolve({
              ok: false as const,
              systemUuid: params.rightUuid,
              serverDown: true,
              error: "Sağ sistem bağlı değil veya ADT sunucusu çalışmıyor",
            }),
      ]);

      return { ok: left.ok || right.ok, left, right };
    }
  );

  // -------------------------------------------------------------------------
  // Monitör kanalları
  // -------------------------------------------------------------------------

  /** Son kısa dump listesi — DEĞER alanları hariç (gizlilik). */
  ipcMain.handle(
    "sapRead:dumps",
    async (_event, projectDir: string): Promise<AdtDumpsResult> => {
      const rec = getSystem(projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return getRecentDumps(rec.adtPort, rec.token);
    }
  );

  /** Son 24 saatte iptal olan arka plan iş listesi. */
  ipcMain.handle(
    "sapRead:cancelledJobs",
    async (_event, projectDir: string): Promise<AdtJobsResult> => {
      const rec = getSystem(projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return getRecentCancelledJobs(rec.adtPort, rec.token);
    }
  );

  // -------------------------------------------------------------------------
  // Gezgin kanalları
  // -------------------------------------------------------------------------

  /** Paket içeriğini listeler. */
  ipcMain.handle(
    "sapRead:listPackage",
    async (_event, params: ListPackageParams): Promise<AdtPackageResult> => {
      const rec = getSystem(params.projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return listPackage(rec.adtPort, rec.token, params.packageName);
    }
  );

  /** Nesne adına göre arama. */
  ipcMain.handle(
    "sapRead:searchObjects",
    async (_event, params: SearchObjectsParams): Promise<AdtSearchResult> => {
      const rec = getSystem(params.projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return searchObjects(rec.adtPort, rec.token, params.query, params.objType);
    }
  );

  /** Nesnenin kullanım yerlerini listeler. */
  ipcMain.handle(
    "sapRead:whereUsed",
    async (_event, params: GetWhereUsedParams): Promise<AdtWhereUsedResult> => {
      const rec = getSystem(params.projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return getWhereUsed(rec.adtPort, rec.token, params.name, params.objectType);
    }
  );

  /** Nesnenin sürüm geçmişini listeler. */
  ipcMain.handle(
    "sapRead:revisions",
    async (_event, params: GetRevisionsParams): Promise<AdtRevisionsResult> => {
      const rec = getSystem(params.projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return getRevisions(rec.adtPort, rec.token, params.name, params.objectType);
    }
  );

  /** Tek sistemde nesne kaynağını getirir (Gezgin içi). */
  ipcMain.handle(
    "sapRead:singleSource",
    async (_event, params: GetSingleSourceParams): Promise<AdtSingleSourceResult> => {
      const rec = getSystem(params.projectDir);
      if (!rec?.adtPort || !rec.token) {
        return { ok: false, serverDown: true, error: "Sistem bağlı değil veya ADT sunucusu çalışmıyor" };
      }
      return getSingleObjectSource(
        rec.adtPort,
        rec.token,
        params.name,
        params.objectType,
        params.include,
        params.functionGroup
      );
    }
  );
}
