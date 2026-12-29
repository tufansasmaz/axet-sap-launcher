// axetSessionDb — eksik/bos/kilitli dosya senaryolari
//
// Madde 4 (ikinci yari): .axet-code klasoru ya da axet-code.db dosyasi
// olmadigi kullanicilarda hic bir yol hata firlatiyor ya da kullaniciya
// hata gostermemelidir; bos sonucla devam etmelidir.
//
// Bu test dosyasi existsSync'i mock'layarak resolveSessionDb'nin
// yuklenme + yoklama senaryolarini kapar.  better-sqlite3 ve electron
// test ortaminda mevcut degil; ayni modulu kullanan sorgu fonksiyonlari
// openDb(null) kontrolunu bagimsiz testlerde gosterir.

import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({ app: { getAppPath: () => "/app" } }));

// better-sqlite3 test ortaminda native modul olarak yuklenemiyor;
// openDb zaten loadCtor null donerse null yazmaktadir.
vi.mock("better-sqlite3", () => {
  throw new Error("better-sqlite3 test ortaminda yok");
});

// existsSync kontrolunu bizim icin yonetilebilir hale getiriyoruz;
// gercek dosya sistemi, test makinedeki beklenmedik .axet-code
// klasorlerine gore farklilasabiliyor (C:/Users/.../Temp/.axet-code).
const existsMock = vi.hoisted(() => vi.fn((_p: string): boolean => false));
vi.mock("node:fs", async (orig) => {
  const real = await orig<typeof import("node:fs")>();
  return { ...real, existsSync: existsMock };
});

const { resolveSessionDb, matchKey, promptStartsWith } = await import(
  "../app-electron/main/axetSessionDb"
);

const WIN_PATH = "C:\\proje\\alt";
const WIN_AXET = "C:\\proje\\.axet-code";
const WIN_DB = "C:\\proje\\.axet-code\\axet-code.db";

beforeEach(() => {
  existsMock.mockReturnValue(false); // varsayilan: hicbir sey yok
});

describe("resolveSessionDb — dosya/klasor yoklugu", () => {
  it("KLASOR YOK: hicbir yerde .axet-code yok — null doniyor, hata yok", () => {
    // Kullanici axet-code hic kurmamis; .axet-code klasoru yok.
    existsMock.mockReturnValue(false);
    expect(() => resolveSessionDb(WIN_PATH)).not.toThrow();
    expect(resolveSessionDb(WIN_PATH)).toBeNull();
  });

  it("KLASOR VAR, DOSYA YOK: klasor bulununca yolu dondurur (openDb null verir)", () => {
    // axet-code henuz baslamamis ama skill kurulumu .axet-code olusturmus.
    // Tasarim gere (axetSessionDb.ts 248-258): klasor varsa yukari cikma,
    // dosya henuz yazilmamis olsa bile yolu dondur.
    existsMock.mockImplementation((p: string) => p === WIN_AXET);
    expect(() => resolveSessionDb(WIN_PATH)).not.toThrow();
    const result = resolveSessionDb(WIN_PATH);
    expect(result).not.toBeNull();
    expect(result).toContain("axet-code.db");
  });

  it("DOSYA VAR: tam yolu dondurur, hata atmaz", () => {
    existsMock.mockImplementation((p: string) => p === WIN_DB || p === WIN_AXET);
    expect(() => resolveSessionDb(WIN_PATH)).not.toThrow();
    const result = resolveSessionDb(WIN_PATH);
    expect(result).toBe(WIN_DB);
  });

  it("BOŞ DOSYA varsa yol dondurur (openDb bunu null'a cevirir — hata atmaz)", () => {
    // 0 baytlik SQLite dosyasi gecersiz; openDb try/catch ile null verir.
    // Bu senaryo resolveSessionDb'yi degil openDb'yi etkiliyor; test burada
    // sadece resolveSessionDb'nin hata atmadigi ve yol dondurmaya devam
    // ettigi gosterilmektedir.
    existsMock.mockImplementation((p: string) => p === WIN_DB || p === WIN_AXET);
    expect(() => resolveSessionDb(WIN_PATH)).not.toThrow();
    expect(resolveSessionDb(WIN_PATH)).toContain("axet-code.db");
  });

  it("cwd bos dize olsa bile atmaz", () => {
    // Proje klasoru henuz acilmamis bazi kullanicilarda cwd = '' gelebiliyor.
    existsMock.mockReturnValue(false);
    expect(() => resolveSessionDb("")).not.toThrow();
  });

  it("ust klasorde .axet-code arar ve bulursa onun yolunu dondurur", () => {
    const sub = "C:\\proje\\alt";
    const parentAxet = "C:\\proje\\.axet-code";
    existsMock.mockImplementation((p: string) => p === parentAxet + "\\axet-code.db" || p === parentAxet);
    const result = resolveSessionDb(sub);
    expect(result).toContain("axet-code.db");
  });
});

describe("matchKey / promptStartsWith — saf fonksiyonlar", () => {
  it("matchKey harf+rakam disini bosluga indirger", () => {
    expect(matchKey("hello — world")).toBe("hello world");
  });

  it("promptStartsWith baslangiclari karsilastirir", () => {
    expect(promptStartsWith("Bu bir istek", "Bu bir")).toBe(true);
    expect(promptStartsWith("Bu bir istek", "Baska")).toBe(false);
  });
});
