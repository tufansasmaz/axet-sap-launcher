// Uygulamalar ekranı: faz gruplu kart kataloğu ve seçilen uygulamanın ekranı.
//
// Bir uygulama = sabit istem + bizim yeteneklerimiz + sohbetin başsız
// axet-code köprüsü (bkz. main/appsIpc.ts). axet.flows'a bağlı değil;
// karşılığı olmayanlar en altta küçük bir "axet.flows'ta aç" listesi —
// tıklayınca varsayılan tarayıcı açılıyor, uygulama o adrese istek atmıyor.
import { useEffect } from "react";
import { ExternalLink, LayoutGrid } from "lucide-react";
import type { ActiveSapContext } from "../../app-electron/shared/types";
import { useT } from "../i18n";
import { EmptyState } from "../ui/EmptyState";
import { Eyebrow } from "../ui/Eyebrow";
import AppBadges from "./AppBadges";
import AppRunView from "./AppRunView";
import { appUnavailableReason, appVisibleForRole } from "./access";
import { APP_PHASES, APPS, AXET_FLOWS_LAUNCHER_URL, LINK_APPS, PHASE_LABEL, findApp, type AppDef, type AppPhase, type LinkApp } from "./catalog";
import { useApps } from "./appsStore";
import { useReasonText } from "./reasonText";

function matches(text: string, query: string): boolean {
  return text.toLocaleLowerCase("tr").includes(query.toLocaleLowerCase("tr"));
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
  const apps = APPS.filter(
    (a) => appVisibleForRole(a, profile) && inPhase(a.phase) && (!q || matches(t(a.name), q) || matches(t(a.description), q))
  );
  const links = LINK_APPS.filter((l) => inPhase(l.phase) && (!q || matches(t(l.name), q)));
  const groups = APP_PHASES.map((p) => ({ phase: p, apps: apps.filter((a) => a.phase === p) })).filter((g) => g.apps.length > 0);

  const card = (app: AppDef) => {
    const reason = appUnavailableReason(app, avail);
    const disabled = reason !== null && reason.key !== "apps.reason.checking";
    return (
      <li key={app.id}>
        <button
          type="button"
          onClick={() => openApp(app.id)}
          aria-describedby={disabled ? `app-reason-${app.id}` : undefined}
          className={`flex h-full w-full flex-col gap-2 rounded-xl border border-line bg-card p-4 text-left transition-colors hover:border-line-strong hover:bg-hover/40 ${
            disabled ? "opacity-60" : ""
          }`}
        >
          <span className="text-sm font-semibold text-slate-100">{t(app.name)}</span>
          <span className="text-xs leading-relaxed text-slate-400">{t(app.description)}</span>
          <span className="mt-auto pt-1">
            <AppBadges app={app} />
          </span>
          {disabled && reason && (
            <span id={`app-reason-${app.id}`} className="text-2xs text-slate-500">
              {reasonText(reason)}
            </span>
          )}
        </button>
      </li>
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
          {groups.length === 0 && links.length === 0 && <EmptyState title={t("apps.noMatch")} />}
          {groups.map((g) => (
            <section key={g.phase} aria-label={t(PHASE_LABEL[g.phase])}>
              <Eyebrow as="h2" className="pb-2" count={g.apps.length}>
                {t(PHASE_LABEL[g.phase])}
              </Eyebrow>
              <ul className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">{g.apps.map(card)}</ul>
            </section>
          ))}
          {links.length > 0 && (
            <section aria-label={t("apps.more.title")} className="border-t border-line-subtle pt-4">
              <Eyebrow as="h2" count={links.length}>
                {t("apps.more.title")}
              </Eyebrow>
              <p className="pb-2 pt-1 text-xs text-slate-500">{t("apps.more.hint")}</p>
              <ul className="grid grid-cols-1 gap-x-4 md:grid-cols-2">{links.map(link)}</ul>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
