// Kullanıcı bildirimi (2026-12): "bazı kişilerde axet code sessions dosyası
// olmuyor o zaman uygulama hata alıyor". Varsayılan çalışma klasörü
// `Belgeler\aXet Code Sessions` hiç oluşturulmamış makinede `spawn` yok olan
// cwd yüzünden ENOENT veriyordu (Node bunu komut bulunamadı gibi raporlar).
import { existsSync, mkdtempSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({ app: { getPath: () => "", getAppPath: () => "" } }));
vi.mock("../app-electron/main/i18n", () => ({ mt: (k: string) => k }));
vi.mock("../app-electron/main/axetCodeVersion", () => ({ noteUpdateLine: vi.fn(), axetCodeVersion: () => null, compareVersions: () => 0 }));

const { spawnAxetSafely } = await import("../app-electron/main/axetHeadless");

describe("spawnAxetSafely çalışma klasörü", () => {
  it("cwd yoksa oluşturup süreci başlatıyor (ENOENT yok)", async () => {
    const cwd = path.join(mkdtempSync(path.join(os.tmpdir(), "cwd-")), "aXet Code Sessions");
    expect(existsSync(cwd)).toBe(false);
    const child = spawnAxetSafely(process.execPath, ["-e", "process.exit(0)"], { cwd, env: process.env });
    const result = await new Promise<string>((resolve) => {
      child.on("error", (e: Error) => resolve(`error:${e.message}`));
      child.on("close", (code: number | null) => resolve(`exit:${code}`));
    });
    expect(result).toBe("exit:0");
    expect(existsSync(cwd)).toBe(true);
  }, 15_000);
});
