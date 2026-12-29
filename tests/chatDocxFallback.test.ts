/**
 * chatDocxFallback.ts birim testleri
 *
 * Üretilen Buffer'ın gerçek bir ZIP+OOXML yapısı taşıdığını doğrular:
 *   - ZIP imzası (PK magic)
 *   - Merkezi dizin kaydı (End of Central Directory signature)
 *   - [Content_Types].xml, word/document.xml varlığı
 *   - Başlık metni word/document.xml içinde
 *   - Markdown # Başlık → Heading1 stil id'si
 *   - Bullet liste → numPr/numId
 *   - Kod bloğu → Consolas fontu
 *   - Tablo → w:tbl etiketi
 */

import { describe, it, expect } from "vitest";
import { markdownToDocxBuffer } from "../app-electron/main/chatDocxFallback";

function extractZipEntry(buf: Buffer, name: string): string | null {
  // Yerel dosya başlıklarını teker teker tara
  let offset = 0;
  while (offset < buf.length - 30) {
    const sig = buf.readUInt32LE(offset);
    if (sig !== 0x04034b50) break;
    const nameLen = buf.readUInt16LE(offset + 26);
    const extraLen = buf.readUInt16LE(offset + 28);
    const dataLen = buf.readUInt32LE(offset + 22); // compressed = uncompressed (STORE)
    const nameStart = offset + 30;
    const entryName = buf.subarray(nameStart, nameStart + nameLen).toString("utf-8");
    const dataStart = nameStart + nameLen + extraLen;
    if (entryName === name) {
      return buf.subarray(dataStart, dataStart + dataLen).toString("utf-8");
    }
    offset = dataStart + dataLen;
  }
  return null;
}

describe("markdownToDocxBuffer", () => {
  it("ZIP magic bytes ile başlar", () => {
    const buf = markdownToDocxBuffer("# Test", "Başlık");
    // PK = 0x50 0x4B 0x03 0x04
    expect(buf[0]).toBe(0x50);
    expect(buf[1]).toBe(0x4b);
  });

  it("ZIP End of Central Directory imzası içerir", () => {
    const buf = markdownToDocxBuffer("Para", "T");
    const str = buf.toString("binary");
    // End of central directory record: PK\x05\x06
    expect(str).toContain("PK\x05\x06");
  });

  it("[Content_Types].xml içerir", () => {
    const buf = markdownToDocxBuffer("Para", "T");
    const ct = extractZipEntry(buf, "[Content_Types].xml");
    expect(ct).not.toBeNull();
    expect(ct).toContain("document.xml");
  });

  it("word/document.xml içerir", () => {
    const buf = markdownToDocxBuffer("# Merhaba\n\nBu bir paragraf.", "Belge");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).not.toBeNull();
    expect(doc).toContain("w:document");
  });

  it("başlığı document.xml'e yazar", () => {
    const buf = markdownToDocxBuffer("İçerik", "Benim Başlığım");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain("Benim Başlığım");
  });

  it("# Başlık → Heading1 stil id'si", () => {
    const buf = markdownToDocxBuffer("# Birinci Başlık\nMetin", "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain('w:val="Heading1"');
  });

  it("## Başlık → Heading2", () => {
    const buf = markdownToDocxBuffer("## İkinci", "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain('w:val="Heading2"');
  });

  it("bullet liste → numPr", () => {
    const buf = markdownToDocxBuffer("- Madde bir\n- Madde iki", "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain("w:numPr");
    expect(doc).toContain('w:numId w:val="1"'); // bullet = ID 1
  });

  it("numaralı liste → numId 2", () => {
    const buf = markdownToDocxBuffer("1. Birinci\n2. İkinci", "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain('w:numId w:val="2"'); // ordered = ID 2
  });

  it("```kod``` bloğu → Consolas fontu", () => {
    const md = "```python\nprint('merhaba')\n```";
    const buf = markdownToDocxBuffer(md, "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain("Consolas");
  });

  it("GFM tablosu → w:tbl etiketi", () => {
    const md = "| A | B |\n|---|---|\n| 1 | 2 |";
    const buf = markdownToDocxBuffer(md, "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain("<w:tbl>");
  });

  it("XML kaçış karakterleri: & < > ' \"", () => {
    const md = 'AT&T <tag> "tırnak" \'kesme\'';
    const buf = markdownToDocxBuffer(md, "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    // Ham & veya < olmamalı (kaçırılmış olmalı)
    expect(doc).not.toMatch(/[^>]&[^a-z#]/);
    expect(doc).toContain("&amp;");
  });

  it("**kalın** → w:b etiketi", () => {
    const buf = markdownToDocxBuffer("**kalın kelime**", "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain("<w:b/>");
  });

  it("*italik* → w:i etiketi", () => {
    const buf = markdownToDocxBuffer("*italik kelime*", "T");
    const doc = extractZipEntry(buf, "word/document.xml");
    expect(doc).toContain("<w:i/>");
  });

  it("styles.xml varlığı", () => {
    const buf = markdownToDocxBuffer("Para", "T");
    const styles = extractZipEntry(buf, "word/styles.xml");
    expect(styles).not.toBeNull();
    expect(styles).toContain("Heading1");
  });

  it("numbering.xml varlığı", () => {
    const buf = markdownToDocxBuffer("Para", "T");
    const num = extractZipEntry(buf, "word/numbering.xml");
    expect(num).not.toBeNull();
    expect(num).toContain("w:abstractNum");
  });

  it("büyük içerikte Buffer boyutu makul (< 2MB)", () => {
    const lines = Array.from({ length: 200 }, (_, i) => `# Başlık ${i}\n\nParagraf ${i}\n`);
    const buf = markdownToDocxBuffer(lines.join("\n"), "Büyük Belge");
    expect(buf.length).toBeLessThan(2 * 1024 * 1024);
  });
});
