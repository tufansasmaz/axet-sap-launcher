// IPC kanal sözleşmesi — TAŞIMA SONRASI (alan modülleri).
// Kanallar artık app-electron/main/ipc/*.ts dosyalarında kayıtlı.
// Güvenlik kapıları (agents:send, fromMain) davranışsal test ediliyor.
//
// Bu testin amacı: kanal adları ya da gönderen-kapısı değişmeksizin
// registerIpc yeniden düzenlenebilsin diye bir kılavuz çubuk.

import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import type { IpcMain } from "electron";

// --- Güvenlik kapısı testleri için agentsIpc bağımlılıkları ---
// Vitest vi.mock() çağrılarını dosyanın en üstüne taşır (hoisting).
vi.mock("electron", () => ({
  app: { getPath: () => "" },
  shell: { openPath: () => Promise.resolve(""), showItemInFolder: () => {} },
}));
vi.mock("../app-electron/main/agentEngineProbe", () => ({
  createAxetAgentsCache: () => () => [],
  detectEngines: () => Promise.resolve([]),
  engineDetails: () => null,
  runAxetCode: () => null,
  whereOnPath: () => "",
}));
vi.mock("../app-electron/main/claudeInstall", () => ({ detectClaudeLauncher: () => null }));
vi.mock("../app-electron/main/toolPath", () => ({ ensureToolDirsOnPath: () => {} }));
vi.mock("../app-electron/main/axetCodeVersion", () => ({
  axetBinaryMessage: () => "",
  axetBinaryStatus: () => ({ ok: false }),
}));
vi.mock("../app-electron/shared/agentEngines", () => ({ launcherName: () => "" }));
vi.mock("../app-electron/main/store", () => ({
  loadConfig: () => ({ terminalWorkspaces: [], flowHistoryDays: 30 }),
}));
vi.mock("../app-electron/main/appLog", () => ({ appLog: () => {} }));
vi.mock("../app-electron/main/i18n", () => ({ mt: (k: string) => k }));
vi.mock("../app-electron/main/agentMonitor", () => ({
  readAgentPatch: () => null,
  readAgentRegistration: () => null,
}));
vi.mock("../app-electron/shared/leadCommands", () => ({
  isLeadRole: () => false,
  agentHintFor: () => null,
}));
vi.mock("../app-electron/main/teamBridge", () => ({ TEAM_HINT: "" }));
vi.mock("../app-electron/main/flowHistoryStore", () => ({
  clearFlowHistory: () => {},
  loadFlowHistory: () => [],
  readFlowRange: () => ({ events: [], total: 0, oldest: null, full: false }),
  saveFlowHistory: () => {},
}));
vi.mock("../app-electron/main/fsExplorer", () => ({ grantUserRoot: (p: string) => p }));
vi.mock("../app-electron/main/launcher", () => ({ computeProjectDir: () => "" }));

import { registerAgentsIpc } from "../app-electron/main/ipc/agentsIpc";
import type { AgentsIpcDeps } from "../app-electron/main/ipc/agentsIpc";
import type { AgentMonitor } from "../app-electron/main/agentMonitor";
import type { AgentSender } from "../app-electron/main/agentSend";
import type { TeamLead } from "../app-electron/main/teamLead";
import type { BrowserWindow } from "electron";

const ROOT = path.join(__dirname, "..");
const IPC_DIR = path.join(ROOT, "app-electron", "main", "ipc");

/** Tüm 12 alan modülü kaynağını tek string olarak döner. */
function readAllIpcModules(): string {
  return readdirSync(IPC_DIR)
    .filter((f) => f.endsWith(".ts") && !f.endsWith(".d.ts"))
    .map((f) => readFileSync(path.join(IPC_DIR, f), "utf8").replace(/\r\n/g, "\n"))
    .join("\n");
}

const allModules = readAllIpcModules();

// Taşıma öncesi index.ts'te satır içi kayıtlı olan tüm 130 kanal.
// Bu liste değişirse kanal eklendi ya da silindi demektir — bilinçli onay gerekir.
const CHANNELS = [
  // Landscape / Manuel sistemler / Bağlayıcı
  "landscape:get",
  "manualSystems:add",
  "manualSystems:remove",
  "manualSystems:update",
  "manualSystems:exportToFile",
  "manualSystems:importFromFile",
  "systemTiers:set",
  "connectivity:check",
  "credentials:getDefaults",
  "connectors:inventory",
  "systemComments:set",
  "systemComment:getDefault",
  // Yetenekler / Katalog / Doktor / Reçete
  "skills:plan",
  "skills:global:list",
  "skills:global:set",
  "skills:status",
  "skills:reinstall",
  "catalogSkills:list",
  "catalogSkills:install",
  "catalogSkills:remove",
  "doctor:run",
  "doctor:install",
  "projectBrief:get",
  "projectBrief:save",
  "sapContext:get",
  // Bağlantı / Bağlam / ADT
  "system:connect",
  "certs:approve",
  "context:get",
  "context:focusSap",
  "context:clearSap",
  "context:setGui",
  "adt:capabilities",
  // Ayarlar
  "config:get",
  "config:save",
  "config:validateOverridePaths",
  // Pencere / Diyalog
  "dialog:pickFolder",
  "window:minimize",
  "window:toggleMaximize",
  "window:close",
  "window:isMaximized",
  // Terminal
  "terminal:create",
  "terminal:disposeAll",
  "terminal:write",
  "terminal:resize",
  "terminal:dispose",
  "terminal:getBuffer",
  // Ajan Alanı
  "agents:engines",
  "agents:axetAgents",
  "agents:which",
  "agents:register",
  "agents:update",
  "agents:unregister",
  "agents:answer",
  "agents:retry",
  "agents:retryCancel",
  "agents:answerText",
  "agents:snapshot",
  "agents:send",
  "team:reply",
  "flow:load",
  "flow:save",
  "flow:range",
  "flow:clear",
  "agents:filesRoot",
  "changes:openRoot",
  "project:resolveDir",
  // Dosya sistemi / Gezgin
  "fs:allowedRoots",
  "dialog:pickExplorerRoot",
  "axet:adoptWorkDir",
  "fs:listDir",
  "fs:searchFiles",
  "fs:readTextFile",
  "fs:writeTextFile",
  "fs:watchDir",
  "fs:unwatchDir",
  "fs:readDocx",
  "fs:readImageDataUrl",
  "fs:openInExplorer",
  "fs:openExternal",
  "shell:openUrl",
  "clipboard:writeText",
  "fs:importFiles",
  "dialog:pickFiles",
  "app:getVersion",
  // Güncellemeler
  "updates:check",
  "updates:download",
  "updates:install",
  "updates:getLastStatus",
  // Veri & Gizlilik
  "data:summary",
  "data:reveal",
  "data:clear",
  // Modeller & Sohbet
  "axetModels:list",
  "axetModels:getCurrent",
  "axetChat:defaultAgent",
  "axetModels:setCurrent",
  "axetChat:send",
  "axetChat:prewarm",
  "axetChat:cancel",
  "axetChat:recoverAnswer",
  "axetChat:answerQuestion",
  "axetChat:releaseApprovalWait",
  "axetChat:closeSession",
  "axetChat:resetHistory",
  "axetChat:updateAvailable",
  "chatAttachments:save",
  "chatAttachments:preview",
  "chatAttachments:open",
  "chatSessions:load",
  "chatSessions:save",
  "axet:sessionStats",
  "chat:export",
  // Bağlayıcılar & Raporlar
  "connectors:test",
  "connectors:setEnabled",
  "connectors:cancelTest",
  "connectors:getMcpUrl",
  "reports:saveMarkdown",
  // SAP GUI Scripting
  "sapGuiScript:start",
  "sapGuiScript:stop",
  "sapGuiScript:status",
  "sapGuiScript:preflight",
  "sapGuiScript:getScreen",
  "sapGuiScript:screenshot",
  "sapGuiScript:listConnections",
  "sapGuiScript:listSessions",
  "sapGuiScript:getNode",
  "sapGuiScript:performAction",
  "sapGuiScript:saveScript",
  "sapGuiScript:openScript",
  "sapGuiScript:agentStep",
  "sapGuiScript:cancelAgentStep",
];

// --- FakeIpc: handle + on kayıt, invoke çağrı ---
class FakeIpc {
  private _h = new Map<string, (ev: unknown, ...a: unknown[]) => unknown>();
  handle(ch: string, fn: (ev: unknown, ...a: unknown[]) => unknown) {
    this._h.set(ch, fn);
  }
  on(ch: string, fn: (ev: unknown, ...a: unknown[]) => unknown) {
    this._h.set(ch, fn);
  }
  invoke(ch: string, ev: unknown, ...a: unknown[]) {
    const fn = this._h.get(ch);
    if (!fn) throw new Error(`no handler: ${ch}`);
    return fn(ev, ...a);
  }
}

function makeAgentsDeps(mainWin: BrowserWindow | null): AgentsIpcDeps {
  return {
    mainWindowFn: () => mainWin,
    agentMonitor: {} as AgentMonitor,
    agentSender: { send: () => Promise.resolve({ ok: false, reason: "unreachable" }) } as unknown as AgentSender,
    teamHinted: new Set<string>(),
    teamServer: null,
    teamLead: { forgetSpawn: () => {} } as unknown as TeamLead,
    rendererCalls: new Map(),
  };
}

describe("IPC kanal sözleşmesi — alan modülleri (taşıma sonrası)", () => {
  it("tüm kanallar alan modüllerinde kayıtlı", () => {
    for (const ch of CHANNELS) {
      expect(allModules, `kanal: ${ch}`).toContain(`"${ch}"`);
    }
  });

  it("toplam kanal sayısı beklenen kadar", () => {
    expect(CHANNELS.length).toBe(130);
  });

  it("agents:send: yabancı sender reddedilir; gönderen kapısı yerinde", async () => {
    const mainWC = { id: 1 };
    const foreignWC = { id: 2 };
    const mainWin = { webContents: mainWC, isDestroyed: () => false } as unknown as BrowserWindow;

    const fakeIpc = new FakeIpc();
    registerAgentsIpc(fakeIpc as unknown as Pick<IpcMain, "handle">, makeAgentsDeps(mainWin));

    const result = await fakeIpc.invoke("agents:send", { sender: foreignWC }, "ws1", "pane1", "merhaba");
    expect(result).toEqual({ ok: false, reason: "invalid" });
  });

  it("fromMain kapısı: flow:load yabancı sender için boş liste döner", async () => {
    const mainWC = { id: 1 };
    const foreignWC = { id: 2 };
    const mainWin = { webContents: mainWC, isDestroyed: () => false } as unknown as BrowserWindow;

    const fakeIpc = new FakeIpc();
    registerAgentsIpc(fakeIpc as unknown as Pick<IpcMain, "handle">, makeAgentsDeps(mainWin));

    const result = await fakeIpc.invoke("flow:load", { sender: foreignWC }, "ws1");
    expect(result).toEqual([]);
  });

  it("fromMain kapısı: agents:filesRoot yabancı sender için null döner", async () => {
    const mainWC = { id: 1 };
    const foreignWC = { id: 2 };
    const mainWin = { webContents: mainWC, isDestroyed: () => false } as unknown as BrowserWindow;

    const fakeIpc = new FakeIpc();
    registerAgentsIpc(fakeIpc as unknown as Pick<IpcMain, "handle">, makeAgentsDeps(mainWin));

    const result = await fakeIpc.invoke("agents:filesRoot", { sender: foreignWC }, "ws1");
    expect(result).toBeNull();
  });
});
