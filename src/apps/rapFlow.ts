// RAP Companion'ın iki aşamalı durum makinesi — saf (tests/appsRapFlow.test.ts).
//
//   form ──startDraft──▶ drafting ──draftDone──▶ review ◀──stepDone── regenerating
//                                                   │  ▲                    ▲
//                                                   │  └──────regenerate────┘
//                                                   └─startWrite (onay + kapı)─▶ writing ──writeDone──▶ written
//
// Kurallar (kullanıcı: "SAP yazma kısımları en son olmalı"):
//   - taslak ve adım yeniden üretimi HER ZAMAN `sapAccess: "none"` ile;
//   - yazma turu yalnız inceleme ekranından, açık onay kutusu işaretliyken ve
//     yazma kapısı (rol teknik danışman, sistem DEV, geçerli paket) açıkken;
//   - yazılacak dosyalar yalnız taslak klasöründeki adım dosyaları (plan
//     hariç), kullanıcının dışarıda bıraktıkları çıkarılarak, adım sırasıyla.
// Onay penceresi + transport onayı yazma turunda ana süreçte yine çıkıyor;
// buradaki onay onun yerine geçmiyor, ondan ÖNCEKİ kapı.

import type { AppSapAccess } from "../../app-electron/shared/appsTypes";
import { RAP_STEPS } from "./catalog";
import type { Reason } from "./access";

export type RapPhase = "form" | "drafting" | "review" | "regenerating" | "writing" | "written";

export interface RapState {
  phase: RapPhase;
  outDir: string | null;
  /** Taslak klasöründe bulunan dosyalar (tam yol). */
  files: string[];
  /** Kullanıcının yazmadan çıkardığı dosyalar. */
  excluded: string[];
  /** "İnceledim, DEV'e yazılsın" kutusu. */
  confirmed: boolean;
  regeneratingStep: string | null;
  error: string | null;
}

export type RapTurnKind = "draft" | "step" | "write";

export type RapAction =
  | { type: "startDraft"; outDir: string }
  | { type: "draftDone"; files: string[] }
  | { type: "regenerate"; stepId: string }
  | { type: "stepDone"; files: string[] }
  | { type: "filesChanged"; files: string[] }
  | { type: "toggleFile"; path: string }
  | { type: "confirm"; value: boolean }
  | { type: "startWrite"; blocker: Reason | null }
  | { type: "writeDone" }
  | { type: "reviewAgain" }
  | { type: "turnFailed"; error: string }
  | { type: "reset" };

export const RAP_INITIAL: RapState = {
  phase: "form",
  outDir: null,
  files: [],
  excluded: [],
  confirmed: false,
  regeneratingStep: null,
  error: null
};

/** Turun SAP erişimi: yalnız yazma turu sohbetle aynı ortamı alıyor. */
export function rapTurnSapAccess(kind: RapTurnKind): AppSapAccess {
  return kind === "write" ? "default" : "none";
}

function baseName(p: string): string {
  return p.split(/[\\/]/).pop() ?? p;
}

function dirOf(p: string): string {
  const i = Math.max(p.lastIndexOf("\\"), p.lastIndexOf("/"));
  return i < 0 ? "" : p.slice(0, i);
}

function sameDir(a: string, b: string): boolean {
  const n = (s: string) => s.replace(/[\\/]+/g, "\\").replace(/\\+$/, "").toLowerCase();
  return n(a) === n(b);
}

const STEP_FILE = /^\d{2}-[A-Za-z0-9_.-]+$/;

/** Dosyanın adımı (önekinden). Tanınmayan dosya null. */
export function stepOf(filePath: string): string | null {
  const name = baseName(filePath);
  if (!STEP_FILE.test(name)) return null;
  return RAP_STEPS.find((s) => name.startsWith(s.prefix))?.id ?? null;
}

/** Adım → o adımın dosyaları (taslak klasöründe, adım sırasıyla). */
export function filesByStep(state: RapState): { stepId: string; files: string[] }[] {
  return RAP_STEPS.map((s) => ({
    stepId: s.id,
    files: state.files.filter((f) => stepOf(f) === s.id && (!state.outDir || sameDir(dirOf(f), state.outDir))).sort()
  }));
}

/** Yazılacak dosyalar: plan hariç, dışarıda bırakılanlar çıkarılmış, adım sırasıyla. */
export function pushableFiles(state: RapState): string[] {
  return filesByStep(state)
    .filter((g) => g.stepId !== "plan")
    .flatMap((g) => g.files)
    .filter((f) => !state.excluded.includes(f));
}

/** Yazma düğmesi neden pasif? null = turu başlatabilir. */
export function rapWriteBlocker(state: RapState, gate: Reason | null): Reason | null {
  if (state.phase !== "review") return { key: "apps.rap.reason.notReview" };
  if (gate) return gate;
  if (pushableFiles(state).length === 0) return { key: "apps.rap.reason.noFiles" };
  if (!state.confirmed) return { key: "apps.rap.reason.confirm" };
  return null;
}

export function rapReducer(state: RapState, action: RapAction): RapState {
  switch (action.type) {
    case "startDraft":
      if (state.phase === "drafting" || state.phase === "regenerating" || state.phase === "writing") return state;
      return { ...RAP_INITIAL, phase: "drafting", outDir: action.outDir };
    case "draftDone":
      if (state.phase !== "drafting") return state;
      return { ...state, phase: "review", files: action.files, excluded: [], confirmed: false, error: null };
    case "regenerate":
      if (state.phase !== "review" || !RAP_STEPS.some((s) => s.id === action.stepId)) return state;
      // Yeniden üretilen içerik incelenmemiş sayılır: onay düşüyor.
      return { ...state, phase: "regenerating", regeneratingStep: action.stepId, confirmed: false, error: null };
    case "stepDone":
      if (state.phase !== "regenerating") return state;
      return { ...state, phase: "review", files: action.files, regeneratingStep: null, confirmed: false };
    case "filesChanged":
      if (state.phase !== "review") return state;
      return { ...state, files: action.files, excluded: state.excluded.filter((f) => action.files.includes(f)) };
    case "toggleFile": {
      if (state.phase !== "review" || !state.files.includes(action.path)) return state;
      const excluded = state.excluded.includes(action.path)
        ? state.excluded.filter((f) => f !== action.path)
        : [...state.excluded, action.path];
      // Seçim değişti: onaylanan küme artık o değil.
      return { ...state, excluded, confirmed: false };
    }
    case "confirm":
      if (state.phase !== "review") return state;
      return { ...state, confirmed: action.value };
    case "startWrite":
      if (rapWriteBlocker(state, action.blocker)) return state;
      return { ...state, phase: "writing", error: null };
    case "writeDone":
      if (state.phase !== "writing") return state;
      return { ...state, phase: "written", confirmed: false };
    case "reviewAgain":
      if (state.phase !== "written") return state;
      return { ...state, phase: "review", confirmed: false, error: null };
    case "turnFailed":
      if (state.phase === "drafting") return { ...state, phase: "form", error: action.error };
      if (state.phase === "regenerating" || state.phase === "writing") {
        return { ...state, phase: "review", regeneratingStep: null, confirmed: false, error: action.error };
      }
      return state;
    case "reset":
      if (state.phase === "drafting" || state.phase === "regenerating" || state.phase === "writing") return state;
      return RAP_INITIAL;
    default:
      return state;
  }
}
