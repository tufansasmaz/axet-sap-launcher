// @vitest-environment jsdom
//
// FileViewer format-specific rendering ve notUtf8 uyarısı (2026-12-29).

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import FileViewer from "../src/components/FileViewer";
import { LanguageProvider } from "../src/i18n";

afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
});

function mountFile(name: string, apiOverrides: Record<string, unknown> = {}) {
  const api = {
    readTextFile: vi.fn(() => Promise.resolve({ ok: true, content: "", truncated: false })),
    readImageDataUrl: vi.fn(() => Promise.resolve({ ok: false })),
    readDocxFile: vi.fn(() => Promise.resolve({ ok: false })),
    openExternal: vi.fn(),
    openInExplorer: vi.fn(),
    openExternalUrl: vi.fn(),
    writeTextFile: vi.fn(() => Promise.resolve({ ok: true })),
    ...apiOverrides
  };
  (window as unknown as { api: unknown }).api = api;
  render(
    <LanguageProvider language="tr">
      <FileViewer path={`C:\\docs\\${name}`} name={name} />
    </LanguageProvider>
  );
  return api;
}

const loaded = (text: string) => waitFor(() => expect(screen.getByText(text, { exact: false })).toBeTruthy());

describe("FileViewer format rendering", () => {
  it("UTF-8 olmayan dosyada uyari banner gorunuyor; duzenleme yok", async () => {
    mountFile("binary.bin", {
      readTextFile: vi.fn(() =>
        Promise.resolve({ ok: true, content: "garbled \uFFFD content", truncated: false, notUtf8: true })
      )
    });
    // Uyarı banner'ı bekliyoruz
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    // Düzenleme düğmesi olmamalı (notUtf8 dosyalar salt okunur)
    expect(screen.queryByRole("button", { name: /Düzenle/i })).toBeNull();
  });

  it("markdown dosyasi renderMarkdownLite ile isleniyor", async () => {
    mountFile("readme.md", {
      readTextFile: vi.fn(() =>
        Promise.resolve({ ok: true, content: "# Baslik\n\n**kalin** metin", truncated: false })
      )
    });
    // Markdown render edilince <strong> elementi oluşur
    await waitFor(() => expect(document.querySelector("strong")).toBeTruthy());
    // Düz <pre> olmamalı (artık markdown render)
    expect(screen.queryByRole("code")).toBeNull();
  });

  it("JSON dosyasi formatli gosteriliyor", async () => {
    mountFile("config.json", {
      readTextFile: vi.fn(() =>
        Promise.resolve({ ok: true, content: '{"key":"value","num":42}', truncated: false })
      )
    });
    // Pretty-print sonucu birden fazla satır olmalı
    await waitFor(() => {
      const pre = document.querySelector("pre");
      expect(pre).toBeTruthy();
      expect(pre!.textContent).toContain('"key"');
      expect(pre!.textContent).toContain('"value"');
      // Girinti karakterleri mevcut
      expect(pre!.textContent).toMatch(/\n\s+/);
    });
  });

  it("CSV dosyasi tablo olarak gosteriliyor", async () => {
    mountFile("data.csv", {
      readTextFile: vi.fn(() =>
        Promise.resolve({ ok: true, content: "ad,sehir\nAli,Ankara\nVeli,Istanbul", truncated: false })
      )
    });
    await waitFor(() => expect(document.querySelector("table")).toBeTruthy());
    expect(screen.getByRole("cell", { name: "Ali" })).toBeTruthy();
    expect(screen.getByRole("cell", { name: "Ankara" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "ad" })).toBeTruthy();
  });
});
