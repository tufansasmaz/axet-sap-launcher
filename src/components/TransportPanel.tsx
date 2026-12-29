/**
 * TransportPanel — bağlı sistemin açık transportlarını listeler.
 *
 * Salt okunur: hiçbir yazma/silme/oluşturma işlemi yok.
 * Jeton renderer'a gelmez; tüm ADT çağrıları main process'ten yapılır.
 */

// @vitest-environment jsdom

import { useState, useEffect, useCallback } from "react";
import { RefreshCw, ChevronRight, ChevronDown, Package } from "lucide-react";
import { useT } from "../i18n";
import { PANEL_TITLE, btn } from "../ui/buttons";
import { usePersistentCollapse } from "../ui/SectionToggle";
import type {
  ListTransportsResult,
  TransportObjectsResult,
  AdtTransport,
} from "../../app-electron/shared/sapReadTypes";

interface Props {
  /** Bağlı sistemin proje dizini; null ise panel boş durum gösterir. */
  projectDir: string | null;
}

function statusLabel(status: string): { label: string; color: string } {
  if (status === "D") return { label: "D", color: "text-emerald-400" };
  if (status === "R") return { label: "R", color: "text-sky-400" };
  if (status === "L") return { label: "L", color: "text-amber-400" };
  return { label: status, color: "text-slate-400" };
}

function ObjectList({
  projectDir,
  transport,
}: {
  projectDir: string;
  transport: AdtTransport;
}) {
  const t = useT();
  const [result, setResult] = useState<TransportObjectsResult | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    setResult(null);
    window.api
      .sapReadTransportObjects(projectDir, transport.number)
      .then((r) => setResult(r))
      .catch(() =>
        setResult({
          ok: false,
          error: t("transportPanel.objectsError"),
        })
      )
      .finally(() => setLoading(false));
  }, [projectDir, transport.number]);

  if (loading) {
    return (
      <div className="mt-1 pl-3 text-xs text-slate-400">
        {t("transportPanel.objectsLoading")}
      </div>
    );
  }
  if (!result?.ok || !result.objects) {
    return (
      <div className="mt-1 pl-3 text-xs text-red-400">
        {result?.error ?? t("transportPanel.objectsError")}
      </div>
    );
  }
  if (result.objects.length === 0) {
    return (
      <div className="mt-1 pl-3 text-xs text-slate-500">
        {t("transportPanel.objectsEmpty")}
      </div>
    );
  }

  return (
    <div className="mt-1 overflow-x-auto pl-3">
      <table className="min-w-full text-xs">
        <thead>
          <tr className="text-left text-slate-500">
            <th className="pb-0.5 pr-3 font-medium">{t("transportPanel.objPgmid")}</th>
            <th className="pb-0.5 pr-3 font-medium">{t("transportPanel.objType")}</th>
            <th className="pb-0.5 font-medium">{t("transportPanel.objName")}</th>
          </tr>
        </thead>
        <tbody>
          {result.objects.map((obj, idx) => (
            <tr
              key={`${obj.trkorr}-${obj.pgmid}-${obj.object}-${obj.name}-${idx}`}
              className="border-t border-line/40"
            >
              <td className="py-0.5 pr-3 font-mono text-slate-400">{obj.pgmid}</td>
              <td className="py-0.5 pr-3 font-mono text-slate-300">{obj.object}</td>
              <td className="py-0.5 font-mono text-slate-100">{obj.name}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {result.taskCount !== undefined && result.taskCount > 0 && (
        <p className="mt-1 text-[10px] text-slate-500">
          {t("transportPanel.tasks", { n: String(result.taskCount) })}
        </p>
      )}
    </div>
  );
}

function TransportRow({
  transport,
  projectDir,
}: {
  transport: AdtTransport;
  projectDir: string;
}) {
  const [open, setOpen] = useState(false);
  const st = statusLabel(transport.status);

  return (
    <li className="border-b border-line/40 last:border-b-0">
      <button
        type="button"
        className="flex w-full items-start gap-2 px-1 py-2 text-left transition hover:bg-slate-700/30"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
      >
        {open ? (
          <ChevronDown size={12} className="mt-0.5 shrink-0 text-slate-400" />
        ) : (
          <ChevronRight size={12} className="mt-0.5 shrink-0 text-slate-400" />
        )}
        <span className={`shrink-0 font-mono text-xs font-semibold ${st.color}`}>
          {st.label}
        </span>
        <span className="font-mono text-xs text-slate-200">{transport.number}</span>
        <span className="min-w-0 flex-1 truncate text-xs text-slate-400">
          {transport.description}
        </span>
        {transport.owner && (
          <span className="shrink-0 text-[10px] text-slate-500">{transport.owner}</span>
        )}
        {transport.target && (
          <span className="shrink-0 text-[10px] text-slate-500">{transport.target}</span>
        )}
      </button>
      {open && (
        <div className="pb-2">
          <ObjectList projectDir={projectDir} transport={transport} />
        </div>
      )}
    </li>
  );
}

export default function TransportPanel({ projectDir }: Props) {
  const t = useT();
  const [collapsed, toggleCollapsed] = usePersistentCollapse("transportPanel.collapsed");
  const [result, setResult] = useState<ListTransportsResult | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(() => {
    if (!projectDir) {
      setResult(null);
      return;
    }
    setLoading(true);
    window.api
      .sapReadListTransports(projectDir)
      .then((r) => setResult(r))
      .catch(() => setResult({ ok: false, error: t("common.unknownError") }))
      .finally(() => setLoading(false));
  }, [projectDir]);

  useEffect(() => {
    load();
  }, [load]);

  const count = result?.transports?.length ?? 0;

  return (
    <div>
      <div className="flex items-center justify-between">
        <button
          type="button"
          className="flex flex-1 items-center gap-1.5 py-0.5 text-left"
          onClick={toggleCollapsed}
          aria-expanded={!collapsed}
        >
          {collapsed ? (
            <ChevronRight size={12} className="shrink-0 text-slate-400" />
          ) : (
            <ChevronDown size={12} className="shrink-0 text-slate-400" />
          )}
          <Package size={12} className="shrink-0 text-slate-400" />
          <h3 className={PANEL_TITLE}>{t("transportPanel.heading")}</h3>
          {count > 0 && (
            <span className="ml-1 rounded-full bg-slate-700 px-1.5 py-0 text-[10px] text-slate-300">
              {count}
            </span>
          )}
        </button>
        <button
          type="button"
          title={t("transportPanel.refresh")}
          className={`${btn("ghost", "sm")} shrink-0`}
          disabled={loading || !projectDir}
          onClick={load}
        >
          <RefreshCw size={11} className={loading ? "animate-spin" : ""} />
        </button>
      </div>

      {!collapsed && (
        <div className="mt-2">
          {!projectDir ? (
            <p className="text-xs text-slate-500">{t("transportPanel.noSystem")}</p>
          ) : loading && !result ? (
            <p className="text-xs text-slate-400">{t("common.loading")}</p>
          ) : result?.serverDown ? (
            <p className="text-xs text-red-400">{t("transportPanel.serverDown")}</p>
          ) : result && !result.ok ? (
            <p className="text-xs text-red-400">
              {result.error ?? t("common.unknownError")}
            </p>
          ) : result?.transports?.length === 0 ? (
            <p className="text-xs text-slate-500">{t("transportPanel.empty")}</p>
          ) : result?.transports ? (
            <ul className="divide-y divide-line/40 rounded border border-line/40">
              {result.transports.map((tr) => (
                <TransportRow key={tr.number} transport={tr} projectDir={projectDir} />
              ))}
            </ul>
          ) : null}
        </div>
      )}
    </div>
  );
}
