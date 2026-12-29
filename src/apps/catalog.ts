// Uygulamalar ekranının kataloğu — her uygulama bir VERİ tanımı.
//
// Kaynak: axet.flows "Agent Launcher" eşlemesi (.superpowers/analiz/
// axet-launcher-katalog.md). "Yerel" olanlar burada; bizim yeteneklerimiz +
// sohbetin başsız axet-code köprüsüyle çalışıyor, axet.flows'a BAĞLI DEĞİL.
// Karşılığı olmayanlar `LINK_APPS`'te: yalnız "axet.flows'ta aç" bağlantısı
// (varsayılan tarayıcı; uygulama o adrese kendisi istek atmıyor).
//
// Kurallar (tests/appsCatalog.test.ts):
//   - her kartın yetenekleri resources/sap-toolkit altında gerçek bir SKILL.md;
//   - ad/açıklama/alan etiketleri tr VE en sözlükte;
//   - SAP'ye yazan uygulama yalnız teknik danışmana görünür, yazma adımı
//     yalnız DEV sistemde etkin (bkz. access.ts, rapFlow.ts);
//   - `task` SABİT metin: kullanıcı girdisi buraya değil, istem
//     oluşturucunun işaretli bloğuna gidiyor (bkz. prompt.ts).

import type { SkillProfile, SystemTier } from "../../app-electron/shared/types";
import type { TranslationKey } from "../i18n/tr";

export type AppPhase = "presales" | "prepare" | "explore" | "realize" | "deploy" | "run";

/** SAP Activate fazları, ekrandaki sırayla. Boş faz gösterilmiyor. */
export const APP_PHASES: readonly AppPhase[] = ["presales", "prepare", "explore", "realize", "deploy", "run"];

export const PHASE_LABEL: Record<AppPhase, TranslationKey> = {
  presales: "apps.phase.presales",
  prepare: "apps.phase.prepare",
  explore: "apps.phase.explore",
  realize: "apps.phase.realize",
  deploy: "apps.phase.deploy",
  run: "apps.phase.run"
};

/**
 * Girdi alanı türleri:
 *   - `text`/`multiline` — serbest metin;
 *   - `files`  — dosya seçimi; yalnız izinli köklerin (proje klasörleri,
 *                çalışma klasörü, kullanıcının açtığı kökler) altından;
 *   - `object` — SAP nesne/paket adları (virgül ya da satırla ayrık);
 *   - `package` — tek bir SAP paketi; ASLA tahmin edilmez, kullanıcı yazar.
 */
export type AppFieldKind = "text" | "multiline" | "files" | "object" | "package";

export interface AppField {
  /** İstemin kullanıcı girdisi bloğundaki anahtar (ASCII). */
  id: string;
  kind: AppFieldKind;
  label: TranslationKey;
  hint?: TranslationKey;
  required?: boolean;
}

/** SAP sistemi: hiç kullanılmaz / seçilirse okunur / zorunlu. */
export type SystemNeed = "none" | "optional" | "required";

export type OutputKind = "docx" | "md" | "html" | "xlsx" | "source";

export interface AppDef {
  id: string;
  phase: AppPhase;
  name: TranslationKey;
  description: TranslationKey;
  /** "Ne zaman kullanılır" — bilgi kutusunda gösterilir. */
  infoWhen: TranslationKey;
  /** İlki ana yetenek; hepsi rolde kurulu olmalı. */
  skills: readonly string[];
  fields: readonly AppField[];
  /** Bu alanlardan en az biri dolu olmalı (ör. not YA DA dosya). */
  requireAny?: readonly string[];
  system: SystemNeed;
  /** SAP'ye yazar mı? Yazanlar iki aşamalı (taslak → onay → yazma). */
  writesSap: boolean;
  outputs: readonly OutputKind[];
  /** Ajana giden sabit görev cümlesi. Kullanıcı girdisi İÇERMEZ. */
  task: string;
  flow: "single" | "rap";
}

export interface LinkApp {
  id: string;
  phase: AppPhase;
  name: TranslationKey;
}

/** axet.flows Agent Launcher sayfası — yalnız varsayılan tarayıcıda açılıyor. */
export const AXET_FLOWS_LAUNCHER_URL = "https://axet.nttdata.com/flows/cloud/25833/ui/axet-agent-launcher";

/**
 * SAP'ye yazan uygulamaları görebilen roller. Yalnız teknik danışman
 * (kullanıcı: "modül danışmanları asla geliştirme yapamasınlar").
 * `sandbox` bilinçli olarak yok — gerekirse tek satır.
 */
export const WRITE_ROLES: readonly SkillProfile[] = ["technical-consultant"];

/** Yazma adımının etkin olduğu kademe. */
export const WRITE_TIERS: readonly SystemTier[] = ["DEV"];

/** Çıktıların çalışma klasöründeki kökü. */
export const APP_OUTPUT_DIR = "uygulama-ciktilari";

const F = {
  notes: { id: "notlar", kind: "multiline", label: "apps.field.notes", hint: "apps.field.notesHint" },
  files: { id: "dosyalar", kind: "files", label: "apps.field.files", hint: "apps.field.filesHint" },
  requirement: { id: "gereksinim", kind: "multiline", label: "apps.field.requirement", hint: "apps.field.requirementHint", required: true }
} as const satisfies Record<string, AppField>;

export const APPS: readonly AppDef[] = [
  {
    id: "discovery-summary",
    phase: "presales",
    name: "apps.app.discovery.name",
    description: "apps.app.discovery.desc",
    infoWhen: "apps.app.discovery.when",
    skills: ["meeting-notes-organizer", "fast-scan-question-generator"],
    fields: [{ id: "musteri", kind: "text", label: "apps.field.customer", hint: "apps.field.customerHint" }, F.notes, F.files],
    requireAny: ["notlar", "dosyalar"],
    system: "none",
    writesSap: false,
    outputs: ["docx", "xlsx"],
    task:
      "Keşif görüşmesi notlarından ve ekli dosyalardan, müşterinin gereksinimlerini ve olası kapsamı özetleyen bir " +
      "toplantı notu üret (meeting-notes-organizer). Ardından fast-scan-question-generator ile netleşmesi gereken " +
      "konular için müşteriye sorulacak soru setini hazırla.",
    flow: "single"
  },
  {
    // "Clean Core Analysis" + "SAP Clean Core Review Companion" (tek kart).
    id: "clean-core-analysis",
    phase: "prepare",
    name: "apps.app.cleanCore.name",
    description: "apps.app.cleanCore.desc",
    infoWhen: "apps.app.cleanCore.when",
    skills: ["clean-core"],
    fields: [
      { id: "nesneler", kind: "object", label: "apps.field.objects", hint: "apps.field.objectsHint", required: true },
      { id: "odak", kind: "multiline", label: "apps.field.focus", hint: "apps.field.focusHint" }
    ],
    system: "required",
    writesSap: false,
    outputs: ["md", "docx"],
    task:
      "Verilen paket/nesnelerin kaynağını SAP'den YALNIZ OKUYARAK Clean Core uyumluluğunu değerlendir: kullanılan " +
      "released olmayan nesneler ve halefleri, ihlal listesi (önem derecesiyle), genel puan ve düzeltme önerileri. " +
      "Rolünde abap-code-review varsa kurumsal standarda göre bulguları da ekle.",
    flow: "single"
  },
  {
    id: "fit-gap",
    phase: "explore",
    name: "apps.app.fitGap.name",
    description: "apps.app.fitGap.desc",
    infoWhen: "apps.app.fitGap.when",
    skills: ["bbp-creator"],
    fields: [{ ...F.files, required: true }, F.notes],
    system: "none",
    writesSap: false,
    outputs: ["xlsx", "md"],
    task:
      "Çözüm dokümanındaki her geliştirme/gereksinim için SAP standardının (Best Practice scope item) karşılayıp " +
      "karşılamadığını değerlendir ve bir Fit/Gap tablosu üret: gereksinim, standart karşılık (scope item), karar " +
      "(Fit/Gap), gerekçe, açık soru. Tam BBP dokümanı yazma; yalnız Fit/Gap çıktısı.",
    flow: "single"
  },
  {
    // "Conceptual Design (BBP Generator)" + "Solution Document (BBP) Generator".
    id: "bbp",
    phase: "explore",
    name: "apps.app.bbp.name",
    description: "apps.app.bbp.desc",
    infoWhen: "apps.app.bbp.when",
    skills: ["bbp-creator"],
    fields: [{ id: "kapsam", kind: "text", label: "apps.field.scope", hint: "apps.field.scopeHint" }, F.notes, F.files],
    requireAny: ["notlar", "dosyalar"],
    system: "none",
    writesSap: false,
    outputs: ["docx"],
    task: "Verilen notlardan ve dosyalardan konsept tasarım / çözüm dokümanı (BBP) Word belgesi üret.",
    flow: "single"
  },
  {
    id: "library-match",
    phase: "explore",
    name: "apps.app.library.name",
    description: "apps.app.library.desc",
    infoWhen: "apps.app.library.when",
    skills: ["library-match"],
    fields: [
      { id: "yeni_liste", kind: "files", label: "apps.field.newList", hint: "apps.field.newListHint", required: true },
      { id: "kutuphane", kind: "files", label: "apps.field.library", hint: "apps.field.libraryHint", required: true }
    ],
    system: "none",
    writesSap: false,
    outputs: ["xlsx", "md"],
    task: "Yeni geliştirme listesini geliştirme kütüphanesiyle karşılaştır ve puanlı bir eşleşme raporu üret.",
    flow: "single"
  },
  {
    id: "meeting-notes",
    phase: "explore",
    name: "apps.app.meetingNotes.name",
    description: "apps.app.meetingNotes.desc",
    infoWhen: "apps.app.meetingNotes.when",
    skills: ["meeting-notes-organizer"],
    fields: [F.files, F.notes, { id: "cikti_dili", kind: "text", label: "apps.field.outputLanguage", hint: "apps.field.outputLanguageHint" }],
    requireAny: ["notlar", "dosyalar"],
    system: "none",
    writesSap: false,
    outputs: ["docx"],
    task: "Atölye/toplantı dosyalarını ve notları tek bir, süreç tasarımı odaklı toplantı notuna (Word) dönüştür.",
    flow: "single"
  },
  {
    id: "fiori-prototype",
    phase: "explore",
    name: "apps.app.fiori.name",
    description: "apps.app.fiori.desc",
    infoWhen: "apps.app.fiori.when",
    skills: ["fiori-mockup"],
    fields: [F.requirement, F.files],
    system: "none",
    writesSap: false,
    outputs: ["html"],
    task: "Gereksinimden tıklanabilir bir Fiori (List Report / Object Page) HTML prototipi ve alan/annotation notu üret.",
    flow: "single"
  },
  {
    id: "clean-core-equivalent",
    phase: "realize",
    name: "apps.app.cleanCoreEq.name",
    description: "apps.app.cleanCoreEq.desc",
    infoWhen: "apps.app.cleanCoreEq.when",
    skills: ["clean-core"],
    fields: [
      { id: "soru", kind: "multiline", label: "apps.field.question", hint: "apps.field.questionHint", required: true },
      { id: "surum", kind: "text", label: "apps.field.release", hint: "apps.field.releaseHint" }
    ],
    system: "optional",
    writesSap: false,
    outputs: ["md"],
    task:
      "Verilen nesne(ler) ya da soru için released halefi / RAP-OData alternatifini bul, alan eşlemesini ve kısa bir " +
      "kod taslağını yaz. Kod taslağı yalnız dosyada kalır; SAP'ye yazılmaz.",
    flow: "single"
  },
  {
    // "Create FS" + "SAP FS Generator".
    id: "fs",
    phase: "realize",
    name: "apps.app.fs.name",
    description: "apps.app.fs.desc",
    infoWhen: "apps.app.fs.when",
    skills: ["fs-generator"],
    fields: [{ ...F.requirement, required: false }, F.files],
    requireAny: ["gereksinim", "dosyalar"],
    system: "none",
    writesSap: false,
    outputs: ["docx"],
    task: "Gereksinimlerden ve toplantı notlarından fonksiyonel spesifikasyon (FS) Word belgesi üret.",
    flow: "single"
  },
  {
    // "Create TS" + "Tech Design Generator".
    id: "ts",
    phase: "realize",
    name: "apps.app.ts.name",
    description: "apps.app.ts.desc",
    infoWhen: "apps.app.ts.when",
    skills: ["ts-generator"],
    fields: [{ ...F.files, label: "apps.field.fsFile", required: true }, F.notes],
    system: "none",
    writesSap: false,
    outputs: ["docx"],
    task: "Verilen FS'ten Clean Core uyumlu teknik spesifikasyon (TS) Word belgesi üret.",
    flow: "single"
  },
  {
    id: "spec-review",
    phase: "realize",
    name: "apps.app.specReview.name",
    description: "apps.app.specReview.desc",
    infoWhen: "apps.app.specReview.when",
    skills: ["spec-reviewer"],
    fields: [{ ...F.files, label: "apps.field.specFile", required: true }, F.notes],
    system: "none",
    writesSap: false,
    outputs: ["md"],
    task:
      "Verilen FS/TS'i bağımsız olarak incele; önem derecesine göre sıralı bulgu listesi (Engelleyici/Uyarı/Öneri) " +
      "ve somut düzeltme önerileri üret. Dokümanı yeniden yazma.",
    flow: "single"
  },
  {
    // "SAP RAP Companion": SAP YAZMA EN SONDA — taslak → inceleme → onay → DEV.
    id: "rap",
    phase: "realize",
    name: "apps.app.rap.name",
    description: "apps.app.rap.desc",
    infoWhen: "apps.app.rap.when",
    skills: ["sap-adt"],
    fields: [
      { id: "ad", kind: "text", label: "apps.field.rapName", hint: "apps.field.rapNameHint", required: true },
      F.requirement,
      { id: "paket", kind: "package", label: "apps.field.package", hint: "apps.field.packageHint", required: true },
      F.files
    ],
    system: "required",
    writesSap: true,
    outputs: ["source"],
    task:
      "Gereksinimden bir RAP iş nesnesinin tüm kaynaklarını (tablo, CDS view entity'ler, davranış tanımı, servis " +
      "tanımı, servis bağlama tanımı, davranış uygulama sınıfı) ve uygulama planını dosya olarak hazırla.",
    flow: "rap"
  },
  {
    id: "screen-mockup",
    phase: "realize",
    name: "apps.app.screenMockup.name",
    description: "apps.app.screenMockup.desc",
    infoWhen: "apps.app.screenMockup.when",
    skills: ["screen-mockup"],
    fields: [F.requirement, F.files],
    system: "none",
    writesSap: false,
    outputs: ["html"],
    task: "Gereksinimden SAP GUI tarzı tıklanabilir HTML ekran taslağı ve alan/düğme notu üret.",
    flow: "single"
  },
  {
    id: "tech-doc",
    phase: "realize",
    name: "apps.app.techDoc.name",
    description: "apps.app.techDoc.desc",
    infoWhen: "apps.app.techDoc.when",
    skills: ["as-built-doc"],
    fields: [{ id: "nesneler", kind: "object", label: "apps.field.objects", hint: "apps.field.objectsHint", required: true }],
    system: "required",
    writesSap: false,
    outputs: ["docx", "md"],
    task: "Verilen program/sınıf/FM/paketi SAP'den YALNIZ OKUYARAK as-built teknik doküman üret (Word + Markdown).",
    flow: "single"
  },
  {
    id: "test-cases",
    phase: "deploy",
    name: "apps.app.testCases.name",
    description: "apps.app.testCases.desc",
    infoWhen: "apps.app.testCases.when",
    skills: ["test-scenarios"],
    fields: [{ ...F.files, label: "apps.field.specFile" }, F.notes],
    requireAny: ["notlar", "dosyalar"],
    system: "optional",
    writesSap: false,
    outputs: ["xlsx", "docx"],
    task:
      "Verilen FS/BBP/TS'ten test senaryoları üret. Bir SAP sistemi seçildiyse belge türlerini sistemden YALNIZ " +
      "OKUYARAK kapsamı doğrula; hiçbir iş belgesi oluşturma.",
    flow: "single"
  },
  {
    id: "dump-analysis",
    phase: "run",
    name: "apps.app.dump.name",
    description: "apps.app.dump.desc",
    infoWhen: "apps.app.dump.when",
    skills: ["sap-incident"],
    fields: [{ id: "dump", kind: "multiline", label: "apps.field.dump", hint: "apps.field.dumpHint", required: true }],
    system: "required",
    writesSap: false,
    outputs: ["md"],
    task:
      "Kısa dump'ı (ST22) SAP'den YALNIZ OKUYARAK incele: kök neden, ilgili kaynak satırı ve düzeltme önerisi " +
      "(öneri yalnız raporda; SAP'ye yazılmaz).",
    flow: "single"
  },
  {
    id: "rca",
    phase: "run",
    name: "apps.app.rca.name",
    description: "apps.app.rca.desc",
    infoWhen: "apps.app.rca.when",
    skills: ["sap-incident"],
    fields: [{ id: "bilet", kind: "multiline", label: "apps.field.ticket", hint: "apps.field.ticketHint", required: true }, F.files],
    system: "required",
    writesSap: false,
    outputs: ["md"],
    task:
      "Olay/bilet metnini SAP'den YALNIZ OKUYARAK araştır ve kanıtlı tek sayfalık kök neden raporu ile derecelendirilmiş " +
      "kod önerisi üret (öneri yalnız raporda; SAP'ye yazılmaz).",
    flow: "single"
  },
  // --- Yeni kartlar (sıra: prepare → realize → deploy → run) ------------------
  {
    id: "conversion-scope",
    phase: "prepare",
    name: "apps.app.conversionScope.name",
    description: "apps.app.conversionScope.desc",
    infoWhen: "apps.app.conversionScope.when",
    skills: ["conversion-scope"],
    fields: [{ ...F.files, required: true }, F.notes],
    system: "none",
    writesSap: false,
    outputs: ["docx", "xlsx", "md"],
    task:
      "Dönüşüm kanıt dosyalarından (SI Check, ATC hazırlık raporu, Readiness Check çıktısı vb.) S/4HANA geçişinin etki " +
      "tablosunu ve öncelikli düzeltme iş listesini çıkar. Yalnız dosyalardaki verileri kullan; SAP sistemine bağlanma.",
    flow: "single"
  },
  {
    id: "code-quality-scorecard",
    phase: "realize",
    name: "apps.app.codeQuality.name",
    description: "apps.app.codeQuality.desc",
    infoWhen: "apps.app.codeQuality.when",
    skills: ["abap-code-checker"],
    fields: [
      {
        id: "nesneler",
        kind: "object",
        label: "apps.field.reviewTarget",
        hint: "apps.field.reviewTargetHint",
        required: true
      },
      F.notes
    ],
    system: "required",
    writesSap: false,
    outputs: ["md", "docx"],
    task:
      "Verilen nesne/transport/paketin kalitesini SAP'den YALNIZ OKUYARAK altı kapıda değerlendir: sözdizimi, ATC " +
      "bulguları, birim testi kapsamı, Clean Core uyumu, kurumsal kodlama standartları ve alan/etki alanı tutarlılığı. " +
      "Her kapı için puan (Geçti/Uyarı/Hata) ve somut düzeltme önerileri içeren bir karne üret (öneri yalnız raporda; " +
      "SAP'ye yazılmaz).",
    flow: "single"
  },
  {
    id: "cr-scope",
    phase: "realize",
    name: "apps.app.crScope.name",
    description: "apps.app.crScope.desc",
    infoWhen: "apps.app.crScope.when",
    skills: ["sap-cr-scope"],
    fields: [
      { id: "talep", kind: "multiline", label: "apps.field.changeRequest", hint: "apps.field.changeRequestHint", required: false },
      { ...F.files, required: false }
    ],
    requireAny: ["talep", "dosyalar"],
    system: "optional",
    writesSap: false,
    outputs: ["docx"],
    task:
      "Değişiklik talebini 'yapılmalı mı / ne kadarda' süzgecinden geçir: iş gerekçesi, etki analizi (ADT varsa " +
      "sistemden YALNIZ OKUYARAK), efor tahmini ve imzalanabilir efor/kapsam dokümanı üret.",
    flow: "single"
  },
  {
    id: "atc-remediation",
    phase: "realize",
    name: "apps.app.atcRemediation.name",
    description: "apps.app.atcRemediation.desc",
    infoWhen: "apps.app.atcRemediation.when",
    skills: ["atc-remediation"],
    fields: [
      {
        id: "bulgular",
        kind: "files",
        label: "apps.field.atcFindings",
        hint: "apps.field.atcFindingsHint",
        required: true
      },
      F.notes
    ],
    system: "none",
    writesSap: false,
    outputs: ["source", "md"],
    task:
      "ATC bulgu dışa aktarım dosyasını oku ve her bulgu için düzeltme önerisi (kaynak kodu yamalar) üret. " +
      "SAP'YE HİÇBİR ŞEY YAZMA; bütün çıktılar yalnız yerel dosya olarak kaydedilir. " +
      "Önerilen yamalar kesinleşmeden önce geliştirici tarafından incelenmeli ve el ile uygulanmalıdır.",
    flow: "single"
  },
  {
    id: "customizing-checklist",
    phase: "realize",
    name: "apps.app.customizingChecklist.name",
    description: "apps.app.customizingChecklist.desc",
    infoWhen: "apps.app.customizingChecklist.when",
    skills: ["office-docx"],
    fields: [F.files, F.notes],
    requireAny: ["notlar", "dosyalar"],
    system: "none",
    writesSap: false,
    outputs: ["docx"],
    task:
      "Çözüm dokümanından (BBP, FS ya da tasarım notu) modüle özgü Customizing adımlarını çıkar ve sıralı bir " +
      "kontrol listesi Word belgesi üret. Her satırda: adım açıklaması, IMG yolu ya da T-code, önkoşullar ve " +
      "sorumlu modül. SAP sistemine bağlanma; yalnız verilen dosyalardan çalış.",
    flow: "single"
  },
  {
    id: "cr-handover",
    phase: "deploy",
    name: "apps.app.crHandover.name",
    description: "apps.app.crHandover.desc",
    infoWhen: "apps.app.crHandover.when",
    skills: ["sap-cr-handover"],
    fields: [
      { id: "transport_no", kind: "text", label: "apps.field.transportNo", hint: "apps.field.transportNoHint", required: true },
      F.notes
    ],
    system: "required",
    writesSap: false,
    outputs: ["docx", "md"],
    task:
      "Verilen transport numarasının içeriğini SAP'den YALNIZ OKUYARAK incele, inen nesneleri ve değişiklikleri " +
      "belgele, UAT adım listesi ve son kullanıcı iletişim metnini yaz, kapanış/teslim dokümanı üret " +
      "(öneri yalnız raporda; SAP'ye yazılmaz).",
    flow: "single"
  },
  {
    id: "enduser-doc",
    phase: "deploy",
    name: "apps.app.endUserDoc.name",
    description: "apps.app.endUserDoc.desc",
    infoWhen: "apps.app.endUserDoc.when",
    skills: ["sap-enduser-doc"],
    fields: [
      { id: "hedef", kind: "text", label: "apps.field.sapObjectOrUrl", hint: "apps.field.sapObjectOrUrlHint", required: true },
      F.notes
    ],
    system: "required",
    writesSap: false,
    outputs: ["docx"],
    task:
      "Verilen T-code, program ya da Fiori uygulaması için SAP'den YALNIZ OKUYARAK ekran görüntülü adım adım son " +
      "kullanıcı kılavuzu (Word) üret. Kullanıcı bilgilerini (ad, şifre, kişisel veri) belgeye yazma.",
    flow: "single"
  },
  {
    id: "excel-compare",
    phase: "run",
    name: "apps.app.excelCompare.name",
    description: "apps.app.excelCompare.desc",
    infoWhen: "apps.app.excelCompare.when",
    skills: ["office-excel-read", "office-excel-transform"],
    fields: [
      { id: "dosya_bir", kind: "files", label: "apps.field.excelFile1", hint: "apps.field.excelFile1Hint", required: true },
      { id: "dosya_iki", kind: "files", label: "apps.field.excelFile2", hint: "apps.field.excelFile2Hint", required: true },
      F.notes
    ],
    system: "none",
    writesSap: false,
    outputs: ["xlsx", "md"],
    task:
      "İki Excel dosyasını office-excel-read ile oku, karşılaştır ve fark raporu üret: eklenen, silinen ve değişen " +
      "hücreler (hücre adresi, eski değer, yeni değer). Fark özetini Markdown olarak, ayrıntılı tabloyu Excel " +
      "(.xlsx) olarak kaydet.",
    flow: "single"
  },
  {
    id: "weekly-report",
    phase: "run",
    name: "apps.app.weeklyReport.name",
    description: "apps.app.weeklyReport.desc",
    infoWhen: "apps.app.weeklyReport.when",
    skills: ["office-docx"],
    fields: [F.files, F.notes],
    requireAny: ["notlar", "dosyalar"],
    system: "none",
    writesSap: false,
    outputs: ["docx"],
    task:
      "Verilen dosyalar ve notlardan (çalışma klasöründeki son 7 günün uygulama çıktıları, belgeler, toplantı notları) " +
      "kısa haftalık durum raporu (Word) üret: tamamlananlar, sürenler, engeller, sonraki adımlar. " +
      "GİZLİ BİLGİ YAZMA: şifre, API anahtarı, kişisel veri, iç IP adresi, müşteri kimlik bilgisi belgeye girmez.",
    flow: "single"
  }
];

/** axet.flows'ta karşılığı olup bizde olmayanlar — yalnız bağlantı. */
export const LINK_APPS: readonly LinkApp[] = [
  { id: "rfp-brd", phase: "presales", name: "apps.link.rfpBrd" },
  { id: "customer-intelligence", phase: "presales", name: "apps.link.customerIntelligence" },
  { id: "fiori-mapping", phase: "explore", name: "apps.link.fioriMapping" },
  { id: "backlog-analyzer", phase: "realize", name: "apps.link.backlogAnalyzer" },
  { id: "ticket-effort", phase: "run", name: "apps.link.ticketEffort" },
  { id: "mttr-insights", phase: "run", name: "apps.link.mttrInsights" },
  { id: "sap-note-dependency", phase: "run", name: "apps.link.sapNoteDependency" },
  { id: "ticket-kpi", phase: "run", name: "apps.link.ticketKpi" }
];

export function findApp(id: string): AppDef | null {
  return APPS.find((a) => a.id === id) ?? null;
}

/** Bütün kartların istediği yetenek adları (tekilleştirilmiş). */
export function allAppSkills(): string[] {
  return [...new Set(APPS.flatMap((a) => a.skills))];
}

// --- RAP iki aşamalı akışın adımları -----------------------------------------

export interface RapStep {
  id: string;
  /** Dosya adı öneki: adım dosyaları bununla bulunuyor; yazma sırası bu. */
  prefix: string;
  label: TranslationKey;
  /** Ajana söylenen dosya deseni (`<ad>` uygulamanın adıyla değişir). */
  pattern: string;
  /** Ajana söylenen içerik. */
  content: string;
}

export const RAP_STEPS: readonly RapStep[] = [
  {
    id: "plan",
    prefix: "00-",
    label: "apps.rap.step.plan",
    pattern: "00-plan.md",
    content:
      "uygulama planı: nesne listesi (tür, ad, dosya), DEV'e yazma sırası, kullanıcının verdiği paket, varsayımlar ve açık sorular"
  },
  { id: "table", prefix: "01-", label: "apps.rap.step.table", pattern: "01-tablo-<ad>.ddl", content: "veritabanı tablosunun DDL kaynağı (define table)" },
  {
    id: "cds",
    prefix: "02-",
    label: "apps.rap.step.cds",
    pattern: "02-cds-<nesne>.cds",
    content: "CDS view entity kaynakları (kök entity ve projeksiyon; her biri ayrı dosya)"
  },
  { id: "bdef", prefix: "03-", label: "apps.rap.step.bdef", pattern: "03-davranis-<ad>.bdef", content: "davranış tanımı (BDEF) kaynağı" },
  { id: "srvd", prefix: "04-", label: "apps.rap.step.srvd", pattern: "04-servis-<ad>.srvd", content: "servis tanımı (SRVD) kaynağı" },
  {
    id: "srvb",
    prefix: "05-",
    label: "apps.rap.step.srvb",
    pattern: "05-baglama-<ad>.md",
    content: "servis bağlama (SRVB) tanımı: ad, bağlanan servis tanımı, OData sürümü ve kategori"
  },
  {
    id: "class",
    prefix: "06-",
    label: "apps.rap.step.class",
    pattern: "06-sinif-<nesne>.abap",
    content: "davranış uygulama sınıfı (behavior pool) kaynağı"
  }
];
