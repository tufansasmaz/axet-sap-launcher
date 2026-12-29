// @vitest-environment jsdom
//
// FileViewer boyut ve görseller (Item 3).
// TDD: once basarisiz, implementasyon sonrasi gece.

import { cleanup, render, screen, waitFor, fireEvent } from "@testing-library/react";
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

describe("FileViewer görsel yakınlaştırma (Item 3)", () => {
  it("resim yüklenince yakınlaştır/uzaklaştır düğmeleri görünüyor", async () => {
    mountFile("foto.png", {
      readImageDataUrl: vi.fn(() =>
        Promise.resolve({ ok: true, dataUrl: "data:image/png;base64,abc" })
      )
    });
    // Yakınlaştır düğmesi (title/aria-label bekleniyor)
    await waitFor(() => {
      const zoomIn = screen.queryByRole("button", { name: /yakınlaştır|zoom.?in|\+/i })
        ?? document.querySelector('[title*="Yakınlaştır"],[title*="yakınlaştır"],[aria-label*="yakınlaştır"]');
      expect(zoomIn).not.toBeNull();
    });
  });

  it("yakınlaştır düğmesine basınca boyut artiyor", async () => {
    mountFile("foto.png", {
      readImageDataUrl: vi.fn(() =>
        Promise.resolve({ ok: true, dataUrl: "data:image/png;base64,abc" })
      )
    });
    await waitFor(() => {
      expect(document.querySelector("img")).toBeTruthy();
    });

    const img = document.querySelector("img")!;
    // Başlangıç: varsayılan zoom = 1 (style'da scale veya width %100 gibi bir işaret)
    const zoomIn = screen.queryByRole("button", { name: /yakınlaştır|zoom.?in|\+/i })
      ?? document.querySelector('[title*="Yakınlaştır"],[title*="yakınlaştır"]') as HTMLButtonElement | null;
    if (!zoomIn) return; // test guard

    const before = img.style.cssText + img.className;
    fireEvent.click(zoomIn as HTMLElement);
    const after = img.style.cssText + img.className;
    // Zoom değişince style/class değişmeli
    expect(after).not.toBe(before);
  });

  it("uzaklaştır dugmesi mevcut ve tiklanabilir", async () => {
    mountFile("foto.png", {
      readImageDataUrl: vi.fn(() =>
        Promise.resolve({ ok: true, dataUrl: "data:image/png;base64,abc" })
      )
    });
    await waitFor(() => expect(document.querySelector("img")).toBeTruthy());
    const zoomOut = screen.queryByRole("button", { name: /uzaklaştır|zoom.?out|−|—|-/i })
      ?? document.querySelector('[title*="Uzaklaştır"],[title*="uzaklaştır"]') as HTMLButtonElement | null;
    expect(zoomOut).not.toBeNull();
  });
});

describe("FileViewer App.tsx sarici (kaynak metni denetimi)", () => {
  it("FileViewer'in dogrudan sarici div'i overflow-y-auto degil overflow-hidden kullaniyor", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const appSrc = readFileSync(join(__dirname, "..", "src", "App.tsx"), "utf-8");
    // FileViewer'i DOGRUDAN saran div overflow-y-auto kullanmamali.
    // "min-w-0 flex-1 overflow-y-auto" ile sonraki 3 satir icerisinde <FileViewer OLMAMALI.
    expect(appSrc).not.toMatch(/min-w-0 flex-1 overflow-y-auto[\s\S]{0,120}<FileViewer/);
  });
});
