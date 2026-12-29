import { useCallback, useEffect, useRef, useState } from "react";
import { Cable, Plus } from "lucide-react";
import type { ConnectivityState, SapService, SystemTier } from "../../app-electron/shared/types";
import SystemHeader from "./SystemHeader";
import SystemInfoList from "./SystemInfoList";
import SystemNotes from "./SystemNotes";
import AgentCapabilities from "./AgentCapabilities";
import { useActiveContext } from "../lib/useActiveContext";
import WriteHistory from "./WriteHistory";
import TransportPanel from "./TransportPanel";
import SourceComparePanel from "./SourceComparePanel";
import MonitorPanel from "./MonitorPanel";
import ExplorerPanel from "./ExplorerPanel";
import { useSystemComment } from "./useSystemComment";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/EmptyState";
import { Tabs } from "../ui/Tabs";
import { resolveTier } from "../lib/tier";
import { useT } from "../i18n";
import { PANEL_TITLE } from "../ui/buttons";

// Sağ panelin kartı. Zemin `bg-app` yalnızca kartların arasında ve çevresinde
// ince bir boşluk olarak görünüyor; eskiden dar sütunun iki yanı boş ve
// simsiyah kalıyordu (kullanıcı, 2026-09-30).
const PANEL_CARD = "flex flex-col gap-3 rounded-xl border border-line bg-card p-5";

type SystemPanelTab = "general" | "transports" | "compare" | "monitor" | "explorer";

interface Selection {
  path: string[];
  service: SapService;
  itemUuid: string;
}

interface Props {
  selection: Selection | null;
  connectivity: Record<string, ConnectivityState>;
  tierOverrides: Record<string, SystemTier>;
  lastConnectedAt: string | null;
  onCheck: (service: SapService) => void;
  onConnect: (selection: Selection) => void;
  onEditManual: (service: SapService) => void;
  onDeleteManual: (service: SapService) => void;
  onSetTier: (service: SapService, tier: SystemTier | null) => void;
  /** Listede hiç sistem yok: boş durum "Henüz sistem yok" diyor. */
  listEmpty?: boolean;
  /** Boş durumun açıklaması, ör. SAPUILandscape.xml bulunamadı uyarısı. */
  emptyHint?: string;
  /** Verilirse boş durumda "Sistem Ekle" düğmesi çıkıyor. */
  onAddSystem?: () => void;
}

/**
 * Sistem başına sekme tercihini localStorage'da saklar.
 * Hata durumunda varsayılan "general" döner.
 */
function useSystemTab(
  systemUuid: string | null
): [SystemPanelTab, (tab: SystemPanelTab) => void] {
  const storageKey = systemUuid ? `system-panel-tab-${systemUuid}` : null;

  const read = (): SystemPanelTab => {
    if (!storageKey) return "general";
    try {
      const v = localStorage.getItem(storageKey);
      if (
        v === "general" ||
        v === "transports" ||
        v === "compare" ||
        v === "monitor" ||
        v === "explorer"
      ) {
        return v;
      }
    } catch {
      // özel tarama / engelleme
    }
    return "general";
  };

  const [tab, setTabState] = useState<SystemPanelTab>(read);

  // Sistem değiştiğinde kayıtlı sekmeye geç
  useEffect(() => {
    setTabState(read());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storageKey]);

  const setTab = useCallback(
    (next: SystemPanelTab) => {
      setTabState(next);
      if (!storageKey) return;
      try {
        localStorage.setItem(storageKey, next);
      } catch {
        // özel tarama
      }
    },
    [storageKey]
  );

  return [tab, setTab];
}

export default function SystemPanel({
  selection,
  connectivity,
  tierOverrides,
  lastConnectedAt,
  onCheck,
  onConnect,
  onEditManual,
  onDeleteManual,
  onSetTier,
  listEmpty,
  emptyHint,
  onAddSystem
}: Props) {
  const t = useT();
  const activeContext = useActiveContext();
  const note = useSystemComment(selection);
  // Notun şifre maskesi için sistemin bilinen kullanıcı adı ("kullanıcı
  // satırının altındaki satır" işareti, bkz. noteSecrets.ts). Şifre alınmıyor.
  const [noteUser, setNoteUser] = useState("");
  const noteUuid = selection?.service.uuid ?? null;
  useEffect(() => {
    setNoteUser("");
    if (!noteUuid) return;
    let cancelled = false;
    try {
      Promise.resolve(window.api.getCredentialDefaults?.(noteUuid))
        .then((d) => {
          if (!cancelled) setNoteUser(d?.username ?? "");
        })
        .catch(() => {});
    } catch {
      // kanal yoksa maskeleme yalnız anahtar sözcüklerle çalışır
    }
    return () => {
      cancelled = true;
    };
  }, [noteUuid]);

  // Seçimde erişim kontrolü — ama 30 sn'lik bir pencereyle. App.tsx zaten
  // açılışta 5 işçilik bir tarama yapıyor; bu efekt onun üstüne biniyordu ve
  // ağaçta sistemler arasında gezinen kullanıcı her tıklamada yeni bir TCP/
  // SAProuter bağlantısı açtırıyordu. Durum bilgisi 30 sn'de bir tazelenirse
  // yeterince güncel; anında sonuç isteyen başlıktaki durum yazısına tıklıyor
  // ve o bu pencereden geçmiyor.
  const lastCheckedRef = useRef<Map<string, number>>(new Map());
  useEffect(() => {
    if (!selection) return;
    const uuid = selection.service.uuid;
    const last = lastCheckedRef.current.get(uuid) ?? 0;
    if (Date.now() - last < 30_000) return;
    lastCheckedRef.current.set(uuid, Date.now());
    onCheck(selection.service);
  }, [selection?.itemUuid]);

  const [activeTab, setActiveTab] = useSystemTab(selection?.service.uuid ?? null);

  if (!selection) {
    return (
      <div className="flex h-full items-center justify-center">
        <EmptyState
          icon={<Cable size={22} />}
          title={t(listEmpty ? "systemPanel.emptyList" : "systemPanel.emptyState")}
          description={emptyHint}
          action={
            onAddSystem && (
              <Button variant="primary" onClick={onAddSystem}>
                <Plus size={14} />
                {t("app.addSystem")}
              </Button>
            )
          }
        />
      </div>
    );
  }

  const { service, path } = selection;
  const state = connectivity[service.uuid] ?? "unknown";
  const tier = resolveTier(service, tierOverrides);
  const explicitTier = tierOverrides[service.uuid] ?? null;
  // Logon'da sistem başına durum: odaktaki değil, BAĞLI olan her sistem.
  const live = (activeContext.systems ?? (activeContext.sap ? [activeContext.sap] : [])).find((s) => s.uuid === service.uuid);
  const connectedInfo = live ? { client: live.client, username: live.username, agentReady: live.verified && live.agentReady !== false } : null;
  const connectedSystems = activeContext.systems ?? (activeContext.sap ? [activeContext.sap] : []);
  const canCompare = connectedSystems.length >= 2;

  // Sekme yok bileşeni — bağlı değilse SAP gerektiren sekmeler pasif
  const disabledReason = t("systemPanel.tab.disabledReason");
  const compareDisabledReason = t("systemPanel.tab.compareDisabledReason");

  const tabItems: Array<{
    value: SystemPanelTab;
    label: string;
    disabled?: boolean;
    disabledReason?: string;
  }> = [
    { value: "general", label: t("systemPanel.tab.general") },
    {
      value: "transports",
      label: t("systemPanel.tab.transports"),
      disabled: !live,
      disabledReason: !live ? disabledReason : undefined,
    },
    {
      value: "compare",
      label: t("systemPanel.tab.compare"),
      disabled: !canCompare,
      disabledReason: !canCompare ? compareDisabledReason : undefined,
    },
    {
      value: "monitor",
      label: t("systemPanel.tab.monitor"),
      disabled: !live,
      disabledReason: !live ? disabledReason : undefined,
    },
    {
      value: "explorer",
      label: t("systemPanel.tab.explorer"),
      disabled: !live,
      disabledReason: !live ? disabledReason : undefined,
    },
  ];

  // Mevcut sekme devre dışı kaldıysa (bağlantı koptu) → Genel'e dön
  const effectiveTab =
    tabItems.find((item) => item.value === activeTab && !item.disabled)
      ? activeTab
      : "general";

  return (
    <div className="h-full overflow-y-auto">
      <div
        key={selection.itemUuid}
        className="animate-panel-fade-in mx-auto flex min-h-full w-full max-w-[1280px] flex-col gap-6 px-8 py-8"
      >
        <SystemHeader
          connected={connectedInfo}
          path={path}
          service={service}
          state={state}
          tier={tier}
          lastConnectedAt={lastConnectedAt}
          onCheck={() => onCheck(service)}
          onConnect={() => onConnect(selection)}
          onEditManual={() => onEditManual(service)}
          onDeleteManual={() => onDeleteManual(service)}
        />

        {/* Sekme şeridi */}
        <Tabs<SystemPanelTab>
          label={service.name}
          items={tabItems.map((item) => ({
            value: item.value,
            label: item.disabled
              ? (
                <span
                  title={item.disabledReason}
                  className="cursor-not-allowed opacity-40"
                >
                  {item.label}
                </span>
              )
              : item.label,
          }))}
          value={effectiveTab}
          onChange={(tab) => {
            const item = tabItems.find((i) => i.value === tab);
            if (item?.disabled) return false;
            setActiveTab(tab);
          }}
          stretch
        />

        {/* Genel sekmesi */}
        {effectiveTab === "general" && (
          <>
            <section data-panel-card className={`${PANEL_CARD} shrink-0`}>
              <h3 className={PANEL_TITLE}>{t("systemPanel.detailsHeading")}</h3>
              <SystemInfoList
                service={service}
                tier={tier}
                explicitTier={explicitTier}
                onSetTier={(next) => onSetTier(service, next)}
              />
              {/* Yalnız bağlı olunan sistemde; araç listesi 8787'den. */}
              <AgentCapabilities systemUuid={service.uuid} />
              {/* Bağlı olmasa da: kayıt sistemin proje klasöründe. Boşsa hiç çizilmiyor. */}
              <WriteHistory path={path} service={service} />
            </section>
            <div data-panel-card className={`${PANEL_CARD} flex-1`}>
              <SystemNotes key={service.uuid} note={note} username={noteUser} />
            </div>
          </>
        )}

        {/* Transportlar sekmesi */}
        {effectiveTab === "transports" && live && (
          <section data-panel-card className={`${PANEL_CARD} flex-1`}>
            <TransportPanel projectDir={live.projectDir} />
          </section>
        )}

        {/* Karşılaştır sekmesi */}
        {effectiveTab === "compare" && canCompare && (
          <section data-panel-card className={`${PANEL_CARD} flex-1`}>
            <SourceComparePanel systems={connectedSystems} />
          </section>
        )}

        {/* Monitör sekmesi */}
        {effectiveTab === "monitor" && live && (
          <section data-panel-card className={`${PANEL_CARD} flex-1`}>
            <MonitorPanel
              projectDir={live.projectDir}
              tier={tier}
            />
          </section>
        )}

        {/* Gezgin sekmesi */}
        {effectiveTab === "explorer" && live && (
          <section data-panel-card className={`${PANEL_CARD} flex-1`}>
            <ExplorerPanel projectDir={live.projectDir} />
          </section>
        )}
      </div>
    </div>
  );
}
