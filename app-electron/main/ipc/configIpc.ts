// Ayarlar kanalları: config okuma/yazma, yol doğrulama, çalışma klasörü benimseme.
import { existsSync } from "node:fs";
import type { IpcMain, BrowserWindow } from "electron";
import { loadConfig, saveConfig } from "../store";
import { mt, refreshMainLanguage } from "../i18n";
import { windowBackgroundChange } from "../../shared/themeSurfaces";
import { isPathAllowed } from "../fsExplorer";
import { installSkillsIntoProject } from "../sapToolkit";
import type { AppConfig, AdoptWorkDirResult } from "../../shared/types";

// ana sürecin ÖLÇEREK yazdığı alanlar — renderer yamalarında yok sayılır
const MAIN_OWNED: (keyof AppConfig)[] = [
  "connectorIntegrations",
  "connectorAutoDisabled",
  "lastCredentials",
  "trustedCertificates",
  "samlIdpOrigins"
];

export interface ConfigIpcDeps {
  mainWindowFn: () => BrowserWindow | null;
  syncGlobalSkills: (config: AppConfig) => void;
  onGuiScriptRefresh: (reason: string) => Promise<void>;
}

export function registerConfigIpc(ipc: Pick<IpcMain, "handle">, deps: ConfigIpcDeps): void {
  const { mainWindowFn, syncGlobalSkills, onGuiScriptRefresh } = deps;

  ipc.handle("config:get", () => loadConfig());

  ipc.handle("config:save", (_event, partial: Partial<AppConfig>) => {
    const clean = { ...partial };
    for (const key of MAIN_OWNED) {
      if (!(key in clean)) continue;
      delete clean[key];
      console.warn("[config] renderer'dan gelen yamada ana sürece ait alan vardı, yok sayıldı", { alan: key });
    }
    const before = loadConfig();
    const saved = saveConfig(clean);
    refreshMainLanguage(saved.language);

    const background = windowBackgroundChange(before, saved);
    const win = mainWindowFn();
    if (background && win && !win.isDestroyed()) {
      win.setBackgroundColor(background);
    }

    if (saved.skillProfile && saved.skillProfile !== before.skillProfile) {
      syncGlobalSkills(saved);
    }
    if (saved.landscapePathOverride !== before.landscapePathOverride) {
      void onGuiScriptRefresh("config:landscapePath");
    }
    return saved;
  });

  ipc.handle(
    "config:validateOverridePaths",
    (_event, input: { landscapePath?: string | null; sapShcutPath?: string | null }) => {
      const check = (value?: string | null): boolean | null => {
        const trimmed = value?.trim();
        if (!trimmed) return null;
        return existsSync(trimmed);
      };
      return { landscape: check(input?.landscapePath), sapShcut: check(input?.sapShcutPath) };
    }
  );

  ipc.handle(
    "axet:adoptWorkDir",
    (_event, dirPath: string, systemUuid: string | null): AdoptWorkDirResult => {
      const config = loadConfig();
      if (!isPathAllowed(config, dirPath)) {
        return { ok: false, error: mt("explorer.folderAccessDenied") };
      }
      const tier = (systemUuid ? config.systemTiers?.[systemUuid] : null) ?? null;
      try {
        const install = installSkillsIntoProject(dirPath, {
          profile: config.skillProfile ?? undefined,
          tier
        });
        return {
          ok: true,
          dir: dirPath,
          installed: install.installed.length,
          blockedByTier: install.blockedByTier
        };
      } catch (err) {
        return { ok: false, error: (err as Error).message };
      }
    }
  );
}
