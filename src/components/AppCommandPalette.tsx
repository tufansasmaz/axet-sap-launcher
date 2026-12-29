import { useMemo } from "react";
import type { ChatProject } from "../../app-electron/shared/types";
import type { Activity } from "../shell/activity";
import type { FlatSystem } from "../lib/landscape";
import type { PaletteItem } from "../lib/commandPalette";
import type { ChatSession } from "../stores/chatTypes";
import { useChatCommands, useChatStore } from "../stores/chatStore";
import { useT } from "../i18n";
import CommandPalette from "./CommandPalette";
import { useApps } from "../apps/appsStore";
import { APPS, type AppDef } from "../apps/catalog";
import { appUnavailableReason } from "../apps/access";
import type { AppSkillAvailability } from "../../app-electron/shared/appsTypes";
import type { AppTemplate } from "../apps/appTemplates";

export interface PaletteActions {
  setActivity: (activity: Activity) => void;
  newChat: () => void;
  openChat: (id: string) => void;
  selectSystem: (uuid: string) => void;
  openSettings: () => void;
  reportProblem: () => void;
  toggleTheme: () => void;
  toggleLanguage: () => void;
  openShortcuts: () => void;
  openWhatsNew: () => void;
  /** Uygulamalar ekranına geç ve belirtilen uygulamayı aç. */
  openApp: (appId: string) => void;
  /** Uygulamalar ekranına geç, uygulamayı aç ve şablonu forma uygula. */
  applyTemplate: (appId: string, template: AppTemplate) => void;
}

type T = ReturnType<typeof useT>;

/**
 * Paletin satırları. Sohbetler en yeniden eskiye; sistemler manzara
 * sırasında ve ipucunda müşteri yolu + SID var, böylece "müşteri s4q" gibi
 * bir arama tutuyor.
 */
export function buildPaletteItems(
  t: T,
  actions: PaletteActions,
  sessions: ChatSession[],
  projects: ChatProject[],
  systems: FlatSystem[],
  avail: AppSkillAvailability | null,
  templates: readonly AppTemplate[],
  hasSystem: boolean
): PaletteItem[] {
  const goTo = (id: string, label: string, activity: Activity): PaletteItem => ({
    id: `go:${id}`,
    group: "action",
    label: t("palette.goTo", { name: label }),
    run: () => actions.setActivity(activity)
  });
  const items: PaletteItem[] = [
    { id: "new-chat", group: "action", label: t("axetCodeHome.newSession"), run: actions.newChat },
    goTo("chat", t("shell.modeChat"), "axetCode"),
    goTo("logon", t("shell.modeLogon"), "sapLauncher"),
    goTo("terminal", t("shell.modeTerminal"), "terminal"),
    goTo("apps", t("shell.modeApps"), "apps"),
    goTo("readiness", t("shell.readiness"), "readiness"),
    { id: "settings", group: "action", label: t("palette.openSettings"), run: actions.openSettings },
    { id: "report-problem", group: "action", label: t("palette.reportProblem"), run: actions.reportProblem },
    { id: "theme", group: "action", label: t("palette.toggleTheme"), run: actions.toggleTheme },
    { id: "language", group: "action", label: t("palette.toggleLanguage"), run: actions.toggleLanguage },
    // İş C — klavye kısayolları (2026-10-17)
    { id: "shortcuts", group: "action", label: t("shortcuts.openShortcuts"), run: actions.openShortcuts },
    // İş 2 — yenilikler penceresi (2026-10-17)
    { id: "whats-new", group: "action", label: t("whatsNew.paletteCommand"), run: actions.openWhatsNew }
  ];

  const projectName = new Map(projects.map((p) => [p.id, p.name]));
  for (const session of [...sessions].sort((a, b) => b.updatedAt - a.updatedAt)) {
    items.push({
      id: `chat:${session.id}`,
      group: "chat",
      label: session.title.trim() || t("palette.untitledChat"),
      hint: session.projectId ? projectName.get(session.projectId) : undefined,
      run: () => actions.openChat(session.id)
    });
  }

  for (const { path, service } of systems) {
    items.push({
      id: `system:${service.uuid}`,
      group: "system",
      label: service.name,
      hint: [path.join(" / "), service.systemId].filter(Boolean).join(" · "),
      run: () => actions.selectSystem(service.uuid)
    });
  }

  // Uygulama öğeleri
  for (const app of APPS) {
    const reason = appUnavailableReason(app as AppDef, avail);
    const needsSystem = app.system === "required" && !hasSystem;
    const disabled = reason !== null || needsSystem;
    let disabledReason: string | undefined;
    if (needsSystem) {
      disabledReason = t("apps.reason.needSystem");
    } else if (reason) {
      // Basit neden: sıklıkla "rol/yetenek yok"
      disabledReason = reason.params
        ? t(reason.key, reason.params as Record<string, string | number>)
        : t(reason.key);
    }
    items.push({
      id: `app:${app.id}`,
      group: "app",
      label: t(app.name),
      hint: t(app.description),
      disabled,
      disabledReason,
      run: () => actions.openApp(app.id)
    });
  }

  // Şablon öğeleri
  for (const tpl of templates) {
    const app = APPS.find((a) => a.id === tpl.appId);
    if (!app) continue;
    items.push({
      id: `template:${tpl.id}`,
      group: "template",
      label: `${t("apps.template.palettePrefix")}: ${t(app.name)} — ${tpl.name}`,
      hint: t(app.description),
      run: () => actions.applyTemplate(tpl.appId, tpl)
    });
  }

  return items;
}

interface Props {
  open: boolean;
  onClose: () => void;
  systems: FlatSystem[];
  setActivity: (activity: Activity) => void;
  onSelectSystem: (uuid: string) => void;
  onOpenSettings: () => void;
  onReportProblem: () => void;
  onToggleTheme: () => void;
  onToggleLanguage: () => void;
  onOpenShortcuts: () => void;
  onOpenWhatsNew: () => void;
}

// App'in `ChatStoreProvider` ve `AppsProvider` İÇİNDE çizdiği sarmalayıcı.
// Sohbet listesi ve şablonlar yalnızca orada okunabiliyor.
export default function AppCommandPalette({
  open,
  onClose,
  systems,
  setActivity,
  onSelectSystem,
  onOpenSettings,
  onReportProblem,
  onToggleTheme,
  onToggleLanguage,
  onOpenShortcuts,
  onOpenWhatsNew
}: Props) {
  const t = useT();
  const { sessions, projects, setActiveId } = useChatStore();
  const commands = useChatCommands();
  const { avail, templates, openApp, setValues } = useApps();

  const hasSystem = systems.length > 0;

  // Kapalıyken hiç kurulmuyor; yüzlerce sistemlik manzarada her render'da
  // dizi kurmanın anlamı yok.
  const items = useMemo(() => {
    if (!open) return [];
    return buildPaletteItems(
      t,
      {
        setActivity,
        newChat: () => {
          setActivity("axetCode");
          commands.newSession();
        },
        openChat: (id) => {
          setActivity("axetCode");
          setActiveId(id);
        },
        selectSystem: (uuid) => {
          setActivity("sapLauncher");
          onSelectSystem(uuid);
        },
        openSettings: onOpenSettings,
        reportProblem: onReportProblem,
        toggleTheme: onToggleTheme,
        toggleLanguage: onToggleLanguage,
        openShortcuts: onOpenShortcuts,
        openWhatsNew: onOpenWhatsNew,
        openApp: (appId) => {
          setActivity("apps");
          openApp(appId);
        },
        applyTemplate: (appId, tpl) => {
          setActivity("apps");
          openApp(appId);
          setValues(appId, tpl.values);
        }
      },
      sessions,
      projects,
      systems,
      avail,
      templates,
      hasSystem
    );
  }, [open, t, setActivity, commands, setActiveId, onSelectSystem, onOpenSettings, onReportProblem, onToggleTheme, onToggleLanguage, onOpenShortcuts, onOpenWhatsNew, sessions, projects, systems, avail, templates, hasSystem, openApp, setValues]);

  return <CommandPalette open={open} items={items} onClose={onClose} />;
}
