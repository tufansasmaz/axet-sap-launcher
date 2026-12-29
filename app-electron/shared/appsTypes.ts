// Uygulamalar ekranı (src/apps) ile ana süreç (app-electron/main/appsIpc.ts)
// arasındaki tipler. Ayrı dosyada: types.ts'e her eklenen satır başka bir işle
// çakışıyordu.
import type { SkillProfile } from "./types";

/**
 * Uygulama turunun SAP erişimi.
 *   - `none`    — sürece ADT adresi/jetonu verilmiyor (taslak, yeniden üret,
 *                 SAP gerektirmeyen uygulamalar).
 *   - `default` — sohbetle aynı ortam: seçili sistemin sunucusu; DEV'de her
 *                 yazma yine NTT Studio onay penceresinden geçiyor.
 */
export type AppSapAccess = "none" | "default";

export interface AppRunOptions {
  sapAccess: AppSapAccess;
}

export interface AppSkillInfo {
  /** Paketimizin kataloğunda böyle bir yetenek var mı? */
  known: boolean;
  /** Kullanıcının rolü bu yeteneği veriyor mu? */
  inRole: boolean;
  /** Rolde var ve kullanıcı kapatmamış (Hazırlık › Yetenekler). */
  enabled: boolean;
}

export interface AppSkillAvailability {
  profile: SkillProfile | null;
  skills: Record<string, AppSkillInfo>;
}
