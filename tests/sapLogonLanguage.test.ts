// SAP GUI dil parametresi (Item 1 — kaynak metni denetimi).
// openInSapLogon'un dil argümanini SAPgui.exe cagrisina gecip gecmedigini
// ve IPC isleyicisinin systemLanguages'i okuyup okumadığını doğrular.
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ROOT = path.join(__dirname, "..");
const read = (...parts: string[]) =>
  readFileSync(path.join(ROOT, ...parts), "utf8").replace(/\r\n/g, "\n");

const sapLogon = read("app-electron", "main", "sapLogon.ts");
const indexMain = read("app-electron", "main", "index.ts");
const storeMain = read("app-electron", "main", "store.ts");
const typesShared = read("app-electron", "shared", "types.ts");

describe("Item 1 — Dil SAP GUI'ye gidiyor", () => {
  it("AppConfig'te systemLanguages alani var", () => {
    // AppConfig arabirimi sistem başına dili saklıyor olmalı
    expect(typesShared).toMatch(/systemLanguages\s*\??\s*:\s*Record<string,\s*string>/);
  });

  it("store.ts'te saveSystemLanguage fonksiyonu var", () => {
    expect(storeMain).toMatch(/export function saveSystemLanguage/);
  });

  it("openInSapLogon imzasi language parametresi aliyor", () => {
    // Fonksiyon üçüncü parametre olarak language? kabul etmeli
    expect(sapLogon).toMatch(/openInSapLogon\s*\([^)]*language\??\s*:/);
  });

  it("SAPgui.exe çağrısında dil 6. argüman olarak var", () => {
    // spawnDetached çağrısında [routeString, instanceNr, "", "", "", language]
    // ya da buna eşdeğer bir dizi pattern olmali
    expect(sapLogon).toMatch(/spawnDetached\([\s\S]*?language[\s\S]*?\)/);
  });

  it("resolveCredentialDefaults systemLanguages'i okuyor", () => {
    // systemLanguages kaydı lastCredentials'tan önce ya da birlikte kullanılıyor
    expect(indexMain).toMatch(/systemLanguages/);
  });

  it("sapLogon:open IPC işleyicisi systemLanguages'ten dili okuyor", () => {
    // İşleyici config'ten language'i alıp openInSapLogon'a geçiyor olmalı
    expect(indexMain).toMatch(/sapLogon:open[\s\S]{0,500}systemLanguages/);
  });
});
