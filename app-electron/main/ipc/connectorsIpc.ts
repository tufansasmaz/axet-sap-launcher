// Bağlayıcı test / etkinleştirme / iptal / MCP URL / rapor kayıt kanalları.
import { BrowserWindow, dialog } from "electron";
import path from "node:path";
import { promises as fs } from "node:fs";
import type { IpcMain } from "electron";
import { testConnector, cancelConnectorTest, mcpUrlFor } from "../agenticConnectors";
import { forgetConnectorHealth } from "../connectorHealth";
import { loadConfig, saveConfig } from "../store";
import { mt } from "../i18n";
import type { ConnectorProvider } from "../../shared/types";

export function registerConnectorsIpc(ipc: Pick<IpcMain, "handle">): void {
  ipc.handle("connectors:test", async (_event, requestId: string, provider: ConnectorProvider) => {
    const config = loadConfig();
    // Testten ÖNCE unut: kullanıcı bu düğmeye basıyorsa portalde bir şey
    // düzeltmiş olabilir ve bizim eski "bozuk" notumuz, testin de o
    // entegrasyonu atlamasına yol açardı.
    forgetConnectorHealth(provider);
    const result = await testConnector(requestId, provider, config.axetWorkspaceDir);
    // İptal EDİLEN test bir sonuç değildir.
    if (!result.cancelled) {
      const current = loadConfig();
      saveConfig({
        connectorLastResults: {
          ...current.connectorLastResults,
          [provider]: {
            connected: result.connected,
            detail: result.detail,
            error: result.error,
            missing: result.missing,
            checkedAt: new Date().toISOString()
          }
        },
        // DOĞRULAMA VE BAĞLANMA TEK ADIM.
        connectorEnabled: { ...current.connectorEnabled, [provider]: result.connected }
      });
    }
    return result;
  });

  // "Bağlantıyı Kes" — doğrulama YOK, ağ çağrısı YOK, anında.
  ipc.handle("connectors:setEnabled", (_event, provider: ConnectorProvider, enabled: boolean) => {
    const current = loadConfig();
    const config = saveConfig({ connectorEnabled: { ...current.connectorEnabled, [provider]: enabled } });
    return { ok: true, config };
  });

  ipc.handle("connectors:cancelTest", (_event, requestId: string) => {
    cancelConnectorTest(requestId);
    return { ok: true };
  });

  ipc.handle("connectors:getMcpUrl", (_event, provider: ConnectorProvider) => mcpUrlFor(provider));

  // Raporlar ekranı (2026-10-19): Markdown dışa aktarma, kaydet diyaloğuyla.
  ipc.handle("reports:saveMarkdown", async (_event, text: unknown, suggestedName: unknown) => {
    if (typeof text !== "string") return { canceled: true, error: "badInput" };
    const name = typeof suggestedName === "string" && suggestedName.trim() ? path.basename(suggestedName) : "rapor.md";
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showSaveDialog(win ?? (undefined as any), {
      title: mt("dialog.saveReport"),
      defaultPath: name,
      filters: [{ name: "Markdown", extensions: ["md"] }]
    });
    if (result.canceled || !result.filePath) return { canceled: true };
    try {
      await fs.writeFile(result.filePath, text, "utf-8");
      return { canceled: false, filePath: result.filePath };
    } catch (error) {
      return { canceled: false, error: error instanceof Error ? error.message : String(error) };
    }
  });
}
