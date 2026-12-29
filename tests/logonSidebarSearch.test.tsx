// @vitest-environment jsdom
//
// Y3: arama durumu App.tsx'ten LogonSidebar'a tasinmali.
// TDD: bu testler once basarisiz (props interface'de search/onSearchChange var),
// tasininca gecer.

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LanguageProvider } from "../src/i18n";
import LogonSidebar, { type LogonSidebarProps } from "../src/components/LogonSidebar";
import type { SapNode, SapService } from "../app-electron/shared/types";

afterEach(() => {
  cleanup();
});

const SERVICE: SapService = {
  uuid: "item-1",
  name: "S4D Gelistirme",
  host: "s4d.example.com",
  systemId: "S4D",
  type: "SAPGUI",
  port: 3200,
  raw: "",
  routerId: null,
  routerString: null,
  username: "TESTUSER"
};

const CUSTOMERS: SapNode[] = [
  { uuid: "cust-1", name: "Acme", nodes: [], items: [{ uuid: "item-1", service: SERVICE }] },
  {
    uuid: "cust-2",
    name: "Beta Corp",
    nodes: [],
    items: [
      {
        uuid: "item-2",
        service: { ...SERVICE, uuid: "item-2", name: "P01 Canli", systemId: "P01" }
      }
    ]
  }
];

// search / onSearchChange / searchInputRef olmadan props olustur.
// Bu tur derleme hatalı verirse props interface henuz guncellenmedigi anlamina gelir.
type InternalSearchProps = Omit<LogonSidebarProps, "search" | "onSearchChange" | "searchInputRef">;

function mount() {
  const props: InternalSearchProps = {
    mode: "systems",
    onModeChange: vi.fn(),
    files: null,
    loading: false,
    customers: CUSTOMERS,
    recentEntries: [],
    selectedUuid: null,
    connectivity: {},
    tierOverrides: {},
    onSelect: vi.fn(),
    onAddSystem: vi.fn(),
    onRefreshFromSapLogon: vi.fn(),
    onReloadList: vi.fn()
  };
  render(
    <LanguageProvider language="tr">
      <LogonSidebar {...(props as LogonSidebarProps)} />
    </LanguageProvider>
  );
  return props;
}

describe("Y3: arama icsel durum", () => {
  it("search prop olmadan render olur", () => {
    mount();
    // Arama kutusu hala var olmali
    expect(screen.getByRole("textbox")).toBeTruthy();
  });

  it("arama kutusuna yazinca icsel durum guncellenir; dis prop gerekmez", async () => {
    mount();
    const input = screen.getByRole("textbox") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "P01" } });
    // Icsel state guncellenince input degeri degisir
    await waitFor(() => expect(input.value).toBe("P01"));
  });

  it("arama filtreler: eslesen musteri/sistem gorunur, eslesmeyenler gizlenir", async () => {
    mount();
    const input = screen.getByRole("textbox") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "P01" } });
    // "Beta Corp" veya "P01 Canli" gorunmeli, "S4D" gizlenmeli
    await waitFor(() => expect(screen.queryByText("S4D Gelistirme")).toBeNull());
  });

  it("Escape aramayı iceriden temizliyor", async () => {
    mount();
    const input = screen.getByRole("textbox") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "P01" } });
    await waitFor(() => expect(input.value).toBe("P01"));
    fireEvent.keyDown(input, { key: "Escape" });
    await waitFor(() => expect(input.value).toBe(""));
  });
});
