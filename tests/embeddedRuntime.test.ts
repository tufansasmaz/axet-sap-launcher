// Yol çözümleyici birim testleri — embeddedRuntime.ts
//
// getEmbeddedRfcRuntime() ve getEmbeddedGuiScriptRuntime() üç senaryoyu
// destekliyor:
//   1. python-runtime (tercih edilen, birleşik)
//   2. rfc-runtime / guiscript-runtime (geriye uyumluluk)
//   3. Hiçbiri yok → null
//
// Electron `app` nesnesi Vitest ortamında yok; değiştirilebilir mock state
// ile ikame ediliyor (vi.mock içinde closure üzerinden erişim).

import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import path from "node:path";

// ---------------------------------------------------------------------------
// Değiştirilebilir mock state — testler arasında güncellenir
// ---------------------------------------------------------------------------
const electronState = {
  isPackaged: false as boolean,
  appPath: "/fake/app",
  resourcesPath: "/fake/resources-packaged"
};

vi.mock("electron", () => ({
  app: {
    get isPackaged() { return electronState.isPackaged; },
    getAppPath: () => electronState.appPath,
    get resourcesPath() { return electronState.resourcesPath; }
  }
}));

// ---------------------------------------------------------------------------
// fs.existsSync mock — hangi dosyaların "var" göründüğünü kontrol ediyoruz
// ---------------------------------------------------------------------------
// vitest 2.x: vi.fn<Args, Return> yerine vi.fn<Fn>
const existsMock = vi.fn<(p: string) => boolean>(() => false);
vi.mock("node:fs", async (importOriginal) => {
  const actual = await importOriginal<typeof import("node:fs")>();
  return { ...actual, existsSync: (p: string) => existsMock(p) };
});

// ---------------------------------------------------------------------------
// Yardımcı: normalize karşılaştırmalar için (Windows/Unix uyumu)
// ---------------------------------------------------------------------------
const norm = (p: string) => path.normalize(p);

// embeddedRuntime.ts'in test öncesi temiz import alması gerekiyor.
// Modülü doğrudan import ediyoruz — vi.mock() callları zaten üstte.
import { getEmbeddedRfcRuntime, getEmbeddedGuiScriptRuntime } from "../app-electron/main/embeddedRuntime";

describe("getEmbeddedRfcRuntime", () => {
  beforeEach(() => {
    existsMock.mockReturnValue(false);
    electronState.isPackaged = false;
    electronState.appPath = "/fake/app";
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("python-runtime varsa onu döner (birleşik, tercih edilen)", () => {
    const root = path.join("/fake/app", "resources", "python-runtime");
    existsMock.mockImplementation((p) => {
      const n = norm(p);
      return (
        n === norm(path.join(root, "python", "python.exe")) ||
        n === norm(path.join(root, "sdk", "lib", "sapnwrfc.dll"))
      );
    });

    const result = getEmbeddedRfcRuntime();
    expect(result).not.toBeNull();
    expect(norm(result!.pythonPath)).toBe(norm(path.join(root, "python", "python.exe")));
    expect(norm(result!.sapnwrfcHome)).toBe(norm(path.join(root, "sdk")));
  });

  it("python-runtime yoksa rfc-runtime'a düşer (geriye uyumluluk)", () => {
    const root = path.join("/fake/app", "resources", "rfc-runtime");
    existsMock.mockImplementation((p) => {
      const n = norm(p);
      return (
        n === norm(path.join(root, "python", "python.exe")) ||
        n === norm(path.join(root, "sdk", "lib", "sapnwrfc.dll"))
      );
    });

    const result = getEmbeddedRfcRuntime();
    expect(result).not.toBeNull();
    expect(norm(result!.pythonPath)).toBe(norm(path.join(root, "python", "python.exe")));
    expect(norm(result!.sapnwrfcHome)).toBe(norm(path.join(root, "sdk")));
  });

  it("python-runtime var ama SDK DLL eksikse rfc-runtime'a düşer", () => {
    const unifiedRoot = path.join("/fake/app", "resources", "python-runtime");
    const rfcRoot = path.join("/fake/app", "resources", "rfc-runtime");
    existsMock.mockImplementation((p) => {
      const n = norm(p);
      // python-runtime: python.exe VAR, sapnwrfc.dll YOK
      if (n === norm(path.join(unifiedRoot, "python", "python.exe"))) return true;
      // rfc-runtime: ikisi de var
      if (n === norm(path.join(rfcRoot, "python", "python.exe"))) return true;
      if (n === norm(path.join(rfcRoot, "sdk", "lib", "sapnwrfc.dll"))) return true;
      return false;
    });

    const result = getEmbeddedRfcRuntime();
    expect(result).not.toBeNull();
    expect(norm(result!.pythonPath)).toBe(norm(path.join(rfcRoot, "python", "python.exe")));
  });

  it("hiçbir runtime yoksa null döner", () => {
    existsMock.mockReturnValue(false);
    expect(getEmbeddedRfcRuntime()).toBeNull();
  });

  it("app.isPackaged=true olduğunda process.resourcesPath kullanılır", () => {
    // process.resourcesPath Electron'a özgü; test ortamında undefined olabilir.
    // Geçici olarak sabit bir değer atıyoruz.
    const pkgResources = "/pkg/resources";
    Object.defineProperty(process, "resourcesPath", { value: pkgResources, configurable: true, writable: true });
    try {
      electronState.isPackaged = true;
      existsMock.mockReturnValue(false);

      getEmbeddedRfcRuntime(); // null; ama kontrol edilen yollar önemli

      const checked = existsMock.mock.calls.map((args) => norm(args[0]));
      // python-runtime python.exe kontrol edildi mi?
      expect(checked).toContain(
        norm(path.join(pkgResources, "python-runtime", "python", "python.exe"))
      );
      // rfc-runtime python.exe de kontrol edildi mi (fallback)?
      expect(checked).toContain(
        norm(path.join(pkgResources, "rfc-runtime", "python", "python.exe"))
      );
    } finally {
      Object.defineProperty(process, "resourcesPath", { value: undefined, configurable: true, writable: true });
      electronState.isPackaged = false;
    }
  });
});

describe("getEmbeddedGuiScriptRuntime", () => {
  beforeEach(() => {
    existsMock.mockReturnValue(false);
    electronState.isPackaged = false;
    electronState.appPath = "/fake/app";
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("python-runtime ve bridge betiği varsa birleşik runtime kullanılır", () => {
    const unifiedRoot = path.join("/fake/app", "resources", "python-runtime");
    const bridgeScript = path.join(
      "/fake/app", "resources", "sap-gui-scripting", "sap_gui_scripting_bridge.py"
    );
    existsMock.mockImplementation((p) => {
      const n = norm(p);
      return (
        n === norm(bridgeScript) ||
        n === norm(path.join(unifiedRoot, "python", "python.exe"))
      );
    });

    const result = getEmbeddedGuiScriptRuntime();
    expect(result).not.toBeNull();
    expect(norm(result!.pythonPath)).toBe(norm(path.join(unifiedRoot, "python", "python.exe")));
    expect(norm(result!.bridgeScriptPath)).toBe(norm(bridgeScript));
  });

  it("python-runtime yoksa guiscript-runtime'a düşer (geriye uyumluluk)", () => {
    const guiRoot = path.join("/fake/app", "resources", "guiscript-runtime");
    const bridgeScript = path.join(
      "/fake/app", "resources", "sap-gui-scripting", "sap_gui_scripting_bridge.py"
    );
    existsMock.mockImplementation((p) => {
      const n = norm(p);
      return (
        n === norm(bridgeScript) ||
        n === norm(path.join(guiRoot, "python", "python.exe"))
      );
    });

    const result = getEmbeddedGuiScriptRuntime();
    expect(result).not.toBeNull();
    expect(norm(result!.pythonPath)).toBe(norm(path.join(guiRoot, "python", "python.exe")));
  });

  it("bridge betiği yoksa null döner (python-runtime de olsa)", () => {
    const unifiedRoot = path.join("/fake/app", "resources", "python-runtime");
    existsMock.mockImplementation((p) =>
      norm(p) === norm(path.join(unifiedRoot, "python", "python.exe"))
    );
    expect(getEmbeddedGuiScriptRuntime()).toBeNull();
  });

  it("bridge betiği var ama python yok → null", () => {
    const bridgeScript = path.join(
      "/fake/app", "resources", "sap-gui-scripting", "sap_gui_scripting_bridge.py"
    );
    existsMock.mockImplementation((p) => norm(p) === norm(bridgeScript));
    expect(getEmbeddedGuiScriptRuntime()).toBeNull();
  });
});
