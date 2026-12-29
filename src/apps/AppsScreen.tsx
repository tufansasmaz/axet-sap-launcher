// Uygulamalar ekranı: faz gruplu kart kataloğu ve seçilen uygulamanın ekranı.
//
// Bir uygulama = sabit istem + bizim yeteneklerimiz + sohbetin başsız
// axet-code köprüsü (bkz. main/appsIpc.ts). axet.flows'a bağlı değil;
// karşılığı olmayanlar en altta küçük bir "axet.flows'ta aç" listesi —
// tıklayınca varsayılan tarayıcı açılıyor, uygulama o adrese istek atmıyor.
import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, ExternalLink, LayoutGrid } from "lucide-react";
import type { ActiveSapContext } from "../../app-electron/shared/types";
import { useT } from "../i18n";
import { EmptyState } from "../ui/EmptyState";
import { Eyebrow } from "../ui/Eyebrow";
import AppBadges from "./AppBadges";
import AppRunView from "./AppRunView";
import { appUnavailableReason, appVisibleForRole } from "./access";
import { APP_PHASES, APPS, AXET_FLOWS_LAUNCHER_URL, LINK_APPS, PHASE_LABEL, findApp, type AppDef, type AppPhase, type LinkApp } from "./catalog";
import { APP_ICONS, PHASE_DISPLAY_KEY } from "./icons";
import { useApps } from "./appsStore";
import { useReasonText } from "./reasonText";

function matches(text: string, query: string): boolean {
  return text.toLocaleLowerCase("tr").includes(query.toLocaleLowerCase("tr"));
}

function AppCard({
  app,
  disabled,
  disabledReason,
  onOpen
}: {
  app: AppDef;
  disabled: boolean;
  disabledReason: string | null;
  onOpen: () => void;
}) {
  const t = useT();
  const Icon = APP_ICONS[app.id] ?? LayoutGrid;
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        title={disabled ? (disabledReason ?? undefined) : t("apps.card.open")}
        aria-describedby={disabled ? `app-reason-${app.id}` : undefined}
        className={`group flex h-full w-full flex-col gap-2 rounded-xl border border-line bg-card p-4 text-left transition-all hover:border-line-strong hover:bg-hover/40 hover:-translate-y-0.5 hover:shadow-elev-1 ${
          disabled ? "opacity-55" : ""
        }`}
      >
        {/* İkon + Başlık satırı */}
        <div className="flex items-start gap-3">
          <span
            aria-hidden
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-control"
            style={{ color: "var(--navy-icon, var(--accent-500))" }}
          >
            <Icon size={16} />
          </span>
          <span className="min-w-0 flex-1 pt-0.5 text-sm font-semibold text-slate-100 leading-tight">{t(app.name)}</span>
        </div>
        {/* Açıklama: en çok 2 satır */}
        <span className="line-clamp-2 text-xs leading-relaxed text-slate-400">{t(app.description)}</span>
        {/* Rozetler */}
        <span className="mt-auto pt-0.5">
          <AppBadges app={app} />
        </span>
        {/* Pasif kart nedeni — erişilebilir açıklama */}
        {disabled && disabledReason && (
          <span id={`app-reason-${app.id}`} className="text-2xs text-slate-500">
            {disabledReason}
          </span>
        )}
      </button>
    </li>
  );
}

export default function AppsScreen({
  active,
  systems,
  focusedSap,
  workspaceDir,
  onOpenChat
}: {
  active: boolean;
  systems: readonly ActiveSapContext[];
  focusedSap: ActiveSapContext | null;
  workspaceDir: string;
  onOpenChat: () => void;
}) {
  const t = useT();
  const reasonText = useReasonText();
  const store = useApps();
  const { query, phase, selectedAppId, openApp, avail, refreshAvail } = store;

  // Rol ya da yetenek anahtarı başka ekranda değişmiş olabilir.
  useEffect(() => {
    if (active) refreshAvail();
  }, [active, refreshAvail]);

  // "Rolünde olmayanlar" bölümünün açık/kapalı durumu
  const [unavailOpen, setUnavailOpen] = useState(false);

  const profile = avail?.profile ?? null;
  const selected = selectedAppId ? findApp(selectedAppId) : null;
  if (selected && appVisibleForRole(selected, profile)) {
    return (
      <AppRunView
        app={selected}
        systems={systems}
        focusedSap={focusedSap}
        workspaceDir={workspaceDir}
        onBack={() => openApp(null)}
        onOpenChat={onOpenChat}
      />
    );
  }

  const q = query.trim();
  const inPhase = (p: AppPhase) => phase === "all" || phase === p;

  // Görünür uygulamalar (rol kapısını geçenler)
  const visibleApps = APPS.filter(
    (a) => appVisibleForRole(a, profile) && inPhase(a.phase) && (!q || matches(t(a.name), q) || matches(t(a.description), q))
  );

  // Kullanılabilir / kullanılamaz ayrımı
  const availableApps = visibleApps.filter((a) => {
    const r = appUnavailableReason(a, avail);
    return r === null || r.key === "apps.reason.checking";
  });
  const unavailableApps = visibleApps.filter((a) => {
    const r = appUnavailableReason(a, avail);
    return r !== null && r.key !== "apps.reason.checking";
  });

  const links = LINK_APPS.filter((l) => inPhase(l.phase) && (!q || matches(t(l.name), q)));
  const groups = APP_PHASES.map((p) => ({ phase: p, apps: availableApps.filter((a) => a.phase === p) })).filter((g) => g.apps.length > 0);

  const cardGrid = "grid gap-3" as const;
  const cardGridStyle = { gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))" };

  const renderCard = (app: AppDef) => {
    const reason = appUnavailableReason(app, avail);
    const disabled = reason !== null && reason.key !== "apps.reason.checking";
    return (
      <AppCard
        key={app.id}
        app={app}
        disabled={disabled}
        disabledReason={disabled && reason ? reasonText(reason) : null}
        onOpen={() => openApp(app.id)}
      />
    );
  };

  const link = (l: LinkApp) => (
    <li key={l.id}>
      <button
        type="button"
        onClick={() => void window.api.openExternalUrl(AXET_FLOWS_LAUNCHER_URL)}
        className="flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-xs text-slate-300 transition-colors hover:bg-hover/60"
        title={t("apps.more.open")}
      >
        <span className="min-w-0 flex-1 truncate">{t(l.name)}</span>
        <span className="shrink-0 text-2xs text-slate-500">{t(PHASE_LABEL[l.phase])}</span>
        <ExternalLink size={12} aria-hidden className="shrink-0 text-slate-500" />
      </button>
    </li>
  );

  const hasContent = groups.length > 0 || links.length > 0 || unavailableApps.length > 0;

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <header className="flex items-center gap-3 border-b border-line bg-sidebar px-4 py-2.5">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-control" style={{ color: "var(--navy-icon)" }}>
          <LayoutGrid size={17} aria-hidden />
        </span>
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold text-slate-200">{t("apps.title")}</h1>
          <p className="truncate text-xs text-slate-500">{t("apps.subtitle")}</p>
        </div>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-5xl flex-col gap-6 px-6 py-5">
          {/* Boş arama durumu */}
          {!hasContent && <EmptyState title={t("apps.noMatch")} />}

          {/* Faz grupları (kullanılabilir kartlar) */}
          {groups.map((g) => (
            <section key={g.phase} aria-label={t(PHASE_DISPLAY_KEY[g.phase])}>
              <Eyebrow as="h2" className="pb-2" count={g.apps.length}>
                {t(PHASE_DISPLAY_KEY[g.phase])}
              </Eyebrow>
              <ul className={cardGrid} style={cardGridStyle}>
                {g.apps.map(renderCard)}
              </ul>
            </section>
          ))}

          {/* axet.flows bağlantıları */}
          {links.length > 0 && (
            <section aria-label={t("apps.more.title")} className="border-t border-line-subtle pt-4">
              <Eyebrow as="h2" count={links.length}>
                {t("apps.more.title")}
              </Eyebrow>
              <p className="pb-2 pt-1 text-xs text-slate-500">{t("apps.more.hint")}</p>
              <ul className="grid grid-cols-1 gap-x-4 md:grid-cols-2">{links.map(link)}</ul>
            </section>
          )}

          {/* Rolünde olmayanlar — katlanabilir bölüm */}
          {unavailableApps.length > 0 && (
            <section aria-label={t("apps.unavailable")} className="border-t border-line-subtle pt-4">
              <button
                type="button"
                className="mb-2 flex w-full items-center gap-1.5 text-left"
                aria-expanded={unavailOpen}
                onClick={() => setUnavailOpen((v) => !v)}
              >
                {unavailOpen ? (
                  <ChevronDown size={12} className="shrink-0 text-slate-500" aria-hidden />
                ) : (
                  <ChevronRight size={12} className="shrink-0 text-slate-500" aria-hidden />
                )}
                <Eyebrow as="span" count={unavailableApps.length}>
                  {t("apps.unavailable")}
                </Eyebrow>
              </button>
              {unavailOpen && (
                <ul className={cardGrid} style={cardGridStyle}>
                  {unavailableApps.map((app) => {
                    const reason = appUnavailableReason(app, avail);
                    return (
                      <AppCard
                        key={app.id}
                        app={app}
                        disabled
                        disabledReason={reason ? t("apps.reason.friendly") : null}
                        onOpen={() => openApp(app.id)}
                      />
                    );
                  })}
                </ul>
              )}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
