/**
 * MonitorPanel — salt okunur sistem izleme.
 *
 * İki kart:
 *   1. Son kısa dump'lar (adt_dumps) — DEĞER bölümleri hiç gösterilmez.
 *   2. İptal edilen arka plan işleri (TBTCO, son 24 saat) — kullanıcı adı yok.
 *
 * Kilit kartı: salt okunur araç yok → hiç gösterilmiyor.
 * QA/PRD rozeti: TierBadge bileşeni ile.
 */

// @vitest-environment jsdom

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, AlertCircle, Clock } from "lucide-react";
import { useT } from "../i18n";
import { PANEL_TITLE, btn } from "../ui/buttons";
import TierBadge from "./TierBadge";
import { dispatchSystemDraft } from "../lib/systemDraft";
import type { AdtDumpsResult, AdtJobsResult } from "../../app-electron/shared/sapReadTypes";
import type { SystemTier } from "../../app-electron/shared/types";

interface Props {
  /** Bağlı sistemin proje dizini; null ise panel boş durum gösterir. */
  projectDir: string | null;
  /** Sistem kademesi (DEV/QA/PRD) — rozet için. */
  tier: SystemTier | null;
}

function formatSapDate(date: string, time: string): string {
  if (!date || date.length < 8) return date;
  const y = date.slice(0, 4);
  const m = date.slice(4, 6);
  const d = date.slice(6, 8);
  if (time && time.length >= 6) {
    const h = time.slice(0, 2);
    const min = time.slice(2, 4);
    return `${y}-${m}-${d} ${h}:${min}`;
  }
  return `${y}-${m}-${d}`;
}

export default function MonitorPanel({ projectDir, tier }: Props) {
  const t = useT();

  const [dumpsResult, setDumpsResult] = useState<AdtDumpsResult | null>(null);
  const [jobsResult, setJobsResult] = useState<AdtJobsResult | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(() => {
    if (!projectDir) {
      setDumpsResult(null);
      setJobsResult(null);
      return;
    }
    setLoading(true);
    Promise.all([
      window.api.sapReadDumps(projectDir).catch(() => ({
        ok: false as const,
        error: t("monitorPanel.dumpsError"),
      })),
      window.api.sapReadCancelledJobs(projectDir).catch(() => ({
        ok: false as const,
        error: t("monitorPanel.jobsError"),
      })),
    ])
      .then(([dumps, jobs]) => {
        setDumpsResult(dumps);
        setJobsResult(jobs);
      })
      .finally(() => setLoading(false));
  }, [projectDir, t]);

  useEffect(() => {
    load();
  }, [load]);

  if (!projectDir) {
    return (
      <p className="text-xs text-slate-500">{t("monitorPanel.notConnected")}</p>
    );
  }

  const serverDown = dumpsResult?.serverDown || jobsResult?.serverDown;

  return (
    <div className="space-y-4">
      {/* Üst bar: başlık + tier rozeti + yenile */}
      <div className="flex items-center gap-2">
        <h3 className={PANEL_TITLE}>{t("monitorPanel.heading")}</h3>
        {tier && <TierBadge tier={tier} />}
        <div className="flex-1" />
        <button
          type="button"
          title={t("monitorPanel.refresh")}
          className={`${btn("ghost", "sm")} shrink-0`}
          disabled={loading}
          onClick={load}
        >
          <RefreshCw size={11} className={loading ? "animate-spin" : ""} />
        </button>
      </div>

      {serverDown && (
        <p className="text-xs text-red-400">{t("monitorPanel.serverDown")}</p>
      )}

      {/* Dump'lar */}
      <section>
        <h4 className="mb-1.5 text-xs font-semibold text-slate-400">
          {t("monitorPanel.dumpsHeading")}
        </h4>
        {!dumpsResult ? (
          <p className="text-xs text-slate-400">{t("common.loading")}</p>
        ) : !dumpsResult.ok ? (
          <p className="text-xs text-red-400">
            {dumpsResult.error ?? t("monitorPanel.dumpsError")}
          </p>
        ) : !dumpsResult.dumps || dumpsResult.dumps.length === 0 ? (
          <p className="text-xs text-slate-500">{t("monitorPanel.dumpsEmpty")}</p>
        ) : (
          <ul className="divide-y divide-line/40 rounded border border-line/40">
            {dumpsResult.dumps.map((dump, idx) => (
              <li
                key={`${dump.date}-${dump.title}-${idx}`}
                className="flex items-start gap-2 px-2 py-1.5"
              >
                <AlertCircle size={12} className="mt-0.5 shrink-0 text-red-400" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs text-slate-200" title={dump.title}>
                    {dump.title}
                  </p>
                  {dump.date && (
                    <p className="text-[10px] text-slate-500">{dump.date}</p>
                  )}
                </div>
                {/* "Sohbette incele" — başlık metin olarak gider, DEĞER yok */}
                <button
                  type="button"
                  className={`${btn("ghost", "sm")} shrink-0 text-[10px]`}
                  onClick={() =>
                    dispatchSystemDraft(
                      `${t("monitorPanel.openInChatPrefix")}${dump.title}`
                    )
                  }
                  title={t("monitorPanel.openInChat")}
                >
                  {t("monitorPanel.openInChat")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* İptal edilen işler */}
      <section>
        <h4 className="mb-1.5 text-xs font-semibold text-slate-400">
          {t("monitorPanel.jobsHeading")}
        </h4>
        {!jobsResult ? (
          <p className="text-xs text-slate-400">{t("common.loading")}</p>
        ) : !jobsResult.ok ? (
          <p className="text-xs text-red-400">
            {jobsResult.error ?? t("monitorPanel.jobsError")}
          </p>
        ) : !jobsResult.jobs || jobsResult.jobs.length === 0 ? (
          <p className="text-xs text-slate-500">{t("monitorPanel.jobsEmpty")}</p>
        ) : (
          <ul className="divide-y divide-line/40 rounded border border-line/40">
            {jobsResult.jobs.map((job, idx) => (
              <li
                key={`${job.startDate}-${job.startTime}-${job.jobname}-${idx}`}
                className="flex items-center gap-2 px-2 py-1.5"
              >
                <Clock size={12} className="shrink-0 text-amber-400" />
                <span className="font-mono text-xs text-slate-200">{job.jobname}</span>
                <span className="ml-auto shrink-0 text-[10px] text-slate-500">
                  {formatSapDate(job.startDate, job.startTime)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
