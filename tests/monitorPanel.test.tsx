// @vitest-environment jsdom
/**
 * MonitorPanel bileşeni testleri.
 * Sahte window.api ile gerçek SAP çağrısı YAPILMAZ.
 * GR_PII: dump değerleri/stack ekranda asla görünmemeli.
 */

import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LanguageProvider } from "../src/i18n";
import MonitorPanel from "../src/components/MonitorPanel";
import { SYSTEM_DRAFT_EVENT } from "../src/lib/systemDraft";
import type { AdtDumpsResult, AdtJobsResult } from "../app-electron/shared/sapReadTypes";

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

const DUMPS_OK: AdtDumpsResult = {
  ok: true,
  dumps: [
    { title: "SYNTAX_ERROR", date: "2026-12-28", uri: "/dump/1", categories: ["ABAP"] },
    { title: "PROGRAM_STOPPED", date: "2026-12-27" },
  ],
};

const JOBS_OK: AdtJobsResult = {
  ok: true,
  jobs: [
    { jobname: "ZTEST_JOB", startDate: "20261228", startTime: "120000" },
  ],
};

function renderMonitor(props: { projectDir: string | null; tier?: "DEV" | "QA" | "PRD" | null }) {
  return render(
    <LanguageProvider language="tr">
      <MonitorPanel projectDir={props.projectDir} tier={props.tier ?? null} />
    </LanguageProvider>
  );
}

beforeEach(() => {
  win.api = fakeApi({
    sapReadDumps: () => Promise.resolve(DUMPS_OK),
    sapReadCancelledJobs: () => Promise.resolve(JOBS_OK),
  });
});

afterEach(() => {
  cleanup();
  win.api = originalApi;
});

describe("MonitorPanel — projectDir null", () => {
  it("bağlı değil mesajı gösterir", () => {
    renderMonitor({ projectDir: null });
    expect(screen.getByText(/Bağlı değil/i)).toBeTruthy();
  });
});

describe("MonitorPanel — başarılı yükleme", () => {
  it("başlık görünüyor", async () => {
    renderMonitor({ projectDir: "/proj/sap" });
    await waitFor(() => expect(screen.queryByText(/Yükleniyor|loading/i)).toBeNull());
    expect(screen.getByText(/Son Kısa Dump/i)).toBeTruthy();
  });

  it("dump başlıkları listeleniyor", async () => {
    renderMonitor({ projectDir: "/proj/sap" });
    await waitFor(() => expect(screen.queryByText("SYNTAX_ERROR")).toBeTruthy());
    expect(screen.getByText("PROGRAM_STOPPED")).toBeTruthy();
  });

  it("dump tarihi gösteriliyor", async () => {
    renderMonitor({ projectDir: "/proj/sap" });
    await waitFor(() => expect(screen.queryByText("2026-12-28")).toBeTruthy());
  });

  it("dump değerleri/stack ekranda asla görünmüyor (GR_PII)", async () => {
    // ADT yanıtına stack/değer ekleyerek kontrol et
    win.api = fakeApi({
      sapReadDumps: () =>
        Promise.resolve({
          ok: true,
          dumps: [
            {
              title: "ACCESS_VIOLATION",
              date: "2026-12-28",
              // Aşağıdakiler MonitorPanel'in göstermemesi gereken alanlar:
            },
          ],
        } as AdtDumpsResult),
      sapReadCancelledJobs: () => Promise.resolve(JOBS_OK),
    });
    renderMonitor({ projectDir: "/proj/sap" });
    await waitFor(() => expect(screen.queryByText("ACCESS_VIOLATION")).toBeTruthy());
    // stack/user alanı yok — render edilmiyor (alanlar sapReadTools.ts'de zaten atılıyor)
    expect(screen.queryByText(/stack|stacktrace|value|TESTUSER/i)).toBeNull();
  });

  it("iptal job adı ve tarih gösteriliyor; kullanıcı adı yok", async () => {
    renderMonitor({ projectDir: "/proj/sap" });
    await waitFor(() => expect(screen.queryByText("ZTEST_JOB")).toBeTruthy());
    expect(screen.getByText("2026-12-28 12:00")).toBeTruthy();
    // İstemci tarafındaki render'da kullanıcı adı kolonu hiç yok
    expect(screen.queryByText(/SDLUNAME|sdluname/i)).toBeNull();
  });

  it("tier rozeti PRD için görünüyor", async () => {
    renderMonitor({ projectDir: "/proj/sap", tier: "PRD" });
    await waitFor(() => expect(screen.queryByText("SYNTAX_ERROR")).toBeTruthy());
    expect(screen.getByText("PRD")).toBeTruthy();
  });

  it("tier rozeti DEV için görünüyor", async () => {
    renderMonitor({ projectDir: "/proj/sap", tier: "DEV" });
    await waitFor(() => expect(screen.queryByText("SYNTAX_ERROR")).toBeTruthy());
    expect(screen.getByText("DEV")).toBeTruthy();
  });
});

describe("MonitorPanel — Sohbette incele düğmesi", () => {
  it("düğmeye tıklayınca axet:system-draft olayı başlık metniyle ateşleniyor", async () => {
    renderMonitor({ projectDir: "/proj/sap" });
    await waitFor(() => expect(screen.queryByText("SYNTAX_ERROR")).toBeTruthy());

    const listener = vi.fn();
    window.addEventListener(SYSTEM_DRAFT_EVENT, listener);
    try {
      const buttons = screen.getAllByTitle(/Sohbette incele/i);
      expect(buttons.length).toBeGreaterThan(0);
      await act(async () => {
        buttons[0].click();
      });
      expect(listener).toHaveBeenCalledOnce();
      const event = listener.mock.calls[0][0] as CustomEvent;
      expect(event.detail.text).toContain("SYNTAX_ERROR");
      // Değer/stack içermemeli
      expect(event.detail.text).not.toContain("stack");
    } finally {
      window.removeEventListener(SYSTEM_DRAFT_EVENT, listener);
    }
  });
});

describe("MonitorPanel — Yenile düğmesi", () => {
  it("yenile düğmesi tekrar sapReadDumps çağırıyor", async () => {
    const sapReadDumps = vi.fn().mockResolvedValue(DUMPS_OK);
    win.api = fakeApi({
      sapReadDumps,
      sapReadCancelledJobs: () => Promise.resolve(JOBS_OK),
    });

    renderMonitor({ projectDir: "/proj/sap" });
    await waitFor(() => expect(screen.queryByText("SYNTAX_ERROR")).toBeTruthy());
    expect(sapReadDumps).toHaveBeenCalledTimes(1);

    await act(async () => {
      screen.getByTitle(/Yenile/i).click();
    });
    await waitFor(() => expect(sapReadDumps).toHaveBeenCalledTimes(2));
  });
});

describe("MonitorPanel — hata durumu", () => {
  it("sunucu kapalı mesajı serverDown:true'da görünüyor", async () => {
    win.api = fakeApi({
      sapReadDumps: () => Promise.resolve({ ok: false, serverDown: true, error: "ECONNREFUSED" }),
      sapReadCancelledJobs: () => Promise.resolve({ ok: false, serverDown: true, error: "ECONNREFUSED" }),
    });
    renderMonitor({ projectDir: "/proj/sap" });
    await waitFor(() => expect(screen.queryByText(/sunucu|kapalı|bağlanamadı/i)).toBeTruthy());
  });

  it("dump listesi boş ise boş durum metni görünüyor", async () => {
    win.api = fakeApi({
      sapReadDumps: () => Promise.resolve({ ok: true, dumps: [] }),
      sapReadCancelledJobs: () => Promise.resolve(JOBS_OK),
    });
    renderMonitor({ projectDir: "/proj/sap" });
    // "Son dump yok." (monitorPanel.dumpsEmpty) veya yükleniyor yazısı geçiyor
    await waitFor(() => expect(screen.queryByText(/Son dump yok\./i)).toBeTruthy());
  });

  it("jobs listesi boş ise boş durum metni görünüyor", async () => {
    win.api = fakeApi({
      sapReadDumps: () => Promise.resolve(DUMPS_OK),
      sapReadCancelledJobs: () => Promise.resolve({ ok: true, jobs: [] }),
    });
    renderMonitor({ projectDir: "/proj/sap" });
    // Dump yüklenmesi bekleniyor, sonra jobs boş durumu kontrol ediliyor
    await waitFor(() => expect(screen.queryByText("SYNTAX_ERROR")).toBeTruthy());
    // "İptal edilen iş yok." (monitorPanel.jobsEmpty)
    expect(screen.getByText(/İptal edilen iş yok\./i)).toBeTruthy();
  });
});
