// RAP Companion iki aşama: taslak salt okunur, onaysız yazma yok, DEV/rol
// değilse onay düğmesi pasif.
import { describe, expect, it } from "vitest";
import type { ActiveSapContext } from "../app-electron/shared/types";
import { writeBlocker, rapSlug, isValidPackage, runBlocker, runSapAccess, isUnderRoots, appUnavailableReason } from "../src/apps/access";
import { findApp } from "../src/apps/catalog";
import {
  RAP_INITIAL,
  pushableFiles,
  rapReducer,
  rapTurnSapAccess,
  rapWriteBlocker,
  type RapAction,
  type RapState
} from "../src/apps/rapFlow";

const OUT = "C:\\p\\uygulama-ciktilari\\rap\\seyahat";
const FILES = [
  `${OUT}\\00-plan.md`,
  `${OUT}\\01-tablo-seyahat.ddl`,
  `${OUT}\\02-cds-root.cds`,
  `${OUT}\\02-cds-proj.cds`,
  `${OUT}\\03-davranis-seyahat.bdef`,
  `${OUT}\\notlar.txt`
];

function sys(tier: ActiveSapContext["tier"]): ActiveSapContext {
  return {
    uuid: "u",
    systemId: "SID",
    systemName: "x",
    customerPath: [],
    host: null,
    client: "100",
    username: "kullanici",
    tier,
    projectDir: "C:\\p",
    connectedAt: "",
    verified: true
  };
}

const run = (state: RapState, ...actions: RapAction[]) => actions.reduce(rapReducer, state);
const review = () => run(RAP_INITIAL, { type: "startDraft", outDir: OUT }, { type: "draftDone", files: FILES });
const OPEN_GATE = writeBlocker({ profile: "technical-consultant", system: sys("DEV"), packageName: "ZTRAVEL" });

describe("taslak salt okunur", () => {
  it("taslak ve adım yeniden üretimi SAP erişimi kapalı; yalnız yazma turu açık", () => {
    expect(rapTurnSapAccess("draft")).toBe("none");
    expect(rapTurnSapAccess("step")).toBe("none");
    expect(rapTurnSapAccess("write")).toBe("default");
  });

  it("form → taslak → inceleme", () => {
    const s = review();
    expect(s.phase).toBe("review");
    expect(s.confirmed).toBe(false);
  });
});

describe("onaysız yazma yok", () => {
  it("onay kutusu işaretlenmeden startWrite durumu değiştirmiyor", () => {
    const s = run(review(), { type: "startWrite", blocker: OPEN_GATE });
    expect(OPEN_GATE).toBeNull();
    expect(s.phase).toBe("review");
    expect(rapWriteBlocker(review(), OPEN_GATE)?.key).toBe("apps.rap.reason.confirm");
  });

  it("onay + açık kapı: yazma turu başlıyor", () => {
    const s = run(review(), { type: "confirm", value: true }, { type: "startWrite", blocker: OPEN_GATE });
    expect(s.phase).toBe("writing");
  });

  it("formdan, taslak sürerken ya da yeniden üretirken yazma başlatılamıyor", () => {
    expect(run(RAP_INITIAL, { type: "confirm", value: true }, { type: "startWrite", blocker: null }).phase).toBe("form");
    const drafting = run(RAP_INITIAL, { type: "startDraft", outDir: OUT }, { type: "confirm", value: true }, { type: "startWrite", blocker: null });
    expect(drafting.phase).toBe("drafting");
    const regen = run(review(), { type: "confirm", value: true }, { type: "regenerate", stepId: "cds" }, { type: "startWrite", blocker: null });
    expect(regen.phase).toBe("regenerating");
  });

  it("yeniden üretim ve dosya seçimi onayı düşürüyor", () => {
    const a = run(review(), { type: "confirm", value: true }, { type: "regenerate", stepId: "cds" }, { type: "stepDone", files: FILES });
    expect(a.phase).toBe("review");
    expect(a.confirmed).toBe(false);
    const b = run(review(), { type: "confirm", value: true }, { type: "toggleFile", path: FILES[2] });
    expect(b.confirmed).toBe(false);
  });

  it("yazma turu hata verirse incelemeye dönülüyor, onay düşüyor", () => {
    const s = run(review(), { type: "confirm", value: true }, { type: "startWrite", blocker: OPEN_GATE }, { type: "turnFailed", error: "x" });
    expect(s.phase).toBe("review");
    expect(s.confirmed).toBe(false);
  });
});

describe("DEV/rol değilse onay düğmesi pasif", () => {
  it("modül danışmanı", () => {
    const gate = writeBlocker({ profile: "module-consultant", system: sys("DEV"), packageName: "ZTRAVEL" });
    expect(gate?.key).toBe("apps.rap.reason.role");
    const s = run(review(), { type: "confirm", value: true }, { type: "startWrite", blocker: gate });
    expect(s.phase).toBe("review");
    expect(rapWriteBlocker(run(review(), { type: "confirm", value: true }), gate)?.key).toBe("apps.rap.reason.role");
  });

  it("sandbox rolü de yazamıyor (yalnız teknik danışman)", () => {
    expect(writeBlocker({ profile: "sandbox", system: sys("DEV"), packageName: "ZTRAVEL" })?.key).toBe("apps.rap.reason.role");
  });

  it("QA, PRD ve işaretsiz sistem", () => {
    for (const tier of ["QA", "PRD", null] as const) {
      expect(writeBlocker({ profile: "technical-consultant", system: sys(tier), packageName: "ZTRAVEL" })?.key, String(tier)).toBe(
        "apps.rap.reason.tier"
      );
    }
  });

  it("sistem yok / paket geçersiz", () => {
    expect(writeBlocker({ profile: "technical-consultant", system: null, packageName: "ZTRAVEL" })?.key).toBe("apps.reason.needSystem");
    expect(writeBlocker({ profile: "technical-consultant", system: sys("DEV"), packageName: "" })?.key).toBe("apps.reason.packageInvalid");
  });
});

describe("yazılacak dosyalar", () => {
  it("plan ve tanınmayan dosya hariç, adım sırasıyla, dışarıda bırakılan çıkarılmış", () => {
    const s = run(review(), { type: "toggleFile", path: FILES[3] });
    expect(pushableFiles(s)).toEqual([FILES[1], FILES[2], FILES[4]]);
  });

  it("taslak klasörü dışındaki dosya yazılmıyor", () => {
    const s = run(RAP_INITIAL, { type: "startDraft", outDir: OUT }, { type: "draftDone", files: [...FILES, "C:\\baska\\01-tablo-x.ddl"] });
    expect(pushableFiles(s)).not.toContain("C:\\baska\\01-tablo-x.ddl");
  });

  it("dosya kalmadıysa yazma pasif", () => {
    const s = run(RAP_INITIAL, { type: "startDraft", outDir: OUT }, { type: "draftDone", files: [FILES[0]] }, { type: "confirm", value: true });
    expect(rapWriteBlocker(s, OPEN_GATE)?.key).toBe("apps.rap.reason.noFiles");
  });
});

describe("form ve kart kapıları", () => {
  const rap = findApp("rap")!;
  it("RAP formu: sistem, ad, paket zorunlu; paket tahmin edilmiyor", () => {
    expect(runBlocker(rap, { ad: "seyahat", gereksinim: "x", paket: "ZTRAVEL" }, null)?.key).toBe("apps.reason.needSystem");
    expect(runBlocker(rap, { ad: "seyahat", gereksinim: "x", paket: "" }, sys("DEV"))?.key).toBe("apps.reason.missingField");
    expect(runBlocker(rap, { ad: "seyahat", gereksinim: "x", paket: "MARA PKG" }, sys("DEV"))?.key).toBe("apps.reason.packageInvalid");
    expect(runBlocker(rap, { ad: "../x", gereksinim: "x", paket: "ZTRAVEL" }, sys("DEV"))?.key).toBe("apps.reason.rapNameInvalid");
    expect(runBlocker(rap, { ad: "seyahat", gereksinim: "x", paket: "ZTRAVEL" }, sys("QA"))).toBeNull();
  });

  it("biçim denetimleri", () => {
    expect(isValidPackage("ztravel")).toBe(true);
    expect(isValidPackage("$TMP")).toBe(true);
    expect(isValidPackage("/ABC/PKG")).toBe(true);
    expect(isValidPackage("SAPPKG")).toBe(false);
    expect(rapSlug("Seyahat_1")).toBe("seyahat_1");
    expect(rapSlug("a b")).toBeNull();
  });

  it("SAP kullanmayan uygulama ya da sistemsiz tur SAP erişimi kapalı", () => {
    expect(runSapAccess(findApp("fs")!, sys("DEV"))).toBe("none");
    expect(runSapAccess(findApp("test-cases")!, null)).toBe("none");
    expect(runSapAccess(findApp("tech-doc")!, sys("QA"))).toBe("default");
  });

  it("dosya seçimi yalnız izinli kökler altında", () => {
    expect(isUnderRoots("C:\\Projeler\\A\\x.docx", ["c:/projeler"])).toBe(true);
    expect(isUnderRoots("C:\\ProjelerX\\x.docx", ["C:\\Projeler"])).toBe(false);
    expect(isUnderRoots("C:\\Projeler\\..\\Windows\\x", ["C:\\Projeler"])).toBe(false);
  });

  it("yetenek rolde yoksa kart pasif ve nedeni söyleniyor", () => {
    const avail = { profile: "technical-consultant" as const, skills: { "bbp-creator": { known: true, inRole: false, enabled: false } } };
    expect(appUnavailableReason(findApp("bbp")!, avail)).toEqual({ key: "apps.reason.notInRole", params: { skill: "bbp-creator" } });
    expect(appUnavailableReason(findApp("bbp")!, null)?.key).toBe("apps.reason.checking");
    expect(appUnavailableReason(findApp("bbp")!, { profile: null, skills: {} })?.key).toBe("apps.reason.noRole");
  });
});
