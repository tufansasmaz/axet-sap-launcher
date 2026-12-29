#!/usr/bin/env node
/**
 * merge-python-runtime.cjs
 *
 * İki ayrı Python runtime'ını (rfc-runtime + guiscript-runtime) tek bir
 * `python-runtime` klasörüne birleştirir ve duman testlerini çalıştırır.
 *
 * Kullanım (proje kökünden):
 *   node build/merge-python-runtime.cjs
 *
 * Çıktı:
 *   %TEMP%\axet-pr-build\  — geçici derleme klasörü
 *
 * Testler geçerse kullanıcı şu adımı çalıştırır:
 *   xcopy /E /I /Y "%TEMP%\axet-pr-build" "resources\python-runtime"
 *
 * Ön koşullar (build makinesinde kurulu olmalı):
 *   resources/rfc-runtime/python/   — Python 3.12 + pyrfc + python-dotenv
 *   resources/rfc-runtime/sdk/      — SAP NW RFC SDK DLL'leri
 *   resources/guiscript-runtime/python/ — Python 3.12 + pywin32 + pillow
 *
 * Hiçbir gerçek runtime değiştirilmez; birleşim geçici klasörde yapılır.
 */

"use strict";

const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { execFileSync } = require("node:child_process");

// ---------------------------------------------------------------------------
// Yardımcılar
// ---------------------------------------------------------------------------

/** Özyinelemeli kopyalama (xcopy/cp -r alternatifi). Sembolik bağ KOPYALANMAZ. */
function copyDirRecursive(src, dst) {
  if (!fs.existsSync(src)) {
    throw new Error(`Kaynak bulunamadı: ${src}`);
  }
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    const srcPath = path.join(src, entry.name);
    const dstPath = path.join(dst, entry.name);
    if (entry.isDirectory()) {
      copyDirRecursive(srcPath, dstPath);
    } else if (entry.isFile()) {
      fs.copyFileSync(srcPath, dstPath);
    }
    // Sembolik bağlar atlanıyor (her iki runtime da içermiyor)
  }
}

/** Sadece site-packages içindeki belirli paket dizinlerini/dosyalarını kopyalar. */
function copySitePackageEntries(srcSitePackages, dstSitePackages, entries) {
  for (const entry of entries) {
    const src = path.join(srcSitePackages, entry);
    const dst = path.join(dstSitePackages, entry);
    if (!fs.existsSync(src)) {
      console.warn(`  [uyarı] Site-packages öğesi yok, atlanıyor: ${entry}`);
      continue;
    }
    const stat = fs.statSync(src);
    if (stat.isDirectory()) {
      copyDirRecursive(src, dst);
    } else {
      // Üst klasör zaten var (python-runtime/python/Lib/site-packages)
      fs.copyFileSync(src, dst);
    }
  }
}

/** Duman testi: python komutunu çalıştır, çıkış 0 dönemezse fırlatır. */
function smokeTest(pythonExe, testLabel, code) {
  process.stdout.write(`  duman testi [${testLabel}] ... `);
  try {
    execFileSync(pythonExe, ["-I", "-c", code], {
      windowsHide: true,
      timeout: 15_000,
      stdio: ["ignore", "pipe", "pipe"]
    });
    console.log("GEÇTI");
  } catch (err) {
    const stderr = err.stderr ? err.stderr.toString("utf-8").trim() : "(stderr yok)";
    console.log("BAŞARISIZ");
    throw new Error(`Duman testi başarısız [${testLabel}]: ${stderr}`);
  }
}

/** İnsan okunabilir bayt → MB. */
function toMB(bytes) {
  return (bytes / 1024 / 1024).toFixed(1) + " MB";
}

/** Klasör boyutu (bayt). */
function dirSize(dir) {
  if (!fs.existsSync(dir)) return 0;
  let total = 0;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) total += dirSize(p);
    else if (entry.isFile()) total += fs.statSync(p).size;
  }
  return total;
}

// ---------------------------------------------------------------------------
// Ana akış
// ---------------------------------------------------------------------------

// Kullanıcı proje kökünden `node build/merge-python-runtime.cjs` olarak
// çalıştırdığında cwd proje kökü olur. Worktree'den test için --root argümanı
// kabul edilir.
const rootArg = process.argv.find((a) => a.startsWith("--root="));
const PROJECT_ROOT = rootArg ? path.resolve(rootArg.slice("--root=".length)) : path.resolve(process.cwd());
const RFC_RUNTIME   = path.join(PROJECT_ROOT, "resources", "rfc-runtime");
const GUI_RUNTIME   = path.join(PROJECT_ROOT, "resources", "guiscript-runtime");
const TEMP_BUILD    = path.join(os.tmpdir(), "axet-pr-build");

console.log("=".repeat(60));
console.log("merge-python-runtime.cjs — Python runtime birleştirme");
console.log("=".repeat(60));
console.log(`Proje kökü  : ${PROJECT_ROOT}`);
console.log(`RFC runtime : ${RFC_RUNTIME}`);
console.log(`GUI runtime : ${GUI_RUNTIME}`);
console.log(`Hedef (temp): ${TEMP_BUILD}`);
console.log("");

// --- Ön koşul denetimleri ---------------------------------------------------

const rfcPython = path.join(RFC_RUNTIME, "python");
const rfcSdk    = path.join(RFC_RUNTIME, "sdk");
const guiPython = path.join(GUI_RUNTIME, "python");

for (const [label, p] of [
  ["rfc-runtime/python", rfcPython],
  ["rfc-runtime/sdk/lib/sapnwrfc.dll", path.join(rfcSdk, "lib", "sapnwrfc.dll")],
  ["guiscript-runtime/python", guiPython]
]) {
  if (!fs.existsSync(p)) {
    console.error(`HATA: Ön koşul eksik — ${label}\n  Beklenen: ${p}`);
    process.exit(1);
  }
}

console.log("Ön koşullar: TAMAM\n");

// --- Önceki geçici derleme klasörünü temizle --------------------------------

if (fs.existsSync(TEMP_BUILD)) {
  console.log(`Önceki derleme temizleniyor: ${TEMP_BUILD}`);
  fs.rmSync(TEMP_BUILD, { recursive: true, force: true });
}

// ---------------------------------------------------------------------------
// Adım 1: RFC runtime Python + SDK'yı geçici hedefin tabanına kopyala
// ---------------------------------------------------------------------------

console.log("Adım 1/3  RFC runtime (Python + SDK) kopyalanıyor...");

const dstPython = path.join(TEMP_BUILD, "python");
const dstSdk    = path.join(TEMP_BUILD, "sdk");

copyDirRecursive(rfcPython, dstPython);
copyDirRecursive(rfcSdk, dstSdk);

console.log("  python/ kopyalandı");
console.log("  sdk/    kopyalandı");

// ---------------------------------------------------------------------------
// Adım 2: GUI scripting paketlerini site-packages'a ekle
//   pywin32 bileşenleri:
//     win32/, win32com/, win32comext/, pythonwin/     — klasör
//     pywin32_system32/                               — pythoncom312.dll, pywintypes312.dll
//     adodbapi/, isapi/                               — pywin32 eklentileri
//     pythoncom.py, pywin32.pth, pywin32.version.txt  — dosya
//     pywin32-312.dist-info/                          — dist-info klasörü
//   PIL (Pillow):
//     PIL/                                            — klasör
//     pillow-12.3.0.dist-info/                        — dist-info klasörü
// ---------------------------------------------------------------------------

console.log("Adım 2/3  SAP GUI Scripting paketleri (pywin32, PIL) ekleniyor...");

const srcSitePkg = path.join(guiPython, "Lib", "site-packages");
const dstSitePkg = path.join(dstPython, "Lib", "site-packages");

// GUI runtime'ın Scripts klasörü (pywin32 postinstall betikleri gibi şeyler içeriyor;
// guiscript bridge'in çalışması için DLL'ler pywin32_bootstrap.py üzerinden
// os.add_dll_directory() ile ekleniyor, Scripts gerekmez — dahil edilmiyor)
const GUI_SITE_ENTRIES = [
  // pywin32 DLL/Python bileşenleri
  "win32",
  "win32com",
  "win32comext",
  // pywin32 DLL'leri (pythoncom312.dll, pywintypes312.dll) —
  // pywin32_bootstrap.py bunları os.add_dll_directory() ile ekliyor
  "pywin32_system32",
  // COM istemci ek bileşenler
  "pythonwin",
  // pywin32 eklentileri (adodbapi, isapi)
  "adodbapi",
  "isapi",
  // pywin32 pth + meta
  "pythoncom.py",
  "pywin32.pth",
  "pywin32.version.txt",
  "pywin32-312.dist-info",
  // PIL (Pillow)
  "PIL",
  "pillow-12.3.0.dist-info"
];

copySitePackageEntries(srcSitePkg, dstSitePkg, GUI_SITE_ENTRIES);

// pywin32.pth'ın import edilmesi için site module'ü site-packages'ı tarar.
// Bu .pth dosyası `import pywin32_bootstrap` satırını içeriyor; bootstrap
// pywin32_system32'yi os.add_dll_directory() ile ekliyor. Standart kurulum
// ile birebir aynı davranış — ek işlem yok.

console.log("  pywin32 ve PIL bileşenleri eklendi");

// ---------------------------------------------------------------------------
// Adım 3: Duman testleri (SAP bağlantısı YOK)
// ---------------------------------------------------------------------------

console.log("Adım 3/3  Duman testleri çalıştırılıyor...");

const testPython = path.join(dstPython, "python.exe");

try {
  // Test 1: pyrfc import (SDK DLL'leri bulunmalı; bağlantı açılmıyor)
  smokeTest(
    testPython,
    "pyrfc import",
    `import os, sys; os.add_dll_directory(r'${path.join(dstSdk, "lib")}'); import pyrfc; print(pyrfc.__version__)`
  );

  // Test 2: pywin32 (win32com + pythoncom + pywintypes)
  smokeTest(
    testPython,
    "pywin32 import",
    "import win32com.client, pythoncom, pywintypes; print('win32com ok')"
  );

  // Test 3: PIL (Pillow)
  smokeTest(
    testPython,
    "PIL import",
    "import PIL; print(PIL.__version__)"
  );

  // Test 4: python-dotenv
  smokeTest(
    testPython,
    "dotenv import",
    "import dotenv; print('dotenv ok')"
  );

  console.log("\nTüm duman testleri GEÇTI.\n");
} catch (err) {
  console.error(`\nHATA: ${err.message}`);
  console.error("Birleşim başarısız — geçici klasör siliniyor.");
  fs.rmSync(TEMP_BUILD, { recursive: true, force: true });
  process.exit(1);
}

// ---------------------------------------------------------------------------
// Boyut raporu
// ---------------------------------------------------------------------------

const rfcSize = dirSize(rfcPython) + dirSize(rfcSdk);
const guiSize = dirSize(guiPython);
const mergedSize = dirSize(TEMP_BUILD);
const saving = rfcSize + guiSize - mergedSize;

console.log("Boyut raporu:");
console.log(`  rfc-runtime  (Python + SDK) : ${toMB(rfcSize)}`);
console.log(`  guiscript-runtime (Python)  : ${toMB(guiSize)}`);
console.log(`  Toplam (iki ayrı runtime)   : ${toMB(rfcSize + guiSize)}`);
console.log(`  python-runtime (birleşik)   : ${toMB(mergedSize)}`);
console.log(`  Tasarruf                    : ~${toMB(saving)}`);
console.log("");

// ---------------------------------------------------------------------------
// Sonuç
// ---------------------------------------------------------------------------

console.log("=".repeat(60));
console.log("BAŞARILI — birleşik runtime hazır.");
console.log("=".repeat(60));
console.log(`\nBirleşik runtime konumu:\n  ${TEMP_BUILD}`);
console.log(`\nKurulum için şu komutu çalıştırın (proje kökünden):`);
console.log(`  xcopy /E /I /Y "${TEMP_BUILD}" "resources\\python-runtime"`);
console.log(`\nKurulumdan sonra package.json'dan kaldırılabilecekler:`);
console.log(`  extraResources: "rfc-runtime" ve "guiscript-runtime"`);
console.log(`  (Geçiş tamamlanana kadar bırakabilirsiniz — kod her ikisini de destekliyor.)`);
