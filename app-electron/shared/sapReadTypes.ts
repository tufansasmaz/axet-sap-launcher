// Transport listesi ve kaynak karşılaştırması — renderer ile main arasındaki paylaşılan tipler.
// Token/şifre BU SINIRI GEÇMEZ: her zaman main process'te kalır.

export interface AdtTransport {
  number: string;
  description: string;
  /** "D" = modifiable, "R" = released, "L" = locked */
  status: string;
  /** CTS E070.AS4USER */
  owner?: string;
  /** CTS E070.TARSSYSTEM */
  target?: string;
}

export interface AdtTransportObject {
  /** PGMID: "R3TR", "LIMU" vb. */
  pgmid: string;
  /** Nesne tipi: "CLAS", "PROG", "TABL" vb. */
  object: string;
  /** Nesne adı */
  name: string;
  /** Kaydedildiği transport/task */
  trkorr: string;
}

export interface ListTransportsResult {
  ok: boolean;
  transports?: AdtTransport[];
  error?: string;
  /** ADT sunucusu çalışmıyor ya da sistem bağlı değil */
  serverDown?: boolean;
}

export interface TransportObjectsResult {
  ok: boolean;
  transport?: string;
  objects?: AdtTransportObject[];
  taskCount?: number;
  owner?: string;
  target?: string;
  error?: string;
  serverDown?: boolean;
}

export interface ObjectSourceResult {
  ok: boolean;
  systemUuid: string;
  source?: string;
  error?: string;
  /** Nesne bu sistemde bulunamadı */
  missing?: boolean;
  /** ADT sunucusu çalışmıyor */
  serverDown?: boolean;
}

export interface CompareSourceParams {
  leftProjectDir: string;
  rightProjectDir: string;
  leftUuid: string;
  rightUuid: string;
  name: string;
  /** "class" | "program" | "function" | "cds" | "table" vb. */
  objectType: string;
  /** Yalnız sınıflar için: "definitions" | "implementations" | "macros" | "testclasses" | "all" */
  include?: string;
  /** Fonksiyon modülü için gerekli */
  functionGroup?: string;
}

export interface CompareSourceResult {
  ok: boolean;
  left: ObjectSourceResult;
  right: ObjectSourceResult;
}

// --- Monitör: Dump'lar (adt_dumps) ---

export interface AdtDumpItem {
  /** İstisna / kategori başlığı */
  title: string;
  /** Dump tarihi — ISO-8601 ya da SAP biçimi */
  date: string;
  /** Kayıtlı ADT URI (ayrıntı için) */
  uri?: string;
  /** Kategori listesi */
  categories?: string[];
}

export interface AdtDumpsResult {
  ok: boolean;
  dumps?: AdtDumpItem[];
  error?: string;
  serverDown?: boolean;
}

// --- Monitör: İptal edilen arka plan işleri (TBTCO) ---

export interface AdtJobItem {
  /** Job adı (TBTCO.JOBNAME) */
  jobname: string;
  /** Başlangıç tarihi (TBTCO.STRTDATE — YYYYMMDD biçimi) */
  startDate: string;
  /** Başlangıç saati (TBTCO.STRTTIME — HHMMSS biçimi) */
  startTime: string;
}

export interface AdtJobsResult {
  ok: boolean;
  jobs?: AdtJobItem[];
  error?: string;
  serverDown?: boolean;
}

// --- Gezgin: Paket içeriği (adt_list_package) ---

export interface AdtPackageObject {
  name: string;
  /** Nesne tipi kısa kodu (CLAS, PROG, TABL vb.) */
  type: string;
  uri?: string;
  description?: string;
}

export interface AdtPackageResult {
  ok: boolean;
  package?: string;
  objects?: AdtPackageObject[];
  count?: number;
  error?: string;
  serverDown?: boolean;
}

// --- Gezgin: Nesne arama (adt_search) ---

export interface AdtSearchItem {
  name: string;
  type: string;
  uri?: string;
  description?: string;
}

export interface AdtSearchResult {
  ok: boolean;
  count?: number;
  objects?: AdtSearchItem[];
  error?: string;
  serverDown?: boolean;
}

// --- Gezgin: Nerede kullanılıyor (adt_where_used) ---

export interface AdtWhereUsedItem {
  name: string;
  type: string;
  uri?: string;
  description?: string;
}

export interface AdtWhereUsedResult {
  ok: boolean;
  usages?: AdtWhereUsedItem[];
  error?: string;
  serverDown?: boolean;
}

// --- Gezgin: Sürüm geçmişi (adt_revisions) ---

export interface AdtRevisionItem {
  uri?: string;
  date: string;
  author?: string;
  version?: string;
  versionTitle?: string;
}

export interface AdtRevisionsResult {
  ok: boolean;
  revisions?: AdtRevisionItem[];
  error?: string;
  serverDown?: boolean;
}

// --- Gezgin: Nesne kaynağı (adt_get_source) — tek sistemli ---

export interface AdtSingleSourceResult {
  ok: boolean;
  source?: string;
  error?: string;
  missing?: boolean;
  serverDown?: boolean;
}

// --- IPC parametre tipleri ---

export interface GetDumpsParams {
  projectDir: string;
}

export interface GetJobsParams {
  projectDir: string;
}

export interface ListPackageParams {
  projectDir: string;
  packageName: string;
}

export interface SearchObjectsParams {
  projectDir: string;
  query: string;
  objType?: string;
}

export interface GetWhereUsedParams {
  projectDir: string;
  name: string;
  objectType: string;
}

export interface GetRevisionsParams {
  projectDir: string;
  name: string;
  objectType: string;
}

export interface GetSingleSourceParams {
  projectDir: string;
  name: string;
  objectType: string;
  include?: string;
  functionGroup?: string;
}
