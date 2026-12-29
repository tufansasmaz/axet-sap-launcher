// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { LanguageProvider } from "../src/i18n";
import ChatBubble, { type ChatMessage } from "../src/components/ChatBubble";

afterEach(cleanup);

const answer = (extra: Partial<ChatMessage> = {}): ChatMessage =>
  ({ id: "a1", role: "assistant", content: "Cevap metni", createdAt: Date.now(), ...extra }) as ChatMessage;

const renderBubble = (message: ChatMessage, onRegenerate?: () => void) =>
  render(
    <LanguageProvider language="tr">
      <ChatBubble message={message} onRegenerate={onRegenerate} />
    </LanguageProvider>
  );

describe("ChatBubble cevap satırı", () => {
  it("Yeniden üret yalnız onRegenerate verilen balonda, satır da görünür", () => {
    const onRegenerate = vi.fn();
    renderBubble(answer(), onRegenerate);
    const row = screen.getByTestId("answer-row");
    expect(row.className).not.toContain("opacity-0");
    fireEvent.click(screen.getByTitle("Son cevabı sil ve yeniden üret"));
    expect(onRegenerate).toHaveBeenCalledTimes(1);
  });

  it("öteki cevaplarda satır DOM'da ama hover'a kadar gizli, Yeniden üret yok", () => {
    renderBubble(answer());
    expect(screen.getByTestId("answer-row").className).toContain("opacity-0");
    expect(screen.queryByTitle("Son cevabı sil ve yeniden üret")).toBeNull();
    expect(screen.getByTitle("Cevabı kopyala")).toBeTruthy();
  });

  it("akış sürerken satır yok", () => {
    renderBubble(answer({ streaming: true }), vi.fn());
    expect(screen.queryByTestId("answer-row")).toBeNull();
  });

  it("hata cevabında onRegenerate yoksa satır yok, varsa yalnız Yeniden üret", () => {
    renderBubble(answer({ error: true }));
    expect(screen.queryByTestId("answer-row")).toBeNull();
    cleanup();
    renderBubble(answer({ error: true }), vi.fn());
    expect(screen.getByTitle("Son cevabı sil ve yeniden üret")).toBeTruthy();
    expect(screen.queryByTitle("Cevabı kopyala")).toBeNull();
  });

  it("biten cevabın araç dökümü ChatToolRun ile çiziliyor", () => {
    renderBubble(answer({ steps: [{ phase: "tool", tool: "view", callId: "c1" }] }));
    expect(screen.getByText("1 araç işlemi")).toBeTruthy();
  });
});

describe("ChatBubble yarıda kalan cevap", () => {
  it("haltReason varsa not hatayı söylüyor, 'uygulama kapandı' demiyor", () => {
    const onContinue = vi.fn();
    render(
      <LanguageProvider language="tr">
        <ChatBubble message={answer({ interrupted: true, haltReason: "529 overloaded" })} onContinue={onContinue} />
      </LanguageProvider>
    );
    expect(screen.getByText(/529 overloaded/)).toBeTruthy();
    expect(screen.queryByText(/uygulama kapandığında/)).toBeNull();
    fireEvent.click(screen.getByText("Devam et"));
    expect(onContinue).toHaveBeenCalledTimes(1);
  });

  it("haltReason yoksa eski not", () => {
    renderBubble(answer({ interrupted: true }));
    expect(screen.getByText(/uygulama kapandığında/)).toBeTruthy();
  });
});

describe("ChatBubble 'Belge olarak kaydet' düğmesi", () => {
  it("onExportDoc verilince Belge olarak kaydet düğmesi görünür ve çalışır", () => {
    const onExportDoc = vi.fn();
    render(
      <LanguageProvider language="tr">
        <ChatBubble message={answer()} onExportDoc={onExportDoc} />
      </LanguageProvider>
    );
    const btn = screen.getByTitle("Belge olarak kaydet");
    expect(btn).toBeTruthy();
    fireEvent.click(btn);
    expect(onExportDoc).toHaveBeenCalledTimes(1);
  });

  it("onExportDoc verilmezse düğme yok", () => {
    renderBubble(answer());
    expect(screen.queryByTitle("Belge olarak kaydet")).toBeNull();
  });

  it("hata mesajında onExportDoc verilse bile düğme çizilmiyor", () => {
    const onExportDoc = vi.fn();
    render(
      <LanguageProvider language="tr">
        <ChatBubble message={answer({ error: true })} onExportDoc={onExportDoc} onRegenerate={vi.fn()} />
      </LanguageProvider>
    );
    expect(screen.queryByTitle("Belge olarak kaydet")).toBeNull();
  });
});

describe("ChatBubble hata balonu ipucu (görev 3)", () => {
  // Hata balonunda ham teknik metin yerine sınıfa göre anlaşılır ipucu
  // gösterilmeli; ham metin "Ayrıntılar" açılabilir bölümüne gömülmeli.
  it("429 hatasında rateLimit ipucu, ham metin details içinde", () => {
    const { container } = renderBubble(answer({ error: true, content: "API Error: 429 Too Many Requests" }));
    // ipucu mevcut ve sınıfa özgü içerik taşıyor
    const hint = container.querySelector("[data-testid='error-hint']");
    expect(hint).toBeTruthy();
    expect(hint?.textContent).toMatch(/kota|sınır|rate|limit/i);
    // ham metin details içinde gömülü
    const details = container.querySelector("details");
    expect(details).toBeTruthy();
    expect(details?.textContent).toContain("API Error: 429 Too Many Requests");
  });

  it("yetki hatasında auth ipucu", () => {
    const { container } = renderBubble(answer({ error: true, content: "API Error: 401 unauthorized: invalid API key" }));
    const hint = container.querySelector("[data-testid='error-hint']");
    expect(hint?.textContent).toMatch(/kimlik|yetki|oturum/i);
  });

  it("ağ hatasında network ipucu", () => {
    const { container } = renderBubble(answer({ error: true, content: "ECONNREFUSED connection refused" }));
    const hint = container.querySelector("[data-testid='error-hint']");
    expect(hint?.textContent).toMatch(/ağ|bağlantı|network/i);
  });

  it("bilinmeyen hata türünde unknown ipucu", () => {
    const { container } = renderBubble(answer({ error: true, content: "some random unexpected error" }));
    const hint = container.querySelector("[data-testid='error-hint']");
    expect(hint?.textContent).toMatch(/beklenmedik|bilinmeyen|unknown/i);
  });
});
