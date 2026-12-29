// @vitest-environment jsdom
// Bildirim merkezi birim testleri.
// localStorage mock'u: global nesneye yazılıyor.
import { describe, it, expect, beforeEach, vi } from "vitest";
import {
  listNotifications,
  pushNotification,
  markAllRead,
  markRead,
  unreadCount
} from "../src/notifications/notificationCenter";

// localStorage'ı basit in-memory harita ile taklit et.
// notificationCenter.ts bunu window/global'den okuyor.
const store: Map<string, string> = new Map();
const mockStorage: Storage = {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => { store.set(k, v); },
  removeItem: (k: string) => { store.delete(k); },
  clear: () => store.clear(),
  key: (i: number) => Array.from(store.keys())[i] ?? null,
  get length() { return store.size; }
};
vi.stubGlobal("localStorage", mockStorage);

beforeEach(() => {
  store.clear();
});

describe("pushNotification", () => {
  it("boş depodan sonra tek bildirim ekler", () => {
    pushNotification("agentDone", "Ajan bitti", "terminal", "pane1:done");
    const items = listNotifications();
    expect(items).toHaveLength(1);
    expect(items[0].kind).toBe("agentDone");
    expect(items[0].read).toBe(false);
    expect(items[0].count).toBe(1);
  });

  it("aynı dedupeKey + okunmamış → sayaç artar, yeni kayıt açılmaz", () => {
    pushNotification("agentAsking", "Soru", "terminal", "pane1:asking");
    pushNotification("agentAsking", "Soru 2", "terminal", "pane1:asking");
    const items = listNotifications();
    expect(items).toHaveLength(1);
    expect(items[0].count).toBe(2);
    expect(items[0].message).toBe("Soru 2");
  });

  it("aynı dedupeKey ama okunmuş → yeni kayıt açılır", () => {
    pushNotification("agentDone", "Bitti", "terminal", "pane1:done");
    markAllRead();
    pushNotification("agentDone", "Bitti 2", "terminal", "pane1:done");
    const items = listNotifications();
    expect(items).toHaveLength(2);
  });

  it("farklı dedupeKey → ayrı kayıt", () => {
    pushNotification("agentDone", "Ajan 1 bitti", "terminal", "pane1:done");
    pushNotification("agentDone", "Ajan 2 bitti", "terminal", "pane2:done");
    expect(listNotifications()).toHaveLength(2);
  });
});

describe("markAllRead", () => {
  it("tüm bildirimleri okundu yapar", () => {
    pushNotification("agentDone", "A", "terminal", "k1");
    pushNotification("agentAsking", "B", "terminal", "k2");
    markAllRead();
    expect(unreadCount()).toBe(0);
    for (const n of listNotifications()) expect(n.read).toBe(true);
  });
});

describe("markRead", () => {
  it("yalnız belirtilen bildirimi okundu yapar", () => {
    pushNotification("agentDone", "A", "terminal", "k1");
    pushNotification("agentAsking", "B", "terminal", "k2");
    const [first] = listNotifications();
    markRead(first.id);
    const items = listNotifications();
    const readItems = items.filter((n) => n.read);
    expect(readItems).toHaveLength(1);
    expect(readItems[0].id).toBe(first.id);
  });
});

describe("unreadCount", () => {
  it("başta sıfır", () => {
    expect(unreadCount()).toBe(0);
  });

  it("yeni bildirimle artar", () => {
    pushNotification("sapWritePending", "SAP", "sapLauncher", "sap1");
    expect(unreadCount()).toBe(1);
    pushNotification("sapWritePending", "SAP 2", "sapLauncher", "sap2");
    expect(unreadCount()).toBe(2);
  });
});

describe("200 kayıt sınırı", () => {
  it("201. öğede en eski okunmuş düşer", () => {
    // 100 okunmuş ekle.
    for (let i = 0; i < 100; i++) {
      pushNotification("agentDone", `A${i}`, "terminal", `k${i}`);
    }
    markAllRead();
    // 100 okunmamış ekle (toplam 200).
    for (let i = 100; i < 200; i++) {
      pushNotification("agentDone", `A${i}`, "terminal", `k${i}`);
    }
    expect(listNotifications()).toHaveLength(200);
    // 201. ekleme: en eski okunmuş düşmeli.
    pushNotification("agentDone", "fazla", "terminal", "extra");
    expect(listNotifications()).toHaveLength(200);
    // Okunmamışlar korunmuş mu?
    expect(unreadCount()).toBe(101); // 100 yeni + 1 extra
  });
});
