// Uygulamalar ekranının taslak turu: SAP erişimi KAPALI ortamla çalışmalı
// (yazma sunucusunun adresi ve jetonu axet-code sürecine hiç verilmiyor).
import { EventEmitter } from "node:events";
import { describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({ app: { getPath: () => "", getAppPath: () => "" } }));
vi.mock("../app-electron/main/i18n", () => ({ mt: (k: string) => k }));
vi.mock("../app-electron/main/axetCodeVersion", () => ({
  noteUpdateLine: vi.fn(),
  axetCodeVersion: () => null,
  compareVersions: () => 0
}));

const { startHeadlessTurn } = await import("../app-electron/main/axetHeadless");
const { stripAdtEnv } = await import("../app-electron/main/sapSystems");

class FakeChild extends EventEmitter {
  pid = 1;
  stdout = new EventEmitter();
  stderr = new EventEmitter();
  stdin = { write: () => true, end: () => undefined, on: () => undefined };
}

function harness() {
  const spawned: { env: NodeJS.ProcessEnv }[] = [];
  const killed: unknown[] = [];
  const child = new FakeChild();
  const deps = {
    spawn: (_cmd: string, _args: string[], opts: { cwd: string; env: NodeJS.ProcessEnv }) => {
      spawned.push({ env: opts.env });
      return child as never;
    },
    env: () => ({
      PATH: "x",
      ABAP_HTTP_TOKEN: "jeton-yer-tutucu",
      ABAP_HTTP_URL: "http://127.0.0.1:8787",
      ABAP_HTTP_PORT: "8787"
    }),
    dbPath: () => null,
    readMessages: () => [],
    readProgress: () => ({ todos: [], contextTokens: 0, contextLimit: 1 }),
    killTree: (c: unknown) => {
      killed.push(c);
    },
    now: () => Date.now(),
    pollMs: 5,
    progressMs: 1000,
    silenceMs: 60_000,
    hardCapMs: 60_000
  };
  const base = {
    cwd: "C:/p",
    model: null,
    prompt: "x",
    resumeId: null,
    useConnectors: false,
    onSessionId: () => {},
    onChunk: () => {},
    onActivity: () => {},
    onProgress: () => {}
  };
  return { spawned, killed, deps, base, child };
}

describe("stripAdtEnv", () => {
  it("ADT adresi, portu ve jetonu siliniyor; gerisi kalıyor", () => {
    const env = stripAdtEnv({ PATH: "x", ABAP_HTTP_TOKEN: "t", ABAP_HTTP_URL: "u", ABAP_HTTP_PORT: "p" });
    expect(env).toEqual({ PATH: "x" });
  });
});

describe("startHeadlessTurn sapAccess", () => {
  it("varsayılan: ortam olduğu gibi (sohbetle aynı)", () => {
    const h = harness();
    const turn = startHeadlessTurn(h.base, h.deps as never);
    expect(h.spawned[0].env.ABAP_HTTP_TOKEN).toBe("jeton-yer-tutucu");
    turn.cancel();
  });

  it("sapAccess none: ADT jetonu/adresi sürece GİTMİYOR", () => {
    const h = harness();
    const turn = startHeadlessTurn({ ...h.base, sapAccess: "none" }, h.deps as never);
    const env = h.spawned[0].env;
    expect(env.ABAP_HTTP_TOKEN).toBeUndefined();
    expect(env.ABAP_HTTP_URL).toBeUndefined();
    expect(env.ABAP_HTTP_PORT).toBeUndefined();
    expect(env.PATH).toBe("x");
    turn.cancel();
  });

  it("sapAccess none: önceden ısıtılmış (tam ortamlı) süreç kullanılmıyor, kapatılıyor", () => {
    const h = harness();
    const warm = new FakeChild();
    const turn = startHeadlessTurn({ ...h.base, sapAccess: "none", prewarmed: warm as never }, h.deps as never);
    expect(h.spawned).toHaveLength(1);
    expect(h.killed).toContain(warm);
    turn.cancel();
  });
});
