import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent as ReactMouseEvent, type ReactNode } from "react";
import { Bot, LayoutDashboard, LayoutGrid, MousePointerClick, PanelLeftClose, PanelLeftOpen, Server, Sparkles, type LucideIcon } from "lucide-react";
import {
  SIDEBAR_COLLAPSED_WIDTH,
  SIDEBAR_KEY_STEP,
  SIDEBAR_KEY_STEP_LARGE,
  SIDEBAR_MAX_WIDTH,
  SIDEBAR_MIN_WIDTH,
  clampSidebarWidth
} from "../../app-electron/shared/sidebarLayout";
import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/tr";
import SidebarFooter, { ActiveLine, ICON_BTN, STRIP_BTN, selectedClass, type SidebarFooterProps } from "./SidebarFooter";
import { SIDEBAR_MODES, type SidebarMode } from "./activity";

export interface SidebarProps {
  // Ortada listesi duran mod (bkz. `listModeOf`).
  mode: SidebarMode;
  readinessOpen: boolean;
  onModeChange: (mode: SidebarMode) => void;
  footer: SidebarFooterProps;
  // Kayıtlı genişlik; sürüklerken gösterilen değer bileşenin kendi durumu.
  width: number;
  collapsed: boolean;
  // Sürükleme bitince ya da ok tuşu bırakılınca, değer değiştiyse bir kez.
  onWidthCommit: (width: number) => void;
  onCollapsedChange: (collapsed: boolean) => void;
  // Modun listesi: `ChatSidebar`, `LogonSidebar`, `ScriptSidebar` ya da `TerminalSidebar`.
  children: ReactNode;
  // Sekmenin (daraltılmışken ikonun) yanındaki küçük işaret — başka moddayken
  // o modda olan biteni haber veriyor (bkz. components/ChatModeBadge.tsx).
  modeBadges?: Partial<Record<SidebarMode, ReactNode>>;
}

const MODE_LABEL: Record<SidebarMode, TranslationKey> = {
  dashboard: "shell.modeDashboard",
  axetCode: "shell.modeChat",
  sapLauncher: "shell.modeLogon",
  sapGuiScripting: "shell.modeScript",
  terminal: "shell.modeTerminal",
  apps: "shell.modeApps"
};

// Daraltılmış şeritte sekme yok, ikon var; ipucu ve erişilebilir ad modun
// uzun adı.
const MODE_ICON: Record<SidebarMode, LucideIcon> = {
  dashboard: LayoutDashboard,
  axetCode: Sparkles,
  sapLauncher: Server,
  sapGuiScripting: MousePointerClick,
  terminal: Bot,
  apps: LayoutGrid
};
const MODE_NAME: Record<SidebarMode, TranslationKey> = {
  dashboard: "shell.dashboard",
  axetCode: "shell.axetCode",
  sapLauncher: "shell.sapLauncher",
  sapGuiScripting: "shell.sapGuiScripting",
  terminal: "shell.terminal",
  apps: "shell.apps"
};

// Pano tam genişlikte, diğer dört mod 2×2 ızgarada. Genişletilmiş
// kenarda 5 öğeyi tek satırda 5 sekme yapmak ~33px'e iner ve
// tüm etiketler kesilirdi; 2×2+1 yerleşim her etiketi tam okunur bırakır.
const GRID_MODES: SidebarMode[] = ["axetCode", "sapLauncher", "terminal", "apps"];
// Sekme düğmelerinde ortak stil (Tabs bileşeniyle aynı görsel dil).
const TAB_BASE = "h-8 rounded-md text-sm font-medium transition min-w-0 truncate px-1.5";
const TAB_ACTIVE = "bg-card text-white shadow-elev-1";
const TAB_IDLE = "text-slate-400 hover:bg-hover hover:text-slate-100";

// Kenar çubuğu ana ekranın üstünde duran bir kart (kullanıcı isteği,
// 2026-10-01): her yandan 8px boşluk, 16px yumuşak köşe, ince kenar. Gölge
// yok: denendi, kullanıcı beğenmedi. Keskin `border-r` çizgisi de yok; ayrımı
// boşluk ve zemin farkı yapıyor. Genişlik (`width`) kartın kendisi, boşluklar
// onun dışında.
const CARD =
  "m-2 flex shrink-0 flex-col overflow-hidden rounded-2xl border border-line-subtle bg-sidebar";

export default function Sidebar({
  mode,
  readinessOpen,
  onModeChange,
  footer,
  width,
  collapsed,
  onWidthCommit,
  onCollapsedChange,
  children,
  modeBadges
}: SidebarProps) {
  const t = useT();

  // Gösterilen genişlik. Sürüklerken her harekette değişiyor ama config'e
  // yalnızca bırakınca gidiyor (spec §6.3); ref, pencere dinleyicilerinin
  // eski bir render'ın değerini okumaması için.
  const [liveWidth, setLiveWidth] = useState(() => clampSidebarWidth(width));
  const liveRef = useRef(liveWidth);
  useEffect(() => {
    const next = clampSidebarWidth(width);
    liveRef.current = next;
    setLiveWidth(next);
  }, [width]);

  function setLive(next: number) {
    const clamped = clampSidebarWidth(next);
    liveRef.current = clamped;
    setLiveWidth(clamped);
  }

  function commit() {
    if (liveRef.current !== width) onWidthCommit(liveRef.current);
  }

  function onResizeMouseDown(e: ReactMouseEvent<HTMLDivElement>) {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = liveRef.current;
    const onMove = (ev: MouseEvent) => setLive(startWidth + ev.clientX - startX);
    const detach = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      dragCleanupRef.current = null;
    };
    const onUp = () => {
      detach();
      commit();
    };
    dragCleanupRef.current?.();
    dragCleanupRef.current = detach;
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  }

  function onResizeKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const step = e.shiftKey ? SIDEBAR_KEY_STEP_LARGE : SIDEBAR_KEY_STEP;
    setLive(liveRef.current + (e.key === "ArrowRight" ? step : -step));
  }

  function onResizeKeyUp(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") commit();
  }

  // Daraltma/genişletme düğmesine basılınca o düğme kendi dalıyla birlikte
  // unmount oluyor ve odak `<body>`'ye düşüyordu. Beklenen durum burada;
  // config'ten o değer geri gelince karşı düğme (şeritte genişlet, altta
  // daralt) odaklanıyor. Kısayolla genişletmede (Ctrl+F) iz yok, odağa
  // dokunulmuyor.
  const asideRef = useRef<HTMLElement>(null);
  const pendingToggleRef = useRef<boolean | null>(null);
  function toggleCollapsed(next: boolean) {
    pendingToggleRef.current = next;
    onCollapsedChange(next);
  }
  useEffect(() => {
    if (pendingToggleRef.current !== collapsed) return;
    pendingToggleRef.current = null;
    asideRef.current?.querySelector<HTMLElement>("[data-sidebar-toggle]")?.focus();
  }, [collapsed]);

  // Sürüklerken kenar çubuğu unmount olursa
  // pencere dinleyicileri bir sonraki mouseup'a kadar yaşıyor ve unmount
  // olmuş bileşende `commit` çağırıyordu. Temizlik burada tutuluyor.
  const dragCleanupRef = useRef<(() => void) | null>(null);
  useEffect(() => () => dragCleanupRef.current?.(), []);

  // Hazırlık açıkken ortadaki liste son modun. Ona dokunmak o moda dönüyor:
  // listede seçilen şeyin ekranı görünsün diye, ve Script ekranı yalnızca
  // aktifken mount olduğu için `ScriptSidebar`'ın komutlarını karşılayan
  // biri ancak böyle oluyor. Fare için `pointerdown` (tıklamadan önce geliyor,
  // ekran tıklama işlenmeden mount oluyor), klavye için odak.
  const returnToMode = readinessOpen ? () => onModeChange(mode) : undefined;

  if (collapsed) {
    return (
      <aside
        ref={asideRef}
        aria-label={t("shell.sidebar")}
        style={{ width: SIDEBAR_COLLAPSED_WIDTH }}
        className={`${CARD} items-center`}
      >
        <div className="flex flex-col items-center gap-1 py-2">
          <button
            type="button"
            onClick={() => toggleCollapsed(false)}
            data-sidebar-toggle
            aria-label={t("shell.expandSidebar")}
            title={t("shell.expandSidebar")}
            className={`${STRIP_BTN} text-slate-400 hover:bg-hover hover:text-slate-100`}
          >
            <PanelLeftOpen size={16} aria-hidden />
          </button>
          <nav aria-label={t("shell.modes")} className="mt-1 flex flex-col items-center gap-1">
            {SIDEBAR_MODES.map((value) => {
              const Icon = MODE_ICON[value];
              const current = !readinessOpen && value === mode;
              return (
                <button
                  key={value}
                  type="button"
                  onClick={() => onModeChange(value)}
                  aria-label={t(MODE_NAME[value])}
                  title={t(MODE_NAME[value])}
                  aria-current={current ? "page" : undefined}
                  className={`${STRIP_BTN} ${selectedClass(current)}`}
                >
                  {current && <ActiveLine />}
                  <Icon size={16} aria-hidden />
                  {modeBadges?.[value] && <span className="absolute right-1.5 top-1.5">{modeBadges[value]}</span>}
                </button>
              );
            })}
          </nav>
        </div>
        <div className="min-h-0 flex-1" />
        <SidebarFooter {...footer} collapsed />
      </aside>
    );
  }

  return (
    <aside
      ref={asideRef}
      aria-label={t("shell.sidebar")}
      style={{ width: liveWidth }}
      className={`${CARD} relative`}
    >
      {/* Mod seçici + daralt düğmesi. Pano tam genişlikte üstte; Sohbet/Logon/
          Ajanlar/Uygulamalar 2×2 ızgarada altında. Tek satırda 5 sekme ~33px'e
          iner ve etiketler kesilirdi; bu yerleşimde her etiket tam okunuyor
          (2026-12-29). */}
      <div className="flex shrink-0 items-start gap-1 p-2">
        <nav aria-label={t("shell.modes")} className="min-w-0 flex-1 flex flex-col gap-1 rounded-lg border border-line bg-control p-1">
          {/* Pano: tam genişlik, sekme değil — ızgaranın dışında */}
          {(() => {
            const active = !readinessOpen && mode === "dashboard";
            const badge = modeBadges?.["dashboard"];
            return (
              <button
                type="button"
                onClick={() => onModeChange("dashboard")}
                aria-current={active ? "page" : undefined}
                className={`${TAB_BASE} w-full ${active ? TAB_ACTIVE : TAB_IDLE}`}
              >
                {badge ? (
                  <span className="inline-flex items-center gap-1.5">
                    {t(MODE_LABEL.dashboard)}
                    {badge}
                  </span>
                ) : (
                  t(MODE_LABEL.dashboard)
                )}
              </button>
            );
          })()}
          {/* 2×2 ızgara: Sohbet / Logon / Ajanlar / Uygulamalar — ARIA tablist */}
          <div
            role="tablist"
            aria-label={t("shell.modes")}
            className="grid grid-cols-2 gap-1"
            onKeyDown={(e: KeyboardEvent<HTMLDivElement>) => {
              if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
              e.preventDefault();
              const sel = readinessOpen ? -1 : GRID_MODES.indexOf(mode);
              const next =
                e.key === "ArrowRight"
                  ? sel < 0 ? 0 : (sel + 1) % GRID_MODES.length
                  : sel < 0 ? GRID_MODES.length - 1 : (sel - 1 + GRID_MODES.length) % GRID_MODES.length;
              onModeChange(GRID_MODES[next]);
            }}
          >
            {GRID_MODES.map((value, idx) => {
              const active = !readinessOpen && value === mode;
              const selectedIdx = readinessOpen ? -1 : GRID_MODES.indexOf(mode);
              const badge = modeBadges?.[value];
              const text = t(MODE_LABEL[value]);
              return (
                <button
                  key={value}
                  type="button"
                  role="tab"
                  onClick={() => onModeChange(value)}
                  aria-selected={active}
                  tabIndex={idx === selectedIdx ? 0 : (selectedIdx < 0 && idx === 0 ? 0 : -1)}
                  className={`${TAB_BASE} ${active ? TAB_ACTIVE : TAB_IDLE}`}
                >
                  {badge ? (
                    <span className="inline-flex items-center gap-1.5">
                      {text}
                      {badge}
                    </span>
                  ) : (
                    text
                  )}
                </button>
              );
            })}
          </div>
        </nav>
        <button
          type="button"
          onClick={() => toggleCollapsed(true)}
          data-sidebar-toggle
          aria-label={t("shell.collapseSidebar")}
          title={t("shell.collapseSidebar")}
          className={`${ICON_BTN} mt-1 shrink-0`}
        >
          <PanelLeftClose size={14} aria-hidden />
        </button>
      </div>
      <div
        className="flex min-h-0 flex-1 flex-col overflow-hidden"
        onPointerDownCapture={returnToMode}
        onFocusCapture={returnToMode}
      >
        {children}
      </div>
      <SidebarFooter {...footer} />
      {/* Tutamaç kenar çubuğunun sağ kenarında, içeride: `overflow-hidden`
          dışarı taşanı kesiyor. 4px geniş, fare ve klavyeyle kullanılıyor. */}
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label={t("shell.resizeWidth")}
        aria-valuenow={liveWidth}
        aria-valuemin={SIDEBAR_MIN_WIDTH}
        aria-valuemax={SIDEBAR_MAX_WIDTH}
        tabIndex={0}
        onMouseDown={onResizeMouseDown}
        onKeyDown={onResizeKeyDown}
        onKeyUp={onResizeKeyUp}
        className="absolute inset-y-0 right-0 w-1 cursor-col-resize outline-none hover:bg-accent-500/50 focus-visible:bg-accent-500/50"
      />
    </aside>
  );
}
