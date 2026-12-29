// Uygulamalar kataloğunun doğrulaması: her kartın yeteneği gerçekten pakette,
// her metin iki dilde, SAP'ye yazanlar rol/kademe kapılı.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  APP_PHASES,
  APPS,
  AXET_FLOWS_LAUNCHER_URL,
  LINK_APPS,
  PHASE_LABEL,
  RAP_STEPS,
  WRITE_ROLES,
  WRITE_TIERS,
  allAppSkills
} from "../src/apps/catalog";
import { appVisibleForRole } from "../src/apps/access";
import { APP_ICONS, PHASE_DISPLAY_KEY, PHASE_ICONS } from "../src/apps/icons";
import { tr } from "../src/i18n/tr";
import { en } from "../src/i18n/en";
import { SKILL_CATALOG } from "../app-electron/main/skillProfiles";

const TOOLKIT = path.join(__dirname, "..", "resources", "sap-toolkit");

/** resources/sap-toolkit altındaki her SKILL.md'nin `name:` değeri. */
function toolkitSkillNames(): Set<string> {
  const out = new Set<string>();
  const walk = (dir: string, depth: number) => {
    if (depth > 4) return;
    for (const entry of readdirSync(dir)) {
      const full = path.join(dir, entry);
      if (statSync(full).isDirectory()) walk(full, depth + 1);
      else if (entry === "SKILL.md") {
        const m = /^name:\s*(\S+)/m.exec(readFileSync(full, "utf-8"));
        if (m) out.add(m[1]);
      }
    }
  };
  walk(TOOLKIT, 0);
  return out;
}

const hasKey = (key: string) => Object.prototype.hasOwnProperty.call(tr, key) && Object.prototype.hasOwnProperty.call(en, key);

describe("uygulama kataloğu", () => {
  it("kimlikler tekil; alan kimlikleri ASCII ve kart içinde tekil", () => {
    const ids = [...APPS.map((a) => a.id), ...LINK_APPS.map((l) => l.id)];
    expect(new Set(ids).size).toBe(ids.length);
    for (const app of APPS) {
      const fids = app.fields.map((f) => f.id);
      expect(new Set(fids).size, app.id).toBe(fids.length);
      for (const id of fids) expect(id, app.id).toMatch(/^[a-z_]+$/);
      for (const id of app.requireAny ?? []) expect(fids, app.id).toContain(id);
    }
  });

  it("her kartın yeteneği resources/sap-toolkit altında gerçek bir SKILL.md ve paket kataloğunda", () => {
    const names = toolkitSkillNames();
    for (const skill of allAppSkills()) {
      expect(names.has(skill), skill).toBe(true);
      expect(Boolean(SKILL_CATALOG[skill]), skill).toBe(true);
    }
  });

  it("ad, açıklama, alan etiketleri, fazlar, bağlantılar ve RAP adımları iki dilde", () => {
    const keys: string[] = [
      ...APP_PHASES.map((p) => PHASE_LABEL[p]),
      ...LINK_APPS.map((l) => l.name),
      ...RAP_STEPS.map((s) => s.label)
    ];
    for (const app of APPS) {
      keys.push(app.name, app.description, app.infoWhen);
      for (const f of app.fields) {
        keys.push(f.label);
        if (f.hint) keys.push(f.hint);
      }
    }
    for (const key of keys) expect(hasKey(key), key).toBe(true);
  });

  it("görev metni sabit: yer tutucu ya da kullanıcı girdisi işareti yok", () => {
    for (const app of APPS) {
      expect(app.task.trim().length, app.id).toBeGreaterThan(20);
      expect(app.task, app.id).not.toMatch(/[{}]|<<<|KULLANICI_GIRDISI/);
    }
  });

  it("SAP'ye yazan uygulama: iki aşamalı akış, sistem zorunlu, paket alanı zorunlu", () => {
    const writers = APPS.filter((a) => a.writesSap);
    expect(writers.map((a) => a.id)).toEqual(["rap"]);
    for (const app of writers) {
      expect(app.flow).toBe("rap");
      expect(app.system).toBe("required");
      const pkg = app.fields.find((f) => f.kind === "package");
      expect(pkg?.required).toBe(true);
    }
    // Yazma yalnız teknik danışman + DEV.
    expect(WRITE_ROLES).toEqual(["technical-consultant"]);
    expect(WRITE_TIERS).toEqual(["DEV"]);
  });

  it("yazan uygulamalar modül danışmanına görünmüyor; yazmayanlar herkese görünüyor", () => {
    for (const app of APPS) {
      expect(appVisibleForRole(app, "technical-consultant"), app.id).toBe(true);
      expect(appVisibleForRole(app, "module-consultant"), app.id).toBe(!app.writesSap);
      expect(appVisibleForRole(app, null), app.id).toBe(!app.writesSap);
    }
  });

  it("RAP adımları: önekler sıralı ve tekil; plan ilk", () => {
    expect(RAP_STEPS[0].id).toBe("plan");
    const prefixes = RAP_STEPS.map((s) => s.prefix);
    expect([...prefixes].sort()).toEqual(prefixes);
    expect(new Set(prefixes).size).toBe(prefixes.length);
  });

  it("axet.flows bağlantısı sabit https adresi", () => {
    expect(AXET_FLOWS_LAUNCHER_URL).toBe("https://axet.nttdata.com/flows/cloud/25833/ui/axet-agent-launcher");
  });

  it("her uygulama kimliği APP_ICONS haritasında", () => {
    for (const app of APPS) {
      expect(APP_ICONS[app.id], `${app.id} için simge eksik`).toBeTruthy();
    }
  });

  it("her faz PHASE_ICONS ve PHASE_DISPLAY_KEY haritalarında", () => {
    for (const phase of APP_PHASES) {
      expect(PHASE_ICONS[phase], `${phase} için faz simgesi eksik`).toBeTruthy();
      expect(PHASE_DISPLAY_KEY[phase], `${phase} için görüntü anahtarı eksik`).toBeTruthy();
      // Görüntü anahtarı her iki dilde çevrilmiş olmalı.
      expect(Object.prototype.hasOwnProperty.call(tr, PHASE_DISPLAY_KEY[phase]), PHASE_DISPLAY_KEY[phase]).toBe(true);
      expect(Object.prototype.hasOwnProperty.call(en, PHASE_DISPLAY_KEY[phase]), PHASE_DISPLAY_KEY[phase]).toBe(true);
    }
  });

  it("her fazda en az bir kart ya da bağlantı (boş faz zaten gösterilmiyor)", () => {
    for (const phase of APP_PHASES) {
      const n = APPS.filter((a) => a.phase === phase).length + LINK_APPS.filter((l) => l.phase === phase).length;
      expect(n, phase).toBeGreaterThan(0);
    }
  });
});
