// Ajan Alanı kanalları: motorlar, ajan kayıtları, Akış iletimi, geçmiş, dosyalar.
import { app, shell } from "electron";
import path from "node:path";
import type { IpcMain, BrowserWindow, IpcMainInvokeEvent } from "electron";
import {
  createAxetAgentsCache,
  detectEngines,
  engineDetails,
  runAxetCode,
  whereOnPath
} from "../agentEngineProbe";
import { detectClaudeLauncher } from "../claudeInstall";
import { ensureToolDirsOnPath } from "../toolPath";
import { axetBinaryMessage, axetBinaryStatus } from "../axetCodeVersion";
import { launcherName } from "../../shared/agentEngines";
import { loadConfig } from "../store";
import { appLog } from "../appLog";
import { mt } from "../i18n";
import { readAgentPatch, readAgentRegistration } from "../agentMonitor";
import { isLeadRole, agentHintFor } from "../../shared/leadCommands";
import { TEAM_HINT } from "../teamBridge";
import { clearFlowHistory, loadFlowHistory, readFlowRange, saveFlowHistory } from "../flowHistoryStore";
import { grantUserRoot } from "../fsExplorer";
import { computeProjectDir } from "../launcher";
import type { AgentMonitor } from "../agentMonitor";
import type { AgentSender } from "../agentSend";
import type { TeamLead } from "../teamLead";
import type { SapService } from "../../shared/types";
import type { AgentEngineInfo } from "../../shared/agentTypes";

// Engines önbelleği (Tur 12): registerIpc kapsamından modül seviyesine taşındı.
// getClaudeLauncherNameFromCache() ile terminal modülü lazy okuma yapabilir.
let engineCache: { at: number; value: AgentEngineInfo[] } | null = null;

/** Terminal modülünün shellAgentWatch'ı için lazy launcher-adı getter. */
export function getClaudeLauncherNameFromCache(): string {
  const launcher = engineCache?.value.find((e) => e.id === "claude")?.launcher;
  if (!launcher) return "";
  return launcherName(launcher.path || launcher.name) || "";
}

// Akış geçmişi: userData/flow-history
const flowHistoryDir = () => path.join(app.getPath("userData"), "flow-history");

export interface AgentsIpcDeps {
  mainWindowFn: () => BrowserWindow | null;
  agentMonitor: AgentMonitor;
  agentSender: AgentSender;
  teamHinted: Set<string>;
  teamServer: { port: number } | null;
  teamLead: TeamLead;
  rendererCalls: Map<string, (value: unknown) => void>;
}

export function registerAgentsIpc(ipc: Pick<IpcMain, "handle">, deps: AgentsIpcDeps): void {
  const { mainWindowFn, agentMonitor, agentSender, teamHinted, teamLead, rendererCalls } = deps;
  // teamServer değeri değişebilir; fonksiyon olarak almak yerine deps nesnesinden izleriz.
  const getTeamServer = () => deps.teamServer;

  const cachedAxetAgents = createAxetAgentsCache();

  // Ajan Alanı (spec 2026-10-17 ajan-alani §3): kurulu motorlar.
  ipc.handle("agents:engines", async (_event, force?: unknown) => {
    const fresh = force === true;
    if (!fresh && engineCache && Date.now() - engineCache.at < 60_000) return engineCache.value;
    // Araçlar'dan yeni kurulan npm motoru / Node.js: klasörü PATH'te değilse eklenir.
    ensureToolDirsOnPath();
    try {
      const value = await detectEngines({
        where: whereOnPath,
        axetStatus: () => axetBinaryStatus(fresh),
        axetMessage: axetBinaryMessage,
        details: engineDetails,
        claudeLauncher: () => detectClaudeLauncher(),
        launcherNote: (l) => mt("engines.claudeLauncher", { name: l.name, provider: l.provider === "foundry" ? "Azure/Foundry" : l.provider === "bedrock" ? "AWS Bedrock" : "Google Vertex" })
      });
      engineCache = { at: Date.now(), value };
      return value;
    } catch {
      return [];
    }
  });

  ipc.handle("agents:axetAgents", (_event, cwd: unknown) => cachedAxetAgents(typeof cwd === "string" ? cwd : "", runAxetCode));

  ipc.handle("agents:which", (_event, binary: unknown) => whereOnPath(typeof binary === "string" ? binary : ""));

  ipc.handle("agents:register", (_event, raw: unknown) => {
    const reg = readAgentRegistration(raw);
    if (reg) {
      agentMonitor.register(reg);
      // Yeni süreç: ekip aracı ipucu yeniden verilsin.
      teamHinted.delete(reg.paneId);
    }
  });

  // Tur 13: rol değişti / ekibe taşındı / kabuğa rol verildi.
  ipc.handle("agents:update", (_event, paneId: unknown, raw: unknown) => {
    const patch = readAgentPatch(raw);
    if (typeof paneId !== "string" || !patch) return false;
    const before = agentMonitor.agents().find((a) => a.reg.paneId === paneId)?.reg;
    const ok = agentMonitor.update(paneId, patch);
    if (ok && before && patch.role !== undefined && isLeadRole(before.role) !== isLeadRole(patch.role)) teamHinted.delete(paneId);
    if (ok && before && patch.workspaceId && patch.workspaceId !== before.workspaceId) {
      teamHinted.delete(paneId);
      teamLead.forgetSpawn(paneId);
    }
    if (ok) appLog("ajan.guncellendi", { alan: Boolean(patch.workspaceId), rol: patch.role !== undefined });
    return ok;
  });

  ipc.handle("agents:unregister", (_event, paneId: unknown) => {
    if (typeof paneId === "string") agentMonitor.unregister(paneId);
  });

  ipc.handle("agents:answer", (_event, paneId: unknown, callId: unknown, index: unknown) =>
    typeof paneId === "string" && typeof callId === "string" && typeof index === "number"
      ? agentMonitor.answer(paneId, callId, index)
      : { ok: false, reason: "notAnswerable" }
  );

  // Tur 7: "Kendi cevabını yaz" (serbest cevap). Tur 9: "Yeniden dene" ve "İptal".
  ipc.handle("agents:retry", (_event, paneId: unknown) => (typeof paneId === "string" ? agentMonitor.retryNow(paneId) : "noAgent"));
  ipc.handle("agents:retryCancel", (_event, paneId: unknown) => (typeof paneId === "string" ? agentMonitor.cancelRetry(paneId) : false));
  ipc.handle("agents:answerText", (_event, paneId: unknown, callId: unknown, text: unknown) =>
    typeof paneId === "string" && typeof callId === "string" && typeof text === "string"
      ? agentMonitor.answerText(paneId, callId, text)
      : { ok: false, reason: "notAnswerable" }
  );

  ipc.handle("agents:snapshot", () => agentMonitor.snapshot());

  // Akış mesaj kutusu (spec 2026-10-18 ajanlar-yeniden §2): yalnız ana pencereden.
  ipc.handle("agents:send", async (event, workspaceId: unknown, paneId: unknown, text: unknown) => {
    const mainWindow = mainWindowFn();
    if (!mainWindow || mainWindow.isDestroyed() || event.sender !== mainWindow.webContents) {
      return { ok: false, reason: "invalid" };
    }
    try {
      // Ekip aracı ipucu (Tur 4): ekipte 2+ ajan varsa bölmeye ilk Akış mesajında bir kez.
      // Tur 7: Lider yöneticilik rehberini alır; ekip tek kişiyse de.
      // Tur 10: lidere sonraki her mesajda kısa hatırlatma.
      const key = typeof paneId === "string" ? paneId : "";
      let line = text;
      if (getTeamServer() && key && typeof text === "string") {
        const cfg = loadConfig();
        const ws = cfg.terminalWorkspaces.find((w) => w.id === workspaceId);
        const pane = ws?.panes.find((p) => p.id === key);
        // H11: kabuk bölmesinde başlatılan lider de lider ipucu almalı.
        const paneRole = pane?.agent?.role ?? pane?.shellAgent?.role ?? "";
        const hint = agentHintFor({
          lead: Boolean(paneRole && isLeadRole(paneRole) && !pane?.agent?.spawnedBy),
          first: !teamHinted.has(key),
          // H11: kabuk+shellAgent bölmeleri de takıma dahil.
          teamSize: ws?.panes.filter((p) => p.kind === "agent" || p.shellAgent).length ?? 0,
          max: cfg.leadMaxAgents,
          canSpawn: cfg.leadTeam !== false,
          teamHint: TEAM_HINT
        });
        if (hint && text.length + hint.length <= 2000) line = `${text}${hint}`;
      }
      const result = await agentSender.send(workspaceId, paneId, line);
      if (result.ok && line !== text) teamHinted.add(key);
      return result;
    } catch {
      return { ok: false, reason: "writeFailed" };
    }
  });

  // Lider ekip yönetimi (Tur 7): renderer'ın açtı/kapattı/onay cevabı (yalnız ana pencereden).
  ipc.handle("team:reply", (event, requestId: unknown, value: unknown) => {
    const mainWindow = mainWindowFn();
    if (!mainWindow || mainWindow.isDestroyed() || event.sender !== mainWindow.webContents || typeof requestId !== "string") return;
    rendererCalls.get(requestId)?.(value);
  });

  // Akış geçmişi (Tur 4): yalnız ana pencereden.
  const fromMain = (event: IpcMainInvokeEvent) =>
    Boolean(mainWindowFn() && !mainWindowFn()!.isDestroyed() && event.sender === mainWindowFn()!.webContents);

  ipc.handle("flow:load", (event, workspaceId: unknown) => (fromMain(event) ? loadFlowHistory(flowHistoryDir(), workspaceId) : []));
  // 2026-10-21: kayıt zaman tabanlı; Pano/Raporlar aralığı diskten.
  ipc.handle("flow:save", (event, workspaceId: unknown, events: unknown) =>
    fromMain(event) ? saveFlowHistory(flowHistoryDir(), workspaceId, events, { days: loadConfig().flowHistoryDays }) : false
  );
  ipc.handle("flow:range", (event, workspaceId: unknown, from: unknown, to: unknown) =>
    fromMain(event) ? readFlowRange(flowHistoryDir(), workspaceId, from, to) : { events: [], total: 0, oldest: null, full: false }
  );
  ipc.handle("flow:clear", (event, workspaceId: unknown) => (fromMain(event) ? clearFlowHistory(flowHistoryDir(), workspaceId) : false));

  // Ajanlar > Dosyalar: alan kökü. Alan kaydındaki root alanından okunur.
  ipc.handle("agents:filesRoot", (event, workspaceId: unknown): string | null => {
    if (!fromMain(event)) return null;
    if (typeof workspaceId !== "string") return null;
    const cfg = loadConfig();
    const ws = cfg.terminalWorkspaces.find((w) => w.id === workspaceId);
    const cwd = ws?.root?.trim() || "";
    if (!cwd) return null;
    return grantUserRoot(cwd);
  });

  // Ajanlar > Dosyalar: alan kökünü Gezgin'de aç.
  ipc.handle("changes:openRoot", async (event, workspaceId: unknown) => {
    if (!fromMain(event)) return false;
    if (typeof workspaceId !== "string") return false;
    const cfg = loadConfig();
    const ws = cfg.terminalWorkspaces.find((w) => w.id === workspaceId);
    const cwd = ws?.root?.trim() || "";
    if (!cwd) return false;
    try {
      return (await shell.openPath(cwd)) === "";
    } catch {
      return false;
    }
  });

  ipc.handle("project:resolveDir", (_event, customerPath: string[], service: SapService) => {
    const config = loadConfig();
    return computeProjectDir(config, customerPath, service);
  });
}
