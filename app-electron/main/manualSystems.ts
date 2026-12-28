import { app } from "electron";
import { readFileSync, writeFileSync, existsSync, mkdirSync, copyFileSync, renameSync, rmSync } from "node:fs";
import path from "node:path";
import { randomUUID } from "node:crypto";
import type { AddManualSystemInput, ManualSystem } from "../shared/types";
import { normalizeAdtBaseUrl } from "./adtDiscovery";
import { mt } from "./i18n";

function manualSystemsPath(): string {
  return path.join(app.getPath("userData"), "manual-systems.json");
}

// Bozuk dosyaları bir kez yedekle (aynı içerik için tekrar yedek alma).
const backedUpContent = new Set<string>();
function backupCorruptFile(file: string): void {
  try {
    const raw = readFileSync(file, "utf-8");
    if (backedUpContent.has(raw)) return;
    backedUpContent.add(raw);
    const stamp = new Date().toISOString().replace(/[:.]/g, "-");
    copyFileSync(file, `${file}.bozuk-${stamp}`);
  } catch {
    // yedek alınamazsa devam et
  }
}

/** Bozuk JSON döndüğünde hangi hatayı aldığımızı belirtir. */
let _corruptDetected = false;

export function loadManualSystems(): ManualSystem[] {
  _corruptDetected = false;
  const file = manualSystemsPath();
  if (!existsSync(file)) return [];
  try {
    const parsed = JSON.parse(readFileSync(file, "utf-8"));
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    _corruptDetected = true;
    return [];
  }
}

/** Atomik yazma: önce geçici dosya, sonra rename. store.ts'teki writeFileAtomic ile aynı desen. */
function saveManualSystems(systems: ManualSystem[]): void {
  const file = manualSystemsPath();
  mkdirSync(path.dirname(file), { recursive: true });
  // Bozuk dosyayı yazmadan önce yedekle
  if (existsSync(file) && _corruptDetected) {
    backupCorruptFile(file);
  }
  const content = JSON.stringify(systems, null, 2);
  const tmp = `${file}.${process.pid}.tmp`;
  try {
    writeFileSync(tmp, content, "utf-8");
    renameSync(tmp, file);
  } catch (err) {
    try { rmSync(tmp, { force: true }); } catch { /* geçici */ }
    const code = (err as NodeJS.ErrnoException).code;
    if (code === "EPERM" || code === "EBUSY" || code === "EACCES") {
      writeFileSync(file, content, "utf-8");
      return;
    }
    throw err;
  }
}

export function addManualSystem(input: AddManualSystemInput): ManualSystem {
  const systems = loadManualSystems();
  const trimmedAdtUrl = input.adtUrl?.trim() || null;
  // Aynı sistemi ikinci kez eklemeyi engelle. `dedupeKey` zaten vardı ama
  // SADECE içe aktarmada kullanılıyordu — elle eklerken hiçbir kontrol yoktu,
  // aynı sistem ağaçta iki kez görünebiliyordu.
  const candidateKey = dedupeKey({
    name: input.name.trim(),
    systemId: input.systemId.trim().toUpperCase(),
    host: input.host?.trim() || null,
    adtUrl: trimmedAdtUrl
  });
  const duplicate = systems.find((s) => dedupeKey(s) === candidateKey);
  if (duplicate) {
    throw new Error(`Bu sistem zaten ekli: ${duplicate.name} (${duplicate.systemId})`);
  }
  const system: ManualSystem = {
    id: randomUUID(),
    name: input.name.trim(),
    systemId: input.systemId.trim().toUpperCase(),
    type: input.type,
    host: input.host?.trim() || null,
    diagPort: input.diagPort ?? null,
    // Normalize a pasted Fiori Launchpad / UI link (e.g. ".../ui?sap-language=TR#Shell-")
    // down to just the ADT base origin (scheme://host[:port]) — ADT REST calls 404/HTML-wall
    // against anything with a path/query/fragment tacked on.
    adtUrl: trimmedAdtUrl ? normalizeAdtBaseUrl(trimmedAdtUrl) : null,
    createdAt: new Date().toISOString()
  };
  systems.push(system);
  saveManualSystems(systems);
  return system;
}

export function removeManualSystem(id: string): ManualSystem[] {
  const systems = loadManualSystems().filter((s) => s.id !== id);
  saveManualSystems(systems);
  return systems;
}

export function updateManualSystem(id: string, input: AddManualSystemInput): ManualSystem | null {
  const systems = loadManualSystems();
  const idx = systems.findIndex((s) => s.id === id);
  if (idx === -1) return null;

  const trimmedAdtUrl = input.adtUrl?.trim() || null;
  const updated: ManualSystem = {
    ...systems[idx],
    name: input.name.trim(),
    systemId: input.systemId.trim().toUpperCase(),
    type: input.type,
    host: input.host?.trim() || null,
    diagPort: input.diagPort ?? null,
    adtUrl: trimmedAdtUrl ? normalizeAdtBaseUrl(trimmedAdtUrl) : null
  };
  systems[idx] = updated;
  saveManualSystems(systems);
  return updated;
}

export function exportManualSystemsToFile(filePath: string): void {
  const systems = loadManualSystems();
  writeFileSync(filePath, JSON.stringify(systems, null, 2), "utf-8");
}

function dedupeKey(s: Pick<ManualSystem, "name" | "systemId" | "host" | "adtUrl">): string {
  return `${s.name.toLowerCase()}::${s.systemId.toLowerCase()}::${(s.host ?? s.adtUrl ?? "").toLowerCase()}`;
}

export interface ImportSummary {
  imported: number;
  skipped: number;
  total: number;
}

export function importManualSystemsFromFile(filePath: string): ImportSummary {
  const raw = readFileSync(filePath, "utf-8");
  const parsed = JSON.parse(raw);
  if (!Array.isArray(parsed)) {
    throw new Error(mt("manualSystems.invalidFormat"));
  }

  const existing = loadManualSystems();
  const existingKeys = new Set(existing.map(dedupeKey));
  let imported = 0;
  let skipped = 0;

  for (const item of parsed) {
    if (!item || typeof item !== "object" || !item.name || !item.systemId) {
      skipped++;
      continue;
    }
    const type = item.type === "cloud" ? "cloud" : "onprem";
    const trimmedAdtUrl = typeof item.adtUrl === "string" ? item.adtUrl.trim() : "";
    const candidate: ManualSystem = {
      id: randomUUID(),
      name: String(item.name).trim(),
      systemId: String(item.systemId).trim().toUpperCase(),
      type,
      host: typeof item.host === "string" && item.host.trim() ? item.host.trim() : null,
      diagPort: Number.isFinite(item.diagPort) ? item.diagPort : null,
      adtUrl: trimmedAdtUrl ? normalizeAdtBaseUrl(trimmedAdtUrl) : null,
      createdAt: new Date().toISOString()
    };
    const key = dedupeKey(candidate);
    if (existingKeys.has(key)) {
      skipped++;
      continue;
    }
    existingKeys.add(key);
    existing.push(candidate);
    imported++;
  }

  saveManualSystems(existing);
  return { imported, skipped, total: parsed.length };
}
