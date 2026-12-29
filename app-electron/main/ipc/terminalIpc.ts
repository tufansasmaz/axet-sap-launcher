// Terminal kanalları + kabuk ajan izleme + terminal tap kurulumu.
import { randomUUID } from "node:crypto";
import type { IpcMain, BrowserWindow } from "electron";
import {
  createTerminal,
  writeTerminal,
  resizeTerminal,
  disposeTerminal,
  disposeAllTerminals,
  getTerminalBuffer,
  setTerminalTap
} from "../terminalManager";
import { createShellAgentWatch } from "../shellAgentWatch";
import { mt } from "../i18n";
import { appLog } from "../appLog";
import { TERMINAL_MISSING_DIR } from "../../shared/terminalLayout";
import type { AgentMonitor } from "../agentMonitor";
import type { TerminalMode } from "../../shared/types";

export interface TerminalIpcDeps {
  mainWindowFn: () => BrowserWindow | null;
  agentMonitor: AgentMonitor;
  /** true ise ekip köprüsü açık, bekleme yapılabilir. */
  isTeamServerReady: () => boolean;
  /** Ekip köprüsü açılışını beklemek için promise. */
  teamBridgeStart: Promise<void> | null;
  /** Ekip ortam değişkenlerini bir pty kimliğine göre döner. */
  teamBridgeEnv: (ptyId: string) => { env?: Record<string, string>; pathPrepend?: string };
  /** Engines önbelleğinden Claude launcher adını döner. */
  getClaudeLauncherName: () => string;
}

export function registerTerminalIpc(ipc: Pick<IpcMain, "handle" | "on">, deps: TerminalIpcDeps): void {
  const { mainWindowFn, agentMonitor, isTeamServerReady, teamBridgeStart, teamBridgeEnv, getClaudeLauncherName } = deps;

  ipc.handle(
    "terminal:create",
    async (
      _event,
      cwd: string,
      cols: number,
      rows: number,
      shell: TerminalMode,
      initialCommand?: string,
      options?: { createDir?: boolean }
    ) => {
      const mainWindow = mainWindowFn();
      if (!mainWindow) throw new Error(mt("app.windowNotReady"));
      // Tur 10: köprü henüz açılmadıysa (açılış yarışı) en çok 3 sn beklenir.
      if (!isTeamServerReady() && teamBridgeStart) await Promise.race([teamBridgeStart, new Promise((r) => setTimeout(r, 3_000))]);
      if (!mainWindowFn()) throw new Error(mt("app.windowNotReady"));
      const id = randomUUID();
      // Klasör yoksa ve yaratılmaması istendiyse süreç açılmadı.
      const termOptions = { ...(options?.createDir === false ? { createDir: false } : {}), ...teamBridgeEnv(id) };
      if (!createTerminal(mainWindowFn()!, id, cwd, cols, rows, shell, initialCommand, termOptions)) {
        throw new Error(TERMINAL_MISSING_DIR);
      }
      return id;
    }
  );

  // Renderer açılır açılmaz çağırıyor (spec §5.2): Ctrl+R sonrası öksüz
  // kalan kabuklar kapanıyor.
  ipc.handle("terminal:disposeAll", () => {
    disposeAllTerminals();
  });

  // Tur 12: kabukta elle başlatılan motor. Renderer bölmeyi ajan olarak
  // kaydediyor.
  const shellAgentWatch = createShellAgentWatch({
    extraNames: () => {
      const name = getClaudeLauncherName();
      return name ? { [name]: "claude" as const } : {};
    },
    onLaunch: (ptyId, engine, command) => {
      appLog("ajan.kabuktan", { motor: engine });
      const mainWindow = mainWindowFn();
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send("terminal:shellAgent", { ptyId, engine, command });
      }
    }
  });

  ipc.on("terminal:write", (_event, id: string, data: string) => {
    // Kullanıcının tuşları ajan izleyicisine (istem eşleme, "yazıyor" kilidi).
    agentMonitor.onInput(id, data);
    shellAgentWatch.feed(id, data);
    writeTerminal(id, data);
  });

  ipc.on("terminal:resize", (_event, id: string, cols: number, rows: number) => {
    resizeTerminal(id, cols, rows);
  });

  ipc.handle("terminal:dispose", (_event, id: string) => {
    disposeTerminal(id);
  });

  ipc.handle("terminal:getBuffer", (_event, id: string) => {
    return getTerminalBuffer(id);
  });

  // Terminal çıktı/kapanma/boyut olaylarını ajan izleyicisine ve kabuk
  // ajan izleyicisine ilet. Bu registerIpc kapsamına ait kurulum.
  setTerminalTap({
    onOutput: (id, data) => {
      agentMonitor.onOutput(id, data);
      // Tur 13: ↑ ile geçmişten çağrılan motor; açılış imzası ikinci sinyal.
      shellAgentWatch.output(id, data);
    },
    onExit: (id) => {
      agentMonitor.onExit(id);
      shellAgentWatch.forget(id);
    },
    onResize: (id, cols, rows) => agentMonitor.onResize(id, cols, rows)
  });
}
