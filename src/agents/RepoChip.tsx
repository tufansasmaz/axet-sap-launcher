// Üst şeritte ekibin PROJE KLASÖRÜ. Ekip = alan; alanın kökü (`root`) yeni
// ajanların ve kabukların klasörü.
//   seçili değil → "Proje klasörü seç",
//   seçili      → klasör adı çipi; tık = küçük panel: tam yol ve eylemler
//                 (başka klasör, Gezgin'de aç, bağı kaldır).
import { useCallback, useEffect, useRef, useState } from "react";
import { FolderGit2 } from "lucide-react";
import { useT } from "../i18n";
import { useTerminalStore } from "../stores/terminalStoreContext";
import type { TerminalWorkspace } from "../stores/terminalTypes";
import { TOOL_BUTTON } from "../ui/buttons";

const basename = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;

const PANEL_W = 320;
const EDGE = 8;

export default function RepoChip({ workspace }: { workspace: TerminalWorkspace }) {
  const t = useT();
  const { commands, agentCwd } = useTerminalStore();
  const root = workspace.root ?? "";

  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState({ left: EDGE, top: EDGE });
  const chipRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  const close = useCallback((restoreFocus: boolean) => {
    setOpen(false);
    if (restoreFocus) chipRef.current?.focus();
  }, []);

  // Dış tık kapatır.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as Node | null;
      if (target && (panelRef.current?.contains(target) || chipRef.current?.contains(target))) return;
      close(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open, close]);

  // Açılınca odak panelin ilk düğmesine.
  useEffect(() => {
    if (!open) return;
    const first = panelRef.current?.querySelector<HTMLElement>("button, a[href]");
    (first ?? panelRef.current)?.focus();
  }, [open]);

  const pick = async () => {
    const folder = await window.api.pickFolder();
    // Elle seçilen kök SAP bağını düşürüyor (TeamTabs menüsüyle aynı kural).
    if (folder) commands.setWorkspaceRoot(workspace.id, folder, null);
  };

  const toggle = () => {
    if (open) return close(false);
    const rect = chipRef.current?.getBoundingClientRect();
    if (rect) setPos({ left: Math.max(EDGE, Math.min(rect.left, window.innerWidth - PANEL_W - EDGE)), top: rect.bottom + 4 });
    setOpen(true);
  };

  if (!root) {
    return (
      <button
        type="button"
        data-repo-chip="none"
        onClick={() => void pick()}
        title={agentCwd ? t("repo.bindHintFallback", { path: agentCwd }) : t("repo.bindHint")}
        className={`${TOOL_BUTTON} shrink-0`}
      >
        <FolderGit2 size={12} />
        {t("repo.bind")}
      </button>
    );
  }

  return (
    <>
      <span
        data-repo-chip="ok"
        className="flex h-7 min-w-0 max-w-[18rem] shrink items-center rounded-md border border-line text-xs text-slate-300"
      >
        <button
          ref={chipRef}
          type="button"
          onClick={toggle}
          title={root}
          aria-label={t("repo.chipLabel", { name: basename(root) })}
          aria-haspopup="dialog"
          aria-expanded={open}
          className="flex h-full min-w-0 cursor-pointer items-center gap-1 rounded-md px-2 hover:text-slate-100"
        >
          <FolderGit2 size={12} className="shrink-0 text-slate-400" />
          <span className="min-w-0 truncate font-mono text-2xs">{basename(root)}</span>
        </button>
      </span>
      {open && (
        <div
          ref={panelRef}
          role="dialog"
          aria-label={t("repo.title")}
          tabIndex={-1}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.preventDefault();
              e.stopPropagation();
              close(true);
            }
          }}
          className="fixed z-dropdown flex flex-col gap-2 rounded-md border border-line bg-card p-3 text-xs text-slate-300 shadow-xl outline-none"
          style={{ width: PANEL_W, left: pos.left, top: pos.top }}
        >
          <div className="text-2xs font-semibold uppercase tracking-wide text-slate-400">{t("repo.title")}</div>
          <div className="break-all font-mono text-2xs text-slate-100">{root}</div>
          <p className="text-2xs leading-relaxed text-slate-400">{t("repo.bindHint")}</p>
          <div className="flex flex-wrap gap-1.5 border-t border-line pt-2">
            <button
              type="button"
              onClick={() => {
                close(false);
                void pick();
              }}
              className={TOOL_BUTTON}
            >
              {t("repo.change")}
            </button>
            <button type="button" onClick={() => void window.api.changesOpenRoot(workspace.id)} className={TOOL_BUTTON}>
              {t("repo.open")}
            </button>
            <button
              type="button"
              onClick={() => {
                close(false);
                commands.setWorkspaceRoot(workspace.id, null, null);
              }}
              className={TOOL_BUTTON}
            >
              {t("repo.unbind")}
            </button>
          </div>
        </div>
      )}
    </>
  );
}
