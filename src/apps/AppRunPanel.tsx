// Turun ilerlemesi ve sonucu: aşama, araç adımları (sohbetin ChatToolRun'ı),
// ajanın sorusu (sohbetin AskUserCard'ı), Durdur; bitince özet ve dosyalar.
import { FileText, FolderOpen, MessageSquare, Square } from "lucide-react";
import { useT } from "../i18n";
import { AskUserCard } from "../components/ChatBubble";
import ChatToolRun from "../components/ChatToolRun";
import { renderMarkdownLite } from "../lib/markdownLite";
import { Button } from "../ui/Button";
import { Eyebrow } from "../ui/Eyebrow";
import type { AppRun } from "./runState";

function baseName(p: string): string {
  return p.split(/[\\/]/).pop() ?? p;
}

function relative(p: string, root: string): string {
  const r = root.replace(/[\\/]+$/, "");
  return p.toLowerCase().startsWith(r.toLowerCase()) ? p.slice(r.length).replace(/^[\\/]+/, "") : baseName(p);
}

export default function AppRunPanel({
  run,
  runningLabel,
  onStop,
  onAnswer,
  onOpenFile,
  onContinueInChat,
  showFiles = true,
  selectedFile
}: {
  run: AppRun;
  runningLabel?: string;
  onStop: () => void;
  onAnswer: (index: number | number[], custom?: string) => void;
  onOpenFile: (path: string) => void;
  onContinueInChat: () => void;
  showFiles?: boolean;
  selectedFile?: string | null;
}) {
  const t = useT();
  const running = run.status === "running";
  const statusText = running
    ? run.phase === "askUser"
      ? t("apps.run.waitingAnswer")
      : run.phase === "sapApproval"
        ? t("apps.run.waitingApproval")
        : (runningLabel ?? t("apps.status.running"))
    : run.status === "failed"
      ? t("apps.run.failed", { error: run.error || t("common.unknownError") })
      : t(`apps.status.${run.status}`);

  return (
    <section aria-label={t("apps.run.title")} className="flex flex-col gap-3 rounded-xl border border-line bg-card p-4">
      <div className="flex items-center gap-2">
        <span
          aria-hidden
          className={`h-2 w-2 shrink-0 rounded-full ${
            running
              ? "animate-pulse bg-slate-300"
              : run.status === "done"
                ? "bg-[var(--status-success-text)]"
                : run.status === "failed"
                  ? "bg-[var(--status-danger-text)]"
                  : "bg-slate-500"
          }`}
        />
        <p role="status" className="min-w-0 flex-1 truncate text-sm text-slate-200">
          {statusText}
        </p>
        {running && (
          <Button size="sm" onClick={onStop}>
            <Square size={12} aria-hidden /> {t("apps.run.stop")}
          </Button>
        )}
        {!running && (
          <Button size="sm" variant="ghost" onClick={onContinueInChat}>
            <MessageSquare size={13} aria-hidden /> {t("apps.run.continueInChat")}
          </Button>
        )}
      </div>

      {run.steps.length > 0 && <ChatToolRun steps={run.steps} status={running ? "running" : "done"} />}

      {run.pendingAsk && <AskUserCard ask={run.pendingAsk} onAnswer={onAnswer} />}

      {!running && run.text.trim() && (
        <div>
          <Eyebrow className="pb-1.5">{t("apps.run.summary")}</Eyebrow>
          <div className="max-h-72 overflow-y-auto rounded-lg bg-control/50 p-3 text-sm leading-relaxed text-slate-300">
            {renderMarkdownLite(run.text)}
          </div>
        </div>
      )}

      {showFiles && !running && (
        <div>
          <div className="flex items-center gap-2 pb-1.5">
            <Eyebrow className="min-w-0 flex-1" count={run.files.length}>
              {t("apps.run.files")}
            </Eyebrow>
            <Button size="sm" variant="ghost" onClick={() => void window.api.openInExplorer(run.outDir)}>
              <FolderOpen size={13} aria-hidden /> {t("apps.run.openFolder")}
            </Button>
          </div>
          {run.files.length === 0 ? (
            <p className="text-xs text-slate-500">{t("apps.run.noFiles")}</p>
          ) : (
            <ul className="space-y-0.5">
              {run.files.map((f) => (
                <li key={f}>
                  <button
                    type="button"
                    onClick={() => onOpenFile(f)}
                    aria-current={selectedFile === f ? "true" : undefined}
                    className={`flex h-7 w-full items-center gap-2 rounded-md px-2 text-left text-xs transition-colors ${
                      selectedFile === f ? "bg-[var(--accent-glow)] text-slate-100" : "text-slate-300 hover:bg-hover/60"
                    }`}
                  >
                    <FileText size={13} aria-hidden className="shrink-0 text-slate-500" />
                    <span className="min-w-0 flex-1 truncate font-mono">{relative(f, run.outDir)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
