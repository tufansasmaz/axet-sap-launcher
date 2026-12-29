import { useEffect, useState } from "react";
import { Minus, Square, Copy, X, MonitorPlay, Unplug } from "lucide-react";
import type { ActiveContext } from "../../app-electron/shared/types";
import AppLogo from "./AppLogo";
import TierBadge from "./TierBadge";
import { useT } from "../i18n";

interface Props {
  // Aktif bağlam rozeti BAŞLIK ÇUBUĞUNDA, çünkü aynı anda üç ekranın da
  // üstünde duran tek yer burası. Rozeti bir ekranın içine koymak, "bu bilgi
  // o ekrana ait" demek olurdu — oysa mesele tam tersi: üçü de aynı şeye
  // bakıyor (bkz. app-electron/main/activeContext.ts).
  context: ActiveContext;
  /** Çoklu sistem: hangi sistemin çipi (uuid). */
  onShowSystem: (uuid: string) => void;
  onClearSap: (uuid: string) => void;
  /** Çipe tık odağı o sisteme taşır; yeni sohbet/bölme odaktaki sistemde açılır. */
  onFocusSap?: (uuid: string) => void;
  /** Bildirim zili — NotificationPanel bileşeni; App.tsx tarafından verilir. */
  notificationBell?: React.ReactNode;
}

export default function TitleBar({ context, onShowSystem, onClearSap, onFocusSap, notificationBell }: Props) {
  const t = useT();
  const [isMaximized, setIsMaximized] = useState(false);

  useEffect(() => {
    window.api.windowIsMaximized().then(setIsMaximized);
    const unsubscribe = window.api.onWindowStateChanged(setIsMaximized);
    return unsubscribe;
  }, []);

  const systems = context.systems?.length ? context.systems : context.sap ? [context.sap] : [];

  const handleMinimize = () => window.api.windowMinimize();
  const handleToggleMaximize = async () => {
    const maximized = await window.api.windowToggleMaximize();
    setIsMaximized(maximized);
  };
  const handleClose = () => window.api.windowClose();

  return (
    <div
      // Alt çizgi yok, zemin uygulamanınki: başlık ana ekranla tek parça,
      // kenar çubuğu kartı ikisinin üstünde duruyor (kullanıcı isteği, 2026-10-01).
      className="flex h-9 shrink-0 items-center justify-between bg-app pl-3"
      style={{ WebkitAppRegion: "drag" } as React.CSSProperties}
    >
      <div className="flex items-center gap-2 text-xs font-medium text-slate-400">
        <AppLogo size={16} />
        {/* "NTT Studio" (kullanıcı isteği, 2026-09-06). Ürünün adı; modül
            adları (axet.code, aXet SAP Logon…) i18n'de ayrı duruyor.
            `appId` DEĞİŞMEDİ (`com.nttdata.axet.saplauncher`) — bkz.
            PROJE-BILGI.md: appId kurulu her makinede kullanıcı verisinin
            kimliği, adı değiştirmek eski kurulumları öksüz bırakır. */}
        <span className="font-semibold text-slate-200">NTT Studio</span>
        <span className="text-slate-600">·</span>
        <span className="text-2xs text-slate-500">by tsasmaz</span>
      </div>

      {/* Aktif bağlam. Bağlantı yoksa rozet HİÇ ÇİZİLMİYOR — "bağlı değil"
          yazan boş bir rozet, olmayan bir durumu varmış gibi gösterirdi.
          Temizle düğmesi yalnızca rozetin üstüne gelince ya da odak rozetin
          içindeyken görünüyor (`group`); DOM'da her zaman duruyor, Tab ile
          ulaşılıyor. */}
      {/* Çoklu sistem (2026-11-12): her bağlı sistem bir çip. Odaktaki çip
          işaretli (seçim → lime); çarpı YALNIZ o sistemi keser. */}
      {systems.length > 0 && (
        <div className="flex min-w-0 items-center gap-1" style={{ WebkitAppRegion: "no-drag" } as React.CSSProperties}>
        {systems.map((sap) => {
          const focused = sap.uuid === context.sap?.uuid;
          const gui = focused ? context.gui : null;
          return (
        <div
          key={sap.uuid}
          aria-current={focused && systems.length > 1 ? "true" : undefined}
          className={`group flex min-w-0 items-center gap-1.5 rounded-sm border bg-control px-2 py-0.5 ${focused && systems.length > 1 ? "border-accent-500" : "border-line"}`}
          style={{ WebkitAppRegion: "no-drag" } as React.CSSProperties}
        >
          {/* SAP doğrulandı ama ajanın 8787 sunucusu yoksa yeşil değil: ajan SAP'ye erişemiyor. */}
          <span
            className={`h-1.5 w-1.5 shrink-0 rounded-full ${sap.sleeping ? "bg-slate-500" : sap.verified && sap.agentReady !== false ? "bg-[var(--status-success-text)]" : "bg-[var(--status-warning-text)]"}`}
            title={
              sap.sleeping
                ? t("activeContext.sleepingTitle")
                : !sap.verified
                ? t("activeContext.unverified")
                : sap.agentReady === false
                  ? t("activeContext.noAgent", { reason: sap.agentIssue || "-" })
                  : t("activeContext.verified")
            }
          />
          <button
            onClick={() => {
              onFocusSap?.(sap.uuid);
              onShowSystem(sap.uuid);
            }}
            title={t("activeContext.showSystem", { path: sap.customerPath.join(" › ") })}
            className="flex min-w-0 cursor-pointer items-center gap-1.5 font-mono text-xs text-slate-300 hover:text-white"
          >
            <span className="truncate font-semibold">{sap.systemId}</span>
            <span className="shrink-0 text-slate-500">·</span>
            <span className="shrink-0 text-slate-400">
              {sap.client} / {sap.username}
            </span>
            {/* Boştaki sistem (main/systemSleep.ts): bağlı kalıyor, sunucusu kapalı; tıklayınca uyanır. */}
            {sap.sleeping && (
              <span data-testid="system-sleeping" title={t("activeContext.sleepingTitle")} className="shrink-0 text-slate-500">
                {t("activeContext.sleeping")}
              </span>
            )}
          </button>
          {sap.tier && <TierBadge tier={sap.tier} />}
          {/* SAP GUI oturumu ayrı bir parça: bağlı sistem ile açık GUI ekranı
              FARKLI şeyler ve aynı anda ikisi de doğru olabilir. */}
          {gui && (
            <span
              className="flex shrink-0 items-center gap-1 border-l border-line pl-1.5 text-xs text-slate-400"
              title={t("activeContext.guiSession", {
                system: gui.systemName ?? "?",
                title: gui.title ?? ""
              })}
            >
              <MonitorPlay size={12} />
              {gui.transaction || gui.program || "SAP GUI"}
            </span>
          )}
          <button
            onClick={() => onClearSap(sap.uuid)}
            title={t("activeContext.clear")}
            className="ml-0.5 shrink-0 cursor-pointer rounded-sm p-0.5 text-slate-500 opacity-0 transition hover:bg-active hover:text-slate-200 focus-visible:opacity-100 group-focus-within:opacity-100 group-hover:opacity-100"
          >
            <Unplug size={12} />
          </button>
        </div>
          );
        })}
        </div>
      )}

      {/* Bildirim zili: bağlam çipleri ile pencere düğmeleri arasına oturuyor.
          Sürüklenebilir alandan çıkmak için no-drag gerekiyor. */}
      {notificationBell && (
        <div style={{ WebkitAppRegion: "no-drag" } as React.CSSProperties}>
          {notificationBell}
        </div>
      )}

      <div className="flex h-full" style={{ WebkitAppRegion: "no-drag" } as React.CSSProperties}>
        <button
          onClick={handleMinimize}
          title={t("titleBar.minimize")}
          className="flex h-9 w-11 items-center justify-center text-slate-400 hover:bg-hover hover:text-white"
        >
          <Minus size={14} />
        </button>
        <button
          onClick={handleToggleMaximize}
          title={isMaximized ? t("titleBar.restore") : t("titleBar.maximize")}
          className="flex h-9 w-11 items-center justify-center text-slate-400 hover:bg-hover hover:text-white"
        >
          {isMaximized ? <Copy size={12} /> : <Square size={12} />}
        </button>
        <button
          onClick={handleClose}
          title={t("titleBar.close")}
          // Hover'da dolu tehlike zemini geliyor (`--status-danger-solid`,
          // sabit `rose-600` değil — bkz. index.css). `hover:text-white` açık
          // temada koyu griye düşüp ~2.9:1 kontrast veriyordu (kapat butonu
          // görünmez hâle geliyordu). `text-on-solid` tema-bağımsız gerçek
          // beyaz — burada bir süre `text-accent-on` duruyordu, o da beyaz
          // olduğu için çalışıyordu ama accent değil KIRMIZI bir dolgunun
          // üstü burası; accent-on yakın-siyaha dönünce 2.4:1'e düştü.
          className="flex h-9 w-11 items-center justify-center text-slate-400 hover:bg-[var(--status-danger-solid)] hover:text-on-solid"
        >
          <X size={15} />
        </button>
      </div>
    </div>
  );
}
