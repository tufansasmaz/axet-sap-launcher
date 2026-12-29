/**
 * chatExport.ts ve gizlilik süzgeci birim testleri.
 *
 * safeFileName, chatToMarkdown, maskNoteSecrets entegrasyonu.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

// safeFileName tarih/saat damgası oluşturuyor — sabitliyoruz
const NOW = new Date("2026-01-15T10:30:00.000Z");

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(NOW);
});

afterEach(() => {
  vi.useRealTimers();
});

import { safeFileName, chatToMarkdown, type ChatExportInput } from "../src/lib/chatExport";
import { maskNoteSecrets } from "../src/lib/noteSecrets";

// ---------------------------------------------------------------------------
// safeFileName
// ---------------------------------------------------------------------------
describe("safeFileName", () => {
  it("başlık + zaman damgası + uzantı döner", () => {
    const name = safeFileName("Sohbet Başlığı", "pdf");
    expect(name).toMatch(/^Sohbet Başlığı \d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.pdf$/);
  });

  it("dosya adı yasak karakterlerini boşluğa çevirir", () => {
    const name = safeFileName('Rapor: <test> "bölüm"', "md");
    expect(name).not.toMatch(/[<>:"/\\|?*]/);
  });

  it("boş başlık → 'sohbet' yedek isim alır", () => {
    const name = safeFileName("", "pdf");
    expect(name).toMatch(/^sohbet /);
  });

  it("60 karakterden uzun başlık kırpılır", () => {
    const long = "A".repeat(100);
    const name = safeFileName(long, "md");
    // "A"*60 + " " + damga + ".md"
    const base = name.split(" ")[0];
    expect(base.length).toBeLessThanOrEqual(60);
  });

  it("zaman damgası ISO biçimiyle eşleşiyor", () => {
    // 2026-01-15 saati sisteme göreli; sadece yıl+ay+gün kısmını sinalım
    const name = safeFileName("T", "pdf");
    expect(name).toContain("2026-01-15");
  });
});

// ---------------------------------------------------------------------------
// maskNoteSecrets — dışa aktarma sırasında gizlilik süzgeci
// ---------------------------------------------------------------------------
describe("maskNoteSecrets redaksiyon", () => {
  it("şifre değerini maskeler", () => {
    const { text, count } = maskNoteSecrets("şifre: gizliKelime");
    expect(text).toContain("••••••••");
    expect(text).not.toContain("gizliKelime");
    expect(count).toBeGreaterThan(0);
  });

  it("password değerini maskeler", () => {
    const { text } = maskNoteSecrets("password: s3cret123");
    expect(text).toContain("••••••••");
    expect(text).not.toContain("s3cret123");
  });

  it("passwd değerini maskeler", () => {
    const { text } = maskNoteSecrets("passwd: abc123xyz");
    expect(text).toContain("••••••••");
    expect(text).not.toContain("abc123xyz");
  });

  it("hassas kelime yoksa değişmez", () => {
    const plain = "SELECT * FROM MARA WHERE MATNR = '12345'";
    const { text, count } = maskNoteSecrets(plain);
    expect(text).toBe(plain);
    expect(count).toBe(0);
  });
});

// ---------------------------------------------------------------------------
// chatToMarkdown — genel yapı
// ---------------------------------------------------------------------------
function makeInput(overrides: Partial<ChatExportInput> = {}): ChatExportInput {
  return {
    title: "Test Sohbeti",
    messages: [
      { id: "u1", role: "user", content: "Merhaba", createdAt: Date.now() },
      { id: "a1", role: "assistant", content: "Nasıl yardımcı olabilirim?", createdAt: Date.now() }
    ],
    ...overrides
  } as ChatExportInput;
}

describe("chatToMarkdown", () => {
  it("başlık H1 olarak çıkıyor", () => {
    const md = chatToMarkdown(makeInput());
    expect(md).toContain("# Test Sohbeti");
  });

  it("kullanıcı ve asistan mesajları mevcut", () => {
    const md = chatToMarkdown(makeInput());
    expect(md).toContain("Merhaba");
    expect(md).toContain("Nasıl yardımcı olabilirim?");
  });

  it("contextLabel varsa meta'da gösteriyor", () => {
    const md = chatToMarkdown(makeInput({ contextLabel: "NS4 (DEV)" }));
    expect(md).toContain("NS4 (DEV)");
  });

  it("contextPath varsa meta'da gösteriyor", () => {
    const md = chatToMarkdown(makeInput({ contextPath: "C:\\proje\\axet" }));
    expect(md).toContain("C:\\proje\\axet");
  });

  it("mesaj içerikleri maskelenerek verilince dışa aktarmada ham değer çıkmaz", () => {
    // maskNoteSecrets'ı ekleyerek dışa aktarma simülasyonu
    const raw = makeInput({
      messages: [
        { id: "u1", role: "user", content: "şifre: GizliSifre123", createdAt: Date.now() },
        { id: "a1", role: "assistant", content: "Tamam kaydettim.", createdAt: Date.now() }
      ]
    });
    const redacted: ChatExportInput = {
      ...raw,
      messages: raw.messages.map((m) => ({
        ...m,
        content: maskNoteSecrets(m.content).text
      }))
    };
    const md = chatToMarkdown(redacted);
    expect(md).not.toContain("GizliSifre123");
    expect(md).toContain("••••••••");
  });

  it("araç adımı olan mesaj özet satır içeriyor", () => {
    const input = makeInput({
      messages: [
        {
          id: "a1",
          role: "assistant",
          content: "Araç kullandım.",
          createdAt: Date.now(),
          steps: [{ phase: "tool", tool: "read_file", callId: "c1" }]
        }
      ]
    });
    const md = chatToMarkdown(input);
    // Araç çalışması bir satır özet olarak çıkmalı
    expect(md).toContain("araç");
  });
});
