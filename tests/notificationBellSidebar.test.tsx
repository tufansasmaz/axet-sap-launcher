// @vitest-environment jsdom
//
// Bildirim zili Sidebar'a taşındı (kullanıcı isteği, 2026-12-29).
// TitleBar'da artık yok; Sidebar'da mod ızgarasının sağındaki daralt
// düğmesinin altında hem açık hem daraltılmış durumda görünüyor.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { LanguageProvider } from "../src/i18n";
import Sidebar from "../src/shell/Sidebar";
import type { SidebarFooterProps } from "../src/shell/SidebarFooter";
import { vi } from "vitest";

afterEach(cleanup);

function footerProps(): SidebarFooterProps {
  return {
    dashboardOpen: false,
    onOpenDashboard: vi.fn(),
    readinessOpen: false,
    readinessFault: false,
    onOpenReadiness: vi.fn(),
    connectorCount: 0,
    onOpenConnections: vi.fn(),
    theme: "dark",
    language: "TR",
    onToggleTheme: vi.fn(),
    onToggleLanguage: vi.fn(),
    onOpenSettings: vi.fn()
  };
}

const bellNode = <button type="button" data-testid="zil">Zil</button>;

describe("Bildirim zili — Sidebar'a taşındı", () => {
  it("açık kenar çubuğunda zil daralt düğmesinin altında görünüyor", () => {
    render(
      <LanguageProvider language="tr">
        <Sidebar
          mode="axetCode"
          readinessOpen={false}
          onModeChange={vi.fn()}
          footer={footerProps()}
          width={264}
          collapsed={false}
          onWidthCommit={vi.fn()}
          onCollapsedChange={vi.fn()}
          notificationBell={bellNode}
        >
          <div>içerik</div>
        </Sidebar>
      </LanguageProvider>
    );
    const zil = screen.getByTestId("zil");
    expect(zil).toBeTruthy();
    // Zil, daralt düğmesinin SONRASINDA (DOM sırasında aşağısında) olmalı
    const collapse = screen.getByRole("button", { name: "Kenar çubuğunu daralt" });
    expect(
      collapse.compareDocumentPosition(zil) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  it("daraltılmış şeritte zil genişlet düğmesinin altında görünüyor", () => {
    render(
      <LanguageProvider language="tr">
        <Sidebar
          mode="axetCode"
          readinessOpen={false}
          onModeChange={vi.fn()}
          footer={footerProps()}
          width={264}
          collapsed={true}
          onWidthCommit={vi.fn()}
          onCollapsedChange={vi.fn()}
          notificationBell={bellNode}
        >
          <div>içerik</div>
        </Sidebar>
      </LanguageProvider>
    );
    const zil = screen.getByTestId("zil");
    expect(zil).toBeTruthy();
    const expand = screen.getByRole("button", { name: "Kenar çubuğunu genişlet" });
    expect(
      expand.compareDocumentPosition(zil) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  it("zil verilmezse ek eleman yok", () => {
    render(
      <LanguageProvider language="tr">
        <Sidebar
          mode="axetCode"
          readinessOpen={false}
          onModeChange={vi.fn()}
          footer={footerProps()}
          width={264}
          collapsed={false}
          onWidthCommit={vi.fn()}
          onCollapsedChange={vi.fn()}
        >
          <div>içerik</div>
        </Sidebar>
      </LanguageProvider>
    );
    expect(screen.queryByTestId("zil")).toBeNull();
  });
});
