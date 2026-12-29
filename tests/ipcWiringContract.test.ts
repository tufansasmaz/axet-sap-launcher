// IPC ve bileşen kablo sözleşmesi — tüm *IpcWiring* dosyalarının
// tek çatısı. 5 kaynak dosya buraya toplandı (Tur 12 sonrası):
//   appLogonWiring, appTerminalWiring, sapConnectOpenWiring,
//   agentIpcWiring, agentSendIpcWiring.
//
// Bölümler:
//   A) App.tsx — Logon ekranı bağlantısı
//   B) App.tsx — Terminal modu bağlantısı
//   C) App.tsx — SAP bağlanınca açılacak yer
//   D) Ajan Alanı — motor sondajı ve izleyici IPC
//   E) Ajan Alanı — agents:send gönderen kapısı ve H11

import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ROOT = path.join(__dirname, "..");
const read = (...parts: string[]) => readFileSync(path.join(ROOT, ...parts), "utf8").replace(/\r\n/g, "\n");
// Yorum satırları/blokları kaldır — kontroller yalnız koda bakıyor.
const code = (src: string) => src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

// --- Renderer ---
const app = code(read("src", "App.tsx"));
const tr = read("src", "i18n", "tr.ts");
const en = read("src", "i18n", "en.ts");
const store = read("src", "stores", "terminalStore.tsx");

// --- Ana süreç (kanallar Tur 12'de alan modüllerine taşındı) ---
const main = read("app-electron", "main", "index.ts");
const agentsIpc = read("app-electron", "main", "ipc", "agentsIpc.ts");
const terminalIpc = read("app-electron", "main", "ipc", "terminalIpc.ts");
const preload = read("app-electron", "preload", "index.ts");
const types = read("src", "window.d.ts");

// ─────────────────────────────────────────────────────────────
// A) App — Logon ekranı bağlantısı
// Üst şeridin düğmeleri kenar çubuğunun ＋ menüsüne, sarı uyarı
// bandı sağ taraftaki boş duruma taşındı (Logon sağ taraf spec'i).
// Şerit geri gelirse aynı üç eylem ekranda iki yerde durur.
// ─────────────────────────────────────────────────────────────
describe("App — Logon ekranı bağlantısı", () => {
  it("üst şerit ve sarı bant yok", () => {
    expect(app).not.toContain('title={t("app.addSystemTitle")}');
    expect(app).not.toContain('title={t("app.refetchTitle")}');
    expect(app).not.toContain("var(--status-warning-bg)");
  });

  it("kenar çubuğu ＋ menüsünün üç eylemi bağlı", () => {
    expect(app).toContain("onAddSystem={() => setAddSystemOpen(true)}");
    expect(app).toContain('onRefreshFromSapLogon={() => refreshWithToast("app.refreshedFromSapLogon")}');
    expect(app).toContain('onReloadList={() => refreshWithToast("app.listReloaded")}');
  });

  it("SystemPanel boş liste, uyarı ve Sistem Ekle alıyor", () => {
    expect(app).toContain("listEmpty={!!noLandscapeFile}");
    expect(app).toMatch(/emptyHint=\{\s*noLandscapeFile\s*\?\s*t\("app\.noLandscapeFile"/);
    // `onAddSystem` iki yerde: kenar çubuğu ve SystemPanel.
    expect(app.split("onAddSystem={() => setAddSystemOpen(true)}").length - 1).toBe(2);
  });

  it("kullanılmayan başlık anahtarları silindi", () => {
    for (const file of [tr, en]) {
      expect(file).not.toContain('"app.addSystemTitle"');
      expect(file).not.toContain('"app.refetchTitle"');
    }
  });
});

// ─────────────────────────────────────────────────────────────
// B) App — Terminal modu bağlantısı
// Logon'un alttaki eski TerminalPanel'i kalktı (spec §1); geri
// gelirse iki ayrı terminal yolu olurdu, pty'ler iki yerden yönetilirdi.
// ─────────────────────────────────────────────────────────────
describe("App — terminal modu bağlı", () => {
  it("sağlayıcı, kenar çubuğu listesi ve ekran App'te", () => {
    expect(app).toContain("<TerminalStoreProvider");
    expect(app).toMatch(/visible=\{activity === "terminal"\}/);
    // Ajanlar yeniden (2026-10-18 §2, §2a): kenar çubuğunda Akış; Sohbet ve
    // Ajanlar tek ekran, Sohbet bileşeni AgentsScreen'in `chat` yuvasında.
    expect(app).toContain("<FlowSidebar />");
    expect(app).not.toContain("TerminalSidebar");
    expect(app).toMatch(/<AgentsScreen\s+chatActive=\{activity === "axetCode"\}/);
    expect(app).toMatch(/chat=\{\s*<AxetCodeHome/);
    expect(app).toContain("<FlowProvider>");
  });

  it("Sohbet ve Ajanlar aynı kaba açılıyor; kap iki modda da takılı", () => {
    expect(app).toContain('activity === "axetCode" || activity === "terminal" ? "flex min-h-0 flex-1 flex-col overflow-hidden" : "hidden"');
    expect(app).toContain('onShowAgents={() => setActivity("terminal")}');
  });

  it("proje terminali Terminal moduna geçip sayacı artırıyor", () => {
    expect(app).toContain('setActivity("terminal")');
    expect(app).toContain("setProjectTerminalRequest((n) => n + 1)");
  });

  it("Ajan Alanı: durum sağlayıcısı, bildirim dinleyicisi ve sekme rozeti", () => {
    expect(app).toContain("<AgentStatusProvider>");
    expect(app).toMatch(/<AgentOpenListener onShow=\{[^}]*\}\s*\/>/);
    expect(app).toContain("terminal: <AgentsModeBadge />");
  });
});

describe("App — eski terminal paneli yok", () => {
  it("TerminalPanel dosyası silindi", () => {
    expect(existsSync(path.join(ROOT, "src", "components", "TerminalPanel.tsx"))).toBe(false);
  });

  it("App'te eski panelin durumu ve işleyicileri yok", () => {
    for (const gone of [
      "TerminalPanel",
      "terminalFullscreen",
      "terminalPanelOpen",
      "terminalSessions",
      "onTerminalReady",
      "handleNewTerminal",
      "openConnectorHelperTerminal",
      "sidebarHidden",
      "TERMINAL_HEIGHT"
    ]) {
      expect(app, gone).not.toContain(gone);
    }
  });

  it("eski panelin metinleri silindi, oturum sonu metni kaldı", () => {
    for (const dict of [tr, en]) {
      expect(dict).not.toContain('"terminalPanel.');
      expect(dict).not.toContain('"app.toggleTerminalTitle"');
      expect(dict).not.toContain('"app.terminalDefaultTitle"');
      expect(dict).not.toContain('"app.terminalCreateFailed"');
      expect(dict).not.toContain('"appConnections.projectTerminalTitle"');
      // EmbeddedTerminal süreç bitince bunu yazıyor; silinirse ekranda anahtar adı çıkar.
      expect(dict).toContain('"app.terminalSessionEnded"');
    }
  });
});

// ─────────────────────────────────────────────────────────────
// C) SAP bağlanınca açılacak yer
// App.tsx bağlantısı (kaynak düzeyi; App tamamı jsdom'da
// kurulamayacak kadar büyük, bkz. browserIpcWiring.test.ts).
// ─────────────────────────────────────────────────────────────
describe("SAP bağlanınca açılacak yer", () => {
  it("Bağlan düğmesi ayardaki seçimi alıyor; ayar yoksa Sohbet", () => {
    expect(app).toMatch(/openPreference=\{config\?\.sapConnectOpen \?\? "chat"\}/);
  });

  it("seçim rol kapısı ve sertifika yolunda da korunuyor (ref), varsayılan sohbet", () => {
    expect(app).toMatch(/const connectTargetRef = useRef<SapConnectTarget>\("chat"\);/);
    expect(app).toMatch(/target: SapConnectTarget = "chat"\s*\) => \{\s*if \(!credentialsTarget\) return;\s*connectTargetRef\.current = target;/);
  });

  it("sohbet: eski yol aynen; ajan/kabuk: Ajanlar ekranında bölme", () => {
    expect(app).toMatch(/if \(target === "chat"\) \{\s*setSapChatRequest\(\{ projectDir: result\.projectDir, label: title, notice, nonce: Date\.now\(\) \}\);\s*setActivity\("axetCode"\);/);
    expect(app).toMatch(/setSapPaneRequest\(\{[\s\S]{0,260}kind: target === "agent" \? "agent" : "shell"\s*\}\);\s*setActivity\("terminal"\);/);
    expect(app).toMatch(/sapPaneRequest=\{sapPaneRequest\}/);
  });

  it("bölme isteği şifre ya da jeton taşımıyor", () => {
    const block = app.match(/setSapPaneRequest\(\{[\s\S]*?\}\);/)?.[0] ?? "";
    expect(block).not.toMatch(/password|token|credential/i);
    const type = store.match(/export interface SapPaneRequest \{[\s\S]*?\n\}/)?.[0] ?? "";
    expect(type).not.toMatch(/password|token|credential/i);
  });
});

// ─────────────────────────────────────────────────────────────
// D) Ajan Alanı — motor sondajı IPC + izleyici bağlantısı
// Kanallar Tur 12'de agentsIpc.ts ve terminalIpc.ts'e taşındı.
// Timer/bildirim/push kanalları index.ts'te kalıyor.
// ─────────────────────────────────────────────────────────────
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

// ─────────────────────────────────────────────────────────────
// E) Ajan Alanı — agents:send gönderen kapısı ve H11
// agents:send ve team:reply agentsIpc.ts'e taşındı (Tur 12).
// createAgentSender kurulumu index.ts'te kalmaya devam ediyor.
// ─────────────────────────────────────────────────────────────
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
