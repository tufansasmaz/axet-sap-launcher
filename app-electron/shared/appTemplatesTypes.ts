// Uygulama şablonları — ana süreç ve renderer arasında paylaşılan tipler.

export interface AppTemplate {
  /** Rastgele UUID (crypto.randomUUID). */
  id: string;
  /** Katalogdaki AppDef.id. */
  appId: string;
  /** Kullanıcının verdiği ad. */
  name: string;
  /** Form alanı değerleri; sır içeren alanlar kaydedilmez. */
  values: Record<string, string | string[]>;
  createdAt: number;
}

export interface AppTemplatesLoadResult {
  ok: boolean;
  templates: AppTemplate[];
  /** Bozuk dosya yedeklenip boş başlandıysa yedek yolu. */
  recoveredFrom?: string;
  error?: string;
}

export interface AppTemplatesSaveResult {
  ok: boolean;
  error?: string;
}

export interface AppTemplatesExportResult {
  ok: boolean;
  canceled?: boolean;
  path?: string;
  error?: string;
}

/** Main süreçten ham JSON döner; doğrulama renderer'da yapılır. */
export interface AppTemplatesImportResult {
  ok: boolean;
  canceled?: boolean;
  raw?: unknown;
  error?: string;
}
