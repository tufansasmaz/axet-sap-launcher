// @vitest-environment jsdom
// Ajan ekleme penceresi (spec 2026-10-17 ajan-alani §4, §5, §14.2).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { LanguageProvider } from "../src/i18n";
import AddAgentDialog from "../src/agents/AddAgentDialog";
import type { AgentEngineInfo } from "../app-electron/shared/agentTypes";

// Node 26 kendi localStorage'ını (dosyasız undefined) jsdom'unkinin üstüne koyuyor; bellekte basit depo.
const lsStore = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => lsStore.get(k) ?? null,
  setItem: (k: string, v: string) => void lsStore.set(k, String(v)),
  removeItem: (k: string) => void lsStore.delete(k),
  clear: () => lsStore.clear()
});


const ENGINES: AgentEngineInfo[] = [
  { id: "axet-code", installed: true, blocked: false },
  { id: "claude", installed: true, blocked: false },
  { id: "codex", installed: false, blocked: true },
  { id: "gemini", installed: false, blocked: true },
  { id: "ozel", installed: true, blocked: false }
];

let prevApi: unknown;
let api: Record<string, ReturnType<typeof vi.fn>>;

beforeEach(() => {
  prevApi = (window as unknown as { api?: unknown }).api;
  api = {
    pickFolder: vi.fn(),
    axetAgents: vi.fn(async () => [
      { name: "coder", scope: "builtin", permissions: "ask (default)", description: "Kod" },
      { name: "task", scope: "builtin", permissions: "ask (default)", description: "Arama" }
    ])
  };
  (window as unknown as { api: unknown }).api = api;
});

afterEach(() => {
  cleanup();
  (window as unknown as { api: unknown }).api = prevApi;
});

async function flush() {
  await act(async () => {
    for (let i = 0; i < 4; i++) await Promise.resolve();
  });
}

/** Bir adım ilerler (Sonraki düğmesine basar ve bekler). */
async function advanceStep() {
  fireEvent.click(screen.getByRole("button", { name: "Sonraki" }));
  await flush();
}

function renderDialog(engines: AgentEngineInfo[] | null = ENGINES) {
  const onAdd = vi.fn();
  const onCancel = vi.fn();
  render(
    <LanguageProvider language="tr">
      <AddAgentDialog open defaultCwd={"C:\\p"} defaultName="Ajan 2" engines={engines} onAdd={onAdd} onCancel={onCancel} />
    </LanguageProvider>
  );
  return { onAdd, onCancel };
}

const engineGroup = () => screen.getByRole("radiogroup", { name: "Motor" });
const addButton = () => screen.getByRole("button", { name: "Ekle" }) as HTMLButtonElement;

describe("AddAgentDialog", () => {
  it("varsayılanlar: ad dolu, kurulu ilk motor seçili; Ekle rolsüz axet-code ajanı gönderiyor", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // 1. adım: motor seçimi axet-code
    expect(within(engineGroup()).getByRole("radio", { name: "axet-code" }).getAttribute("aria-checked")).toBe("true");
    // 1→2→3: ad girişine ulaş
    await advanceStep(); // step 2
    await advanceStep(); // step 3
    expect((screen.getByLabelText("Ad") as HTMLInputElement).value).toBe("Ajan 2");
    // 3→4: Ekle
    await advanceStep(); // step 4
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledWith({
      spec: { engine: "axet-code", role: "", roleKind: "custom" },
      name: "Ajan 2",
      color: "gray",
      cwd: "C:\\p"
    });
  });

  it("axet-code ajan listesi klasörde okunuyor; seçilen ajan --agent rolü oluyor", async () => {
    const { onAdd } = renderDialog();
    await flush();
    expect(api.axetAgents).toHaveBeenCalledWith("C:\\p");
    // 1→2: ajan seçici
    await advanceStep();
    // axet-code için "Ajan seçimi" combobox'ı
    fireEvent.click(screen.getByRole("combobox", { name: "Ajan seçimi" }));
    const coder = screen.getByRole("option", { name: /coder/ });
    expect(coder.textContent).toContain("Kod");
    fireEvent.mouseDown(coder);
    // 2→3→4: Ekle
    await advanceStep(); // step 3
    await advanceStep(); // step 4
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledWith(expect.objectContaining({ spec: { engine: "axet-code", role: "coder", roleKind: "axetAgent" } }));
  });

  it("axet-code: ekip rolleri de listede (Lider ilk); seçilen Lider hazır rol etiketi oluyor", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // 1→2: rol kartları
    await advanceStep();
    const roleGroup = screen.getByRole("radiogroup", { name: "Rol" });
    const lead = within(roleGroup).getByRole("radio", { name: /Lider/ });
    expect(lead.textContent).toContain("dağıtır");
    fireEvent.click(lead);
    // 2→3→4: Ekle
    await advanceStep(); // step 3
    await advanceStep(); // step 4
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledWith(expect.objectContaining({ spec: { engine: "axet-code", role: "Lider", roleKind: "preset" } }));
  });

  it("Claude Code: hazır rol seçicide (axet ajanları değil) ve model", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // step 1: Claude Code seç
    fireEvent.click(within(engineGroup()).getByRole("radio", { name: "Claude Code" }));
    // 1→2: rol kartları
    await advanceStep();
    // Claude'da axet ajan option'ı yok
    expect(screen.queryByRole("option", { name: /coder/ })).toBeNull();
    // Test hazır rol kartını seç
    const roleGroup = screen.getByRole("radiogroup", { name: "Rol" });
    fireEvent.click(within(roleGroup).getByRole("radio", { name: /^Test/ }));
    // Hazır rol seçilince serbest metin kutusu kalkıyor
    expect(screen.queryByRole("textbox", { name: "Rol adı" })).toBeNull();
    // 2→3: model
    await advanceStep();
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "sonnet" } });
    // 3→4: Ekle
    await advanceStep();
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledWith(
      expect.objectContaining({ spec: { engine: "claude", role: "Test", roleKind: "preset", model: "sonnet" } })
    );
  });

  it("serbest rol 'custom' olarak gidiyor", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // step 1: Claude Code seç
    fireEvent.click(within(engineGroup()).getByRole("radio", { name: "Claude Code" }));
    // 1→2: CUSTOM_ROLE varsayılan, serbest metin kutusu görünüyor
    await advanceStep();
    fireEvent.change(screen.getByRole("textbox", { name: "Rol adı" }), { target: { value: "Veri göçü" } });
    // 2→3→4: Ekle
    await advanceStep(); // step 3
    await advanceStep(); // step 4
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledWith(expect.objectContaining({ spec: { engine: "claude", role: "Veri göçü", roleKind: "custom" } }));
  });

  it("özel komut: komut yazılmadan Ekle kapalı; model alanı yok", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // step 1: Özel komut seç
    fireEvent.click(within(engineGroup()).getByRole("radio", { name: "Özel komut" }));
    // 1→2→3: model adımı
    await advanceStep(); // step 2
    await advanceStep(); // step 3
    // Özel komutun model alanı yok
    expect(screen.queryByLabelText("Model")).toBeNull();
    // 3→4: komut adımı
    await advanceStep(); // step 4
    expect(addButton().disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Komut"), { target: { value: "opencode" } });
    expect(addButton().disabled).toBe(false);
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledWith(
      expect.objectContaining({ spec: { engine: "ozel", role: "", roleKind: "custom", command: "opencode" } })
    );
  });

  it("kurulu olmayan motor sonda ve işaretli; seçilince uyarı görünüyor", async () => {
    renderDialog();
    await flush();
    expect(within(engineGroup()).getAllByRole("radio").map((r) => r.textContent)).toEqual([
      "axet-code",
      "Claude Code",
      "Özel komut",
      "Codex · kurulu değil",
      "Gemini CLI · kurulu değil"
    ]);
    fireEvent.click(within(engineGroup()).getByRole("radio", { name: "Codex · kurulu değil" }));
    expect(screen.getByText("Bu motor PATH'te bulunamadı; eklenebilir ama kurulana kadar başlamaz.")).toBeTruthy();
  });

  it("ad boşsa Sonraki kapalı; renk ve klasör seçimi gidiyor", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // 1→2→3: ad girişi
    await advanceStep(); // step 2
    await advanceStep(); // step 3
    fireEvent.change(screen.getByLabelText("Ad"), { target: { value: "   " } });
    expect((screen.getByRole("button", { name: "Sonraki" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Ad"), { target: { value: "Ayşe" } });
    // 3→4: renk ve klasör
    await advanceStep();
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Renk" })).getByRole("radio", { name: "Mavi" }));
    api.pickFolder.mockResolvedValueOnce("C:\\diger");
    fireEvent.click(screen.getByRole("button", { name: "Değiştir" }));
    await flush();
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledWith(expect.objectContaining({ name: "Ayşe", color: "blue", cwd: "C:\\diger" }));
  });

  it("motor bilgisi yokken axet-code önde", async () => {
    renderDialog(null);
    await flush();
    expect(within(engineGroup()).getAllByRole("radio")[0].textContent).toBe("axet-code");
  });

  it("geçersiz model Sonraki'yi kapatıyor ve hata gösteriyor", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // step 1: Claude Code seç
    fireEvent.click(within(engineGroup()).getByRole("radio", { name: "Claude Code" }));
    // 1→2→3: model adımı
    await advanceStep(); // step 2
    await advanceStep(); // step 3
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "my model" } });
    expect((screen.getByRole("button", { name: "Sonraki" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("alert")).toBeTruthy();
    // Hatalı model ile 4. adıma geçilemiyor; Ekle yok
    expect(screen.queryByRole("button", { name: "Ekle" })).toBeNull();
    // Düzelince hata gidiyor
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "sonnet" } });
    expect((screen.getByRole("button", { name: "Sonraki" }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(onAdd).not.toHaveBeenCalled();
  });

  it("ad alanı ilk odağı alıyor (autoFocus)", async () => {
    renderDialog();
    await flush();
    // 1→2→3: ad alanı autoFocus
    await advanceStep(); // step 2
    await advanceStep(); // step 3
    await flush();
    expect(document.activeElement).toBe(screen.getByLabelText("Ad"));
  });

  it("çift gönderme: onAdd yalnız bir kez çağrılıyor", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // 1→2→3→4
    await advanceStep(); // step 2
    await advanceStep(); // step 3
    await advanceStep(); // step 4
    fireEvent.click(addButton());
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledTimes(1);
  });

  it("Ekip belleği kaldırıldı (2026-12-29): kalıcı bellek seçeneği yok, onAdd memory taşımıyor", async () => {
    const { onAdd } = renderDialog();
    await flush();
    await advanceStep(); // step 2
    await advanceStep(); // step 3
    await advanceStep(); // step 4
    expect(screen.queryByRole("checkbox", { name: "Kalıcı bellek" })).toBeNull();
    fireEvent.click(addButton());
    expect(onAdd).toHaveBeenCalledWith(expect.not.objectContaining({ memory: true }));
  });

  it("işaretlenmezse çıktıda memory alanı hiç yok", async () => {
    const { onAdd } = renderDialog();
    await flush();
    // 1→2→3→4
    await advanceStep(); // step 2
    await advanceStep(); // step 3
    await advanceStep(); // step 4
    fireEvent.click(addButton());
    expect("memory" in onAdd.mock.calls[0][0]).toBe(false);
  });

  it("M6 bug: rol adımında her zaman yalnız bir kart seçili (Lider + Kendin yaz eş zamanlı seçili görünmüyor)", async () => {
    renderDialog();
    await flush();
    // step 1: Claude Code (non-axet-code motor seçimi)
    fireEvent.click(within(engineGroup()).getByRole("radio", { name: "Claude Code" }));
    // 1→2: rol kartları
    await advanceStep();
    const roleGroup = screen.getByRole("radiogroup", { name: "Rol" });
    const cards = within(roleGroup).getAllByRole("radio");
    // Başlangıçta yalnız "Kendin yaz" seçili olmalı (rolPick = CUSTOM_ROLE varsayılanı)
    const checkedInit = cards.filter((c) => c.getAttribute("aria-checked") === "true");
    expect(checkedInit).toHaveLength(1);
    expect(checkedInit[0].textContent).toContain("Kendin yaz");
    // Lider kartı seçili OLMAMALI (bg-[var(--status-warning-bg)] kaldırıldı, aria-checked false)
    const leadCard = within(roleGroup).getByRole("radio", { name: /Lider/ });
    expect(leadCard.getAttribute("aria-checked")).toBe("false");
    // Lider kartına tıklayınca yalnız o seçili olmalı
    fireEvent.click(leadCard);
    const checkedAfter = within(roleGroup).getAllByRole("radio").filter((c) => c.getAttribute("aria-checked") === "true");
    expect(checkedAfter).toHaveLength(1);
    expect(checkedAfter[0].textContent).toContain("Lider");
  });

});

// TDD: Çok adımlı sihirbaz — M6 (Ajan ekleme yeniden tasarımı).
describe("AddAgentDialog — çok adımlı sihirbaz", () => {
  it("açılınca 1. adım (motor kartları) görünüyor; ad girişi henüz yok", async () => {
    renderDialog();
    await flush();
    // 1. adımda motor grubu var
    expect(engineGroup()).toBeTruthy();
    // Ad girişi henüz gösterilmiyor (step 3)
    expect(screen.queryByLabelText("Ad")).toBeNull();
    // Ekle düğmesi henüz görünmüyor (step 4)
    expect(screen.queryByRole("button", { name: "Ekle" })).toBeNull();
  });

  it("Sonraki ile 2. adıma (rol kartları) geçiliyor; Lead kartı Crown simgesiyle görünüyor", async () => {
    renderDialog();
    await flush();
    fireEvent.click(screen.getByRole("button", { name: "Sonraki" }));
    await flush();
    // 2. adımda rol kartları bir radiogroup içinde
    const roleGroup = screen.getByRole("radiogroup", { name: "Rol" });
    expect(roleGroup).toBeTruthy();
    // Lead kartı var ve aria-label'ı "Lider" içeriyor
    expect(within(roleGroup).getByRole("radio", { name: /Lider/ })).toBeTruthy();
    // Ad girişi henüz yok (step 3'te)
    expect(screen.queryByLabelText("Ad")).toBeNull();
  });

  it("4. adımda Ekle görünüyor; Geri ile geriye atlanıyor", async () => {
    renderDialog();
    await flush();
    const nextBtn = () => screen.getByRole("button", { name: "Sonraki" });
    fireEvent.click(nextBtn()); await flush(); // step 2
    fireEvent.click(nextBtn()); await flush(); // step 3
    fireEvent.click(nextBtn()); await flush(); // step 4
    expect(addButton()).toBeTruthy();
    // Geri ile step 3'e dön
    fireEvent.click(screen.getByRole("button", { name: "Geri" }));
    await flush();
    expect(screen.getByLabelText("Ad")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Ekle" })).toBeNull();
  });

  it("Install düğmesi kurulu olmayan motorlarda onInstall çağrılıyor", async () => {
    const onInstall = vi.fn();
    render(
      <LanguageProvider language="tr">
        <AddAgentDialog open defaultCwd="C:\\p" defaultName="Ajan" engines={ENGINES} onAdd={vi.fn()} onCancel={vi.fn()} onInstall={onInstall} />
      </LanguageProvider>
    );
    await flush();
    // Codex kurulu değil — Kur düğmesi görünüyor
    fireEvent.click(screen.getByRole("button", { name: "Codex · Kur" }));
    expect(onInstall).toHaveBeenCalledWith("codex");
  });
});

// Araçlar görünümündeki varsayılan motor (Tur 3): pencere onunla açılıyor.
describe("AddAgentDialog — varsayılan motor", () => {
  afterEach(() => localStorage.clear());

  it("tercih edilen motor seçili açılıyor; bilinmeyen tercih yok sayılıyor", async () => {
    localStorage.setItem("ntt.agents.defaultEngine", "claude");
    renderDialog();
    await flush();
    expect(within(engineGroup()).getByRole("radio", { name: "Claude Code" }).getAttribute("aria-checked")).toBe("true");
    cleanup();
    localStorage.setItem("ntt.agents.defaultEngine", "bilinmeyen");
    renderDialog();
    await flush();
    expect(within(engineGroup()).getByRole("radio", { name: "axet-code" }).getAttribute("aria-checked")).toBe("true");
  });
});
