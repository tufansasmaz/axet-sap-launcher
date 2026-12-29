import { app, BrowserWindow, ipcMain, dialog, Menu, shell, screen, session, Notification } from "electron";
import path from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { ensureToolDirsOnPath } from "./toolPath";
import { randomUUID } from "node:crypto";
import { loadLandscape } from "./sapLandscape";
import { installGlobalSkills, isGlobalInstallHealthy } from "./sapToolkit";
import { loadConfig, saveConfig } from "./store";
import { THEME_SURFACES } from "../shared/themeSurfaces";
import { mt } from "./i18n";
import { loadManualSystems } from "./manualSystems";
import { mergeManualSystems } from "./manualMerge";
import { writeTerminal, disposeAllTerminals, getTerminalTail, getTerminalPid, terminalCwds } from "./terminalManager";
import { createAgentMonitor, type AgentErrorNotice } from "./agentMonitor";
import { agentNotificationFor, type AgentNotificationKind } from "./agentNotification";
import { createEngineGate, type GateAgent } from "./agentGate";
import { createAgentReader, liveAxetDbPort } from "./agentReaders";
import { createSessionRegistry } from "./agentAxetReader";
import { teamAgentPanes } from "../shared/terminalLayout";
import { createAgentSender } from "./agentSend";
import { createTeamBridge, startTeamBridgeServer, TEAM_CMD, TEAM_PS1, TEAM_SH } from "./teamBridge";
import { createTeamLead, type LeadApprovalRequest, type LeadSpawnRequest } from "./teamLead";
import { createLeadTaskStore } from "./leadTaskStore";
import { isLeadRole, leadHint, newLeadTaskId } from "../shared/leadCommands";
import { loadFlowHistory } from "./flowHistoryStore";
import { AXET_SETUP_DETAIL, isAgentEngineId } from "../shared/agentTypes";
import { axetAutoSetupPrefs, type AgentAutoSetupEvent } from "../shared/axetSetupPrefs";
import { stopAllRfcBridges, stopRfcBridge } from "./rfcBridgeManager";
import { setAdtActivityListener, stopAllReadonlyServers, stopReadonlyServer } from "./adtReadonlyServerManager";
import { closeWriteSession, hasPendingApproval, stopApprovalServer } from "./sapWrite/server";
import { anyCwdUnder, getSystemRestarter, setSystemRestarter, sleepIdleSystems } from "./systemSleep";
import { normalizeSystemSleepMinutes } from "../shared/systemSleep";
import { disconnectActiveSap } from "./sapDisconnect";
import { createProcessErrorReporter } from "./processErrors";
import { setApprovalCandidateProvider } from "./sapWrite/approvalEvents";
import { createPaneApprovalRouter } from "./sapWrite/paneApprovals";
import { registerSapWriteIpc } from "./sapWrite/ipc";
import { registerWriteHistoryIpc } from "./sapWrite/history";
import { registerSapReadIpc } from "./sapReadIpc";
import { registerLandscapeIpc } from "./ipc/landscapeIpc";
import { registerSkillsIpc } from "./ipc/skillsIpc";
import { registerConnectionIpc } from "./ipc/connectionIpc";
import { registerConfigIpc } from "./ipc/configIpc";
import { registerWindowIpc } from "./ipc/windowIpc";
import { registerTerminalIpc } from "./ipc/terminalIpc";
import { registerAgentsIpc, getClaudeLauncherNameFromCache } from "./ipc/agentsIpc";
import { registerFsIpc } from "./ipc/fsIpc";
import { registerUpdatesIpc } from "./ipc/updatesIpc";
import { registerChatIpc } from "./ipc/chatIpc";
import { registerConnectorsIpc } from "./ipc/connectorsIpc";
import { registerGuiScriptIpc } from "./ipc/guiScriptIpc";
import { registerSupportIpc } from "./support/ipc";
import { registerAppsIpc } from "./appsIpc";
import { registerAppTemplatesIpc } from "./appTemplatesIpc";
import { appLog, appLogPath } from "./appLog";
import { isPathAllowed, stopAllWatches } from "./fsExplorer";
import { getActiveContext, setActiveContextEmitter, removeActiveSap, setActiveSapSleeping } from "./activeContext";
import { focusSystem, getSystem, removeSystem, setSystemWakeHandler, touchSystem } from "./sapSystems";
import { scrubInheritedAdtEnv } from "./adtHttpToken";
import { checkForUpdates } from "./updater";

import { sendChatMessage, cancelAllChatMessages, dropAllPrewarmed, stopPrewarming, activeChatCwds } from "./axetChat";
import { persistUpdateSeen } from "./axetCodeVersion";
import { closeSessionDbs } from "./axetSessionDb";
import { loadChatSessions } from "./chatStore";
import { stopGuiScriptBridge, getGuiScriptBridgeEndpoint, type GuiScriptPrdSystem } from "./sapGuiScriptManager";
import { guiScriptSetPrdSystems } from "./sapGuiScriptClient";
import { collectPrdSystems } from "./guiScriptPrdSystems";
import { cancelAllSapGuiAgentSteps } from "./sapGuiScriptAgent";
import { installIpcSenderGuard, isMainWindowSenderUntrusted } from "./ipcSenderGuard";
import { installWindowGuards, isAppUrl, type AppOrigin } from "./windowGuard";
import { cancelAllConnectorTests } from "./agenticConnectors";
import { notificationFor } from "./chatNotification";
import type { ActiveSapContext, AppConfig } from "../shared/types";

// Çoklu sistem: ADT portu + jetonu sistem başına (sapSystems.ts). NTT
// Studio'yu başlatan ortamdan miras kalan ADT değişkenleri hiçbir alt sürece
// geçmesin.
scrubInheritedAdtEnv();

/**
 * Bir sistemin bağlantısını kesiyor: bağlam, onay oturumu, ADT sunucusu,
 * köprü, kayıt (sapDisconnect.ts sırası). Önceden ısınmış sohbet süreçleri de
 * bırakılıyor — ortamlarındaki jeton artık hiçbir sunucuya ait değil.
 */
function disconnectSystem(projectDir: string): void {
  const target = getActiveContext().systems?.find((s) => s.projectDir === projectDir) ?? null;
  disconnectActiveSap({
    getSap: () => target ?? ({ projectDir } as ActiveSapContext),
    clearSap: () => {
      removeActiveSap(projectDir);
      removeSystem(projectDir);
      setSystemRestarter(projectDir, null);
    },
    stopRfcBridge,
    stopAdtServer: stopReadonlyServer,
    closeWriteSession,
    log: appLog
  });
  // Kayıt ile bağlamın odağı aynı sistemde kalsın.
  const focused = getActiveContext().sap;
  if (focused) focusSystem(focused.projectDir);
  dropAllPrewarmed();
}

// ---------------------------------------------------------------------------
// Boştaki sistemi uyutma (systemSleep.ts, kucukler-3 madde 1)
// ---------------------------------------------------------------------------
// Dakikada bir: ayardaki süre boyunca ADT isteği almamış, bağlı bölmesi/turu
// ve bekleyen onayı olmayan sistemin ADT sunucusu + RFC köprüsü kapanır.
// Etkinlik = sunucunun her araç çağrısında yazdığı `[adt-audit]` satırı (ve
// süreç açılışı/odak). Uyanma sapSystems.wakeIfSleeping'den: yeni jeton,
// aynı port; sunucular burada arka planda açılıyor.
let systemSleepTimer: NodeJS.Timeout | null = null;

function startSystemSleepLoop(): void {
  if (systemSleepTimer) return;
  setAdtActivityListener((projectDir) => touchSystem(projectDir));
  setSystemWakeHandler((rec) => {
    setActiveSapSleeping(rec.projectDir, false);
    const restart = getSystemRestarter(rec.projectDir);
    if (!restart) return;
    appLog("sap.uyandi", { sistem: rec.systemId });
    restart(rec.token)
      .then((ok) => {
        if (!ok) appLog("sap.uyandi", { sistem: rec.systemId, sonuc: "basarisiz" });
      })
      .catch((err) => appLog("sap.uyandi", { sistem: rec.systemId, sonuc: "hata", sebep: (err as Error).message }));
  });
  systemSleepTimer = setInterval(() => {
    const slept = sleepIdleSystems({
      now: Date.now(),
      idleMinutes: normalizeSystemSleepMinutes(loadConfig().systemIdleSleepMinutes),
      hasOpenPane: (dir) => anyCwdUnder([...terminalCwds(), ...activeChatCwds()], dir),
      hasPendingApproval,
      stopServers: (dir) => {
        stopReadonlyServer(dir);
        stopRfcBridge(dir);
        closeWriteSession(dir);
      }
    });
    if (slept.length === 0) return;
    for (const dir of slept) {
      setActiveSapSleeping(dir, true);
      appLog("sap.uyudu", { sistem: getSystem(dir)?.systemId ?? "-" });
    }
    // Isıtılmış sohbet süreçlerinin ortamındaki jeton artık geçersiz.
    dropAllPrewarmed();
  }, 60_000);
  systemSleepTimer.unref?.();
}

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const isDev = !app.isPackaged;
const APP_USER_MODEL_ID = "com.nttdata.axet.saplauncher";

// Genel kullanım için: aynı anda iki kopya açılıp landscape/manuel sistem
// dosyalarına çakışan yazma yapmasın — ikinci başlatma denemesi mevcut
// pencereyi öne getirir, yeni bir process açmaz.
const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) {
  app.quit();
}

// Beklenmeyen hatalar sessizce process'i çökertip kullanıcıyı "uygulama
// birden kapandı" durumunda bırakmasın — en azından bir hata penceresi
// göster, log'a yaz. Eskiden yalnız konsola yazılıyordu (paketlenmiş
// uygulamada görünmez) ve her hata bir modal açıyordu (bkz. processErrors.ts).
const processErrors = createProcessErrorReporter({
  log: (event, fields) => {
    console.error(event, fields);
    appLog(event, fields);
  },
  showDialog: (title, body) => dialog.showErrorBox(title, body),
  dialogTitle: () => mt("app.unexpectedErrorTitle"),
  now: () => Date.now()
});
process.on("uncaughtException", (err) => processErrors.uncaught(err));
process.on("unhandledRejection", (reason) => processErrors.rejection(reason));

app.disableHardwareAcceleration();

// axet.flows 2026-09-04'te kaldırıldı; localhost iframe'i artık yok.
// disable-site-isolation-trials anahtarı Site Isolation'ı devre dışı bırakırdı
// — gerekçesi ortadan kalktığına göre bu güvenlik saldırı yüzeyini kapatıyoruz.
app.setAppUserModelId(APP_USER_MODEL_ID);

// NOT: Menu.setApplicationMenu(null) YAPMA — Electron'da Ctrl+C/Ctrl+V/Ctrl+X/Ctrl+A gibi
// standart klavye kısayolları, Chromium tarafında bir uygulama menüsündeki Edit rolleri
// (cut/copy/paste/selectAll) üzerinden accelerator olarak kayıt edilir. Menü null olunca
// bu kısayollar (özellikle Windows/Linux'ta) input alanlarında tamamen çalışmaz olur —
// kullanıcı adı/şifre kutularına yapıştırma yapılamamasının sebebi budur.
// frame:false olduğu için bu menü zaten görsel olarak hiçbir yerde render edilmez,
// sadece klavye kısayollarını canlı tutmak için var.
//
// "paste"/"pasteAndMatchStyle" rollerinde `registerAccelerator: false` AÇIKÇA
// belirtildi (Electron zaten bu rollerde varsayılan olarak böyle davranıyor —
// burada sadece niyeti dokümante ediyoruz). Chromium, native klavye tuşu ile
// tetiklenen Ctrl+V'yi (kaynak: kMenuOrKeyBinding) HER ZAMAN izin verir — bu
// menü accelerator'ından tamamen bağımsızdır, dolayısıyla gömülü terminaldeki
// (xterm.js) Ctrl+V sorunu bu menüden KAYNAKLANMIYORDU. Gerçek kök sebep
// EmbeddedTerminal.tsx'teki keydown handler'ın `preventDefault()` çağırıp
// tarayıcının native paste komutunu (ve dolayısıyla gerçek "paste" DOM
// event'ini) hiç tetiklenmeden iptal etmesiydi — bkz. o dosyadaki not.
Menu.setApplicationMenu(
  Menu.buildFromTemplate([
    {
      label: "Edit",
      submenu: [
        { role: "undo" },
        { role: "redo" },
        { type: "separator" },
        { role: "cut" },
        { role: "copy" },
        { role: "paste", registerAccelerator: false },
        { role: "pasteAndMatchStyle", registerAccelerator: false },
        { role: "delete" },
        { role: "selectAll" }
      ]
    }
  ])
);

let mainWindow: BrowserWindow | null = null;

// İş B — Bildirim: sohbet başlığını disk'ten oku (en az değişiklik).
// Sapma: loadChatSessions() tüm oturumları okuyor — tek bir chatId için
// fazla. Performans baskısı yok: bildirim zaten seyrek olay.
function getChatTitle(chatId: string): string {
  try {
    const r = loadChatSessions();
    if (!r.ok) return "";
    return r.state.sessions.find((s) => s.id === chatId)?.title ?? "";
  } catch {
    return "";
  }
}

// Windows GC'nin click handler'ı düşürmemesi için yaşayan bildirimleri sakla.
// 'click' | 'close' | 'failed' olayında kaldırılır.
const _liveNotifications = new Set<InstanceType<typeof Notification>>();

function showChatNotification(chatId: string, kind: Parameters<typeof notificationFor>[0]): void {
  try {
    if (!Notification.isSupported()) return;
    const cfg = loadConfig();
    const enabled = cfg.chatNotifications !== false;
    // Pencere küçültülmüşse veya odak yoksa bildirim göster.
    const isFocusedAndVisible = (mainWindow?.isFocused() ?? false) && !(mainWindow?.isMinimized() ?? true);
    const lang = (cfg.language === "en" ? "en" : "tr") as "tr" | "en";
    const payload = notificationFor(kind, isFocusedAndVisible, enabled, getChatTitle(chatId), lang);
    if (!payload) return;
    const n = new Notification({ title: payload.title, body: payload.body, silent: false, icon: resolveIconPath() });
    _liveNotifications.add(n);
    const cleanup = () => _liveNotifications.delete(n);
    n.on("close", cleanup);
    n.on("failed", cleanup);
    n.on("click", () => {
      cleanup();
      if (!mainWindow || mainWindow.isDestroyed()) return;
      // Pencereyi öne getir: show() (gizliyse) → restore() (küçültülmüşse) → focus().
      mainWindow.show();
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
      mainWindow.webContents.send("chat:open", chatId);
    });
    n.show();
  } catch {
    // Ana süreçte yakalanmamış istisna bırakılmamalı.
  }
}

// Ajan Alanı bildirimi (spec 2026-10-17 ajan-alani §9). Sohbet bildirimiyle
// aynı ayar (`chatNotifications`) ve aynı yaşam döngüsü; tıklayınca Ajanlar
// ekranı ve o ajanın bölmesi açılıyor. Gövde sabit, içerik yok.
function showAgentNotification(paneId: string, agentName: string, kind: AgentNotificationKind, error?: AgentErrorNotice): void {
  try {
    if (!Notification.isSupported()) return;
    const cfg = loadConfig();
    const isFocusedAndVisible = (mainWindow?.isFocused() ?? false) && !(mainWindow?.isMinimized() ?? true);
    const lang = cfg.language === "en" ? "en" : "tr";
    // Tur 6: masaüstü bildirimi iki ayarın kesişimi (Masaüstü bildirimleri + Ajan bildirimleri).
    const payload = agentNotificationFor(kind, isFocusedAndVisible, cfg.chatNotifications !== false && cfg.agentNotifications !== false, agentName, lang, error);
    if (!payload) return;
    const n = new Notification({ title: payload.title, body: payload.body, silent: false, icon: resolveIconPath() });
    _liveNotifications.add(n);
    const cleanup = () => _liveNotifications.delete(n);
    n.on("close", cleanup);
    n.on("failed", cleanup);
    n.on("click", () => {
      cleanup();
      if (!mainWindow || mainWindow.isDestroyed()) return;
      mainWindow.show();
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
      mainWindow.webContents.send("agents:open", paneId);
    });
    n.show();
  } catch {
    // Ana süreçte yakalanmamış istisna bırakılmamalı.
  }
}

// Ajan izleyicisi (spec 2026-10-17 ajan-alani §6). Modül düzeyinde tek örnek;
// zamanlayıcı registerIpc'de kuruluyor, kapanışta duruyor.
const agentSessions = createSessionRegistry();
// Tur 9: aynı motorda aynı anda çalışan ajan sınırı ve 429 ortak beklemesi
// (agentGate.ts). Otomatik gönderimler (yeniden deneme, lider görevi, pano) geçer.
const engineGate = createEngineGate({
  now: () => Date.now(),
  limit: (engine) => (engine === "axet-code" ? loadConfig().agentConcurrency : 0)
});
const gateAgents = (alsoRunning: readonly string[] = []): GateAgent[] =>
  agentMonitor.agents().map((a) => ({ paneId: a.reg.paneId, engine: a.reg.engine, running: a.status?.state === "running" || alsoRunning.includes(a.reg.paneId) }));
const agentMonitor = createAgentMonitor({
  now: () => Date.now(),
  createReader: (reg) =>
    createAgentReader(reg, {
      now: () => Date.now(),
      port: liveAxetDbPort,
      registry: agentSessions,
      onMatch: (r, sonuc) => appLog("ajan.eslesme", { motor: r.engine, sonuc })
    }),
  emit: (event) => {
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send("agents:status", event);
  },
  notify: (kind, reg, error) => showAgentNotification(reg.paneId, reg.name, kind, error),
  // Tur 9: hata zinciri — ayar, lider görevinin satırı, kapı, 429, lidere bilgi.
  retryPrefs: () => {
    const cfg = loadConfig();
    return { auto: cfg.agentAutoRetry !== false, max: cfg.agentRetryMax };
  },
  retryText: (reg) => teamLead.retryText(reg.paneId),
  gate: (reg) => engineGate.check(reg.paneId, reg.engine, gateAgents(), { lead: isLeadRole(reg.role) }),
  onRateLimit: (reg) => {
    const waitMs = engineGate.noteRateLimit(reg.engine);
    appLog("ajan.istekSiniri", { motor: reg.engine, beklemeSn: Math.round(waitMs / 1000) });
  },
  onFinalError: (reg, status) => teamLead.onAgentError(reg.workspaceId, reg.paneId, status),
  // Task 1 (rol enjeksiyonu): motor hazır olduğunda rol metnini motora gönder.
  // axet-code/axetAgent: CLI bayrakları zaten rol/sistem istemi içeriyor, geç.
  // Lider (lead rol): ilk mesajda leadHint de eklenir; teamHinted işaretle (tekrar gitmesin).
  onEngineReady: (reg) => {
    if (reg.engine === "axet-code" && reg.roleKind === "axetAgent") return;
    const role = reg.role?.trim() ?? "";
    if (!role) return;
    const cfg = loadConfig();
    const hint = isLeadRole(role) ? leadHint(cfg.leadMaxAgents, cfg.leadTeam !== false) : "";
    const msg = hint ? `${role}${hint}` : role;
    const result = agentMonitor.sendPrompt(reg.paneId, msg);
    if (result === "ok" && hint) teamHinted.add(reg.paneId);
  },
  write: (ptyId, data) => writeTerminal(ptyId, data),
  backlog: (ptyId) => getTerminalTail(ptyId, 4_000),
  log: (tag, fields) => appLog(tag, fields),
  // Tur 8: açılış penceresinin otomatik seçimi (Ayarlar → Ajanlar ve terminal); kapalıyken null.
  axetAutoSetup: () => axetAutoSetupPrefs(loadConfig()),
  onAutoSetup: (reg, outcome) => {
    const event: AgentAutoSetupEvent = outcome.ok
      ? { paneId: reg.paneId, ok: true, tool: outcome.tool, model: outcome.model }
      : { paneId: reg.paneId, ok: false, dialog: outcome.dialog };
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send("agents:autoSetup", event);
  }
});
let agentMonitorTimer: NodeJS.Timeout | null = null;

function stopAgentMonitor(): void {
  if (agentMonitorTimer) clearInterval(agentMonitorTimer);
  agentMonitorTimer = null;
  agentMonitor.dispose();
}

/** H6: Lider zamanlayıcısını ve köprü sunucusunu temiz kapatır; bitmemiş görevleri kaydeder. */
function stopTeamLead(): void {
  if (teamLeadTimer) clearInterval(teamLeadTimer);
  teamLeadTimer = null;
  if (teamServer) {
    try { teamServer.close(); } catch { /* ignore */ }
    teamServer = null;
  }
  teamLead.dispose();
}


// Akış'taki mesaj kutusu (spec 2026-10-18 ajanlar-yeniden §2): alan YALNIZ
// config'teki kayıttan, ajan izleyiciden; istem Görev Panosu'nun yolundan.
const agentSender = createAgentSender({
  workspace: (id) => loadConfig().terminalWorkspaces.some((w) => w.id === id),
  sendPrompt: (paneId, text, onSettled) => agentMonitor.sendPrompt(paneId, text, onSettled),
  log: (tag, fields) => appLog(tag, fields),
  // H8: IPC yoluyla gelen gönderimler (Akış, ntt-team ask) kapıdan geçiyor.
  // onEngineReady gibi doğrudan agentMonitor.sendPrompt çağrıları etkilenmiyor.
  gate: (paneId) => {
    const presence = agentMonitor.agents().find((a) => a.reg.paneId === paneId);
    if (!presence) return "ok";
    return engineGate.check(paneId, presence.reg.engine, gateAgents(), { lead: isLeadRole(presence.reg.role) });
  }
});

// Akış geçmişi (Tur 4): userData/flow-history/<alan>.json, son 500 olay, gizli süzgeçli.
const flowHistoryDir = () => path.join(app.getPath("userData"), "flow-history");

// Ekip köprüsü (Tur 4, teamBridge.ts): ajan `ntt-team list|ask|feed` ile
// ekibini görür ve ekip arkadaşına sorar. Yalnız 127.0.0.1, rastgele port,
// bölme başına HMAC jeton (bellekte). Hedefe yazım Akış'ın kapılarından.
const teamPaneName = (pane: { title?: string; agent?: { engine: string } }) => pane.title?.trim() || pane.agent?.engine || "ajan";

// Lider ekip yönetimi (Tur 7, teamLead.ts): bölme açma/kapama ve onay kartı
// renderer'da; istek-cevap eşlemesi kimlikle, cevap gelmezse zaman aşımı.
const rendererCalls = new Map<string, (value: unknown) => void>();
function askRenderer<T>(channel: string, payload: Record<string, unknown>, timeoutMs: number, fallback: T): Promise<T> {
  if (!mainWindow || mainWindow.isDestroyed()) return Promise.resolve(fallback);
  const id = randomUUID();
  return new Promise<T>((resolve) => {
    const timer = setTimeout(() => {
      rendererCalls.delete(id);
      resolve(fallback);
    }, timeoutMs);
    rendererCalls.set(id, (value) => {
      clearTimeout(timer);
      rendererCalls.delete(id);
      resolve(value as T);
    });
    mainWindow?.webContents.send(channel, { ...payload, requestId: id });
  });
}
const sendRelay = (event: object) => {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send("team:relay", { ...event, at: Date.now() });
};
/** Tur 13: bölmenin canlı kayıtlı motoru (kabukta açılan ajan için). */
const liveEngineOf = (paneId: string) => agentMonitor.agents().find((a) => a.reg.paneId === paneId)?.reg.engine ?? null;
const teamLead = createTeamLead({
  // Tur 13: kabukta açılan (canlı kayıtlı) motor da üye; rolü bölmenin kaydından.
  members: (workspaceId) =>
    teamAgentPanes(loadConfig().terminalWorkspaces.find((w) => w.id === workspaceId), liveEngineOf).map((m) => ({
      paneId: m.paneId,
      name: m.title?.trim() || m.engine,
      role: m.role,
      engine: m.engine,
      ...(m.spawnedBy ? { spawnedBy: m.spawnedBy } : {})
    })),
  paneCount: (workspaceId) => loadConfig().terminalWorkspaces.find((w) => w.id === workspaceId)?.panes.length ?? 0,
  settings: () => {
    const cfg = loadConfig();
    return {
      enabled: cfg.leadTeam !== false,
      approval: cfg.leadApproval === true,
      max: cfg.leadMaxAgents,
      lang: cfg.language === "en" ? "en" : "tr",
      stallMs: cfg.leadStallMinutes * 60_000
    };
  },
  gate: (paneId, engine, lead) => engineGate.check(paneId, engine, gateAgents(), { lead }),
  status: (paneId) => agentMonitor.agents().find((a) => a.reg.paneId === paneId)?.status ?? null,
  send: (workspaceId, paneId, text) => agentSender.send(workspaceId, paneId, text),
  output: (paneId) => {
    const ptyId = agentMonitor.agents().find((a) => a.reg.paneId === paneId)?.reg.ptyId;
    return ptyId ? getTerminalTail(ptyId, 20_000) : "";
  },
  openPane: async (req: LeadSpawnRequest) => {
    const value = await askRenderer<unknown>("team:spawn", { ...req }, 15_000, null);
    const r = (value ?? {}) as { ok?: unknown; engine?: unknown; reason?: unknown };
    if (r.ok === true && isAgentEngineId(r.engine)) return { ok: true as const, engine: r.engine };
    return { ok: false as const, reason: typeof r.reason === "string" ? r.reason.slice(0, 40) : value === null ? "noWindow" : "invalid" };
  },
  closePane: async (workspaceId, paneId, leaderPaneId) => (await askRenderer<unknown>("team:close", { workspaceId, paneId, leaderPaneId }, 15_000, false)) === true,
  approve: async (req: LeadApprovalRequest) => (await askRenderer<unknown>("team:approval", { ...req }, 5 * 60_000, false)) === true,
  relay: sendRelay,
  newPaneId: () => randomUUID(),
  newTaskId: () => newLeadTaskId(Math.random),
  now: () => Date.now(),
  sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  log: (tag, fields) => appLog(tag, fields),
  // Tur 13: görevler userData/lead-tasks/<ekip>.json'da (atomik, gizli süzgeçli).
  store: createLeadTaskStore(() => path.join(app.getPath("userData"), "lead-tasks"))
});
let teamLeadTimer: ReturnType<typeof setInterval> | null = null;
const teamBridge = createTeamBridge({
  caller: (ptyId) => {
    const found = agentMonitor.agents().find((a) => a.reg.ptyId === ptyId);
    if (!found?.reg.workspaceId) return null;
    const pane = loadConfig().terminalWorkspaces.find((w) => w.id === found.reg.workspaceId)?.panes.find((p) => p.id === found.reg.paneId);
    return { workspaceId: found.reg.workspaceId, paneId: found.reg.paneId, name: pane ? teamPaneName(pane) : found.reg.name };
  },
  members: (workspaceId) => {
    const ws = loadConfig().terminalWorkspaces.find((w) => w.id === workspaceId);
    const live = agentMonitor.agents();
    return teamAgentPanes(ws, liveEngineOf)
      .map((p) => {
        const status = live.find((a) => a.reg.paneId === p.paneId)?.status ?? null;
        return {
          paneId: p.paneId,
          name: p.title?.trim() || p.engine,
          role: p.role,
          engine: p.engine,
          state: status ? (status.detail === AXET_SETUP_DETAIL ? "setup" : status.state) : "closed",
          exact: status?.source === "exact"
        };
      });
  },
  send: (workspaceId, paneId, text) => agentSender.send(workspaceId, paneId, text),
  status: (paneId) => agentMonitor.agents().find((a) => a.reg.paneId === paneId)?.status ?? null,
  feed: (workspaceId) => loadFlowHistory(flowHistoryDir(), workspaceId),
  relay: (event) => {
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send("team:relay", { ...event, at: Date.now() });
  },
  now: () => Date.now(),
  sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  log: (tag, fields) => appLog(tag, fields),
  lead: (caller, args) => teamLead.handle(caller, args)
});
// SAP yazma onayının sahibi olabilecek Ajanlar bölmeleri (bkz. sapWrite/approvalEvents.ts
// resolveOwnership): bölmenin kabuk süreci, klasörü, şu an çalışıyor mu.
setApprovalCandidateProvider(() =>
  agentMonitor.agents().flatMap((a) => {
    if (!a.reg.workspaceId) return [];
    const pid = getTerminalPid(a.reg.ptyId);
    return [
      {
        ref: { tur: "bolme" as const, id: a.reg.paneId, workspaceId: a.reg.workspaceId, name: a.reg.name },
        pids: pid ? [pid] : [],
        dir: a.reg.cwd,
        active: a.status?.state === "running"
      }
    ];
  })
);
// Bölmenin SAP yazma onayı (sapWrite/paneApprovals.ts): onaylanınca ve ajan
// onayı aynı çağrıda kullanmadıysa bölmeye TEK kez devam satırı, Akış mesaj
// kutusunun kapılarından (meşgul/yazıyor/soru soruyorsa kuyrukta bekler).
createPaneApprovalRouter({
  send: (workspaceId, paneId, text) => agentSender.send(workspaceId, paneId, text),
  relay: sendRelay,
  text: (n, params) => mt(`sapPane.${n}`, params),
  continueText: () => mt("chat.sapApprovalContinue"),
  schedule: (fn, ms) => {
    const t = setTimeout(fn, ms);
    return () => clearTimeout(t);
  },
  now: () => Date.now(),
  log: (tag, fields) => appLog(tag, fields)
});
let teamServer: { port: number; close: () => void } | null = null;
let teamScriptDir: string | null = null;
/** Tur 10: köprü açılışı; açılışta geri yüklenen bölmeler NTT_TEAM_* olmadan açılmasın diye bekleniyor. */
let teamBridgeStart: Promise<void> | null = null;
/** Akış'tan ilk mesajda ekip aracı ipucu verilen bölmeler (bölme yeniden kaydolunca sıfırlanır). */
const teamHinted = new Set<string>();

function teamBridgeEnv(ptyId: string): { env?: Record<string, string>; pathPrepend?: string } {
  if (!teamServer) return {};
  return {
    env: { NTT_TEAM_URL: `http://127.0.0.1:${teamServer.port}`, NTT_TEAM_PTY: ptyId, NTT_TEAM_TOKEN: teamBridge.tokenFor(ptyId) },
    ...(teamScriptDir ? { pathPrepend: teamScriptDir } : {})
  };
}

async function startTeamBridge(): Promise<void> {
  try {
    const dir = path.join(app.getPath("userData"), "team-bridge");
    mkdirSync(dir, { recursive: true });
    writeFileSync(path.join(dir, "ntt-team.cmd"), TEAM_CMD, "utf-8");
    // PowerShell 5 BOM'suz UTF-8'i ANSI sanıyor: BOM'la yazılıyor.
    writeFileSync(path.join(dir, "ntt-team.ps1"), `${String.fromCharCode(0xfeff)}${TEAM_PS1}`, "utf-8");
    // Tur 10: Git Bash (Claude Code'un Bash aracı) için uzantısız sh betiği (LF, BOM'suz).
    writeFileSync(path.join(dir, "ntt-team"), TEAM_SH, "utf-8");
    teamScriptDir = dir;
  } catch {
    teamScriptDir = null;
  }
  teamServer = await startTeamBridgeServer(teamBridge);
  if (teamServer && !teamLeadTimer) teamLeadTimer = setInterval(() => teamLead.tick(), 1_000);
  appLog("ekip.kopru", { sonuc: teamServer ? "acik" : "acilamadi" });
}


// Ana pencerenin yüklediği sayfa — createWindow'daki loadURL/loadFile ile
// AYNI karar. Navigasyon kilidi ve IPC bekçisi "uygulamanın kendi sayfası"nı
// buna göre tanıyor (bkz. windowGuard.ts).
const appOrigin: AppOrigin = {
  distDir: path.join(__dirname, "../../dist"),
  devOrigin: isDev && process.env.ELECTRON_RENDERER_URL ? process.env.ELECTRON_RENDERER_URL : null
};

app.on("second-instance", () => {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.focus();
});

function resolveIconPath(): string {
  return app.isPackaged
    ? path.join(process.resourcesPath, "icon.png")
    : path.join(app.getAppPath(), "build", "icon.png");
}

// Açılış penceresinin boyu. Sabit 1280x820 idi; kullanıcı isteğiyle
// (2026-09-07: *"standart boyutu açıldığında yana doğru geniş falan olsun"*)
// genişledi. Sabit bir büyük sayı yazmak yerine EKRANA göre hesaplanıyor:
// 1600x900 bir dizüstünde 1600 piksellik bir pencere ekranın dışına taşardı,
// yani "geniş" olmak yerine kırpılmış olurdu.
//
// Ölçü çalışma alanına göre (`workAreaSize`), ekranın tamamına göre değil —
// görev çubuğu ve dock o alanın dışında kalıyor.
function preferredWindowSize(): { width: number; height: number } {
  const { width: aw, height: ah } = screen.getPrimaryDisplay().workAreaSize;
  // Üst sınırlar 4K ekranda pencerenin absürt boyuta ulaşmasını engelliyor;
  // alt sınırlar `minWidth`/`minHeight` ile aynı, yani küçük bir ekranda
  // pencere kendi asgarisinin altına inemiyor.
  //
  // Genişlik payı %90 değil %80 (kullanıcı isteği, 2026-09-07: *"%90 çok"*).
  // %90'da pencere ekranın iki yanında yalnızca birer parmak boşluk
  // bırakıyordu — tam ekran olmadığı hâlde tam ekran gibi duruyor, yani
  // arkasındaki pencerelere geçmek için "küçült"ten başka yol kalmıyordu.
  const width = Math.max(980, Math.min(1760, Math.round(aw * 0.8)));
  // Yükseklik payı %88 -> %80, üst sınır 1000 -> 900 (kullanıcı isteği,
  // 2026-09-07: *"yüksekliği biraz daha düşük olsun, genişlik iyi"*). Artık
  // iki eksen de aynı payı kullanıyor, yani pencerenin en-boy oranı ekranın
  // oranını takip ediyor.
  const height = Math.max(640, Math.min(900, Math.round(ah * 0.8)));
  return { width, height };
}

function createWindow(): void {
  const { width, height } = preferredWindowSize();
  // Görünüm seçimi sayfaya adres sorgusuyla gidiyor (`?palette=…&theme=…`):
  // `src/main.tsx` React çizilmeden ÖNCE `<html>`'e yazıyor. IPC ile sormak
  // bir tur beklemek demekti; o arada sayfa varsayılan (Amber koyu) renkle
  // boyanır, açık temada bir kare koyu görünürdü.
  const cfg = loadConfig();
  const win = new BrowserWindow({
    width,
    height,
    minWidth: 980,
    minHeight: 640,
    // Pencerenin İLK BOYAMA rengi — React yüklenene kadar görünen zemin.
    // Kullanıcının seçtiği görünümün `--surface-app-rgb` değeri; farklı olursa
    // açılışta bir kare boyunca yanlış renkte bir çerçeve görünüyor. Sayfa da
    // nitelikler yazılana kadar kendini boyamıyor (bkz. src/index.css
    // `html:not([data-palette])`), yani ilk karede görünen bu renk.
    backgroundColor: THEME_SURFACES[cfg.palette][cfg.theme].app,
    frame: false,
    // Windows 11 "başlık çubuklarında ve pencere kenarlarında vurgu rengini
    // göster" açıkken çerçevesiz pencerenin 1px kenarını sistem vurgu
    // rengiyle boyuyor (ölçüldü 2026-10-01: DWM ColorPrevalence=1, vurgu
    // rgb(143,108,80), turuncu bir çizgi). `false` yalnız bu pencerede kapatıyor.
    accentColor: false,
    show: false,
    icon: resolveIconPath(),
    webPreferences: {
      preload: path.join(__dirname, "../preload/index.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      // Renderer süreci işletim sistemi sandbox'ında: sayfada bir açık
      // bulunsa bile Node'a ve dosya sistemine doğrudan erişim yok. Preload
      // yalnızca `electron`'un sandbox'ta da olan parçalarını (contextBridge,
      // ipcRenderer, webUtils) kullanıyor; bunun için CommonJS derleniyor
      // (bkz. electron.vite.config.ts).
      sandbox: true,
      // Yerleşik tarayıcı (spec 2026-10-18 tarayici §4.1): <webview> etiketi
      // YALNIZ bu pencerede. Hangi webview'ın takılacağına ve ayarlarına
      // windowGuard karar veriyor (browserGuard.ts); preload'u hiç yok.
      webviewTag: true,
      backgroundThrottling: false,
      // Electron 32.3'ten itibaren document.execCommand("paste") (Ctrl+V'nin
      // ve sağ-tık "Yapıştır"ın dayandığı senkron pano okuma yolu) varsayılan
      // olarak DEVRE DIŞI (Chromium'un kendi güvenlik varsayılanıyla
      // hizalama) — Menu'deki role:"paste" accelerator'ı doğru kurulu olsa
      // bile bu olmadan hiçbir input'a (kullanıcı adı/şifre dahil) yapıştırma
      // çalışmaz. `deprecated-sync-clipboard-read` izniyle birlikte bu satır
      // eski davranışı geri getiriyor (bkz. session.setPermissionCheckHandler
      // aşağıda — son kullanıcı etkileşimi varsa otomatik izin veriliyor,
      // ama emin olmak için handler'ı da açıkça true döndürüyoruz).
      enableDeprecatedPaste: true
    }
  });

  // İzin listesi KAPALI UÇLU: burada adı geçmeyen her izin reddediliyor.
  // Yeni bir tarayıcı API'si (mikrofon, kamera, konum…) eklenirken bu listeye
  // de eklenmezse, çağrı renderer'da "Permission denied" ile düşer ve hata
  // Windows'un gizlilik ayarlarını işaret ediyormuş gibi okunur — mikrofonda
  // birebir bu yaşandı (2026-09-03): Windows'un üç ayarı da "Allow"du,
  // engelleyen BU satırlardı.
  //
  // - "deprecated-sync-clipboard-read" / "clipboard-read": gömülü terminaldeki
  //   (xterm.js) Ctrl+V için `navigator.clipboard.readText()` — xterm.js
  //   Ctrl+V'yi kendi terminal semantiğinde (readline "quoted-insert") ele
  //   aldığından tarayıcının native paste akışına hiç girmiyor, bu yüzden
  //   `EmbeddedTerminal.tsx` sadece kendi Terminal örneğine özel
  //   `attachCustomKeyEventHandler` ile bu API'yi çağırıyor (bkz. o dosyadaki
  //   not — global bir keydown/paste müdahalesi DEĞİL, sadece bu izin).
  // "media" BİLEREK YOK: composer'daki mikrofon 2026-09-07'de kaldırıldı
  // (düzgün çalışmıyordu ve gömülü whisper.cpp kuruluma 297 MB ekliyordu).
  // Uygulamanın mikrofona ihtiyacı kalmadı; izni listede tutmak, kullanılmayan
  // bir kapıyı açık bırakmak olurdu.
  // - "clipboard-sanitized-write": `navigator.clipboard.writeText()` — sohbetteki
  //   ve kod bloklarındaki kopyala düğmeleri (CopyButton.tsx), SAP element
  //   denetçisindeki "ID kopyala". Chromium bu izni odaklı bir sayfada kullanıcı
  //   etkileşimiyle KENDİLİĞİNDEN verir; ama `setPermissionCheckHandler` o
  //   kararı da eziyor, yani listede olmaması izni doğrudan REDDEDİYORDU.
  //   Sonuç: düğmeye basılıyor, promise sessizce reddediliyor, hiçbir şey
  //   olmuyor (kullanıcı bulgusu 2026-09-05: *"chatteki kopyalama butonu
  //   çalışmıyor"*). Yazma tek yönlü ve panonun okunmasına kapı açmıyor.
  const ALLOWED_PERMISSIONS = new Set([
    "deprecated-sync-clipboard-read",
    "clipboard-read",
    "clipboard-sanitized-write"
  ]);

  win.webContents.session.setPermissionCheckHandler((_webContents, permission) =>
    ALLOWED_PERMISSIONS.has(permission)
  );

  win.webContents.session.setPermissionRequestHandler((_webContents, permission, callback) => {
    callback(ALLOWED_PERMISSIONS.has(permission));
  });

  mainWindow = win;

  // Aktif bağlam yayını (bkz. activeContext.ts). Emitter burada kuruluyor
  // çünkü pencereyi bilen tek yer burası — o modül `electron`'a hiç
  // dokunmuyor.
  setActiveContextEmitter((context) => {
    if (mainWindow?.isDestroyed()) return;
    mainWindow?.webContents.send("context:changed", context);
  });
  startSystemSleepLoop();

  win.once("ready-to-show", () => {
    win.show();
    // Açılıştan biraz sonra sessizce güncelleme kontrolü — pencere
    // gösterilir gösterilmez değil, kullanıcı önce landscape'i görsün
    // diye 3 saniyelik bir gecikme var. Token yoksa/otomatik kontrol
    // kapalıysa `checkForUpdates` sessizce erken çıkar (Ayarlar'da
    // manuel kontrol hâlâ mümkün).
    setTimeout(() => {
      const config = loadConfig();
      if (config.autoCheckUpdates) {
        checkForUpdates(win).catch(() => {});
      }
    }, 3000);
  });

  win.on("maximize", () => win.webContents.send("window:state-changed", true));
  win.on("unmaximize", () => win.webContents.send("window:state-changed", false));

  // Y4: Pencere kapanmadan önce anlık kayıt. `close` olayı erteleniyor;
  // renderer `chatSessions:flushed` ile onaylayınca ya da 2 s geçince
  // pencere kalıcı olarak kapatılıyor.
  {
    let flushDone = false;
    const closeAndDestroy = () => {
      if (flushDone) return;
      flushDone = true;
      win.destroy();
    };
    win.on("close", (event) => {
      if (flushDone) return;
      event.preventDefault();
      win.webContents.send("window:request-flush");
      setTimeout(closeAndDestroy, 2000);
    });
    ipcMain.once("chatSessions:flushed", closeAndDestroy);
  }

  win.on("closed", () => {
    if (mainWindow === win) mainWindow = null;
  });

  if (isDev) {
    // Ayrı `level/message` argümanları Electron 35'ten beri kullanımdan
    // kalktı; mesaj artık olay nesnesinin üzerinde.
    win.webContents.on("console-message", (event) => {
      console.log("[renderer]", event.message);
    });
  }

  if (isDev && process.env.ELECTRON_RENDERER_URL) {
    const devUrl = new URL(process.env.ELECTRON_RENDERER_URL);
    devUrl.searchParams.set("palette", cfg.palette);
    devUrl.searchParams.set("theme", cfg.theme);
    win.loadURL(devUrl.toString());
  } else {
    win.loadFile(path.join(__dirname, "../../dist/index.html"), {
      query: { palette: cfg.palette, theme: cfg.theme }
    });
  }

  if (isDev) {
    win.webContents.on("did-fail-load", (_e, code, desc, url) => {
      console.error("did-fail-load", code, desc, url);
    });
  }
}

// Şifre önceliği: bu sistemde daha önce BAŞARIYLA doğrulanmış bir şifre
// varsa (last.password) o kullanılır — kanıtlanmış/güncel. Yoksa SAP
// Logon'un Memo alanındaki şifreye (memo.password) düşülür (kullanıcının
// SAP Logon'a kendi elle yazdığı, doğrulanmamış bir değer olabilir).
// Hem "axet.code'da Aç" kimlik formu hem de "SAP Logon'da Aç" (client'ı
// login ekranı başlığına önceden yerleştirmek için) aynı mantığı
// paylaşıyor — iki yerde ayrı ayrı yaşamasın diye ortak fonksiyon.
// SAP GUI Scripting köprüsünün PRD listesi — kaynak `config.systemTiers` +
// landscape (bkz. guiScriptPrdSystems.ts). `landscape:get` ile AYNI birleşim:
// manuel eklenen bir sistem de PRD işaretlenebiliyor.
async function loadGuiScriptPrdSystems(): Promise<GuiScriptPrdSystem[]> {
  const config = loadConfig();
  if (!Object.values(config.systemTiers ?? {}).includes("PRD")) return [];
  const landscape = mergeManualSystems(await loadLandscape(config.landscapePathOverride), loadManualSystems(), config.language);
  return collectPrdSystems(landscape, config.systemTiers);
}

// Sistem işaretlemeleri değişince çalışan köprüye bildirilir. İLETİLEMEZSE
// köprü DURDURULUYOR: eski listeyle çalışmaya devam etmek, kullanıcının az
// önce PRD işaretlediği sisteme yazmayı serbest bırakmak olurdu. Kullanıcı
// köprüyü yeniden başlattığında liste başlangıçta ENV ile güncel gider.
async function refreshGuiScriptPrdSystems(reason: string): Promise<void> {
  const bridge = getGuiScriptBridgeEndpoint();
  if (!bridge) return;
  try {
    const systems = await loadGuiScriptPrdSystems();
    const result = await guiScriptSetPrdSystems(bridge, systems);
    if (result.ok) {
      appLog("guiScript:prd:tazelendi", { neden: reason, sayi: systems.length });
      return;
    }
    appLog("guiScript:prd:iletilemedi", { neden: reason, hata: result.error ?? "" });
  } catch (err) {
    appLog("guiScript:prd:okunamadi", { neden: reason, hata: String(err) });
  }
  // Arada köprü yeniden başlatıldıysa yenisi zaten güncel listeyle doğdu;
  // onu durdurmak gereksiz olurdu.
  if (getGuiScriptBridgeEndpoint()?.token === bridge.token) stopGuiScriptBridge();
}

/**
 * Rolün SAP'a yazmayan yeteneklerini axet-code'un global klasörüne kurar.
 *
 * Rol seçildiği anda ve her anahtar değişiminde çağrılıyor; sisteme bağlanmayı
 * beklemiyor, çünkü düz sohbetler (`Documents\aXet Code Sessions`) hiçbir SAP
 * projesine ait değil ve eski kurgu orada TEK bir yetenek bile göremiyordu.
 *
 * Kapatılacak sıcak oturum yok: her sohbet mesajı kendi `axet-code run`
 * sürecinde açılıyor ve axet-code yetenekleri süreç açılışında tarıyor, yani
 * kurulan liste bir sonraki turda görülüyor.
 */
function syncGlobalSkills(config: AppConfig): void {
  if (!config.skillProfile) return;
  try {
    const result = installGlobalSkills(config.skillProfile, config.globalSkillOverrides);
    appLog("skills:global", {
      profile: result.profile,
      kurulan: result.installed.length,
      silinen: result.removed.length,
      atlanan: result.skipped.length
    });
  } catch (error) {
    // Global kurulum başarısızsa proje kurulumu eski davranışa düşüyor
    // (bkz. `isGlobalInstallHealthy`), kullanıcı yeteneksiz kalmıyor.
    appLog("skills:global:hata", { mesaj: String(error) });
    return;
  }
  // Her tur yeni bir axet-code süreci: yetenek listesi bir sonraki turda zaten
  // taze — ISITILMIŞ süreçler hariç: onlar listeyi açılışta okudu, bırakılıyor.
  dropAllPrewarmed();
}


function registerIpc(): void {
  // Alan tabanlı modüller: her modül kendi kanallarını ipcMain'e kayıt eder.
  // ipcSenderGuard bu fonksiyon çağrılmadan ÖNCE kurulmuştur (app.whenReady içinde),
  // dolayısıyla burada kayıt edilen HER kanal otomatik olarak korunur.

  registerLandscapeIpc(ipcMain, {
    onGuiScriptRefresh: refreshGuiScriptPrdSystems
  });

  registerSkillsIpc(ipcMain, {
    syncGlobalSkills,
    dropAllPrewarmed
  });

  registerConnectionIpc(ipcMain, {
    disconnectSystem,
    dropAllPrewarmed
  });

  registerConfigIpc(ipcMain, {
    mainWindowFn: () => mainWindow,
    syncGlobalSkills,
    onGuiScriptRefresh: refreshGuiScriptPrdSystems
  });

  registerWindowIpc(ipcMain, {
    mainWindowFn: () => mainWindow
  });

  // agentsIpc önce: terminalIpc'in getClaudeLauncherName lazy bağımlılığı için
  // engineCache modül-düzeyi değişkenini başlatır.
  registerAgentsIpc(ipcMain, {
    mainWindowFn: () => mainWindow,
    agentMonitor,
    agentSender,
    teamHinted,
    teamServer,
    teamLead,
    rendererCalls
  });

  registerTerminalIpc(ipcMain, {
    mainWindowFn: () => mainWindow,
    agentMonitor,
    isTeamServerReady: () => teamServer !== null,
    teamBridgeStart,
    teamBridgeEnv,
    getClaudeLauncherName: getClaudeLauncherNameFromCache
  });

  // agentMonitor zamanlayıcısı registerIpc'e özgü değil — modül düzeyindeki
  // stopAgentMonitor ile durdurulabilmesi için index.ts'te kalıyor.
  if (!agentMonitorTimer) {
    agentMonitorTimer = setInterval(() => agentMonitor.tick(), 1_000);
  }

  registerFsIpc(ipcMain);

  registerUpdatesIpc(ipcMain, {
    mainWindowFn: () => mainWindow
  });

  // SAP DEV yazma onayı: mod seçimi ve bekleyen isteklerin cevabı.
  registerSapWriteIpc(ipcMain, () => mainWindow);
  registerSupportIpc(ipcMain);
  // Uygulamalar ekranı: sohbetle aynı başsız köprü, taslakta SAP erişimi kapalı.
  registerAppsIpc(ipcMain, () => mainWindow, { send: sendChatMessage, loadConfig, isPathAllowed });
  registerAppTemplatesIpc();
  registerWriteHistoryIpc(ipcMain);
  // Salt okunur SAP araçları: transport listesi ve kaynak karşılaştırması.
  registerSapReadIpc(ipcMain);

  registerChatIpc(ipcMain, {
    mainWindowFn: () => mainWindow,
    showChatNotification
  });

  registerConnectorsIpc(ipcMain);

  registerGuiScriptIpc(ipcMain, {
    mainWindowFn: () => mainWindow,
    loadGuiScriptPrdSystems,
    refreshGuiScriptPrdSystems
  });
}

app.whenReady().then(() => {
  // npm genel klasörü PATH'te değilse kabuklar ve motor sondajı npm araçlarını görmüyor (toolPath.ts).
  ensureToolDirsOnPath();
  teamBridgeStart = startTeamBridge();
  // Günlüğün İLK satırı: dosya var olsun (kullanıcı "yok" diye aramasın) ve
  // her arıza satırı hangi sürümde olduğunu yanında taşısın.
  appLog("acilis", { surum: app.getVersion(), platform: process.platform, elektron: process.versions.electron });
  console.log("[gunluk] dosya:", appLogPath());
  // Kayıtlardan ÖNCE: bekçi ipcMain.handle/on'u sarıyor, sonradan kaydedilen
  // her kanal alt çerçevelere ve uygulamanın kendi sayfası dışındaki her
  // sayfaya kapalı doğuyor (bkz. ipcSenderGuard.ts).
  installIpcSenderGuard(ipcMain, (event) =>
    isMainWindowSenderUntrusted(event, { isAppUrl: (url) => isAppUrl(url, appOrigin) })
  );
  // İlk pencereden ÖNCE: korumalar `web-contents-created` ile kuruluyor,
  // ana pencere de dahil her webContents korumalı doğuyor.
  installWindowGuards({
    app,
    shell,
    defaultSession: () => session.defaultSession,
    origin: appOrigin,
    log: (tag, fields) => appLog(tag, fields)
  });
  persistUpdateSeen({
    load: () => loadConfig().axetCodeLatestSeen,
    save: (latest) => {
      saveConfig({ axetCodeLatestSeen: latest });
    }
  });
  registerIpc();
  createWindow();

  // Rol daha önce seçilmişse global yetenekler açılışta tazeleniyor: uygulama
  // güncellendiğinde (yeni toolkit sürümü) ya da klasör elle silindiğinde
  // kullanıcının hiçbir şey yapmasına gerek kalmasın. Sağlamsa dokunulmuyor —
  // her açılışta 41 klasör kopyalamanın anlamı yok.
  const startupConfig = loadConfig();
  if (startupConfig.skillProfile && !isGlobalInstallHealthy(startupConfig.skillProfile)) {
    syncGlobalSkills(startupConfig);
  }

  app.on("activate", () => {
    if (!BrowserWindow.getAllWindows().length) createWindow();
  });
});

app.on("window-all-closed", () => {
  stopTeamLead();
  stopAgentMonitor();
  disposeAllTerminals();
  stopAllWatches();
  stopAllRfcBridges();
  stopAllReadonlyServers();
  stopApprovalServer().catch(() => {});
  stopGuiScriptBridge();
  cancelAllChatMessages();
  cancelAllSapGuiAgentSteps();
  cancelAllConnectorTests();
  closeSessionDbs();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  if (systemSleepTimer) clearInterval(systemSleepTimer);
  stopTeamLead();
  stopAgentMonitor();
  disposeAllTerminals();
  stopAllWatches();
  stopAllRfcBridges();
  stopAllReadonlyServers();
  stopApprovalServer().catch(() => {});
  stopGuiScriptBridge();
  cancelAllChatMessages();
  // Kapanırken açılacak bir ısıtma axet-code.exe'yi kilitli bırakırdı.
  stopPrewarming();
  cancelAllSapGuiAgentSteps();
  cancelAllConnectorTests();
  closeSessionDbs();
});
