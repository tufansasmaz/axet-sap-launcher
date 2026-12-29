import { lazy, Suspense, useEffect, useState, useCallback, useMemo, useRef } from "react";
import type {
  AppConfig,
  AppTheme,
  CertTrustPrompt,
  ConnectivityState,
  DoctorReport,
  FsEntry,
  SapConnectTarget,
  SapLandscape,
  SapService,
  SkillProfile,
  SystemTier,
  UpdateStatus
} from "../app-electron/shared/types";
import TitleBar from "./components/TitleBar";
import DashboardScreen from "./dashboard/DashboardScreen";
import NotificationPanel from "./notifications/NotificationPanel";
import { pushNotification } from "./notifications/notificationCenter";
import { DocFilesProvider, useDocFiles } from "./lib/docFilesContext";
import Sidebar from "./shell/Sidebar";
import { listModeOf, isSidebarMode, type Activity, type SidebarMode } from "./shell/activity";
import { useShellShortcuts } from "./shell/useShellShortcuts";
import AppCommandPalette from "./components/AppCommandPalette";
import ShortcutsModal from "./components/ShortcutsModal";
import WhatsNewModal from "./components/WhatsNewModal";
import { shouldShowWhatsNew, buildWhatsNewCloseHandler } from "./lib/whatsNew";
import { SupportDialogHost, supportDoneMessage } from "./components/SupportDialog";
import AxetCodeHome, { type SapChatRequest, type WorkDirRequest } from "./components/AxetCodeHome";
import ChatSidebar from "./components/ChatSidebar";
import ChatModeBadge from "./components/ChatModeBadge";
// SapGuiScriptingHome ve ScriptSidebar: Gizli Script modu (kullanıcı kararı
// 2026-10-01, silinmez). Ana pakette yük oluşturmaması için tembel yükleniyor.
const SapGuiScriptingHome = lazy(() => import("./components/SapGuiScriptingHome"));
const ScriptSidebar = lazy(() => import("./components/ScriptSidebar"));
// Uygulamalar ekranı (2026-12-29): bkz. src/apps.
import { AppsProvider } from "./apps/appsStore";
import AppsScreen from "./apps/AppsScreen";
import AppsSidebar from "./apps/AppsSidebar";
import { ScriptStoreProvider } from "./stores/scriptStore";
import LogonSidebar from "./components/LogonSidebar";
import SystemPanel from "./components/SystemPanel";
import SettingsModal from "./components/SettingsModal";
import AppConnectionsModal from "./components/AppConnectionsModal";
import CredentialsModal from "./components/CredentialsModal";
import ReadinessHome from "./components/ReadinessHome";
import { hasDoctorFault } from "../app-electron/shared/doctorSeverity";
import { SIDEBAR_DEFAULT_WIDTH } from "../app-electron/shared/sidebarLayout";
import RoleModal from "./components/RoleModal";
import TierPromptModal from "./components/TierPromptModal";
import { guessTier } from "./lib/tier";
import AddSystemModal, { type EditingManualSystem } from "./components/AddSystemModal";
import UpdatePromptModal, { type UpdatePromptMode } from "./components/UpdatePromptModal";
import SapWriteGate from "./components/SapWriteGate";
import type { SapWriteState } from "../app-electron/shared/sapWriteTypes";
import ConfirmDialog from "./components/ConfirmDialog";
import CertTrustDialog from "./components/CertTrustDialog";
import Toast, { type ToastMsg } from "./components/Toast";
import FlowSidebar from "./agents/FlowSidebar";
import AgentsScreen from "./agents/AgentsScreen";
import { FlowProvider } from "./agents/flowContext";
import { TerminalStoreProvider, type SapPaneRequest } from "./stores/terminalStore";
import { AgentStatusProvider } from "./agents/agentStatusContext";
import AgentOpenListener from "./agents/AgentOpenListener";
import TeamLeadListener from "./agents/TeamLeadListener";
import AgentNotifier from "./agents/AgentNotifier";
import AgentsModeBadge from "./agents/AgentsModeBadge";
import FileViewer from "./components/FileViewer";
import FileTabs from "./components/FileTabs";
import { ChatStoreProvider } from "./stores/chatStore";
import { flattenLandscape } from "./lib/landscape";
import { applyAppearance } from "./ui/appearance";
import { DEFAULT_PALETTE } from "../app-electron/shared/themeSurfaces";
import { useActiveContext } from "./lib/useActiveContext";
import { useDocumentLanguage } from "./ui/useDocumentLanguage";
import { LanguageProvider, translate, useT } from "./i18n";

// Yenileme animasyonunun EN AZ görünür kalacağı süre. Yerel XML okuması
// ~15ms; bayrağı hemen indirmek dönme animasyonunu hiç çizdirmiyordu ve
// düğme ölü görünüyordu. 450ms "bir şey oldu" demeye yetiyor, beklemeye
// dönüşecek kadar uzun değil.
const MIN_REFRESH_SPIN_MS = 450;

interface OpenFileTab {
  path: string;
  name: string;
}

interface Selection {
  path: string[];
  service: SapService;
  itemUuid: string;
}

let toastSeq = 0;
const CONNECTIVITY_SCAN_CONCURRENCY = 5;

const ACTIVITY_STORAGE_KEY = "ntt-last-activity";

/** localStorage'dan son aktiviteyi oku. İlk açılış (kayıt yok) → "dashboard". */
function loadSavedActivity(): Activity {
  try {
    const saved = localStorage.getItem(ACTIVITY_STORAGE_KEY);
    if (!saved) return "dashboard"; // İlk açılış.
    // Geçerli bir Activity değeri mi?
    const VALID: Activity[] = ["dashboard", "axetCode", "sapLauncher", "terminal", "apps", "readiness", "sapGuiScripting", "axetFlows", "axetFlowsLive"];
    return (VALID as string[]).includes(saved) ? (saved as Activity) : "dashboard";
  } catch {
    return "dashboard";
  }
}

// Belge sekmeleri (Sohbet ve Ajanlar modu için) — DocFilesContext tüketimi.
// App bileşeninin JSX'i içinde render ediliyor; DocFilesProvider içinde
// olduğu için useDocFiles() burada çalışıyor.
function DocTabsViewer({ visible }: { visible: boolean }) {
  const { files, activePath, setActivePath, requestClose, setDirty, pendingClose, confirmClose, cancelClose } = useDocFiles();
  const t = useT();

  // Ctrl+W: aktif sekmeyi kapat.
  useEffect(() => {
    if (!visible || files.length === 0) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "w") {
        e.preventDefault();
        if (activePath) requestClose(activePath);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [visible, files.length, activePath, requestClose]);

  if (!visible || files.length === 0 || !activePath) return null;
  const activeFile = files.find((f) => f.path === activePath);

  // `absolute inset-0 z-10`: Sohbet/Ajanlar içeriğinin üzerine tam kapama.
  // AgentsScreen'in mount durumu bozulmuyor (hareket eden cevap, pty'ler).
  return (
    <div className="absolute inset-0 z-10 flex flex-col overflow-hidden bg-app">
      <FileTabs
        files={files}
        activeFilePath={activePath}
        onSelect={setActivePath}
        onClose={requestClose}
      />
      {activeFile && (
        <FileViewer
          key={activeFile.path}
          path={activeFile.path}
          name={activeFile.name}
          editable
          onDirtyChange={(dirty) => setDirty(activeFile.path, dirty)}
        />
      )}
      <ConfirmDialog
        open={pendingClose !== null}
        title={t("docTabs.confirmCloseTitle")}
        message={t("docTabs.confirmCloseMessage", { name: pendingClose?.name ?? "" })}
        confirmLabel={t("docTabs.confirmCloseYes")}
        onConfirm={confirmClose}
        onCancel={cancelClose}
      />
    </div>
  );
}

export default function App() {
  const [activity, setActivityState] = useState<Activity>(loadSavedActivity);

  // localStorage'a yaz ve state'i güncelle.
  const setActivity = useCallback((next: Activity) => {
    setActivityState(next);
    try { localStorage.setItem(ACTIVITY_STORAGE_KEY, next); } catch { /* ignore */ }
  }, []);

  // Kenar çubuğunun ortasında duran liste. Hazırlık açılınca son modunki
  // kalıyor (spec §6.2), bu yüzden son mod ayrıca tutuluyor.
  const [lastListMode, setLastListMode] = useState<SidebarMode>(() => {
    const a = loadSavedActivity();
    return isSidebarMode(a) ? a : "axetCode";
  });
  useEffect(() => {
    if (isSidebarMode(activity)) setLastListMode(activity);
  }, [activity]);
  const listMode = listModeOf(activity, lastListMode);
  const [landscape, setLandscape] = useState<SapLandscape | null>(null);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [connectivity, setConnectivity] = useState<Record<string, ConnectivityState>>({});
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsSection, setSettingsSection] = useState<import("./components/settings/settingsSections").SettingsSectionId | undefined>(undefined);
  const [supportOpen, setSupportOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [whatsNewOpen, setWhatsNewOpen] = useState(false);
  const [appVersion, setAppVersion] = useState("");
  const [forceRoleModalOpen, setForceRoleModalOpen] = useState(false);
  const [connectionsOpen, setConnectionsOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastMsg[]>([]);
  const [credentialsTarget, setCredentialsTarget] = useState<Selection | null>(null);
  // İşaretsiz sisteme bağlanmadan önce "bu sistem hangisi?" sorusu (bkz.
  // TierPromptModal). Cevaptan sonra kimlik penceresi bu seçimle açılıyor.
  const [tierPromptTarget, setTierPromptTarget] = useState<Selection | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [connectError, setConnectError] = useState<string | null>(null);
  // Bağlanma, SAP sertifikası doğrulanamadığı ya da değiştiği için kimlik
  // bilgisi GÖNDERİLMEDEN durdu; kullanıcı onaylarsa aynı bilgilerle yeniden
  // deneniyor. Kimlik bilgisi burada, açık olan kimlik penceresinin zaten
  // tuttuğundan fazla bir yerde tutulmuyor ve pencere kapanınca siliniyor.
  const [certPrompt, setCertPrompt] = useState<{
    prompt: CertTrustPrompt;
    username: string;
    password: string;
    client: string;
    language?: string;
  } | null>(null);
  const [certApproving, setCertApproving] = useState(false);
  // Rol seciminin beklettigi kimlik bilgileri. Rol ekrani artik ACILISTA
  // aciliyor (bkz. roleGateOpen); bu alan yalnizca "rolsuz kullanici bir sekilde
  // baglanti akisina girdi" durumunda bagalantiyi bekletmek icin duruyor.
  const [pendingConnect, setPendingConnect] = useState<{
    username: string;
    password: string;
    client: string;
    language?: string;
  } | null>(null);
  // Başarılı bağlantıdan sonra axet.code'a devredilen "bu sisteme bağlı bir
  // sohbet aç" isteği (bkz. AxetCodeHome `SapChatRequest`).
  const [sapChatRequest, setSapChatRequest] = useState<SapChatRequest | null>(null);
  // SAP bağlanınca Ajanlar'da açılacak bölme (2026-10-19, bkz. terminalStore
  // `SapPaneRequest`). Şifre/jeton taşımıyor: yalnız klasör ve sistem kimliği.
  const [sapPaneRequest, setSapPaneRequest] = useState<SapPaneRequest | null>(null);
  // Bağlan düğmesinde seçilen yer. Ref, çünkü bağlantı rol kapısında ya da
  // sertifika onayında bekleyip başka bir yoldan (handleRoleConfirm,
  // handleCertTrust) sürüyor ve seçim o yollarda da korunmalı.
  const connectTargetRef = useRef<SapConnectTarget>("chat");
  // Dosya Gezgini'nden seçilen klasörün ajanın çalışma klasörü olması isteği
  // (bkz. AxetCodeHome `WorkDirRequest`).
  const [workDirRequest, setWorkDirRequest] = useState<WorkDirRequest | null>(null);
  const [addSystemOpen, setAddSystemOpen] = useState(false);
  const [editingSystem, setEditingSystem] = useState<EditingManualSystem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<SapService | null>(null);
  const [pendingSelectUuid, setPendingSelectUuid] = useState<string | null>(null);
  // "AXET Projesi Seç" sayacı: her artışta Terminal modunda bir AXET bölmesi (Görev 5).
  const [projectTerminalRequest, setProjectTerminalRequest] = useState(0);
  const [projectDir, setProjectDir] = useState<string | null>(null);
  const [leftPanelMode, setLeftPanelMode] = useState<"systems" | "files">("systems");
  const [openFiles, setOpenFiles] = useState<OpenFileTab[]>([]);
  const [activeFilePath, setActiveFilePath] = useState<string | null>(null);
  // Kenar çubuğundaki Hazırlık arıza noktası. Ölçüm açılışta BİR KEZ yapılıyor
  // ve sonuç yalnızca `fail` satırlarına indirgeniyor (bkz. doctorSeverity.ts).
  // Süre bu makinede ölçüldü: Python probu 181 ms, katalog taraması 96 ms,
  // portlar reddedildiğinde anında dönüyor — yani "ucuz kontrolleri ayır"
  // diye bir bölme gerekmedi, tamamı yarım saniyenin altında.
  const [readinessFault, setReadinessFault] = useState(false);
  const [updateStatus, setUpdateStatus] = useState<UpdateStatus>({ phase: "idle" });
  const [updatePromptMode, setUpdatePromptMode] = useState<UpdatePromptMode>("hidden");
  const [sapWriteState, setSapWriteState] = useState<SapWriteState>({ sessions: [], pending: [] });
  const [dismissedUpdateVersion, setDismissedUpdateVersion] = useState<string | null>(null);
  const scanGenerationRef = useRef(0);
  const pendingConnectivityRef = useRef<Record<string, ConnectivityState>>({});
  const flushTimerRef = useRef<number | null>(null);
  // Aktif bağlam TEK KEZ burada okunuyor ve prop olarak dağıtılıyor. Hook'u
  // her ihtiyaç duyan bileşende ayrı ayrı çağırmak, aynı yayına N ayrı abone
  // ve N ayrı kopya demek olurdu — "tek bir yerde toplama" isteğinin tam
  // tersi (bkz. app-electron/main/activeContext.ts).
  const activeContext = useActiveContext();

  const language = config?.language ?? "tr";
  useDocumentLanguage(language);
  const t = useCallback(
    (key: Parameters<typeof translate>[1], params?: Parameters<typeof translate>[2]) =>
      translate(language, key, params),
    [language]
  );

  const flushConnectivity = useCallback(() => {
    flushTimerRef.current = null;
    const pending = pendingConnectivityRef.current;
    pendingConnectivityRef.current = {};
    if (Object.keys(pending).length === 0) return;
    setConnectivity((prev) => ({ ...prev, ...pending }));
  }, []);

  // Bir landscape'te yüzlerce sistem varsa, her birinin connectivity sonucu
  // için ayrı ayrı setState çağırmak App'in (ve altındaki tüm ağacın) her
  // sonuçta bir kez yeniden render olmasına yol açardı — 100+ sistemli bir
  // landscape'te açılışta 100+ art arda render demek. Bunun yerine sonuçları
  // bir ref'te biriktirip kısa bir pencerede (150ms) tek bir state güncellemesi
  // olarak flush ediyoruz — render sayısını dramatik şekilde düşürür.
  const setConnectivityBatched = useCallback(
    (uuid: string, state: ConnectivityState) => {
      pendingConnectivityRef.current[uuid] = state;
      if (flushTimerRef.current === null) {
        flushTimerRef.current = window.setTimeout(flushConnectivity, 150);
      }
    },
    [flushConnectivity]
  );

  const pushToast = (kind: ToastMsg["kind"], text: string, opts?: { onClick?: () => void; duration?: number }) => {
    setToasts((prev) => {
      const existing = prev.find((t) => t.kind === kind && t.text === text);
      if (existing) {
        return prev.map((t) => (t.id === existing.id ? { ...t, ...opts, count: t.count + 1, version: t.version + 1 } : t));
      }
      const id = ++toastSeq;
      return [...prev, { id, kind, text, count: 1, version: 0, ...opts }];
    });
  };
  const dismissToast = (id: number) => setToasts((prev) => prev.filter((toast) => toast.id !== id));

  // `refresh`in bağımlılıkları BİLEREK boş: kimliği değişirse aşağıdaki efekt
  // landscape'i baştan yükler, yani dil değiştirmek SAPUILandscape.xml'i
  // yeniden okuturdu. Ama hata mesajı da güncel dilde olmalı — bu yüzden dil
  // kapanıştan değil ref'ten okunuyor. Eskiden buradaki `t` ilk render'ın
  // dilinde donuyordu: kullanıcı dili değiştirse bile landscape hatası hep
  // açılış dilinde çıkıyordu.
  const languageRef = useRef(language);
  useEffect(() => {
    languageRef.current = language;
  }, [language]);

  // "Yenile çalışmıyor" (kullanıcı, 2026-09-06). İŞLEVSEL OLARAK ÇALIŞIYORDU:
  // `landscape:get` her çağrıda SAPUILandscape.xml'i diskten baştan okuyor,
  // hiçbir yerde önbellek yok. Çalışmayan şey GERİ BİLDİRİMDİ —
  //   * yerel bir XML'i okumak ~15ms sürüyor, yani `loading` bayrağına bağlı
  //     dönme animasyonu bir kare bile çizilmeden bitiyordu;
  //   * dosya değişmediyse ekranda hiçbir piksel değişmiyor.
  // Sonuç: kullanıcı düğmeye basıyor, hiçbir şey olmuyor, düğme ölü sanılıyor.
  //
  // İki şey eklendi: (1) animasyonun görülebileceği bir ALT SÜRE, (2) yüklenen
  // sistem sayısını söyleyen bir bildirim. Sayı önemli — dosya gerçekten
  // değişmediyse kullanıcı bunu sayının aynı kalmasından anlıyor, "düğme
  // bozuk" diye düşünmüyor.
  //
  // Ayrıca artık SONUCU DÖNDÜRÜYOR. Eskiden çağıran taraf koşulsuz "başarılı"
  // bildirimi basıyordu: okuma patladığında ekranda aynı anda bir hata ve bir
  // başarı bildirimi beliriyordu.
  const refresh = useCallback(async (): Promise<SapLandscape | null> => {
    const startedAt = Date.now();
    setLoading(true);
    try {
      const [ls, cfg] = await Promise.all([window.api.getLandscape(), window.api.getConfig()]);
      setLandscape(ls);
      setConfig(cfg);
      return ls;
    } catch (err) {
      pushToast(
        "error",
        translate(languageRef.current, "app.landscapeLoadError", { message: (err as Error).message })
      );
      return null;
    } finally {
      const elapsed = Date.now() - startedAt;
      if (elapsed < MIN_REFRESH_SPIN_MS) {
        await new Promise((resolve) => setTimeout(resolve, MIN_REFRESH_SPIN_MS - elapsed));
      }
      setLoading(false);
    }
  }, []);

  // Yenileme düğmelerinin ortak kuyruğu: sayıyı hesapla, bildirimi bas.
  // `messageKey` iki düğme için ayrı, çünkü ikisi kullanıcının kafasında ayrı
  // şeyler ("SAP Logon'dan getir" vs "listeyi yenile") — teknik olarak aynı
  // okumayı yapıyor olmaları bunu değiştirmiyor.
  const refreshWithToast = useCallback(
    async (messageKey: "app.refreshedFromSapLogon" | "app.listReloaded") => {
      const ls = await refresh();
      if (!ls) return;
      pushToast("success", translate(languageRef.current, messageKey, {
        count: String(flattenLandscape(ls.customers).length)
      }));
    },
    [refresh]
  );

  useEffect(() => {
    refresh();
  }, [refresh]);

  // KİMLİĞİ SABİT olmak ZORUNDA: DoctorSection'ın ölçüm fonksiyonu bunu
  // bağımlılık olarak taşıyor ve her render'da yeni bir fonksiyon geçseydik
  // efekt yeniden koşar, ölçüm kendini tetikler, ekran sonsuz döngüye girerdi.
  const handleDoctorReport = useCallback((report: DoctorReport | null) => {
    setReadinessFault(report ? hasDoctorFault(report.rows) : false);
  }, []);

  // Açılışta tek teşhis. Hata yutuluyor: ölçüm yapılamadıysa doğru cevap
  // "arıza var" değil "bilmiyorum" — uydurma bir kırmızı nokta, gerçek bir
  // noktanın güvenilirliğini de götürür.
  useEffect(() => {
    void window.api
      .runDoctor()
      .then((report) => setReadinessFault(hasDoctorFault(report.rows)))
      .catch(() => setReadinessFault(false));
  }, []);

  // "Yenilikler" penceresi — açılışta sürüm alınıp gösterim kararı verilir.
  // shouldShowWhatsNew: seenVersion boşsa gösterme ama sürümü yaz (ilk
  // kurulum / eski sürümden yükseltme ayrımı bu şekilde yapılıyor).
  useEffect(() => {
    void window.api.getAppVersion().then((v) => {
      setAppVersion(v);
      // Config henüz yüklenmediyse; refresh() tamamlandıktan sonra
      // useEffect([config, appVersion]) aşağıda tekrar tetiklenir.
    }).catch(() => { /* sürüm alınamazsa pencere gösterilmez — sessiz hata */ });
  }, []);

  // Ağaçtaki "Manuel Eklenen Sistemler" başlığı main'de üretiliyor
  // (manualMerge.ts) ve dili landscape okunurken sabitleniyor — dil
  // değişince o başlık eski dilde kalırdı. İlk render atlanıyor: yukarıdaki
  // efekt zaten yüklemeyi yapıyor.
  const didInitialLoadRef = useRef(false);
  useEffect(() => {
    if (!didInitialLoadRef.current) {
      didInitialLoadRef.current = true;
      return;
    }
    refresh();
  }, [language, refresh]);

  // Yenilikler penceresi: config ve sürüm ikisi de hazır olunca karar ver.
  // `whatsNewShownRef` aynı oturumda birden fazla gösterimi önler.
  const whatsNewShownRef = useRef(false);
  useEffect(() => {
    if (!config || !appVersion || whatsNewShownRef.current) return;
    whatsNewShownRef.current = true;
    if (shouldShowWhatsNew({ seenVersion: config.whatsNewSeenVersion, appVersion })) {
      setWhatsNewOpen(true);
      // Sürüm kaydı KAPANIŞTA yazılıyor (handleWhatsNewClose);
      // açılış anında kaydetmek crash/çıkış durumlarında kullanıcının
      // pencereyi hiç görmeden "görüldü" sayılmasına yol açardı.
    }
  }, [config, appVersion]);

  // Görünüm değişimi (palet ve koyu/açık). `theme-transition` sınıfı SADECE
  // kullanıcı değiştirdiğinde ve geçiş süresince ekleniyor (bkz.
  // src/ui/appearance.ts) — ilk yüklemede `src/main.tsx` aynı değerleri zaten
  // yazdı, burada yeniden yazmak görünür bir şey değiştirmiyor.
  const previousAppearanceRef = useRef<string | null>(null);
  useEffect(() => {
    if (!config?.theme) return;
    const palette = config.palette ?? DEFAULT_PALETTE;
    const key = `${palette}/${config.theme}`;
    const isSwitch = previousAppearanceRef.current !== null && previousAppearanceRef.current !== key;
    previousAppearanceRef.current = key;
    return applyAppearance(document.documentElement, palette, config.theme, isSwitch);
  }, [config?.palette, config?.theme]);

  // Sohbet okuma konforu ayarlarını CSS değişkenlerine çevirir. Neden prop
  // olarak geçirilmiyor: değerlerin ihtiyaç duyulduğu yer AxetCodeHome >
  // ChatSessionPane > ChatBubble zinciri, yani üç kat prop drilling — üstelik
  // yalnızca sınıf adı üretmek için. Tema jetonlarında zaten kullanılan
  // desenin (CSS custom property + Tailwind arbitrary value) aynısı.
  useEffect(() => {
    if (!config) return;
    const root = document.documentElement;
    // Sembolik ayarın piksel karşılığı TEK YERDE burada. Gövde ve karşılama
    // birlikte ölçekleniyor; ayrı ayrı ayarlanabilir olsalardı kullanıcı iki
    // kadranı dengelemek zorunda kalırdı.
    const fontSize = { sm: "14px", md: "15px", lg: "17px" }[config.chatFontSize];
    // Karşılama merdiveni 34/40/46'dan iki adımda 50/60/70'e çıktı (kullanıcı
    // isteği, 2026-09-07: *"bu yazı büyük olsun iyice"*, ardından 46/54/62
    // görüldükten sonra *"biraz daha büyük olsun"*). Gövde ölçeği DEĞİŞMEDİ:
    // karşılama açılış ekranının tek başlığı ve orada rakibi yok, gövde ise
    // her mesajda okunan metin — ikisini birlikte büyütmek okuma konforu
    // ayarını bozardı.
    // NOT (2026-09-29): boş ekran sadeleşti, `--chat-hero-size`ı artık hiçbir
    // şey okumuyor. Değişken Ayarlar ekranı ele alınınca kaldırılacak.
    const heroSize = { sm: "50px", md: "60px", lg: "70px" }[config.chatFontSize];
    // Mesajlar arası dikey boşluk. "Yoğun" ekrana daha çok mesaj sığdırır,
    // "rahat" uzun cevapların birbirine karışmasını önler. 32px→16px
    // (2026-09-29): cevaplar artık balonsuz, araç satırı ve cevap satırı
    // aralarında zaten ritim kuruyor; 32px konuşmayı dağıtıyordu.
    const gap = config.chatDensity === "compact" ? "12px" : "16px";
    root.style.setProperty("--chat-font-size", fontSize);
    root.style.setProperty("--chat-hero-size", heroSize);
    root.style.setProperty("--chat-message-gap", gap);
  }, [config?.chatFontSize, config?.chatDensity]);

  // Electron/Chromium'un varsayılan davranışı: bir dosya, HERHANGİ bir özel
  // sürükle-bırak işleyicisi olmayan bir alana bırakılırsa, pencere o dosyayı
  // (file:// URL'i olarak) AÇMAYA/NAVİGASYONA çalışır — bu, sohbet composer'ı
  // veya Dosya Gezgini gibi kendi `onDrop`'unu tanımlayan alanların DIŞINDA
  // bir yere yanlışlıkla bırakılan bir dosyanın tüm uygulamayı bir dosya
  // görüntüleyiciye çevirmesini önlemek için pencere seviyesinde bir güvenlik
  // ağı. `stopPropagation()` ÇAĞRILMIYOR — bu yüzden `FileExplorer.tsx`/
  // `ChatSessionPane.tsx` gibi kendi özel `onDrop`'u olan elemanlar event
  // bubble sırasında ÖNCE kendi mantıklarını çalıştırır, bu handler sadece
  // event ağacın en tepesine (window) ulaştığında son bir "varsayılanı
  // engelle" katmanı olarak devreye girer.
  useEffect(() => {
    const preventDefault = (e: DragEvent) => e.preventDefault();
    window.addEventListener("dragover", preventDefault);
    window.addEventListener("drop", preventDefault);
    return () => {
      window.removeEventListener("dragover", preventDefault);
      window.removeEventListener("drop", preventDefault);
    };
  }, []);

  const flatSystems = useMemo(() => flattenLandscape(landscape?.customers ?? []), [landscape]);

  const recentEntries = useMemo(() => {
    if (!config?.connectionHistory?.length) return [];
    const byUuid = new Map(flatSystems.map((f) => [f.service.uuid, f]));
    return config.connectionHistory
      .map((h) => {
        const flat = byUuid.get(h.uuid);
        return flat ? { ...flat, connectedAt: h.connectedAt } : null;
      })
      .filter((v): v is NonNullable<typeof v> => v !== null)
      .slice(0, 5);
  }, [config?.connectionHistory, flatSystems]);

  const lastConnectedAt = useMemo(() => {
    if (!selection || !config?.connectionHistory) return null;
    return config.connectionHistory.find((h) => h.uuid === selection.service.uuid)?.connectedAt ?? null;
  }, [selection, config?.connectionHistory]);

  useEffect(() => {
    if (flatSystems.length === 0) return;
    const generation = ++scanGenerationRef.current;
    const uniqueByUuid = new Map(flatSystems.map((f) => [f.service.uuid, f.service]));
    const services = Array.from(uniqueByUuid.values());
    let cursor = 0;

    const worker = async () => {
      while (cursor < services.length) {
        if (scanGenerationRef.current !== generation) return;
        const service = services[cursor++];
        setConnectivityBatched(service.uuid, "checking");
        try {
          const result = await window.api.checkConnectivity(service);
          if (scanGenerationRef.current !== generation) return;
          setConnectivityBatched(service.uuid, result.state);
        } catch {
          if (scanGenerationRef.current !== generation) return;
          setConnectivityBatched(service.uuid, "unknown");
        }
      }
    };

    Array.from({ length: CONNECTIVITY_SCAN_CONCURRENCY }, () => worker());
  }, [flatSystems, setConnectivityBatched]);

  useEffect(() => {
    if (!pendingSelectUuid) return;
    const match = flatSystems.find((f) => f.service.uuid === pendingSelectUuid);
    if (match) {
      setSelection(match);
      setPendingSelectUuid(null);
    }
  }, [pendingSelectUuid, flatSystems]);

  // Güncelleme durumu — `main/index.ts`'teki açılıştan 3sn sonraki otomatik
  // kontrolün (veya Ayarlar'daki "Şimdi Kontrol Et"in) sonucu buraya, tüm
  // uygulama seviyesinde tek bir yerden dinleniyor. `getLastUpdateStatus()`
  // ile mount anında son bilinen durum çekiliyor (otomatik kontrol bu
  // component mount olmadan önce bitmiş olabilir), `onUpdateStatus` ile
  // sonraki her değişiklik canlı olarak alınıyor. `SettingsModal`'ın kendi
  // ayrı (sadece o modal açıkken aktif) aynı event'i dinleyen kopyası hâlâ
  // duruyor — ikisi aynı yayını bağımsız dinliyor, çakışma yok.
  useEffect(() => {
    window.api.getLastUpdateStatus().then(setUpdateStatus);
    const unsubscribe = window.api.onUpdateStatus(setUpdateStatus);
    return unsubscribe;
  }, []);

  // SAP DEV yazma onayı: main her değişikliği (oturum açıldı/kapandı, mod
  // seçildi, istek geldi/cevaplandı/süresi doldu) tam durum olarak yayınlıyor.
  // Mount'ta bir kez çekiliyor — pencere açılmadan önce gelen istek kaybolmasın.
  useEffect(() => {
    window.api.getSapWriteState().then(setSapWriteState);
    return window.api.onSapWriteChanged((state) => {
      setSapWriteState(state);
      // Bildirim merkezi: bekleyen yazma isteği gelince bildir.
      if (state.pending.length > 0) {
        pushNotification(
          "sapWritePending",
          t("notifications.sapWritePending", { count: state.pending.length }),
          "sapLauncher",
          "sap-write-pending"
        );
      }
    });
  }, [t]);

  // `updateStatus.phase`'e göre modal modu türetiliyor — kullanıcı "Daha
  // Sonra" dediyse (`dismissedUpdateVersion`) AYNI sürüm için modal bir daha
  // açılmıyor (indirme/kurulum arka planda tetiklenmeden sessizce beklemede
  // kalır, kullanıcı istediğinde Ayarlar'dan elle indirebilir); farklı/daha
  // yeni bir sürüm bulunursa (ör. bir sonraki açılışta) tekrar sorulur.
  // Ayarlar penceresi açıkken bu global modal bilerek gösterilmiyor —
  // `SettingsModal` zaten aynı durumu kendi içinde (İndir/Yeniden Başlat
  // butonlarıyla) gösteriyor, iki ayrı UI'ın üst üste binmesini önlüyoruz.
  useEffect(() => {
    if (settingsOpen) {
      setUpdatePromptMode("hidden");
      return;
    }
    if (updateStatus.phase === "available") {
      if (updateStatus.version && updateStatus.version === dismissedUpdateVersion) return;
      setUpdatePromptMode("prompt");
    } else if (updateStatus.phase === "downloading" || updateStatus.phase === "downloaded") {
      setUpdatePromptMode("progress");
    } else if (updateStatus.phase === "error") {
      setUpdatePromptMode((prev) => (prev === "progress" ? "progress" : "hidden"));
    } else {
      setUpdatePromptMode("hidden");
    }
  }, [updateStatus, dismissedUpdateVersion, settingsOpen]);

  // Kullanıcı "İndir ve Kur"a bastıktan sonra kalan her şey OTOMATİK:
  // indirme ilerlemesi bu efekt DEĞİL `updateStatus` event akışı ile
  // güncelleniyor, "downloaded" fazına ulaşıldığında burada kısa bir
  // gecikmeyle (kullanıcının "indirildi" mesajını görebilmesi için)
  // `installUpdate()` (quitAndInstall) otomatik çağrılıyor — ikinci bir
  // onay istenmiyor, bu tam olarak kullanıcının istediği "kendi otomatik
  // yapsın" akışı.
  useEffect(() => {
    if (updateStatus.phase !== "downloaded") return;
    const timer = window.setTimeout(() => {
      window.api.installUpdate();
    }, 2500);
    return () => window.clearTimeout(timer);
  }, [updateStatus.phase, updateStatus.version]);

  const handleAcceptUpdate = () => {
    setUpdatePromptMode("progress");
    window.api.downloadUpdate();
  };

  const handleDismissUpdate = () => {
    setDismissedUpdateVersion(updateStatus.version ?? null);
    setUpdatePromptMode("hidden");
  };

  const handleSelect = (path: string[], service: SapService, itemUuid: string) => {
    setSelection({ path, service, itemUuid });
  };

  // Başlık çubuğundaki aktif bağlam rozetine tıklandığında: SAP Launcher'a
  // geç ve bağlı sistemi seç. `pendingSelectUuid` yolu kullanılıyor çünkü
  // rozet yalnızca uuid'yi biliyor — ağaçtaki karşılığını (yol + service)
  // zaten var olan efekt buluyor.
  const handleShowActiveSystem = useCallback((uuid: string) => {
    setActivity("sapLauncher");
    setPendingSelectUuid(uuid);
  }, []);

  // Çoklu sistem: çipe tık odağı taşır (yeni sohbet/bölme o sistemde açılır).
  const handleFocusSap = useCallback((uuid: string) => {
    window.api.focusSapSystem(uuid).catch(() => {
      // odak değişmezse eski çip işaretli kalır
    });
  }, []);

  // Yalnız o sistem kesilir; ötekiler bağlı kalır.
  const handleClearActiveSap = useCallback((uuid: string) => {
    window.api.clearActiveSapContext(uuid).catch(() => {
      // bağlam yayını zaten main'den geliyor; temizleme başarısızsa rozet kalır
    });
  }, []);

  // axet.code ana ekranındaki (AxetCodeHome) "Son Bağlanılanlar" dashboard
  // kartından tek tıkla SAP Launcher'a geçip doğrudan kimlik bilgisi
  // penceresini açar — kullanıcı iki ayrı aktivite arasında elle gezip
  // sistemi tekrar aramak zorunda kalmaz.
  const handleQuickConnectSap = useCallback(
    (path: string[], service: SapService, itemUuid: string) => {
      setActivity("sapLauncher");
      setSelection({ path, service, itemUuid });
      beginConnect({ path, service, itemUuid });
    },
    [config?.systemTiers]
  );

  // Seçili sistem değiştiğinde Dosya Gezgini'nin göstereceği kök klasörü
  // (o sistem için proje klasörü) yeniden hesapla — henüz bağlanılmamışsa
  // bu klasör diskte yoktur, FileExplorer bunu kendi içinde uygun bir
  // mesajla gösterir. Açık dosya sekmeleri de sistem değişince temizlenir.
  useEffect(() => {
    setOpenFiles([]);
    setActiveFilePath(null);
    setLeftPanelMode("systems");
    if (!selection) {
      setProjectDir(null);
      return;
    }
    let cancelled = false;
    window.api.resolveProjectDir(selection.path, selection.service).then((dir) => {
      if (!cancelled) setProjectDir(dir);
    });
    return () => {
      cancelled = true;
    };
  }, [selection?.itemUuid]);

  // Gezginde yeni bir kök klasör seçildiğinde: yetenekleri oraya kur ve klasörü
  // ajanın çalışma klasörü yap. Kurulum ÖNCE bitmeli — sohbet klasöre taşınınca
  // ajan oradaki `.claude/skills`i okuyor, sonradan kurulan yeteneği görmüyor.
  const handleExplorerRootPicked = useCallback(
    async (dir: string) => {
      const res = await window.api.adoptWorkDir(dir, selection?.service.uuid ?? null);
      if (!res.ok || !res.dir) {
        pushToast("error", t("workDir.failed", { message: res.error ?? "" }));
        return;
      }
      const lines = [
        t("workDir.adopted", { dir: res.dir }),
        t("workDir.skills", { count: String(res.installed ?? 0) })
      ];
      if (res.blockedByTier && res.blockedByTier.length > 0) {
        lines.push(t("workDir.blockedByTier", { names: res.blockedByTier.join(", ") }));
      }
      setWorkDirRequest({ dir: res.dir, notice: lines.join("\n\n"), nonce: Date.now() });
    },
    [selection?.service.uuid, t]
  );

  const handleOpenFile = useCallback((entry: FsEntry) => {
    setOpenFiles((prev) =>
      prev.some((f) => f.path === entry.path) ? prev : [...prev, { path: entry.path, name: entry.name }]
    );
    setActiveFilePath(entry.path);
  }, []);

  const handleCloseFileTab = useCallback((filePath: string) => {
    setOpenFiles((prev) => {
      const next = prev.filter((f) => f.path !== filePath);
      setActiveFilePath((current) => {
        if (current !== filePath) return current;
        return next.length > 0 ? next[next.length - 1].path : null;
      });
      return next;
    });
  }, []);

  const handleImportComplete = useCallback(
    (result: { ok: boolean; imported?: number; skippedDirs?: string[]; error?: string }) => {
      if (!result.ok) {
        pushToast("error", t("app.fileImportFailed", { error: result.error ?? t("common.unknownError") }));
        return;
      }
      const imported = result.imported ?? 0;
      const skipped = result.skippedDirs?.length ?? 0;
      if (imported === 0 && skipped === 0) return;
      const skippedNote = skipped > 0 ? t("app.skippedFoldersNote", { count: skipped }) : "";
      pushToast("success", t("app.filesImported", { count: imported, note: skippedNote }));
    },
    [t]
  );

  const handleCheck = useCallback(async (service: SapService) => {
    setConnectivity((prev) => ({ ...prev, [service.uuid]: "checking" }));
    const result = await window.api.checkConnectivity(service);
    setConnectivity((prev) => ({ ...prev, [service.uuid]: result.state }));
  }, []);

  /**
   * Bağlantının İLK adımı. Sistem işaretsizse (kullanıcı DEV/QA/PRD demediyse)
   * önce önem derecesi soruluyor, sonra kimlik penceresi açılıyor.
   *
   * Neden kimlikten ÖNCE: yazma kapısı `.conn_adt`'a bağlanırken yazılıyor ve
   * hangi ADT motorunun (yazan / salt okunur) kurulacağı da o anda seçiliyor.
   * Bağlandıktan sonra sorsaydık ilk bağlantı her zaman salt okunur kurulurdu.
   * Şifreyi soru boyunca state'te bekletmemek de ikinci sebep.
   *
   * `guessTier` burada KULLANILMIYOR: addan tahmin rozette görünüyor ama
   * launcher yalnızca `systemTiers`'a bakıyor. Tahmin edilmiş bir DEV'i
   * "işaretli" saymak, kullanıcının hiç onaylamadığı bir yazma iznini açardı.
   */
  function beginConnect(sel: Selection) {
    setConnectError(null);
    if (config && !config.systemTiers?.[sel.service.uuid]) {
      setTierPromptTarget(sel);
      return;
    }
    setCredentialsTarget(sel);
  }

  const handleOpenConnect = (sel: Selection) => {
    beginConnect(sel);
  };

  const handleTierChosen = async (tier: SystemTier) => {
    const sel = tierPromptTarget;
    setTierPromptTarget(null);
    if (!sel) return;
    try {
      await handleSetTier(sel.service, tier);
    } catch (err) {
      // Kaydedilemezse bağlantı işaretsiz (salt okunur) kurulur — yanlış yön
      // değil, güvenli yön. Kullanıcı neden yazamadığını buradan öğreniyor.
      pushToast("error", t("tierPrompt.saveFailed", { message: (err as Error).message }));
    }
    setCredentialsTarget(sel);
  };

  const handleTierSkipped = () => {
    const sel = tierPromptTarget;
    setTierPromptTarget(null);
    if (sel) setCredentialsTarget(sel);
  };

  // Terminal yalnız Terminal modunda (2026-09-29, spec §1). Sohbet ekranında
  // terminal yok (2026-09-05 kararı), Logon'un alttaki paneli de kalktı.
  //
  // Uygulama Bağlantıları — "AXET Projesi Seç": `axet-code` etkileşimli
  // açılınca Connector/MCP araçlarının istediği proje seçim ekranını
  // gösteriyor. Terminal moduna geçip sağlayıcıya bir AXET bölmesi açtırıyoruz;
  // hangi alana ve hangi klasörde açılacağına sağlayıcı karar veriyor.
  const handleOpenProjectTerminal = useCallback(() => {
    setActivity("terminal");
    setProjectTerminalRequest((n) => n + 1);
  }, []);

  // Ajan bildirimine tıklanınca (spec 2026-10-17 ajan-alani §9).
  const handleShowAgents = useCallback(() => setActivity("terminal"), []);

  /**
   * Rol henüz seçilmemişse bağlantıyı DURDURUP rol ekranını açar.
   *
   * Sıra önemli: skill kurulumu `connect` içinde yapılıyor, yani rol
   * bağlantıdan ÖNCE bilinmek zorunda. Sonradan sorsaydık ilk bağlantı
   * varsayılan profille kurulur, kullanıcının seçimi bir sonraki bağlantıya
   * kadar hiçbir şeyi değiştirmezdi.
   */
  const handleCredentialsSubmit = async (
    username: string,
    password: string,
    client: string,
    language: string,
    target: SapConnectTarget = "chat"
  ) => {
    if (!credentialsTarget) return;
    connectTargetRef.current = target;
    if (config && config.skillProfile === null) {
      setPendingConnect({ username, password, client, language });
      return;
    }
    await runConnect(username, password, client, language);
  };

  /**
   * Rol kapısı: config okundu ve içinde rol YOKSA açık.
   *
   * Kullanıcı (2026-09-08): *"uygulama kurulduktan sonra açılır açılmaz
   * danışmanlık statüsünü sorsun zorunlu"* ve *"ilk açıldığında sorsun hiç
   * seçilmediyse"*. Yani tetikleyici bağlantı değil, uygulamanın kendisi:
   * kuran ama henüz hiçbir sisteme bağlanmamış kullanıcı da rolünü seçmiş
   * oluyor, ve bu rol o andan itibaren BÜTÜN SAP sistemleri için geçerli
   * (rol tek bir küresel ayar, her proje klasörüne o kuruluyor).
   *
   * `config === null` iken açılmıyor: ayar dosyası daha okunmadan pencere
   * açsaydık, rolü zaten seçmiş kullanıcıya her açılışta bir kez sorardı.
   */
  const roleGateOpen = config !== null && config.skillProfile === null;

  const handleRoleConfirm = async (profile: SkillProfile, noticeAccepted: boolean) => {
    const creds = pendingConnect;
    setPendingConnect(null);
    try {
      const next = await window.api.saveConfig({
        skillProfile: profile,
        // Onay yalnızca gerçekten soruldu ise damgalanıyor: sorulmadan
        // yazılan bir "kabul edildi" kaydı, kullanıcının görmediği bir metni
        // onaylamış gibi göstermek olurdu.
        ...(noticeAccepted ? { skillNoticeAcceptedAt: new Date().toISOString() } : {})
      });
      setConfig(next);
    } catch {
      // Ayar yazılamazsa bağlantıyı yine de kuruyoruz; kurulum en dar
      // profille (modül danışmanı) yapılır, veri kaybı yok.
    }
    // Rol yokken bir bağlantı beklemeye alınmışsa kaldığı yerden sürüyor.
    // Açılış kapısında böyle bir bekleyen yok; o durumda pencere kapanır ve
    // kullanıcı normal ekrana düşer.
    if (creds) await runConnect(creds.username, creds.password, creds.client, creds.language);
  };

  const runConnect = async (username: string, password: string, client: string, language?: string) => {
    if (!credentialsTarget) return;
    setConnecting(true);
    setConnectError(null);
    try {
      const result = await window.api.connect({
        customerPath: credentialsTarget.path,
        service: credentialsTarget.service,
        credentials: { username, password, client, language }
      });
      if (result.ok) {
        pushToast(result.agentAccess?.ok === false ? "warning" : "success", result.message);
        const title = `${credentialsTarget.path[credentialsTarget.path.length - 1] ?? credentialsTarget.service.name} · ${credentialsTarget.service.systemId || credentialsTarget.service.name}`;
        setCredentialsTarget(null);
        // Sohbetin ilk balonu. Bunu BURADA üretmemizin sebebi: bağlantının
        // doğrulanıp doğrulanmadığını launcher zaten biliyor. Eskiden sohbet
        // bomboş açılıyordu, kullanıcı "bu sisteme bağlı mısın" diye sormak
        // zorunda kalıyor, ajan da sıfırdan komut çalıştırıp durumu kendi
        // keşfediyordu — bir tur jeton, birkaç saniye ve tahmine dayalı bir
        // cevap. Buradaki metin ölçüm değil, olgu.
        //
        // `ok: true` + `verified: false` GERÇEK bir durum (SAML kurulumu
        // gerektiren sistemler, RFC bridge ayakta ama doğrulanmamış) — o
        // yüzden karşılama iki ayrı hâl biliyor. Sebebi ve sıradaki adımı
        // yeniden yazmıyoruz: `result.message` zaten launcher'ın dile
        // duyarlı, duruma özel açıklaması (bkz. `connectMsg`).
        const svc = credentialsTarget.service;
        const systemLabel = `${svc.name}${svc.systemId ? ` · ${svc.systemId}` : ""}`;
        // 8787 açılmadıysa "bağlıyım" demiyor: SAP'ye ulaşıldı ama ajan ulaşamıyor.
        const noAgent = result.verified && result.agentAccess?.ok === false;
        const notice = [
          noAgent
            ? t("connectNotice.verifiedNoAgent", { system: systemLabel })
            : result.verified
              ? t("connectNotice.verified", { system: systemLabel })
              : t("connectNotice.unverified", { system: systemLabel }),
          t("connectNotice.identity", { client: result.effectiveClient || client, user: username }),
          "",
          result.message,
          "",
          result.verified && !noAgent ? t("connectNotice.whatNext") : t("connectNotice.whatNextUnverified")
        ].join("\n");
        // Nerede açılacağı Bağlan düğmesinde seçildi (2026-10-19; varsayılan
        // ayardan, o da varsayılan olarak Sohbet). Sohbet: bu bağlantının
        // proje klasörüne bağlı boş bir sohbet. Ajan/kabuk: Ajanlar ekranında
        // o sisteme bağlı alanda bölme (TeamTabs "SAP'ye bağla" ile aynı bağ);
        // bölme bağlantının klasöründe açıldığı için .conn_adt, sap-context.md
        // ve QA/PRD salt okunur kuralı sohbettekiyle aynı. `nonce` şart — aynı
        // sisteme arka arkaya bağlanmak da yeni bir sohbet/bölme açmalı.
        const target = connectTargetRef.current;
        connectTargetRef.current = "chat";
        if (target === "chat") {
          setSapChatRequest({ projectDir: result.projectDir, label: title, notice, nonce: Date.now() });
          setActivity("axetCode");
        } else {
          setSapPaneRequest({
            nonce: Date.now(),
            projectDir: result.projectDir,
            sap: { uuid: svc.uuid, label: svc.systemId || svc.name },
            kind: target === "agent" ? "agent" : "shell"
          });
          setActivity("terminal");
        }
        try {
          const cfg = await window.api.getConfig();
          setConfig(cfg);
        } catch {
          // config yeniden yüklenemezse "Son Bağlanılanlar" bir sonraki refresh'te güncellenir, kritik değil
        }
      } else {
        setConnectError(result.message);
        if (result.certPrompt) {
          setCertPrompt({ prompt: result.certPrompt, username, password, client, language });
        }
      }
    } catch (err) {
      setConnectError((err as Error).message);
    } finally {
      setConnecting(false);
    }
  };

  // Sertifika onayı. Kaydedilen parmak izi ana sürecin ölçtüğü değer; eşleşmezse
  // (ör. arada başka bir bağlanma denemesi yeni bir ölçüm getirdiyse) kayıt
  // yapılmıyor ve kullanıcıdan yeniden bağlanması isteniyor.
  const handleCertTrust = async () => {
    if (!certPrompt) return;
    setCertApproving(true);
    try {
      const saved = await window.api.approveCertificate(certPrompt.prompt.key, certPrompt.prompt.fingerprint);
      const creds = certPrompt;
      setCertPrompt(null);
      if (!saved) {
        setConnectError(t("certTrust.approveFailed"));
        return;
      }
      await runConnect(creds.username, creds.password, creds.client, creds.language);
    } catch (err) {
      setCertPrompt(null);
      setConnectError((err as Error).message);
    } finally {
      setCertApproving(false);
    }
  };

  // `silent`: Ayarlar'ın ara kayıtları (güncelleme kontrolünden önce
  // `autoCheckUpdates`) bildirim çıkarmıyor — kullanıcı Kaydet'e basmadı,
  // "Ayarlar kaydedildi" formdaki öteki düzenlemeleri de kaydedilmiş sandırırdı.
  const handleSaveConfig = async (partial: Partial<AppConfig>, options?: { silent?: boolean }) => {
    try {
      const next = await window.api.saveConfig(partial);
      setConfig(next);
      if (!options?.silent) pushToast("success", t("app.settingsSaved"));
    } catch (err) {
      pushToast("error", t("app.settingsSaveFailed", { message: (err as Error).message }));
    }
  };

  const handleDeleteManual = (service: SapService) => {
    setDeleteTarget(service);
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    await window.api.removeManualSystem(deleteTarget.uuid);
    pushToast("success", t("app.systemDeleted"));
    setSelection(null);
    setDeleteTarget(null);
    refresh();
  };

  const handleEditManual = (service: SapService) => {
    setEditingSystem({
      id: service.uuid,
      name: service.name,
      systemId: service.systemId,
      type: service.type === "BTP/CLOUD" ? "cloud" : "onprem",
      host: service.host,
      diagPort: service.port,
      adtUrl: service.manualAdtUrl ?? null
    });
    setAddSystemOpen(true);
  };

  const handleToggleTheme = async () => {
    const nextTheme: AppTheme = config?.theme === "light" ? "dark" : "light";
    const next = await window.api.saveConfig({ theme: nextTheme });
    setConfig(next);
  };

  const handleToggleLanguage = async () => {
    const nextLanguage = language === "tr" ? "en" : "tr";
    const next = await window.api.saveConfig({ language: nextLanguage });
    setConfig(next);
  };

  // Kenar çubuğunun genişliği ve daraltması config'te duruyor; bileşen
  // değer değişince bir kez haber veriyor, burada doğrudan yazılıyor.
  const sidebarWidth = config?.sidebarWidth ?? SIDEBAR_DEFAULT_WIDTH;
  const sidebarCollapsed = config?.sidebarCollapsed ?? false;

  // Yazma reddedilirse bildirim çıkıyor: yoksa işlenmemiş bir reddetme olur,
  // kenar çubuğu sürüklenen genişliği gösterirken diskte eskisi kalırdı ve
  // kullanıcı bunu bir sonraki açılışta fark ederdi. `pushToast` yalnızca
  // setter kullanıyor, bağımlılık olmasına gerek yok.
  const saveSidebarConfig = useCallback(
    async (partial: Partial<AppConfig>) => {
      try {
        setConfig(await window.api.saveConfig(partial));
      } catch (err) {
        pushToast("error", t("app.settingsSaveFailed", { message: (err as Error).message }));
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [t]
  );

  const handleSidebarWidthCommit = useCallback(
    (width: number) => saveSidebarConfig({ sidebarWidth: width }),
    [saveSidebarConfig]
  );

  const handleSidebarCollapsedChange = useCallback(
    (collapsed: boolean) => saveSidebarConfig({ sidebarCollapsed: collapsed }),
    [saveSidebarConfig]
  );

  useShellShortcuts({
    listMode,
    sidebarCollapsed,
    onModeChange: setActivity,
    onExpandSidebar: () => handleSidebarCollapsedChange(false),
    onOpenPalette: () => setPaletteOpen(true),
    onOpenShortcuts: () => setShortcutsOpen(true)
  });

  const handleSetTier = async (service: SapService, tier: SystemTier | null) => {
    const next = await window.api.setSystemTier(service.uuid, tier);
    setConfig(next);
  };

  const handleExportManualSystems = async () => {
    const result = await window.api.exportManualSystems();
    if (result.canceled) return;
    if (result.ok) {
      pushToast("success", t("app.manualExported", { path: result.filePath ?? "" }));
    } else {
      pushToast("error", result.error ?? t("app.exportFailed"));
    }
  };

  const handleImportManualSystems = async () => {
    const result = await window.api.importManualSystems();
    if (result.canceled) return;
    if (result.ok) {
      pushToast(
        "success",
        t("app.manualImported", {
          imported: result.imported ?? 0,
          skipped: result.skipped ?? 0,
          total: result.total ?? 0
        })
      );
      refresh();
    } else {
      pushToast("error", result.error ?? t("app.importFailed"));
    }
  };

  const noLandscapeFile = landscape && landscape.customers.length === 0;

  return (
    <LanguageProvider language={language}>
      <DocFilesProvider>
      <ChatStoreProvider pushToast={pushToast}>
      <AppsProvider>
      <ScriptStoreProvider>
      <TerminalStoreProvider
        config={config}
        visible={activity === "terminal"}
        projectRequest={projectTerminalRequest}
        sapPaneRequest={sapPaneRequest}
        pushToast={pushToast}
        onConfigSaved={setConfig}
      >
        <AgentStatusProvider>
        <FlowProvider>
        <AgentOpenListener onShow={handleShowAgents} />
        <AgentNotifier
          enabled={config?.agentNotifications !== false}
          agentsVisible={activity === "terminal"}
          pushToast={pushToast}
          onShow={handleShowAgents}
        />
        <TeamLeadListener />
        <div className="flex h-screen flex-col overflow-hidden">
        <TitleBar
          context={activeContext}
          onShowSystem={handleShowActiveSystem}
          onClearSap={handleClearActiveSap}
          onFocusSap={handleFocusSap}
        />
        <div className="flex min-h-0 flex-1 overflow-hidden">
        <Sidebar
            mode={listMode}
            readinessOpen={activity === "readiness" || activity === "dashboard"}
            onModeChange={setActivity}
            footer={{
              dashboardOpen: activity === "dashboard",
              onOpenDashboard: () => setActivity("dashboard"),
              readinessOpen: activity === "readiness",
              readinessFault,
              onOpenReadiness: () => setActivity("readiness"),
              connectorCount: Object.values(config?.connectorEnabled ?? {}).filter(Boolean).length,
              onOpenConnections: () => setConnectionsOpen(true),
              theme: config?.theme ?? "dark",
              language: language.toUpperCase(),
              onToggleTheme: handleToggleTheme,
              onToggleLanguage: handleToggleLanguage,
              onOpenSettings: () => setSettingsOpen(true)
            }}
            width={sidebarWidth}
            collapsed={sidebarCollapsed}
            onWidthCommit={handleSidebarWidthCommit}
            onCollapsedChange={handleSidebarCollapsedChange}
            // Sohbet ekranındayken satır noktaları zaten görünüyor; sekmede
            // ikinci bir nokta yalnızca başka moddayken anlam taşıyor.
            modeBadges={{
              ...(activity === "axetCode" ? {} : { axetCode: <ChatModeBadge /> }),
              ...(activity === "terminal" ? {} : { terminal: <AgentsModeBadge /> })
            }}
            notificationBell={<NotificationPanel onNavigate={setActivity} />}
          >
            {listMode === "axetCode" ? (
              <ChatSidebar
                recentEntries={recentEntries}
                connectivity={connectivity}
                tierOverrides={config?.systemTiers ?? {}}
                activeSap={activeContext.sap}
                activeSystems={activeContext.systems}
                onOpenSapLauncher={() => setActivity("sapLauncher")}
                onQuickConnectSap={handleQuickConnectSap}
              />
            ) : listMode === "sapLauncher" ? (
              <LogonSidebar
                mode={leftPanelMode}
                onModeChange={setLeftPanelMode}
                files={
                  selection && projectDir
                    ? {
                        rootDir: projectDir,
                        rootLabel: selection.service.systemId || selection.service.name,
                        selectedPath: activeFilePath,
                        onSelectFile: handleOpenFile,
                        onImportComplete: handleImportComplete,
                        onRootPicked: handleExplorerRootPicked
                      }
                    : null
                }
                loading={loading && !landscape}
                customers={landscape?.customers ?? []}
                recentEntries={recentEntries}
                selectedUuid={selection?.itemUuid ?? null}
                connectivity={connectivity}
                tierOverrides={config?.systemTiers ?? {}}
                onSelect={handleSelect}
                onAddSystem={() => setAddSystemOpen(true)}
                onRefreshFromSapLogon={() => refreshWithToast("app.refreshedFromSapLogon")}
                onReloadList={() => refreshWithToast("app.listReloaded")}
              />
            ) : listMode === "apps" ? (
              <AppsSidebar onShowCatalog={() => setActivity("apps")} />
            ) : listMode === "sapGuiScripting" ? (
              <Suspense fallback={null}><ScriptSidebar /></Suspense>
            ) : (
              <FlowSidebar />
            )}
          </Sidebar>
        {/* `relative`: DocTabsViewer `absolute inset-0` ile bu kabı kaplar */}
        <div className="relative flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* axet.code HER ZAMAN mount — gizlenirken CSS ile gizleniyor, koşullu
            render EDİLMİYOR (kullanıcı isteği, 2026-09-04: *"eğer açıksa ve
            herhangi bir sohbet devam ediyosa ekran değiştiğinde de sabit
            kalsın"*). Koşullu render'da başka bir sekmeye geçmek bileşeni
            unmount ediyordu ve bu üç şeyi birden götürüyordu: açık sohbetin
            seçimi, henüz diske yazılmamış (600ms debounce) son değişiklikler,
            ve AKAN bir cevap — main process'teki `axet-code` çalışmaya devam
            edip cevabı ölü bir bileşene teslim ediyordu. Mount'u korumak
            üçünü de tek hamlede çözüyor; bedeli yok, çünkü burada webview yok.
            KALIYOR.
            Ek fayda: model listesi/sohbet geçmişi her sekme geçişinde değil
            uygulama ömründe bir kez yükleniyor. */}
        {/* Sohbet ve Ajanlar TEK ekran (spec 2026-10-18 ajanlar-yeniden §2a): üst
            şerit ortak, Sohbet orta sekmelerden biri. Kap iki modda da takılı;
            içindeki Sohbet bileşeni ve TerminalMode da HER ZAMAN takılı (akan
            cevap, taslak, pty'ler ve xterm tamponları yaşıyor), yalnız
            görünürlükleri sekmeye bağlı. Terminal'in görünürlüğü sağlayıcıya
            `visible` ile ayrıca söyleniyor; gizliyken gelen çıktı alanı
            "okunmadı" yapıyor. */}
        {/* Belge sekmeleri (Sohbet/Ajanlar modu): DocFilesContext'ten açık belge
            varsa bu katman içeriği tamamen kaplar; altındaki AgentsScreen
            mount'lu kalıyor (akan cevap, pty'ler). */}
        <DocTabsViewer visible={activity === "axetCode" || activity === "terminal"} />
        <div className={activity === "axetCode" || activity === "terminal" ? "flex min-h-0 flex-1 flex-col overflow-hidden" : "hidden"}>
          <AgentsScreen
            chatActive={activity === "axetCode"}
            onShowAgents={() => setActivity("terminal")}
            activeSap={activeContext.sap}
            chat={
              <AxetCodeHome
                active={activity === "axetCode"}
                config={config}
                pushToast={pushToast}
                recentEntries={recentEntries}
                sapChatRequest={sapChatRequest}
                workDirRequest={workDirRequest}
                activeSap={activeContext.sap}
                activeSystems={activeContext.systems}
                onOpenShortcuts={() => setShortcutsOpen(true)}
                onSwitchToChat={() => setActivity("axetCode")}
              />
            }
          />
        </div>
        {activity === "axetCode" || activity === "terminal" ? null : activity === "dashboard" ? (
          <DashboardScreen
            sapWriteState={sapWriteState}
            activeSystems={activeContext.systems ?? (activeContext.sap ? [activeContext.sap] : [])}
            onGoToMode={setActivity}
          />
        ) : activity === "apps" ? (
          <AppsScreen
            active={activity === "apps"}
            systems={activeContext.systems ?? (activeContext.sap ? [activeContext.sap] : [])}
            focusedSap={activeContext.sap}
            workspaceDir={config?.axetWorkspaceDir ?? ""}
            onOpenChat={() => setActivity("axetCode")}
          />
        ) : activity === "sapGuiScripting" ? (
          <Suspense fallback={null}><SapGuiScriptingHome activeSap={activeContext.sap} /></Suspense>
        ) : activity === "readiness" ? (
          // Yetenek profili burada FORM DEĞİL, doğrudan kaydediliyor: bu ekranın
          // "Kaydet" düğmesi yok ve olmamalı — üç bölümün ikisi (teşhis,
          // yetenek listesi) zaten anlık, üçüncüsü (reçete) kendi düğmesini
          // taşıyor. Ekranın tepesine ortak bir kaydet koymak, bir bölümü
          // kaydedince diğer ikisinin de kaydedildiği izlenimini verirdi.
          <ReadinessHome
            projectDir={projectDir}
            // Yalnızca GÖSTERİM: rol ilk açılıştaki kapıda seçildi ve
            // değişmiyor, bu yüzden buraya bir "değiştir" sözü inmiyor.
            skillProfile={config?.skillProfile ?? null}
            onDoctorReport={handleDoctorReport}
            config={config}
            everConnected={(config?.connectionHistory?.length ?? 0) > 0}
            onOpenSettings={(section) => {
              setSettingsSection(section);
              setSettingsOpen(true);
            }}
            onOpenRoleModal={() => {
              // Hazırlık kartından "Şimdi yap" → gerçek RoleModal'ı aç.
              // roleGateOpen zaten skillProfile===null ise otomatik açık;
              // dolu ise forceRoleModalOpen ile zorla açıyoruz.
              setForceRoleModalOpen(true);
            }}
            onGoToLogon={() => setActivity("sapLauncher")}
          />
        ) : (
          <>
        <div className="flex min-h-0 flex-1 overflow-hidden">
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
                {openFiles.length > 0 && (
                  <FileTabs
                    files={openFiles}
                    activeFilePath={activeFilePath}
                    onSelect={setActiveFilePath}
                    onClose={handleCloseFileTab}
                    systemTabLabel={t("app.systemDetailTab")}
                    onBackToSystem={() => setActiveFilePath(null)}
                  />
                )}
                <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
                  {activeFilePath ? (
                    <FileViewer
                      path={activeFilePath}
                      name={openFiles.find((f) => f.path === activeFilePath)?.name ?? ""}
                    />
                  ) : (
                    <SystemPanel
                      selection={selection}
                      connectivity={connectivity}
                      tierOverrides={config?.systemTiers ?? {}}
                      lastConnectedAt={lastConnectedAt}
                      onCheck={handleCheck}
                      onConnect={handleOpenConnect}
                      onEditManual={handleEditManual}
                      onDeleteManual={handleDeleteManual}
                      onSetTier={handleSetTier}
                      listEmpty={!!noLandscapeFile}
                      emptyHint={
                        noLandscapeFile ? t("app.noLandscapeFile", { file: landscape?.sourceFile ?? "" }) : undefined
                      }
                      onAddSystem={() => setAddSystemOpen(true)}
                    />
                  )}
                </div>
              </main>
          </div>
        </div>
          </>
        )}
        </div>
        </div>

        <SettingsModal
          open={settingsOpen}
          onClose={() => {
            setSettingsOpen(false);
            // Kapandıktan sonra sıfırla — aksi takdirde sonraki açılış
            // önceki bölümde açılır (kullanıcı "Genel"e gelmeyi bekler).
            setSettingsSection(undefined);
          }}
          config={config}
          onSave={handleSaveConfig}
          onExportManualSystems={handleExportManualSystems}
          onImportManualSystems={handleImportManualSystems}
          onReportProblem={() => {
            setSettingsOpen(false);
            setSupportOpen(true);
          }}
          initialSection={settingsSection}
        />

        <AppConnectionsModal
          open={connectionsOpen}
          projectDir={projectDir}
          // Modal kapanırken config yeniden okunuyor: bağlan/kes main
          // process'te kaydediliyor, App.tsx'in kopyası bunu bilmiyor —
          // yoksa kenar çubuğundaki nokta bir sonraki açılışa kadar bayat
          // kalırdı.
          onClose={() => {
            setConnectionsOpen(false);
            window.api.getConfig().then(setConfig);
          }}
          onOpenProjectTerminal={handleOpenProjectTerminal}
        />

        <AddSystemModal
          open={addSystemOpen}
          editing={editingSystem}
          onClose={() => {
            setAddSystemOpen(false);
            setEditingSystem(null);
          }}
          onAdded={(id) => {
            pushToast("success", editingSystem ? t("app.systemUpdated") : t("app.systemAdded"));
            setEditingSystem(null);
            if (id) setPendingSelectUuid(id);
            refresh();
          }}
        />

        <ConfirmDialog
          open={deleteTarget !== null}
          title={t("app.deleteSystemTitle")}
          message={
            deleteTarget
              ? t("app.deleteSystemMessage", { name: deleteTarget.name, systemId: deleteTarget.systemId })
              : ""
          }
          confirmLabel={t("common.delete")}
          onConfirm={handleConfirmDelete}
          onCancel={() => setDeleteTarget(null)}
        />

        <CredentialsModal
          open={credentialsTarget !== null}
          service={credentialsTarget?.service ?? null}
          connecting={connecting}
          errorMessage={connectError}
          onClose={() => {
            setCredentialsTarget(null);
            setCertPrompt(null);
          }}
          onSubmit={handleCredentialsSubmit}
          openPreference={config?.sapConnectOpen ?? "chat"}
          loadDefaults={(uuid) => window.api.getCredentialDefaults(uuid)}
        />

        <CertTrustDialog
          prompt={credentialsTarget ? certPrompt?.prompt ?? null : null}
          busy={certApproving || connecting}
          onTrust={() => void handleCertTrust()}
          onCancel={() => setCertPrompt(null)}
        />

        <TierPromptModal
          open={tierPromptTarget !== null}
          systemLabel={
            tierPromptTarget
              ? `${tierPromptTarget.service.name}${tierPromptTarget.service.systemId ? ` · ${tierPromptTarget.service.systemId}` : ""}`
              : ""
          }
          guess={tierPromptTarget ? guessTier(tierPromptTarget.service) : null}
          onChoose={(tier) => void handleTierChosen(tier)}
          onSkip={handleTierSkipped}
        />

        <RoleModal
          open={roleGateOpen || forceRoleModalOpen}
          tier={
            credentialsTarget ? (config?.systemTiers?.[credentialsTarget.service.uuid] ?? null) : null
          }
          systemLabel={
            credentialsTarget
              ? `${credentialsTarget.service.name}${credentialsTarget.service.systemId ? ` · ${credentialsTarget.service.systemId}` : ""}`
              : undefined
          }
          onConfirm={(profile, noticeAccepted) => {
            setForceRoleModalOpen(false);
            void handleRoleConfirm(profile, noticeAccepted);
          }}
        />

        <UpdatePromptModal
          mode={updatePromptMode}
          status={updateStatus}
          onAccept={handleAcceptUpdate}
          onDismiss={handleDismissUpdate}
        />

        <AppCommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          systems={flatSystems}
          setActivity={setActivity}
          onSelectSystem={setPendingSelectUuid}
          onOpenSettings={() => setSettingsOpen(true)}
          onReportProblem={() => setSupportOpen(true)}
          onToggleTheme={handleToggleTheme}
          onToggleLanguage={handleToggleLanguage}
          onOpenShortcuts={() => setShortcutsOpen(true)}
          onOpenWhatsNew={() => setWhatsNewOpen(true)}
        />

        {/* İş C — klavye kısayolları penceresi */}
        <ShortcutsModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />

        {/* İş 2 — yenilikler penceresi */}
        <WhatsNewModal
          open={whatsNewOpen}
          onClose={buildWhatsNewCloseHandler({
            appVersion,
            close: () => setWhatsNewOpen(false),
            saveConfig: (cfg) => { void window.api.saveConfig(cfg); }
          })}
          appVersion={appVersion}
        />

        <SupportDialogHost
          open={supportOpen}
          onClose={() => setSupportOpen(false)}
          onDone={(r) => pushToast("success", supportDoneMessage(t, r))}
        />

        <SapWriteGate
          state={sapWriteState}
          onSetMode={window.api.setSapWriteMode}
          onRespond={window.api.respondSapWrite}
        />

        <div className="fixed bottom-4 right-4 z-toast flex flex-col gap-2">
          {toasts.map((toast) => (
            <Toast key={toast.id} toast={toast} onDismiss={dismissToast} />
          ))}
        </div>
        </div>
        </FlowProvider>
        </AgentStatusProvider>
      </TerminalStoreProvider>
      </ScriptStoreProvider>
      </AppsProvider>
      </ChatStoreProvider>
      </DocFilesProvider>
    </LanguageProvider>
  );
}
