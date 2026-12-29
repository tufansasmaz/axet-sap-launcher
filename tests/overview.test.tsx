// @vitest-environment jsdom
// Pano / genel bakış (Tur 3): mevcut kaynaklardan özet; kart tıklanınca ilgili görünüm.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { LanguageProvider } from "../src/i18n";
import OverviewView from "../src/agents/OverviewView";
import { overviewOf } from "../src/agents/overview";
import { AgentStatusContext, type AgentStatusValue } from "../src/agents/agentStatusContext";
import { EMPTY_FLOW, FlowContext } from "../src/agents/flowContext";
import { TerminalStoreContext, type TerminalCommands, type TerminalStoreValue } from "../src/stores/terminalStoreContext";
import { initialTerminalState } from "../src/stores/terminalReducer";
import type { TerminalPane, TerminalWorkspace } from "../src/stores/terminalTypes";
import type { AgentStatus } from "../app-electron/shared/agentTypes";
import type { FlowEvent } from "../src/agents/flowEvents";

const pane = (id: string, title: string, run: TerminalPane["run"] = { state: "running", ptyId: `t-${id}` }): TerminalPane => ({
  id,
  kind: "agent",
  agent: { engine: "axet-code", role: "", roleKind: "custom" },
  cwd: "C:\\p",
  run,
  title
});

const ws = (over: Partial<TerminalWorkspace> = {}): TerminalWorkspace => ({
  id: "w1",
  name: "Satış",
  panes: [pane("a", "Ayşe"), pane("b", "Mehmet"), pane("c", "Ali", { state: "exited", code: 0 } as TerminalPane["run"]), { id: "s", kind: "cmd", cwd: "C:\\p", run: { state: "running", ptyId: "t-s" } } as TerminalPane],
  focusedPaneId: null,
  maximizedPaneId: null,
  unread: false,
  error: false,
  root: "C:\\proje",
  ...over
});

const statuses: Record<string, AgentStatus> = {
  a: { state: "running", source: "exact", lastActivity: 1 },
  b: { state: "asking", source: "exact", lastActivity: 1, question: { callId: "q", question: "?", header: "", options: ["x"], multiSelect: false, askedAt: 1 } }
};

const events: FlowEvent[] = [
  { id: 1, at: 1000, workspaceId: "w1", kind: "started", paneId: "a", name: "Ayşe", detail: "" },
  { id: 2, at: 2000, workspaceId: "w2", kind: "started", paneId: "z", name: "Başka", detail: "" },
  { id: 3, at: 3000, workspaceId: "w1", kind: "finished", paneId: "a", name: "Ayşe", detail: "" }
];

describe("overviewOf", () => {
  it("ajan sayıları, sorular, olaylar (yalnız bu ekip, yeniden eskiye) ve motorlar", () => {
    const o = overviewOf({
      workspace: ws(),
      statuses,
      events,
      engines: [
        { id: "axet-code", installed: true, blocked: false },
        { id: "claude", installed: false, blocked: true },
        { id: "ozel", installed: true, blocked: false }
      ]
    });
    expect(o.agents).toEqual({ total: 3, running: 1, asking: 1, idle: 1, error: 0 });
    expect(o.questions).toBe(1);
    expect(o.events.map((e) => e.id)).toEqual([3, 1]);
    expect(o.engines).toEqual({ installed: 1, total: 2, known: true });
  });
});

describe("OverviewView (sade pano)", () => {
  const NOW = Date.now();
  const live: FlowEvent[] = [
    { id: 1, at: NOW - 2 * 3_600_000, workspaceId: "w1", kind: "started", paneId: "a", name: "Ayşe", detail: "" },
    { id: 2, at: NOW - 10 * 60_000, workspaceId: "w1", kind: "started", paneId: "a", name: "Ayşe", detail: "" },
    { id: 3, at: NOW - 5 * 60_000, workspaceId: "w1", kind: "finished", paneId: "a", name: "Ayşe", detail: "" },
    { id: 4, at: NOW - 60_000, workspaceId: "w2", kind: "started", paneId: "z", name: "Başka", detail: "" }
  ];
  let commands: TerminalCommands;

  beforeEach(() => {
    (window as unknown as { api: unknown }).api = {
      changesState: vi.fn(async () => ({ workspaceId: "w1", repo: "notRepo", checkpoints: [], expired: [] })),
      onChangesChanged: vi.fn(() => () => {})
    };
    commands = { setWorkspaceView: vi.fn(), revealPane: vi.fn() } as unknown as TerminalCommands;
  });
  afterEach(cleanup);

  async function draw(language: "tr" | "en" = "tr") {
    const workspace = ws();
    const store: TerminalStoreValue = {
      state: { ...initialTerminalState, phase: "ready", visible: true, workspaces: [workspace], activeWorkspaceId: "w1" },
      commands,
      defaultKind: "cmd",
      defaultCwd: "C:\\a",
      agentCwd: "C:\\a",
      setupRuns: {}
    };
    const status: AgentStatusValue = { statuses, engines: null, now: 0, answer: async () => ({ ok: false, reason: "noAgent" }) };
    render(
      <LanguageProvider language={language}>
        <TerminalStoreContext.Provider value={store}>
          <AgentStatusContext.Provider value={status}>
            <FlowContext.Provider value={{ ...EMPTY_FLOW, events: live, record: () => {} }}>
              <OverviewView workspace={workspace} />
            </FlowContext.Provider>
          </AgentStatusContext.Provider>
        </TerminalStoreContext.Provider>
      </LanguageProvider>
    );
    await act(async () => {
      for (let i = 0; i < 4; i++) await Promise.resolve();
    });
  }

  it("ekip adı ve ajan durumu kartı; ofis görünümüne git", async () => {
    await draw();
    expect(screen.getByText("Satış")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Ajan durumu" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ajan durumu — aç" }));
    expect(commands.setWorkspaceView).toHaveBeenLastCalledWith("w1", "office");
  });

  it("motorlar sağlık satırı araçlar görünümünü açıyor", async () => {
    await draw();
    fireEvent.click(screen.getByRole("button", { name: "Motorlar — aç" }));
    expect(commands.setWorkspaceView).toHaveBeenLastCalledWith("w1", "tools");
  });

  it("son olaylar: bu ekibin olayları; başka ekip gösterilmiyor", async () => {
    await draw();
    expect(screen.getByRole("region", { name: "Son olaylar" })).toBeTruthy();
    expect(screen.queryByText("Başka")).toBeNull();
  });

  it("dikkat gerektiriyor kartı: soru soran ajan uyarıda", async () => {
    await draw();
    expect(screen.getByRole("region", { name: "Dikkat gerektiriyor" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Mehmet — terminali aç" }).length).toBeGreaterThan(0);
  });

  it("ajan listesi — ada tıklayınca bölme açılıyor", async () => {
    await draw();
    fireEvent.click(screen.getAllByRole("button", { name: "Ayşe — terminali aç" })[0]);
    expect(commands.revealPane).toHaveBeenCalledWith("a");
  });

  it("İngilizce arayüz render oluyor", async () => {
    await draw("en");
    expect(screen.getByRole("region", { name: "Agent status" })).toBeTruthy();
  });
});

