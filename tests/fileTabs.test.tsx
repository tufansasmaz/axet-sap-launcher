// @vitest-environment jsdom
//
// D8: Dosya sekmeleri <div onClick> yerine <button> elementi olmali (erisim/klavye).
// TDD: bu testler once basarisiz, FileTabs bileseni olusturulunca gecer.

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LanguageProvider } from "../src/i18n";
import FileTabs from "../src/components/FileTabs";

afterEach(() => {
  cleanup();
});

const files = [
  { path: "C:\\docs\\a.ts", name: "a.ts" },
  { path: "C:\\docs\\b.md", name: "b.md" }
];

function mount(
  activePath: string | null,
  onSelect = vi.fn(),
  onClose = vi.fn()
) {
  render(
    <LanguageProvider language="tr">
      <FileTabs files={files} activeFilePath={activePath} onSelect={onSelect} onClose={onClose} />
    </LanguageProvider>
  );
  return { onSelect, onClose };
}

describe("FileTabs D8: semantic button elements", () => {
  it("dosya sekmesi div degil button olarak render edilir", () => {
    mount("C:\\docs\\a.ts");
    // "a.ts" sekmesi bir button olmali
    const btn = screen.getByRole("button", { name: /a\.ts/i });
    expect(btn.tagName).toBe("BUTTON");
  });

  it("aktif sekmenin ARIA secili isaretlenmis", () => {
    mount("C:\\docs\\a.ts");
    const btn = screen.getByRole("button", { name: /a\.ts/i });
    expect(btn.getAttribute("aria-pressed")).toBe("true");
    // Diger sekme secili degil
    const btn2 = screen.getByRole("button", { name: /b\.md/i });
    expect(btn2.getAttribute("aria-pressed")).toBe("false");
  });

  it("sekmeye tiklaninca onSelect cagrilir", () => {
    const { onSelect } = mount("C:\\docs\\a.ts");
    fireEvent.click(screen.getByRole("button", { name: /b\.md/i }));
    expect(onSelect).toHaveBeenCalledWith("C:\\docs\\b.md");
  });

  it("kapat dügmesine tiklaninca onClose cagrilir; onSelect tetiklenmez", () => {
    const { onSelect, onClose } = mount("C:\\docs\\a.ts");
    // "Sekmeyi kapat (Ctrl+W)" title'li span (docTabs.closeTabTitle)
    const closeBtns = screen.getAllByTitle("Sekmeyi kapat (Ctrl+W)");
    fireEvent.click(closeBtns[0]);
    expect(onClose).toHaveBeenCalledWith("C:\\docs\\a.ts");
    expect(onSelect).not.toHaveBeenCalled();
  });
});
