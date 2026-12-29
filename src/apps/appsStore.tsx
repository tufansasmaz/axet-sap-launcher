// Uygulamalar ekranının durumu. App düzeyinde, hiç unmount olmuyor: ekrandan
// çıkınca süren tur, form ve RAP incelemesi kaybolmuyor (sohbet ekranıyla aynı
// gerekçe). Diske yazılmıyor — tur uygulama kapanınca bitiyor; üretilen
// dosyalar zaten çalışma klasöründe.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { AxetChatSendResult } from "../../app-electron/shared/types";
import type { AppSapAccess, AppSkillAvailability } from "../../app-electron/shared/appsTypes";
import { allAppSkills, type AppPhase } from "./catalog";
import type { FormValues, Reason } from "./access";
import { RAP_INITIAL, pushableFiles, rapReducer, rapTurnSapAccess, rapWriteBlocker, type RapAction, type RapState } from "./rapFlow";
import { buildRapDraftPrompt, buildRapStepPrompt, buildRapWritePrompt, newNonce } from "./prompt";
import { applyRunActivity, listOutputFiles, newAppChatId, rapOutDir, type AppRun, type AppTurnKind } from "./runState";

export interface AppSession {
  appId: string;
  values: FormValues;
  /** Seçilen çalışma klasörü; null = önerilen (odaktaki sistem ya da çalışma klasörü). */
  workdir: string | null;
  run: AppRun | null;
  rap: RapState;
  /** RAP taslağının klasörü, sistemi ve girdileri (adım yeniden üretimi ve yazma bunlarla). */
  rapCwd: string | null;
  rapSystemLabel: string | null;
  rapSlug: string | null;
  rapValues: FormValues | null;
}

export interface TurnSpec {
  kind: AppTurnKind;
  stepId?: string | null;
  cwd: string;
  outDir: string;
  systemLabel: string | null;
  prompt: string;
  sapAccess: AppSapAccess;
}

export interface AppsStore {
  query: string;
  setQuery(q: string): void;
  phase: AppPhase | "all";
  setPhase(p: AppPhase | "all"): void;
  selectedAppId: string | null;
  openApp(id: string | null): void;
  sessions: Record<string, AppSession>;
  session(appId: string): AppSession;
  setValues(appId: string, values: FormValues): void;
  setWorkdir(appId: string, dir: string | null): void;
  avail: AppSkillAvailability | null;
  refreshAvail(): void;
  /** Son çalıştırılan uygulamaların kimlikleri (en yeni önce, en çok 5). localStorage'da kalıcı. */
  recentAppIds: readonly string[];
  runTurn(appId: string, spec: TurnSpec): Promise<{ result: AxetChatSendResult; files: string[] }>;
  stop(appId: string): void;
  answer(appId: string, index: number | number[], custom?: string): void;
  refreshFiles(appId: string): Promise<void>;
  rapDispatch(appId: string, action: RapAction): void;
  startRapDraft(appId: string, input: { cwd: string; systemLabel: string | null; slug: string; values: FormValues }): Promise<void>;
  regenerateRapStep(appId: string, stepId: string): Promise<void>;
  /** `gate`: writeBlocker'ın sonucu (rol/sistem/kademe/paket). Onay kutusu ve dosyalar burada yeniden denetleniyor. */
  startRapWrite(appId: string, gate: Reason | null): Promise<boolean>;
}

const AppsContext = createContext<AppsStore | null>(null);

function emptySession(appId: string): AppSession {
  return { appId, values: {}, workdir: null, run: null, rap: RAP_INITIAL, rapCwd: null, rapSystemLabel: null, rapSlug: null, rapValues: null };
}

const RECENT_KEY = "ntt-apps-recent";
const RECENT_MAX = 5;

function loadRecent(): string[] {
  try {
    const raw = localStorage.getItem(RECENT_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as string[]).filter((x) => typeof x === "string").slice(0, RECENT_MAX) : [];
  } catch {
    return [];
  }
}

function saveRecent(ids: readonly string[]): void {
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(ids));
  } catch {
    // localStorage yoksa sessizce geç.
  }
}

export function AppsProvider({ children }: { children: ReactNode }) {
  const [query, setQuery] = useState("");
  const [phase, setPhase] = useState<AppPhase | "all">("all");
  const [selectedAppId, setSelectedAppId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<Record<string, AppSession>>({});
  const [avail, setAvail] = useState<AppSkillAvailability | null>(null);
  const [recentAppIds, setRecentAppIds] = useState<readonly string[]>(() => loadRecent());
  // Senkron okuma için (yazma kapısı denetimi aynı tıklamada).
  const sessionsRef = useRef(sessions);
  sessionsRef.current = sessions;

  const update = useCallback((appId: string, fn: (s: AppSession) => AppSession) => {
    setSessions((prev) => {
      const next = fn(prev[appId] ?? emptySession(appId));
      sessionsRef.current = { ...prev, [appId]: next };
      return sessionsRef.current;
    });
  }, []);

  const updateRun = useCallback((requestId: string, fn: (r: AppRun) => AppRun) => {
    setSessions((prev) => {
      const entry = Object.values(prev).find((s) => s.run?.requestId === requestId);
      if (!entry || !entry.run) return prev;
      const next = { ...prev, [entry.appId]: { ...entry, run: fn(entry.run) } };
      sessionsRef.current = next;
      return next;
    });
  }, []);

  const refreshAvail = useCallback(() => {
    window.api
      .appSkillAvailability(allAppSkills())
      .then(setAvail)
      .catch(() => setAvail({ profile: null, skills: {} }));
  }, []);

  useEffect(() => {
    refreshAvail();
  }, [refreshAvail]);

  useEffect(() => {
    const offChunk = window.api.onAppChunk((requestId, text) => {
      if (text) updateRun(requestId, (r) => ({ ...r, text: r.text + text }));
    });
    const offActivity = window.api.onAppActivity((requestId, activity) => updateRun(requestId, (r) => applyRunActivity(r, activity)));
    return () => {
      offChunk();
      offActivity();
    };
  }, [updateRun]);

  const session = useCallback((appId: string) => sessions[appId] ?? emptySession(appId), [sessions]);

  const runTurn = useCallback(
    async (appId: string, spec: TurnSpec) => {
      // Son kullanılanlar listesini güncelle (en yeni önce, tekrarsız, en çok 5).
      setRecentAppIds((prev) => {
        const next = [appId, ...prev.filter((id) => id !== appId)].slice(0, RECENT_MAX);
        saveRecent(next);
        return next;
      });
      const requestId = crypto.randomUUID();
      const run: AppRun = {
        requestId,
        chatId: newAppChatId(),
        kind: spec.kind,
        stepId: spec.stepId ?? null,
        cwd: spec.cwd,
        outDir: spec.outDir,
        systemLabel: spec.systemLabel,
        status: "running",
        text: "",
        steps: [],
        phase: "starting",
        pendingAsk: null,
        error: null,
        files: [],
        startedAt: Date.now()
      };
      update(appId, (s) => ({ ...s, run }));
      let result: AxetChatSendResult;
      try {
        result = await window.api.runAppTurn(requestId, run.chatId, spec.cwd, spec.prompt, { sapAccess: spec.sapAccess });
      } catch (err) {
        result = { ok: false, text: "", error: err instanceof Error ? err.message : String(err) };
      }
      const files = await listOutputFiles(spec.outDir, (d) => window.api.listDir(d));
      updateRun(requestId, (r) => ({
        ...r,
        status: result.cancelled ? "cancelled" : result.ok ? "done" : "failed",
        text: result.text || r.text,
        error: result.ok || result.cancelled ? null : (result.error ?? null),
        files,
        phase: null,
        pendingAsk: null
      }));
      return { result, files };
    },
    [update, updateRun]
  );

  const stop = useCallback((appId: string) => {
    const run = sessionsRef.current[appId]?.run;
    if (run?.status === "running") void window.api.cancelChatMessage(run.requestId);
  }, []);

  const answer = useCallback(
    (appId: string, index: number | number[], custom?: string) => {
      const run = sessionsRef.current[appId]?.run;
      if (!run?.pendingAsk) return;
      update(appId, (s) => (s.run ? { ...s, run: { ...s.run, pendingAsk: null, phase: "thinking" } } : s));
      void window.api.answerChatQuestion(run.requestId, index, custom);
    },
    [update]
  );

  const refreshFiles = useCallback(
    async (appId: string) => {
      const s = sessionsRef.current[appId];
      const dir = s?.rap.outDir ?? s?.run?.outDir;
      if (!dir) return;
      const files = await listOutputFiles(dir, (d) => window.api.listDir(d));
      update(appId, (cur) => ({
        ...cur,
        run: cur.run ? { ...cur.run, files } : cur.run,
        rap: rapReducer(cur.rap, { type: "filesChanged", files })
      }));
    },
    [update]
  );

  const rapDispatch = useCallback(
    (appId: string, action: RapAction) => update(appId, (s) => ({ ...s, rap: rapReducer(s.rap, action) })),
    [update]
  );

  const startRapDraft = useCallback(
    async (appId: string, input: { cwd: string; systemLabel: string | null; slug: string; values: FormValues }) => {
      const outDir = rapOutDir(input.cwd, input.slug);
      const before = sessionsRef.current[appId]?.rap ?? RAP_INITIAL;
      const started = rapReducer(before, { type: "startDraft", outDir });
      if (started === before) return;
      update(appId, (s) => ({
        ...s,
        rap: started,
        rapCwd: input.cwd,
        rapSystemLabel: input.systemLabel,
        rapSlug: input.slug,
        rapValues: input.values
      }));
      const prompt = buildRapDraftPrompt({ values: input.values, outDir, slug: input.slug, nonce: newNonce() });
      const { result, files } = await runTurn(appId, {
        kind: "draft",
        cwd: input.cwd,
        outDir,
        systemLabel: input.systemLabel,
        prompt,
        sapAccess: rapTurnSapAccess("draft")
      });
      // Yarım kalan taslak da incelenebilir: dosya varsa incelemeye geçiliyor.
      rapDispatch(appId, files.length > 0 ? { type: "draftDone", files } : { type: "turnFailed", error: result.error ?? "" });
    },
    [rapDispatch, runTurn, update]
  );

  const regenerateRapStep = useCallback(
    async (appId: string, stepId: string) => {
      const s = sessionsRef.current[appId];
      if (!s || !s.rapCwd || !s.rapSlug || !s.rap.outDir) return;
      const next = rapReducer(s.rap, { type: "regenerate", stepId });
      if (next === s.rap) return;
      update(appId, (cur) => ({ ...cur, rap: next }));
      const prompt = buildRapStepPrompt({ values: s.rapValues ?? {}, outDir: s.rap.outDir, slug: s.rapSlug, nonce: newNonce(), stepId });
      const { result, files } = await runTurn(appId, {
        kind: "step",
        stepId,
        cwd: s.rapCwd,
        outDir: s.rap.outDir,
        systemLabel: s.rapSystemLabel,
        prompt,
        sapAccess: rapTurnSapAccess("step")
      });
      rapDispatch(appId, result.ok ? { type: "stepDone", files } : { type: "turnFailed", error: result.error ?? "" });
      if (!result.ok) rapDispatch(appId, { type: "filesChanged", files });
    },
    [rapDispatch, runTurn, update]
  );

  const startRapWrite = useCallback(
    async (appId: string, gate: Reason | null) => {
      const s = sessionsRef.current[appId];
      if (!s || !s.rapCwd || !s.rap.outDir) return false;
      // Onay kutusu, dosyalar ve kapı bu anda yeniden denetleniyor.
      if (rapWriteBlocker(s.rap, gate)) return false;
      const files = pushableFiles(s.rap);
      const next = rapReducer(s.rap, { type: "startWrite", blocker: gate });
      if (next.phase !== "writing") return false;
      update(appId, (cur) => ({ ...cur, rap: next }));
      const prompt = buildRapWritePrompt({
        files,
        packageName: String(s.rapValues?.paket ?? ""),
        outDir: s.rap.outDir,
        nonce: newNonce()
      });
      const { result } = await runTurn(appId, {
        kind: "write",
        cwd: s.rapCwd,
        outDir: s.rap.outDir,
        systemLabel: s.rapSystemLabel,
        prompt,
        sapAccess: rapTurnSapAccess("write")
      });
      rapDispatch(appId, result.ok ? { type: "writeDone" } : { type: "turnFailed", error: result.error ?? "" });
      return true;
    },
    [rapDispatch, runTurn, update]
  );

  const value = useMemo<AppsStore>(
    () => ({
      query,
      setQuery,
      phase,
      setPhase,
      selectedAppId,
      openApp: setSelectedAppId,
      sessions,
      session,
      setValues: (appId, values) => update(appId, (s) => ({ ...s, values })),
      setWorkdir: (appId, dir) => update(appId, (s) => ({ ...s, workdir: dir })),
      avail,
      refreshAvail,
      recentAppIds,
      runTurn,
      stop,
      answer,
      refreshFiles,
      rapDispatch,
      startRapDraft,
      regenerateRapStep,
      startRapWrite
    }),
    [query, phase, selectedAppId, sessions, session, update, avail, refreshAvail, recentAppIds, runTurn, stop, answer, refreshFiles, rapDispatch, startRapDraft, regenerateRapStep, startRapWrite]
  );

  return <AppsContext.Provider value={value}>{children}</AppsContext.Provider>;
}

export function useApps(): AppsStore {
  const ctx = useContext(AppsContext);
  if (!ctx) throw new Error("useApps: AppsProvider yok");
  return ctx;
}
