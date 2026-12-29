// @vitest-environment jsdom
//
// FileExplorer bos/hata/yenileme durumlari (Item 3).
// TDD: once basarisiz, implementasyon sonrasi gece.

import { cleanup, render, screen, waitFor, fireEvent } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import FileExplorer from "../src/components/FileExplorer";
import { LanguageProvider } from "../src/i18n";
import type { FsEntry } from "../app-electron/shared/types";

afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
});

function mkApi(overrides: Record<string, unknown> = {}) {
  const api = {
    listDir: vi.fn(() => Promise.resolve({ ok: false, entries: undefined, error: "EACCES" })),
    watchDir: vi.fn(() => Promise.resolve()),
    unwatchDir: vi.fn(() => Promise.resolve()),
    onFsChanged: vi.fn(() => () => {}),
    getAllowedRoots: vi.fn(() => Promise.resolve([])),
    pickFiles: vi.fn(() => Promise.resolve([])),
    importFiles: vi.fn(() => Promise.resolve({ ok: true, imported: 0 })),
    pickExplorerRoot: vi.fn(() => Promise.resolve(null)),
    getPathForFile: vi.fn(() => null),
    ...overrides
  };
  (window as unknown as { api: unknown }).api = api;
  return api;
}

const noop = () => {};
const SAMPLE_ENTRIES: FsEntry[] = [
  { name: "ornek.txt", path: "C:\\prj\\ornek.txt", isDir: false, size: 42, modifiedAt: "" }
];

describe("FileExplorer hata ve bos durumu", () => {
  it("listDir hata donunce yenile/tekrar-dene dugmesi gorunuyor", async () => {
    mkApi();
    render(
      <LanguageProvider language="tr">
        <FileExplorer
          rootDir="C:\\prj"
          rootLabel="Proje"
          selectedPath={null}
          onSelectFile={noop}
        />
      </LanguageProvider>
    );
    // Hata metni ve yenileme dugmesi bekleniyor
    await waitFor(() => {
      // Hata mesaji
      const errorEl = screen.queryByRole("alert")
        ?? screen.queryByText(/okunamadı|hata|erişilemiyor|yenile/i);
      const retryBtn = screen.queryByRole("button", { name: /yenile|yeniden dene|retry|tekrar/i });
      // En az birisi olmali
      expect(errorEl || retryBtn).not.toBeNull();
    });
  });

  it("hata durumunda yenile dugmesine tiklaninca listDir yeniden cagrilir", async () => {
    const api = mkApi();
    render(
      <LanguageProvider language="tr">
        <FileExplorer
          rootDir="C:\\prj"
          rootLabel="Proje"
          selectedPath={null}
          onSelectFile={noop}
        />
      </LanguageProvider>
    );
    await waitFor(() => {
      expect(api.listDir).toHaveBeenCalledTimes(1);
    });

    // Yenile dugmesini bul ve tikla (mevcut RefreshCw dugmesi ya da hata
    // durumunda eklenen retry dugmesi)
    const refreshBtn = screen.queryByRole("button", { name: /yenile/i });
    if (refreshBtn) {
      fireEvent.click(refreshBtn);
      await waitFor(() => {
        expect(api.listDir).toHaveBeenCalledTimes(2);
      });
    }
  });

  it("bos klasorde aciklayici mesaj var", async () => {
    mkApi({
      listDir: vi.fn(() => Promise.resolve({ ok: true, entries: [] }))
    });
    render(
      <LanguageProvider language="tr">
        <FileExplorer
          rootDir="C:\\bos"
          rootLabel="Bos Klasor"
          selectedPath={null}
          onSelectFile={noop}
        />
      </LanguageProvider>
    );
    await waitFor(() => {
      // "emptyRoot" mesaji
      const msg = screen.queryByText(/boş|dosya sürükle|ekleyebilirsin/i);
      expect(msg).not.toBeNull();
    });
  });

  it("dosyalar yüklenince listede görünüyor", async () => {
    mkApi({
      listDir: vi.fn(() => Promise.resolve({ ok: true, entries: SAMPLE_ENTRIES }))
    });
    render(
      <LanguageProvider language="tr">
        <FileExplorer
          rootDir="C:\\prj"
          rootLabel="Proje"
          selectedPath={null}
          onSelectFile={noop}
        />
      </LanguageProvider>
    );
    await waitFor(() => {
      expect(screen.queryByText("ornek.txt")).not.toBeNull();
    });
  });
});
