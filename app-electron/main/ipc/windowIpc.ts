// Pencere kontrol kanalları: küçült, büyüt/geri-al, kapat, durum, diyalog.
import { BrowserWindow, dialog } from "electron";
import type { IpcMain } from "electron";

export interface WindowIpcDeps {
  mainWindowFn: () => BrowserWindow | null;
}

export function registerWindowIpc(ipc: Pick<IpcMain, "handle">, deps: WindowIpcDeps): void {
  const { mainWindowFn } = deps;

  ipc.handle("dialog:pickFolder", async () => {
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showOpenDialog(win ?? (undefined as any), {
      properties: ["openDirectory", "createDirectory"]
    });
    if (result.canceled || result.filePaths.length === 0) return null;
    return result.filePaths[0];
  });

  ipc.handle("window:minimize", () => {
    mainWindowFn()?.minimize();
  });

  ipc.handle("window:toggleMaximize", () => {
    const win = mainWindowFn();
    if (!win) return false;
    if (win.isMaximized()) {
      win.unmaximize();
    } else {
      win.maximize();
    }
    return win.isMaximized();
  });

  ipc.handle("window:close", () => {
    mainWindowFn()?.close();
  });

  ipc.handle("window:isMaximized", () => mainWindowFn()?.isMaximized() ?? false);
}
