// manualSystems.ts — atomik yazma + bozuk dosya yedeği (Madde 1, TDD).
// Önce başarısız çalışacak, düzeltmeden sonra geçecek.

import { mkdtempSync, readFileSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

let userData = "";

vi.mock("electron", () => ({
  app: { getPath: () => userData }
}));

const FILE = () => path.join(userData, "manual-systems.json");

// Her test için temiz userData.
beforeEach(() => {
  userData = mkdtempSync(path.join(tmpdir(), "msa-"));
  vi.resetModules();
});
afterEach(() => {
  rmSync(userData, { recursive: true, force: true });
});

async function getModule() {
  return import("../app-electron/main/manualSystems");
}

describe("manualSystems atomik yazma + bozuk yedek", () => {
  it("dosya yokken loadManualSystems boş liste döner", async () => {
    const { loadManualSystems } = await getModule();
    expect(loadManualSystems()).toEqual([]);
  });

  it("bozuk JSON: loadManualSystems boş döner, üzerine yazmaz", async () => {
    writeFileSync(FILE(), "bozuk{{{JSON", "utf-8");
    const { loadManualSystems } = await getModule();
    const result = loadManualSystems();
    expect(result).toEqual([]);
    // Bozuk dosya olduğu gibi kalmış olmalı (üzerine yazılmadı)
    expect(readFileSync(FILE(), "utf-8")).toBe("bozuk{{{JSON");
  });

  it("bozuk JSON: addManualSystem bozuk dosyayı yedekler", async () => {
    writeFileSync(FILE(), "bozuk{{{JSON", "utf-8");
    const { addManualSystem } = await getModule();
    addManualSystem({ name: "Test", systemId: "T01", type: "onprem", host: "10.0.0.1", diagPort: 3200, adtUrl: null });
    // Yedek dosyası oluşturulmuş olmalı
    const files = require("node:fs").readdirSync(userData) as string[];
    const hasBackup = files.some((f: string) => f.includes("manual-systems.json.bozuk-"));
    expect(hasBackup).toBe(true);
  });

  it("bozuk JSON: addManualSystem yedekten sonra yeni sistemi yazar, liste tek eleman", async () => {
    writeFileSync(FILE(), "bozuk{{{JSON", "utf-8");
    const { addManualSystem, loadManualSystems } = await getModule();
    addManualSystem({ name: "Test", systemId: "T01", type: "onprem", host: "10.0.0.1", diagPort: 3200, adtUrl: null });
    const loaded = loadManualSystems();
    expect(loaded).toHaveLength(1);
    expect(loaded[0].systemId).toBe("T01");
  });

  it("normal akış: eklenen sistem okunabilir", async () => {
    const { addManualSystem, loadManualSystems } = await getModule();
    addManualSystem({ name: "Dev", systemId: "D01", type: "onprem", host: "10.0.0.1", diagPort: 3200, adtUrl: null });
    const list = loadManualSystems();
    expect(list).toHaveLength(1);
    expect(list[0].systemId).toBe("D01");
  });

  it("normal akış: geçici .tmp dosyası kalmaz", async () => {
    const { addManualSystem } = await getModule();
    addManualSystem({ name: "Dev", systemId: "D01", type: "onprem", host: "10.0.0.1", diagPort: 3200, adtUrl: null });
    const files = require("node:fs").readdirSync(userData) as string[];
    const tmpFiles = files.filter((f: string) => f.endsWith(".tmp"));
    expect(tmpFiles).toHaveLength(0);
  });

  it("removeManualSystem: silinen sistem bir daha görünmez", async () => {
    const { addManualSystem, removeManualSystem, loadManualSystems } = await getModule();
    const s = addManualSystem({ name: "Dev", systemId: "D01", type: "onprem", host: "10.0.0.1", diagPort: 3200, adtUrl: null });
    removeManualSystem(s.id);
    expect(loadManualSystems()).toHaveLength(0);
  });

  it("bozuk JSON: loadManualSystems ardından saveManualSystems (addManualSystem üzerinden) üzerine YAZMIYOR — yedekliyor", async () => {
    writeFileSync(FILE(), "bozuk{{{JSON", "utf-8");
    const { addManualSystem } = await getModule();
    addManualSystem({ name: "Dev", systemId: "D01", type: "onprem", host: "10.0.0.1", diagPort: 3200, adtUrl: null });
    // Orijinal bozuk dosya ya yedekte ya kaybolmuş; ana dosya geçerli JSON olmalı
    const content = readFileSync(FILE(), "utf-8");
    expect(() => JSON.parse(content)).not.toThrow();
  });
});
