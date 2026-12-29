// Bildirim merkezi — localStorage tabanlı kalıcı bildirim deposu.
//
// Kalıcılık: localStorage (userData'ya özgü, çerezler/özel pencereler
// temizleyebilir; tüm okuma/yazma try/catch ile korunuyor).
// Boyut sınırı: en çok 200 kayıt; yeniler eskiyi siler.
// Deduplication: aynı (kind, dedupeKey) çiftiyle gelen bildirim sayacını
// artırır, zaman damgasını günceller, yeni kayıt oluşturmaz.
// Atomiklik: JSON.stringify tek çağrıyla yazılıyor; çok sekmeli eşzamanlılık
// yok (Electron tek pencere).

import type { Activity } from "../shell/activity";

/** Node.js/SSR'de window yoktur; tarayıcıda düğmesi var. */
function dispatchNotificationEvent(): void {
  try {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (globalThis as any).window?.dispatchEvent(new CustomEvent("ntt-notifications"));
  } catch { /* SSR guard */ }
}

export type NotificationKind =
  | "agentDone"
  | "agentAsking"
  | "agentError"
  | "appDone"
  | "appFailed"
  | "sapWritePending"
  | "systemDisconnect";

export interface AppNotification {
  id: string;
  kind: NotificationKind;
  /** Görüntülenen metin (çevrilmiş). */
  message: string;
  /** Tıklandığında gidilecek mod. */
  route: Activity;
  /** Okundu mu. */
  read: boolean;
  /** Unix milisaniye. */
  ts: number;
  /** Tekrar birleştirme anahtarı: aynı değerli kayıtlar tek kayıta indirgenir. */
  dedupeKey: string;
  /** Kaç kez tekrar etti (ilk = 1). */
  count: number;
}

const STORAGE_KEY = "ntt-notifications";
const MAX_RECORDS = 200;

function load(): AppNotification[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(isNotification);
  } catch {
    return [];
  }
}

function save(items: AppNotification[]): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  } catch {
    // localStorage dolu ya da erişilemiyor; en kötü durumda bildirimler kaybolur.
  }
}

function isNotification(value: unknown): value is AppNotification {
  if (!value || typeof value !== "object") return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "string" &&
    typeof v.kind === "string" &&
    typeof v.message === "string" &&
    typeof v.route === "string" &&
    typeof v.read === "boolean" &&
    typeof v.ts === "number" &&
    typeof v.dedupeKey === "string" &&
    typeof v.count === "number"
  );
}

function idOf(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

/** Mevcut listeyi okur (tip güvenceli). */
export function listNotifications(): AppNotification[] {
  return load();
}

/**
 * Yeni bildirim ekler; `dedupeKey` eşleşirse sayacı artırır, yeni kayıt açmaz.
 * Dinleyicilere bildirim için `window.dispatchEvent(new CustomEvent("ntt-notifications"))`.
 */
export function pushNotification(
  kind: NotificationKind,
  message: string,
  route: Activity,
  dedupeKey: string
): void {
  const items = load();
  const existing = items.find((n) => n.dedupeKey === dedupeKey && !n.read);
  if (existing) {
    existing.count += 1;
    existing.ts = Date.now();
    existing.message = message;
    save(items);
  } else {
    const next: AppNotification = {
      id: idOf(),
      kind,
      message,
      route,
      read: false,
      ts: Date.now(),
      dedupeKey,
      count: 1
    };
    // En eski okunmuşları önce kesmek istiyoruz; sınıra gelince en eskiyi sil.
    const all = [next, ...items];
    if (all.length > MAX_RECORDS) {
      // En eski oku'ları önce çıkar, yoksa genel en eskiyi.
      let readIdx = -1;
      for (let i = all.length - 1; i >= 0; i--) {
        if (all[i].read) { readIdx = i; break; }
      }
      if (readIdx >= 0) {
        all.splice(readIdx, 1);
      } else {
        all.pop();
      }
    }
    save(all);
  }
  dispatchNotificationEvent();
}

/** Tüm bildirimleri okundu say. */
export function markAllRead(): void {
  const items = load();
  for (const n of items) n.read = true;
  save(items);
  dispatchNotificationEvent();
}

/** Tekil bildirimi okundu say. */
export function markRead(id: string): void {
  const items = load();
  const n = items.find((x) => x.id === id);
  if (n) { n.read = true; save(items); }
  dispatchNotificationEvent();
}

/** Okunmamış sayısı. */
export function unreadCount(): number {
  return load().filter((n) => !n.read).length;
}
