// Proje kartı bağlam bloğu — sohbet ve Uygulamalar istemlerine eklenir.
//
// Kural: packageName ve transport yalnız KULLANICI doldurmuşsa bloka girer.
// Boşsa [BİLİNMİYOR] yazılır — ajan bu alanı tahmin etmez, kullanıcıya sorar.
// customerName dışa gönderilir çünkü bilgi kısmen ajana iletilir; bu yüzden
// test dosyalarına gerçek müşteri adı yazılmaz — yer tutucu kullanılır.

import type { ProjectCard } from "../../app-electron/shared/types";

const UNKNOWN = "[BİLİNMİYOR — kullanıcıya sor]";

/**
 * Proje kartından kısa bir bağlam bloğu üretir.
 * Boşsa `null` döner (ekleme yapılmaz).
 */
export function buildProjectCardContextBlock(
  card: ProjectCard | undefined | null,
  projectName: string
): string | null {
  if (!card) return null;
  const lines: string[] = [];

  lines.push(`[Proje kartı — "${projectName}"]`);

  if (card.customerName.trim()) {
    lines.push(`Müşteri/proje: ${card.customerName.trim()}`);
  }

  if (card.linkedSystems.length > 0) {
    const sysList = card.linkedSystems
      .map((s) => `${s.sid} (${s.role})`)
      .join(", ");
    lines.push(`Bağlı sistemler: ${sysList}`);
  }

  lines.push(
    `Geliştirme paketi: ${card.packageName.trim() || UNKNOWN}`
  );
  lines.push(`Varsayılan transport: ${card.transport.trim() || UNKNOWN}`);

  if (card.notes.trim()) {
    lines.push(`Proje kuralları: ${card.notes.trim()}`);
  }

  if (card.docLanguage) {
    const langLabel = card.docLanguage === "tr" ? "Türkçe" : "İngilizce";
    lines.push(`Belge dili: ${langLabel}`);
  }

  lines.push(
    "Paket ve transport bilmiyorsan TAHMİN ETME; yukarıda [BİLİNMİYOR] yazıyorsa kullanıcıya sor."
  );
  lines.push("[Proje kartı sonu]");

  return lines.join("\n");
}
