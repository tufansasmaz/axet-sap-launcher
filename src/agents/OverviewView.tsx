// Pano — ekibin kontrol paneli (sade sürüm). Tek bakışta durum:
// dikkat gerektiren ajanlar üstte, tüm ajan listesi, son olaylar, kısa sağlık özeti.
import { type ReactNode } from "react";
import { ArrowRight, AlertCircle, HelpCircle, CheckCircle2 } from "lucide-react";
import { useT } from "../i18n";
import { useTerminalStore } from "../stores/terminalStoreContext";
import type { TerminalWorkspace } from "../stores/terminalTypes";
import type { WorkspaceView } from "../../app-electron/shared/types";
import { ENGINE_LABEL, agentName } from "./agentLabels";
import { useAgentStatuses } from "./agentStatusContext";
import { agentPanes, TONE_DOT, cardStatus } from "./agentView";
import { useFlow } from "./flowContext";
import { flowBody } from "./flowText";
import { overviewOf } from "./overview";

// ─── Yardımcı bileşenler ────────────────────────────────────────────────────

function Card({
  title,
  target,
  workspaceId,
  className = "",
  children
}: {
  title: string;
  target?: WorkspaceView;
  workspaceId: string;
  className?: string;
  children: ReactNode;
}) {
  const t = useT();
  const { commands } = useTerminalStore();
  return (
    <section aria-label={title} className={`flex min-w-0 flex-col rounded-lg border border-line bg-card p-4 ${className}`}>
      <div className="flex items-center gap-2">
        <h3 className="min-w-0 flex-1 truncate text-sm font-semibold text-slate-100">{title}</h3>
        {target && (
          <button
            type="button"
            data-overview-card={target}
            aria-label={t("overview.open", { name: title })}
            title={t("overview.open", { name: title })}
            onClick={() => commands.setWorkspaceView(workspaceId, target)}
            className="rounded p-0.5 text-slate-500 hover:bg-hover hover:text-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
          >
            <ArrowRight size={12} />
          </button>
        )}
      </div>
      <div className="mt-2 flex min-w-0 flex-1 flex-col gap-2">{children}</div>
    </section>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="py-3 text-center text-2xs text-slate-500">{children}</p>;
}

// ─── Ana bileşen ────────────────────────────────────────────────────────────

export default function OverviewView({ workspace }: { workspace: TerminalWorkspace }) {
  const t = useT();
  const { commands } = useTerminalStore();
  const { statuses, engines } = useAgentStatuses();
  const { events: allEvents } = useFlow();
  const now = Date.now();

  const o = overviewOf({ workspace, statuses, events: allEvents, engines });
  const panes = agentPanes(workspace);

  // Dikkat gerektiren ajanlar: hata → soru → çalışıyor; kapalıysa göster (hata varsa)
  const attention = panes.filter((p) => {
    const cs = cardStatus(p, statuses[p.id], now);
    return cs.tone === "danger" || cs.tone === "warning";
  });
  // Hata önce, sonra uyarı
  attention.sort((a, b) => {
    const ta = cardStatus(a, statuses[a.id], now).tone;
    const tb = cardStatus(b, statuses[b.id], now).tone;
    if (ta === "danger" && tb !== "danger") return -1;
    if (tb === "danger" && ta !== "danger") return 1;
    return 0;
  });

  const recent = allEvents
    .filter((e) => e.workspaceId === workspace.id)
    .slice(-8)
    .reverse();

  const hm = (at: number) =>
    new Date(at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

  return (
    <section aria-label={t("overview.title")} data-overview-view="" className="chat-scroll h-full overflow-y-auto">
      <div className="mx-auto flex max-w-4xl flex-col gap-4 px-8 py-6">

        {/* Başlık */}
        <header className="flex min-w-0 items-baseline gap-3">
          <h2 className="min-w-0 flex-1 truncate text-base font-medium text-slate-100">{workspace.name}</h2>
          <p className="shrink-0 text-xs text-slate-500">
            {t("dash.statusSummary", {
              running: o.agents.running,
              asking: o.agents.asking,
              error: o.agents.error,
              total: o.agents.total
            })}
          </p>
        </header>

        {/* Dikkat gerektiriyor */}
        <Card title={t("dash.attention")} workspaceId={workspace.id}>
          {attention.length === 0 ? (
            <p className="flex items-center gap-2 py-1 text-xs text-status-success-text">
              <CheckCircle2 size={14} aria-hidden="true" />
              {t("dash.attentionNone")}
            </p>
          ) : (
            <ul className="flex flex-col gap-1">
              {attention.map((pane) => {
                const cs = cardStatus(pane, statuses[pane.id], now);
                const name = agentName(pane, t);
                const Icon = cs.tone === "danger" ? AlertCircle : HelpCircle;
                const iconCls = cs.tone === "danger" ? "text-status-danger-solid" : "text-status-warning-text";
                const engine = pane.agent ? t(ENGINE_LABEL[pane.agent.engine]) : null;
                return (
                  <li key={pane.id} className="flex min-w-0 items-center gap-2 rounded px-1.5 py-1.5 hover:bg-hover">
                    <Icon size={14} className={`shrink-0 ${iconCls}`} aria-hidden="true" />
                    <button
                      type="button"
                      aria-label={t("dash.openPane", { name })}
                      onClick={() => commands.revealPane(pane.id)}
                      className="min-w-0 flex-1 truncate text-left text-xs text-slate-100 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
                    >
                      {name}
                    </button>
                    {engine && <span className="shrink-0 text-2xs text-slate-500">{engine}</span>}
                    <span className={`shrink-0 text-2xs ${cs.tone === "danger" ? "text-status-danger-solid" : "text-status-warning-text"}`}>
                      {t(cs.key, cs.params ?? {})}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-5">
          {/* Ajan durumu — geniş */}
          <Card title={t("dash.agentStatus")} workspaceId={workspace.id} target="office" className="lg:col-span-3">
            {panes.length === 0 ? (
              <Empty>{t("dash.agentsEmpty")}</Empty>
            ) : (
              <ul className="flex flex-col divide-y divide-line">
                {panes.map((pane) => {
                  const cs = cardStatus(pane, statuses[pane.id], now);
                  const name = agentName(pane, t);
                  const engine = pane.agent ? t(ENGINE_LABEL[pane.agent.engine]) : null;
                  const role = pane.agent?.role || pane.shellAgent?.role || "";
                  return (
                    <li key={pane.id} className="flex min-w-0 items-center gap-2.5 py-2 first:pt-1 last:pb-1 hover:bg-hover rounded px-1">
                      <span aria-hidden="true" className={`h-1.5 w-1.5 shrink-0 rounded-full ${TONE_DOT[cs.tone]}`} />
                      <button
                        type="button"
                        aria-label={t("dash.openPane", { name })}
                        onClick={() => commands.revealPane(pane.id)}
                        className="min-w-0 flex-1 truncate text-left text-xs text-slate-100 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
                      >
                        {name}
                      </button>
                      {role && (
                        <span className="shrink-0 max-w-[8rem] truncate text-2xs text-slate-500" title={role}>
                          {role}
                        </span>
                      )}
                      {engine && <span className="shrink-0 text-2xs text-slate-500">{engine}</span>}
                      <span className="shrink-0 text-2xs text-slate-400">{t(cs.key, cs.params ?? {})}</span>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          {/* Son olaylar + Sağlık — dar */}
          <div className="flex flex-col gap-4 lg:col-span-2">
            <Card title={t("overview.events")} workspaceId={workspace.id}>
              {recent.length === 0 ? (
                <Empty>{t("flow.empty")}</Empty>
              ) : (
                <ol className="flex flex-col gap-1">
                  {recent.map((event) => (
                    <li key={event.id} className="flex min-w-0 gap-2 text-2xs text-slate-400">
                      <span className="shrink-0 font-mono tabular-nums text-slate-500">{hm(event.at)}</span>
                      <span className="shrink-0 text-slate-200">{event.name}</span>
                      <span className="min-w-0 truncate">{flowBody(event, t)}</span>
                    </li>
                  ))}
                </ol>
              )}
            </Card>

            <Card title={t("dash.health")} workspaceId={workspace.id}>
              <HealthRow name={t("overview.repo")} workspaceId={workspace.id}>
                {workspace.root ? (
                  <span title={workspace.root} className="block truncate font-mono text-2xs text-slate-300">
                    {workspace.root}
                  </span>
                ) : (
                  <span className="text-2xs text-slate-400">{t("overview.repoNone")}</span>
                )}
              </HealthRow>
              <HealthRow name={t("overview.engines")} target="tools" workspaceId={workspace.id}>
                <span className="text-2xs text-slate-400">
                  {o.engines.known
                    ? `${o.engines.installed}/${o.engines.total} ${t("overview.enginesInstalled")}`
                    : t("overview.enginesUnknown")}
                </span>
              </HealthRow>
            </Card>
          </div>
        </div>
      </div>
    </section>
  );
}

function HealthRow({
  name,
  target,
  workspaceId,
  children
}: {
  name: string;
  target?: WorkspaceView;
  workspaceId: string;
  children: ReactNode;
}) {
  const t = useT();
  const { commands } = useTerminalStore();
  const body = (
    <>
      <span className="text-2xs text-slate-200">{name}</span>
      {children}
    </>
  );
  if (!target) return <div className="flex min-w-0 flex-col gap-0.5 px-1.5 py-1">{body}</div>;
  return (
    <button
      type="button"
      aria-label={t("overview.open", { name })}
      onClick={() => commands.setWorkspaceView(workspaceId, target)}
      className="flex min-w-0 flex-col gap-0.5 rounded px-1.5 py-1 text-left hover:bg-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
    >
      {body}
    </button>
  );
}
