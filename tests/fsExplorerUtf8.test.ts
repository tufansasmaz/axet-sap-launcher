// fsExplorer.ts — UTF-8 olmayan dosyada düzenleme kapatma + atomik yazma (Madde 2, TDD).

import { mkdtempSync, writeFileSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({
  app: { getPath: () => "" },
  shell: { openPath: vi.fn(async () => "") }
}));

let tmpDir = "";
beforeEach(() => { tmpDir = mkdtempSync(path.join(tmpdir(), "fsex-")); });
afterEach(() => { rmSync(tmpDir, { recursive: true, force: true }); });

describe("readTextFile — UTF-8 olmayan bayt tespiti", () => {
  it("geçerli UTF-8 dosya okunabilir", async () => {
    const { readTextFile } = await import("../app-electron/main/fsExplorer");
    const file = path.join(tmpDir, "test.txt");
    writeFileSync(file, "Merhaba dünya", "utf-8");
    const result = await readTextFile(file);
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.content).toContain("Merhaba");
  });

  it("Windows-1254 byte (0x9E = ž) içeren dosyada readTextFile ok:false döner", async () => {
    const { readTextFile } = await import("../app-electron/main/fsExplorer");
    const file = path.join(tmpDir, "cp1254.txt");
    // 0x9E Windows-1254'te geçerli ama UTF-8'de geçersiz (lone continuation byte)
    writeFileSync(file, Buffer.from([0x48, 0x65, 0x6c, 0x6c, 0x6f, 0x9e, 0x20, 0x57, 0x6f, 0x72, 0x6c, 0x64]));
    const result = await readTextFile(file);
    // UTF-8 olmayan dosya salt okunur modda gösterilmeli (ok:false veya notUtf8:true)
    if (result.ok) {
      // Eğer ok:true dönüyorsa notUtf8 bayrağı olmalı
      expect((result as { notUtf8?: boolean }).notUtf8).toBe(true);
    } else {
      // ok:false ile döndüyse da kabul
      expect(result.ok).toBe(false);
    }
  });
});

describe("writeTextFile — atomik yazma", () => {
  it("başarılı yazımda .tmp dosyası kalmaz", async () => {
    const { writeTextFile } = await import("../app-electron/main/fsExplorer");
    const file = path.join(tmpDir, "out.txt");
    writeFileSync(file, "mevcut içerik", "utf-8");
    await writeTextFile(file, "yeni içerik");
    // .tmp dosyası kalmamış olmalı
    const files = readFileSync(file, "utf-8");
    expect(files).toBe("yeni içerik");
    const { readdirSync } = await import("node:fs");
    const tmpFiles = readdirSync(tmpDir).filter(f => f.endsWith(".tmp"));
    expect(tmpFiles).toHaveLength(0);
  });

  it("dosya yoksa ve allowCreate=false ise ENOENT hatası döner", async () => {
    const { writeTextFile } = await import("../app-electron/main/fsExplorer");
    const file = path.join(tmpDir, "nonexistent.txt");
    const result = await writeTextFile(file, "içerik");
    expect(result.ok).toBe(false);
  });

  it("dosya yoksa ve allowCreate=true ise yazar", async () => {
    const { writeTextFile } = await import("../app-electron/main/fsExplorer");
    const file = path.join(tmpDir, "new.txt");
    const result = await writeTextFile(file, "içerik", true);
    expect(result.ok).toBe(true);
    expect(readFileSync(file, "utf-8")).toBe("içerik");
  });
});
