// @vitest-environment jsdom
// Üst şeritteki proje klasörü çipi: ekibin kökü = ajanların/kabukların klasörü
// ve Değişiklikler'in deposu. Seçili değilse "Proje klasörü seç"; seçiliyse çipe
// tıklayınca küçük panel: tam yol, durum satırı, eylemler (başka klasör, Gezgin,
// bağı kaldır) ve duruma göre yardım (git init / git kurulumu / klasör yok).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { LanguageProvider } from "../src/i18n";
import RepoChip from "../src/agents/RepoChip";
import { TerminalStoreContext, type TerminalCommands, type TerminalStoreValue } from "../src/stores/terminalStoreContext";
import { initialTerminalState } from "../src/stores/terminalReducer";
import type { TerminalWorkspace } from "../src/stores/terminalTypes";

let api: Record<string, ReturnType<typeof vi.fn>>;
beforeEach(() => {
  api = {
    pickFolder: vi.fn(async () => "C:\\proje\\satis"),
    changesOpenRoot: vi.fn(async () => true)
  };
  (window as unknown as { api: unknown }).api = api;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

async function flush() {
  await act(async () => {
    for (let i = 0; i < 8; i++) await Promise.resolve();
  });
}

function setup(root?: string) {
  const ws = (r?: string): TerminalWorkspace => ({ id: "w1", name: "Satış", panes: [], focusedPaneId: null, maximizedPaneId: null, unread: false, error: false, ...(r ? { root: r } : {}) });
  const commands = { setWorkspaceRoot: vi.fn() } as unknown as TerminalCommands;
  const store: TerminalStoreValue = {
    state: { ...initialTerminalState, phase: "ready", visible: true, workspaces: [ws(root)], activeWorkspaceId: "w1" },
    commands,
    defaultKind: "cmd",
    defaultCwd: "C:\\a",
    agentCwd: "C:\\axet",
    setupRuns: {}
  };
  const ui = (r?: string) => (
    <LanguageProvider language="tr">
      <TerminalStoreContext.Provider value={store}>
        <RepoChip workspace={ws(r)} />
      </TerminalStoreContext.Provider>
    </LanguageProvider>
  );
  const view = render(ui(root));
  return { commands, rerender: (r?: string) => view.rerender(ui(r)) };
}

const chipState = () => document.querySelector("[data-repo-chip]")?.getAttribute("data-repo-chip");
const chipButton = () => screen.getByRole("button", { name: /^Proje klasörü: / });
const openPanel = async () => {
  fireEvent.click(chipButton());
  await flush();
  return screen.getByRole("dialog", { name: "Proje klasörü" });
};

describe("RepoChip", () => {
  it("seçili değil: 'Proje klasörü seç' + sade ipucu → klasör seç → ekibin kökü olur (SAP bağı düşer)", async () => {
    const { commands } = setup();
    const button = screen.getByRole("button", { name: "Proje klasörü seç" });
    expect(button.getAttribute("title")).toContain("Ajanlar ve kabuklar bu klasörde çalışır.");
    expect(button.getAttribute("title")).toContain("C:\\axet");
    fireEvent.click(button);
    await flush();
    expect(commands.setWorkspaceRoot).toHaveBeenCalledWith("w1", "C:\\proje\\satis", null);
  });

  it("kök seçili: panelde tam yol, Gezgin ve bağı kaldır", async () => {
    const { commands } = setup("C:\\proje\\satis");
    await flush();
    expect(chipState()).toBe("ok");
    const panel = await openPanel();
    expect(panel.textContent).toContain("C:\\proje\\satis");
    fireEvent.click(screen.getByRole("button", { name: "Klasörü Gezgin'de aç" }));
    expect(api.changesOpenRoot).toHaveBeenCalledWith("w1");
    fireEvent.click(screen.getByRole("button", { name: "Bağı kaldır" }));
    expect(commands.setWorkspaceRoot).toHaveBeenCalledWith("w1", null, null);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("panel Esc ve dış tıkla kapanıyor; Esc odağı çipe geri veriyor", async () => {
    setup("C:\\proje\\satis");
    await flush();
    const panel = await openPanel();
    expect(panel.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(panel, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(chipButton());
    await openPanel();
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

});
