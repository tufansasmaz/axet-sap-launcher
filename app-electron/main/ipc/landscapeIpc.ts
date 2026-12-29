// Manzara / Manuel sistemler / Bağlantı doğrulama / Kimlik bilgisi kanalları.
import { BrowserWindow, dialog } from "electron";
import type { IpcMain } from "electron";
import {
  loadLandscape,
  getServiceCredentials,
  getServiceSapLogonNote
} from "../sapLandscape";
import { loadManualSystems, addManualSystem, removeManualSystem, updateManualSystem, exportManualSystemsToFile, importManualSystemsFromFile } from "../manualSystems";
import { mergeManualSystems } from "../manualMerge";
import { saveSystemTier, saveSystemComment, loadConfig } from "../store";
import { checkConnectivity } from "../connectivity";
import { readConnectorInventory } from "../connectorInventory";
import { mt } from "../i18n";
import { decryptSecret } from "../secureStorage";
import type { AddManualSystemInput, CredentialDefaults, ConnectorInventory, SapService, SystemCommentDefaults, SystemTier } from "../../shared/types";

export interface LandscapeIpcDeps {
  onGuiScriptRefresh: (reason: string) => Promise<void>;
}

export function registerLandscapeIpc(ipc: Pick<IpcMain, "handle">, deps: LandscapeIpcDeps): void {
  const { onGuiScriptRefresh } = deps;

  ipc.handle("landscape:get", async () => {
    const config = loadConfig();
    const landscape = await loadLandscape(config.landscapePathOverride);
    const manualSystems = loadManualSystems();
    // SAP Logon'da bir girdinin SID'i değişmiş olabilir; köprünün PRD listesi
    // landscape her okunduğunda tazeleniyor.
    void onGuiScriptRefresh("landscape");
    return mergeManualSystems(landscape, manualSystems, config.language);
  });

  ipc.handle("manualSystems:add", (_event, input: AddManualSystemInput) => {
    const result = addManualSystem(input);
    void onGuiScriptRefresh("manualSystems:add");
    return result;
  });

  ipc.handle("manualSystems:remove", (_event, id: string) => {
    const result = removeManualSystem(id);
    void onGuiScriptRefresh("manualSystems:remove");
    return result;
  });

  ipc.handle("manualSystems:update", (_event, id: string, input: AddManualSystemInput) => {
    const result = updateManualSystem(id, input);
    void onGuiScriptRefresh("manualSystems:update");
    return result;
  });

  ipc.handle("manualSystems:exportToFile", async () => {
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showSaveDialog(win ?? (undefined as any), {
      title: mt("dialog.exportManualSystems"),
      defaultPath: "axet-manual-systems.json",
      filters: [{ name: "JSON", extensions: ["json"] }]
    });
    if (result.canceled || !result.filePath) {
      return { ok: false, canceled: true };
    }
    try {
      exportManualSystemsToFile(result.filePath);
      return { ok: true, filePath: result.filePath };
    } catch (err) {
      return { ok: false, error: (err as Error).message };
    }
  });

  ipc.handle("manualSystems:importFromFile", async () => {
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showOpenDialog(win ?? (undefined as any), {
      title: mt("dialog.importManualSystems"),
      properties: ["openFile"],
      filters: [{ name: "JSON", extensions: ["json"] }]
    });
    if (result.canceled || result.filePaths.length === 0) {
      return { ok: false, canceled: true };
    }
    try {
      const summary = importManualSystemsFromFile(result.filePaths[0]);
      void onGuiScriptRefresh("manualSystems:import");
      return { ok: true, ...summary };
    } catch (err) {
      return { ok: false, error: (err as Error).message };
    }
  });

  ipc.handle("systemTiers:set", (_event, serviceUuid: string, tier: SystemTier | null) => {
    const saved = saveSystemTier(serviceUuid, tier);
    // Bir sistem PRD işaretlendiği (ya da işareti kalktığı) anda çalışan
    // SAP GUI Scripting köprüsü de bilmeli — yeniden başlatılmasını beklemeden.
    void onGuiScriptRefresh("systemTiers:set");
    return saved;
  });

  ipc.handle("connectivity:check", (_event, service: SapService) => {
    return checkConnectivity(service);
  });

  ipc.handle("credentials:getDefaults", async (_event, serviceUuid: string): Promise<CredentialDefaults> => {
    const config = loadConfig();
    return resolveCredentialDefaults(config, serviceUuid);
  });

  ipc.handle("connectors:inventory", (_event, projectDir: string): ConnectorInventory =>
    readConnectorInventory(projectDir)
  );

  ipc.handle("systemComments:set", (_event, serviceUuid: string, comment: string) => {
    return saveSystemComment(serviceUuid, comment);
  });

  ipc.handle("systemComment:getDefault", async (_event, serviceUuid: string): Promise<SystemCommentDefaults> => {
    const config = loadConfig();
    const saved = config.systemComments[serviceUuid];
    if (saved) return { comment: saved, source: "saved" };
    // Henüz uygulama içinde bir yorum kaydedilmemişse, SAP Logon'un kendi
    // Memo alanındaki 3. satırdan itibaren varsa (kullanıcının SAP Logon'a
    // kendi elle yazdığı not) burada gösterilir.
    const sapLogonNote = await getServiceSapLogonNote(serviceUuid, config.landscapePathOverride);
    if (sapLogonNote) return { comment: sapLogonNote, source: "sapLogon" };
    return { comment: "", source: "none" };
  });
}

// Kimlik bilgisi varsayılanları: SAP Logon + son kullanılan, şifresi çözülmüş.
async function resolveCredentialDefaults(
  config: import("../../shared/types").AppConfig,
  serviceUuid: string
): Promise<CredentialDefaults> {
  const memo = await getServiceCredentials(serviceUuid, config.landscapePathOverride);
  const last = config.lastCredentials[serviceUuid];
  // `last.password` diskte şifreli (`enc:v1:...`) tutuluyor (bkz.
  // store.ts saveLastCredential/secureStorage.ts) — burada, kullanıcıya
  // formu doldururken göstermeden ÖNCE çözülüyor.
  return {
    username: last?.username ?? memo.username ?? "",
    password: decryptSecret(last?.password ?? "") || memo.password || "",
    client: last?.client ?? memo.client ?? "",
    language: config.systemLanguages?.[serviceUuid] ?? last?.language ?? "EN"
  };
}
