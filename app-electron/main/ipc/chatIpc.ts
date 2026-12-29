// Sohbet / eklenti / oturum / istatistik / dışa aktarma kanalları.
import { app, BrowserWindow, dialog, shell } from "electron";
import path from "node:path";
import { promises as fs, existsSync, readdirSync, statSync } from "node:fs";
import { randomUUID } from "node:crypto";
import type { IpcMain } from "electron";
import {
  sendChatMessage,
  answerChatQuestion,
  releaseApprovalWait,
  cancelChatMessage,
  closeChatSession,
  prewarmChat,
  resetChatHistory
} from "../axetChat";
import { recoverAnswer } from "../axetChatRecovery";
import { readBinding } from "../axetSessionBinding";
import { axetUpdateAvailable } from "../axetCodeVersion";
import { readAttachmentPreview, saveClipboardAttachment } from "../chatAttachments";
import { loadChatSessions, saveChatSessions } from "../chatStore";
import { isPathAllowed } from "../fsExplorer";
import { loadConfig } from "../store";
import { attachmentOpenAction } from "../attachmentOpen";
import { sessionPeriodStats } from "../axetSessionDb";
import { writeChatDocx } from "../chatDocxWriter";
import { mt } from "../i18n";
import type { AxetChatMessage, AxetModelEntry, ChatSessionsState } from "../../shared/types";

export type ShowChatNotificationFn = (chatId: string, kind: "answer" | "error" | "cancelled" | "askUser") => void;

export interface ChatIpcDeps {
  mainWindowFn: () => BrowserWindow | null;
  showChatNotification: ShowChatNotificationFn;
}

export function registerChatIpc(ipc: Pick<IpcMain, "handle">, deps: ChatIpcDeps): void {
  const { mainWindowFn, showChatNotification } = deps;

  // Cevap ÜRETİLDİKÇE `axetChat:chunk` ile pencereye push ediliyor.
  ipc.handle(
    "axetChat:send",
    async (
      _event,
      requestId: string,
      chatId: string,
      cwd: string,
      model: AxetModelEntry | null,
      history: AxetChatMessage[],
      message: string,
      agent?: unknown
    ) => {
      // askUser bildirimi: tur başına en fazla bir bildirim (callId tekrarı yok).
      const notifiedAskUserCallIds = new Set<string>();
      const onActivity: Parameters<typeof sendChatMessage>[7] = (activity) => {
        mainWindowFn()?.webContents.send("axetChat:activity", requestId, activity);
        if (activity.phase === "askUser") {
          const callId = (activity as { callId?: string }).callId ?? "";
          if (!notifiedAskUserCallIds.has(callId)) {
            notifiedAskUserCallIds.add(callId);
            showChatNotification(chatId, "askUser");
          }
        }
      };

      const result = await sendChatMessage(
        requestId,
        chatId,
        cwd,
        model,
        history,
        message,
        (text) => mainWindowFn()?.webContents.send("axetChat:chunk", requestId, text),
        onActivity,
        (progress) => mainWindowFn()?.webContents.send("axetChat:progress", requestId, progress),
        typeof agent === "string" ? agent : null
      );

      // Tur sonu bildirimi.
      const kind = result.cancelled ? "cancelled" : result.ok ? "answer" : "error";
      showChatNotification(chatId, kind);

      return result;
    }
  );

  // Isıtma: taslak yazılırken/sohbet açılınca istemsiz bir `run` süreci.
  ipc.handle(
    "axetChat:prewarm",
    (_event, chatId: string, cwd: string, model: AxetModelEntry | null, draft: string, history: AxetChatMessage[], agent?: unknown) =>
      prewarmChat(chatId, cwd, model, draft, Array.isArray(history) ? history : [], typeof agent === "string" ? agent : null)
  );

  ipc.handle("axetChat:cancel", (_event, requestId: string) => {
    cancelChatMessage(requestId);
  });

  // Uygulama tur ortasında kapandıysa cevabı axet-code'un kendi veritabanından geri getirir.
  ipc.handle(
    "axetChat:recoverAnswer",
    (_event, cwd: string, prompt: string, promptAtMs: number, chatId?: string) => {
      const binding = chatId ? readBinding(chatId) : null;
      return recoverAnswer(cwd, prompt, promptAtMs, binding && binding.cwd === cwd ? binding.sessionId : null);
    }
  );

  // Ajanın sorusunun cevabı: aynı oturuma yeni bir tur olarak gidiyor.
  ipc.handle(
    "axetChat:answerQuestion",
    (_event, requestId: string, optionIndex: number | number[], customText?: string) =>
      answerChatQuestion(requestId, optionIndex, customText)
  );

  // Kullanıcı SAP yazma onayı beklenirken yeni mesaj yazdı.
  ipc.handle("axetChat:releaseApprovalWait", (_event, requestId: string) =>
    typeof requestId === "string" ? releaseApprovalWait(requestId) : false
  );

  // Sohbet silindi: bağlı oturum bırakılıyor.
  ipc.handle("axetChat:closeSession", (_event, chatId: string) => {
    closeChatSession(chatId);
  });

  // Mesaj düzenlendiğinde/cevap yeniden üretildiğinde ajanın hafızasını da geri sar.
  ipc.handle("axetChat:resetHistory", (_event, chatId: string) => resetChatHistory(chatId));

  // Duyuru her turun stderr'inden okunuyor ve kalıcı.
  ipc.handle("axetChat:updateAvailable", () => axetUpdateAvailable());

  ipc.handle("chatAttachments:save", (_event, fileName: string, base64Data: string) =>
    saveClipboardAttachment(fileName, base64Data)
  );
  ipc.handle("chatAttachments:preview", (_event, filePath: string) => readAttachmentPreview(filePath));

  // Ek çipinden "dışarıda aç": kök dışındaki belge/görsel açılıyor.
  ipc.handle("chatAttachments:open", async (_event, filePath: unknown): Promise<boolean> => {
    const exists = typeof filePath === "string" && path.isAbsolute(filePath) && existsSync(filePath);
    const action = attachmentOpenAction(filePath, exists && isPathAllowed(loadConfig(), filePath as string), exists);
    if (action === "none") return false;
    try {
      if (action === "reveal") {
        shell.showItemInFolder(filePath as string);
        return true;
      }
      return (await shell.openPath(filePath as string)) === "";
    } catch {
      return false;
    }
  });

  // Sohbet geçmişi kalıcılığı.
  ipc.handle("chatSessions:load", () => loadChatSessions());
  ipc.handle("chatSessions:save", (_event, state: ChatSessionsState) => saveChatSessions(state));

  // Dashboard jeton istatistikleri.
  ipc.handle("axet:sessionStats", () => {
    const cfg = loadConfig();
    const workspaceDir = cfg.axetWorkspaceDir;
    if (!workspaceDir || !existsSync(workspaceDir)) return { today: null, week: null };
    // Proje klasörlerini tara (maks 3 kat derinlik, node_modules atlanır).
    const dbPaths: string[] = [];
    const collectDbs = (dir: string, depth: number) => {
      try {
        const candidate = path.join(dir, ".axet-code", "axet-code.db");
        if (existsSync(candidate)) dbPaths.push(candidate);
        if (depth >= 3) return;
        for (const child of readdirSync(dir)) {
          if (child === "node_modules" || child.startsWith(".")) continue;
          const full = path.join(dir, child);
          try { if (statSync(full).isDirectory()) collectDbs(full, depth + 1); } catch { /* atla */ }
        }
      } catch { /* okuma hatası atla */ }
    };
    collectDbs(workspaceDir, 0);
    if (dbPaths.length === 0) return { today: null, week: null };
    const nowSec = Math.floor(Date.now() / 1000);
    const todayStart = Math.floor(new Date().setHours(0, 0, 0, 0) / 1000);
    const weekStart = nowSec - 7 * 24 * 3600;
    type PeriodAcc = { tokens: number; sessions: number; durationsSum: number; durationsCount: number };
    const acc: { today: PeriodAcc; week: PeriodAcc } = {
      today: { tokens: 0, sessions: 0, durationsSum: 0, durationsCount: 0 },
      week: { tokens: 0, sessions: 0, durationsSum: 0, durationsCount: 0 }
    };
    for (const dbPath of dbPaths) {
      const t = sessionPeriodStats(dbPath, todayStart, nowSec + 86400);
      acc.today.tokens += t.tokens; acc.today.sessions += t.sessions;
      if (t.avgDurationSec != null) { acc.today.durationsSum += t.avgDurationSec * t.sessions; acc.today.durationsCount += t.sessions; }
      const w = sessionPeriodStats(dbPath, weekStart, nowSec + 86400);
      acc.week.tokens += w.tokens; acc.week.sessions += w.sessions;
      if (w.avgDurationSec != null) { acc.week.durationsSum += w.avgDurationSec * w.sessions; acc.week.durationsCount += w.sessions; }
    }
    const toResult = (a: PeriodAcc) =>
      a.sessions === 0 ? null : {
        tokens: a.tokens, sessions: a.sessions,
        avgDurationSec: a.durationsCount > 0 ? Math.round(a.durationsSum / a.durationsCount) : null
      };
    return { today: toResult(acc.today), week: toResult(acc.week) };
  });

  // Sohbeti dosyaya aktar — PDF ya da Markdown.
  ipc.handle("chat:export", async (_event, suggestedName: string, payload: { title: string; markdown: string; html: string }) => {
    const win = BrowserWindow.getFocusedWindow();
    const result = await dialog.showSaveDialog(win ?? (undefined as any), {
      title: mt("dialog.exportChat"),
      defaultPath: suggestedName,
      filters: [
        { name: "PDF", extensions: ["pdf"] },
        { name: mt("dialog.exportChatWord"), extensions: ["docx"] },
        { name: "Markdown", extensions: ["md"] }
      ]
    });
    if (result.canceled || !result.filePath) return { canceled: true };
    try {
      const fp = result.filePath.toLowerCase();
      if (fp.endsWith(".pdf")) {
        await writeChatPdf(result.filePath, payload.html);
      } else if (fp.endsWith(".docx")) {
        await writeChatDocx(payload.markdown, payload.title, result.filePath);
      } else {
        await fs.writeFile(result.filePath, payload.markdown, "utf-8");
      }
      shell.showItemInFolder(result.filePath);
      return { canceled: false, filePath: result.filePath };
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      dialog.showErrorBox(mt("dialog.exportChatFailed"), message);
      return { canceled: false, error: message };
    }
  });
}

// Sohbeti PDF'e basar. HTML belgesi renderer'da üretiliyor (bkz. chatPrint.ts);
// burada yalnızca "belgeyi bir sayfaya yerleştir ve kağıda dök" adımı var.
// AYRI, GİZLİ BİR PENCEREDE basılıyor — uygulamanın kendi penceresinde değil.
async function writeChatPdf(filePath: string, html: string): Promise<void> {
  const tempPath = path.join(app.getPath("temp"), `axet-sohbet-${randomUUID()}.html`);
  await fs.writeFile(tempPath, html, "utf-8");
  const printWindow = new BrowserWindow({
    show: false,
    webPreferences: { javascript: false, nodeIntegration: false, contextIsolation: true }
  });
  try {
    await printWindow.loadFile(tempPath);
    const pdf = await printWindow.webContents.printToPDF({
      pageSize: "A4",
      printBackground: true,
      margins: { top: 0.6, bottom: 0.6, left: 0.55, right: 0.55 }
    });
    await fs.writeFile(filePath, pdf);
  } finally {
    printWindow.destroy();
    await fs.unlink(tempPath).catch(() => undefined);
  }
}
