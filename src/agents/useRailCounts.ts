// Rayın sayaçlarını toplar: soru soran ajanlar (durum bağlamından).
import { useAgentStatuses } from "./agentStatusContext";
import { askingCount } from "./agentView";
import { railCounts, type RailCounts } from "./railCounts";
import type { TerminalWorkspace } from "../stores/terminalTypes";

export function useRailCounts(workspace: TerminalWorkspace): RailCounts {
  const { statuses } = useAgentStatuses();
  return railCounts({ asking: askingCount(workspace, statuses) });
}
