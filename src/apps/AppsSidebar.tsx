// Uygulamalar modunun kenar çubuğu: arama, son kullanılanlar, fazlar ve
// axet.flows bağlantısı. Kartlar ekranda; burası yalnız gezinti.
import { ExternalLink, Search } from "lucide-react";
import type { SkillProfile } from "../../app-electron/shared/types";
import { useT } from "../i18n";
import { ActiveLine } from "../shell/SidebarFooter";
import { Eyebrow } from "../ui/Eyebrow";
import { APP_PHASES, APPS, AXET_FLOWS_LAUNCHER_URL, LINK_APPS, PHASE_LABEL, findApp, type AppPhase } from "./catalog";
import { PHASE_DISPLAY_KEY, PHASE_ICONS } from "./icons";
import { appVisibleForRole } from "./access";
import { useApps } from "./appsStore";

const ROW = "group relative flex h-7 w-full cursor-pointer items-center gap-2 rounded-md px-2 text-left text-sm transition-colors";
const rowClass = (active: boolean) =>
  `${ROW} ${active ? "bg-[var(--accent-glow)] text-slate-100" : "text-slate-400 hover:bg-hover/60 hover:text-slate-300"}`;

export function visiblePhaseCounts(profile: SkillProfile | null): Record<AppPhase, number> {
  const counts = Object.fromEntries(APP_PHASES.map((p) => [p, 0])) as Record<AppPhase, number>;
  for (const app of APPS) if (appVisibleForRole(app, profile)) counts[app.phase] += 1;
  for (const link of LINK_APPS) counts[link.phase] += 1;
  return counts;
}

export default function AppsSidebar({ onShowCatalog }: { onShowCatalog: () => void }) {
  const t = useT();
  const { query, setQuery, phase, setPhase, selectedAppId, openApp, avail, recentAppIds } = useApps();
  const counts = visiblePhaseCounts(avail?.profile ?? null);
  const total = APP_PHASES.reduce((n, p) => n + counts[p], 0);

  // Son kullanılanlar: ID'ler kataloğa göre doğrulanıyor (silinmiş kart
  // listede asılı kalmasın) ve role göre görünürler.
  const profile = avail?.profile ?? null;
  const recentApps = recentAppIds
    .map((id) => findApp(id))
    .filter((a): a is NonNullable<typeof a> => a !== null && appVisibleForRole(a, profile));

  const pickPhase = (p: AppPhase | "all") => {
    setPhase(p);
    openApp(null);
    onShowCatalog();
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Arama kutusu */}
      <div className="flex h-[54px] shrink-0 items-center gap-1.5 px-2.5">
        <div className="flex min-w-0 flex-1 items-center rounded-lg bg-control ring-1 ring-inset ring-line focus-within:ring-accent-500/40">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center text-slate-500">
            <Search size={14} aria-hidden />
          </span>
          <input
            data-sidebar-search
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              if (selectedAppId) openApp(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                setQuery("");
              }
            }}
            aria-label={t("apps.search")}
            placeholder={t("apps.search")}
            className="min-w-0 flex-1 bg-transparent text-xs text-slate-200 outline-none placeholder:text-slate-500"
          />
        </div>
      </div>

      <nav aria-label={t("apps.phases")} className="min-h-0 flex-1 overflow-y-auto px-2.5 pb-3">
        {/* Son kullanılanlar — yalnız en az bir çalıştırma varsa */}
        {recentApps.length > 0 && (
          <div className="mb-3">
            <Eyebrow className="px-0.5 pb-1.5">{t("apps.recent")}</Eyebrow>
            <div className="space-y-0.5">
              {recentApps.map((app) => {
                const active = selectedAppId === app.id && !phase;
                return (
                  <button
                    key={app.id}
                    type="button"
                    className={rowClass(active)}
                    onClick={() => {
                      openApp(app.id);
                      onShowCatalog();
                    }}
                  >
                    {active && <ActiveLine />}
                    <span className="min-w-0 flex-1 truncate">{t(app.name)}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Tümü + Kategori satırları */}
        <Eyebrow className="px-0.5 pb-1.5">{t("apps.phases")}</Eyebrow>
        <div className="space-y-0.5">
          {/* Tümü */}
          <button
            type="button"
            className={rowClass(phase === "all")}
            aria-current={phase === "all" ? "true" : undefined}
            onClick={() => pickPhase("all")}
          >
            {phase === "all" && <ActiveLine />}
            <span className="min-w-0 flex-1 truncate">{t("apps.allPhases")}</span>
            <span className="text-2xs tabular-nums text-slate-500">{total}</span>
          </button>

          {/* Faz satırları — ikon + Türkçe ad + İngilizce alt not + sayı */}
          {APP_PHASES.filter((p) => counts[p] > 0).map((p) => {
            const Icon = PHASE_ICONS[p];
            const active = phase === p;
            return (
              <button
                key={p}
                type="button"
                className={`${ROW} h-auto min-h-[2rem] py-1 ${active ? "bg-[var(--accent-glow)] text-slate-100" : "text-slate-400 hover:bg-hover/60 hover:text-slate-300"}`}
                aria-current={active ? "true" : undefined}
                onClick={() => pickPhase(p)}
              >
                {active && <ActiveLine />}
                <Icon size={14} aria-hidden className="shrink-0" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm leading-tight">{t(PHASE_DISPLAY_KEY[p])}</span>
                  <span className="block truncate text-2xs text-slate-500 leading-tight">{t(PHASE_LABEL[p])}</span>
                </span>
                <span className="text-2xs tabular-nums text-slate-500">{counts[p]}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* axet.flows bağlantısı — kaydırmanın dışında, sabit alt */}
      <div className="shrink-0 border-t border-line-subtle px-3 py-2">
        <button
          type="button"
          onClick={() => void window.api.openExternalUrl(AXET_FLOWS_LAUNCHER_URL)}
          className="flex w-full items-center gap-1.5 rounded-md px-1 py-1 text-left text-xs text-slate-500 transition-colors hover:text-slate-300"
        >
          <ExternalLink size={12} aria-hidden className="shrink-0" />
          <span className="min-w-0 flex-1 truncate">{t("apps.moreAtFlows")}</span>
        </button>
      </div>
    </div>
  );
}
