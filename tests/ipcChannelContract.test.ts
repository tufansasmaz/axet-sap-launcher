// IPC kanal sözleşmesi — registerIpc'teki tüm kanalların tam listesi.
// BEFORE migration: kaynak metin üzerinden doğrulama (index.ts).
// AFTER migration : modül içe aktarımı + FakeIpc ile davranışsal doğrulama.
//
// Bu testin amacı: kanal adları ya da gönderen-kapısı değişmeksizin
// registerIpc yeniden düzenlenebilsin diye bir kılavuz çubuk.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ROOT = path.join(__dirname, "..");
const read = (...parts: string[]) => readFileSync(path.join(ROOT, ...parts), "utf8").replace(/\r\n/g, "\n");
const main = read("app-electron", "main", "index.ts");

// registerIpc içinde doğrudan kayıtlı olan tüm kanallar (devredilen modüller hariç).
// Bu liste, modüllere taşınma sonrasında davranışsal testle eşleştirilecek.
const INLINE_CHANNELS = [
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

describe("IPC kanal sözleşmesi — inline kanallar (taşıma öncesi)", () => {
  it("tüm inline kanallar ana süreçte kayıtlı", () => {
    for (const ch of INLINE_CHANNELS) {
      expect(main, `kanal: ${ch}`).toContain(`"${ch}"`);
    }
  });

  it("toplam inline kanal sayısı beklenen kadar", () => {
    expect(INLINE_CHANNELS.length).toBe(130);
  });

  it("agents:send yalnız ana pencereden: gönderen kapısı yerinde", () => {
    expect(main).toMatch(
      /ipcMain\.handle\(\s*"agents:send",\s*async \(event, workspaceId: unknown, paneId: unknown, text: unknown\) => \{\s*if \(!mainWindow \|\| mainWindow\.isDestroyed\(\) \|\| event\.sender !== mainWindow\.webContents\)/
    );
  });

  it("flow:* ve agents:filesRoot yalnız ana pencereden: fromMain kapısı yerinde", () => {
    expect(main).toMatch(/const fromMain = \(event/);
    expect(main).toMatch(/fromMain\(event\)/);
  });
});
