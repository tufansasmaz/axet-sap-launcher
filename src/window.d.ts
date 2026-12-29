import type { AxetUpdateInfo } from "../app-electron/shared/types";
import type { AppRunOptions, AppSkillAvailability } from "../app-electron/shared/appsTypes";
import type { AppTemplate, AppTemplatesLoadResult, AppTemplatesSaveResult, AppTemplatesExportResult, AppTemplatesImportResult } from "../app-electron/shared/appTemplatesTypes";
import type { AdtCapabilities } from "../app-electron/shared/adtCapabilities";
import type { AgentAnswerResult, AgentEngineInfo, AgentRegistration, AgentStatusEvent, AxetAgentEntry } from "../app-electron/shared/agentTypes";
import type { AgentSendResult } from "../app-electron/shared/agentMessage";
import type {
  ActiveContext,
  ActiveGuiContext,
  AddManualSystemInput,
  AdoptWorkDirResult,
  AppConfig,
  AxetChatMessage,
  AxetChatActivity,
  AxetChatProgress,
  AxetChatSendResult,
  AxetModelConfigResult,
  AxetModelEntry,
  AxetModelKind,
  AxetModelsListResult,
  ChatAttachmentPreviewResult,
  ChatAttachmentSaveResult,
  ChatExportPayload,
  ChatExportResult,
  ChatSessionsLoadResult,
  ChatSessionsState,
  ConnectRequest,
  ConnectResult,
  ConnectivityResult,
  CredentialDefaults,
  FsImportFilesResult,
  FsListDirResult,
  FsSearchFilesResult,
  FsContentSearchResult,
  FsReadDocxResult,
  FsReadImageResult,
  FsReadTextResult,
  FsWriteTextResult,
  GuiScriptActionPayload,
  GuiScriptActionResult,
  GuiScriptAgentStepResult,
  GuiScriptBridgeStatus,
  GuiScriptComponentDetail,
  GuiScriptConnectionInfo,
  GuiScriptJsonFileResult,
  GuiScriptPreflightResult,
  GuiScriptScreenResult,
  GuiScriptScreenshotMethod,
  GuiScriptScreenshotResult,
  GuiScriptSessionInfo,
  GuiScriptStartResult,
  ManualSystem,
  ManualSystemsExportResult,
  ManualSystemsImportResult,
  ConnectorProvider,
  ConnectorTestResult,
  DoctorReport,
  ProjectBrief,
  SapContextPreview,
  ConnectorInventory,
  SapLandscape,
  SapService,
  SkillPlanEntry,
  SkillProfile,
  CatalogSkillList,
  CatalogInstallOutcome,
  GlobalSkillList,
  SkillStatus,
  SupportCreateResult,
  SystemTier,
  SystemCommentDefaults,
  TerminalMode,
  UpdateStatus
} from "../app-electron/shared/types";
import type { WriteCsvResult, WriteHistoryResult } from "../app-electron/shared/sapWriteHistory";
import type { FlowRange, StoredFlowEvent, TeamRelayMessage } from "../app-electron/shared/flowHistory";
import type { AgentAutoSetupEvent } from "../app-electron/shared/axetSetupPrefs";
import type { ShellAgentLaunchEvent } from "../app-electron/shared/agentTypes";
import type { LeadApprovalRequest, LeadCloseRequest, LeadSpawnRequest, WithRequestId } from "../app-electron/shared/leadCommands";
import type { Choice, SapWriteState, WorkMode } from "../app-electron/shared/sapWriteTypes";
import type {
  CompareSourceParams,
  CompareSourceResult,
  ListTransportsResult,
  TransportObjectsResult,
  AdtDumpsResult,
  AdtJobsResult,
  AdtPackageResult,
  AdtSearchResult,
  AdtWhereUsedResult,
  AdtRevisionsResult,
  AdtSingleSourceResult,
  ListPackageParams,
  SearchObjectsParams,
  GetWhereUsedParams,
  GetRevisionsParams,
  GetSingleSourceParams,
} from "../app-electron/shared/sapReadTypes";

export interface AxetApi {
  getLandscape: () => Promise<SapLandscape>;
  checkConnectivity: (service: SapService) => Promise<ConnectivityResult>;
  connect: (req: ConnectRequest) => Promise<ConnectResult>;
  approveCertificate: (key: string, fingerprint: string) => Promise<boolean>;
  getCredentialDefaults: (serviceUuid: string) => Promise<CredentialDefaults>;
  // Aktif bağlam — üç ekranın ortak "neredeyiz" bilgisi
  // (bkz. app-electron/main/activeContext.ts).
  getActiveContext: () => Promise<ActiveContext>;
  /** Bağlı sistemde ajanın neyi yapabildiği (8787'nin araç listesinden); bağlantı yoksa null. */
  getAdtCapabilities: (uuid?: string) => Promise<AdtCapabilities | null>;
  supportPreview: (req: { note: string; chatMarkdown: string | null }) => Promise<string[]>;
  supportCreate: (req: { note: string; chatMarkdown: string | null }) => Promise<SupportCreateResult>;
  getWriteHistory: (customerPath: string[], service: SapService) => Promise<WriteHistoryResult>;
  exportWriteHistoryCsv: (customerPath: string[], service: SapService) => Promise<WriteCsvResult>;
  clearActiveSapContext: (uuid?: string) => Promise<ActiveContext>;
  focusSapSystem: (uuid: string) => Promise<ActiveContext>;
  setActiveGuiContext: (gui: ActiveGuiContext | null) => Promise<ActiveContext>;
  onActiveContextChanged: (callback: (context: ActiveContext) => void) => () => void;
  getConfig: () => Promise<AppConfig>;
  saveConfig: (partial: Partial<AppConfig>) => Promise<AppConfig>;
  pickFolder: () => Promise<string | null>;
  validateOverridePaths: (input: {
    landscapePath?: string | null;
    sapShcutPath?: string | null;
  }) => Promise<{ landscape: boolean | null; sapShcut: boolean | null }>;
  addManualSystem: (input: AddManualSystemInput) => Promise<ManualSystem>;
  removeManualSystem: (id: string) => Promise<ManualSystem[]>;
  updateManualSystem: (id: string, input: AddManualSystemInput) => Promise<ManualSystem | null>;
  exportManualSystems: () => Promise<ManualSystemsExportResult>;
  importManualSystems: () => Promise<ManualSystemsImportResult>;
  setSystemTier: (serviceUuid: string, tier: SystemTier | null) => Promise<AppConfig>;
  setSystemComment: (serviceUuid: string, comment: string) => Promise<AppConfig>;
  planSkills: (profile: SkillProfile, tier: SystemTier | null) => Promise<SkillPlanEntry[]>;
  getSkillStatus: (projectDir: string) => Promise<SkillStatus>;
  reinstallSkills: (projectDir: string, serviceUuid: string | null) => Promise<SkillStatus>;
  listGlobalSkills: () => Promise<GlobalSkillList>;
  setGlobalSkill: (name: string, enabled: boolean) => Promise<GlobalSkillList>;
  listCatalogSkills: (projectDir: string) => Promise<CatalogSkillList>;
  installCatalogSkill: (projectDir: string, id: string) => Promise<CatalogInstallOutcome>;
  removeCatalogSkill: (projectDir: string, name: string) => Promise<CatalogInstallOutcome>;
  runDoctor: () => Promise<DoctorReport>;
  installPythonPackages: (packages: string[]) => Promise<{ ok: boolean; output: string }>;
  getProjectBrief: (projectDir: string) => Promise<ProjectBrief>;
  saveProjectBrief: (projectDir: string, brief: ProjectBrief) => Promise<ProjectBrief>;
  getSapContext: (projectDir: string) => Promise<SapContextPreview>;
  getConnectorInventory: (projectDir: string) => Promise<ConnectorInventory>;
  getSystemCommentDefault: (serviceUuid: string) => Promise<SystemCommentDefaults>;
  windowMinimize: () => Promise<void>;
  windowToggleMaximize: () => Promise<boolean>;
  windowClose: () => Promise<void>;
  windowIsMaximized: () => Promise<boolean>;
  onWindowStateChanged: (callback: (isMaximized: boolean) => void) => () => void;
  createTerminal: (
    cwd: string,
    cols: number,
    rows: number,
    shell: TerminalMode,
    initialCommand?: string,
    options?: { createDir?: boolean }
  ) => Promise<string>;
  disposeAllTerminals: () => Promise<void>;
  writeTerminal: (id: string, data: string) => void;
  resizeTerminal: (id: string, cols: number, rows: number) => void;
  disposeTerminal: (id: string) => Promise<void>;
  getTerminalBuffer: (id: string) => Promise<string>;
  agentEngines: (force?: boolean) => Promise<AgentEngineInfo[]>;
  axetAgents: (cwd: string) => Promise<AxetAgentEntry[]>;
  agentWhich: (binary: string) => Promise<boolean>;
  agentRegister: (reg: AgentRegistration) => Promise<void>;
  agentUnregister: (paneId: string) => Promise<void>;
  /** Tur 13: rol değiştir / ekibe taşı / kabuğa rol ver; okuyucu korunur. */
  agentUpdate?: (paneId: string, patch: { workspaceId?: string; role?: string; name?: string }) => Promise<boolean>;
  agentSend: (workspaceId: string, paneId: string, text: string) => Promise<AgentSendResult>;
  agentAnswer: (paneId: string, callId: string, index: number) => Promise<AgentAnswerResult>;
  agentAnswerText: (paneId: string, callId: string, text: string) => Promise<AgentAnswerResult>;
  agentRetry: (paneId: string) => Promise<string>;
  agentRetryCancel: (paneId: string) => Promise<boolean>;
  agentSnapshot: () => Promise<AgentStatusEvent[]>;
  onAgentStatus: (callback: (event: AgentStatusEvent) => void) => () => void;
  changesOpenRoot: (workspaceId: string) => Promise<boolean>;
  agentsFilesRoot: (workspaceId: string) => Promise<string | null>;
  flowLoad: (workspaceId: string) => Promise<StoredFlowEvent[]>;
  flowSave: (workspaceId: string, events: StoredFlowEvent[]) => Promise<boolean>;
  flowRange: (workspaceId: string, from: number, to?: number) => Promise<FlowRange>;
  flowClear: (workspaceId: string) => Promise<boolean>;
  onAgentAutoSetup: (callback: (event: AgentAutoSetupEvent) => void) => () => void;
  onShellAgentLaunch: (callback: (event: ShellAgentLaunchEvent) => void) => () => void;
  onTeamRelay: (callback: (event: TeamRelayMessage) => void) => () => void;
  onTeamSpawn: (callback: (req: WithRequestId<LeadSpawnRequest>) => void) => () => void;
  onTeamClose: (callback: (req: WithRequestId<LeadCloseRequest>) => void) => () => void;
  onTeamApproval: (callback: (req: WithRequestId<LeadApprovalRequest>) => void) => () => void;
  teamReply: (requestId: string, value: unknown) => Promise<void>;
  onAgentOpen: (callback: (paneId: string) => void) => () => void;
  onTerminalData: (callback: (id: string, data: string) => void) => () => void;
  onTerminalExit: (callback: (id: string, exitCode: number) => void) => () => void;
  onTerminalReady: (callback: (id: string) => void) => () => void;
  getPathForFile: (file: File) => string;
  resolveProjectDir: (customerPath: string[], service: SapService) => Promise<string>;
  listDir: (dirPath: string) => Promise<FsListDirResult>;
  searchFiles: (root: string, query: string) => Promise<FsSearchFilesResult>;
  searchContentInFiles: (requestId: string, root: string, query: string) => Promise<FsContentSearchResult>;
  cancelContentSearch: (requestId: string) => Promise<void>;
  readTextFile: (filePath: string) => Promise<FsReadTextResult>;
  writeTextFile: (filePath: string, content: string, allowCreate?: boolean) => Promise<FsWriteTextResult>;
  watchDir: (id: string, dirPath: string) => Promise<{ ok: boolean; error?: string }>;
  unwatchDir: (id: string) => Promise<{ ok: boolean }>;
  onFsChanged: (callback: (id: string) => void) => () => void;
  readDocxFile: (filePath: string) => Promise<FsReadDocxResult>;
  readImageDataUrl: (filePath: string) => Promise<FsReadImageResult>;
  openInExplorer: (filePath: string) => Promise<void>;
  openExternal: (filePath: string) => Promise<void>;
  openAttachment: (filePath: string) => Promise<boolean>;
  openExternalUrl: (url: string) => Promise<{ ok: boolean; error?: string }>;
  /** Panoya yazar. Tarayıcının Async Clipboard API'si düşerse yedek yol (bkz. CopyButton). */
  writeClipboard: (text: string) => Promise<{ ok: boolean; error?: string }>;
  importFiles: (destDir: string, sourcePaths: string[]) => Promise<FsImportFilesResult>;
  pickFiles: () => Promise<string[]>;
  /** Gezginin gezebildiği kökler — "yukarı" bu sınırda duruyor. */
  getAllowedRoots: () => Promise<string[]>;
  /**
   * Gezgine yeni bir kök ekler (işletim sisteminin klasör penceresi).
   * Vazgeçilirse `null`. Dönen yol artık `fs:*` çağrılarına açık.
   */
  pickExplorerRoot: () => Promise<string | null>;
  /**
   * Gezginde seçilen klasörü ajanın çalışma klasörü olarak benimser: rol +
   * tier'a göre paket yeteneklerini oraya kurar. `systemUuid` tier'ın
   * kaynağı — bağlı sistem yoksa `null`.
   */
  adoptWorkDir: (dirPath: string, systemUuid: string | null) => Promise<AdoptWorkDirResult>;
  getAppVersion: () => Promise<string>;
  checkForUpdates: () => Promise<void>;
  downloadUpdate: () => Promise<void>;
  installUpdate: () => Promise<void>;
  getLastUpdateStatus: () => Promise<UpdateStatus>;
  onUpdateStatus: (callback: (status: UpdateStatus) => void) => () => void;
  listAxetModels: () => Promise<AxetModelsListResult>;
  getAxetModelConfig: () => Promise<AxetModelConfigResult>;
  setAxetModel: (kind: AxetModelKind, entry: AxetModelEntry) => Promise<AxetModelConfigResult>;
  sendChatMessage: (
    requestId: string,
    chatId: string,
    cwd: string,
    model: AxetModelEntry | null,
    history: AxetChatMessage[],
    message: string,
    /** Sohbetin ajanı (`--agent`); null = axet-code varsayılanı. */
    agent?: string | null
  ) => Promise<AxetChatSendResult>;
  cancelChatMessage: (requestId: string) => Promise<void>;
  recoverChatAnswer: (
    cwd: string,
    prompt: string,
    promptAtMs: number,
    chatId?: string
  ) => Promise<{ text: string; finished: boolean } | null>;
  /**
   * Ajanın `askUser` aşamasında sorduğu sorunun cevabı; `-1` (ya da boş dizi)
   * = vazgeç. Çoklu seçimli soruda dizin bir DİZİ olarak gidiyor.
   * `customText` doluysa şık değil, kutunun serbest metin satırı kullanılıyor.
   */
  answerChatQuestion: (
    requestId: string,
    optionIndex: number | number[],
    customText?: string
  ) => Promise<boolean>;
  /** SAP yazma onayı beklenirken yeni mesaj sıraya kondu: tur otomatik devamsız biter. */
  releaseChatApprovalWait?: (requestId: string) => Promise<boolean>;
  closeChatSession: (chatId: string) => Promise<void>;
  /**
   * İlk cevabı hızlandırmak için istemsiz bir `axet-code run` süreci açar
   * (ateşle-unut). `history`: son iki mesaj yeterli (bağlayıcı kararı).
   */
  prewarmChat: (
    chatId: string,
    cwd: string,
    model: AxetModelEntry | null,
    draft: string,
    history: AxetChatMessage[],
    agent?: string | null
  ) => Promise<void>;
  /** axet-code `options.default_agent` (yalnız okuma); yoksa null. */
  axetDefaultAgent?: () => Promise<string | null>;
  axetUpdateAvailable: () => Promise<AxetUpdateInfo | null>;
  /**
   * Ajanın hafızasını geri sarar (axet-code'da yeni oturum), süreci kapatmadan.
   * `false` = sıfırlanacak ayakta oturum yoktu.
   */
  resetChatHistory: (chatId: string) => Promise<boolean>;
  // Abonelikten çıkma fonksiyonu döner (diğer `on*` köprüleriyle aynı desen).
  onChatChunk: (callback: (requestId: string, text: string) => void) => () => void;
  onChatActivity: (
    callback: (requestId: string, activity: AxetChatActivity) => void
  ) => () => void;
  onChatProgress: (
    callback: (requestId: string, progress: AxetChatProgress) => void
  ) => () => void;
  // Uygulamalar ekranı (bkz. main/appsIpc.ts).
  runAppTurn: (
    requestId: string,
    chatId: string,
    cwd: string,
    prompt: string,
    opts: AppRunOptions
  ) => Promise<AxetChatSendResult>;
  appSkillAvailability: (names: string[]) => Promise<AppSkillAvailability>;
  onAppChunk: (callback: (requestId: string, text: string) => void) => () => void;
  onAppActivity: (callback: (requestId: string, activity: AxetChatActivity) => void) => () => void;
  onAppProgress: (callback: (requestId: string, progress: AxetChatProgress) => void) => () => void;
  saveChatAttachment: (fileName: string, base64Data: string) => Promise<ChatAttachmentSaveResult>;
  readChatAttachmentPreview: (filePath: string) => Promise<ChatAttachmentPreviewResult>;
  loadChatSessions: () => Promise<ChatSessionsLoadResult>;
  saveChatSessions: (state: ChatSessionsState) => Promise<{ ok: boolean; error?: string }>;
  exportChat: (suggestedName: string, payload: ChatExportPayload) => Promise<ChatExportResult>;
  /** Dashboard jeton & süre istatistikleri. Veri yoksa null döner (kart gizlenir). */
  axetSessionStats?: () => Promise<{
    today: { tokens: number; sessions: number; avgDurationSec: number | null } | null;
    week: { tokens: number; sessions: number; avgDurationSec: number | null } | null;
  }>;

  testConnector: (requestId: string, provider: ConnectorProvider) => Promise<ConnectorTestResult>;
  cancelConnectorTest: (requestId: string) => Promise<{ ok: boolean }>;
  getConnectorMcpUrl: (provider: ConnectorProvider) => Promise<string>;
  setConnectorEnabled: (provider: ConnectorProvider, enabled: boolean) => Promise<{ ok: boolean; config: AppConfig }>;

  // ---------------------------- SAP GUI Scripting ----------------------------
  startGuiScriptBridge: () => Promise<GuiScriptStartResult>;
  stopGuiScriptBridge: () => Promise<{ ok: boolean }>;
  getGuiScriptBridgeStatus: () => Promise<GuiScriptBridgeStatus>;
  guiScriptPreflight: () => Promise<GuiScriptPreflightResult>;
  getGuiScriptScreen: (connIdx: number, sessIdx: number) => Promise<GuiScriptScreenResult>;
  /** connIdx/sessIdx `null` → oturumsuz `window` yakalama (scripting kapalıyken tek yol). */
  captureGuiScriptScreenshot: (connIdx: number | null, sessIdx: number | null, method: GuiScriptScreenshotMethod) => Promise<GuiScriptScreenshotResult>;
  listGuiScriptConnections: () => Promise<{ ok: boolean; connections?: GuiScriptConnectionInfo[]; error?: string }>;
  listGuiScriptSessions: (connIdx: number) => Promise<{ ok: boolean; sessions?: GuiScriptSessionInfo[]; error?: string }>;
  getGuiScriptNode: (connIdx: number, sessIdx: number, elementId: string | null, window?: { rows?: number; rowOffset?: number }) => Promise<{ ok: boolean; node?: GuiScriptComponentDetail; error?: string }>;
  performGuiScriptAction: (connIdx: number, sessIdx: number, payload: GuiScriptActionPayload) => Promise<GuiScriptActionResult>;
  saveGuiScriptScript: (jsonText: string, suggestedName?: string) => Promise<GuiScriptJsonFileResult>;
  openGuiScriptScript: () => Promise<GuiScriptJsonFileResult>;
  guiScriptAgentStep: (
    requestId: string,
    prompt: string,
    model: string | null,
    userText?: string
  ) => Promise<GuiScriptAgentStepResult>;
  cancelGuiScriptAgentStep: (requestId: string) => Promise<{ ok: boolean }>;
  getSapWriteState: () => Promise<SapWriteState>;
  setSapWriteMode: (sessionId: string, mode: WorkMode) => Promise<boolean>;
  respondSapWrite: (id: string, choice: Choice) => Promise<{ ok: boolean; error?: string }>;
  onSapWriteChanged: (callback: (state: SapWriteState) => void) => () => void;

  // Veri ve gizlilik (Is A — 2026-10-17)
  dataPrivacySummary: () => Promise<{
    chat: { count: number; bytes: number };
    log: { bytes: number };
    sapWrite: { projects: number; bytes: number };
    axetDb: { count: number; bytes: number };
  }>;
  dataPrivacyReveal: (kind: "chat" | "log" | "sapWrite" | "axetDb") => Promise<void>;
  dataPrivacyClear: (kind: "chat" | "log") => Promise<{ ok: boolean; error?: DataClearError }>;
  // İş B — bildirim tıklandığında ana süreç "chat:open" gönderir.
  onChatOpen: (callback: (chatId: string) => void) => () => void;
  // Y4: Pencere kapanmadan önce anlık kayıt.
  onWindowRequestFlush: (callback: () => void) => () => void;
  chatSessionsFlushed: () => void;

  // --- Salt okunur SAP araçları (sapReadIpc.ts) ---
  /** Sistemin açık transportlarını listeler. projectDir → main process token arama. */
  sapReadListTransports: (projectDir: string) => Promise<ListTransportsResult>;
  /** Transport nesnelerini getirir (e070 + e071 SQL). */
  sapReadTransportObjects: (projectDir: string, transportNumber: string) => Promise<TransportObjectsResult>;
  /** İki sistemdeki bir nesnenin kaynağını karşılaştırır. */
  sapReadCompareSource: (params: CompareSourceParams) => Promise<CompareSourceResult>;
  /** Son kısa dump listesi (adt_dumps); değer/stack alanları iletilmez. */
  sapReadDumps: (projectDir: string) => Promise<AdtDumpsResult>;
  /** Son 24 saatte iptal edilen arka plan iş listesi (TBTCO); kullanıcı adı yok. */
  sapReadCancelledJobs: (projectDir: string) => Promise<AdtJobsResult>;
  /** Paket içeriğini listeler (adt_list_package). */
  sapReadListPackage: (params: ListPackageParams) => Promise<AdtPackageResult>;
  /** Nesne adına göre arama (adt_search). */
  sapReadSearchObjects: (params: SearchObjectsParams) => Promise<AdtSearchResult>;
  /** Nesnenin kullanım yerlerini getirir (adt_where_used). */
  sapReadWhereUsed: (params: GetWhereUsedParams) => Promise<AdtWhereUsedResult>;
  /** Nesnenin sürüm geçmişini getirir (adt_revisions). */
  sapReadRevisions: (params: GetRevisionsParams) => Promise<AdtRevisionsResult>;
  /** Tek sistemde nesne kaynağını getirir (adt_get_source). */
  sapReadSingleSource: (params: GetSingleSourceParams) => Promise<AdtSingleSourceResult>;
  // Uygulama şablonları (bkz. main/appTemplatesIpc.ts).
  loadAppTemplates: () => Promise<AppTemplatesLoadResult>;
  saveAppTemplates: (templates: AppTemplate[]) => Promise<AppTemplatesSaveResult>;
  exportAppTemplates: () => Promise<AppTemplatesExportResult>;
  importAppTemplates: () => Promise<AppTemplatesImportResult>;
}

declare global {
  interface Window {
    api: AxetApi;
  }
}

export {};
