// Ajan motorlarının kurulu olup olmadığı ve axet-code'un kendi ajan listesi
// (spec 2026-10-17 ajan-alani §3, §10, §14.2).
//
// Süreç çağrıları enjekte ediliyor: testte gerçek `where` ya da axet-code
// çalışmıyor. Hiçbir yol hata fırlatmıyor; sondaj patlarsa motor "kurulu
// değil" sayılıyor ve ajan listesi yerleşik beşe düşüyor.
import { execFile } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { AGENT_ENGINES } from "../shared/agentEngines";
import { AGENT_ENGINE_IDS, type AgentEngineInfo, type AxetAgentEntry } from "../shared/agentTypes";
import { axetSpawnEnv } from "./axetSpawnEnv";
import { axetCodeVersion, compareVersions, type AxetBinaryStatus } from "./axetCodeVersion";
import type { ClaudeLauncher } from "./claudeInstall";

export interface EngineProbeDeps {
  where(binary: string): Promise<boolean>;
  axetStatus(): Promise<AxetBinaryStatus>;
  axetMessage(status: AxetBinaryStatus): string | null;
  /** Araçlar ekranı için yol ve sürüm (Tur 3); yoksa yalnız kurulu/değil. Fırlatırsa yok sayılır. */
  details?(binary: string): Promise<EngineDetails>;
  /** Tur 10: Claude'un kurumsal başlatıcısı (claudeInstall.detectClaudeLauncher); yoksa null. */
  claudeLauncher?(): ClaudeLauncher | null;
  /** Başlatıcı notu (ana süreç dili). */
  launcherNote?(launcher: ClaudeLauncher): string;
}

export interface EngineDetails {
  path?: string;
  version?: string;
}

async function detailsOf(deps: EngineProbeDeps, binary: string): Promise<EngineDetails> {
  if (!deps.details) return {};
  try {
    const found = await deps.details(binary);
    const out: EngineDetails = {};
    if (found?.path) out.path = String(found.path).slice(0, 400);
    if (found?.version) out.version = String(found.version).slice(0, 40);
    return out;
  } catch {
    return {};
  }
}

export async function detectEngines(deps: EngineProbeDeps): Promise<AgentEngineInfo[]> {
  const out: AgentEngineInfo[] = [];
  for (const id of AGENT_ENGINE_IDS) {
    // Özel komut ajan başına farklı: başlatırken komutun ilk parçası aranıyor.
    if (id === "ozel") {
      out.push({ id, installed: true, blocked: false });
      continue;
    }
    if (id === "axet-code") {
      let status: AxetBinaryStatus;
      try {
        status = await deps.axetStatus();
      } catch {
        status = { kind: "missing" };
      }
      const note = deps.axetMessage(status);
      const installedAxet = status.kind !== "missing";
      // Sürüm axet-code'un kendi sondajından; yol `where`dan.
      // Bozuk exe'nin `--version`'ı da çalıştırılmıyor (axetExe.ts).
      const found = installedAxet && status.kind !== "broken" ? await detailsOf(deps, "axet-code") : {};
      const version = status.kind === "ok" || status.kind === "old" ? status.version : undefined;
      out.push({
        id,
        installed: installedAxet,
        blocked: status.kind === "missing" || status.kind === "broken",
        ...(note ? { note } : {}),
        ...(found.path ? { path: found.path } : {}),
        ...(version ? { version } : {})
      });
      continue;
    }
    let installed = false;
    try {
      installed = await deps.where(AGENT_ENGINES[id].binary ?? id);
    } catch {
      installed = false;
    }
    const found = installed ? await detailsOf(deps, AGENT_ENGINES[id].binary ?? id) : {};
    // Tur 10: Claude PATH'te olmasa da kurumsal başlatıcısı varsa kurulu sayılır ("Kur" görünmez).
    let launcher: ClaudeLauncher | null = null;
    if (id === "claude" && deps.claudeLauncher) {
      try {
        launcher = deps.claudeLauncher();
      } catch {
        launcher = null;
      }
    }
    if (launcher) {
      let note = "";
      try {
        note = deps.launcherNote?.(launcher) ?? "";
      } catch {
        note = "";
      }
      out.push({
        id,
        installed: true,
        blocked: false,
        ...found,
        ...(found.path ? {} : { path: launcher.path }),
        launcher: { name: launcher.name, path: launcher.path, provider: launcher.provider },
        ...(note ? { note } : {})
      });
      continue;
    }
    out.push({ id, installed, blocked: !installed, ...found });
  }
  return out;
}

/** `--version` çıktısındaki ilk sürüm (1.2.3, 1.2.3-beta.1). */
export function parseVersion(text: string): string | null {
  const m = /(\d+\.\d+\.\d+(?:[-+][\w.]+)?)/.exec(text);
  return m ? m[1] : null;
}

/** `where` sonuçlarından çalıştırılacak olan: .exe önce, sonra .cmd, sonra ilki. */
export function pickBinary(lines: readonly string[]): string | null {
  const list = lines.map((l) => l.trim()).filter(Boolean);
  return list.find((l) => /\.exe$/i.test(l)) ?? list.find((l) => /\.cmd$/i.test(l)) ?? list[0] ?? null;
}

/**
 * npm kabuğu (.cmd) kabuksuz çalıştırılamıyor; sürüm, kabuğun gösterdiği
 * paketin package.json'undan okunuyor. Program ÇALIŞTIRILMIYOR.
 */
export function shimPackageVersion(cmdPath: string, read: (file: string) => string): string | null {
  try {
    const shim = read(cmdPath);
    const m = /node_modules[\\/]((?:@[^\\/"%\s]+[\\/])?[^\\/"%\s]+)/.exec(shim);
    if (!m) return null;
    const pkg = m[1].split(/[\\/]/);
    if (pkg.some((part) => part === ".." || part === ".")) return null;
    const file = path.join(path.dirname(cmdPath), "node_modules", ...pkg, "package.json");
    const parsed = JSON.parse(read(file)) as { version?: unknown };
    return typeof parsed.version === "string" ? parseVersion(parsed.version) : null;
  } catch {
    return null;
  }
}

function whereAll(name: string): Promise<string[]> {
  if (!SAFE_BINARY.test(name)) return Promise.resolve([]);
  return new Promise((resolve) => {
    try {
      execFile("where", [name], { timeout: 5_000, windowsHide: true }, (error, stdout) =>
        resolve(error ? [] : String(stdout).split(/\r?\n/))
      );
    } catch {
      resolve([]);
    }
  });
}

/** Yol + sürüm. .exe `--version` ile (kabuk yok, 5 sn), .cmd package.json'dan. */
export async function engineDetails(binary: string): Promise<EngineDetails> {
  const file = pickBinary(await whereAll(binary.trim()));
  if (!file) return {};
  if (/\.(cmd|bat)$/i.test(file)) {
    const version = shimPackageVersion(file, (f) => readFileSync(f, "utf8"));
    return version ? { path: file, version } : { path: file };
  }
  if (!/\.exe$/i.test(file)) return { path: file };
  const version = await new Promise<string | null>((resolve) => {
    try {
      execFile(file, ["--version"], { timeout: 5_000, windowsHide: true, shell: false, maxBuffer: 64 * 1024 }, (_error, stdout, stderr) =>
        resolve(parseVersion(`${String(stdout ?? "")}\n${String(stderr ?? "")}`))
      );
    } catch {
      resolve(null);
    }
  });
  return version ? { path: file, version } : { path: file };
}

const SAFE_BINARY = /^[\w.-]+$/;

/** Program PATH'te mi (`where`). Yol verilmişse dosyanın varlığı. */
export function whereOnPath(binary: string): Promise<boolean> {
  const name = binary.trim();
  if (!name) return Promise.resolve(false);
  if (/[\\/]/.test(name)) return Promise.resolve(existsSync(name));
  if (!SAFE_BINARY.test(name)) return Promise.resolve(false);
  return new Promise((resolve) => {
    try {
      execFile("where", [name], { timeout: 5_000, windowsHide: true }, (error) => resolve(!error));
    } catch {
      resolve(false);
    }
  });
}

/** Liste okunamazsa gösterilen yerleşik ajanlar (spec §14.2). */
export const BUILTIN_AXET_AGENTS: AxetAgentEntry[] = ["coder", "task", "guide", "security", "agent-builder"].map((name) => ({
  name,
  scope: "builtin",
  permissions: "ask (default)",
  description: ""
}));

const AGENT_NAME = /^[A-Za-z0-9][\w.-]*$/;

function text(value: unknown, max: number): string {
  return typeof value === "string" ? value.trim().slice(0, max) : "";
}

const AGENT_MODES = new Set(["primary", "subagent", "all"]);

/**
 * Ajan tanım dosyasının ön bilgisindeki `mode:` (yalnız `---` blokları arası;
 * gövde sayılmaz). Okunamazsa ya da tanınmayan değerse undefined.
 */
export function agentModeFromFile(file: string, read: (p: string) => string = (p) => readFileSync(p, "utf8")): string | undefined {
  try {
    const text = read(file).replace(/^\uFEFF/, "");
    const fm = /^---\r?\n([\s\S]*?)\r?\n---/.exec(text);
    if (!fm) return undefined;
    const m = /^mode:\s*["']?([A-Za-z]+)["']?\s*$/m.exec(fm[1]);
    const mode = m?.[1]?.toLowerCase();
    return mode && AGENT_MODES.has(mode) ? mode : undefined;
  } catch {
    return undefined;
  }
}

/**
 * Ajan tan\u0131m dosyas\u0131n\u0131n `tools:` listesi `mcp` i\u00E7ermiyor mu?
 * - `false`: liste tan\u0131ml\u0131 ve `mcp` yok \u2192 MCP/SAP ara\u00E7lar\u0131 kullan\u0131lamaz.
 * - `true`:  liste tan\u0131ml\u0131 ve `mcp` var \u2192 MCP eri\u015Fimi a\u00E7\u0131k.
 * - `undefined`: liste tan\u0131ml\u0131 de\u011Fil ya da dosya okunamad\u0131 \u2192 k\u0131s\u0131tlama yok say.
 *
 * Hem sat\u0131r i\u00E7i (`tools: [view, grep]`) hem de blok (`tools:\n  - view`) YAML
 * bi\u00E7imini destekler; `mcp` s\u00F6zc\u00FCk s\u0131n\u0131r\u0131yla e\u015Fleniyor.
 */
export function agentMcpAllowedFromFile(
  file: string,
  read: (p: string) => string = (p) => readFileSync(p, "utf8")
): boolean | undefined {
  try {
    const text = read(file).replace(/^\uFEFF/, "");
    const fm = /^---\r?\n([\s\S]*?)\r?\n---/.exec(text);
    if (!fm) return undefined;
    const body = fm[1];
    const toolsIdx = body.search(/^tools\s*:/m);
    if (toolsIdx === -1) return undefined; // tools: tan\u0131ml\u0131 de\u011Fil \u2192 k\u0131s\u0131tlama yok
    // tools: sat\u0131r\u0131ndan ba\u015Fla; girintili devam sat\u0131rlar\u0131n\u0131 da al
    const rest = body.slice(toolsIdx);
    const firstNewline = rest.indexOf("\n");
    const toolsBlock =
      firstNewline === -1
        ? rest
        : (() => {
            const after = rest.slice(firstNewline + 1);
            const nextPeer = after.search(/^[^\s]/m);
            return nextPeer === -1 ? rest : rest.slice(0, firstNewline + 1 + nextPeer);
          })();
    return /\bmcp\b/.test(toolsBlock);
  } catch {
    return undefined;
  }
}

export function parseAxetAgentList(raw: string, read?: (p: string) => string): AxetAgentEntry[] {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  const seen = new Set<string>();
  const out: AxetAgentEntry[] = [];
  for (const item of parsed) {
    if (!item || typeof item !== "object") continue;
    const record = item as Record<string, unknown>;
    const name = text(record.name, 60);
    if (!AGENT_NAME.test(name) || seen.has(name)) continue;
    seen.add(name);
    // kucukler-3: liste `mode` vermiyor (1.5.1); kullanıcı/proje ajanının
    // tanım dosyasından okunuyor (yalnız OKUMA).
    const file = text(record.path, 1000);
    const mode = file ? agentModeFromFile(file, read) : undefined;
    const mcpAllowed = file ? agentMcpAllowedFromFile(file, read) : undefined;
    out.push({
      name,
      scope: text(record.scope, 40),
      permissions: text(record.permissions, 60),
      description: text(record.description, 200),
      ...(mode !== undefined ? { mode } : {}),
      ...(mcpAllowed !== undefined ? { mcpAllowed } : {})
    });
  }
  return out;
}

export async function listAxetAgents(cwd: string, run: (args: string[]) => Promise<string | null>, axetVersion?: string | null): Promise<AxetAgentEntry[]> {
  // --trust-project: proje deposunda kayıtlı ajanların (1.6.1) yüklenmesi için.
  // 1.6.0 öncesi sürümlerde bilinmeyen bayrak hatası veriyordu — sürüm denetimi zorunlu.
  const ver = axetVersion !== undefined ? axetVersion : axetCodeVersion();
  const trustProject = ver != null && compareVersions(ver, "1.6.0") >= 0;
  const args = cwd.trim()
    ? ["agent", "list", "--json", ...(trustProject ? ["--trust-project"] : []), "-c", cwd]
    : ["agent", "list", "--json"];
  let raw: string | null = null;
  try {
    raw = await run(args);
  } catch {
    raw = null;
  }
  const list = raw ? parseAxetAgentList(raw) : [];
  return list.length > 0 ? list : BUILTIN_AXET_AGENTS;
}

/** axetAgents IPC önbelleği — 10 dk; hata ve boş liste alınmıyor (spec §14.2). */
export const AXET_AGENTS_CACHE_MS = 10 * 60_000;

type RunFn = (args: string[]) => Promise<string | null>;

/**
 * `listAxetAgents` çevresinde cwd başına önbellek. Aynı cwd için eşzamanlı
 * çağrılar `engineCache.get(cwd)` yokken birinin bitmesini bekleyip
 * önbellekten okuyamaz — mevcut engines kalıbı da bu kadar yapıyor.
 * Hata fırlarsa (listAxetAgents içten yakalar, dışarıya boş dönmez;
 * yine de guard var) ve boş liste dönerse önbelleğe alınmıyor.
 */
export function createAxetAgentsCache(
  listFn: (cwd: string, run: RunFn) => Promise<AxetAgentEntry[]> = listAxetAgents
): (cwd: string, run: RunFn) => Promise<AxetAgentEntry[]> {
  const cache = new Map<string, { at: number; value: AxetAgentEntry[] }>();
  return async (cwd: string, run: RunFn): Promise<AxetAgentEntry[]> => {
    const entry = cache.get(cwd);
    if (entry && Date.now() - entry.at < AXET_AGENTS_CACHE_MS) return entry.value;
    try {
      const value = await listFn(cwd, run);
      if (value.length > 0) cache.set(cwd, { at: Date.now(), value });
      return value;
    } catch {
      return [];
    }
  };
}

/** `axet-code <args>`; bağlayıcılar kapalı (liste okumak MCP gerektirmiyor). */
export function runAxetCode(args: string[]): Promise<string | null> {
  return new Promise((resolve) => {
    try {
      execFile(
        "axet-code.exe",
        args,
        { timeout: 15_000, windowsHide: true, env: axetSpawnEnv(false), maxBuffer: 1024 * 1024 },
        (error, stdout) => resolve(error ? null : String(stdout))
      );
    } catch {
      resolve(null);
    }
  });
}
