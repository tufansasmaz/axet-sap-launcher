// Görünüm rayındaki sayaç rozetleri. Yalnız verisi olan sekmeler:
//   Ofis — soru soran ajanlar.
// Terminal için anlamlı sayı yok; sıfır rozet çizilmiyor.
import type { WorkspaceView } from "../../app-electron/shared/types";

export type RailCounts = Partial<Record<WorkspaceView, number>>;

export function railCounts(input: { asking: number }): RailCounts {
  const counts: RailCounts = {};
  if (input.asking > 0) counts.office = input.asking;
  return counts;
}
