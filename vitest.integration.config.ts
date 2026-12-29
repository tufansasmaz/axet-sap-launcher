import { defineConfig } from "vitest/config";

// Gerçek süreç (spawn/exec) veya gerçek ağ bağlantısı açan testler.
// `npm test` bu dosyayı KULLANMAZ — sürüm öncesi `npm run test:all` ile koşulur.
// Paralel koşu: bu testler gerçek portlar ve süreçler kullandığından
// örtüşme riskini azaltmak için tek fork kullanılır.
//
// Mevcut 11 entegrasyon testi (changesGit sil edildi, 2026-12-29):
//   adtHttpToken, adtServerPython, adtServerReclaim, adtServerStale,
//   axetExeBroken, coklusistemServers, flowHttpIn, guiScriptBridgeAuth,
//   prewarmCrash, rfcBridgeSwitch, supportZip
export default defineConfig({
  esbuild: { jsx: "automatic" },
  test: {
    include: [
      "tests/adtHttpToken.test.ts",
      "tests/adtServerPython.test.ts",
      "tests/adtServerReclaim.test.ts",
      "tests/adtServerStale.test.ts",
      "tests/axetExeBroken.test.ts",
      "tests/coklusistemServers.test.ts",
      "tests/flowHttpIn.test.ts",
      "tests/guiScriptBridgeAuth.test.ts",
      "tests/prewarmCrash.test.ts",
      "tests/rfcBridgeSwitch.test.ts",
      "tests/supportZip.test.ts"
    ],
    // Gerçek süreç testleri paralelde çakışabilir; tek fork zorunlu.
    poolOptions: { forks: { maxForks: 1, minForks: 1 } },
    // Uzun bekleme içeren testler için makul bir zaman aşımı (30 s).
    testTimeout: 30_000
  }
});
