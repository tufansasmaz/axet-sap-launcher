// Uygulamalar turu sohbet köprüsünden (sendChatMessage) geçiyor; taslak
// turunda `sapAccess: "none"` her alt tura (soru cevabı dahil) taşınmalı.
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { HeadlessTurnArgs, HeadlessTurnResult } from "../app-electron/main/axetHeadless";

const h = vi.hoisted(() => ({ connectors: true }));

vi.mock("electron", () => ({ app: { getPath: () => "", getAppPath: () => "" } }));
vi.mock("../app-electron/main/i18n", () => ({ mt: (k: string) => k }));
vi.mock("../app-electron/main/appLog", () => ({ appLog: () => {} }));
vi.mock("../app-electron/main/activeContext", () => ({ buildContextPreamble: () => "" }));
vi.mock("../app-electron/main/connectorPolicy", () => ({ shouldUseConnectors: () => h.connectors }));
vi.mock("../app-electron/main/connectorHealth", () => ({ connectorGuidance: () => "" }));
vi.mock("../app-electron/main/axetCodeVersion", () => ({
  axetBinaryStatus: async () => ({ kind: "ok", version: "1.6.1" }),
  axetBinaryMessage: () => null
}));
vi.mock("../app-electron/main/axetSessionBinding", () => ({
  readBinding: () => null,
  writeBinding: () => {},
  clearBinding: () => {}
}));
vi.mock("../app-electron/main/axetSessionDb", () => ({
  resolveSessionDb: () => null,
  sessionHasUnansweredToolCall: () => false,
  sessionTitle: () => "baslik",
  readMessagesSince: () => []
}));

const chat = await import("../app-electron/main/axetChat");

const calls: HeadlessTurnArgs[] = [];
const base: HeadlessTurnResult = {
  ok: true,
  text: "",
  sessionId: "S1",
  cancelled: false,
  timedOut: false,
  spawnFailed: false,
  toolCount: 0,
  ask: null,
  failure: null
};

beforeEach(() => {
  calls.length = 0;
  h.connectors = true;
});

describe("sendChatMessage opts", () => {
  it("sapAccess none: tura geçiyor, bağlayıcılar kapalı, istemde SAP kapalı notu", async () => {
    chat.__setTurnStarter(((args: HeadlessTurnArgs) => {
      calls.push(args);
      return { done: Promise.resolve({ ...base, text: "tamam" }), cancel: () => {} };
    }) as never);
    const r = await chat.sendChatMessage("r1", "app-1", "C:/p", null, [], "taslak üret", undefined, undefined, undefined, null, {
      sapAccess: "none",
      useConnectors: false
    });
    expect(r.ok).toBe(true);
    expect(calls).toHaveLength(1);
    expect(calls[0].sapAccess).toBe("none");
    expect(calls[0].useConnectors).toBe(false);
    expect(calls[0].prewarmed).toBeUndefined();
    expect(calls[0].prompt).toContain("SAP erişimi KAPALI");
  });

  it("soru cevabından sonraki alt tur da sapAccess none", async () => {
    let n = 0;
    chat.__setTurnStarter(((args: HeadlessTurnArgs) => {
      calls.push(args);
      n += 1;
      const r =
        n === 1
          ? { ...base, text: "Hangisi?\n```secenekler\n- A\n- B\n```" }
          : { ...base, text: "bitti" };
      return { done: Promise.resolve(r), cancel: () => {} };
    }) as never);
    const pending = chat.sendChatMessage(
      "r2",
      "app-2",
      "C:/p",
      null,
      [],
      "taslak",
      undefined,
      (a) => {
        if (a.phase === "askUser") setTimeout(() => chat.answerChatQuestion("r2", 0), 0);
      },
      undefined,
      null,
      { sapAccess: "none", useConnectors: false }
    );
    const r = await pending;
    expect(r.ok).toBe(true);
    expect(calls).toHaveLength(2);
    expect(calls.every((c) => c.sapAccess === "none")).toBe(true);
  });

  it("opts yok: sohbet davranışı (sapAccess yok, bağlayıcı kararı politikadan)", async () => {
    chat.__setTurnStarter(((args: HeadlessTurnArgs) => {
      calls.push(args);
      return { done: Promise.resolve({ ...base, text: "ok" }), cancel: () => {} };
    }) as never);
    await chat.sendChatMessage("r3", "chat-3", "C:/p", null, [], "merhaba");
    expect(calls[0].sapAccess).toBeUndefined();
    expect(calls[0].useConnectors).toBe(true);
    expect(calls[0].prompt).not.toContain("SAP erişimi KAPALI");
  });
});
