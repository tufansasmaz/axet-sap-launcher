// Uygulama turunun arayüz durumu — saf yardımcılar (store bunları kullanıyor).
import type { AxetChatActivity, AxetChatActivityPhase } from "../../app-electron/shared/types";
import { mergeToolStep } from "../lib/toolSteps";
import { APP_OUTPUT_DIR, type AppDef } from "./catalog";

export type AppTurnKind = "single" | "draft" | "step" | "write";
export type AppRunStatus = "running" | "done" | "failed" | "cancelled";

export interface AppRun {
  requestId: string;
  /** axet-code oturumunun bağlandığı kimlik (`app-…`); "Sohbette devam et" bununla açıyor. */
  chatId: string;
  kind: AppTurnKind;
  stepId: string | null;
  cwd: string;
  outDir: string;
  /** Çalışma klasörü bir sistemin klasörüyse onun etiketi (SID). */
  systemLabel: string | null;
  status: AppRunStatus;
  text: string;
  steps: AxetChatActivity[];
  phase: AxetChatActivityPhase | null;
  pendingAsk: AxetChatActivity | null;
  error: string | null;
  files: string[];
  startedAt: number;
}

/** Sohbetteki applyActivity'nin uygulama turu karşılığı. */
export function applyRunActivity(run: AppRun, activity: AxetChatActivity): AppRun {
  if (activity.phase === "toolResult") {
    const index = run.steps.findIndex((s) => s.callId === activity.callId);
    if (index < 0) return run;
    const steps = run.steps.slice();
    steps[index] = { ...steps[index], result: activity.result, extraLines: activity.extraLines, output: activity.output, failed: activity.failed };
    return { ...run, steps };
  }
  if (activity.phase === "askUser") return { ...run, phase: "askUser", pendingAsk: activity };
  if (activity.phase === "tool") {
    const merged = mergeToolStep(run.steps, activity);
    return { ...run, phase: "tool", pendingAsk: null, steps: merged ?? [...run.steps, activity] };
  }
  return { ...run, phase: activity.phase, pendingAsk: null };
}

function pad(n: number): string {
  return String(n).padStart(2, "0");
}

export function stamp(now: Date): string {
  return `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
}

function join(...parts: string[]): string {
  return parts
    .map((p, i) => (i === 0 ? p.replace(/[\\/]+$/, "") : p.replace(/^[\\/]+|[\\/]+$/g, "")))
    .filter(Boolean)
    .join("\\");
}

/** Tek turlu uygulamanın çıktı klasörü: her çalıştırma ayrı klasör. */
export function singleOutDir(cwd: string, app: AppDef, now: Date): string {
  return join(cwd, APP_OUTPUT_DIR, app.id, stamp(now));
}

/** RAP taslağının klasörü: iş nesnesi adıyla sabit (adım yeniden üretimi aynı klasörde). */
export function rapOutDir(cwd: string, slug: string): string {
  return join(cwd, APP_OUTPUT_DIR, "rap", slug);
}

export function newAppChatId(): string {
  return `app-${crypto.randomUUID()}`;
}

/** Çıktı klasöründeki dosyalar (en çok 3 düzey, en çok 200 dosya). */
export async function listOutputFiles(
  dir: string,
  listDir: (d: string) => Promise<{ ok: boolean; entries?: { path: string; isDir: boolean }[] }>,
  depth = 3
): Promise<string[]> {
  const out: string[] = [];
  const walk = async (d: string, left: number) => {
    if (out.length >= 200) return;
    let res: { ok: boolean; entries?: { path: string; isDir: boolean }[] };
    try {
      res = await listDir(d);
    } catch {
      return;
    }
    if (!res.ok || !res.entries) return;
    for (const e of res.entries) {
      if (out.length >= 200) return;
      if (e.isDir) {
        if (left > 1) await walk(e.path, left - 1);
      } else out.push(e.path);
    }
  };
  await walk(dir, depth);
  return out.sort();
}
