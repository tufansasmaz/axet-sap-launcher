// Uygulamalar ekranının (src/apps) ana süreç kanalı.
//
// Bir uygulama = sabit istem şablonu + bizim yeteneklerimiz + sohbetin
// kullandığı başsız axet-code köprüsü (axetChat.sendChatMessage). axet.flows'a
// hiçbir istek gitmiyor; uygulamalar ondan BAĞIMSIZ (kullanıcı kararı
// 2026-12-29).
//
// Bu dosya yeni bir yetki VERMİYOR: tur sohbetle aynı yoldan, aynı klasör
// kuralıyla açılıyor. Tek fark `sapAccess`: taslak turlarında `none` (ADT
// adresi/jetonu sürece hiç verilmiyor), yazma turunda `default` (sohbetle
// aynı; DEV'de her yazma yine onay penceresi + transport onayı).
//
// Olaylar sohbetin kanallarından AYRI (`apps:*`): sohbet ekranı kendi
// requestId'lerini tanımadığı olayları tamponluyordu.

import type { BrowserWindow, IpcMain } from "electron";
import type { AppConfig, AxetChatActivity, AxetChatProgress, AxetChatSendResult } from "../shared/types";
import type { AppSkillAvailability, AppSkillInfo } from "../shared/appsTypes";
import type { SkillProfile } from "../shared/types";
import { PROFILE_SKILLS, SKILL_CATALOG, skillScope } from "./skillProfiles";
import type { SendChatOptions } from "./axetChat";

export interface AppsIpcDeps {
  send: (
    requestId: string,
    chatId: string,
    cwd: string,
    model: null,
    history: [],
    message: string,
    onChunk?: (text: string) => void,
    onActivity?: (activity: AxetChatActivity) => void,
    onProgress?: (progress: AxetChatProgress) => void,
    agentChoice?: string | null,
    opts?: SendChatOptions
  ) => Promise<AxetChatSendResult>;
  loadConfig: () => Pick<AppConfig, "skillProfile" | "globalSkillOverrides">;
  isPathAllowed: (config: AppConfig, targetPath: string) => boolean;
}

/** Bir rol için istenen yeteneklerin durumu (kart pasif + neden). */
export function skillAvailability(
  profile: SkillProfile | null,
  overrides: Record<string, boolean>,
  names: readonly string[]
): AppSkillAvailability {
  const inRole = new Set(profile ? (PROFILE_SKILLS[profile] ?? []) : []);
  const skills: Record<string, AppSkillInfo> = {};
  for (const name of names) {
    if (typeof name !== "string") continue;
    const known = Boolean(SKILL_CATALOG[name]);
    const role = known && inRole.has(name);
    // Kullanıcının kapatabildiği yalnız global yetenekler (Hazırlık listesi);
    // proje yetenekleri (sap-adt vb.) rolle birlikte kuruluyor.
    const switchedOff = skillScope(name) === "global" && overrides[name] === false;
    skills[name] = { known, inRole: role, enabled: role && !switchedOff };
  }
  return { profile, skills };
}

const MAX_PROMPT = 200_000;

/** Tur isteği geçerli mi? Geçersizse alanın adı. */
export function validateRunRequest(
  req: { requestId: unknown; chatId: unknown; cwd: unknown; prompt: unknown; opts: unknown },
  allowed: (cwd: string) => boolean
): "requestId" | "chatId" | "cwd" | "prompt" | "opts" | null {
  if (typeof req.requestId !== "string" || !req.requestId || req.requestId.length > 100) return "requestId";
  // Uygulama oturumları sohbetlerinkinden ayrı bir ad alanında.
  if (typeof req.chatId !== "string" || !/^app-[\w-]{1,80}$/.test(req.chatId)) return "chatId";
  if (typeof req.cwd !== "string" || !req.cwd.trim() || !allowed(req.cwd)) return "cwd";
  if (typeof req.prompt !== "string" || !req.prompt.trim() || req.prompt.length > MAX_PROMPT) return "prompt";
  const o = req.opts as { sapAccess?: unknown } | null;
  if (!o || typeof o !== "object" || (o.sapAccess !== "none" && o.sapAccess !== "default")) return "opts";
  return null;
}

export function registerAppsIpc(ipc: IpcMain, getWindow: () => BrowserWindow | null, deps: AppsIpcDeps): void {
  const emit = (channel: string, ...args: unknown[]) => {
    try {
      getWindow()?.webContents.send(channel, ...args);
    } catch {
      // pencere kapanmış olabilir
    }
  };

  ipc.handle("apps:skillAvailability", (_event, names: unknown) => {
    const config = deps.loadConfig();
    const list = Array.isArray(names) ? names.filter((n): n is string => typeof n === "string").slice(0, 100) : [];
    return skillAvailability(config.skillProfile ?? null, config.globalSkillOverrides ?? {}, list);
  });

  ipc.handle(
    "apps:run",
    async (_event, requestId: unknown, chatId: unknown, cwd: unknown, prompt: unknown, opts: unknown): Promise<AxetChatSendResult> => {
      const config = deps.loadConfig() as AppConfig;
      const bad = validateRunRequest({ requestId, chatId, cwd, prompt, opts }, (dir) => deps.isPathAllowed(config, dir));
      if (bad) return { ok: false, text: "", error: `invalid:${bad}` };
      const sapAccess = (opts as { sapAccess: "none" | "default" }).sapAccess;
      const id = requestId as string;
      return deps.send(
        id,
        chatId as string,
        cwd as string,
        // Model: axet-code yapılandırmasındaki varsayılan.
        null,
        [],
        prompt as string,
        (text) => emit("apps:chunk", id, text),
        (activity) => emit("apps:activity", id, activity),
        (progress) => emit("apps:progress", id, progress),
        null,
        // Uygulama turunda bağlayıcılar (Outlook/SharePoint) KAPALI.
        { sapAccess, useConnectors: false }
      );
    }
  );
}
