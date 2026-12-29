// Yetenek / katalog / doktor / proje reçetesi / SAP bağlam kanalları.
import type { IpcMain } from "electron";
import { DEFAULT_PROFILE, planSkills } from "../skillProfiles";
import { installMissingPackages, runDoctor } from "../doctor";
import { emptyBrief, readProjectBrief, writeProjectBrief } from "../projectBrief";
import { emptyPreview, readSapContext } from "../sapContextFile";
import { installCatalogSkill, listCatalogSkills, removeCatalogSkill } from "../catalogSkills";
import {
  getGlobalAxetRoot,
  globalSkillCandidates,
  installSkillsIntoProject,
  isSkillUpdateAvailable,
  listGlobalSkills,
  listInstalledSkills,
  readSkillVersionStamp,
  readToolkitVersion
} from "../sapToolkit";
import { loadConfig, saveConfig } from "../store";
import { isPathAllowed } from "../fsExplorer";
import type { AppConfig, ProjectBrief, SapContextPreview, SkillProfile, SystemTier } from "../../shared/types";

export interface SkillsIpcDeps {
  syncGlobalSkills: (config: AppConfig) => void;
  dropAllPrewarmed: () => void;
}

export function registerSkillsIpc(ipc: Pick<IpcMain, "handle">, deps: SkillsIpcDeps): void {
  const { syncGlobalSkills, dropAllPrewarmed } = deps;

  // Rol seçim ekranının önizlemesi. Ekranda gösterilen liste ile diske yazılan
  // liste AYNI koddan (`planSkills`) çıkıyor.
  ipc.handle("skills:plan", (_event, profile: SkillProfile, tier: SystemTier | null) => {
    return planSkills(profile, tier);
  });

  // Global yetenek yönetimi. Rolün SAP'a yazmayan yetenekleri axet-code'un
  // global klasörüne kuruluyor.
  ipc.handle("skills:global:list", () => {
    const config = loadConfig();
    return {
      profile: config.skillProfile,
      root: getGlobalAxetRoot(),
      rows: listGlobalSkills(config.skillProfile ?? DEFAULT_PROFILE, config.globalSkillOverrides)
    };
  });

  ipc.handle("skills:global:set", (_event, name: string, enabled: boolean) => {
    const config = loadConfig();
    const profile = config.skillProfile ?? DEFAULT_PROFILE;

    // Rol dışındaki bir ad buradan AÇILAMAZ.
    if (enabled && !globalSkillCandidates(profile).includes(name)) {
      return {
        profile,
        root: getGlobalAxetRoot(),
        rows: listGlobalSkills(profile, config.globalSkillOverrides)
      };
    }

    const overrides = { ...config.globalSkillOverrides };
    if (enabled) delete overrides[name];
    else overrides[name] = false;
    const saved = saveConfig({ globalSkillOverrides: overrides });

    syncGlobalSkills(saved);
    return {
      profile,
      root: getGlobalAxetRoot(),
      rows: listGlobalSkills(profile, saved.globalSkillOverrides)
    };
  });

  // Bir projede o an kurulu olan skill'ler + sürüm damgası + güncelleme durumu.
  ipc.handle("skills:status", (_event, projectDir: string) => {
    return {
      skills: listInstalledSkills(projectDir),
      stamp: readSkillVersionStamp(projectDir),
      toolkit: readToolkitVersion(),
      updateAvailable: isSkillUpdateAvailable(projectDir, loadConfig().skillProfile)
    };
  });

  // "Bu projenin skill'lerini güncelle" düğmesi.
  ipc.handle("skills:reinstall", (_event, projectDir: string, serviceUuid: string | null) => {
    const config = loadConfig();
    if (!isPathAllowed(config, projectDir)) return { error: "yol-izinsiz" };
    installSkillsIntoProject(projectDir, {
      profile: config.skillProfile ?? undefined,
      tier: serviceUuid ? (config.systemTiers?.[serviceUuid] ?? null) : null
    });
    // Isıtılmış süreçler yetenekleri açılışta okudu: eski listeyle kalmasınlar.
    dropAllPrewarmed();
    return {
      skills: listInstalledSkills(projectDir),
      stamp: readSkillVersionStamp(projectDir),
      toolkit: readToolkitVersion(),
      updateAvailable: isSkillUpdateAvailable(projectDir, loadConfig().skillProfile)
    };
  });

  // Eşitlenmiş NTT kataloğu. Ağ isteği YOK.
  ipc.handle("catalogSkills:list", (_event, projectDir: string) =>
    listCatalogSkills(projectDir, loadConfig().skillProfile ?? DEFAULT_PROFILE)
  );

  ipc.handle("catalogSkills:install", async (_event, projectDir: string, id: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, projectDir)) return { ok: false, error: "yol-izinsiz" };
    const result = await installCatalogSkill(projectDir, id, config.skillProfile ?? DEFAULT_PROFILE);
    dropAllPrewarmed();
    return result;
  });

  ipc.handle("catalogSkills:remove", async (_event, projectDir: string, name: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, projectDir)) return { ok: false, error: "yol-izinsiz" };
    const result = await removeCatalogSkill(projectDir, name, config.skillProfile ?? DEFAULT_PROFILE);
    dropAllPrewarmed();
    return result;
  });

  // Ortam Hazırlık. Ölçüm her çağrıda yeniden yapılıyor.
  ipc.handle("doctor:run", () => runDoctor());

  ipc.handle("doctor:install", (_event, packages: string[]) => {
    return installMissingPackages(Array.isArray(packages) ? packages : []);
  });

  // Proje reçetesi. Okuma bir dosya okuması kadar ucuz.
  ipc.handle("projectBrief:get", (_event, projectDir: string): ProjectBrief => {
    if (!projectDir) return emptyBrief();
    return readProjectBrief(projectDir);
  });

  ipc.handle("projectBrief:save", (_event, projectDir: string, brief: ProjectBrief): ProjectBrief => {
    if (!projectDir) return emptyBrief();
    if (!isPathAllowed(loadConfig(), projectDir)) return emptyBrief();
    return writeProjectBrief(projectDir, brief);
  });

  // Ajanın gördüğü bağlam dosyası. Yol renderer'dan GELMİYOR.
  ipc.handle("sapContext:get", (_event, projectDir: string): SapContextPreview => {
    if (!projectDir) return emptyPreview("");
    return readSapContext(projectDir);
  });
}
