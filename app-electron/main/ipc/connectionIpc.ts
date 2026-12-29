// Sistem bağlantısı / sertifika onayı / aktif bağlam / ADT yetenekleri kanalları.
import type { IpcMain } from "electron";
import { connectToSystem, computeProjectDir } from "../launcher";
import { loadConfig, saveLastCredential, saveTrustedCertificates, pushConnectionHistory, saveSystemLanguage } from "../store";
import { mt } from "../i18n";
import {
  getActiveContext,
  setActiveSap,
  setActiveGui,
  findActiveSap,
  focusActiveSap
} from "../activeContext";
import { focusSystem, getSystem, pickEviction } from "../sapSystems";
import { readAdtCapabilities } from "../adtCapabilities";
import { appLog } from "../appLog";
import type { ActiveGuiContext, ConnectRequest } from "../../shared/types";

export interface ConnectionIpcDeps {
  disconnectSystem: (projectDir: string) => void;
  dropAllPrewarmed: () => void;
}

export function registerConnectionIpc(ipc: Pick<IpcMain, "handle">, deps: ConnectionIpcDeps): void {
  const { disconnectSystem, dropAllPrewarmed } = deps;

  // Kullanıcı onayı bekleyen TLS sertifikaları: `host:port` → parmak izi.
  // Bu modüle özgü durum — system:connect ve certs:approve ikisi de bu
  // Map'i kullanıyor, dışarıdan geçmek gerekmez.
  const pendingCertPrompts = new Map<string, string>();

  ipc.handle("system:connect", async (_event, req: ConnectRequest) => {
    const config = loadConfig();
    // Kaynak sınırı (en çok 4 sistem): yeni sistem gelince en uzun süredir
    // kullanılmayan kesiliyor ve sonuçta adıyla söyleniyor.
    const targetDir = computeProjectDir(config, req.customerPath, req.service);
    const wasConnected = Boolean(getSystem(targetDir));
    // Tahliye adayını ÖNCEDen belirle (slot sayısı henüz değişmedi).
    const evict = pickEviction(targetDir);
    // Dil form gönderilince hemen kaydediliyor.
    if (req.credentials.language) {
      saveSystemLanguage(req.service.uuid, req.credentials.language);
    }
    const result = await connectToSystem(config, req);
    // Başarısız İLK bağlantı kayıt ve süreç bırakmasın.
    if (!result.ok && !wasConnected && getSystem(result.projectDir)) disconnectSystem(result.projectDir);
    if (evict && result.ok) {
      appLog("sap.sinir", { kesilen: evict.systemId });
      disconnectSystem(evict.projectDir);
      result.message = `${mt("multiSystem.evicted", { sid: evict.systemId, max: "4" })}

${result.message}`;
    }
    dropAllPrewarmed();
    if (result.trustedCertificates) {
      saveTrustedCertificates(result.trustedCertificates);
    }
    if (result.certPrompt) {
      // Onay bekleyen sertifika ANA süreçte tutuluyor.
      pendingCertPrompts.set(result.certPrompt.key, result.certPrompt.fingerprint);
    }
    if (result.ok) {
      // Şifre de kullanıcı adı/client gibi otomatik doldurulsun diye saklanıyor.
      saveLastCredential(req.service.uuid, {
        username: req.credentials.username,
        password: req.credentials.password,
        client: result.effectiveClient ?? req.credentials.client,
        language: req.credentials.language
      });
      if (req.credentials.language) {
        saveSystemLanguage(req.service.uuid, req.credentials.language);
      }
      pushConnectionHistory(req.service.uuid);
      setActiveSap({
        uuid: req.service.uuid,
        systemId: req.service.systemId || req.service.name,
        systemName: req.service.name,
        customerPath: req.customerPath,
        host: req.service.host,
        client: result.effectiveClient ?? req.credentials.client,
        username: req.credentials.username,
        tier: config.systemTiers?.[req.service.uuid] ?? null,
        projectDir: result.projectDir,
        connectedAt: new Date().toISOString(),
        verified: result.verified,
        ...(getSystem(result.projectDir)?.adtPort ? { adtPort: getSystem(result.projectDir)!.adtPort! } : {}),
        // 8787 açılmadıysa rozet "doğrulandı" demesin (kararlılık 3, 2026-11-12).
        ...(result.agentAccess && !result.agentAccess.ok
          ? { agentReady: false, agentIssue: (result.agentAccess.reason ?? "").slice(0, 300) }
          : {})
      });
    }
    return result;
  });

  // Kullanıcı sertifika onay penceresinde "Güven" dedi.
  ipc.handle("certs:approve", (_event, key: string, fingerprint: string): boolean => {
    const pending = typeof key === "string" ? pendingCertPrompts.get(key) : undefined;
    if (!pending || typeof fingerprint !== "string" || pending !== fingerprint.toLowerCase()) {
      return false;
    }
    pendingCertPrompts.delete(key);
    saveTrustedCertificates({ [key]: pending });
    appLog("tls:pin:onay", { anahtar: key, parmakIzi: pending });
    return true;
  });

  // ---------------------------- Aktif Bağlam ----------------------------
  ipc.handle("context:get", () => getActiveContext());

  // "Ajan bu sistemde" öbeği: bağlı sistem için 8787'ye anahtarla sorulup
  // araç listesinden kuruluyor (bkz. adtCapabilities.ts).
  ipc.handle("adt:capabilities", (_event, uuid?: unknown) => {
    const sap = typeof uuid === "string" ? findActiveSap(uuid) : getActiveContext().sap;
    if (!sap) return null;
    const rec = getSystem(sap.projectDir);
    // Uyuyan sistem: ekran yoklaması sunucuyu uyandırmasın.
    if (rec?.sleeping) return null;
    return readAdtCapabilities(rec?.adtPort ?? 8787, sap, loadConfig().skillProfile ?? null, rec?.token, sap.projectDir);
  });

  // Üst şeritteki çip: odağı o sisteme taşır.
  ipc.handle("context:focusSap", (_event, uuid: unknown) => {
    if (typeof uuid === "string") {
      const sap = findActiveSap(uuid);
      if (sap && focusActiveSap(uuid)) focusSystem(sap.projectDir);
    }
    return getActiveContext();
  });

  // Kesme GERÇEK: o sistemin köprüsü, 8787'deki ADT sunucusu ve onay oturumu
  // da kapanıyor (bkz. sapDisconnect.ts).
  ipc.handle("context:clearSap", (_event, uuid?: unknown) => {
    const sap = typeof uuid === "string" ? findActiveSap(uuid) : getActiveContext().sap;
    if (sap) disconnectSystem(sap.projectDir);
    return getActiveContext();
  });

  ipc.handle("context:setGui", (_event, gui: ActiveGuiContext | null) => {
    setActiveGui(gui);
    return getActiveContext();
  });
}
