// Uygulamalar ekranının kapıları — saf fonksiyonlar (tests/appsAccess.test.ts).
//
//   - Rol: SAP'ye yazan uygulama yalnız WRITE_ROLES'a görünür.
//   - Yetenek: kartın yetenekleri rolde kurulu değilse kart pasif + neden.
//   - Form: zorunlu alanlar, sistem seçimi, paket biçimi.
//   - Yazma: rol teknik danışman + sistem DEV + geçerli paket (rapFlow.ts
//     bunun üstüne açık onayı ekliyor).
//
// Bunlar arayüz kapıları; asıl kapılar ana süreçte ve SAP'de duruyor (onay
// penceresi, kademe tabanı, sunucu seçimi). Burada yalnız kullanıcının
// tıklayamayacağı bir düğmeyi açık göstermemek amaçlanıyor.

import type { ActiveSapContext, SkillProfile } from "../../app-electron/shared/types";
import type { AppSapAccess, AppSkillAvailability } from "../../app-electron/shared/appsTypes";
import type { TranslationKey } from "../i18n/tr";
import { WRITE_ROLES, WRITE_TIERS, type AppDef, type AppField } from "./catalog";

export interface Reason {
  key: TranslationKey;
  params?: Record<string, string | number>;
  /** Parametre olarak çevrilip konacak alan etiketi. */
  field?: TranslationKey;
}

export type FormValues = Record<string, string | string[]>;

export function appVisibleForRole(app: AppDef, profile: SkillProfile | null): boolean {
  if (!app.writesSap) return true;
  return profile !== null && WRITE_ROLES.includes(profile);
}

/** Kart neden pasif? null = kullanılabilir. */
export function appUnavailableReason(app: AppDef, avail: AppSkillAvailability | null): Reason | null {
  if (!avail) return { key: "apps.reason.checking" };
  if (!avail.profile) return { key: "apps.reason.noRole" };
  for (const skill of app.skills) {
    const info = avail.skills[skill];
    if (!info || !info.known) return { key: "apps.reason.skillMissing", params: { skill } };
    if (!info.inRole) return { key: "apps.reason.notInRole", params: { skill } };
    if (!info.enabled) return { key: "apps.reason.skillOff", params: { skill } };
  }
  return null;
}

export function isFilled(value: string | string[] | undefined): boolean {
  if (Array.isArray(value)) return value.some((v) => v.trim() !== "");
  return typeof value === "string" && value.trim() !== "";
}

/**
 * SAP paket adı: müşteri adı alanı (Z/Y), ad alanlı (/ABC/...) ya da yerel
 * ($...). Biçim denetimi; paketin VAR OLUP OLMADIĞI tahmin edilmiyor, ajan da
 * tahmin etmiyor — yazma turunda kullanıcının yazdığı ad aynen gidiyor.
 */
export function isValidPackage(value: string): boolean {
  const v = value.trim().toUpperCase();
  return /^(?:[ZY][A-Z0-9_]{0,29}|\$[A-Z0-9_]{1,29}|\/[A-Z0-9_]{1,10}\/[A-Z0-9_]{1,20})$/.test(v);
}

/** RAP çıktı klasörünün adı: kullanıcının verdiği ad, küçük harf. Geçersizse null. */
export function rapSlug(name: string): string | null {
  const v = name.trim();
  return /^[A-Za-z][A-Za-z0-9_-]{0,29}$/.test(v) ? v.toLowerCase() : null;
}

function norm(p: string): string {
  return p.replace(/[\\/]+/g, "\\").replace(/\\+$/, "").toLowerCase();
}

/** Yol izinli köklerden birinin altında mı (Windows, büyük/küçük harf duyarsız)? */
export function isUnderRoots(filePath: string, roots: readonly string[]): boolean {
  if (!filePath || /(^|[\\/])\.\.([\\/]|$)/.test(filePath)) return false;
  const f = norm(filePath);
  return roots.some((r) => {
    const root = norm(r);
    return root !== "" && (f === root || f.startsWith(`${root}\\`));
  });
}

function missingField(field: AppField): Reason {
  return { key: "apps.reason.missingField", field: field.label };
}

/** "Oluştur" neden pasif? null = çalıştırılabilir. */
export function runBlocker(app: AppDef, values: FormValues, system: ActiveSapContext | null): Reason | null {
  if (app.system === "required" && !system) return { key: "apps.reason.needSystem" };
  for (const field of app.fields) {
    if (field.required && !isFilled(values[field.id])) return missingField(field);
  }
  if (app.requireAny && !app.requireAny.some((id) => isFilled(values[id]))) return { key: "apps.reason.needAny" };
  for (const field of app.fields) {
    const v = values[field.id];
    if (field.kind === "package" && isFilled(v) && !isValidPackage(String(v))) return { key: "apps.reason.packageInvalid" };
  }
  if (app.flow === "rap" && rapSlug(String(values.ad ?? "")) === null) return { key: "apps.reason.rapNameInvalid" };
  return null;
}

/** Turun SAP erişimi: SAP kullanmayan ya da sistemi seçilmemiş uygulamada kapalı. */
export function runSapAccess(app: AppDef, system: ActiveSapContext | null): AppSapAccess {
  if (app.system === "none" || !system) return "none";
  return "default";
}

/**
 * SAP'ye yazma adımı neden pasif? null = rol, sistem, kademe ve paket uygun
 * (açık onay ayrıca isteniyor, bkz. rapFlow.ts).
 */
export function writeBlocker(input: {
  profile: SkillProfile | null;
  system: ActiveSapContext | null;
  packageName: string;
}): Reason | null {
  if (!input.profile || !WRITE_ROLES.includes(input.profile)) return { key: "apps.rap.reason.role" };
  if (!input.system) return { key: "apps.reason.needSystem" };
  const tier = input.system.tier;
  if (!tier || !WRITE_TIERS.includes(tier)) return { key: "apps.rap.reason.tier", params: { tier: tier ?? "—" } };
  if (!isValidPackage(input.packageName)) return { key: "apps.reason.packageInvalid" };
  return null;
}
