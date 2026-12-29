// Proje kartı bağlam bloğu testleri.
//
// Gizlilik notu: test dosyalarına gerçek müşteri adı yazılmaz — yer tutucu
// kullanılır (örn. "Acme Corp" değil "Test Musterisi").

import { describe, expect, it } from "vitest";
import { buildProjectCardContextBlock } from "../src/lib/projectCardPrompt";
import type { ProjectCard } from "../app-electron/shared/types";

function makeCard(overrides: Partial<ProjectCard> = {}): ProjectCard {
  return {
    customerName: "",
    linkedSystems: [],
    packageName: "",
    transport: "",
    notes: "",
    docLanguage: "",
    ...overrides
  };
}

describe("buildProjectCardContextBlock", () => {
  it("kart yoksa null dondurur", () => {
    expect(buildProjectCardContextBlock(null, "Proje")).toBeNull();
    expect(buildProjectCardContextBlock(undefined, "Proje")).toBeNull();
  });

  it("bos kart null degil — blok yine uretilir, [BILINMIYOR] icerir", () => {
    const block = buildProjectCardContextBlock(makeCard(), "Test Projesi");
    expect(block).not.toBeNull();
    expect(block).toContain("[Proje kartı — \"Test Projesi\"]");
    expect(block).toContain("[BİLİNMİYOR");
    expect(block).toContain("[Proje kartı sonu]");
  });

  it("dolu paket adini oldugu gibi yazar", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ packageName: "ZAI_MM" }),
      "Test Projesi"
    );
    expect(block).toContain("Geliştirme paketi: ZAI_MM");
    // [BILINMIYOR] transport icin var olmali
    expect(block).toContain("Varsayılan transport: [BİLİNMİYOR");
  });

  it("dolu transport adini oldugu gibi yazar", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ transport: "IEDK900123" }),
      "Test Projesi"
    );
    expect(block).toContain("Varsayılan transport: IEDK900123");
    expect(block).toContain("Geliştirme paketi: [BİLİNMİYOR");
  });

  it("musteri adini bloka ekler — yer tutucu test adı kullanılıyor", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ customerName: "Test Musterisi" }),
      "Test Projesi"
    );
    // customerName bloka girmeli
    expect(block).toContain("Müşteri/proje: Test Musterisi");
  });

  it("bos musteri adı bloka girmiyor", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ customerName: "   " }),
      "Test Projesi"
    );
    // bosluklara karışmış bir "Müşteri/proje:" satırı olmamalı
    expect(block).not.toContain("Müşteri/proje:");
  });

  it("bagli sistemler listesi yaziliyor", () => {
    const block = buildProjectCardContextBlock(
      makeCard({
        linkedSystems: [
          { uuid: "u1", sid: "NPL", role: "DEV" },
          { uuid: "u2", sid: "NPN", role: "QA" }
        ]
      }),
      "Test Projesi"
    );
    expect(block).toContain("NPL (DEV)");
    expect(block).toContain("NPN (QA)");
  });

  it("notlar bloka ekleniyor", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ notes: "Z nesneleri kullan" }),
      "Test Projesi"
    );
    expect(block).toContain("Proje kuralları: Z nesneleri kullan");
  });

  it("bos notlar bloka girmiyor", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ notes: "" }),
      "Test Projesi"
    );
    expect(block).not.toContain("Proje kuralları:");
  });

  it("docLanguage tr ise Turkce yazar", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ docLanguage: "tr" }),
      "Test Projesi"
    );
    expect(block).toContain("Belge dili: Türkçe");
  });

  it("docLanguage en ise Ingilizce yazar", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ docLanguage: "en" }),
      "Test Projesi"
    );
    expect(block).toContain("Belge dili: İngilizce");
  });

  it("docLanguage bos ise dil satiri yok", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ docLanguage: "" }),
      "Test Projesi"
    );
    expect(block).not.toContain("Belge dili:");
  });

  it("tahmin etme talimati her zaman bloğun sonunda", () => {
    const block = buildProjectCardContextBlock(
      makeCard({ packageName: "ZAI", transport: "T1" }),
      "Test Projesi"
    );
    // "[Proje kartı sonu]" bloğun son satırı
    expect(block!.trimEnd().endsWith("[Proje kartı sonu]")).toBe(true);
    expect(block).toContain("TAHMİN ETME");
  });

  it("proje adi blok basliginda gorunuyor", () => {
    const block = buildProjectCardContextBlock(
      makeCard(),
      "Fatura Entegrasyonu"
    );
    expect(block).toContain("[Proje kartı — \"Fatura Entegrasyonu\"]");
  });
});
