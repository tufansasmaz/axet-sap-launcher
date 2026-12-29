// Zil simgesi + bildirim paneli.
//
// Kenar çubuğundaki (Sidebar) daralt düğmesinin ALTINDA duruyor.
// Panel, zile tıklanınca açılıp dışarıya tıklandığında kapanıyor.
//
// Taşma/kırpılma sorunu: Kenar çubuğu kartı `overflow-hidden` → panel
// kırpılırdı. Çözüm: açılır panel `position: fixed` ile hesaplanmış
// koordinatlarda — kenar çubuğunun sağına, zil düğmesinin üst hizasına
// açılıyor. Hem genişletilmiş hem daraltılmış şeritte çalışıyor.
//
// WAI-ARIA: button (aria-expanded), dialog (role="dialog"), focusTrap basit
// (Escape ile kapatma).
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Bell, X } from "lucide-react";
import { useT } from "../i18n";
import type { Activity } from "../shell/activity";
import {
  listNotifications,
  markAllRead,
  markRead,
  unreadCount,
  type AppNotification
} from "./notificationCenter";

export interface NotificationPanelProps {
  /** Bildirime tıklandığında moda git. */
  onNavigate: (route: Activity) => void;
}

export default function NotificationPanel({ onNavigate }: NotificationPanelProps) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AppNotification[]>(() => listNotifications());
  const [count, setCount] = useState(() => unreadCount());
  // Panel pozisyonu: zil butonunun getBoundingClientRect'inden hesaplanıyor.
  const [panelPos, setPanelPos] = useState<{ top: number; left: number } | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const bellRef = useRef<HTMLButtonElement>(null);

  // localStorage değişince yenile (aynı pencerede).
  const refresh = useCallback(() => {
    setItems(listNotifications());
    setCount(unreadCount());
  }, []);

  useEffect(() => {
    window.addEventListener("ntt-notifications", refresh);
    return () => window.removeEventListener("ntt-notifications", refresh);
  }, [refresh]);

  // Dışarı tıklanınca kapat.
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: PointerEvent) => {
      if (panelRef.current && !panelRef.current.contains(e.target as Node) &&
          bellRef.current && !bellRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  // Escape ile kapat.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setOpen(false); bellRef.current?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const handleBell = () => {
    if (!open && bellRef.current) {
      const rect = bellRef.current.getBoundingClientRect();
      // Panel kenar çubuğunun sağına, düğmenin üst hizasına açılıyor.
      // 8px kenar çubuğu dış boşluğu (m-2) hesaba katılıyor.
      setPanelPos({ top: rect.top, left: rect.right + 8 });
    }
    setOpen((v) => !v);
  };

  const handleMarkAll = () => {
    markAllRead();
    refresh();
  };

  const handleItem = (n: AppNotification) => {
    markRead(n.id);
    refresh();
    setOpen(false);
    onNavigate(n.route);
  };

  // Zil düğmesi her zaman render ediliyor; panel açıksa portal ile body'ye ekleniyor.
  const bellButton = (
    <button
      ref={bellRef}
      type="button"
      aria-label={count > 0 ? t("notifications.unread", { count }) : t("notifications.bell")}
      aria-expanded={open}
      onClick={handleBell}
      className="relative flex h-9 w-9 items-center justify-center text-slate-400 hover:bg-hover hover:text-white"
    >
      <Bell size={15} aria-hidden />
      {count > 0 && (
        <span
          aria-hidden
          className="absolute right-1.5 top-1.5 min-w-[14px] rounded-full bg-accent-500 px-0.5 text-center text-[9px] font-bold leading-[14px] text-white"
        >
          {count > 99 ? "99+" : count}
        </span>
      )}
    </button>
  );

  const panel = open && panelPos ? createPortal(
    <div
      ref={panelRef}
      role="dialog"
      aria-label={t("notifications.panelTitle")}
      style={{ position: "fixed", top: panelPos.top, left: panelPos.left }}
      className="z-50 w-80 rounded-lg border border-line bg-card shadow-elev-2"
    >
      {/* Başlık */}
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <span className="text-sm font-semibold text-slate-200">{t("notifications.panelTitle")}</span>
        <div className="flex items-center gap-1">
          {count > 0 && (
            <button
              type="button"
              onClick={handleMarkAll}
              className="rounded px-2 py-1 text-xs text-slate-400 hover:bg-hover hover:text-slate-100"
            >
              {t("notifications.markAllRead")}
            </button>
          )}
          <button
            type="button"
            aria-label={t("common.close")}
            onClick={() => setOpen(false)}
            className="flex h-6 w-6 items-center justify-center rounded text-slate-500 hover:bg-hover hover:text-slate-200"
          >
            <X size={13} aria-hidden />
          </button>
        </div>
      </div>

      {/* Liste */}
      <ul className="max-h-80 overflow-y-auto" role="list">
        {items.length === 0 ? (
          <li className="px-4 py-6 text-center text-sm text-slate-500">
            {t("notifications.empty")}
          </li>
        ) : (
          items.map((n) => (
            <li key={n.id} role="listitem">
              <button
                type="button"
                onClick={() => handleItem(n)}
                className={`w-full px-3 py-2.5 text-left text-xs hover:bg-hover ${n.read ? "opacity-50" : ""}`}
              >
                <div className="flex items-start gap-2">
                  {!n.read && (
                    <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-accent-500" aria-hidden />
                  )}
                  <div className={`min-w-0 flex-1 ${n.read ? "pl-3.5" : ""}`}>
                    <p className="truncate text-slate-200">{n.message}</p>
                    <p className="mt-0.5 text-slate-500">
                      {new Date(n.ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                      {n.count > 1 && ` · ×${n.count}`}
                    </p>
                  </div>
                </div>
              </button>
            </li>
          ))
        )}
      </ul>
    </div>,
    document.body
  ) : null;

  return (
    <>
      {bellButton}
      {panel}
    </>
  );
}
