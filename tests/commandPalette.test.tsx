// @vitest-environment jsdom
//
// Ctrl+K komut paleti: tek kısayolla eylem, sohbet ve SAP sistemi arama.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { filterPaletteItems, type PaletteItem } from "../src/lib/commandPalette";
import CommandPalette from "../src/components/CommandPalette";
import { LanguageProvider } from "../src/i18n";
import { buildPaletteItems } from "../src/components/AppCommandPalette";
import { Modal } from "../src/ui/Modal";
import type { ChatSession } from "../src/stores/chatTypes";
import type { SapService } from "../app-electron/shared/types";
import type { AppSkillAvailability } from "../app-electron/shared/appsTypes";
import type { AppTemplate } from "../src/apps/appTemplates";

afterEach(() => {
  cleanup();
  // ITEMS'in `run`'ları testler arasında paylaşılıyor; sayaçlar taşmasın.
  vi.clearAllMocks();
});

function item(id: string, group: PaletteItem["group"], label: string, hint?: string): PaletteItem {
  return { id, group, label, hint, run: vi.fn() };
}

const ITEMS: PaletteItem[] = [
  item("new", "action", "Yeni sohbet"),
  item("settings", "action", "Ayarlar"),
  item("c1", "chat", "Tedarikçi raporu"),
  item("c2", "chat", "İrsaliye hatası"),
  item("s1", "system", "S4D Geliştirme", "Müşteri A / S4D"),
  item("s2", "system", "S4Q Kalite", "Müşteri A / S4Q")
];

describe("filterPaletteItems", () => {
  it("boş arama her şeyi sırasıyla veriyor", () => {
    expect(filterPaletteItems(ITEMS, "").map((i) => i.id)).toEqual(ITEMS.map((i) => i.id));
  });

  it("büyük/küçük harf ve Türkçe İ/i farkı aramayı bozmuyor", () => {
    expect(filterPaletteItems(ITEMS, "irsaliye").map((i) => i.id)).toEqual(["c2"]);
    expect(filterPaletteItems(ITEMS, "AYAR").map((i) => i.id)).toEqual(["settings"]);
  });

  it("her kelime ayrı aranıyor, ipucu da dahil", () => {
    expect(filterPaletteItems(ITEMS, "müşteri s4q").map((i) => i.id)).toEqual(["s2"]);
  });

  it("başı tutan önce geliyor, grup sırası korunuyor", () => {
    const items = [item("a", "chat", "Rapor taslağı"), item("b", "chat", "Eski rapor"), item("c", "action", "Raporlar")];
    expect(filterPaletteItems(items, "rapor").map((i) => i.id)).toEqual(["c", "a", "b"]);
  });

  it("grup başına sınır uygulanıyor", () => {
    const many = Array.from({ length: 20 }, (_, n) => item(`c${n}`, "chat", `Sohbet ${n}`));
    expect(filterPaletteItems(many, "sohbet", 5)).toHaveLength(5);
  });
});

function renderPalette(onClose = vi.fn(), items = ITEMS) {
  render(
    <LanguageProvider language="tr">
      <CommandPalette open items={items} onClose={onClose} />
    </LanguageProvider>
  );
  return screen.getByRole("combobox");
}

describe("CommandPalette", () => {
  it("açılınca arama kutusu odakta, gruplar başlıklı", () => {
    const input = renderPalette();
    expect(document.activeElement).toBe(input);
    expect(screen.getByText("Eylemler")).toBeTruthy();
    expect(screen.getByText("Sohbetler")).toBeTruthy();
    expect(screen.getByText("Sistemler")).toBeTruthy();
  });

  it("yazınca süzüyor, Enter ilk sonucu çalıştırıp kapatıyor", () => {
    const onClose = vi.fn();
    const input = renderPalette(onClose);
    fireEvent.change(input, { target: { value: "s4q" } });
    expect(screen.queryByText("Ayarlar")).toBeNull();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(ITEMS[5].run).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("oklar seçimi gezdiriyor ve sona gelince başa dönüyor", () => {
    const input = renderPalette();
    fireEvent.change(input, { target: { value: "s4" } });
    const options = () => screen.getAllByRole("option");
    expect(options()[0].getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(options()[1].getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(options()[0].getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(options()[1].getAttribute("aria-selected")).toBe("true");
    expect(input.getAttribute("aria-activedescendant")).toBe(options()[1].id);
  });

  it("Escape kapatıyor, hiçbir şey çalıştırmıyor", () => {
    const onClose = vi.fn();
    const input = renderPalette(onClose);
    fireEvent.keyDown(input, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
    expect(ITEMS.some((i) => (i.run as ReturnType<typeof vi.fn>).mock.calls.length > 0)).toBe(false);
  });

  it("tıklama çalıştırıyor; sonuç yoksa bunu söylüyor", () => {
    const onClose = vi.fn();
    const input = renderPalette(onClose);
    fireEvent.click(screen.getByText("Tedarikçi raporu"));
    expect(ITEMS[2].run).toHaveBeenCalled();
    fireEvent.change(input, { target: { value: "zzzz" } });
    expect(screen.getByText("Sonuç yok")).toBeTruthy();
  });
});

describe("CommandPalette — Modal ile yığın etkileşimi (Is 5)", () => {
  it("palet açıkken altta açık Modal varsa Escape yalnız paleti kapatır", () => {
    const onModalClose = vi.fn();
    const onPaletteClose = vi.fn();
    render(
      <LanguageProvider language="tr">
        <Modal open title="Alt Modal" onClose={onModalClose}>
          <button type="button">Modal içi</button>
        </Modal>
        <CommandPalette open items={ITEMS} onClose={onPaletteClose} />
      </LanguageProvider>
    );
    const input = screen.getByRole("combobox");
    fireEvent.keyDown(input, { key: "Escape" });
    expect(onPaletteClose).toHaveBeenCalledTimes(1);
    expect(onModalClose).not.toHaveBeenCalled();
  });

  it("Tab odak paletin içinde kalır (dışarıdan çekiyor)", () => {
    render(
      <LanguageProvider language="tr">
        <CommandPalette open items={ITEMS} onClose={vi.fn()} />
      </LanguageProvider>
    );
    const outside = document.createElement("button");
    document.body.appendChild(outside);
    outside.focus();
    expect(document.activeElement).toBe(outside);
    fireEvent.keyDown(outside, { key: "Tab" });
    expect(document.activeElement).toBe(screen.getByRole("combobox"));
  });

  it("combobox odaktayken Tab paletin içinde kalıyor (tek odaklanabilir öğe kendisine dönüyor)", () => {
    render(
      <LanguageProvider language="tr">
        <CommandPalette open items={ITEMS} onClose={vi.fn()} />
      </LanguageProvider>
    );
    const input = screen.getByRole("combobox");
    input.focus();
    fireEvent.keyDown(input, { key: "Tab" });
    expect(document.activeElement).toBe(input);
  });

  it("combobox odaktayken Shift+Tab da paletin içinde kalıyor", () => {
    render(
      <LanguageProvider language="tr">
        <CommandPalette open items={ITEMS} onClose={vi.fn()} />
      </LanguageProvider>
    );
    const input = screen.getByRole("combobox");
    input.focus();
    fireEvent.keyDown(input, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(input);
  });
});

describe("buildPaletteItems", () => {
  const t = ((key: string, params?: Record<string, string>) =>
    params?.name ? `${key}:${params.name}` : key) as Parameters<typeof buildPaletteItems>[0];
  const actions = {
    setActivity: vi.fn(),
    newChat: vi.fn(),
    openChat: vi.fn(),
    selectSystem: vi.fn(),
    openSettings: vi.fn(),
    reportProblem: vi.fn(),
    toggleTheme: vi.fn(),
    toggleLanguage: vi.fn(),
    openShortcuts: vi.fn(),
    openWhatsNew: vi.fn(),
    openApp: vi.fn(),
    applyTemplate: vi.fn()
  };
  const session = (id: string, title: string, updatedAt: number, projectId: string | null = null) =>
    ({ id, title, updatedAt, projectId }) as unknown as ChatSession;

  /** Tüm yetenekler mevcut, profil = technical-consultant */
  const fullAvail: AppSkillAvailability = {
    profile: "technical-consultant",
    skills: {
      "fs-generator": { known: true, inRole: true, enabled: true },
      "ts-generator": { known: true, inRole: true, enabled: true },
      "spec-review": { known: true, inRole: true, enabled: true },
      "screen-mockup": { known: true, inRole: true, enabled: true },
      "tech-doc": { known: true, inRole: true, enabled: true },
      "test-cases": { known: true, inRole: true, enabled: true },
      "dump-analysis": { known: true, inRole: true, enabled: true },
      "rca": { known: true, inRole: true, enabled: true },
      "fit-gap": { known: true, inRole: true, enabled: true },
      "bbp-creator": { known: true, inRole: true, enabled: true },
      "library-match": { known: true, inRole: true, enabled: true },
      "meeting-notes": { known: true, inRole: true, enabled: true },
      "discovery-summary": { known: true, inRole: true, enabled: true },
      "clean-core-analysis": { known: true, inRole: true, enabled: true },
      "clean-core-equivalent": { known: true, inRole: true, enabled: true },
      "fiori-prototype": { known: true, inRole: true, enabled: true },
      "rap": { known: true, inRole: true, enabled: true }
    }
  };

  it("sohbetler en yeniden eskiye, adsızın da bir adı var; sistemin ipucunda yol ve SID", () => {
    const items = buildPaletteItems(
      t,
      actions,
      [session("a", "Eski", 1), session("b", "  ", 3, "p1"), session("c", "Orta", 2)],
      [{ id: "p1", name: "Proje X", instructions: "", createdAt: 0, updatedAt: 0 }],
      [{ path: ["Müşteri A", "S4"], service: { uuid: "u1", name: "S4D", systemId: "S4D" } as SapService, itemUuid: "i1" }],
      fullAvail,
      [],
      true
    );
    const chats = items.filter((i) => i.group === "chat");
    expect(chats.map((i) => i.label)).toEqual(["palette.untitledChat", "Orta", "Eski"]);
    expect(chats[0].hint).toBe("Proje X");
    const system = items.find((i) => i.group === "system")!;
    expect(system.hint).toBe("Müşteri A / S4 · S4D");
    system.run();
    expect(actions.selectSystem).toHaveBeenCalledWith("u1");
    chats[1].run();
    expect(actions.openChat).toHaveBeenCalledWith("c");
  });

  it("uygulama öğeleri 'app' grubunda ve çalıştırınca openApp çağrılır", () => {
    const items = buildPaletteItems(t, actions, [], [], [], fullAvail, [], true);
    const appItems = items.filter((i) => i.group === "app");
    expect(appItems.length).toBeGreaterThan(0);
    // Erişilebilir bir uygulama bul
    const enabled = appItems.find((i) => !i.disabled)!;
    expect(enabled).toBeTruthy();
    enabled.run();
    expect(actions.openApp).toHaveBeenCalled();
  });

  it("avail=null iken tüm uygulama öğeleri pasif", () => {
    const items = buildPaletteItems(t, actions, [], [], [], null, [], true);
    const appItems = items.filter((i) => i.group === "app");
    expect(appItems.every((i) => i.disabled)).toBe(true);
    expect(appItems.every((i) => !!i.disabledReason)).toBe(true);
  });

  it("sistem gerektiren uygulama hasSystem=false iken pasif", () => {
    const items = buildPaletteItems(t, actions, [], [], [], fullAvail, [], false);
    const appItems = items.filter((i) => i.group === "app");
    // system='required' olan en az bir uygulama pasif olmalı
    const disabledSystemApps = appItems.filter((i) => i.disabled && i.disabledReason === "apps.reason.needSystem");
    expect(disabledSystemApps.length).toBeGreaterThan(0);
  });

  it("şablon öğeleri 'template' grubunda ve label doğru biçimde", () => {
    const tpl: AppTemplate = { id: "t1", appId: "fs", name: "Fatura Şablonu", values: {}, createdAt: 0 };
    const items = buildPaletteItems(t, actions, [], [], [], fullAvail, [tpl], true);
    const tplItems = items.filter((i) => i.group === "template");
    expect(tplItems).toHaveLength(1);
    expect(tplItems[0].label).toContain("Fatura Şablonu");
    expect(tplItems[0].label).toContain("apps.template.palettePrefix");
  });

  it("şablon çalıştırınca applyTemplate çağrılır", () => {
    const tpl: AppTemplate = { id: "t2", appId: "fs", name: "X", values: {}, createdAt: 0 };
    const items = buildPaletteItems(t, actions, [], [], [], fullAvail, [tpl], true);
    const tplItem = items.find((i) => i.group === "template")!;
    tplItem.run();
    expect(actions.applyTemplate).toHaveBeenCalledWith("fs", tpl);
  });

  it("bilinmeyen appId'li şablon paletle listelenmez", () => {
    const tpl: AppTemplate = { id: "t3", appId: "bilinmeyen-999", name: "X", values: {}, createdAt: 0 };
    const items = buildPaletteItems(t, actions, [], [], [], fullAvail, [tpl], true);
    expect(items.filter((i) => i.group === "template")).toHaveLength(0);
  });
});

describe("CommandPalette — pasif öğe davranışı", () => {
  function itemDisabled(id: string, label: string, reason: string): PaletteItem {
    return { id, group: "app", label, disabledReason: reason, disabled: true, run: vi.fn() };
  }

  it("pasif öğe tıklansa da run çağrılmaz", () => {
    const disabledItem = itemDisabled("d1", "Pasif Uygulama", "Rol yok");
    render(
      <LanguageProvider language="tr">
        <CommandPalette open items={[disabledItem]} onClose={vi.fn()} />
      </LanguageProvider>
    );
    fireEvent.click(screen.getByText("Pasif Uygulama"));
    expect(disabledItem.run).not.toHaveBeenCalled();
  });

  it("pasif öğe aria-disabled ve title ile işaretlenir", () => {
    const disabledItem = itemDisabled("d2", "Başka Uygulama", "Rol eksik");
    render(
      <LanguageProvider language="tr">
        <CommandPalette open items={[disabledItem]} onClose={vi.fn()} />
      </LanguageProvider>
    );
    const opt = screen.getByRole("option");
    expect(opt.getAttribute("aria-disabled")).toBe("true");
    expect(opt.getAttribute("title")).toBe("Rol eksik");
  });

  it("pasif öğede Enter çalıştırmaz", () => {
    const disabledItem = itemDisabled("d3", "Üçüncü", "Yetenek yok");
    render(
      <LanguageProvider language="tr">
        <CommandPalette open items={[disabledItem]} onClose={vi.fn()} />
      </LanguageProvider>
    );
    const input = screen.getByRole("combobox");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(disabledItem.run).not.toHaveBeenCalled();
  });
});
