// SAP GUI Scripting kanalları: köprü yönetimi, ekran/düğüm/eylem, ajan adımı.
import { BrowserWindow, dialog } from "electron";
import { promises as fs } from "node:fs";
import type { IpcMain } from "electron";
import {
  startGuiScriptBridge,
  stopGuiScriptBridge,
  isGuiScriptBridgeRunning,
  getGuiScriptBridgePort,
  getGuiScriptBridgeEndpoint,
  type GuiScriptPrdSystem
} from "../sapGuiScriptManager";
import {
  guiScriptListConnections,
  guiScriptListSessions,
  guiScriptGetNode,
  guiScriptPerformAction,
  guiScriptPreflight,
  guiScriptGetScreen,
  guiScriptScreenshot
} from "../sapGuiScriptClient";
import { getEmbeddedGuiScriptRuntime } from "../embeddedRuntime";
import { runSapGuiAgentStep, cancelSapGuiAgentStep } from "../sapGuiScriptAgent";
import { shouldUseConnectors } from "../connectorPolicy";
import { mt } from "../i18n";
import type { GuiScriptActionPayload, GuiScriptScreenshotMethod } from "../../shared/types";

const DEFAULT_GUI_SCRIPT_BRIDGE_PORT = 8790;

export interface GuiScriptIpcDeps {
  mainWindowFn: () => BrowserWindow | null;
  loadGuiScriptPrdSystems: () => Promise<GuiScriptPrdSystem[]>;
  refreshGuiScriptPrdSystems: (reason: string) => Promise<void>;
}

export function registerGuiScriptIpc(ipc: Pick<IpcMain, "handle">, deps: GuiScriptIpcDeps): void {
  const { mainWindowFn, loadGuiScriptPrdSystems, refreshGuiScriptPrdSystems } = deps;

  ipc.handle("sapGuiScript:start", async () => {
    const runtime = getEmbeddedGuiScriptRuntime();
    if (!runtime) {
      return {
        ok: false,
        running: false,
        port: null,
        message: mt("guiScript.runtimeMissing")
      };
    }
    // PRD listesi köprü AÇILIRKEN ortam değişkeniyle veriliyor.
    let prdSystems: GuiScriptPrdSystem[];
    try {
      prdSystems = await loadGuiScriptPrdSystems();
    } catch (err) {
      return {
        ok: false,
        running: false,
        port: null,
        message: mt("guiScript.prdListFailed", { detail: (err as Error).message })
      };
    }
    const result = await startGuiScriptBridge({
      pythonPath: runtime.pythonPath,
      scriptPath: runtime.bridgeScriptPath,
      port: DEFAULT_GUI_SCRIPT_BRIDGE_PORT,
      prdSystems
    });
    // Liste okunduktan sonra, köprü ayağa kalkana kadar bir tier değişmiş
    // olabilir.
    if (result.ok && !result.alreadyRunning) await refreshGuiScriptPrdSystems("start");
    return { ok: result.ok, running: result.ok, port: result.ok ? result.port : null, message: result.message };
  });

  ipc.handle("sapGuiScript:stop", async () => {
    stopGuiScriptBridge();
    return { ok: true };
  });

  ipc.handle("sapGuiScript:status", async () => {
    // `external` artık hep false: token'ı bilinmeyen köprü benimsenmiyor.
    return { running: isGuiScriptBridgeRunning(), port: getGuiScriptBridgePort(), external: false };
  });

  // Teşhis — köprü ayaktaysa SAP GUI'nin gerçek durumunu ÖLÇER.
  ipc.handle("sapGuiScript:preflight", async () => {
    const bridge = getGuiScriptBridgeEndpoint();
    if (!bridge) return { ok: false, error: mt("guiScript.bridgeNotRunning") };
    return guiScriptPreflight(bridge);
  });

  ipc.handle("sapGuiScript:getScreen", async (_event, connIdx: number, sessIdx: number) => {
    const bridge = getGuiScriptBridgeEndpoint();
    if (!bridge) return { ok: false, error: mt("guiScript.bridgeNotRunning") };
    return guiScriptGetScreen(bridge, connIdx, sessIdx);
  });

  ipc.handle("sapGuiScript:screenshot", async (_event, connIdx: number | null, sessIdx: number | null, method: GuiScriptScreenshotMethod) => {
    const bridge = getGuiScriptBridgeEndpoint();
    if (!bridge) return { ok: false, error: mt("guiScript.bridgeNotRunning") };
    return guiScriptScreenshot(bridge, connIdx, sessIdx, method);
  });

  ipc.handle("sapGuiScript:listConnections", async () => {
    const bridge = getGuiScriptBridgeEndpoint();
    if (!bridge) return { ok: false, error: mt("guiScript.bridgeNotRunning") };
    return guiScriptListConnections(bridge);
  });

  ipc.handle("sapGuiScript:listSessions", async (_event, connIdx: number) => {
    const bridge = getGuiScriptBridgeEndpoint();
    if (!bridge) return { ok: false, error: mt("guiScript.bridgeNotRunning") };
    return guiScriptListSessions(bridge, connIdx);
  });

  ipc.handle("sapGuiScript:getNode", async (
    _event,
    connIdx: number,
    sessIdx: number,
    elementId: string | null,
    window?: { rows?: number; rowOffset?: number }
  ) => {
    const bridge = getGuiScriptBridgeEndpoint();
    if (!bridge) return { ok: false, error: mt("guiScript.bridgeNotRunning") };
    return guiScriptGetNode(bridge, connIdx, sessIdx, elementId, window);
  });

  ipc.handle("sapGuiScript:performAction", async (_event, connIdx: number, sessIdx: number, payload: GuiScriptActionPayload) => {
    const bridge = getGuiScriptBridgeEndpoint();
    if (!bridge) return { ok: false, error: mt("guiScript.bridgeNotRunning") };
    return guiScriptPerformAction(bridge, connIdx, sessIdx, payload);
  });

  // Faz 2 — Kayıt + Tekrar Oynatma: script'i JSON olarak diske kaydet/aç.
  // Diyalog SAHİBİ pencere: odaklı pencere yoksa ilk pencere.
  const dialogOwner = () =>
    BrowserWindow.getFocusedWindow() ?? mainWindowFn() ?? BrowserWindow.getAllWindows()[0] ?? null;

  ipc.handle("sapGuiScript:saveScript", async (_event, jsonText: string, suggestedName?: string) => {
    try {
      const owner = dialogOwner();
      const result = owner
        ? await dialog.showSaveDialog(owner, {
            title: mt("dialog.saveGuiScriptJson"),
            defaultPath: suggestedName || "sap-gui-script.json",
            filters: [{ name: "JSON", extensions: ["json"] }]
          })
        : await dialog.showSaveDialog({
            title: mt("dialog.saveGuiScriptJson"),
            defaultPath: suggestedName || "sap-gui-script.json",
            filters: [{ name: "JSON", extensions: ["json"] }]
          });
      if (result.canceled || !result.filePath) return { canceled: true };
      await fs.writeFile(result.filePath, jsonText, "utf-8");
      return { canceled: false, filePath: result.filePath };
    } catch (err) {
      return { canceled: false, error: (err as Error).message };
    }
  });

  ipc.handle("sapGuiScript:openScript", async () => {
    try {
      const owner = dialogOwner();
      const options = {
        title: mt("dialog.openGuiScriptJson"),
        properties: ["openFile" as const],
        filters: [{ name: "JSON", extensions: ["json"] }]
      };
      const result = owner ? await dialog.showOpenDialog(owner, options) : await dialog.showOpenDialog(options);
      if (result.canceled || result.filePaths.length === 0) return { canceled: true };
      const content = await fs.readFile(result.filePaths[0], "utf-8");
      return { canceled: false, filePath: result.filePaths[0], content };
    } catch (err) {
      return { canceled: false, error: (err as Error).message };
    }
  });

  // Faz 3 — AI Agent ile doğal dil otomasyonu.
  ipc.handle("sapGuiScript:agentStep", async (_event, requestId: string, prompt: string, model: string | null, userText?: string) => {
    try {
      const result = await runSapGuiAgentStep(requestId, prompt, model, shouldUseConnectors([userText]));
      return { ok: !result.cancelled, text: result.text, cancelled: result.cancelled };
    } catch (err) {
      return { ok: false, error: (err as Error).message };
    }
  });

  ipc.handle("sapGuiScript:cancelAgentStep", async (_event, requestId: string) => {
    cancelSapGuiAgentStep(requestId);
    return { ok: true };
  });
}
