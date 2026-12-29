/**
 * Atomik dosya yazma yardımcısı.
 * Önce geçici dosyaya (`.tmp` ya da `.<pid>.tmp`), sonra rename ile yazar.
 * Yazma yarıda kesilse bile (uygulama kapanması, dolu disk, elektrik kesintisi)
 * hedef dosya tutarlı ya da eski hâlinde kalır.
 */
import { mkdirSync, renameSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";

export interface AtomicWriteOptions {
  /**
   * Geçici dosya adına process.pid ekle (varsayılan: false).
   * Aynı dosyaya birden çok sürecin yazabileceği durumlarda çakışmayı önler.
   */
  pid?: boolean;
  /**
   * Hedef dosyanın üst dizinlerini oluştur (varsayılan: false).
   */
  mkdirp?: boolean;
  /**
   * Windows'ta virüs tarayıcısı/yedekleme uygulaması dosyayı tutuyorsa
   * (EPERM/EBUSY/EACCES) rename yerine doğrudan yaz (varsayılan: false).
   * Etkin değilse bu hataları da fırlatır.
   */
  epermFallback?: boolean;
}

/**
 * UTF-8 içeriği atomik olarak dosyaya yazar.
 * Başarısız olursa geçici dosyayı temizler ve hatayı fırlatır.
 */
export function atomicWriteUtf8(
  file: string,
  content: string,
  opts: AtomicWriteOptions = {}
): void {
  const tmp = opts.pid ? `${file}.${process.pid}.tmp` : `${file}.tmp`;
  if (opts.mkdirp) {
    mkdirSync(path.dirname(file), { recursive: true });
  }
  try {
    writeFileSync(tmp, content, "utf-8");
    renameSync(tmp, file);
  } catch (err) {
    try {
      rmSync(tmp, { force: true });
    } catch {
      /* geçici dosya temizlenemedi — devam */
    }
    if (opts.epermFallback) {
      const code = (err as NodeJS.ErrnoException).code;
      if (code === "EPERM" || code === "EBUSY" || code === "EACCES") {
        writeFileSync(file, content, "utf-8");
        return;
      }
    }
    throw err;
  }
}
