// Piksel ofisin zamanlaması (spec 2026-10-18 ajanlar-yeniden §2b, §3).
// liderden ajana ışın, liderin kısa "konuşma" balonu.
import type { TerminalPane } from "../stores/terminalTypes";

export const BEAM_MS = 800;
export const TALK_MS = 1500;

/**
 * Pano olayı: bir bölmenin aktif alt görevi değişti ve yeni değer boş değil.
 * İlk görüntüde (prev null) ışın yok — açılışta bütün ofis yanıp sönmesin.
 */
export function newAssignments(prev: Readonly<Record<string, string | null>> | null, next: Readonly<Record<string, string | null>>): string[] {
  if (!prev) return [];
  return Object.keys(next).filter((id) => next[id] !== null && next[id] !== (prev[id] ?? null));
}

/** Lider iş dağıtırken konuşuyor: son ışından sonra TALK_MS boyunca. */
export function talking(beamStarts: readonly number[], now: number): boolean {
  return beamStarts.some((s) => now >= s && now - s < TALK_MS);
}

const LEADER = /(^|[^\p{L}])(lider|lideri|leader|lead)([^\p{L}]|$)/iu;

/** Rolü lider olan ilk ajan; yoksa null. */
export function leaderPane(panes: readonly TerminalPane[]): string | null {
  return panes.find((p) => LEADER.test(p.agent?.role ?? ""))?.id ?? null;
}
