import { app } from "electron";
import { existsSync } from "node:fs";
import path from "node:path";

// SAP NW RFC SDK (lisanslı SAP indirmesi) + pyrfc + pywin32 + PIL + saf bir
// Python 3.12 runtime'ı `resources/python-runtime/{python,sdk}` altına gömülü
// olarak paketleniyor (bkz. package.json build.extraResources). Bu TEK runtime
// hem RFC bridge (pyrfc) hem de SAP GUI Scripting bridge (pywin32) için yeterli
// — iki ayrı Python kopyasının yerini alarak kurulum paketini ~45-50 MB
// küçültüyor.
//
// Geriye uyumluluk (geçiş): `resources/python-runtime` yoksa eski
// `resources/rfc-runtime` ve `resources/guiscript-runtime` yollarına
// düşülüyor. Build makinesi her iki konfigürasyonu da destekliyor.
//
// `resources/python-runtime` build/merge-python-runtime.cjs betiğiyle
// üretilir (bkz. build/); repoya commit edilmez (.gitignore).

export interface EmbeddedRfcRuntime {
  pythonPath: string;
  sapnwrfcHome: string;
}

export interface EmbeddedGuiScriptRuntime {
  pythonPath: string;
  bridgeScriptPath: string;
}

/** Paketli ya da geliştirme ağacındaki `resources/` kökü. */
function resourcesRoot(): string {
  return app.isPackaged ? process.resourcesPath : path.join(app.getAppPath(), "resources");
}

/** Birleşik `python-runtime` kökü; henüz yoksa null. */
function pythonRuntimeRoot(): string | null {
  const root = path.join(resourcesRoot(), "python-runtime");
  return existsSync(path.join(root, "python", "python.exe")) ? root : null;
}

/** Eski ayrık `rfc-runtime` kökü; geriye uyumluluk için. */
function rfcRuntimeRoot(): string {
  return path.join(resourcesRoot(), "rfc-runtime");
}

/** Eski ayrık `guiscript-runtime` kökü; geriye uyumluluk için. */
function guiScriptRuntimeRoot(): string {
  return path.join(resourcesRoot(), "guiscript-runtime");
}

function guiScriptBridgeRoot(): string {
  return path.join(resourcesRoot(), "sap-gui-scripting");
}

/**
 * Gömülü RFC runtime'ı döner.
 * Öncelik: `python-runtime` → `rfc-runtime` (geriye uyumluluk).
 * İkisi de yoksa `null` (paket bozuk/eksik); çağıran sessizce "py"'a düşer.
 */
export function getEmbeddedRfcRuntime(): EmbeddedRfcRuntime | null {
  // 1. Birleşik runtime (tercih edilen)
  const unified = pythonRuntimeRoot();
  if (unified) {
    const pythonPath = path.join(unified, "python", "python.exe");
    const sapnwrfcHome = path.join(unified, "sdk");
    if (existsSync(path.join(sapnwrfcHome, "lib", "sapnwrfc.dll"))) {
      return { pythonPath, sapnwrfcHome };
    }
  }

  // 2. Eski ayrık RFC runtime (geriye uyumluluk)
  const root = rfcRuntimeRoot();
  const pythonPath = path.join(root, "python", "python.exe");
  const sapnwrfcHome = path.join(root, "sdk");
  if (!existsSync(pythonPath) || !existsSync(path.join(sapnwrfcHome, "lib", "sapnwrfc.dll"))) {
    return null;
  }
  return { pythonPath, sapnwrfcHome };
}

/**
 * Gömülü SAP GUI Scripting runtime'ı döner.
 * Öncelik: `python-runtime` → `guiscript-runtime` (geriye uyumluluk).
 * İkisi de yoksa `null`.
 */
export function getEmbeddedGuiScriptRuntime(): EmbeddedGuiScriptRuntime | null {
  const bridgeScriptPath = path.join(guiScriptBridgeRoot(), "sap_gui_scripting_bridge.py");
  if (!existsSync(bridgeScriptPath)) return null;

  // 1. Birleşik runtime (tercih edilen)
  const unified = pythonRuntimeRoot();
  if (unified) {
    return { pythonPath: path.join(unified, "python", "python.exe"), bridgeScriptPath };
  }

  // 2. Eski ayrık GUI scripting runtime (geriye uyumluluk)
  const pythonPath = path.join(guiScriptRuntimeRoot(), "python", "python.exe");
  if (!existsSync(pythonPath)) return null;
  return { pythonPath, bridgeScriptPath };
}
