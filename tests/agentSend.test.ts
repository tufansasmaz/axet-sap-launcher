// H8: Akis mesaj kutusu kapi denetimi — IPC yolundaki gonderimler
// kapidan gecmeli; rol enjeksiyonu (onEngineReady) gibi dogrudan cagrılar
// agentSender'dan degil agentMonitor.sendPrompt'tan giduyor, etkilenmez.
import { describe, expect, it, vi } from "vitest";
import { createAgentSender, type AgentSenderDeps } from "../app-electron/main/agentSend";
import type { GateResult } from "../app-electron/main/agentGate";

function harness(opts: { gate?: () => GateResult } = {}) {
  const settled: ((o: "sent" | "aborted") => void)[] = [];
  const deps: AgentSenderDeps = {
    workspace: vi.fn(() => true),
    sendPrompt: vi.fn((_paneId, _text, onSettled) => {
      if (onSettled) settled.push(onSettled);
      return "ok" as const;
    }),
    log: vi.fn(),
    ...(opts.gate ? { gate: vi.fn(opts.gate) } : {})
  };
  const sender = createAgentSender(deps);
  // Bekleyen tum settled cagrilarini bitirir (sent)
  const flush = () => { for (const fn of settled.splice(0)) fn("sent"); };
  return { deps, sender, flush };
}

describe("H8: agentSender kapi denetimi", () => {
  it("gate tanimlanmamissa sendPrompt cagrilir", async () => {
    const h = harness();
    const p = h.sender.send("ws1", "p1", "gorev");
    h.flush();
    expect(await p).toEqual({ ok: true });
    expect(h.deps.sendPrompt).toHaveBeenCalledOnce();
  });

  it("gate ok ise sendPrompt cagrilir", async () => {
    const h = harness({ gate: () => "ok" });
    const p = h.sender.send("ws1", "p1", "gorev");
    h.flush();
    expect(await p).toEqual({ ok: true });
    expect(h.deps.sendPrompt).toHaveBeenCalledOnce();
  });

  it("gate cooldown ise busy doner, sendPrompt cagrilmaz", async () => {
    const h = harness({ gate: () => "cooldown" });
    expect(await h.sender.send("ws1", "p1", "gorev")).toEqual({ ok: false, reason: "busy" });
    expect(h.deps.sendPrompt).not.toHaveBeenCalled();
  });

  it("gate full ise busy doner, sendPrompt cagrilmaz", async () => {
    const h = harness({ gate: () => "full" });
    expect(await h.sender.send("ws1", "p1", "gorev")).toEqual({ ok: false, reason: "busy" });
    expect(h.deps.sendPrompt).not.toHaveBeenCalled();
  });

  it("gecersiz girdi oncesi kapi kontrol edilmez (erken red)", async () => {
    // Gecersiz paneId: kapi cagrilmamali
    const h = harness({ gate: () => "full" });
    const result = await h.sender.send("ws1", "p!!!invalid", "gorev");
    expect(result).toEqual({ ok: false, reason: "invalid" });
    expect(h.deps.gate).not.toHaveBeenCalled();
  });
});
