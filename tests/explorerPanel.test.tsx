// @vitest-environment jsdom
/**
 * ExplorerPanel bileşeni testleri.
 * Sahte window.api ile gerçek SAP çağrısı YAPILMAZ.
 */

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LanguageProvider } from "../src/i18n";
import ExplorerPanel from "../src/components/ExplorerPanel";
import { SYSTEM_DRAFT_EVENT } from "../src/lib/systemDraft";
import type {
  AdtPackageResult,
  AdtSearchResult,
  AdtSingleSourceResult,
  AdtWhereUsedResult,
  AdtRevisionsResult,
} from "../app-electron/shared/sapReadTypes";

const win = window as unknown as { api: unknown };
const originalApi = win.api;

function fakeApi(impl: Record<string, unknown> = {}) {
  return new Proxy(
    {},
    {
      get: (_t, k) => {
        if (typeof k !== "string") return undefined;
        if (k in impl) return impl[k];
        return k.startsWith("on") ? () => () => {} : () => new Promise(() => {});
      }
    }
  );
}

const PKG_RESULT: AdtPackageResult = {
  ok: true,
  package: "ZPACK",
  count: 2,
  objects: [
    { name: "ZCL_TEST", type: "CLAS", description: "Test sınıfı" },
    { name: "ZPROG", type: "PROG", description: "Test programı" },
  ],
};

const SEARCH_RESULT: AdtSearchResult = {
  ok: true,
  count: 1,
  objects: [{ name: "ZCL_MY_CLASS", type: "CLAS", description: "My class" }],
};

const SOURCE_RESULT: AdtSingleSourceResult = {
  ok: true,
  source: "CLASS zcl_test DEFINITION.\nMETHOD hello.\nENDMETHOD.\nENDCLASS.",
};

const WHERE_USED_RESULT: AdtWhereUsedResult = {
  ok: true,
  usages: [
    { name: "ZPROG_USING", type: "PROG", description: "Kullanan program" },
  ],
};

const REVISIONS_RESULT: AdtRevisionsResult = {
  ok: true,
  revisions: [
    { date: "2026-12-28T10:00:00Z", version: "v3", versionTitle: "Son değişiklik" },
  ],
};

function renderExplorer(projectDir: string | null) {
  return render(
    <LanguageProvider language="tr">
      <ExplorerPanel projectDir={projectDir} />
    </LanguageProvider>
  );
}

beforeEach(() => {
  win.api = fakeApi({
    sapReadListPackage: () => Promise.resolve(PKG_RESULT),
    sapReadSearchObjects: () => Promise.resolve(SEARCH_RESULT),
    sapReadSingleSource: () => Promise.resolve(SOURCE_RESULT),
    sapReadWhereUsed: () => Promise.resolve(WHERE_USED_RESULT),
    sapReadRevisions: () => Promise.resolve(REVISIONS_RESULT),
  });
});

afterEach(() => {
  cleanup();
  win.api = originalApi;
});

describe("ExplorerPanel — projectDir null", () => {
  it("bağlı değil mesajı gösterir", () => {
    renderExplorer(null);
    expect(screen.getByText(/Sistem bağlı değil\./i)).toBeTruthy();
  });
});

describe("ExplorerPanel — başlık", () => {
  it("Gezgin başlığı ve iki giriş alanı görünüyor", () => {
    renderExplorer("/proj/sap");
    expect(screen.getByText("Gezgin")).toBeTruthy();
    // Paket ve arama girişleri
    expect(screen.getByRole("textbox", { name: /Paket adı/i })).toBeTruthy();
    expect(screen.getByRole("textbox", { name: /Nesne ara/i })).toBeTruthy();
  });
});

describe("ExplorerPanel — paket yükleme", () => {
  it("paket adı girip Paketi Aç düğmesi nesne listesini getiriyor", async () => {
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Paket adı/i }) as HTMLInputElement;

    await act(async () => {
      fireEvent.change(input, { target: { value: "ZPACK" } });
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Paketi Aç/i }));
    });

    await waitFor(() => expect(screen.queryByText("ZCL_TEST")).toBeTruthy());
    expect(screen.getByText("ZPROG")).toBeTruthy();
    expect(screen.getByText("Test sınıfı")).toBeTruthy();
  });

  it("Enter tuşu paket yüklüyor", async () => {
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Paket adı/i });

    await act(async () => {
      fireEvent.change(input, { target: { value: "ZPACK" } });
      fireEvent.keyDown(input, { key: "Enter" });
    });

    await waitFor(() => expect(screen.queryByText("ZCL_TEST")).toBeTruthy());
  });

  it("paket boşsa listede boş durum görünüyor", async () => {
    win.api = fakeApi({
      sapReadListPackage: () => Promise.resolve({ ok: true, package: "ZEMPTY", count: 0, objects: [] }),
      sapReadSearchObjects: () => new Promise(() => {}),
      sapReadSingleSource: () => new Promise(() => {}),
      sapReadWhereUsed: () => new Promise(() => {}),
      sapReadRevisions: () => new Promise(() => {}),
    });
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Paket adı/i });

    await act(async () => {
      fireEvent.change(input, { target: { value: "ZEMPTY" } });
      fireEvent.click(screen.getByRole("button", { name: /Paketi Aç/i }));
    });

    await waitFor(() => expect(screen.queryByText(/Paket boş\./i)).toBeTruthy());
  });

  it("paket hata durumunda hata mesajı görünüyor", async () => {
    win.api = fakeApi({
      sapReadListPackage: () => Promise.resolve({ ok: false, error: "Paket bulunamadı" }),
      sapReadSearchObjects: () => new Promise(() => {}),
      sapReadSingleSource: () => new Promise(() => {}),
      sapReadWhereUsed: () => new Promise(() => {}),
      sapReadRevisions: () => new Promise(() => {}),
    });
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Paket adı/i });

    await act(async () => {
      fireEvent.change(input, { target: { value: "ZNONE" } });
      fireEvent.click(screen.getByRole("button", { name: /Paketi Aç/i }));
    });

    await waitFor(() => expect(screen.queryByText(/Paket bulunamadı/i)).toBeTruthy());
  });
});

describe("ExplorerPanel — arama", () => {
  it("arama sorgusu ile Ara düğmesi sonuç listesini getiriyor", async () => {
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Nesne ara/i });

    await act(async () => {
      fireEvent.change(input, { target: { value: "ZCL_*" } });
      fireEvent.click(screen.getByRole("button", { name: /^Ara$/i }));
    });

    await waitFor(() => expect(screen.queryByText("ZCL_MY_CLASS")).toBeTruthy());
  });

  it("sonuç yoksa boş durum görünüyor", async () => {
    win.api = fakeApi({
      sapReadListPackage: () => new Promise(() => {}),
      sapReadSearchObjects: () => Promise.resolve({ ok: true, count: 0, objects: [] }),
      sapReadSingleSource: () => new Promise(() => {}),
      sapReadWhereUsed: () => new Promise(() => {}),
      sapReadRevisions: () => new Promise(() => {}),
    });
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Nesne ara/i });

    await act(async () => {
      fireEvent.change(input, { target: { value: "ZNOTFOUND" } });
      fireEvent.click(screen.getByRole("button", { name: /^Ara$/i }));
    });

    await waitFor(() => expect(screen.queryByText(/Sonuç bulunamadı\./i)).toBeTruthy());
  });
});

describe("ExplorerPanel — nesne detay sekmesi", () => {
  async function openObjectDetail() {
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Paket adı/i });
    await act(async () => {
      fireEvent.change(input, { target: { value: "ZPACK" } });
      fireEvent.click(screen.getByRole("button", { name: /Paketi Aç/i }));
    });
    // Listenin yüklenmesini bekle
    await waitFor(() => expect(screen.queryAllByText("ZCL_TEST").length).toBeGreaterThan(0));
    // Listedeki butona tıkla (ilk eleman: list item, type=button)
    const listBtn = screen
      .getAllByRole("button")
      .find((b) => b.textContent?.includes("ZCL_TEST") && b.textContent?.includes("CLAS"));
    await act(async () => {
      fireEvent.click(listBtn!);
    });
  }

  it("nesneye tıklayınca Kaynak sekmesi otomatik yükleniyor", async () => {
    await openObjectDetail();
    // Kaynak kodu <pre> içinde yükleniyor; fixture'da "ENDCLASS" anahtar kelimesi var
    await waitFor(() => {
      const pre = document.querySelector("pre");
      expect(pre?.textContent).toContain("zcl_test");
    });
  });

  it("Nerede Kullanılıyor sekmesine geçince kullanım listesi yükleniyor", async () => {
    await openObjectDetail();
    // Kaynak yüklensin (<pre> hazır)
    await waitFor(() => {
      const pre = document.querySelector("pre");
      expect(pre?.textContent).toContain("zcl_test");
    });

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: /Nerede Kullanılıyor/i }));
    });

    await waitFor(() => expect(screen.queryByText("ZPROG_USING")).toBeTruthy());
    expect(screen.getByText("Kullanan program")).toBeTruthy();
  });

  it("Sürüm Geçmişi sekmesine geçince revizyon listesi yükleniyor", async () => {
    await openObjectDetail();
    await waitFor(() => {
      const pre = document.querySelector("pre");
      expect(pre?.textContent).toContain("zcl_test");
    });

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: /Sürüm Geçmişi/i }));
    });

    await waitFor(() => expect(screen.queryByText("v3")).toBeTruthy());
    expect(screen.getByText("Son değişiklik")).toBeTruthy();
  });
});

describe("ExplorerPanel — Sohbette açıkla düğmesi", () => {
  it("nesne seçili iken axet:system-draft olayı ateşleniyor", async () => {
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Paket adı/i });
    await act(async () => {
      fireEvent.change(input, { target: { value: "ZPACK" } });
      fireEvent.click(screen.getByRole("button", { name: /Paketi Aç/i }));
    });
    await waitFor(() => expect(screen.queryByText("ZCL_TEST")).toBeTruthy());
    await act(async () => {
      fireEvent.click(screen.getByText("ZCL_TEST"));
    });
    await waitFor(() => expect(screen.queryByText(/Sohbette açıkla/i)).toBeTruthy());

    const listener = vi.fn();
    window.addEventListener(SYSTEM_DRAFT_EVENT, listener);
    try {
      await act(async () => {
        fireEvent.click(screen.getByTitle(/Sohbette açıkla/i));
      });
      expect(listener).toHaveBeenCalledOnce();
      const event = listener.mock.calls[0][0] as CustomEvent;
      expect(event.detail.text).toContain("ZCL_TEST");
      expect(event.detail.text).toContain("CLAS");
    } finally {
      window.removeEventListener(SYSTEM_DRAFT_EVENT, listener);
    }
  });
});

describe("ExplorerPanel — sunucu kapalı", () => {
  it("serverDown mesajı görünüyor", async () => {
    win.api = fakeApi({
      sapReadListPackage: () =>
        Promise.resolve({ ok: false, serverDown: true, error: "ECONNREFUSED" }),
      sapReadSearchObjects: () => new Promise(() => {}),
      sapReadSingleSource: () => new Promise(() => {}),
      sapReadWhereUsed: () => new Promise(() => {}),
      sapReadRevisions: () => new Promise(() => {}),
    });
    renderExplorer("/proj/sap");
    const input = screen.getByRole("textbox", { name: /Paket adı/i });
    await act(async () => {
      fireEvent.change(input, { target: { value: "ZPACK" } });
      fireEvent.click(screen.getByRole("button", { name: /Paketi Aç/i }));
    });
    await waitFor(() =>
      expect(screen.queryByText(/ADT sunucusu çalışmıyor\./i)).toBeTruthy()
    );
  });
});
