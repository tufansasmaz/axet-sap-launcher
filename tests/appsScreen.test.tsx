// @vitest-environment jsdom
//
// Uygulamalar ekranı: rol süzgeci, faz grupları, axet.flows bağlantısı ve RAP
// Companion'ın iki aşaması (taslak SAP erişimsiz → inceleme → açık onay →
// yazma turu). window.api sahte; ağ yok.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ActiveSapContext, SkillProfile } from "../app-electron/shared/types";
import { LanguageProvider } from "../src/i18n";
import { ChatStoreProvider } from "../src/stores/chatStore";
import { AppsProvider } from "../src/apps/appsStore";
import AppsScreen from "../src/apps/AppsScreen";
import { AXET_FLOWS_LAUNCHER_URL } from "../src/apps/catalog";

const PROJECT = "C:\\Projeler\\Musteri\\DEV";
const OUT = `${PROJECT}\\uygulama-ciktilari\\rap\\seyahat`;

function sys(tier: ActiveSapContext["tier"]): ActiveSapContext {
  return {
    uuid: "u1",
    systemId: "SID",
    systemName: "Sistem",
    customerPath: [],
    host: null,
    client: "100",
    username: "kullanici",
    tier,
    projectDir: PROJECT,
    connectedAt: "",
    verified: true
  };
}

let api: Record<string, ReturnType<typeof vi.fn>>;

function setupApi(profile: SkillProfile, notInRole: string[] = []) {
  const skills = (names: string[]) =>
    Object.fromEntries(names.map((n) => [n, { known: true, inRole: !notInRole.includes(n), enabled: !notInRole.includes(n) }]));
  api = {
    appSkillAvailability: vi.fn(async (names: string[]) => ({ profile, skills: skills(names) })),
    onAppChunk: vi.fn(() => () => {}),
    onAppActivity: vi.fn(() => () => {}),
    getAllowedRoots: vi.fn(async () => ["C:\\Projeler"]),
    runAppTurn: vi.fn(async () => ({ ok: true, text: "tamam" })),
    listDir: vi.fn(async () => ({
      ok: true,
      entries: [
        { name: "00-plan.md", path: `${OUT}\\00-plan.md`, isDir: false, size: 1, modifiedAt: "" },
        { name: "01-tablo-seyahat.ddl", path: `${OUT}\\01-tablo-seyahat.ddl`, isDir: false, size: 1, modifiedAt: "" }
      ]
    })),
    openExternalUrl: vi.fn(async () => ({ ok: true })),
    cancelChatMessage: vi.fn(async () => {}),
    answerChatQuestion: vi.fn(async () => true),
    pickFiles: vi.fn(async () => []),
    openInExplorer: vi.fn(async () => {}),
    loadAppTemplates: vi.fn(async () => ({ templates: [] }))
  };
  (window as unknown as { api: unknown }).api = api;
}

function renderScreen(system: ActiveSapContext | null) {
  return render(
    <LanguageProvider language="tr">
      <ChatStoreProvider pushToast={() => {}}>
        <AppsProvider>
          <AppsScreen active systems={system ? [system] : []} focusedSap={system} workspaceDir="C:\\Projeler\\Calisma" onOpenChat={() => {}} />
        </AppsProvider>
      </ChatStoreProvider>
    </LanguageProvider>
  );
}

beforeEach(() => {
  // crypto.randomUUID jsdom'da yoksa
  if (!globalThis.crypto?.randomUUID) {
    Object.defineProperty(globalThis, "crypto", { value: { randomUUID: () => "00000000-0000-4000-8000-000000000000" } });
  }
});
afterEach(cleanup);

describe("katalog", () => {
  it("modül danışmanı RAP Companion'ı görmüyor; fazlar başlık, boş faz yok", async () => {
    setupApi("module-consultant");
    renderScreen(null);
    await waitFor(() => expect(api.appSkillAvailability).toHaveBeenCalled());
    expect(screen.queryByText("RAP Companion")).toBeNull();
    expect(screen.getByText("FS oluştur")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Teklif & Keşif" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Geliştirme" })).toBeTruthy();
  });

  it("teknik danışman RAP'i görüyor; rolde olmayan uygulamalar 'Rolünde olmayanlar' bölümünde toplanıyor", async () => {
    setupApi("technical-consultant", ["bbp-creator", "library-match"]);
    renderScreen(null);
    await screen.findByText("RAP Companion");
    // "Rolünde olmayanlar" bölümü kapalı; başlık düğmesi görünüyor.
    const toggle = await screen.findByRole("button", { name: /Rolünde olmayanlar/i });
    expect(toggle).toBeTruthy();
    // Açılınca dostane neden metni görünüyor (ham skill adı değil).
    fireEvent.click(toggle);
    const reasons = await screen.findAllByText("Bu rolünde değil");
    expect(reasons.length).toBeGreaterThan(0);
    // Detaylı skill mesajı artık gösterilmiyor.
    expect(screen.queryByText("bbp-creator yeteneği rolünde yok.")).toBeNull();
  });

  it("'Rolünde olmayanlar' bölümü varsayılan kapalı; açılınca dosyalar görünüyor", async () => {
    setupApi("technical-consultant", ["bbp-creator"]);
    renderScreen(null);
    await waitFor(() => expect(api.appSkillAvailability).toHaveBeenCalled());
    // Bölüm kapalıyken kart içeriği DOM'da yok.
    expect(screen.queryByText("Bu rolünde değil")).toBeNull();
    // Bölüm başlık düğmesini bul ve aç.
    const toggle = await screen.findByRole("button", { name: /Rolünde olmayanlar/i });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    // Birden fazla kart olabilir; en az biri "Bu rolünde değil" metnini içermeli.
    const reasons = await screen.findAllByText("Bu rolünde değil");
    expect(reasons.length).toBeGreaterThan(0);
  });

  it("axet.flows bağlantısı yalnız varsayılan tarayıcıyı açıyor", async () => {
    setupApi("module-consultant");
    renderScreen(null);
    fireEvent.click(await screen.findByText("Ticket KPI Agent"));
    expect(api.openExternalUrl).toHaveBeenCalledWith(AXET_FLOWS_LAUNCHER_URL);
    expect(api.runAppTurn).not.toHaveBeenCalled();
  });
});

async function openRap(system: ActiveSapContext | null) {
  setupApi("technical-consultant");
  renderScreen(system);
  fireEvent.click(await screen.findByText("RAP Companion"));
  fireEvent.change(screen.getByLabelText(/İş nesnesi adı/), { target: { value: "seyahat" } });
  fireEvent.change(screen.getByLabelText(/Gereksinim/), { target: { value: "Seyahat talebi" } });
  fireEvent.change(screen.getByLabelText(/SAP paketi/), { target: { value: "ztravel" } });
}

describe("RAP Companion iki aşama", () => {
  it("taslak SAP erişimi kapalı tur; onaysız yazma düğmesi pasif; onaydan sonra yazma turu sohbet ortamıyla", async () => {
    await openRap(sys("DEV"));
    const draft = screen.getByRole("button", { name: "Taslağı oluştur" });
    expect((draft as HTMLButtonElement).disabled).toBe(false);
    await act(async () => {
      fireEvent.click(draft);
    });
    await waitFor(() => expect(api.runAppTurn).toHaveBeenCalledTimes(1));
    const [, chatId, cwd, prompt, opts] = api.runAppTurn.mock.calls[0];
    expect(chatId).toMatch(/^app-/);
    expect(cwd).toBe(PROJECT);
    expect(opts).toEqual({ sapAccess: "none" });
    expect(prompt).toContain("SAP'ye HİÇBİR ŞEY yazma");
    expect(prompt).toContain('"paket": "ZTRAVEL"');

    // İnceleme: dosyalar adım altında; yazma düğmesi onay kutusu olmadan pasif.
    await screen.findByText("01-tablo-seyahat.ddl");
    const write = screen.getByRole("button", { name: "Onayla ve DEV'e yaz" }) as HTMLButtonElement;
    expect(write.disabled).toBe(true);
    expect(screen.getByText("İnceleme onay kutusunu işaretle.")).toBeTruthy();

    fireEvent.click(screen.getByRole("checkbox", { name: /Dosyaları inceledim/ }));
    expect(write.disabled).toBe(false);
    await act(async () => {
      fireEvent.click(write);
    });
    await waitFor(() => expect(api.runAppTurn).toHaveBeenCalledTimes(2));
    const [, , , wprompt, wopts] = api.runAppTurn.mock.calls[1];
    expect(wopts).toEqual({ sapAccess: "default" });
    expect(wprompt).toContain("01-tablo-seyahat.ddl");
    expect(wprompt).not.toContain("00-plan.md");
    expect(wprompt).toContain("TAHMİN ETME");
  });

  it("QA sistemde onay kutusu ve yazma düğmesi pasif, nedeni yazılı", async () => {
    await openRap(sys("QA"));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Taslağı oluştur" }));
    });
    await screen.findByText("01-tablo-seyahat.ddl");
    expect((screen.getByRole("checkbox", { name: /Dosyaları inceledim/ }) as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Onayla ve DEV'e yaz" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Yazma yalnız DEV sistemde açık (bu sistem: QA).")).toBeTruthy();
    expect(api.runAppTurn).toHaveBeenCalledTimes(1);
  });

  it("sistem yoksa taslak da başlatılamıyor (SAP sistemi gerekir)", async () => {
    await openRap(null);
    expect((screen.getByRole("button", { name: "Taslağı oluştur" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("son kullanılanlar", () => {
  // jsdom + Node 22: localStorage bazen ortamda yok — elle bellek içi mock.
  const lsStore: Record<string, string> = {};
  const lsMock = {
    getItem: (k: string) => lsStore[k] ?? null,
    setItem: (k: string, v: string) => { lsStore[k] = v; },
    removeItem: (k: string) => { delete lsStore[k]; },
    clear: () => { Object.keys(lsStore).forEach((k) => delete lsStore[k]); }
  };

  beforeEach(() => {
    lsMock.clear();
    vi.stubGlobal("localStorage", lsMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("RAP taslağı başlatılınca uygulama kimliği localStorage'a kaydediliyor", async () => {
    await openRap(sys("DEV"));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Taslağı oluştur" }));
    });
    await waitFor(() => expect(api.runAppTurn).toHaveBeenCalledTimes(1));
    const stored = lsMock.getItem("ntt-apps-recent");
    expect(stored).toBeTruthy();
    const ids: unknown = JSON.parse(stored!);
    expect(Array.isArray(ids) && ids.includes("rap")).toBe(true);
  });
});
