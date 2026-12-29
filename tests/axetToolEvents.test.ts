// Saf araç olayları ve `secenekler` bloğu (spec 2026-10-16 basiz-kopru §5).
import { describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({ app: { getPath: () => "" } }));
vi.mock("../app-electron/main/i18n", () => ({ mt: (k: string) => k }));

const { parseAskUser, splitOptionsBlock, summarizeToolInput, normalizeToolName } = await import(
  "../app-electron/main/axetToolEvents"
);

const FENCE = "```";

describe("splitOptionsBlock", () => {
  it("sondaki secenekler bloğunu ayırıp soruya çeviriyor", () => {
    const raw = `Hangi transport'a yazayım?\n\n${FENCE}secenekler\n- D01K900123\n- D01K900130 (yeni)\n${FENCE}\n`;
    const { text, ask } = splitOptionsBlock(raw);
    expect(text).toBe("Hangi transport'a yazayım?");
    expect(ask).toEqual({
      callId: "secenekler",
      question: "Hangi transport'a yazayım?",
      header: "",
      options: ["D01K900123", "D01K900130 (yeni)"],
      multiSelect: false
    });
  });

  it("blok yoksa metin aynen, ask null", () => {
    expect(splitOptionsBlock("Bitti.")).toEqual({ text: "Bitti.", ask: null });
  });

  it("tek seçenekli ya da boş blok soru sayılmıyor ama metinden atılıyor", () => {
    const { text, ask } = splitOptionsBlock(`Tamam.\n${FENCE}secenekler\n- Evet\n${FENCE}`);
    expect(text).toBe("Tamam.");
    expect(ask).toBeNull();
  });

  it("blok sonda değilse (arkasından metin geliyorsa) dokunulmuyor", () => {
    const raw = `${FENCE}secenekler\n- A\n- B\n${FENCE}\nDevamı var.`;
    expect(splitOptionsBlock(raw)).toEqual({ text: raw, ask: null });
  });

  it("soru metni boşsa blok yine soru; soru alanı boş", () => {
    const { text, ask } = splitOptionsBlock(`${FENCE}secenekler\n- A\n- B\n${FENCE}`);
    expect(text).toBe("");
    expect(ask?.options).toEqual(["A", "B"]);
    expect(ask?.question).toBe("");
  });

  it("öncesinde bağlam varsa yalnız son paragraf soru, tam metin asistan mesajında kalıyor", () => {
    // Ajan önce bağlam açıklıyor, ardından (çift satır sonu ile ayrılan) soruyu soruyor.
    // `text`: tam metin (bağlam + soru) asistan baloncuğuna gidiyor.
    // `ask.question`: YALNIZ son paragraf kart başlığı olarak gösteriliyor.
    const context = "Değişiklik için iki yaklaşım var:\n1. Hızlı ama riskli.\n2. Yavaş ama güvenli.";
    const question = "Hangisini tercih edersiniz?";
    const raw = `${context}\n\n${question}\n\n${FENCE}secenekler\n- Hızlı (1)\n- Güvenli (2)\n${FENCE}`;
    const { text, ask } = splitOptionsBlock(raw);
    expect(text).toBe(`${context}\n\n${question}`);
    expect(ask?.question).toBe(question);
    expect(ask?.options).toEqual(["Hızlı (1)", "Güvenli (2)"]);
  });
});

describe("taşınan yardımcılar", () => {
  it("ask_user girdisi", () => {
    expect(parseAskUser("c1", '{"question":"Renk?","options":[{"label":"Kırmızı"},{"label":"Mavi"}]}')).toEqual({
      callId: "c1",
      question: "Renk?",
      header: "",
      options: ["Kırmızı", "Mavi"],
      multiSelect: false
    });
    expect(parseAskUser("c1", '{"question": "Yar')).toBeNull();
  });

  it("araç adı ve hedef", () => {
    expect(normalizeToolName("view")).toBe("view");
    expect(summarizeToolInput('{"file_path":"C:/p/a.abap"}')).toContain("a.abap");
  });
});
