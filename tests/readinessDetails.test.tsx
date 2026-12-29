// @vitest-environment jsdom
//
// ReadinessHome ayrıntılar geçiş düğmesi (Item 4).
// TDD: önce başarısız, implementasyon sonrası geçer.

import { act, cleanup, render, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LanguageProvider } from "../src/i18n";
import type { DoctorReport } from "../app-electron/shared/types";

let _drReporter: ((r: DoctorReport | null) => void) | null = null;

vi.mock("../src/components/DoctorSection", () => ({
  default: ({ onReport }: { onReport?: (r: DoctorReport | null) => void }) => {
    _drReporter = onReport ?? null;
    return null;
  }
}));
vi.mock("../src/components/ProjectBriefSection", () => ({ default: () => null }));
vi.mock("../src/components/SkillsSection", () => ({ default: () => null }));
vi.mock("../src/components/SapContextSection", () => ({ default: () => null }));

(window as unknown as Record<string, unknown>).api = {
  listDir: vi.fn().mockResolvedValue({ ok: true, entries: [] })
};

const DOCTOR_OK = {
  rows: [{ id: "axetCode", status: "ok", detail: "ok" }],
  python: null,
  missingPackages: [],
  checkedAt: Date.now()
} as unknown as DoctorReport;

const FULL_CONFIG = {
  language: "tr",
  skillProfile: "module-consultant",
  projectsBaseDir: "C:\\Projects"
} as unknown as import("../app-electron/shared/types").AppConfig;

const PARTIAL_CONFIG = {
  language: null,
  skillProfile: null,
  projectsBaseDir: ""
} as unknown as import("../app-electron/shared/types").AppConfig;

import ReadinessHome from "../src/components/ReadinessHome";

function mountHome({ config = PARTIAL_CONFIG, everConnected = false } = {}) {
  render(
    <LanguageProvider language="tr">
      <ReadinessHome
        projectDir={(config as unknown as Record<string, string>).projectsBaseDir ?? null}
        skillProfile={null}
        config={config}
        everConnected={everConnected}
        onOpenSettings={vi.fn()}
        onOpenRoleModal={vi.fn()}
        onGoToLogon={vi.fn()}
      />
    </LanguageProvider>
  );
}

afterEach(() => {
  cleanup();
  _drReporter = null;
  vi.clearAllMocks();
  document.body.innerHTML = "";
});

describe("ReadinessHome ayrıntılar geçiş düğmesi (Item 4)", () => {
  it("ayrıntılar geçiş düğmesi var ve aria-controls=readiness-details", async () => {
    mountHome({ config: PARTIAL_CONFIG });
    await act(async () => { _drReporter?.(DOCTOR_OK); });
    const toggleBtn = document.querySelector(
      '[aria-controls="readiness-details"]'
    ) as HTMLElement | null;
    expect(toggleBtn).not.toBeNull();
  });

  it("adımlar eksikse ayrıntılar açık (aria-expanded=true)", async () => {
    mountHome({ config: PARTIAL_CONFIG });
    await act(async () => { _drReporter?.(DOCTOR_OK); });
    const toggleBtn = document.querySelector(
      '[aria-controls="readiness-details"]'
    ) as HTMLElement | null;
    expect(toggleBtn?.getAttribute("aria-expanded")).toBe("true");
  });

  it("tüm adımlar tamamsa ayrıntılar otomatik kapanıyor (aria-expanded=false)", async () => {
    mountHome({ config: FULL_CONFIG, everConnected: true });
    await act(async () => { _drReporter?.(DOCTOR_OK); });
    const toggleBtn = document.querySelector(
      '[aria-controls="readiness-details"]'
    ) as HTMLElement | null;
    expect(toggleBtn?.getAttribute("aria-expanded")).toBe("false");
  });

  it("kapalıyken geçiş düğmesine basınca aria-expanded true oluyor", async () => {
    mountHome({ config: FULL_CONFIG, everConnected: true });
    await act(async () => { _drReporter?.(DOCTOR_OK); });
    const toggleBtn = document.querySelector(
      '[aria-controls="readiness-details"]'
    ) as HTMLElement | null;
    if (!toggleBtn) return; // test guard
    expect(toggleBtn.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggleBtn);
    await waitFor(() => {
      expect(toggleBtn.getAttribute("aria-expanded")).toBe("true");
    });
  });
});
