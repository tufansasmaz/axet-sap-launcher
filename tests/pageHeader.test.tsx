// @vitest-environment jsdom
//
// PageHeader: başlık + açıklama + eylem yuvası doğru render.
// AppInfoBox: her uygulama için çevirilerin var olduğunu ve
// SAP/çıktı bilgisinin doğru gözüktüğünü kontrol eder.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { LanguageProvider } from "../src/i18n";
import { PageHeader } from "../src/ui/PageHeader";
import { AppInfoBox } from "../src/apps/AppInfoBox";
import { APPS } from "../src/apps/catalog";
import { tr } from "../src/i18n/tr";
import { en } from "../src/i18n/en";

afterEach(cleanup);

function wrap(node: React.ReactNode) {
  return render(<LanguageProvider language="tr">{node}</LanguageProvider>);
}

// --- PageHeader -----------------------------------------------------------

describe("PageHeader", () => {
  it("başlık render ediliyor", () => {
    wrap(<PageHeader title="Uygulamalar" />);
    expect(screen.getByRole("heading", { name: "Uygulamalar" })).toBeTruthy();
  });

  it("açıklama isteğe bağlı: yoksa boş header", () => {
    wrap(<PageHeader title="Test" />);
    expect(screen.queryByRole("paragraph")).toBeNull();
  });

  it("açıklama varsa gösteriliyor", () => {
    wrap(<PageHeader title="Başlık" description="Kısa açıklama" />);
    expect(screen.getByText("Kısa açıklama")).toBeTruthy();
  });

  it("actions slotu render ediliyor", () => {
    wrap(
      <PageHeader
        title="Başlık"
        actions={<button type="button">Ara</button>}
      />
    );
    expect(screen.getByRole("button", { name: "Ara" })).toBeTruthy();
  });
});

// --- AppInfoBox çeviri bütünlüğü ------------------------------------------

const hasKey = (key: string) =>
  Object.prototype.hasOwnProperty.call(tr, key) &&
  Object.prototype.hasOwnProperty.call(en, key);

describe("AppInfoBox çeviri bütünlüğü", () => {
  it("her uygulama için infoWhen anahtarı tr ve en'de var", () => {
    for (const app of APPS) {
      expect(hasKey(app.infoWhen), `${app.id}: ${app.infoWhen}`).toBe(true);
    }
  });

  it("bilgi kutusu etiket anahtarları tr ve en'de var", () => {
    const labels = [
      "apps.info.label.what",
      "apps.info.label.when",
      "apps.info.label.needs",
      "apps.info.label.produces",
      "apps.info.label.sap",
      "apps.info.sap.none",
      "apps.info.sap.reads",
      "apps.info.sap.optional",
      "apps.info.sap.writes",
      "apps.info.output.docx",
      "apps.info.output.md",
      "apps.info.output.html",
      "apps.info.output.xlsx",
      "apps.info.output.source",
      "apps.info.output.savedTo"
    ] as const;
    for (const key of labels) {
      expect(hasKey(key), key).toBe(true);
    }
  });

  it("SAP erişen her uygulama için SAP satırı görünüyor", () => {
    const sapApps = APPS.filter((a) => a.system !== "none");
    for (const app of sapApps) {
      const { unmount } = wrap(<AppInfoBox app={app} />);
      // SAP etiketi görünüyor mu?
      expect(screen.getByText(tr["apps.info.label.sap"]), app.id).toBeTruthy();
      unmount();
    }
  });

  it("SAP erişmeyen uygulama için SAP satırı yok", () => {
    const noSapApps = APPS.filter((a) => a.system === "none").slice(0, 3);
    for (const app of noSapApps) {
      const { unmount } = wrap(<AppInfoBox app={app} />);
      expect(screen.queryByText(tr["apps.info.label.sap"]), app.id).toBeNull();
      unmount();
    }
  });

  it("RAP Companion SAP 'yazar' etiketini gösteriyor", () => {
    const rap = APPS.find((a) => a.id === "rap")!;
    wrap(<AppInfoBox app={rap} />);
    expect(screen.getByText(tr["apps.info.sap.writes"])).toBeTruthy();
  });
});
