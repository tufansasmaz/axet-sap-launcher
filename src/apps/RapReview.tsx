// RAP Companion: inceleme (adımlar + dosyalar + adımı yeniden üret) ve en
// sonda, ayrı bir bölümde, açık onayla DEV'e yazma.
import { FileText, RefreshCw, ShieldCheck } from "lucide-react";
import type { ActiveSapContext } from "../../app-electron/shared/types";
import { useT } from "../i18n";
import TierBadge from "../components/TierBadge";
import { Button } from "../ui/Button";
import { Eyebrow } from "../ui/Eyebrow";
import { RAP_STEPS } from "./catalog";
import type { Reason } from "./access";
import { filesByStep, pushableFiles, rapWriteBlocker, type RapState } from "./rapFlow";
import { useReasonText } from "./reasonText";

function baseName(p: string): string {
  return p.split(/[\\/]/).pop() ?? p;
}

export default function RapReview({
  rap,
  system,
  packageName,
  gate,
  busy,
  selectedFile,
  onOpenFile,
  onToggleFile,
  onRegenerate,
  onConfirm,
  onWrite,
  onBackToReview
}: {
  rap: RapState;
  system: ActiveSapContext | null;
  packageName: string;
  /** writeBlocker sonucu: rol, sistem, kademe, paket. */
  gate: Reason | null;
  busy: boolean;
  selectedFile: string | null;
  onOpenFile: (path: string) => void;
  onToggleFile: (path: string) => void;
  onRegenerate: (stepId: string) => void;
  onConfirm: (value: boolean) => void;
  onWrite: () => void;
  onBackToReview: () => void;
}) {
  const t = useT();
  const reasonText = useReasonText();
  const groups = filesByStep(rap);
  const reviewing = rap.phase === "review";
  const pushable = pushableFiles(rap);
  const blocker = rapWriteBlocker(rap, gate);
  // Onay kutusu kapı kapalıyken de işaretlenemiyor: yazılamayacak bir şeyi "onaylamak" yanlış bilgi olurdu.
  const confirmDisabled = !reviewing || busy || gate !== null || pushable.length === 0;

  return (
    <>
      <section aria-label={t("apps.rap.review")} className="flex flex-col gap-3 rounded-xl border border-line bg-card p-4">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">{t("apps.rap.review")}</h2>
          <p className="mt-0.5 text-xs text-slate-500">{t("apps.rap.reviewHint")}</p>
        </div>
        <ol className="flex flex-col gap-2">
          {RAP_STEPS.map((step, i) => {
            const files = groups.find((g) => g.stepId === step.id)?.files ?? [];
            const regenerating = rap.phase === "regenerating" && rap.regeneratingStep === step.id;
            return (
              <li key={step.id} className="rounded-lg border border-line-subtle p-2.5">
                <div className="flex items-center gap-2">
                  <span className="w-5 shrink-0 text-2xs tabular-nums text-slate-500">{i}</span>
                  <span className="min-w-0 flex-1 truncate text-sm text-slate-200">{t(step.label)}</span>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={!reviewing || busy}
                    onClick={() => onRegenerate(step.id)}
                    aria-label={`${t("apps.rap.regenerateStep")}: ${t(step.label)}`}
                  >
                    <RefreshCw size={12} aria-hidden className={regenerating ? "animate-spin" : ""} /> {t("apps.rap.regenerateStep")}
                  </Button>
                </div>
                {files.length === 0 ? (
                  <p className="pl-7 pt-1 text-xs text-slate-500">{t("apps.rap.noStepFiles")}</p>
                ) : (
                  <ul className="space-y-0.5 pl-5 pt-1">
                    {files.map((f) => (
                      <li key={f} className="flex items-center gap-1.5">
                        {step.id !== "plan" ? (
                          <input
                            type="checkbox"
                            className="h-3.5 w-3.5 shrink-0"
                            aria-label={`${t("apps.rap.include")}: ${baseName(f)}`}
                            checked={!rap.excluded.includes(f)}
                            disabled={!reviewing || busy}
                            onChange={() => onToggleFile(f)}
                          />
                        ) : (
                          <span className="w-3.5 shrink-0" />
                        )}
                        <button
                          type="button"
                          onClick={() => onOpenFile(f)}
                          aria-current={selectedFile === f ? "true" : undefined}
                          className={`flex h-7 min-w-0 flex-1 items-center gap-2 rounded-md px-2 text-left text-xs transition-colors ${
                            selectedFile === f ? "bg-[var(--accent-glow)] text-slate-100" : "text-slate-300 hover:bg-hover/60"
                          }`}
                        >
                          <FileText size={13} aria-hidden className="shrink-0 text-slate-500" />
                          <span className="min-w-0 flex-1 truncate font-mono">{baseName(f)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            );
          })}
        </ol>
      </section>

      {/* SAP'ye yazma EN SONDA ve ayrı: önce bütün adımlar incelenir. */}
      <section aria-label={t("apps.rap.writeTitle")} className="flex flex-col gap-3 rounded-xl border border-line bg-card p-4">
        <div className="flex items-center gap-2">
          <ShieldCheck size={15} aria-hidden className="text-slate-400" />
          <h2 className="min-w-0 flex-1 text-sm font-semibold text-slate-100">{t("apps.rap.writeTitle")}</h2>
          {system?.tier && <TierBadge tier={system.tier} />}
        </div>
        <Eyebrow>
          {t("apps.rap.writeSummary", {
            count: pushable.length,
            system: system ? system.systemId : "—",
            package: packageName.trim().toUpperCase() || "—"
          })}
        </Eyebrow>
        {rap.phase === "written" ? (
          <div className="flex flex-wrap items-center gap-2">
            <p className="min-w-0 flex-1 text-sm text-slate-300">{t("apps.rap.written")}</p>
            <Button size="sm" onClick={onBackToReview}>
              {t("apps.rap.backToReview")}
            </Button>
          </div>
        ) : (
          <>
            <label className={`flex items-start gap-2 text-sm ${confirmDisabled ? "text-slate-500" : "text-slate-200"}`}>
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 shrink-0"
                checked={rap.confirmed}
                disabled={confirmDisabled}
                onChange={(e) => onConfirm(e.target.checked)}
              />
              <span>{t("apps.rap.confirmLabel")}</span>
            </label>
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="primary" disabled={blocker !== null || busy} onClick={onWrite}>
                {t("apps.rap.approveWrite")}
              </Button>
              {blocker && (
                <p role="note" className="min-w-0 flex-1 text-xs text-slate-400">
                  {reasonText(blocker)}
                </p>
              )}
            </div>
            <p className="text-xs text-slate-500">{t("apps.rap.gateNote")}</p>
          </>
        )}
      </section>
    </>
  );
}
