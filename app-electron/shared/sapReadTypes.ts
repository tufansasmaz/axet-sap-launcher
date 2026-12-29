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
