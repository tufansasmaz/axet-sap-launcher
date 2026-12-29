// Dosya sistemi / Gezgin / pano / içe aktarma / uygulama sürümü kanalları.
import { app, BrowserWindow, clipboard, dialog, shell } from "electron";
import type { IpcMain } from "electron";
import {
  isPathAllowed,
  listAllowedRoots,
  grantUserRoot,
  listDir,
  searchFiles,
  searchContentInFiles,
  cancelContentSearch,
  readTextFile,
  writeTextFile,
  readDocxFile,
  readImageDataUrl,
  openInExplorer,
  openExternal,
  importFiles,
  startWatch,
  stopWatch
} from "../fsExplorer";
import { isExternalOpenAllowed } from "../windowGuard";
import { loadConfig } from "../store";
import { mt } from "../i18n";

export function registerFsIpc(ipc: Pick<IpcMain, "handle">): void {
  // Gezginin gezebileceği köklerin listesi.
  ipc.handle("fs:allowedRoots", () => listAllowedRoots(loadConfig()));

  // Gezgine YENİ bir kök ekler: klasörü işletim sisteminin kendi penceresi seçtiriyor.
  ipc.handle("dialog:pickExplorerRoot", async () => {
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showOpenDialog(win ?? (undefined as any), {
      properties: ["openDirectory"]
    });
    if (result.canceled || result.filePaths.length === 0) return null;
    return grantUserRoot(result.filePaths[0]);
  });

  ipc.handle("fs:listDir", async (_event, dirPath: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, dirPath)) {
      return { ok: false, error: mt("explorer.folderAccessDenied") };
    }
    return listDir(dirPath);
  });

  // `@` dosya bahsi. Aynı kök denetiminden geçiyor.
  ipc.handle("fs:searchFiles", async (_event, root: string, query: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, root)) {
      return { ok: false, entries: [], error: mt("explorer.folderAccessDenied") };
    }
    return searchFiles(root, query);
  });

  ipc.handle("fs:readTextFile", async (_event, filePath: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, filePath)) {
      return { ok: false, error: mt("explorer.fileAccessDenied") };
    }
    return readTextFile(filePath);
  });

  ipc.handle("fs:writeTextFile", async (_event, filePath: string, content: string, allowCreate?: boolean) => {
    const config = loadConfig();
    if (!isPathAllowed(config, filePath)) {
      return { ok: false, error: mt("explorer.fileAccessDenied") };
    }
    // `allowCreate` KONUM izni vermiyor: yol yine izinli köklerin altında olmak zorunda.
    return writeTextFile(filePath, content, allowCreate === true);
  });

  // Klasör izleme — ajan bir dosya yazdığında panel kendiliğinden tazelensin.
  ipc.handle("fs:watchDir", async (event, id: string, dirPath: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, dirPath)) {
      return { ok: false, error: mt("explorer.folderAccessDenied") };
    }
    return startWatch(id, dirPath, () => {
      // Pencere kapanmışsa gönderme — kapanan bir webContents'e mesaj yollamak
      // yakalanmayan bir hata fırlatır.
      if (event.sender.isDestroyed()) {
        stopWatch(id);
        return;
      }
      event.sender.send("fs:changed", id);
    });
  });

  ipc.handle("fs:unwatchDir", async (_event, id: string) => {
    stopWatch(id);
    return { ok: true };
  });

  ipc.handle("fs:readDocx", async (_event, filePath: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, filePath)) {
      return { ok: false, error: mt("explorer.fileAccessDenied") };
    }
    return readDocxFile(filePath);
  });

  ipc.handle("fs:readImageDataUrl", async (_event, filePath: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, filePath)) {
      return { ok: false, error: mt("explorer.fileAccessDenied") };
    }
    return readImageDataUrl(filePath);
  });

  ipc.handle("fs:openInExplorer", async (_event, filePath: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, filePath)) return;
    return openInExplorer(filePath);
  });

  ipc.handle("fs:openExternal", async (_event, filePath: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, filePath)) return;
    return openExternal(filePath);
  });

  // axet.flows (Live) — harici bir Node-RED tabanlı Designer host'unu sistem
  // tarayıcısında açmak için. Sadece http(s):// ve mailto: URL'lerine izin verir.
  ipc.handle("shell:openUrl", async (_event, url: string) => {
    if (!isExternalOpenAllowed(url)) {
      return { ok: false, error: "Sadece http://, https:// veya mailto: URL'lerine izin verilir." };
    }
    await shell.openExternal(url);
    return { ok: true };
  });

  // Panoya YAZMA — tarayıcı API'si düşerse kullanılan yedek yol.
  // Yalnızca YAZIYOR: pano okuma bilinçli olarak burada yok.
  ipc.handle("clipboard:writeText", async (_event, text: string) => {
    if (typeof text !== "string") return { ok: false, error: mt("app.clipboardNotAString") };
    await clipboard.writeText(text);
    return { ok: true };
  });

  ipc.handle("fs:importFiles", async (_event, destDir: string, sourcePaths: string[]) => {
    const config = loadConfig();
    if (!isPathAllowed(config, destDir)) {
      return { ok: false, error: mt("explorer.folderAccessDenied") };
    }
    return importFiles(destDir, sourcePaths);
  });

  ipc.handle("dialog:pickFiles", async () => {
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showOpenDialog(win ?? (undefined as any), {
      properties: ["openFile", "multiSelections"]
    });
    if (result.canceled || result.filePaths.length === 0) return [];
    return result.filePaths;
  });

  // İçerik araması: dosyaların içinde metin arar.
  ipc.handle("fs:searchContent", async (_event, requestId: string, root: string, query: string) => {
    const config = loadConfig();
    if (!isPathAllowed(config, root)) {
      return { ok: false, hits: [], error: mt("explorer.folderAccessDenied") };
    }
    return searchContentInFiles(root, query, requestId);
  });

  ipc.handle("fs:cancelSearchContent", async (_event, requestId: string) => {
    cancelContentSearch(requestId);
    return { ok: true };
  });

  ipc.handle("app:getVersion", () => app.getVersion());
}
