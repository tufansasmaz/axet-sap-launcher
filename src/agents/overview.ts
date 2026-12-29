// Pano (genel bakış) görünümünün SAF özeti (Tur 3). Yeni arka uç verisi yok:
// alan (bölmeler + kök), ajan durumları, Akış olayları ve motor bilgisi —
// hepsi zaten renderer'da olan kaynaklar.
import type { AgentEngineInfo, AgentStatus } from "../../app-electron/shared/agentTypes";
import type { TerminalWorkspace } from "../stores/terminalTypes";
import { agentPanes, decisionsOf } from "./agentView";
import type { FlowEvent } from "./flowEvents";

export interface Overview {
  agents: { total: number; running: number; asking: number; idle: number; error: number };
  questions: number;
  events: FlowEvent[];
  engines: { installed: number; total: number; known: boolean };
}

const RECENT_EVENTS = 6;

export function overviewOf(input: {
  workspace: TerminalWorkspace;
  statuses: Record<string, AgentStatus>;
  events: readonly FlowEvent[];
  engines: AgentEngineInfo[] | null;
}): Overview {
  const { workspace, statuses, events, engines } = input;
  const agents = { total: 0, running: 0, asking: 0, idle: 0, error: 0 };
  for (const pane of agentPanes(workspace)) {
    agents.total += 1;
    const run = pane.run.state;
    if (run === "failed" || run === "missingDir" || statuses[pane.id]?.state === "error") agents.error += 1;
    else if (run !== "running") agents.idle += 1;
    else if (statuses[pane.id]?.state === "running") agents.running += 1;
    else if (statuses[pane.id]?.state === "asking") agents.asking += 1;
    else agents.idle += 1;
  }
  const real = (engines ?? []).filter((e) => e.id !== "ozel");
  return {
    agents,
    questions: decisionsOf([workspace], statuses).length,
    events: events.filter((e) => e.workspaceId === workspace.id).slice(-RECENT_EVENTS).reverse(),
    engines: { installed: real.filter((e) => e.installed).length, total: real.length, known: engines !== null }
  };
}
