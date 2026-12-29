// Akış mesaj kutusu: alan modülü bağlantısı kilitleri — kaynak düzeyinde.
// agents:send ve team:reply agentsIpc.ts'e taşındı (Tur 12).
// createAgentSender kurulumu index.ts'te kalmaya devam ediyor.
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ROOT = path.join(__dirname, "..");
const read = (...parts: string[]) => readFileSync(path.join(ROOT, ...parts), "utf8").replace(/\r\n/g, "\n");
// agents:send gönderen kapısı ve H11 mantığı agentsIpc.ts'e taşındı.
const agentsIpc = read("app-electron", "main", "ipc", "agentsIpc.ts");
// createAgentSender kurulumu index.ts'te kalıyor.
const main = read("app-electron", "main", "index.ts");
const preload = read("app-electron", "preload", "index.ts");
const types = read("src", "window.d.ts");

describe("agents:send", () => {
  it("yalnız ana pencereden; yalnız kimlikler ve metin", () => {
    // Gönderen kapısı: mainWindowFn() ile ana pencere webContents karşılaştırması.
    expect(agentsIpc).toMatch(
      /ipc\.handle\(\s*"agents:send",\s*async \(event, workspaceId: unknown, paneId: unknown, text: unknown\) => \{\s*const mainWindow = mainWindowFn\(\);\s*if \(!mainWindow \|\| mainWindow\.isDestroyed\(\) \|\| event\.sender !== mainWindow\.webContents\) \{\s*return \{ ok: false, reason: "invalid" \};/
    );
    // Tur 4: ilk mesaja ekip aracı ipucu eklenebiliyor (yalnız 2+ ajanlı ekipte, bir kez).
    expect(agentsIpc).toMatch(/const result = await agentSender\.send\(workspaceId, paneId, line\);/);
    expect(agentsIpc).toMatch(/if \(result\.ok && line !== text\) teamHinted\.add\(key\);/);
    expect(preload).toContain('ipcRenderer.invoke("agents:send", workspaceId, paneId, text)');
    expect(types).toMatch(/agentSend: \(workspaceId: string, paneId: string, text: string\) => Promise<AgentSendResult>;/);
  });

  it("istem Görev Panosu'nun yolundan; alan yalnız config'ten; ajan izleyiciden", () => {
    // createAgentSender kurulumu index.ts'te kalmaya devam ediyor.
    expect(main).toMatch(/createAgentSender\(\{[\s\S]{0,600}sendPrompt: \(paneId, text, onSettled\) => agentMonitor\.sendPrompt\(paneId, text, onSettled\)/);
    expect(main).toMatch(/createAgentSender\(\{\s*workspace: \(id\) => loadConfig\(\)\.terminalWorkspaces\.some\(\(w\) => w\.id === id\)/);
  });

  it("H11: kabukta başlatılan lider rolü de lider ipucu alıyor; takım sayısı shellAgent bölmeleri içeriyor", () => {
    // Lider tespiti ve H11 mantığı agentsIpc.ts'e taşındı.
    expect(agentsIpc).toMatch(/shellAgent[\s\S]{0,500}isLeadRole|isLeadRole[\s\S]{0,500}shellAgent/);
    // Takım sayısı: kind==="agent" olan bölmeler VE shellAgent olan bölmeler.
    expect(agentsIpc).toMatch(/shellAgent[\s\S]{0,200}filter[\s\S]{0,100}teamSize|teamSize[\s\S]{0,200}shellAgent/);
  });
});
