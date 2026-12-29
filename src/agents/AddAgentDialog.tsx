import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { Bot, Code2, Crown, Eye, FlaskConical, FolderOpen, PenLine, Search } from "lucide-react";
import { Select, type SelectOption } from "../ui/Select";
import { initialEngine, readDefaultEngine } from "./defaultEngine";
import type { TranslationKey } from "../i18n/tr";
import { useT } from "../i18n";
import { ROLE_PRESETS } from "./rolePresets";
import { AGENT_ENGINES, ENGINE_INSTALL, isSafeArg, isSetupKey, type SetupKey } from "../../app-electron/shared/agentEngines";
import {
  AGENT_COMMAND_MAX,
  AGENT_ENGINE_IDS,
  AGENT_MODEL_MAX,
  AGENT_ROLE_MAX,
  type AgentEngineId,
  type AgentEngineInfo,
  type AgentSpec,
  type AxetAgentEntry
} from "../../app-electron/shared/agentTypes";
import { PANE_TITLE_MAX, TERMINAL_PANE_COLORS } from "../../app-electron/shared/terminalLayout";
import type { TerminalPaneColor } from "../../app-electron/shared/types";
import { middleEllipsis } from "../lib/paths";
import { Modal, ModalCancelButton } from "../ui/Modal";
import { PRIMARY_BUTTON, TOOL_BUTTON } from "../ui/buttons";

// M6: Çok adımlı sihirbaz — adımlar: motor → rol kartları → ad → detaylar.
// spec 2026-10-17 ajan-alani §4, §5, §14.2

// Rol seçicisindeki hazır rollerin kısa açıklaması ve simgesi.
const ROLE_HINT: Record<string, TranslationKey> = {
  "agents.roleLead": "agents.roleLeadHint",
  "agents.roleDeveloper": "agents.roleDeveloperHint",
  "agents.roleAnalyst": "agents.roleAnalystHint",
  "agents.roleTest": "agents.roleTestHint",
  "agents.roleReview": "agents.roleReviewHint"
};
const ROLE_ICON: Record<string, typeof Bot> = {
  "agents.roleLead": Crown,
  "agents.roleDeveloper": Code2,
  "agents.roleAnalyst": Search,
  "agents.roleTest": FlaskConical,
  "agents.roleReview": Eye
};
/** Seçicide "kendin yaz" satırı. */
const CUSTOM_ROLE = "__custom";

import { PANE_COLOR_LABEL, PANE_COLOR_VAR } from "../terminal/paneColors";
import type { NewAgentInput } from "../stores/terminalStoreContext";
import { ENGINE_LABEL } from "./agentLabels";

export { ROLE_PRESETS };

/** Kurulu motorlar önce; kendi aralarında tanım sırası. Bilgi yoksa hepsi kurulu sayılıyor. */
export function orderEngines(engines: AgentEngineInfo[] | null): AgentEngineId[] {
  const installed = (id: AgentEngineId) => engines?.find((e) => e.id === id)?.installed ?? true;
  return [...AGENT_ENGINE_IDS].sort((a, b) => Number(installed(b)) - Number(installed(a)));
}

const INPUT =
  "h-7 w-full min-w-0 rounded border border-line bg-transparent px-2 text-xs text-slate-200 outline-none focus:border-accent-500/60";
const INPUT_ERR =
  "h-7 w-full min-w-0 rounded border border-[var(--status-danger-border)] bg-transparent px-2 text-xs text-slate-200 outline-none focus:border-[var(--status-danger-border)]";

// Adım (step) türü.
type Step = 1 | 2 | 3 | 4;

// --- Motor kartı (adım 1) ---

function EngineCard({
  id,
  label,
  description,
  selected,
  missing,
  onSelect,
  onInstall
}: {
  id: AgentEngineId;
  label: string;
  description: string;
  selected: boolean;
  missing: boolean;
  onSelect: () => void;
  onInstall?: () => void;
}) {
  const t = useT();
  return (
    <div
      className={`flex flex-col gap-0.5 rounded-md border p-2 transition-colors ${
        selected ? "border-accent-500/50 bg-[var(--accent-glow)]" : "border-line hover:border-slate-500 cursor-pointer"
      }`}
      onClick={onSelect}
    >
      <div className="flex items-center justify-between gap-1">
        <button
          type="button"
          role="radio"
          aria-checked={selected}
          onClick={onSelect}
          className="min-w-0 flex-1 text-left text-xs font-semibold text-slate-100 focus-visible:outline-none"
        >
          {label}
          {missing && <span className="text-slate-500">{` · ${t("agents.notInstalledShort")}`}</span>}
        </button>
        {missing && onInstall && (
          <button
            type="button"
            aria-label={`${label} · ${t("agents.installEngine")}`}
            onClick={(e) => {
              e.stopPropagation();
              onInstall();
            }}
            className={`${TOOL_BUTTON} shrink-0 text-2xs`}
          >
            {t("agents.installEngine")}
          </button>
        )}
      </div>
      <p className="text-2xs text-slate-500">{description}</p>
    </div>
  );
}

// --- Rol kartı (adım 2) ---

function RoleCard({
  roleKey,
  name,
  description,
  selected,
  onSelect
}: {
  roleKey: string;
  name: string;
  description: string;
  selected: boolean;
  onSelect: () => void;
}) {
  const isLead = roleKey === "agents.roleLead";
  const isCustom = roleKey === CUSTOM_ROLE;
  const Icon = ROLE_ICON[roleKey] ?? (isCustom ? PenLine : Bot);
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      className={`flex min-w-0 flex-col gap-0.5 rounded-md border p-2 text-left transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent-500 ${
        selected
          ? "border-accent-500/50 bg-[var(--accent-glow)]"
          : isLead
            ? "border-[var(--status-warning-border)] bg-[var(--status-warning-bg)] hover:border-[var(--status-warning-text)]"
            : "border-line hover:border-slate-500"
      }`}
    >
      <span className="flex items-center gap-1 text-xs font-semibold text-slate-100">
        <Icon size={12} className={isLead ? "text-[var(--status-warning-text)]" : "text-slate-400"} />
        {name}
      </span>
      <span className="text-2xs text-slate-500">{description}</span>
    </button>
  );
}

export default function AddAgentDialog({
  open,
  defaultCwd,
  defaultName,
  engines,
  onAdd,
  onCancel,
  onInstall,
  initialLead = false
}: {
  open: boolean;
  /** Tur 7: Akış'taki "Lider ekle" önerisi — rol Lider seçili açılır. */
  initialLead?: boolean;
  defaultCwd: string;
  defaultName: string;
  engines: AgentEngineInfo[] | null;
  onAdd: (input: NewAgentInput) => void;
  onCancel: () => void;
  /** M6: Kurulu olmayan motorun kurulum başlatma isteği. */
  onInstall?: (key: SetupKey) => void;
}) {
  const t = useT();
  const order = useMemo(() => orderEngines(engines), [engines]);

  // Sihirbaz adımı.
  const [step, setStep] = useState<Step>(1);
  const [name, setName] = useState(defaultName);
  const [engine, setEngine] = useState<AgentEngineId>(() => initialEngine(order, readDefaultEngine()));
  const [rolePick, setRolePick] = useState<string>(CUSTOM_ROLE);
  const [axetRole, setAxetRole] = useState("");
  const [role, setRole] = useState("");
  const [model, setModel] = useState("");
  const [command, setCommand] = useState("");
  const [cwd, setCwd] = useState(defaultCwd);
  const [color, setColor] = useState<TerminalPaneColor>("gray");
  // Kalıcı bellek (spec 2026-10-18 ajan-bellegi §4): varsayılan kapalı.
  const [memory, setMemory] = useState(false);
  const memoryHintId = useId();
  const [axetAgents, setAxetAgents] = useState<AxetAgentEntry[]>([]);
  // Çift göndermeyi önlemek için ref.
  const submittedRef = useRef(false);
  const [submitted, setSubmitted] = useState(false);

  // Her açılışta varsayılana dön.
  useEffect(() => {
    if (!open) return;
    setStep(1);
    setName(defaultName);
    setEngine(initialEngine(order, readDefaultEngine()));
    setAxetRole(initialLead ? "agents.roleLead" : "");
    setRole(initialLead ? t("agents.roleLead") : "");
    setRolePick(initialLead ? "agents.roleLead" : CUSTOM_ROLE);
    setModel("");
    setCommand("");
    setCwd(defaultCwd);
    setColor("gray");
    setMemory(false);
    submittedRef.current = false;
    setSubmitted(false);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open || engine !== "axet-code") return;
    let alive = true;
    window.api.axetAgents(cwd).then(
      (list) => {
        if (alive) setAxetAgents(list);
      },
      () => {
        if (alive) setAxetAgents([]);
      }
    );
    return () => {
      alive = false;
    };
  }, [open, engine, cwd]);

  const def = AGENT_ENGINES[engine];
  const info = engines?.find((e) => e.id === engine);
  const modelError = def.modelFlag !== null && model.trim() !== "" && !isSafeArg(model.trim());

  // Model alanı yalnız adım 3'te model bayrağı bilinen motorlarda.
  const hasModel = def.modelFlag !== null;

  // Adım geçerlilik.
  const step3Valid = name.trim() !== "" && !modelError;
  const step4Valid =
    cwd !== "" &&
    (engine !== "ozel" || command.trim() !== "");

  const valid = step3Valid && step4Valid;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!valid || submittedRef.current) return;
    submittedRef.current = true;
    setSubmitted(true);
    const typedRole = role.trim().slice(0, AGENT_ROLE_MAX);
    const spec: AgentSpec =
      engine === "axet-code"
        ? (ROLE_PRESETS as string[]).includes(axetRole)
          ? { engine, role: t(axetRole as TranslationKey), roleKind: "preset" }
          : { engine, role: axetRole, roleKind: axetRole ? "axetAgent" : "custom" }
        : { engine, role: typedRole, roleKind: ROLE_PRESETS.some((k) => t(k) === typedRole) ? "preset" : "custom" };
    if (def.modelFlag && model.trim()) spec.model = model.trim().slice(0, AGENT_MODEL_MAX);
    if (engine === "ozel") spec.command = command.trim().slice(0, AGENT_COMMAND_MAX);
    onAdd({ spec, name: name.trim().slice(0, PANE_TITLE_MAX), color, cwd, ...(memory && cwd ? { memory: true } : {}) });
  };

  const pick = async () => {
    const folder = await window.api.pickFolder();
    if (folder) setCwd(folder);
  };

  const nextStep = () => setStep((s) => Math.min(s + 1, 4) as Step);
  const prevStep = () => setStep((s) => Math.max(s - 1, 1) as Step);

  // --- Adım 1: Motor ---
  const renderStep1 = () => (
    <div className="flex flex-col gap-3">
      <div
        role="radiogroup"
        aria-label={t("agents.engineLabel")}
        className="flex flex-col gap-1.5"
      >
        {order.map((id) => {
          const engineInfo = engines?.find((e) => e.id === id);
          const missing = engineInfo?.installed === false;
          const installKey = isSetupKey(id) ? id : null;
          return (
            <EngineCard
              key={id}
              id={id}
              label={t(ENGINE_LABEL[id])}
              description={t(`tools.about.${id}` as TranslationKey)}
              selected={engine === id}
              missing={missing}
              onSelect={() => setEngine(id)}
              onInstall={
                missing && installKey && onInstall
                  ? () => onInstall(installKey)
                  : undefined
              }
            />
          );
        })}
      </div>
      {info?.installed === false && (
        <p className="text-2xs text-[var(--status-warning-text)]">{t("agents.engineMissingHint")}</p>
      )}
      {info?.note && (
        <p className="text-2xs text-[var(--status-warning-text)]">{info.note}</p>
      )}
    </div>
  );

  // axet-code rol seçenekleri (kart ızgarası + ajan combobox).
  const axetRoleOptions: SelectOption[] = [
    { value: "", label: "—" },
    ...axetAgents.map((a) => ({
      value: a.name,
      label: a.name,
      ...(a.description ? { description: a.description } : {}),
      icon: <Bot size={12} />
    }))
  ];

  // axet-code'da seçili ajan (preset değilse).
  const axetAgentValue = (ROLE_PRESETS as string[]).includes(axetRole) ? "" : axetRole;

  // --- Adım 2: Rol kartları ---
  const renderStep2 = () => (
    <div className="flex flex-col gap-3">
      {engine === "axet-code" ? (
        <>
          {/* Hazır rol kartları */}
          <div>
            <span className="text-xs text-slate-400">{t("agents.roleLabel")}</span>
            <div
              role="radiogroup"
              aria-label={t("agents.roleLabel")}
              className="mt-1.5 grid grid-cols-2 gap-1.5"
            >
              {/* Varsayılan (rol yok) */}
              <RoleCard
                roleKey=""
                name={t("agents.roleDefault")}
                description={t("agents.roleDefaultHint")}
                selected={axetRole === "" && axetAgentValue === ""}
                onSelect={() => setAxetRole("")}
              />
              {ROLE_PRESETS.map((key) => (
                <RoleCard
                  key={key}
                  roleKey={key}
                  name={t(key)}
                  description={t(ROLE_HINT[key] ?? "agents.roleCustomHint")}
                  selected={axetRole === key}
                  onSelect={() => setAxetRole(key)}
                />
              ))}
            </div>
          </div>
          {/* axet-code özel ajanlar combobox (opsiyonel) */}
          {axetAgents.length > 0 && (
            <Select
              label={t("agents.axetAgentLabel")}
              value={axetAgentValue}
              onChange={(v) => setAxetRole(v)}
              options={axetRoleOptions}
            />
          )}
        </>
      ) : (
        <div>
          <span className="text-xs text-slate-400">{t("agents.roleLabel")}</span>
          <div
            role="radiogroup"
            aria-label={t("agents.roleLabel")}
            className="mt-1.5 grid grid-cols-2 gap-1.5"
          >
            {ROLE_PRESETS.map((key) => (
              <RoleCard
                key={key}
                roleKey={key}
                name={t(key)}
                description={t(ROLE_HINT[key] ?? "agents.roleCustomHint")}
                selected={rolePick === key}
                onSelect={() => {
                  setRolePick(key);
                  setRole(t(key as TranslationKey));
                }}
              />
            ))}
            <RoleCard
              roleKey={CUSTOM_ROLE}
              name={t("agents.roleCustom")}
              description={t("agents.roleCustomHint")}
              selected={rolePick === CUSTOM_ROLE}
              onSelect={() => {
                setRolePick(CUSTOM_ROLE);
                setRole("");
              }}
            />
          </div>
          {rolePick === CUSTOM_ROLE && (
            <input
              aria-label={t("agents.roleCustomLabel")}
              value={role}
              maxLength={AGENT_ROLE_MAX}
              placeholder={t("agents.roleCustomHint")}
              onChange={(e) => setRole(e.target.value)}
              className={`${INPUT} mt-1.5`}
            />
          )}
        </div>
      )}
    </div>
  );

  // --- Adım 3: Ad + Model ---
  const renderStep3 = () => (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <span className="text-xs text-slate-400">{t("agents.nameLabel")}</span>
        <input
          aria-label={t("agents.nameLabel")}
          value={name}
          maxLength={PANE_TITLE_MAX}
          onChange={(e) => setName(e.target.value)}
          className={INPUT}
          autoFocus
        />
      </div>
      {hasModel && (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs text-slate-400">{t("agents.modelLabel")}</span>
          <input
            aria-label={t("agents.modelLabel")}
            value={model}
            maxLength={AGENT_MODEL_MAX}
            placeholder={t("agents.modelHint")}
            onChange={(e) => setModel(e.target.value)}
            className={modelError ? INPUT_ERR : INPUT}
          />
          {modelError && (
            <p role="alert" className="text-2xs text-[var(--status-danger-text)]">
              {t("agents.argInvalid")}
            </p>
          )}
        </div>
      )}
    </div>
  );

  // --- Adım 4: Detaylar (klasör, renk, bellek, komut) ---
  const renderStep4 = () => (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <span className="text-xs text-slate-400">{t("agents.folderLabel")}</span>
        <div className="flex items-center gap-2">
          <FolderOpen size={14} className="shrink-0 text-slate-400" />
          <span title={cwd || undefined} className="min-w-0 flex-1 truncate font-mono text-xs text-slate-300">
            {cwd ? middleEllipsis(cwd, 44) : t("terminal.noFolder")}
          </span>
          <button type="button" onClick={() => void pick()} className={TOOL_BUTTON}>
            {t("terminal.changeFolder")}
          </button>
        </div>
      </div>

      {engine === "ozel" && (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs text-slate-400">{t("agents.commandLabel")}</span>
          <input
            aria-label={t("agents.commandLabel")}
            value={command}
            maxLength={AGENT_COMMAND_MAX}
            placeholder={t("agents.commandHint")}
            onChange={(e) => setCommand(e.target.value)}
            className={`${INPUT} font-mono`}
          />
        </div>
      )}

      {/* Kalıcı bellek */}
      <label className={`flex items-start gap-2 text-xs ${cwd ? "text-slate-200" : "text-slate-500"}`}>
        <input
          type="checkbox"
          checked={memory && cwd !== ""}
          disabled={!cwd}
          aria-label={t("agents.memoryLabel")}
          aria-describedby={memoryHintId}
          onChange={(e) => setMemory(e.target.checked)}
          className="mt-0.5"
        />
        <span className="flex flex-col gap-0.5">
          {t("agents.memoryLabel")}
          <span id={memoryHintId} className="text-2xs text-slate-500">
            {cwd ? t("agents.memoryHint") : t("agents.memoryNoFolder")}
          </span>
        </span>
      </label>

      <div className="flex flex-col gap-1.5">
        <span className="text-xs text-slate-400">{t("agents.colorLabel")}</span>
        <div role="radiogroup" aria-label={t("agents.colorLabel")} className="flex gap-1.5">
          {TERMINAL_PANE_COLORS.map((c) => (
            <button
              key={c}
              type="button"
              role="radio"
              aria-checked={color === c}
              aria-label={t(PANE_COLOR_LABEL[c])}
              title={t(PANE_COLOR_LABEL[c])}
              onClick={() => setColor(c)}
              className={`h-5 w-5 rounded-full border ${color === c ? "border-accent-400" : "border-line"}`}
              style={{ background: PANE_COLOR_VAR[c] ?? "transparent" }}
            />
          ))}
        </div>
      </div>
    </div>
  );

  return (
    <Modal open={open} onClose={onCancel} title={t("agents.addTitle")} size="md">
      <form onSubmit={submit} className="flex flex-col gap-4">
        {step === 1 && renderStep1()}
        {step === 2 && renderStep2()}
        {step === 3 && renderStep3()}
        {step === 4 && renderStep4()}

        {/* Alt gezinme */}
        <div className="flex justify-between gap-2 pt-2">
          <div>
            {step > 1 && (
              <button type="button" onClick={prevStep} className={TOOL_BUTTON}>
                {t("agents.stepBack")}
              </button>
            )}
            {step === 1 && <ModalCancelButton />}
          </div>
          <div className="flex gap-2">
            {step < 4 && (
              <button
                type="button"
                onClick={nextStep}
                disabled={step === 3 && !step3Valid}
                className={`${PRIMARY_BUTTON} disabled:cursor-default disabled:opacity-40`}
              >
                {t("agents.stepNext")}
              </button>
            )}
            {step === 4 && (
              <button
                type="submit"
                disabled={!valid || submitted}
                className={`${PRIMARY_BUTTON} disabled:cursor-default disabled:opacity-40`}
              >
                {t("agents.add")}
              </button>
            )}
          </div>
        </div>
      </form>
    </Modal>
  );
}
