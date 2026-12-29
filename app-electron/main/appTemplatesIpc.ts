// Uygulama şablonları — userData/app-templates.json saklama ve dışa/içe aktarma.
//
// Desen: manualSystems.ts ile birebir aynı: atomik yazma, bozuk dosyada
// yedekle + boş başla. Doğrulama renderer'da (src/apps/appTemplates.ts).

import { app, dialog, ipcMain, BrowserWindow } from "electron";
import {
  existsSync,
  mkdirSync,
  readFileSync,
  renameSync,
  unlinkSync,
  writeFileSync
} from "node:fs";
import path from "node:path";
import type { AppTemplate, AppTemplatesLoadResult, AppTemplatesSaveResult, AppTemplatesExportResult, AppTemplatesImportResult } from "../shared/appTemplatesTypes";
import { mt } from "./i18n";

function templatesPath(): string {
  return path.join(app.getPath("userData"), "app-templates.json");
}

/** Atomik yazma: .tmp → rename. */
function saveTemplates(templates: AppTemplate[]): void {
  const file = templatesPath();
  mkdirSync(path.dirname(file), { recursive: true });
  const payload = JSON.stringify(templates, null, 2);
  const tmp = `${file}.tmp`;
  try {
    writeFileSync(tmp, payload, "utf-8");
    renameSync(tmp, file);
  } catch {
    try { if (existsSync(tmp)) unlinkSync(tmp); } catch { /* noop */ }
    throw new Error("Şablonlar kaydedilemedi");
  }
}

export function registerAppTemplatesIpc(): void {
  ipcMain.handle("appTemplates:load", (): AppTemplatesLoadResult => {
    const file = templatesPath();
    if (!existsSync(file)) return { ok: true, templates: [] };
    try {
      const parsed: unknown = JSON.parse(readFileSync(file, "utf-8"));
      const templates = Array.isArray(parsed) ? (parsed as AppTemplate[]) : [];
      return { ok: true, templates };
    } catch (err) {
      // Bozuk dosya: yedekle, boş başla.
      const backup = `${file}.bozuk-${Date.now()}`;
      try { renameSync(file, backup); } catch { /* noop */ }
      return { ok: false, templates: [], recoveredFrom: backup, error: (err as Error).message };
    }
  });

  ipcMain.handle("appTemplates:save", (_event, templates: unknown): AppTemplatesSaveResult => {
    try {
      if (!Array.isArray(templates)) return { ok: false, error: "Geçersiz veri" };
      saveTemplates(templates as AppTemplate[]);
      return { ok: true };
    } catch (err) {
      return { ok: false, error: (err as Error).message };
    }
  });

  ipcMain.handle("appTemplates:export", async (): Promise<AppTemplatesExportResult> => {
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showSaveDialog(win ?? (undefined as never), {
      title: mt("dialog.exportAppTemplates"),
      defaultPath: "ntt-studio-sablonlar.json",
      filters: [{ name: "JSON", extensions: ["json"] }]
    });
    if (result.canceled || !result.filePath) return { ok: false, canceled: true };
    try {
      const file = templatesPath();
      const payload = existsSync(file) ? readFileSync(file, "utf-8") : "[]";
      writeFileSync(result.filePath, payload, "utf-8");
      return { ok: true, path: result.filePath };
    } catch (err) {
      return { ok: false, error: (err as Error).message };
    }
  });

  ipcMain.handle("appTemplates:import", async (): Promise<AppTemplatesImportResult> => {
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showOpenDialog(win ?? (undefined as never), {
      title: mt("dialog.importAppTemplates"),
      properties: ["openFile"],
      filters: [{ name: "JSON", extensions: ["json"] }]
    });
    if (result.canceled || result.filePaths.length === 0) return { ok: false, canceled: true };
    try {
      const raw = readFileSync(result.filePaths[0], "utf-8");
      if (raw.length > 512 * 1024) return { ok: false, error: "Dosya çok büyük (> 512 KB)" };
      const parsed: unknown = JSON.parse(raw);
      return { ok: true, raw: parsed };
    } catch (err) {
      return { ok: false, error: (err as Error).message };
    }
  });
}
