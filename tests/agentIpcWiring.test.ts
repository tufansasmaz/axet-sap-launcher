// Ajan Alanı IPC bağlantıları — kaynak düzeyinde kilit.
// Kanallar alan modüllerine taşındı (Tur 12); timer/bildirim index.ts'te kalıyor.
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ROOT = path.join(__dirname, "..");
const read = (...parts: string[]) => readFileSync(path.join(ROOT, ...parts), "utf8").replace(/\r\n/g, "\n");
const main = read("app-electron", "main", "index.ts");
// Alan modülleri: kanallar artık burada kayıtlı.
const agentsIpc = read("app-electron", "main", "ipc", "agentsIpc.ts");
const terminalIpc = read("app-electron", "main", "ipc", "terminalIpc.ts");
const preload = read("app-electron", "preload", "index.ts");
const types = read("src", "window.d.ts");

describe("Ajan Alanı — motor sondajı IPC", () => {
  it("üç kanal ajan modülünde, preload'da ve tiplerde", () => {
    for (const channel of ["agents:engines", "agents:axetAgents", "agents:which"]) {
      expect(agentsIpc, channel).toContain(`"${channel}"`);
      expect(preload, channel).toContain(`"${channel}"`);
    }
    for (const name of ["agentEngines:", "axetAgents:", "agentWhich:"]) expect(types, name).toContain(name);
  });
});

describe("Ajan Alanı — izleyici bağlantısı", () => {
  it("izleyici kanalları modüllerde, preload'da ve tiplerde", () => {
    // handle kanalları: agentsIpc.ts'e taşındı.
    for (const channel of ["agents:register", "agents:unregister", "agents:answer", "agents:snapshot"]) {
      expect(agentsIpc, channel).toContain(`"${channel}"`);
      expect(preload, channel).toContain(`"${channel}"`);
    }
    // push kanalları (webContents.send): index.ts'te kalıyor.
    for (const channel of ["agents:status", "agents:open"]) {
      expect(main, channel).toContain(`"${channel}"`);
      expect(preload, channel).toContain(`"${channel}"`);
    }
    for (const name of ["agentRegister:", "agentUnregister:", "agentAnswer:", "agentSnapshot:", "onAgentStatus:", "onAgentOpen:"]) {
      expect(types, name).toContain(name);
    }
  });

  it("terminal dinleyicisi kuruluyor; kullanıcı girdisi terminal:write'tan izleyiciye gidiyor", () => {
    // setTerminalTap ve terminal:write→agentMonitor.onInput bağlantısı terminalIpc.ts'e taşındı.
    expect(terminalIpc).toContain("setTerminalTap(");
    expect(terminalIpc).toMatch(/"terminal:write"[\s\S]{0,400}agentMonitor\.onInput\(/);
  });

  it("zamanlayıcı kuruluyor ve kapanışta iki yerde de durduruluyor", () => {
    // Timer kurulumu ve stopAgentMonitor index.ts'te kalıyor (registerIpc koordinatörü).
    expect(main).toMatch(/setInterval\(\s*\(\)\s*=>\s*agentMonitor\.tick\(\)/);
    // Tanım + window-all-closed + before-quit.
    expect(main.match(/stopAgentMonitor\(\)/g)?.length ?? 0).toBeGreaterThanOrEqual(3);
  });

  it("bildirim tıklaması ajan bölmesini açıyor, ayar chatNotifications", () => {
    expect(main).toMatch(/function showAgentNotification[\s\S]*chatNotifications !== false[\s\S]*"agents:open"/);
  });
});
