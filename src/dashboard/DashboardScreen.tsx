// Pano ekranı — tek bakışta durum özeti.
//
// Tasarım ilkesi: "daha fazla UI değil, daha güçlü hiyerarşi."
// Grafik/sayı kalabalığı yok; dikkat gerektiren şeyler, bağlı sistemler,
// son sohbetler ve uygulamalar. Tokenlar gizli veri: `window.api.axetSessionStats`
// yoksa kart hiç çizilmiyor.
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronRight,
  MessageSquare,
  PackageOpen,
  Server,
  Zap
} from "lucide-react";
import { useT } from "../i18n";
import TierBadge from "../components/TierBadge";
import TransportPanel from "../components/TransportPanel";
import { useAgentStatuses } from "../agents/agentStatusContext";
import { useApps } from "../apps/appsStore";
import { findApp } from "../apps/catalog";
import { useChatStore } from "../stores/chatStore";
import type { ActiveSapContext } from "../../app-electron/shared/types";
import type { SapWriteState } from "../../app-electron/shared/sapWriteTypes";
import type { Activity } from "../shell/activity";

export interface DashboardScreenProps {
  sapWriteState: SapWriteState;
  activeSystems: ActiveSapContext[];
  onGoToMode: (mode: Activity) => void;
}

interface PeriodStats {
  tokens: number;
  sessions: number;
  avgDurationSec: number | null;
}

interface SessionStats {
  today: PeriodStats | null;
  week: PeriodStats | null;
}

function CardSection({ title, icon, children }: { title: string; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-card p-4">
      <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-300">
        <span className="text-slate-500">{icon}</span>
        {title}
      </h2>
      {children}
    </section>
  );
}

function EmptyMsg({ text }: { text: string }) {
  return <p className="text-sm text-slate-500">{text}</p>;
}

function RowButton({ label, sub, onClick }: { label: string; sub?: string; onClick?: () => void }) {
  const base = "flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-left";
  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={`${base} hover:bg-hover`}>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm text-slate-200">{label}</span>
          {sub && <span className="block truncate text-xs text-slate-500">{sub}</span>}
        </span>
        <ChevronRight size={13} className="shrink-0 text-slate-600" aria-hidden />
      </button>
    );
  }
  return (
    <div className={`${base} cursor-default`}>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm text-slate-200">{label}</span>
        {sub && <span className="block truncate text-xs text-slate-500">{sub}</span>}
      </span>
    </div>
  );
}

export default function DashboardScreen({ sapWriteState, activeSystems, onGoToMode }: DashboardScreenProps) {
  const t = useT();
  const { statuses } = useAgentStatuses();
  const { recentAppIds } = useApps();
  const { sessions } = useChatStore();
  const [sessionStats, setSessionStats] = useState<SessionStats | null>(null);
  const devSystems = activeSystems.filter((s) => s.tier === "DEV" && s.projectDir);

  // Jeton & süre — opsiyonel IPC; yoksa kart gizleniyor.
  useEffect(() => {
    const api = window.api as { axetSessionStats?: () => Promise<SessionStats> };
    if (!api.axetSessionStats) return;
    api.axetSessionStats().then(setSessionStats).catch(() => {/* gizle */});
  }, []);

  // Ajan sayıları.
  const statusList = Object.values(statuses);
  const agentRunning = statusList.filter((s) => s.state === "running").length;
  const agentAsking = statusList.filter((s) => s.state === "asking").length;
  const agentError = statusList.filter((s) => s.state === "error").length;

  // Dikkat: bekleyen SAP yazma, soru soran ve hatalı ajanlar.
  const pendingWriteCount = sapWriteState.pending.length;
  const hasAttention = pendingWriteCount > 0 || agentAsking > 0 || agentError > 0;

  // Son sohbetler (en yeni önce, en çok 5).
  const recentSessions = sessions.slice(0, 5);

  // Son uygulamalar (katalogdan doğrulanmış).
  const recentApps = recentAppIds
    .map((id) => findApp(id))
    .filter((a): a is NonNullable<typeof a> => a !== null)
    .slice(0, 5);

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-app p-4">
      {/* Dikkat şeridi — boşsa hiç çizilmiyor (gürültü yok). */}
      {hasAttention && (
        <section
          className="mb-4 flex flex-col gap-1 rounded-lg border border-[var(--status-warning-border)] bg-[var(--status-warning-bg)] p-3"
          aria-label={t("dashboard.attentionTitle")}
        >
          <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-[var(--status-warning-text)]">
            <AlertTriangle size={14} aria-hidden />
            {t("dashboard.attentionTitle")}
          </div>
          {pendingWriteCount > 0 && (
            <button
              type="button"
              onClick={() => onGoToMode("sapLauncher")}
              className="flex items-center gap-2 rounded px-2 py-1 text-sm text-[var(--status-warning-text)] hover:bg-black/10"
            >
              <span className="flex-1 text-left">{t("dashboard.sapWritePending", { count: pendingWriteCount })}</span>
              <span className="text-xs">{t("dashboard.sapWriteGo")} <ChevronRight size={11} className="inline" aria-hidden /></span>
            </button>
          )}
          {agentAsking > 0 && (
            <button
              type="button"
              onClick={() => onGoToMode("terminal")}
              className="flex items-center gap-2 rounded px-2 py-1 text-sm text-[var(--status-warning-text)] hover:bg-black/10"
            >
              <span className="flex-1 text-left">{t("dashboard.agentsAsking", { count: agentAsking })}</span>
              <span className="text-xs">{t("dashboard.agentsGo")} <ChevronRight size={11} className="inline" aria-hidden /></span>
            </button>
          )}
          {agentError > 0 && (
            <button
              type="button"
              onClick={() => onGoToMode("terminal")}
              className="flex items-center gap-2 rounded px-2 py-1 text-sm text-[var(--status-warning-text)] hover:bg-black/10"
            >
              <span className="flex-1 text-left">{t("dashboard.agentsError", { count: agentError })}</span>
              <span className="text-xs">{t("dashboard.agentsGo")} <ChevronRight size={11} className="inline" aria-hidden /></span>
            </button>
          )}
        </section>
      )}

      {/* İki sütunlu ızgara: 1fr + 1fr */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">

        {/* Sistemler */}
        <CardSection title={t("dashboard.systemsTitle")} icon={<Server size={14} />}>
          {activeSystems.length === 0 ? (
            <EmptyMsg text={t("dashboard.systemsEmpty")} />
          ) : (
            <ul className="flex flex-col gap-1">
              {activeSystems.map((sys) => (
                <li key={sys.uuid} className="flex items-center gap-2 rounded px-2 py-1.5">
                  <span
                    className={`h-2 w-2 shrink-0 rounded-full ${sys.verified ? "bg-[var(--status-success-text)]" : "bg-[var(--status-warning-text)]"}`}
                    aria-hidden
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold text-slate-200">{sys.systemId}</span>
                    <span className="block truncate text-xs text-slate-500">{sys.client} / {sys.username}</span>
                  </span>
                  {sys.tier && <TierBadge tier={sys.tier} />}
                  <button
                    type="button"
                    onClick={() => onGoToMode("axetCode")}
                    title={t("dashboard.openInChat")}
                    className="rounded px-1.5 py-0.5 text-xs text-slate-500 hover:bg-hover hover:text-slate-200"
                  >
                    {t("dashboard.openInChat")}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </CardSection>

        {/* Ajanlar özeti */}
        <CardSection title={t("dashboard.agentsSummaryTitle")} icon={<Bot size={14} />}>
          <div className="mb-3 grid grid-cols-3 gap-2 text-center">
            <div>
              <div className="text-xl font-bold text-slate-200">{agentRunning}</div>
              <div className="text-xs text-slate-500">{t("dashboard.agentsSummaryRunning")}</div>
            </div>
            <div>
              <div className="text-xl font-bold text-[var(--status-warning-text)]">{agentAsking}</div>
              <div className="text-xs text-slate-500">{t("dashboard.agentsSummaryAsking")}</div>
            </div>
            <div>
              <div className={`text-xl font-bold ${agentError > 0 ? "text-[var(--status-danger-text)]" : "text-slate-200"}`}>{agentError}</div>
              <div className="text-xs text-slate-500">{t("dashboard.agentsSummaryError")}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => onGoToMode("terminal")}
            className="flex w-full items-center justify-center gap-1 rounded py-1 text-xs text-slate-500 hover:bg-hover hover:text-slate-200"
          >
            {t("dashboard.agentsGoAgents")}
            <ChevronRight size={11} aria-hidden />
          </button>
        </CardSection>

        {/* Son sohbetler */}
        <CardSection title={t("dashboard.recentChatsTitle")} icon={<MessageSquare size={14} />}>
          {recentSessions.length === 0 ? (
            <EmptyMsg text={t("dashboard.recentChatsEmpty")} />
          ) : (
            <ul className="flex flex-col">
              {recentSessions.map((s) => (
                <li key={s.id}>
                  <RowButton
                    label={s.title || "—"}
                    onClick={() => onGoToMode("axetCode")}
                  />
                </li>
              ))}
            </ul>
          )}
        </CardSection>

        {/* Son uygulamalar */}
        <CardSection title={t("dashboard.recentAppsTitle")} icon={<PackageOpen size={14} />}>
          {recentApps.length === 0 ? (
            <EmptyMsg text={t("dashboard.recentAppsEmpty")} />
          ) : (
            <ul className="flex flex-col">
              {recentApps.map((app) => (
                <li key={app.id}>
                  <RowButton
                    label={t(app.name)}
                    onClick={() => onGoToMode("apps")}
                  />
                </li>
              ))}
            </ul>
          )}
        </CardSection>

        {/* Jeton & Süre — IPC yoksa veya sıfırsa hiç çizilmiyor. */}
        {sessionStats && (sessionStats.today || sessionStats.week) && (
          <CardSection title={t("dashboard.tokensTitle")} icon={<Zap size={14} />}>
            <div className="grid grid-cols-2 gap-3">
              {sessionStats.today && (
                <div>
                  <div className="mb-1 text-xs font-medium text-slate-400">{t("dashboard.tokensToday")}</div>
                  <div className="text-lg font-bold text-slate-200">{sessionStats.today.tokens.toLocaleString()}</div>
                  <div className="text-xs text-slate-500">{t("dashboard.tokensTotal")}</div>
                  <div className="mt-1 text-sm text-slate-300">{sessionStats.today.sessions} {t("dashboard.tokensTurns")}</div>
                  {sessionStats.today.avgDurationSec !== null && (
                    <div className="text-xs text-slate-500">{t("dashboard.tokensAvgDuration")}: {t("dashboard.tokensDurationSec", { sec: Math.round(sessionStats.today.avgDurationSec) })}</div>
                  )}
                </div>
              )}
              {sessionStats.week && (
                <div>
                  <div className="mb-1 text-xs font-medium text-slate-400">{t("dashboard.tokens7d")}</div>
                  <div className="text-lg font-bold text-slate-200">{sessionStats.week.tokens.toLocaleString()}</div>
                  <div className="text-xs text-slate-500">{t("dashboard.tokensTotal")}</div>
                  <div className="mt-1 text-sm text-slate-300">{sessionStats.week.sessions} {t("dashboard.tokensTurns")}</div>
                  {sessionStats.week.avgDurationSec !== null && (
                    <div className="text-xs text-slate-500">{t("dashboard.tokensAvgDuration")}: {t("dashboard.tokensDurationSec", { sec: Math.round(sessionStats.week.avgDurationSec) })}</div>
                  )}
                </div>
              )}
            </div>
          </CardSection>
        )}

        {/* Transportlarım: bağlı DEV sistemlerin açık transportları (salt okunur). */}
        <CardSection title={t("dashboard.transportsTitle")} icon={<CheckCircle2 size={14} />}>
          {devSystems.length === 0 ? (
            <EmptyMsg text={t("dashboard.transportsPlaceholder")} />
          ) : (
            devSystems.map((s) => (
              <div key={s.projectDir} className="flex flex-col gap-1">
                {devSystems.length > 1 && <div className="text-2xs text-slate-500">{s.systemId}</div>}
                <TransportPanel projectDir={s.projectDir} />
              </div>
            ))
          )}
        </CardSection>
      </div>
    </div>
  );
}
