// Tek bir uygulamanın ekranı: form → "Oluştur" → ilerleme → sonuç. SAP'ye
// yazan uygulamada (RAP) form taslağı başlatıyor; inceleme ve DEV'e yazma
// altta, en sonda (RapReview).
import { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, FilePlus, LayoutGrid, X } from "lucide-react";
import type { ActiveSapContext } from "../../app-electron/shared/types";
import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/tr";
import FileViewer from "../components/FileViewer";
import { useChatStore } from "../stores/chatStore";
import { deriveTitle, type ChatSession } from "../stores/chatTypes";
import { Button } from "../ui/Button";
import { Field, Input, Textarea } from "../ui/Field";
import { Select } from "../ui/Select";
import AppBadges from "./AppBadges";
import { AppInfoBox } from "./AppInfoBox";
import AppRunPanel from "./AppRunPanel";
import RapReview from "./RapReview";
import { APP_ICONS } from "./icons";
import {
  appUnavailableReason,
  isUnderRoots,
  rapSlug,
  runBlocker,
  runSapAccess,
  writeBlocker
} from "./access";
import { RAP_STEPS, type AppDef, type AppField } from "./catalog";
import { useApps } from "./appsStore";
import { buildAppPrompt, newNonce } from "./prompt";
import { useReasonText } from "./reasonText";
import { singleOutDir } from "./runState";
import AppTemplatePanel from "./AppTemplatePanel";

function baseName(p: string): string {
  return p.split(/[\\/]/).pop() ?? p;
}

export interface WorkdirOption {
  value: string;
  label: string;
  description?: string;
  system: ActiveSapContext | null;
}

/** Çalışma klasörü seçenekleri: bağlı sistemlerin klasörleri + (SAP zorunlu değilse) varsayılan çalışma klasörü. */
export function workdirOptions(
  app: AppDef,
  systems: readonly ActiveSapContext[],
  workspaceDir: string,
  workspaceLabel: string
): WorkdirOption[] {
  const out: WorkdirOption[] = systems.map((s) => ({
    value: s.projectDir,
    label: `${s.systemId} · ${s.client}`,
    description: s.tier ?? undefined,
    system: s
  }));
  if (app.system !== "required" && workspaceDir) out.push({ value: workspaceDir, label: workspaceLabel, description: workspaceDir, system: null });
  return out;
}

function FieldInput({
  field,
  value,
  disabled,
  onChange,
  onPick,
  pickError
}: {
  field: AppField;
  value: string | string[] | undefined;
  disabled: boolean;
  onChange: (v: string | string[]) => void;
  onPick: () => void;
  pickError: string | null;
}) {
  const t = useT();
  const hint = field.hint ? t(field.hint) : undefined;
  const label = (
    <>
      {t(field.label)}
      {field.required && <span aria-hidden className="text-slate-500"> *</span>}
    </>
  );
  if (field.kind === "files") {
    const list = Array.isArray(value) ? value : [];
    return (
      <Field label={label} hint={hint} error={pickError ?? undefined}>
        <div className="flex flex-col gap-1.5">
          {list.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {list.map((p) => (
                <li key={p} className="inline-flex h-7 max-w-full items-center gap-1.5 rounded-md border border-line bg-control px-2 text-xs text-slate-300" title={p}>
                  <span className="min-w-0 truncate font-mono">{baseName(p)}</span>
                  <button
                    type="button"
                    disabled={disabled}
                    aria-label={`${t("apps.form.removeFile")}: ${baseName(p)}`}
                    onClick={() => onChange(list.filter((x) => x !== p))}
                    className="text-slate-500 hover:text-slate-200"
                  >
                    <X size={12} aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div>
            <Button size="sm" disabled={disabled} onClick={onPick}>
              <FilePlus size={13} aria-hidden /> {t("apps.form.pickFiles")}
            </Button>
          </div>
        </div>
      </Field>
    );
  }
  const text = typeof value === "string" ? value : "";
  if (field.kind === "multiline") {
    return (
      <Field label={label} hint={hint}>
        <Textarea rows={4} value={text} disabled={disabled} onChange={(e) => onChange(e.target.value)} />
      </Field>
    );
  }
  return (
    <Field label={label} hint={hint}>
      <Input
        value={text}
        disabled={disabled}
        spellCheck={field.kind === "text"}
        className={field.kind === "package" || field.kind === "object" ? "font-mono" : undefined}
        onChange={(e) => onChange(field.kind === "package" ? e.target.value.toUpperCase() : e.target.value)}
      />
    </Field>
  );
}

export default function AppRunView({
  app,
  systems,
  focusedSap,
  workspaceDir,
  onBack,
  onOpenChat
}: {
  app: AppDef;
  systems: readonly ActiveSapContext[];
  focusedSap: ActiveSapContext | null;
  workspaceDir: string;
  onBack: () => void;
  onOpenChat: () => void;
}) {
  const t = useT();
  const reasonText = useReasonText();
  const store = useApps();
  const chat = useChatStore();
  const s = store.session(app.id);
  const [openFile, setOpenFile] = useState<string | null>(null);
  const [pickError, setPickError] = useState<Record<string, string | null>>({});
  const [roots, setRoots] = useState<string[]>([]);

  useEffect(() => {
    let alive = true;
    window.api
      .getAllowedRoots()
      .then((r) => alive && setRoots(r))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  // Proje kartındaki varsayılan paketi form alanına önceden doldur.
  // Yalnız alan BOŞ ve kart dolu olduğunda; kullanıcı değiştirmişse
  // dokunma. `paket` alanı yalnız RAP uygulamalarında var; diğerlerinde
  // `s.values.paket` zaten undefined/boş olur, işlem zararsız.
  useEffect(() => {
    const paketValue = typeof s.values.paket === "string" ? s.values.paket : "";
    if (paketValue.trim()) return; // zaten dolu — dokunma

    const activeSession = chat.sessions.find((cs) => cs.id === chat.activeId);
    if (!activeSession?.projectId) return;
    const proj = chat.projects.find((p) => p.id === activeSession.projectId);
    const cardPackage = proj?.card?.packageName.trim() ?? "";
    if (!cardPackage) return;

    store.setValues(app.id, { ...s.values, paket: cardPackage.toUpperCase() });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app.id, chat.activeId]); // yalnız uygulama veya etkin sohbet değişince

  const options = useMemo(
    () => workdirOptions(app, systems, workspaceDir, t("apps.form.workspace")),
    [app, systems, workspaceDir, t]
  );
  const suggested =
    (focusedSap && options.some((o) => o.value === focusedSap.projectDir) ? focusedSap.projectDir : null) ?? options[0]?.value ?? null;
  const cwd = s.workdir && options.some((o) => o.value === s.workdir) ? s.workdir : suggested;
  const selected = options.find((o) => o.value === cwd) ?? null;
  const system = selected?.system ?? null;

  const unavailable = appUnavailableReason(app, store.avail);
  const running = s.run?.status === "running";
  const rapBusy = s.rap.phase === "drafting" || s.rap.phase === "regenerating" || s.rap.phase === "writing";
  const formLocked = unavailable !== null || running || rapBusy;
  const blocker = runBlocker(app, s.values, system) ?? (cwd ? null : { key: "apps.reason.needWorkdir" as TranslationKey });

  const setValue = (id: string, v: string | string[]) => store.setValues(app.id, { ...s.values, [id]: v });

  const pick = async (field: AppField) => {
    const paths: string[] = await window.api.pickFiles();
    if (!paths.length) return;
    const ok = paths.filter((p) => isUnderRoots(p, roots));
    const rejected = paths.length - ok.length;
    setPickError((prev) => ({ ...prev, [field.id]: rejected ? t("apps.form.outsideRoots", { count: rejected }) : null }));
    const current = Array.isArray(s.values[field.id]) ? (s.values[field.id] as string[]) : [];
    setValue(field.id, [...new Set([...current, ...ok])]);
  };

  const create = () => {
    if (!cwd || blocker || formLocked) return;
    setOpenFile(null);
    if (app.flow === "rap") {
      const slug = rapSlug(String(s.values.ad ?? ""));
      if (!slug) return;
      void store.startRapDraft(app.id, { cwd, systemLabel: system?.systemId ?? null, slug, values: s.values });
      return;
    }
    const sapAccess = runSapAccess(app, system);
    const outDir = singleOutDir(cwd, app, new Date());
    const prompt = buildAppPrompt({ app, values: s.values, outDir, sapAccess, nonce: newNonce() });
    void store.runTurn(app.id, { kind: "single", cwd, outDir, systemLabel: system?.systemId ?? null, prompt, sapAccess });
  };

  // "Sohbette devam et": aynı axet-code oturumu sohbet ekranında açılıyor
  // (oturum bağlaması `chatId` → session; klasör aynı olduğu için --resume).
  const continueInChat = () => {
    const run = s.run;
    if (!run) return;
    const now = Date.now();
    const session: ChatSession = {
      id: run.chatId,
      title: deriveTitle(t(app.name)),
      messages: [
        { id: crypto.randomUUID(), role: "user", content: t("apps.chat.seedUser", { app: t(app.name) }), createdAt: run.startedAt },
        { id: crypto.randomUUID(), role: "assistant", content: run.text || t("apps.run.noSummary"), createdAt: now, ...(run.steps.length ? { steps: run.steps } : {}) }
      ],
      model: null,
      draft: "",
      attachments: [],
      pending: false,
      requestId: null,
      activity: null,
      activitySteps: [],
      stalledMinutes: 0,
      pendingAsk: null,
      todos: [],
      contextTokens: 0,
      contextLimit: 0,
      editUndo: null,
      queued: null,
      unseen: false,
      createdAt: run.startedAt,
      updatedAt: now,
      cwd: run.cwd,
      sapLabel: run.systemLabel,
      projectId: null,
      keepInGeneral: run.systemLabel === null
    };
    chat.setSessions((prev) => (prev.some((x) => x.id === session.id) ? prev : [...prev, session]));
    chat.setActiveId(session.id);
    onOpenChat();
  };

  // RAP: yazma kapısı taslağın klasörünün sistemiyle hesaplanıyor (formda sonradan seçilen sistemle değil).
  const rapSystem = systems.find((x) => x.projectDir === s.rapCwd) ?? null;
  const rapPackage = String(s.rapValues?.paket ?? "");
  const gate = writeBlocker({ profile: store.avail?.profile ?? null, system: rapSystem, packageName: rapPackage });
  const showReview = app.flow === "rap" && s.rap.phase !== "form" && s.rap.phase !== "drafting";
  const runningLabel =
    s.rap.phase === "drafting"
      ? t("apps.rap.phase.drafting")
      : s.rap.phase === "regenerating"
        ? t("apps.rap.phase.regenerating", { step: t(RAP_STEPS.find((x) => x.id === s.rap.regeneratingStep)?.label ?? "apps.rap.step.plan") })
        : s.rap.phase === "writing"
          ? t("apps.rap.phase.writing")
          : undefined;

  // Uygulama ikonu (APP_ICONS haritasından, bilinmiyorsa LayoutGrid).
  const AppIcon = APP_ICONS[app.id] ?? LayoutGrid;

  // RAP aşama çubuğu için adım endeksi (form → 0, review → 1, write → 2).
  const rapStep = (() => {
    switch (s.rap.phase) {
      case "form":
      case "drafting":
        return 0;
      case "review":
      case "regenerating":
        return 1;
      case "writing":
      case "written":
        return 2;
      default:
        return 0;
    }
  })();

  return (
    <div className="flex min-h-0 flex-1 overflow-hidden">
      <div className="min-w-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-6xl gap-6 px-6 py-5">
        <div className="mx-auto flex min-w-0 max-w-3xl flex-1 flex-col gap-4">
          {/* Dar ekranda bilgi kutusu formun üstünde */}
          {!s.run && (
            <div className="xl:hidden">
              <AppInfoBox app={app} />
            </div>
          )}
          {/* Başlık: geri + ikon + ad + rozetler — tek satır */}
          <header className="flex items-center gap-3">
            <button
              type="button"
              onClick={onBack}
              aria-label={t("apps.back")}
              title={t("apps.back")}
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 transition-colors hover:bg-hover/60 hover:text-slate-200"
            >
              <ChevronLeft size={16} aria-hidden />
            </button>
            <span
              aria-hidden
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-control"
              style={{ color: "var(--navy-icon, var(--accent-500))" }}
            >
              <AppIcon size={17} />
            </span>
            <div className="min-w-0 flex-1">
              <h1 className="truncate text-sm font-semibold leading-tight text-slate-100">{t(app.name)}</h1>
              <p className="line-clamp-1 text-xs leading-tight text-slate-500">{t(app.description)}</p>
            </div>
            <div className="shrink-0">
              <AppBadges app={app} />
            </div>
          </header>

          {/* RAP aşama çubuğu: Taslak → İnceleme → Yaz */}
          {app.flow === "rap" && (
            <nav aria-label="RAP" className="flex items-center gap-0">
              {([
                t("apps.rap.stepBar.draft"),
                t("apps.rap.stepBar.review"),
                t("apps.rap.stepBar.write")
              ] as const).map((label, i) => {
                const done = i < rapStep;
                const active = i === rapStep;
                return (
                  <div key={i} className="flex items-center">
                    <span
                      aria-current={active ? "step" : undefined}
                      className={`flex items-center gap-1.5 text-xs font-medium ${
                        active
                          ? "text-slate-100"
                          : done
                            ? "text-slate-400"
                            : "text-slate-600"
                      }`}
                    >
                      <span
                        className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-2xs font-bold ring-1 ${
                          active
                            ? "bg-[var(--accent-500)] ring-[var(--accent-500)] text-white"
                            : done
                              ? "bg-control ring-line text-slate-300"
                              : "ring-line-subtle text-slate-600"
                        }`}
                      >
                        {i + 1}
                      </span>
                      {label}
                    </span>
                    {i < 2 && (
                      <ChevronRight size={12} aria-hidden className="mx-2 shrink-0 text-slate-600" />
                    )}
                  </div>
                );
              })}
            </nav>
          )}

          {unavailable && (
            <p role="note" className="rounded-lg border border-line bg-control/60 px-3 py-2 text-sm text-slate-300">
              {reasonText(unavailable)}
            </p>
          )}

          {/* Şablon paneli: form kilitlendiyse doldurma pasif */}
          <AppTemplatePanel
            appId={app.id}
            currentValues={s.values}
            onFill={(v) => store.setValues(app.id, v)}
            disabled={formLocked}
          />

          <section aria-label={t("apps.form.title")} className="flex flex-col gap-3 rounded-xl border border-line bg-card p-4">
            {/* Klasör seçeneği yoksa blok gizli: nedeni alttaki bloker notu söylüyor (tekrar etmesin) */}
            {options.length > 0 && (
              <div className="flex flex-col gap-1.5">
                <span className="text-xs font-medium text-slate-300">{t("apps.form.workdir")}</span>
                <Select
                  label={t("apps.form.workdir")}
                  value={cwd ?? ""}
                  options={options.map((o) => ({ value: o.value, label: o.label, description: o.description }))}
                  onChange={(v) => store.setWorkdir(app.id, v)}
                />
              </div>
            )}
            {app.fields.map((field) => (
              <FieldInput
                key={field.id}
                field={field}
                value={s.values[field.id]}
                disabled={formLocked}
                onChange={(v) => setValue(field.id, v)}
                onPick={() => void pick(field)}
                pickError={pickError[field.id] ?? null}
              />
            ))}
            {app.flow === "rap" && <p className="text-xs text-slate-500">{t("apps.rap.draftNote")}</p>}
            {/* İşlemler: bloker metni solda, birincil düğme sağda */}
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <div className="min-w-0 flex-1">
                {!unavailable && blocker && !running && (
                  <p role="note" className="text-xs text-slate-400">
                    {reasonText(blocker)}
                  </p>
                )}
                {app.flow === "rap" && s.rap.error && (
                  <p role="alert" className="text-xs text-[var(--status-danger-text)]">
                    {s.rap.error}
                  </p>
                )}
              </div>
              <Button variant="primary" disabled={formLocked || blocker !== null} onClick={create}>
                {app.flow === "rap"
                  ? s.rap.phase === "form"
                    ? t("apps.rap.createDraft")
                    : t("apps.rap.redraft")
                  : s.run && !running
                    ? t("apps.form.regenerate")
                    : t("apps.form.create")}
              </Button>
            </div>
          </section>

          {s.run && (
            <AppRunPanel
              run={s.run}
              runningLabel={runningLabel}
              onStop={() => store.stop(app.id)}
              onAnswer={(index, custom) => store.answer(app.id, index, custom)}
              onOpenFile={setOpenFile}
              onContinueInChat={continueInChat}
              showFiles={app.flow !== "rap"}
              selectedFile={openFile}
            />
          )}

          {showReview && (
            <RapReview
              rap={s.rap}
              system={rapSystem}
              packageName={rapPackage}
              gate={gate}
              busy={rapBusy}
              selectedFile={openFile}
              onOpenFile={setOpenFile}
              onToggleFile={(path) => store.rapDispatch(app.id, { type: "toggleFile", path })}
              onRegenerate={(stepId) => {
                setOpenFile(null);
                void store.regenerateRapStep(app.id, stepId);
              }}
              onConfirm={(value) => store.rapDispatch(app.id, { type: "confirm", value })}
              onWrite={() => {
                setOpenFile(null);
                void store.startRapWrite(app.id, gate);
              }}
              onBackToReview={() => store.rapDispatch(app.id, { type: "reviewAgain" })}
            />
          )}
        </div>
        {/* Geniş ekranda bilgi kutusu: formun yanında, kaydırırken sabit (run başlamadan ve dosya açık değilken) */}
        {!s.run && !openFile && (
          <aside aria-label={t("apps.info.label.what")} className="sticky top-0 hidden w-[320px] shrink-0 self-start xl:block">
            <AppInfoBox app={app} />
          </aside>
        )}
        </div>
      </div>
      {openFile && (
        <aside aria-label={baseName(openFile)} className="flex w-[46%] min-w-[320px] flex-col border-l border-line bg-card">
          <div className="flex h-10 shrink-0 items-center gap-2 border-b border-line px-3">
            <span className="min-w-0 flex-1 truncate font-mono text-xs text-slate-300" title={openFile}>
              {baseName(openFile)}
            </span>
            <button
              type="button"
              aria-label={t("apps.run.closeViewer")}
              title={t("apps.run.closeViewer")}
              onClick={() => {
                setOpenFile(null);
                void store.refreshFiles(app.id);
              }}
              className="text-slate-500 hover:text-slate-200"
            >
              <X size={14} aria-hidden />
            </button>
          </div>
          <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            {/* Düzenlenebilir: kullanıcı taslağı elle düzeltebiliyor (RAP'te yazılan içerik budur). */}
            <FileViewer key={openFile} path={openFile} name={baseName(openFile)} editable={!rapBusy} />
          </div>
        </aside>
      )}
    </div>
  );
}
