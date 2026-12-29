// Uygulama şablonları — saf mantık (kayıt/doğrulama/sır süzgeci).
// React durumu appsStore.tsx'te yönetiliyor; bu dosya test edilebilir.

import { noteHasSecrets } from "../lib/noteSecrets";
import { APPS, type AppDef } from "./catalog";
import type { FormValues } from "./access";
import type { AppTemplate } from "../../app-electron/shared/appTemplatesTypes";

export type { AppTemplate };

/** İçe aktarmada kabul edilen en büyük şablon sayısı. */
export const MAX_TEMPLATES = 500;
/** Şablon adı karakter sınırı. */
export const MAX_TEMPLATE_NAME = 100;

// ─── Sır süzgeci ─────────────────────────────────────────────────────────────

/**
 * Sır içerdiği tahmin edilen alan değerlerini şablona kaydetme.
 * Mevcut `noteHasSecrets` yardımcısını (lib/noteSecrets.ts) kullanır.
 * `files` alanları (string[]) sır taşıyamaz — dosya yolu; atlanmaz.
 */
export function filterTemplateSecrets(values: FormValues, app: AppDef): FormValues {
  const result: FormValues = {};
  for (const field of app.fields) {
    const val = values[field.id];
    if (val === undefined) continue;
    if (typeof val === "string") {
      if (noteHasSecrets(val)) continue;
      result[field.id] = val;
    } else {
      // string[] — dosya yolu listesi; sır içeremez
      result[field.id] = val;
    }
  }
  return result;
}

// ─── İçe aktarma doğrulaması ──────────────────────────────────────────────────

/**
 * Windows / Unix mutlak dosya yolu mu? Başka makineden gelmiş olabilir.
 * Temizlenecek değerler için kullanılır.
 */
function looksLikePath(value: string): boolean {
  const v = value.trim();
  return /^[A-Za-z]:[/\\]/.test(v) || /^\\\\/u.test(v) || /^\/[a-zA-Z/]/.test(v);
}

/**
 * İçe aktarılan değerleri temizle:
 *   - `files` alanları → [] (makineye özgü yollar)
 *   - Mutlak yola benzeyen metin alanları → ""
 */
export function sanitizeImportedValues(values: FormValues, app: AppDef): FormValues {
  const result: FormValues = {};
  for (const field of app.fields) {
    const val = values[field.id];
    if (val === undefined) continue;
    if (field.kind === "files") {
      result[field.id] = [];
    } else if (typeof val === "string") {
      result[field.id] = looksLikePath(val) ? "" : val;
    } else {
      result[field.id] = val;
    }
  }
  return result;
}

/**
 * Ham JSON'dan şablon listesi çıkarır. Bilinmeyen uygulama id'leri,
 * bilinmeyen alanlar ve bozuk girişler sessizce atılır.
 * Dosya yolları ve sır içerikli değerler temizlenir.
 */
export function validateImportedTemplates(raw: unknown): AppTemplate[] {
  if (!Array.isArray(raw)) return [];
  const result: AppTemplate[] = [];
  for (const item of raw) {
    if (typeof item !== "object" || item === null) continue;
    const r = item as Record<string, unknown>;

    const id = typeof r.id === "string" ? r.id.trim() : "";
    const appId = typeof r.appId === "string" ? r.appId.trim() : "";
    const rawName = typeof r.name === "string" ? r.name.trim().slice(0, MAX_TEMPLATE_NAME) : "";
    const createdAt = typeof r.createdAt === "number" ? r.createdAt : Date.now();

    if (!id || !appId || !rawName) continue;

    const app = APPS.find((a) => a.id === appId);
    if (!app) continue;

    const rawValues = r.values;
    if (typeof rawValues !== "object" || rawValues === null || Array.isArray(rawValues)) continue;

    const knownFieldIds = new Set(app.fields.map((f) => f.id));
    const values: FormValues = {};
    for (const [key, val] of Object.entries(rawValues as Record<string, unknown>)) {
      if (!knownFieldIds.has(key)) continue;
      if (typeof val === "string") {
        values[key] = val;
      } else if (Array.isArray(val) && val.every((v) => typeof v === "string")) {
        values[key] = val as string[];
      }
    }

    // Dosya yollarını temizle + sırları kaldır
    const sanitized = sanitizeImportedValues(filterTemplateSecrets(values, app), app);

    result.push({ id, appId, name: rawName, values: sanitized, createdAt });
    if (result.length >= MAX_TEMPLATES) break;
  }
  return result;
}
