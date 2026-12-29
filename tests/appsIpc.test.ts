// Uygulamalar ekranının ana süreç kanalı: yetenek uygunluğu ve tur isteğinin
// doğrulanması. Tur çalıştırıcı (sendChatMessage) sahte.
import { describe, expect, it, vi } from "vitest";
import { registerAppsIpc, skillAvailability, validateRunRequest, type AppsIpcDeps } from "../app-electron/main/appsIpc";

class FakeIpc {
  handlers = new Map<string, (event: unknown, ...args: unknown[]) => unknown>();
  handle(channel: string, fn: (event: unknown, ...args: unknown[]) => unknown) {
    this.handlers.set(channel, fn);
  }
  invoke(channel: string, ...args: unknown[]) {
    const fn = this.handlers.get(channel);
    if (!fn) throw new Error(channel);
    return fn({}, ...args);
  }
}

function setup(over: Partial<AppsIpcDeps> = {}) {
  const ipc = new FakeIpc();
  const sent: unknown[][] = [];
  const send = vi.fn(async () => ({ ok: true, text: "bitti" }));
  const deps: AppsIpcDeps = {
    send: send as never,
    loadConfig: () => ({ skillProfile: "technical-consultant", globalSkillOverrides: {} }) as never,
    isPathAllowed: (_c, p) => p.startsWith("C:/izinli"),
    ...over
  };
  registerAppsIpc(ipc as never, () => ({ webContents: { send: (...a: unknown[]) => sent.push(a) } }) as never, deps);
  return { ipc, send, sent };
}

describe("skillAvailability", () => {
  it("modül danışmanı: sap-adt rolde yok; ortak yetenek var", () => {
    const r = skillAvailability("module-consultant", {}, ["sap-adt", "fs-generator", "yok-boyle"]);
    expect(r.skills["sap-adt"]).toEqual({ known: true, inRole: false, enabled: false });
    expect(r.skills["fs-generator"]).toEqual({ known: true, inRole: true, enabled: true });
    expect(r.skills["yok-boyle"]).toEqual({ known: false, inRole: false, enabled: false });
  });

  it("teknik danışman: sap-adt var; kullanıcı kapattıysa enabled false", () => {
    const r = skillAvailability("technical-consultant", { "fs-generator": false }, ["sap-adt", "fs-generator"]);
    expect(r.skills["sap-adt"].inRole).toBe(true);
    expect(r.skills["fs-generator"]).toEqual({ known: true, inRole: true, enabled: false });
  });

  it("rol seçilmemiş: hiçbir şey rolde değil", () => {
    const r = skillAvailability(null, {}, ["fs-generator"]);
    expect(r.profile).toBeNull();
    expect(r.skills["fs-generator"].inRole).toBe(false);
  });
});

describe("validateRunRequest", () => {
  const ok = { requestId: "r1", chatId: "app-abc", cwd: "C:/izinli/p", prompt: "istem", opts: { sapAccess: "none" } };
  const allowed = (p: string) => p.startsWith("C:/izinli");
  it("geçerli istek", () => {
    expect(validateRunRequest(ok, allowed)).toBeNull();
  });
  it("izinli kök dışındaki klasör reddediliyor", () => {
    expect(validateRunRequest({ ...ok, cwd: "C:/Windows" }, allowed)).toBe("cwd");
  });
  it("sohbet kimliği app- ile başlamalı", () => {
    expect(validateRunRequest({ ...ok, chatId: "chat-1" }, allowed)).toBe("chatId");
  });
  it("bilinmeyen sapAccess reddediliyor", () => {
    expect(validateRunRequest({ ...ok, opts: { sapAccess: "write" } }, allowed)).toBe("opts");
  });
  it("boş istem reddediliyor", () => {
    expect(validateRunRequest({ ...ok, prompt: "" }, allowed)).toBe("prompt");
  });
});

describe("apps:run", () => {
  it("geçerli istek sendChatMessage'a sapAccess ve kapalı bağlayıcıyla gidiyor; olaylar apps: kanallarında", async () => {
    const { ipc, send, sent } = setup({
      send: vi.fn(async (_r, _c, _cwd, _m, _h, _msg, onChunk?: (t: string) => void) => {
        onChunk?.("parça");
        return { ok: true, text: "parça" };
      }) as never
    });
    const r = await ipc.invoke("apps:run", "r1", "app-1", "C:/izinli/p", "istem", { sapAccess: "none" });
    expect(r).toEqual({ ok: true, text: "parça" });
    expect(sent).toEqual([["apps:chunk", "r1", "parça"]]);
    void send;
  });

  it("geçersiz istek çalıştırılmıyor", async () => {
    const { ipc, send } = setup();
    const r = (await ipc.invoke("apps:run", "r1", "app-1", "C:/Windows", "istem", { sapAccess: "none" })) as { ok: boolean };
    expect(r.ok).toBe(false);
    expect(send).not.toHaveBeenCalled();
  });

  it("sendChatMessage son argümanı: sapAccess ve useConnectors false", async () => {
    const { ipc, send } = setup();
    await ipc.invoke("apps:run", "r1", "app-1", "C:/izinli/p", "istem", { sapAccess: "default" });
    const args = send.mock.calls[0] as unknown[];
    expect(args[10]).toEqual({ sapAccess: "default", useConnectors: false });
    expect(args[3]).toBeNull();
    expect(args[4]).toEqual([]);
  });
});

describe("apps:skillAvailability", () => {
  it("rolü config'ten okuyor", async () => {
    const { ipc } = setup();
    const r = (await ipc.invoke("apps:skillAvailability", ["sap-adt"])) as { profile: string; skills: Record<string, { inRole: boolean }> };
    expect(r.profile).toBe("technical-consultant");
    expect(r.skills["sap-adt"].inRole).toBe(true);
  });
});
