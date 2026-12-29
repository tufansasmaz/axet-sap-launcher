// Uygulama şablonları — saf mantık testleri (TDD).
// Palete arama/eşleme testleri commandPalette.test.tsx'e eklendi.

import { describe, expect, it } from "vitest";
import { filterTemplateSecrets, sanitizeImportedValues, validateImportedTemplates, MAX_TEMPLATES } from "../src/apps/appTemplates";
import { APPS, findApp } from "../src/apps/catalog";
import type { FormValues } from "../src/apps/access";

// ─── filterTemplateSecrets ────────────────────────────────────────────────────

describe("filterTemplateSecrets", () => {
  const app = findApp("fs")!; // fields: gereksinim, dosyalar

  it("sır içermeyen değerler korunur", () => {
    const values: FormValues = { gereksinim: "Fatura oluştur" };
    expect(filterTemplateSecrets(values, app)).toEqual({ gereksinim: "Fatura oluştur" });
  });

  it("anahtar sözcük + değer içeren alan kaldırılır", () => {
    const values: FormValues = { gereksinim: "password: s3cr3t" };
    const result = filterTemplateSecrets(values, app);
    expect(result.gereksinim).toBeUndefined();
  });

  it("files alanı (string[]) sır olarak değerlendirilmez", () => {
    const values: FormValues = { dosyalar: ["C:\\proj\\spec.docx"] };
    expect(filterTemplateSecrets(values, app).dosyalar).toEqual(["C:\\proj\\spec.docx"]);
  });

  it("katalogda olmayan alan tanımsız kalır", () => {
    const values: FormValues = { bilinmeyen: "x", gereksinim: "ok" };
    const result = filterTemplateSecrets(values, app);
    expect(result.bilinmeyen).toBeUndefined();
    expect(result.gereksinim).toBe("ok");
  });
});

// ─── sanitizeImportedValues ───────────────────────────────────────────────────

describe("sanitizeImportedValues", () => {
  const app = findApp("clean-core-analysis")!; // fields: nesneler (object), odak (multiline)

  it("files alanı her zaman boş array döner", () => {
    const fsApp = findApp("fs")!;
    const result = sanitizeImportedValues({ dosyalar: ["C:\\x\\y.docx"] }, fsApp);
    expect(result.dosyalar).toEqual([]);
  });

  it("Windows mutlak yol temizlenir", () => {
    const values: FormValues = { nesneler: "C:\\Projects\\ZSD001" };
    const result = sanitizeImportedValues(values, app);
    expect(result.nesneler).toBe("");
  });

  it("UNC yolu temizlenir", () => {
    const values: FormValues = { nesneler: "\\\\server\\share\\file" };
    expect(sanitizeImportedValues(values, app).nesneler).toBe("");
  });

  it("normal metin kalır", () => {
    const values: FormValues = { nesneler: "ZSD_SALES, ZFI001" };
    expect(sanitizeImportedValues(values, app).nesneler).toBe("ZSD_SALES, ZFI001");
  });
});

// ─── validateImportedTemplates ────────────────────────────────────────────────

describe("validateImportedTemplates", () => {
  const validRaw = [
    {
      id: "uuid-1",
      appId: "fs",
      name: "Test şablon",
      values: { gereksinim: "Fatura akışı" },
      createdAt: 1700000000000
    }
  ];

  it("geçerli şablon kabul edilir", () => {
    const result = validateImportedTemplates(validRaw);
    expect(result).toHaveLength(1);
    expect(result[0].appId).toBe("fs");
    expect(result[0].name).toBe("Test şablon");
  });

  it("dizi olmayan input boş array döndürür", () => {
    expect(validateImportedTemplates({ foo: "bar" })).toEqual([]);
    expect(validateImportedTemplates(null)).toEqual([]);
    expect(validateImportedTemplates("string")).toEqual([]);
  });

  it("bilinmeyen appId atılır", () => {
    expect(validateImportedTemplates([{ ...validRaw[0], appId: "bilinmeyen-app-999" }])).toHaveLength(0);
  });

  it("bilinmeyen alan atılır, bilineni korunur", () => {
    const raw = [{ ...validRaw[0], values: { gereksinim: "ok", bilinmeyen_alan: "x" } }];
    const result = validateImportedTemplates(raw);
    expect(result[0].values.gereksinim).toBe("ok");
    expect(result[0].values.bilinmeyen_alan).toBeUndefined();
  });

  it("files alanı içe aktarmada temizlenir", () => {
    const raw = [{ id: "u2", appId: "fs", name: "X", values: { dosyalar: ["C:\\x.docx"] }, createdAt: 0 }];
    const result = validateImportedTemplates(raw);
    expect(result[0].values.dosyalar).toEqual([]);
  });

  it("Windows yol içeren metin alanı temizlenir", () => {
    const raw = [{ id: "u3", appId: "clean-core-analysis", name: "Y", values: { nesneler: "C:\\Proj\\ZSD" }, createdAt: 0 }];
    const result = validateImportedTemplates(raw);
    expect(result[0].values.nesneler).toBe("");
  });

  it("sır içeren alan kaldırılır", () => {
    const raw = [{ id: "u4", appId: "fs", name: "Z", values: { gereksinim: "password: abc123" }, createdAt: 0 }];
    const result = validateImportedTemplates(raw);
    expect(result[0].values.gereksinim).toBeUndefined();
  });

  it("eksik zorunlu alan içeren satır atılır", () => {
    expect(validateImportedTemplates([{ appId: "fs", name: "X", values: {} }])).toHaveLength(0); // id yok
    expect(validateImportedTemplates([{ id: "u", name: "X", values: {} }])).toHaveLength(0);     // appId yok
    expect(validateImportedTemplates([{ id: "u", appId: "fs", values: {} }])).toHaveLength(0);   // name yok
  });

  it(`en fazla ${MAX_TEMPLATES} şablon alınır`, () => {
    const many = Array.from({ length: MAX_TEMPLATES + 10 }, (_, i) => ({
      id: `id-${i}`,
      appId: "fs",
      name: `Şablon ${i}`,
      values: {},
      createdAt: 0
    }));
    expect(validateImportedTemplates(many)).toHaveLength(MAX_TEMPLATES);
  });

  it("tüm bilinen app id'leri için şablon kabul edilir", () => {
    const rows = APPS.map((a) => ({ id: `id-${a.id}`, appId: a.id, name: "X", values: {}, createdAt: 0 }));
    expect(validateImportedTemplates(rows)).toHaveLength(APPS.length);
  });
});
