// Ajanlar ekranının orta alanı: solda dikey görünüm rayı, yanında bölmeler (Terminal),
// Pano, Ofis, Dosyalar veya Araçlar. Sekmeler ve ekle düğmeleri üstteki AgentsScreen'de;
// ekle istekleri `addRequest` ile geliyor. Bölmeler HEP takılı: öbür görünümlerde hidden.
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { LayoutGrid } from "lucide-react";
import { useT } from "../i18n";
import { useTerminalStore } from "../stores/terminalStoreContext";
import { layoutOf, minimizedOf, workspaceViewOf } from "../stores/terminalReducer";
import type { TerminalWorkspace } from "../stores/terminalTypes";
import { MAX_TERMINAL_PANES } from "../../app-electron/shared/terminalLayout";
import { leafIds, type DropZone, type LayoutPreset, type SplitDir } from "../../app-electron/shared/terminalTree";
import { TOOL_BUTTON } from "../ui/buttons";
import TerminalPaneView from "./TerminalPaneView";
import NewPaneDialog from "./NewPaneDialog";
import { ENGINE_LABEL, paneLabel } from "../agents/agentLabels";
import LayoutView from "./LayoutView";
import { zoneBox, type Box } from "./dropZone";
import { usePaneDrag } from "./usePaneDrag";
import { PANE_COLOR_VAR } from "./paneColors";
import { useAgentStatuses } from "../agents/agentStatusContext";
import { agentPanes } from "../agents/agentView";
import AgentsEmptyState from "../agents/AgentsEmptyState";
import AddAgentDialog from "../agents/AddAgentDialog";
import OfficeView from "../office/OfficeView";
import FilesView from "../agents/FilesView";
import ViewRail from "../agents/ViewRail";
import { useRailCounts } from "../agents/useRailCounts";
import ToolsView from "../agents/ToolsView";
import type { WorkspaceView } from "../../app-electron/shared/types";

type PaneSplit = { targetPaneId: string; dir: SplitDir };

/** Üst şeritteki "+ Ajan" / "+ Kabuk"; `seq` her tıkta artıyor. */
export type AddRequest = { kind: "agent" | "shell"; seq: number; lead?: boolean };

export default function TerminalMode({ addRequest = null }: { addRequest?: AddRequest | null } = {}) {
  const t = useT();
  const { state, commands, defaultKind, defaultCwd, agentCwd } = useTerminalStore();
  const { engines } = useAgentStatuses();
  // Açıkken hangi bölmenin bölüneceği (yoksa odaktakinin sağı).
  const [dialog, setDialog] = useState<{ split?: PaneSplit } | null>(null);
  const [agentDialog, setAgentDialog] = useState<{ split?: PaneSplit; lead?: boolean } | null>(null);
  // Alan başına son ölçülen bölme kutuları: düğme uzun kenardan bölsün diye (spec 2026-10-14 §3.2).
  const rects = useRef<Record<string, Record<string, Box>>>({});

  const splitFor = (w: TerminalWorkspace): PaneSplit | undefined => {
    const target = w.focusedPaneId;
    if (!target || !leafIds(layoutOf(w)).includes(target)) return undefined;
    const box = rects.current[w.id]?.[target];
    return { targetPaneId: target, dir: box && box.width > box.height ? "row" : "column" };
  };

  // Üst şeritten gelen ekle isteği: odaktaki bölmeyi uzun kenarından bölüyor (eski TeamStrip düğmeleri gibi).
  const handledAdd = useRef(0);
  useEffect(() => {
    if (!addRequest || addRequest.seq === handledAdd.current) return;
    handledAdd.current = addRequest.seq;
    const w = state.workspaces.find((x) => x.id === state.activeWorkspaceId);
    if (!w || state.phase !== "ready") return;
    // Menüden ekleme: her zaman dengeli ızgara (addToGrid). Explicit bölme yalnız
    // bölme düğmesinden (pane split button) gelir.
    if (addRequest.kind === "agent") setAgentDialog(addRequest.lead ? { lead: true } : {});
    else setDialog({});
  });

  if (state.phase === "closed") return null;

  const active = state.workspaces.find((w) => w.id === state.activeWorkspaceId) ?? null;
  // Görünüm alan başına; bölmeler yalnız "panes"te görünür, öbürlerinde gizli ama takılı.
  const view: WorkspaceView = active ? workspaceViewOf(active) : "office";

  return (
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col">
      {/* "Son düzen" seçimi sol paneldeki Akış başında (FlowSidebar). */}
      <div className="flex min-h-0 flex-1">
        <div className="relative min-h-0 min-w-0 flex-1">
          {/* Görünüm rayı: içeriğin üstünde yüzen, sol kenarda ortalı; kapalıyken tek yuvarlak düğme, üzerine gelince açılır. */}
          {state.phase === "ready" && active && <CountedViewRail workspace={active} />}
          {state.workspaces.map((w) => (
            <div
              key={w.id}
              data-workspace={w.id}
              // Sol kenarda yüzen görünüm rayı (ViewRail, ~48px) terminalin ilk sütunlarını örtmesin.
              className={`${w.id === state.activeWorkspaceId && view === "panes" ? "flex" : "hidden"} absolute inset-0 flex-col p-1.5 pl-12`}
            >
              <div className="relative min-h-0 flex-1">
                {w.panes.length > 0 && (
                  <WorkspaceLayout
                    workspace={w}
                    focusable={state.visible && w.id === state.activeWorkspaceId && view === "panes"}
                    canSplit={w.panes.length < MAX_TERMINAL_PANES}
                    onSplit={(paneId, dir) => setDialog({ split: { targetPaneId: paneId, dir } })}
                    onRects={(next) => {
                      rects.current[w.id] = next;
                    }}
                  />
                )}
                {/* Hazır yerleşim düğmesi: 2+ görünür bölme varken sağ üste yüzer. */}
                {leafIds(layoutOf(w)).length > 1 && (
                  <div className="absolute right-1 top-1 z-10">
                    <PresetLayoutMenu workspaceId={w.id} />
                  </div>
                )}
                {/* Hiç bölme yoksa ya da hepsi şeritteyse. Bölmelerin üstünde: tıklamayı onlar almasın. */}
                {leafIds(layoutOf(w)).length === 0 && (
                  <div className="absolute inset-0 z-10">
                    <AgentsEmptyState
                      allMinimized={w.panes.length > 0}
                      onAddAgent={() => setAgentDialog({})}
                      onAddShell={() => setDialog({})}
                    />
                  </div>
                )}
              </div>
              <MinimizedStrip workspace={w} />
            </div>
          ))}
          {state.phase === "ready" && active && view === "office" && (
            <div className="absolute inset-0">
              <OfficeView workspace={active} visible={state.visible} onAddAgent={() => setAgentDialog({})} />
            </div>
          )}
          {state.phase === "ready" && active && view === "tools" && (
            <div className="absolute inset-0">
              <ToolsView />
            </div>
          )}
          {state.phase === "ready" && active && view === "files" && (
            <div className="absolute inset-0">
              <FilesView key={active.id} workspace={active} visible={state.visible} />
            </div>
          )}
        </div>
      </div>

      <NewPaneDialog
        open={dialog !== null}
        defaultKind={defaultKind}
        defaultCwd={defaultCwd}
        onOpen={(kind, cwd) => {
          const split = dialog?.split;
          setDialog(null);
          commands.addPane(kind, cwd, split);
        }}
        onCancel={() => setDialog(null)}
      />

      <AddAgentDialog
        open={agentDialog !== null}
        initialLead={agentDialog?.lead === true}
        defaultCwd={agentCwd}
        defaultName={t("agents.defaultName", { n: (active ? agentPanes(active).length : 0) + 1 })}
        engines={engines}
        onAdd={(input) => {
          const split = agentDialog?.split;
          setAgentDialog(null);
          commands.addAgent(input, split);
        }}
        onCancel={() => setAgentDialog(null)}
        onInstall={(key) => {
          const name = key === "node" ? t("tools.nodeName") : t(ENGINE_LABEL[key]);
          commands.addSetupPane(key, t("tools.setupPaneTitle", { name }));
        }}
      />
    </div>
  );
}

/**
 * Bölmenin yeri. Bölmeler ağaçtan bağımsız, `paneId` anahtarıyla bir kez
 * çiziliyor; ağaç yalnız kutuyu veriyor (spec §6.2). Ağaçta olmayan
 * (küçültülmüş) ya da başka bölme büyütülmüşken gizli ama takılı.
 */
function paneStyle(paneId: string, visible: readonly string[], maximized: string | null, rects: Record<string, Box>): CSSProperties {
  if (maximized === paneId) return { position: "absolute", left: 0, top: 0, right: 0, bottom: 0 };
  const box = rects[paneId];
  if (maximized || !visible.includes(paneId) || !box) return { display: "none" };
  return { position: "absolute", left: box.left, top: box.top, width: box.width, height: box.height };
}

function WorkspaceLayout({
  workspace,
  focusable,
  canSplit,
  onSplit,
  onRects
}: {
  workspace: TerminalWorkspace;
  focusable: boolean;
  canSplit: boolean;
  onSplit: (paneId: string, dir: SplitDir) => void;
  onRects: (rects: Record<string, Box>) => void;
}) {
  const t = useT();
  const { commands } = useTerminalStore();
  const [rects, setRects] = useState<Record<string, Box>>({});
  const containerRef = useRef<HTMLDivElement | null>(null);
  const rectsRef = useRef(rects);
  rectsRef.current = rects;
  const workspaceRef = useRef(workspace);
  workspaceRef.current = workspace;
  const layout = layoutOf(workspace);
  const visible = leafIds(layout);
  const maximized = workspace.maximizedPaneId;

  const { drag, start } = usePaneDrag({
    containerRef,
    rectsRef,
    // Bırakma anındaki durum: sürüklerken kapanan/küçültülen bölmeye bırakılmıyor.
    canDrop: (paneId, targetId) => {
      const now = leafIds(layoutOf(workspaceRef.current));
      return now.includes(paneId) && now.includes(targetId);
    },
    onDrop: (paneId: string, targetId: string, zone: DropZone) => commands.movePane(paneId, targetId, zone)
  });
  const canDrag = !maximized && visible.length > 1;
  const ghost = drag?.active && drag.target && drag.zone && rects[drag.target] ? zoneBox(rects[drag.target], drag.zone) : null;

  return (
    <div ref={containerRef} className="absolute inset-0">
      <LayoutView
        layout={layout}
        dividers={!maximized}
        onRects={(next) => {
          setRects(next);
          onRects(next);
        }}
        onResize={(path, index, delta, min) => commands.resizeSplit(workspace.id, path, index, delta, min)}
        onEqualize={(path) => commands.equalizeSplit(workspace.id, path)}
        labels={{ row: t("terminal.resizeColumns"), column: t("terminal.resizeRows") }}
      />
      {workspace.panes.map((pane) => (
        <div key={pane.id} data-pane={pane.id} className="min-h-0 min-w-0" style={paneStyle(pane.id, visible, maximized, rects)}>
          <TerminalPaneView
            pane={pane}
            active={focusable && workspace.focusedPaneId === pane.id}
            canMaximize={visible.length > 1}
            maximized={maximized === pane.id}
            onDragStart={canDrag ? (e) => start(pane.id, e) : undefined}
            dragging={drag?.active === true && drag.paneId === pane.id}
            onSplit={(dir) => onSplit(pane.id, dir)}
            canSplit={canSplit}
          />
        </div>
      ))}
      {ghost && (
        <div
          data-drop-ghost={drag?.zone ?? ""}
          className="pointer-events-none absolute z-20 rounded-md border border-accent-400/70 bg-accent-400/15 transition-all duration-75"
          style={{ left: ghost.left, top: ghost.top, width: ghost.width, height: ghost.height }}
        />
      )}
    </div>
  );
}

/** Küçültülen bölmeler: ad + renk, çıktı geldiyse nokta; tık → geri gelir (spec §4). */
function MinimizedStrip({ workspace }: { workspace: TerminalWorkspace }) {
  const t = useT();
  const { commands } = useTerminalStore();
  const items = minimizedOf(workspace);
  if (items.length === 0) return null;
  return (
    <div role="toolbar" aria-label={t("terminal.minimizedStrip")} className="mt-1.5 flex h-7 shrink-0 items-center gap-1 overflow-x-auto">
      {items.map((m) => {
        const pane = workspace.panes.find((p) => p.id === m.paneId);
        if (!pane) return null;
        const color = PANE_COLOR_VAR[pane.color ?? "gray"];
        return (
          <button
            key={m.paneId}
            type="button"
            data-minimized={m.paneId}
            onClick={() => commands.restorePane(m.paneId)}
            title={t("terminal.restorePane")}
            className={`${TOOL_BUTTON} h-6 max-w-[14rem]`}
          >
            <span className="h-2 w-2 shrink-0 rounded-full border border-line" style={{ background: color ?? "transparent" }} />
            <span className="min-w-0 truncate font-mono text-2xs">{pane.title ?? paneLabel(pane, t)}</span>
            {m.unread && <span data-unread="" className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent-400" />}
          </button>
        );
      })}
    </div>
  );
}

/** Ray + sayaçları (hook yalnız ray çizilirken çalışsın diye ayrı bileşen). */
function CountedViewRail({ workspace }: { workspace: TerminalWorkspace }) {
  const counts = useRailCounts(workspace);
  return <ViewRail workspace={workspace} counts={counts} />;
}

const PRESETS: { key: LayoutPreset; labelKey: string }[] = [
  { key: "grid", labelKey: "terminal.presetGrid" },
  { key: "sideBySide", labelKey: "terminal.presetSideBySide" },
  { key: "topBottom", labelKey: "terminal.presetTopBottom" },
  { key: "focus", labelKey: "terminal.presetFocus" }
];

/** Hazır yerleşim seçici: ızgara simgesi düğme + açılır liste. */
function PresetLayoutMenu({ workspaceId }: { workspaceId: string }) {
  const t = useT();
  const { commands } = useTerminalStore();
  const [open, setOpen] = useState(false);
  return (
    <>
      {open && <div aria-hidden className="fixed inset-0 z-dropdown" onClick={() => setOpen(false)} />}
      <div className="relative">
        <button
          type="button"
          title={t("terminal.presetLayouts")}
          aria-label={t("terminal.presetLayouts")}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className={`${TOOL_BUTTON} h-6 w-6 p-0`}
        >
          <LayoutGrid size={14} />
        </button>
        {open && (
          <div
            role="menu"
            aria-label={t("terminal.presetLayouts")}
            className="absolute right-0 top-full z-dropdown mt-1 min-w-[9rem] rounded-md border border-line bg-card p-1 shadow-xl outline-none"
          >
            {PRESETS.map(({ key, labelKey }) => (
              <button
                key={key}
                role="menuitem"
                type="button"
                onClick={() => {
                  commands.applyPresetLayout(workspaceId, key);
                  setOpen(false);
                }}
                className="flex w-full cursor-pointer items-center rounded px-2 py-1.5 text-left text-xs text-slate-300 hover:bg-hover hover:text-slate-100"
              >
                {t(labelKey)}
              </button>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
