import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ExternalLink,
  Files,
  Gauge,
  History,
  Loader2,
  Mail,
  MessageSquare,
  Plug,
  RefreshCw,
  Unplug,
  XCircle
} from "lucide-react";
import { useLanguage, useT } from "../i18n";
import type { TranslationKey } from "../i18n/tr";
import { btn, iconBtn } from "../ui/buttons";
import type { ConnectorCheck, ConnectorInventory, ConnectorMode, ConnectorProvider } from "../../app-electron/shared/types";

// Uygulama Bağlantıları — Outlook/SharePoint connector'ları. MİMARİ
// PİVOTU (2026-08-29): ÖNCEKİ tur burada kullanıcının kendi Azure AD "App
// Registration"ını (client id/tenant id) girip @azure/msal-node ile device-
// code OAuth yaptığı bir form vardı — kullanıcının kesin talebiyle
// TAMAMEN KALDIRILDI: "tenant id falan onları geçelim, biz axet.nttdata.com/
// agentic/ platformunu kullanıyoruz, orada outlook_tools/sharepoint_tools
// diye MCP'ler var, bu şekilde connector yapalım". Gerçek mimari
// (kullanıcının seçtiği yaklaşım): bu launcher axet.nttdata.com'a HİÇBİR
// ZAMAN doğrudan bir HTTP/MCP isteği atmıyor — `axet-code` CLI'nın zaten
// Okta SSO ile eriştiği Connector'ları (aXet Agentic platformunun MCP araç
// sunucuları) kullanıyor:
//   - https://axet.nttdata.com/api/agentic-mcp-tools/outlook_tools/mcp
//   - https://axet.nttdata.com/api/agentic-mcp-tools/sharepoint_tools/mcp
//
// "BAĞLAN" NE DEMEK (2026-09-04, kullanıcı isteğiyle yeniden tasarlandı).
// Kullanıcı: "bağlantıyı test et değil de, bağlan ve bağlantıyı kes şeklinde
// tek buton olsun". Burada açılıp kapanan bir SOKET YOK — bu uygulama hiçbir
// zaman bir bağlantı tutmuyor. O yüzden butonlar dürüst olsun diye anlamları
// şöyle sabitlendi:
//   Bağlan          = doğrula (axet-code'a sor) + BAŞARILIYSA aç
//                     (`connectorEnabled[provider] = true`)
//   Bağlantıyı Kes  = kapat (anında, hiçbir process başlatmadan)
// Yani "bağlı" = "hem çalışıyor hem de yapay zekânın kullanmasına izin var".
// Eskiden bunlar İKİ AYRI ŞEYDİ (test ekranı yeşil tik gösterirken sohbetin
// ayarı kapalı olabiliyordu) — kullanıcının "bağlandı diyor ama olmuyor"
// şikayetinin kaynağı tam olarak buydu. Tek doğruluk kaynağı artık
// `connectorEnabled`; onu da hem sohbet hem iki ajan aynı yerden okuyor
// (bkz. app-electron/main/connectorPolicy.ts).
const PROVIDERS: { id: ConnectorProvider; icon: typeof Mail; labelKey: TranslationKey }[] = [
  { id: "outlook", icon: Mail, labelKey: "appConnections.providerOutlook" },
  { id: "sharepoint", icon: Files, labelKey: "appConnections.providerSharepoint" }
];

// Bağlı bir uygulamanın araçlarının ULAŞTIĞI yerler. Kullanıcının isteği:
// "eğer uygulamalar bağlıysa her yerden erişilebilsin bunlara, yapay zeka
// ile konuştuğumuz". Üçü de artık aynı politikadan geçiyor; bu satır o sözü
// ekranda görünür kılıyor — yoksa kullanıcı bağlayıcıların yalnızca sohbete
// ait olduğunu sanmaya devam ederdi (eski hâlinde ekranda sadece "sohbet"
// yazıyordu).
// axet.flows satırı 2026-09-04'te çıkarıldı: modül arayüzden kaldırılınca
// burada durması, olmayan bir ekranı vaat etmek olurdu. Ajanın kendisi
// (flowsAgentStep) hâlâ aynı bağlayıcı politikasından geçiyor — modül geri
// gelirse tek yapılacak bu satırı geri koymak.
const SURFACES: { icon: typeof Mail; labelKey: TranslationKey }[] = [
  { icon: MessageSquare, labelKey: "appConnections.surfaceChat" },
  { icon: Bot, labelKey: "appConnections.surfaceSapGui" }
];

function randomRequestId(): string {
  return `connector-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

// Uyarı renkleri SABİT `amber-*` DEĞİL, tema değişkenleri. Açık temada
// `text-amber-200` açık zemin üstünde okunmuyordu (kullanıcı bildirdi,
// 2026-09-04) — `--status-warning-*` üçlüsü her iki temada da kontrastlı
// ve zaten uygulamanın geri kalanının kullandığı yol (StatusDot, FileViewer,
// SystemPanel). Buradaki `amber-*` sınıfları istisnaydı.
const WARN_BOX = "border-[var(--status-warning-border)] bg-[var(--status-warning-bg)]";
const WARN_TEXT = "text-[var(--status-warning-text)]";

/** Kartın içindeki uyarı + tek eylem. Sağlayıcıya ait, ekrana değil. */
function ProviderHint({ text, action, onAction }: { text: string; action: string; onAction: () => void }) {
  return (
    <div className={`rounded-md border p-2 ${WARN_BOX}`}>
      <div className={`flex items-start gap-1.5 text-[11px] leading-relaxed ${WARN_TEXT}`}>
        <AlertTriangle size={12} className="mt-0.5 shrink-0" />
        <span className="min-w-0 break-words">{text}</span>
      </div>
      <button
        onClick={onAction}
        className={`mt-1.5 flex cursor-pointer items-center gap-1.5 rounded border px-2 py-1 text-[11px] font-medium transition hover:brightness-110 ${WARN_BOX} ${WARN_TEXT}`}
      >
        <ExternalLink size={11} />
        {action}
      </button>
    </div>
  );
}

// Canlı bulgu (2026-08-30): `axet-code run -q` (non-interactive) modunda
// outlook_tools/sharepoint_tools MCP araçları HİÇ yüklenmiyor — CLI
// binary'sindeki string'lerden doğrulandı (`SelectedProjectID`,
// `openProjectsDialog`, `ActionSelectProject`, `AXET_PROJECT_ID` env var) —
// bu, axet-code'un kendi dizin-bazlı "projects" komutundan TAMAMEN AYRI,
// AXET Agentic platformunun kendi "Project" kavramı: MCP connector'lar
// (Outlook/SharePoint gibi) hangi AXET Project'e bağlı olduklarını bilmek
// zorunda, ve bu seçim SADECE interaktif TUI'deki bir diyalogla yapılabiliyor
// — `run -q` modunda böyle bir diyalog gösterilecek yer yok, CLI'nın kendi
// hata mesajı da bunu doğruluyor: "No project selected, launch axet-code in
// interactive mode first." Bu, portala YÖNLENDİRİLMEYEN tek hata: çaresi
// portalde değil, bu makinedeki interaktif axet-code'da.
function isNoProjectSelectedError(text: string | undefined): boolean {
  if (!text) return false;
  return /no project selected/i.test(text) || /interactive mode/i.test(text);
}

// Canlı bulgu #2 (2026-08-30, aynı gün): proje seçimi çözüldükten sonra
// kullanıcı GERÇEKTEN farklı bir hata aldı: "Outlook integration is
// unauthorized (state 'ERROR' — authorization flow not completed)". Aynı
// provider için axet.nttdata.com/agentic platformunda BİRDEN FAZLA ayrı
// "Integration" kaydı olabiliyor (tekrarlanan re-authorization
// denemelerinden kalıntı) — bir kısmı çalışıyor, bir kısmı 'ERROR'
// durumunda kalmış kalıcı olarak. `PROVIDER_TEST_PROMPT` ajana TÜM mevcut
// connector tool'larını (bozuk olan(lar)ı atlayıp) sırayla denemesini
// söylüyor (bkz. agenticConnectors.ts) — genelde tek başına yeterli. Ama
// HEPSİ bozuksa portaldan temizlenmesi/yeniden yetkilendirilmesi gerekiyor.
function isIntegrationErrorState(text: string | undefined): boolean {
  if (!text) return false;
  return /unauthorized/i.test(text) || /state\s*'?ERROR'?/i.test(text) || /authorization flow/i.test(text);
}

const AGENTIC_PORTAL_URL = "https://axet.nttdata.com/agentic/";

// Mutlak damga TEK BAŞINA tazelik bilgisi vermiyordu: "Son kontrol: 5.09.2026
// 16:26" bir dakika önceki ölçümle üç gün öncekini aynı gösteriyor. Oysa bu
// ekranın tüm varsayımı bağlantının ARADA bozulabileceği (portaldeki yetki
// süresi doluyor — bkz. connectorHealth.ts); üç gün önceki bir ölçümü şimdiki
// zaman gibi okutmak "yanlış bilgi". Göreli yaş, kaç günlük bir iddiaya
// baktığını okumadan gösteriyor.
function relativeAge(d: Date, locale: string): string {
  const mins = Math.round((d.getTime() - Date.now()) / 60_000);
  const rtf = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  if (mins > -60) return rtf.format(Math.min(mins, 0), "minute");
  const hours = Math.round(mins / 60);
  if (hours > -24) return rtf.format(hours, "hour");
  return rtf.format(Math.round(hours / 24), "day");
}

function formatCheckedAt(iso: string, locale: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const absolute = d.toLocaleString(locale, { dateStyle: "short", timeStyle: "short" });
  return `${absolute} · ${relativeAge(d, locale)}`;
}

interface Props {
  onOpenProjectTerminal: () => void;
  /**
   * Bağlayıcı kayıtları axet-code'un günlüğünden okunuyor ve o günlük ÇALIŞMA
   * DİZİNİ başına tutuluyor (bkz. axetCodeLog.ts) — yani maliyet kutusunun
   * hangi projeye bakacağını bilmesi gerekiyor. Proje yoksa kutu hiç
   * çıkmıyor; uydurma bir sıfır göstermekten iyi.
   */
  projectDir: string | null;
}

// "Terminalde Giriş Yap" satırı KALDIRILDI (kullanıcı isteği, 2026-09-04):
// "terminalde giriş yap kısmı kaldırılsın, direkt agentic sitesine
// yönlendirsin bağlanamazsa". Bir başarısızlığın çaresi zaten neredeyse her
// zaman portaldeydi (entegrasyon hiç yok / 'ERROR' durumunda); `axet-code
// login` ise oturum düşmüşse gereken NADİR durumdu ve ekranın kalıcı bir
// satırını işgal ediyordu. Tek istisna proje seçimi — o portalde çözülemez,
// bu yüzden yalnızca o hata için terminal butonu duruyor.
export default function AppConnectionsSection({ onOpenProjectTerminal, projectDir }: Props) {
  const t = useT();
  const language = useLanguage();

  const [busyProvider, setBusyProvider] = useState<ConnectorProvider | null>(null);
  const [results, setResults] = useState<Partial<Record<ConnectorProvider, ConnectorCheck>>>({});
  const [enabled, setEnabled] = useState<Record<string, boolean>>({});
  const [mcpUrls, setMcpUrls] = useState<Partial<Record<ConnectorProvider, string>>>({});
  const [mode, setMode] = useState<ConnectorMode | null>(null);
  const [inventory, setInventory] = useState<ConnectorInventory | null>(null);
  const requestIdRef = useRef<string | null>(null);

  // Kayıtlar günlükten okunuyor; modal her açıldığında bir kez. Bağlan/Kes
  // bu listeyi DEĞİŞTİRMİYOR (o `connectorEnabled`, bu ise hesaptaki kayıtlar),
  // o yüzden her eylemden sonra yeniden okumaya gerek yok.
  useEffect(() => {
    if (!projectDir) {
      setInventory(null);
      return;
    }
    window.api
      .getConnectorInventory(projectDir)
      .then(setInventory)
      .catch(() => setInventory(null));
  }, [projectDir]);

  useEffect(() => {
    Promise.all(PROVIDERS.map(({ id }) => window.api.getConnectorMcpUrl(id).then((url) => [id, url] as const)))
      .then((entries) => setMcpUrls(Object.fromEntries(entries)))
      // Adres yalnız bilgi; okunamazsa satır adressiz çiziliyor.
      .catch(() => {});
    // Önceki bağlanmaların sonucu config'te duruyor — modal her açıldığında
    // sıfırdan başlamak, kullanıcıyı her seferinde yeniden bağlanmaya
    // zorluyordu (her doğrulama ~30-60 sn).
    window.api
      .getConfig()
      .then((cfg) => {
        setResults(cfg.connectorLastResults ?? {});
        setEnabled(cfg.connectorEnabled ?? {});
        setMode(cfg.connectorMode);
      })
      // Okunamazsa "bağlı değil" başlıyor — Bağlan zaten doğrulayıp yazıyor.
      .catch(() => {});
  }, []);

  // Bağlan = doğrula + aç. Doğrulama main process'te zaten
  // `connectorEnabled`'ı sonuca göre yazıyor (adt tarafındaki tek yazma
  // noktası), burada yalnızca ekranı ona eşitliyoruz.
  const handleConnect = useCallback(async (provider: ConnectorProvider) => {
    const requestId = randomRequestId();
    requestIdRef.current = requestId;
    setBusyProvider(provider);
    try {
      let result: Awaited<ReturnType<typeof window.api.testConnector>>;
      try {
        result = await window.api.testConnector(requestId, provider);
      } catch (err) {
        // Kanal/ana süreç hatası: ana süreç bir şey yazamadı, ekranda da
        // sessizce eski hâle dönmek "hiç denenmemiş" gibi gösteriyordu.
        result = { ok: false, connected: false, detail: "", error: (err as Error)?.message || String(err) };
      }
      if (result.cancelled) return;
      setResults((prev) => ({
        ...prev,
        [provider]: {
          connected: result.connected,
          detail: result.detail,
          error: result.error,
          missing: result.missing,
          checkedAt: new Date().toISOString()
        }
      }));
      setEnabled((prev) => ({ ...prev, [provider]: result.connected }));
    } finally {
      setBusyProvider(null);
      requestIdRef.current = null;
    }
  }, []);

  // Bağlantıyı Kes = sadece kapat. Hiçbir process başlatmıyor, anında.
  const handleDisconnect = useCallback(async (provider: ConnectorProvider) => {
    setEnabled((prev) => ({ ...prev, [provider]: false }));
    try {
      await window.api.setConnectorEnabled(provider, false);
    } catch {
      // Diskte hâlâ açık: ekran da öyle söylemeli (yoksa "kapalı" görünen
      // sağlayıcı sohbette yüklenmeye devam ederdi).
      setEnabled((prev) => ({ ...prev, [provider]: true }));
    }
  }, []);

  const handleCancel = useCallback(async () => {
    if (!requestIdRef.current) return;
    await window.api.cancelConnectorTest(requestIdRef.current);
  }, []);

  const handleModeChange = useCallback(async (next: ConnectorMode) => {
    const previous = mode;
    setMode(next);
    try {
      await window.api.saveConfig({ connectorMode: next });
    } catch {
      setMode(previous);
    }
  }, [mode]);

  // Uyarılar SAĞLAYICIYA BAĞLI. Eskiden hepsi `Object.values(results)`
  // üzerinden toplanıyordu: SharePoint'in hatası, yeşil Outlook kartının
  // yanında sahipsiz bir uyarı olarak beliriyordu.
  // Proje hatası dışındaki HER başarısızlık portale yönlendiriyor — eskiden
  // tanınmayan hatalar hiçbir yol göstermeden kırmızı bir satır olarak
  // kalıyordu.
  const diagnose = (r: ConnectorCheck | undefined) => {
    if (!r || r.connected) return null;
    const text = `${r.error ?? ""} ${r.detail ?? ""}`;
    if (isNoProjectSelectedError(text)) return "project" as const;
    if (r.missing) return "missing" as const;
    if (isIntegrationErrorState(text)) return "repair" as const;
    return "portal" as const;
  };

  const anyConnected = PROVIDERS.some(({ id }) => enabled[id]);

  return (
    <div className="space-y-4">
      <p className="text-xs leading-relaxed text-slate-400">{t("appConnections.intro")}</p>

      {/* TEK SÜTUN LİSTE (2026-10-19, Hazırlık ekranıyla aynı dil): simge ·
          ad + durum · son sonuç · tek eylem. Eski iki kartlı ızgarada bağlı
          kartın altı boş kalıyor, hatalı kartın uyarısı onu yarım ekran
          uzatıyordu; ayrıca iki "Bağlan" düğmesi aynı anda dolgulu vurguydu
          (ekranda en fazla bir birincil düğme kuralı, bkz. buttons.ts). */}
      <ul className="divide-y divide-line-subtle rounded-lg border border-line bg-app/30">
        {PROVIDERS.map(({ id, icon: Icon, labelKey }) => {
          const result = results[id];
          const busy = busyProvider === id;
          const isOn = Boolean(enabled[id]);
          const failed = Boolean(result && !result.connected);
          // ÜÇ DURUM VAR, İKİ DEĞİL: rozet/buton `connectorEnabled` (tek
          // doğruluk kaynağı), altındaki satır `connectorLastResults` (son
          // ölçüm). "Bağlantıyı Kes" yalnız birincisini değiştiriyor; eski
          // başarılı ölçüm geçmiş zamana çekiliyor ve yeşilden çıkarılıyor
          // (kullanıcı bildirdi, 2026-09-06).
          const stale = Boolean(result?.connected && !isOn);
          // Ajanın KENDİ cümlesi tırnak içinde — uygulamanın sözü değil,
          // modelin serbest cevabı. `error` tırnaklanmıyor: sistem hatası.
          const line = !result
            ? ""
            : stale
              ? t("appConnections.wasWorking")
              : result.error
                ? result.error
                : result.detail
                  ? `«${result.detail}»`
                  : result.connected
                    ? t("appConnections.connected")
                    : t("appConnections.notConnected");
          const mcpUrl = mcpUrls[id];
          const issue = isOn ? null : diagnose(result);
          const name = t(labelKey);
          return (
            <li key={id} aria-label={name} aria-busy={busy || undefined} className="min-w-0 px-3.5 py-3">
              <div className="flex items-start gap-3">
                <span
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border ${
                    isOn ? "border-line-strong bg-control text-slate-200" : "border-line bg-control text-slate-500"
                  }`}
                  aria-hidden
                >
                  <Icon size={16} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-semibold text-slate-100">{name}</span>
                    <span
                      className={`flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-2xs font-medium ${
                        busy
                          ? "bg-control text-slate-300"
                          : isOn
                            ? "bg-[var(--status-success-bg)] text-[var(--status-success-text)]"
                            : failed
                              ? "bg-[var(--status-danger-bg)] text-[var(--status-danger-text)]"
                              : "bg-control text-slate-400"
                      }`}
                    >
                      {busy ? (
                        <Loader2 size={9} className="animate-spin" aria-hidden />
                      ) : (
                        <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />
                      )}
                      {busy
                        ? t("appConnections.statusConnecting")
                        : isOn
                          ? t("appConnections.statusConnected")
                          : failed
                            ? t("appConnections.statusFailed")
                            : t("appConnections.statusDisconnected")}
                    </span>
                  </div>
                  {/* Bu adres, uygulamanın DEĞİL axet-code'un bağlandığı yer. */}
                  {mcpUrl && (
                    <div className="truncate text-2xs text-slate-500" title={mcpUrl}>
                      {t("appConnections.servedBy")} · {mcpUrl}
                    </div>
                  )}
                  {/* Son sonuç. `role="status"`: doğrulama 30-60 sn sürüyor;
                      bittiğinde ekran okuyucu sonucu kendiliğinden okuyor. */}
                  <div role="status" aria-live="polite" className="mt-1.5 empty:hidden">
                    {result && (
                      <>
                        <div
                          className={`flex items-start gap-1.5 text-xs ${
                            stale
                              ? "text-slate-500"
                              : result.connected
                                ? "text-[var(--status-success-text)]"
                                : "text-[var(--status-danger-text)]"
                          }`}
                        >
                          {stale ? (
                            <History size={13} className="mt-0.5 shrink-0" aria-hidden />
                          ) : result.connected ? (
                            <CheckCircle2 size={13} className="mt-0.5 shrink-0" aria-hidden />
                          ) : (
                            <XCircle size={13} className="mt-0.5 shrink-0" aria-hidden />
                          )}
                          {/* Uzun URL'li cevap satırı yırtmasın; tamamı title'da. */}
                          <span className="min-w-0 break-words [overflow-wrap:anywhere]">
                            <span className="line-clamp-3" title={result.error || result.detail || ""}>
                              {line}
                            </span>
                          </span>
                        </div>
                        <div className="pl-[19px] text-2xs text-slate-500">
                          {t("appConnections.checkedAt", { time: formatCheckedAt(result.checkedAt, language) })}
                        </div>
                      </>
                    )}
                  </div>
                </div>

                {/* TEK eylem: bağlıysa kes, değilse bağlan. Yanındaki yenileme
                    aynı eylemin kendisi (yeniden doğrula). */}
                <div className="flex shrink-0 items-center gap-1.5">
                  {busy && (
                    <button type="button" onClick={handleCancel} className={btn("ghost", "sm")}>
                      {t("common.cancel")}
                    </button>
                  )}
                  {isOn ? (
                    <>
                      <button
                        type="button"
                        onClick={() => handleConnect(id)}
                        disabled={Boolean(busyProvider)}
                        title={t("appConnections.recheck")}
                        aria-label={t("appConnections.recheck")}
                        className={iconBtn("neutral", "sm")}
                      >
                        {busy ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}
                      </button>
                      <button type="button" onClick={() => void handleDisconnect(id)} className={btn("neutral", "sm")}>
                        <Unplug size={13} aria-hidden />
                        {t("appConnections.disconnect")}
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleConnect(id)}
                      disabled={Boolean(busyProvider)}
                      className={btn("neutral", "sm")}
                    >
                      {busy ? <Loader2 size={13} className="animate-spin" aria-hidden /> : <Plug size={13} aria-hidden />}
                      {busy ? t("appConnections.statusConnecting") : t("appConnections.connect")}
                    </button>
                  )}
                </div>
              </div>

              {/* Uyarı, ait olduğu satırın İÇİNDE ve metnin hizasında. */}
              {issue && (
                <div className="mt-2 pl-12">
                  {issue === "project" ? (
                    <ProviderHint
                      text={t("appConnections.selectProjectHint")}
                      action={t("appConnections.openProjectTerminal")}
                      onAction={onOpenProjectTerminal}
                    />
                  ) : (
                    <ProviderHint
                      text={t(
                        issue === "missing"
                          ? "appConnections.missingIntegrationHint"
                          : issue === "repair"
                            ? "appConnections.integrationErrorHint"
                            : "appConnections.connectFailedHint"
                      )}
                      action={t("appConnections.openAgenticPortal")}
                      onAction={() => window.api.openExternalUrl(AGENTIC_PORTAL_URL)}
                    />
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>

      {/* Bağlı bir uygulamanın nerelerde işe yaradığı. Hiçbiri bağlı değilken
          aynı kutu, "şu an hiçbiri yok" diyor — eski ekranda bu ayrım hiç
          yazmıyordu ve kullanıcı sohbette araçların neden olmadığını
          anlayamıyordu. */}
      <div
        className={`rounded-xl border p-3 ${anyConnected ? "border-line bg-app/30" : WARN_BOX}`}
      >
        <div className={`flex items-start gap-2 text-xs ${anyConnected ? "text-slate-300" : WARN_TEXT}`}>
          {anyConnected ? (
            <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-[var(--status-success-text)]" />
          ) : (
            <AlertTriangle size={14} className="mt-0.5 shrink-0" />
          )}
          <span className="leading-relaxed">
            {anyConnected ? t("appConnections.availableEverywhere") : t("appConnections.noneConnected")}
          </span>
        </div>
        {anyConnected && (
          <div className="mt-2 flex flex-wrap gap-1.5 pl-[22px]">
            {SURFACES.map(({ icon: SurfaceIcon, labelKey }) => (
              <span
                key={labelKey}
                className="flex items-center gap-1.5 rounded-full border border-line bg-control/60 px-2.5 py-1 text-[11px] text-slate-300"
              >
                <SurfaceIcon size={11} className="text-slate-400" />
                {t(labelKey)}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* BEDEL. Bu ekran bugüne kadar yalnızca "bağlı mı" diyordu; bağlı
          olmanın her tura eklediği araç tanımlarını hiç söylemiyordu.
          Ölçüm ve neden TAHMİN olduğu: connectorInventory.ts başlığı.
          Kayıt yoksa kutu da yok — boş bir kutu bilgi değil, gürültü. */}
      {projectDir && inventory && (inventory.records.length > 0 || !inventory.known) && (
        <div className="rounded-xl border border-line bg-app/30 p-3">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-slate-200">
            <Gauge size={13} className="shrink-0 text-slate-400" />
            {t("connectorCost.title")}
          </div>

          {!inventory.known ? (
            // Bilinmiyor ≠ sıfır. Günlükte tam bir senkronizasyon bloğu
            // bulunamadıysa sayı uydurmak yerine sebebi yazıyoruz.
            <p className="text-[11px] leading-relaxed text-slate-500">{t("connectorCost.unknown")}</p>
          ) : (
            <>
              <p className="text-xs text-slate-300">
                {t("connectorCost.summary", {
                  records: inventory.activeCount,
                  tools: inventory.estimatedTools,
                  tokens: inventory.estimatedTokens.toLocaleString(language)
                })}
              </p>

              <ul className="mt-2 space-y-1">
                {inventory.records.map((record) => (
                  <li
                    key={record.uuid}
                    className={`flex items-center gap-2 text-[11px] ${
                      record.disabledInLog ? "text-slate-600" : "text-slate-400"
                    }`}
                    title={record.url || undefined}
                  >
                    <span className="truncate font-medium">{record.displayName}</span>
                    {record.type && <span className="shrink-0 text-slate-600">{record.type}</span>}
                    {/* Araç sayısı KAYIT BAŞINA yazılıyor: toplam sayının
                        nereden geldiği ancak burada görülüyor ve türler eşit
                        değil (Outlook 25, SharePoint 17). Ölçülmemiş bir tür
                        "≈" ile ayrılıyor. */}
                    {record.tools !== undefined && (
                      <span className="shrink-0 text-slate-600">
                        {t(record.measured ? "connectorCost.recordTools" : "connectorCost.recordToolsEstimate", {
                          tools: record.tools
                        })}
                      </span>
                    )}
                    {/* Kimliğin ilk sekiz hanesi: portalde aynı adı taşıyan
                        iki kaydı ayırt etmenin tek yolu bu. Tamamı `title`'da
                        değil çünkü orada URL var — o daha çok işe yarıyor. */}
                    <span className="shrink-0 font-mono text-slate-600">{record.uuid.slice(0, 8)}</span>
                    {record.disabledInLog && (
                      <span className="shrink-0 rounded-full bg-control px-1.5 py-0.5 text-[10px] text-slate-500">
                        {t("connectorCost.disabled")}
                      </span>
                    )}
                  </li>
                ))}
              </ul>

              {/* Tahminin dayanağı HER ZAMAN görünür. Gizlenmiş bir dayanak,
                  bu sayının ölçülmüş sanılması demekti. */}
              {/* Ölçülmemiş tür varsa ÖNCE o söyleniyor: dayanak satırı
                  "okundu" diyor, bu satır ise o okumanın bu kayıtları
                  kapsamadığını. */}
              {inventory.unmeasuredCount > 0 && (
                <p className="mt-2 text-[10px] leading-relaxed text-[var(--status-warning-text)]">
                  {t("connectorCost.unmeasured", {
                    count: inventory.unmeasuredCount,
                    fallback: inventory.anchor.fallbackTools
                  })}
                </p>
              )}
              <p className="mt-2 text-[10px] leading-relaxed text-slate-600">
                {t("connectorCost.basis", {
                  date: inventory.anchor.measuredAt,
                  types: Object.entries(inventory.anchor.toolsByType)
                    .map(([type, count]) => `${type} ${count}`)
                    .join(", "),
                  tokenDate: inventory.anchor.tokensMeasuredAt,
                  perTool: inventory.anchor.tokensPerTool.toLocaleString(language)
                })}
              </p>
              <p className="mt-1 text-[10px] leading-relaxed text-slate-600">{t("connectorCost.localHint")}</p>

              <button
                onClick={() => window.api.openExternalUrl(AGENTIC_PORTAL_URL)}
                className="mt-2 flex cursor-pointer items-center gap-1.5 text-[11px] text-accent-400 hover:underline"
              >
                <ExternalLink size={11} />
                {t("connectorCost.managePortal")}
              </button>
            </>
          )}
        </div>
      )}

      {/* Kip ayarı ARTIK SADECE BURADA. Eskiden Ayarlar'daydı ve orada "off"
          da seçilebiliyordu: aynı şeyi (açık/kapalı) iki ayrı yerden ifade
          etmek, "bağlandı diyor ama olmuyor" şikayetinin ta kendisiydi.
          Açık/kapalı artık yukarıdaki Bağlan/Kes butonu; buradaki seçim
          yalnızca AÇIK olanların ne zaman yükleneceği — bir hız ayarı. */}
      {mode && anyConnected && (
        <div className="rounded-xl border border-line bg-app/30 p-3">
          <div className="mb-2 text-xs font-medium text-slate-200">{t("appConnections.modeTitle")}</div>
          <div role="group" aria-label={t("appConnections.modeTitle")} className="flex gap-1 rounded-lg border border-line bg-card p-1">
            {(["auto", "always"] as ConnectorMode[]).map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={mode === option}
                onClick={() => void handleModeChange(option)}
                className={`flex-1 cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  mode === option
                    ? "bg-accent-500/25 text-white"
                    : "text-slate-400 hover:bg-hover hover:text-slate-200"
                }`}
              >
                {t(`appConnections.mode.${option}` as TranslationKey)}
              </button>
            ))}
          </div>
          <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
            {t(`appConnections.modeHint.${mode}` as TranslationKey)}
          </p>
        </div>
      )}
    </div>
  );
}
