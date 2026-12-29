// Güncellemeler / veri gizlilik / model kanalları.
import type { IpcMain, BrowserWindow } from "electron";
import { checkForUpdates, downloadUpdate, installUpdate, getLastUpdateStatus } from "../updater";
import { buildSummary, clearChatHistory, clearAppLog, revealData } from "../dataPrivacy";
import { listAxetModels, getAxetDefaultAgent, getAxetModelConfig, setAxetModel } from "../axetModels";
import type { AxetModelEntry, AxetModelKind } from "../../shared/types";

export interface UpdatesIpcDeps {
  mainWindowFn: () => BrowserWindow | null;
}

export function registerUpdatesIpc(ipc: Pick<IpcMain, "handle">, deps: UpdatesIpcDeps): void {
  const { mainWindowFn } = deps;

  ipc.handle("updates:check", async () => {
    const mainWindow = mainWindowFn();
    if (!mainWindow) return;
    await checkForUpdates(mainWindow);
  });

  ipc.handle("updates:download", async () => {
    await downloadUpdate();
  });

  ipc.handle("updates:install", async () => {
    await installUpdate();
  });

  ipc.handle("updates:getLastStatus", () => getLastUpdateStatus());

  // Veri ve gizlilik (Is A — 2026-10-17)
  ipc.handle("data:summary", () => {
    try { return buildSummary(); }
    catch { return null; }
  });
  ipc.handle("data:reveal", (_event, kind: "chat" | "log" | "sapWrite" | "axetDb") =>
    revealData(kind).catch(() => {})
  );
  ipc.handle("data:clear", (_event, kind: "chat" | "log") => {
    try {
      if (kind === "chat") return clearChatHistory();
      if (kind === "log") return clearAppLog();
      return { ok: false, error: "veri.ipc.hatasi" };
    } catch {
      return { ok: false, error: "veri.ipc.hatasi" };
    }
  });

  ipc.handle("axetModels:list", () => listAxetModels());
  ipc.handle("axetModels:getCurrent", () => getAxetModelConfig());
  // Sohbet ajanı seçicisinin "axet varsayılanı (<ad>)" etiketi; yalnız okuma.
  ipc.handle("axetChat:defaultAgent", () => getAxetDefaultAgent());
  ipc.handle("axetModels:setCurrent", (_event, kind: AxetModelKind, entry: AxetModelEntry) => setAxetModel(kind, entry));
}
