/**
 * DOCX üretici — iki katmanlı:
 *   1. Python katmanı: `resolvePython()` + `build_docx.py` (python-docx, NTT ev teması).
 *      `python -I -S` ile çalıştırılır; stdin'e markdown, stdout'tan docx baytları alınır.
 *   2. Yedek JS katmanı: `chatDocxFallback.ts` (saf OOXML, bağımlılıksız ZIP STORE).
 *
 * Tercih sırası: Python varsa ve python-docx kuruluysa Python kullanılır;
 * yoksa yedek JS devreye girer. Caller hatayı görür; hangi yolun seçildiği
 * dönen `via` alanıyla raporlanır.
 */

import { execFile } from "child_process";
import { tmpdir } from "os";
import * as fs from "fs";
import * as path from "path";
import { promisify } from "util";
import { resolvePython } from "./doctor";
import { getToolkitRoot } from "./sapToolkit";
import { markdownToDocxBuffer } from "./chatDocxFallback";

const execFileAsync = promisify(execFile);

export interface DocxWriteResult {
  via: "python" | "js-fallback";
}

/** python-docx paketinin kurulu olup olmadığını hızlıca denetler. */
async function hasPythonDocx(pythonExe: string): Promise<boolean> {
  try {
    await execFileAsync(pythonExe, ["-I", "-S", "-c", "import docx"], { timeout: 6000 });
    return true;
  } catch {
    return false;
  }
}

/**
 * Markdown metnini `.docx` dosyasına yazar.
 * @param markdown Dışa aktarılacak markdown içeriği.
 * @param title    Belge başlığı (Word başlık sayfası + --title argümanı).
 * @param destPath Hedef .docx dosya yolu (mevcut ise üzerine yazar).
 */
export async function writeChatDocx(
  markdown: string,
  title: string,
  destPath: string
): Promise<DocxWriteResult> {
  // 1. Python + build_docx.py yolunu dene
  const python = await resolvePython();
  if (python) {
    const toolkitRoot = getToolkitRoot();
    if (toolkitRoot) {
      const scriptPath = path.join(
        toolkitRoot,
        "office-tools",
        "skills",
        "office-docx",
        "scripts",
        "build_docx.py"
      );
      if (fs.existsSync(scriptPath) && (await hasPythonDocx(python.exe))) {
        // Markdown'ı geçici dosyaya yaz; betik stdin'den değil dosyadan okuyor
        const tmpMd = path.join(tmpdir(), `axet-chat-export-${Date.now()}.md`);
        try {
          fs.writeFileSync(tmpMd, markdown, "utf-8");
          await execFileAsync(
            python.exe,
            [
              "-I",
              "-S",
              scriptPath,
              "--input",
              tmpMd,
              "--output",
              destPath,
              "--title",
              title
            ],
            { timeout: 30_000 }
          );
          return { via: "python" };
        } finally {
          try { fs.unlinkSync(tmpMd); } catch { /* ignore */ }
        }
      }
    }
  }

  // 2. Yedek: saf JS OOXML
  const buf = markdownToDocxBuffer(markdown, title);
  fs.writeFileSync(destPath, buf);
  return { via: "js-fallback" };
}
