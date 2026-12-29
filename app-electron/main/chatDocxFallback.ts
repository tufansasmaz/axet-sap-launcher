/**
 * Yedek DOCX üreticisi — python-docx olmadığında ya da Python çalıştırılamadığında
 * devreye girer. Node.js'in yerleşik modülleriyle (zlib yok, STORE yöntemi)
 * geçerli bir .docx (OOXML ZIP) üretir.
 *
 * Desteklenen Markdown alt kümesi (chatPrint.ts ile aynı gramer):
 *   # … ######  Başlık (Heading 1-6)
 *   - / * / +   Madde işareti listesi
 *   1.           Numaralı liste
 *   | a | b |   GFM tablosu
 *   ```code```   Çitlenmiş kod bloğu
 *   > quote      Alıntı
 *   ---          Yatay çizgi
 *   **bold** *italic* `code`  Satır içi biçimlendirme
 *   boş satır    Paragraf sonu
 *
 * ZIP kapsayıcısı: STORE (sıkıştırmasız) yöntemi — node:zlib gerektirmez.
 * Chromium zaten Deflate'i destekliyor ama python-docx yedekte olan senaryo
 * düşük-kaynak bir ortam olabilir; sade tutmak test edilebilirliği de artırır.
 */

// Markdown ayrıştırıcı desenleri — `src/lib/markdownLite.tsx` ile birebir aynı.
// Node sürecinde `.tsx` dosyası içe aktarılamaz (tsconfig.node.json'da JSX yok);
// bu yüzden sabitleri buraya kopyaladık. Gramer değişirse iki yerde güncellenmeli.
const INLINE_TOKEN =
  /(`[^`]+`)|(\*\*[^*]+\*\*)|(~~[^~]+~~)|(\*[^*\n]+\*)|(\[[^\]]+\]\([^)\s]+\))|(https?:\/\/[^\s)]+)/g;
const TABLE_DIVIDER = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
function splitRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}
const HEADING_RE = /^(#{1,6})\s+(.*)$/;
const HR_RE = /^(-{3,}|\*{3,}|_{3,})$/;
const QUOTE_RE = /^\s*>\s?(.*)$/;
const ORDERED_RE = /^\s*\d{1,3}[.)]\s+(.*)$/;
const BULLET_RE = /^\s*[-*+]\s+(.*)$/;

// ---------------------------------------------------------------------------
// Minimal ZIP STORE yazıcı (sıkıştırma yok)
// ---------------------------------------------------------------------------

function buildZip(entries: { name: string; data: Buffer }[]): Buffer {
  const locals: Buffer[] = [];
  const centrals: Buffer[] = [];
  let offset = 0;

  for (const { name, data } of entries) {
    const nameBytes = Buffer.from(name, "utf-8");
    const crc = crc32(data);

    const local = Buffer.allocUnsafe(30 + nameBytes.length + data.length);
    let p = 0;
    local.writeUInt32LE(0x04034b50, p); p += 4;
    local.writeUInt16LE(20, p); p += 2;
    local.writeUInt16LE(0, p); p += 2;
    local.writeUInt16LE(0, p); p += 2;
    local.writeUInt16LE(0, p); p += 2;
    local.writeUInt16LE(0, p); p += 2;
    local.writeUInt32LE(crc, p); p += 4;
    local.writeUInt32LE(data.length, p); p += 4;
    local.writeUInt32LE(data.length, p); p += 4;
    local.writeUInt16LE(nameBytes.length, p); p += 2;
    local.writeUInt16LE(0, p); p += 2;
    nameBytes.copy(local, p); p += nameBytes.length;
    data.copy(local, p);
    locals.push(local);

    const central = Buffer.allocUnsafe(46 + nameBytes.length);
    let cp = 0;
    central.writeUInt32LE(0x02014b50, cp); cp += 4; // central dir signature
    central.writeUInt16LE(20, cp); cp += 2;          // version made by
    central.writeUInt16LE(20, cp); cp += 2;          // version needed
    central.writeUInt16LE(0, cp); cp += 2;
    central.writeUInt16LE(0, cp); cp += 2;
    central.writeUInt16LE(0, cp); cp += 2;
    central.writeUInt16LE(0, cp); cp += 2;
    central.writeUInt32LE(crc, cp); cp += 4;
    central.writeUInt32LE(data.length, cp); cp += 4;
    central.writeUInt32LE(data.length, cp); cp += 4;
    central.writeUInt16LE(nameBytes.length, cp); cp += 2;
    central.writeUInt16LE(0, cp); cp += 2; // extra
    central.writeUInt16LE(0, cp); cp += 2; // comment
    central.writeUInt16LE(0, cp); cp += 2; // disk start
    central.writeUInt16LE(0, cp); cp += 2; // internal attr
    central.writeUInt32LE(0, cp); cp += 4; // external attr
    central.writeUInt32LE(offset, cp); cp += 4; // offset of local
    nameBytes.copy(central, cp);
    centrals.push(central);
    offset += local.length;
  }

  const centralBuf = Buffer.concat(centrals);
  const eocdr = Buffer.allocUnsafe(22);
  let ep = 0;
  eocdr.writeUInt32LE(0x06054b50, ep); ep += 4; // end of central directory
  eocdr.writeUInt16LE(0, ep); ep += 2;           // disk number
  eocdr.writeUInt16LE(0, ep); ep += 2;           // start disk
  eocdr.writeUInt16LE(entries.length, ep); ep += 2;
  eocdr.writeUInt16LE(entries.length, ep); ep += 2;
  eocdr.writeUInt32LE(centralBuf.length, ep); ep += 4;
  eocdr.writeUInt32LE(offset, ep); ep += 4;
  eocdr.writeUInt16LE(0, ep);                    // comment length

  return Buffer.concat([...locals, centralBuf, eocdr]);
}

// CRC-32 IEEE 802.3 (standart ZIP)
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    t[i] = c;
  }
  return t;
})();

function crc32(buf: Buffer): number {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

// ---------------------------------------------------------------------------
// OOXML yardımcı fonksiyonlar
// ---------------------------------------------------------------------------

function escXml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

/** Satır içi markdown → Word runs. */
function inlineToRuns(text: string): string {
  let out = "";
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  INLINE_TOKEN.lastIndex = 0;
  while ((match = INLINE_TOKEN.exec(text))) {
    if (match.index > lastIndex) out += `<w:r><w:t xml:space="preserve">${escXml(text.slice(lastIndex, match.index))}</w:t></w:r>`;
    const token = match[0];
    if (token.startsWith("`")) {
      out += `<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="18"/><w:shd w:fill="F1F1F4" w:val="clear"/></w:rPr><w:t>${escXml(token.slice(1, -1))}</w:t></w:r>`;
    } else if (token.startsWith("**")) {
      out += `<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">${escXml(token.slice(2, -2))}</w:t></w:r>`;
    } else if (token.startsWith("~~")) {
      out += `<w:r><w:rPr><w:strike/></w:rPr><w:t xml:space="preserve">${escXml(token.slice(2, -2))}</w:t></w:r>`;
    } else if (token.startsWith("*")) {
      out += `<w:r><w:rPr><w:i/></w:rPr><w:t xml:space="preserve">${escXml(token.slice(1, -1))}</w:t></w:r>`;
    } else if (token.startsWith("[")) {
      const lm = /\[([^\]]+)\]\(([^)\s]+)\)/.exec(token);
      const label = lm ? lm[1] : token;
      out += `<w:r><w:t xml:space="preserve">${escXml(label)}</w:t></w:r>`;
    } else {
      out += `<w:r><w:t xml:space="preserve">${escXml(token)}</w:t></w:r>`;
    }
    lastIndex = match.index + token.length;
  }
  if (lastIndex < text.length) out += `<w:r><w:t xml:space="preserve">${escXml(text.slice(lastIndex))}</w:t></w:r>`;
  return out;
}

function para(text: string, styleId = "Normal"): string {
  return `<w:p><w:pPr><w:pStyle w:val="${styleId}"/></w:pPr>${inlineToRuns(text)}</w:p>`;
}

function heading(text: string, level: number): string {
  const id = `Heading${Math.min(level, 6)}`;
  return `<w:p><w:pPr><w:pStyle w:val="${id}"/></w:pPr>${inlineToRuns(text)}</w:p>`;
}

function bullet(text: string, ordered: boolean, num: number): string {
  if (ordered) {
    return `<w:p><w:pPr><w:pStyle w:val="Normal"/><w:numPr><w:ilvl w:val="0"/><w:numId w:val="2"/></w:numPr></w:pPr>${inlineToRuns(`${num}. ${text}`)}</w:p>`;
  }
  return `<w:p><w:pPr><w:pStyle w:val="Normal"/><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>${inlineToRuns(text)}</w:p>`;
}

function codeBlock(lines: string[], lang: string): string {
  const header = lang ? `<w:p><w:pPr><w:pStyle w:val="Normal"/><w:shd w:fill="F4F4F7" w:val="clear"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="17"/><w:b/></w:rPr><w:t>${escXml(lang.toUpperCase())}</w:t></w:r></w:p>` : "";
  const rows = lines.map(
    (l) =>
      `<w:p><w:pPr><w:pStyle w:val="Normal"/><w:shd w:fill="FAFAFB" w:val="clear"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="17"/></w:rPr><w:t xml:space="preserve">${escXml(l || " ")}</w:t></w:r></w:p>`
  );
  return header + rows.join("");
}

function table(headers: string[], rows: string[][]): string {
  const head = headers
    .map(
      (h) =>
        `<w:tc><w:tcPr><w:shd w:fill="F4F4F7" w:val="clear"/></w:tcPr><w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr><w:r><w:rPr><w:b/></w:rPr><w:t>${escXml(h)}</w:t></w:r></w:p></w:tc>`
    )
    .join("");
  const bodyRows = rows
    .map(
      (row) =>
        `<w:tr>${headers
          .map(
            (_, ci) =>
              `<w:tc><w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr>${inlineToRuns(row[ci] ?? "")}</w:p></w:tc>`
          )
          .join("")}</w:tr>`
    )
    .join("");
  return `<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="0" w:type="auto"/></w:tblPr><w:tr>${head}</w:tr>${bodyRows}</w:tbl>`;
}

function quote(lines: string[]): string {
  return lines
    .map(
      (l) =>
        `<w:p><w:pPr><w:pStyle w:val="Normal"/><w:ind w:left="480"/><w:jc w:val="both"/></w:pPr><w:r><w:rPr><w:i/><w:color w:val="4A4A55"/></w:rPr><w:t xml:space="preserve">${escXml(l)}</w:t></w:r></w:p>`
    )
    .join("");
}

/** Markdown → Word XML paragrafları. */
function markdownToWordXml(content: string): string {
  const lines = content.split(/\r?\n/);
  const blocks: string[] = [];
  let paraBuffer: string[] = [];
  let listBuffer: string[] = [];
  let listOrdered = false;
  let quoteBuffer: string[] = [];

  const flushPara = () => {
    if (paraBuffer.length === 0) return;
    blocks.push(para(paraBuffer.join("\n")));
    paraBuffer = [];
  };
  const flushList = () => {
    if (listBuffer.length === 0) return;
    listBuffer.forEach((item, idx) => blocks.push(bullet(item, listOrdered, idx + 1)));
    listBuffer = [];
  };
  const flushQuote = () => {
    if (quoteBuffer.length === 0) return;
    blocks.push(quote(quoteBuffer));
    quoteBuffer = [];
  };
  const flushAll = () => { flushPara(); flushList(); flushQuote(); };

  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (trimmed.startsWith("```")) {
      flushAll();
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      i++;
      blocks.push(codeBlock(codeLines, lang));
      continue;
    }

    const hm = HEADING_RE.exec(trimmed);
    if (hm) {
      flushAll();
      blocks.push(heading(hm[2], hm[1].length));
      i++;
      continue;
    }

    if (HR_RE.test(trimmed)) {
      flushAll();
      blocks.push(`<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="DCDCE2"/></w:pBdr></w:pPr></w:p>`);
      i++;
      continue;
    }

    if (trimmed.includes("|") && i + 1 < lines.length && TABLE_DIVIDER.test(lines[i + 1])) {
      flushAll();
      const headers = splitRow(line);
      i += 2;
      const trows: string[][] = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim() !== "") {
        trows.push(splitRow(lines[i]));
        i++;
      }
      blocks.push(table(headers, trows));
      continue;
    }

    const qm = QUOTE_RE.exec(line);
    if (qm) {
      flushPara();
      flushList();
      quoteBuffer.push(qm[1]);
      i++;
      continue;
    }

    const om = ORDERED_RE.exec(line);
    if (om) {
      flushPara();
      flushQuote();
      if (!listOrdered) flushList();
      listOrdered = true;
      listBuffer.push(om[1]);
      i++;
      continue;
    }

    const bm = BULLET_RE.exec(line);
    if (bm) {
      flushPara();
      flushQuote();
      if (listOrdered) flushList();
      listOrdered = false;
      listBuffer.push(bm[1]);
      i++;
      continue;
    }

    if (trimmed === "") {
      flushAll();
      i++;
      continue;
    }

    flushList();
    flushQuote();
    paraBuffer.push(line);
    i++;
  }
  flushAll();
  return blocks.join("\n");
}

// ---------------------------------------------------------------------------
// OOXML belge parçaları
// ---------------------------------------------------------------------------

const CONTENT_TYPES = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
</Types>`;

const RELS = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>`;

const DOC_RELS = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
</Relationships>`;

// Basit liste numaralandırma tanımı (ID 1 = bullet, ID 2 = ordered)
const NUMBERING = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:abstractNum w:abstractNumId="0">
    <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="&#x2022;"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr></w:lvl>
  </w:abstractNum>
  <w:abstractNum w:abstractNumId="1">
    <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr></w:lvl>
  </w:abstractNum>
  <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>
  <w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>
</w:numbering>`;

function styles(): string {
  // Normal + Heading1-6 + TableGrid
  const headings = [1, 2, 3, 4, 5, 6].map((n) => {
    const pt = [28, 24, 20, 18, 16, 14][n - 1];
    return `<w:style w:type="paragraph" w:styleId="Heading${n}"><w:name w:val="heading ${n}"/><w:pPr><w:spacing w:before="240" w:after="120"/><w:keepNext/></w:pPr><w:rPr><w:b/><w:sz w:val="${pt}"/><w:color w:val="1B1B1F"/></w:rPr></w:style>`;
  }).join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:after="140"/></w:pPr><w:rPr><w:rFonts w:ascii="Segoe UI" w:hAnsi="Segoe UI"/><w:sz w:val="22"/><w:color w:val="1B1B1F"/></w:rPr></w:style>
  ${headings}
  <w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders><w:top w:val="single" w:sz="4" w:color="DCDCE2"/><w:left w:val="single" w:sz="4" w:color="DCDCE2"/><w:bottom w:val="single" w:sz="4" w:color="DCDCE2"/><w:right w:val="single" w:sz="4" w:color="DCDCE2"/><w:insideH w:val="single" w:sz="4" w:color="DCDCE2"/><w:insideV w:val="single" w:sz="4" w:color="DCDCE2"/></w:tblBorders></w:tblPr></w:style>
</w:styles>`;
}

export interface DocxInput {
  title: string;
  bodyXml: string; // markdownToWordXml çıktısı
}

function document(title: string, bodyXml: string): string {
  const titlePara = `<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>${escXml(title)}</w:t></w:r></w:p>`;
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <w:body>${titlePara}${bodyXml}<w:sectPr><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr></w:body>
</w:document>`;
}

/** Markdown metnini geçerli bir .docx Buffer'ına çevirir. */
export function markdownToDocxBuffer(markdown: string, title: string): Buffer {
  const bodyXml = markdownToWordXml(markdown);
  const entries = [
    { name: "[Content_Types].xml", data: Buffer.from(CONTENT_TYPES, "utf-8") },
    { name: "_rels/.rels", data: Buffer.from(RELS, "utf-8") },
    { name: "word/document.xml", data: Buffer.from(document(title, bodyXml), "utf-8") },
    { name: "word/_rels/document.xml.rels", data: Buffer.from(DOC_RELS, "utf-8") },
    { name: "word/styles.xml", data: Buffer.from(styles(), "utf-8") },
    { name: "word/numbering.xml", data: Buffer.from(NUMBERING, "utf-8") }
  ];
  return buildZip(entries);
}
