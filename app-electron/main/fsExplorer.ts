import { shell } from "electron";
import { promises as fs, watch as watchSync, renameSync, rmSync } from "node:fs";
import path from "node:path";
import type { AppConfig, FsContentSearchResult, FsEntry, FsImportFilesResult, FsListDirResult, FsReadDocxResult, FsReadImageResult, FsReadTextResult, FsSearchFilesResult, FsWriteTextResult } from "../shared/types";
import { mt } from "./i18n";

const MAX_TEXT_BYTES = 2 * 1024 * 1024; // 2MB — daha büyük dosyalar önizleme için gereksiz/yavaş
const MAX_IMAGE_BYTES = 15 * 1024 * 1024;

const IMAGE_MIME_BY_EXT: Record<string, string> = {
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".bmp": "image/bmp",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon"
};

// Dosya Gezgini paneli sadece bu uygulamanın kendi oluşturduğu klasörleri
// göstermeli — renderer'dan (contextIsolation altında olsa da) gelen bir
// path'in bilgisayardaki HERHANGİ bir dosyayı okumasına izin vermemek için
// tüm fs:* çağrıları burada iki köke sıkıştırılıyor.
//
// İKİNCİ KÖK (`axetWorkspaceDir`) 2026-09-04'te eklendi: sohbet ajanı
// dosyalarını oraya yazıyor ve kullanıcı isteği tam olarak *"kendi gidip txt
// vs yazıyor direkt göreyim müdahale edeyim"*. `projectsBaseDir`'in KARDEŞİ
// (ikisi de Belgeler altında, biri diğerinin içinde değil), yani tek kök
// yeterli değildi. İzin hâlâ kapalı bir liste: bu iki klasörün dışına çıkan
// hiçbir yol kabul edilmiyor.
// ÜÇÜNCÜ KÖK TÜRÜ: kullanıcının kendi eliyle açtığı klasörler (2026-09-05,
// kullanıcı isteği: *"dosya ekranında istediğimiz dizini açabilelim"*).
//
// Yukarıdaki kural bozulmuyor: renderer'dan gelen bir yol hâlâ tek başına
// hiçbir kapıyı açmıyor. Buraya YALNIZCA `dialog:pickExplorerRoot` yazıyor,
// yani yolu ana süreç işletim sisteminin klasör seçme penceresinden BİRİNCİ
// ELDEN alıyor. Kullanıcının gördüğü ve onayladığı bir klasör ile renderer'ın
// uydurduğu bir yol arasındaki fark tam olarak bu.
//
// DİSKE YAZILMIYOR: izin uygulama çalıştığı sürece geçerli. Kalıcı bir liste,
// bir kez açılan klasörü sonsuza kadar açık bırakmak olurdu — panelin kökü
// zaten kaydedilmiyor, yeniden açmak tek tıklık iş.
const grantedRoots = new Set<string>();

/** Kullanıcının klasör penceresinde seçtiği klasöre erişim izni ver. */
export function grantUserRoot(dirPath: string): string {
  const resolved = path.resolve(dirPath);
  grantedRoots.add(resolved);
  return resolved;
}

function allowedRoots(config: AppConfig): string[] {
  return [config.projectsBaseDir, config.axetWorkspaceDir]
    .filter((dir): dir is string => Boolean(dir && dir.trim()))
    .map((dir) => path.resolve(dir))
    .concat([...grantedRoots]);
}

/**
 * İzinli köklerin listesi — gezginin "yukarı" tuşunun NEREDE duracağını
 * bilmesi için.
 *
 * Arayüz bunu bilmeseydi tek seçenek denemek olurdu: bir üst klasöre çıkıp
 * "erişim izni yok" hatasına toslamak. Sınırı önden bilmek, kullanıcıya
 * tıklayamayacağı bir düğme göstermemeyi sağlıyor.
 */
export function listAllowedRoots(config: AppConfig): string[] {
  return allowedRoots(config);
}

export function isPathAllowed(config: AppConfig, targetPath: string): boolean {
  const target = path.resolve(targetPath);
  return allowedRoots(config).some((base) => {
    if (target === base) return true;
    const relative = path.relative(base, target);
    return !relative.startsWith("..") && !path.isAbsolute(relative);
  });
}

export async function listDir(dirPath: string): Promise<FsListDirResult> {
  try {
    const names = await fs.readdir(dirPath);
    const entries: FsEntry[] = [];
    for (const name of names) {
      const full = path.join(dirPath, name);
      try {
        const stat = await fs.stat(full);
        entries.push({
          name,
          path: full,
          isDir: stat.isDirectory(),
          size: stat.size,
          modifiedAt: stat.mtime.toISOString()
        });
      } catch {
        // erişilemeyen tekil bir dosya/klasör tüm listelemeyi düşürmesin
      }
    }
    entries.sort((a, b) => {
      if (a.isDir !== b.isDir) return a.isDir ? -1 : 1;
      return a.name.localeCompare(b.name, "tr", { sensitivity: "base" });
    });
    return { ok: true, entries };
  } catch (err) {
    return { ok: false, error: (err as Error).message };
  }
}

function looksBinary(buffer: Buffer): boolean {
  const sampleLen = Math.min(buffer.length, 8000);
  for (let i = 0; i < sampleLen; i++) {
    if (buffer[i] === 0) return true;
  }
  return false;
}

/**
 * Tamponun geçerli UTF-8 olup olmadığını denetler.
 * TextDecoder fatal:true ile geçersiz bayt dizisinde istisna fırlatır.
 */
function isValidUtf8(buffer: Buffer): boolean {
  try {
    new TextDecoder("utf-8", { fatal: true }).decode(buffer);
    return true;
  } catch {
    return false;
  }
}

export async function readTextFile(filePath: string): Promise<FsReadTextResult> {
  try {
    const stat = await fs.stat(filePath);
    if (stat.isDirectory()) return { ok: false, error: mt("fsExplorer.notAFile") };
    const truncated = stat.size > MAX_TEXT_BYTES;
    const fd = await fs.open(filePath, "r");
    try {
      const readLength = truncated ? MAX_TEXT_BYTES : stat.size;
      const buffer = Buffer.alloc(readLength);
      await fd.read(buffer, 0, readLength, 0);
      if (looksBinary(buffer)) {
        return { ok: false, error: mt("fsExplorer.notText") };
      }
      // UTF-8 olmayan dosyada düzenleme kapalı (salt okunur göster)
      if (!isValidUtf8(buffer)) {
        return { ok: true, content: buffer.toString("utf-8"), truncated, notUtf8: true };
      }
      return { ok: true, content: buffer.toString("utf-8"), truncated };
    } finally {
      await fd.close();
    }
  } catch (err) {
    return { ok: false, error: (err as Error).message, code: (err as NodeJS.ErrnoException).code };
  }
}

// Görüntülemenin karşılığı: kullanıcı ajanın yazdığı dosyayı okuyup DÜZELTEBİLSİN
// (bkz. FileViewer'ın düzenleme kipi). Varsayılan olarak yeni dosya OLUŞTURMUYOR —
// yalnızca var olan, izinli bir yola yazıyor; klasör oluşturmak/silmek bilinçli
// olarak kapsam dışı.
//
// `allowCreate` İSTİSNASI: yönerge kutusu (`ChatInstructionsDialog`) olmayan bir
// `AGENTS.md`'yi oluşturmak zorunda — bir klasörün ilk yönergesi tanım gereği
// henüz yok. Varsayılanı açmak yerine çağrı başına izin isteniyor, çünkü
// görüntüleyicide yanlış yazılmış bir yolun SESSİZCE yeni bir dosya bırakması
// istenmiyor; orada ENOENT doğru cevap.
//
// İzin verildiğinde bile ÜST KLASÖRÜN var olması aranıyor: yol izinli bir kökün
// altında diye (bkz. isPathAllowed) var olmayan bir klasör ağacı yaratmak, bu
// fonksiyonun kapsamı dışında kalmaya devam ediyor.
export async function writeTextFile(
  filePath: string,
  content: string,
  allowCreate = false
): Promise<FsWriteTextResult> {
  try {
    const stat = await fs.stat(filePath).catch((err: NodeJS.ErrnoException) => {
      if (allowCreate && err.code === "ENOENT") return null;
      throw err;
    });
    if (stat?.isDirectory()) return { ok: false, error: mt("fsExplorer.notAFile") };
    if (!stat) {
      const parent = await fs.stat(path.dirname(filePath));
      if (!parent.isDirectory()) return { ok: false, error: mt("fsExplorer.parentMissing") };
    }
    // Atomik yazma: önce geçici dosya, sonra rename.
    // Yarım yazılan dosyanın (çökme, dolu disk) kaynak dosyayı bozmaması için.
    const tmp = `${filePath}.${process.pid}.tmp`;
    try {
      await fs.writeFile(tmp, content, "utf-8");
      renameSync(tmp, filePath);
    } catch (err) {
      try { rmSync(tmp, { force: true }); } catch { /* geçici */ }
      const code = (err as NodeJS.ErrnoException).code;
      if (code === "EPERM" || code === "EBUSY" || code === "EACCES") {
        await fs.writeFile(filePath, content, "utf-8");
        return { ok: true };
      }
      throw err;
    }
    return { ok: true };
  } catch (err) {
    return { ok: false, error: (err as Error).message };
  }
}

// --- Klasör izleme ---
// "Ajan bir dosya yazdı" olayını kullanıcıya YENİLE'ye basmadan göstermek için.
// Tek bir `fs.watch(recursive)` yetiyor: renderer'a sadece "bu kökün altında bir
// şey değişti" deniyor, hangi dosya olduğu SÖYLENMİYOR — ağaç zaten yalnızca AÇIK
// klasörleri yeniden okuyor, dosya bazlı olay ayrıştırmak hiçbir şey kazandırmazdı.
//
// ---------------------------------------------------------------------------
// `@` DOSYA BAHSİ için özyinelemeli arama
// ---------------------------------------------------------------------------
// `listDir` tek bir klasörü listeliyor; composer'da `@` yazıldığında gereken
// ise ağacın TAMAMINDA ada göre arama.
//
// BU ARAMA SINIRLI OLMAK ZORUNDA. Ajan tarafında ölçülmüş bir arıza var:
// kök dizinden başlayan `glob "**/*"` taraması, uygulamayı gözle görülür
// şekilde kilitliyordu. Aynı hatayı burada tekrarlamamak için ÜÇ ayrı fren
// var ve üçü de gerekli:
//   1. Yoksayılan klasörler — `node_modules` tek başına on binlerce dosya.
//   2. Derinlik sınırı — sembolik bağ döngüsü ya da çok derin bir ağaçta
//      tarama sonsuza kadar sürebilir.
//   3. ZAMAN BÜTÇESİ — yukarıdaki ikisi yetmezse tarama süreyle kesiliyor.
//      Kullanıcı yazarken her tuşta çalışan bir arama, "eksik sonuç" verse
//      de "geç sonuç" vermemeli.
const SEARCH_IGNORED = new Set([
  ".git",
  "node_modules",
  ".venv",
  "__pycache__",
  "dist",
  "out",
  "build",
  ".next",
  ".cache",
  // axet-code'un kendi veri klasörü: 281 MB'lık veritabanı ve log'lar.
  // Kullanıcının ajana göstermek isteyeceği bir şey değil.
  ".axet-code"
]);
const SEARCH_MAX_DEPTH = 8;
const SEARCH_BUDGET_MS = 400;
const SEARCH_MAX_RESULTS = 40;

/**
 * Kök altında adı `query`'yi içeren dosyaları arar (küçük/büyük harf ayrımsız).
 *
 * Sıralama isabete göre: tam ad eşleşmesi > adın başında > yolun herhangi
 * bir yerinde. Boş `query` = kökün ilk dosyaları (menü `@` yazılır yazılmaz
 * boş görünmesin diye).
 *
 * Yalnızca DOSYA döndürüyor, klasör değil: bahis metne bir yol yazmak için
 * ve ajana bir klasör yolu vermek nadiren istenen şey.
 */
export async function searchFiles(root: string, query: string): Promise<FsSearchFilesResult> {
  const needle = query.trim().toLowerCase();
  const deadline = Date.now() + SEARCH_BUDGET_MS;
  const hits: Array<{ path: string; rel: string; rank: number }> = [];

  const walk = async (dir: string, depth: number): Promise<void> => {
    if (depth > SEARCH_MAX_DEPTH || Date.now() > deadline || hits.length >= SEARCH_MAX_RESULTS * 4) return;
    let names: string[];
    try {
      names = await fs.readdir(dir);
    } catch {
      return;
    }
    const subdirs: string[] = [];
    for (const name of names) {
      if (Date.now() > deadline) return;
      // Gizli dosyalar atlanıyor ama gizli KLASÖRLER de: `.git` içindeki
      // binlerce nesne aramaya hiçbir şey katmıyor.
      if (name.startsWith(".") || SEARCH_IGNORED.has(name)) continue;
      const full = path.join(dir, name);
      let isDir: boolean;
      try {
        isDir = (await fs.stat(full)).isDirectory();
      } catch {
        continue;
      }
      if (isDir) {
        subdirs.push(full);
        continue;
      }
      const lower = name.toLowerCase();
      const rel = path.relative(root, full);
      if (!needle) {
        hits.push({ path: full, rel, rank: 2 });
        continue;
      }
      if (lower === needle) hits.push({ path: full, rel, rank: 0 });
      else if (lower.startsWith(needle)) hits.push({ path: full, rel, rank: 1 });
      else if (lower.includes(needle)) hits.push({ path: full, rel, rank: 2 });
      else if (rel.toLowerCase().includes(needle)) hits.push({ path: full, rel, rank: 3 });
    }
    // Klasörlere dosyalardan SONRA iniliyor: sığ eşleşmeler derin olanlardan
    // önce toplansın, zaman bütçesi dolarsa elde daha alakalı sonuçlar kalsın.
    for (const sub of subdirs) await walk(sub, depth + 1);
  };

  try {
    await walk(root, 0);
  } catch (err) {
    return { ok: false, error: (err as Error).message, entries: [] };
  }
  hits.sort((a, b) => a.rank - b.rank || a.rel.length - b.rel.length || a.rel.localeCompare(b.rel, "tr"));
  return {
    ok: true,
    entries: hits.slice(0, SEARCH_MAX_RESULTS).map(({ path: full, rel }) => ({ path: full, rel }))
  };
}

// Windows'ta `fs.watch` aynı yazma için birden çok olay üretiyor (rename + change),
// o yüzden debounce burada, main tarafında: renderer'a saniyede onlarca IPC mesajı
// gitmesin.
const WATCH_DEBOUNCE_MS = 300;
// Kendi kendine sürekli değişen, kullanıcıyı ilgilendirmeyen klasörler. Bunlar
// filtrelenmezse bir `git` komutu ya da npm kurulumu ağacı durmadan tazeletir.
// `.axet-code`: ajanın kendi veritabanı sohbet klasörünün İÇİNDE duruyor ve ajan
// her adımda `axet-code.db-wal`'a yazıyor — filtrelenmezse ajan çalıştıkça panel
// durmadan yenileniyordu (ölçüldü, 2026-10-01).
const WATCH_IGNORED = [".git", "node_modules", ".venv", "__pycache__", ".axet-code"];

/** İzleyicinin bildirdiği (köke göre) yol, yok sayılan bir klasörün altında mı. */
export function watchIgnored(filename: string): boolean {
  const parts = filename.split(/[\\/]/);
  return WATCH_IGNORED.some((ignored) => parts.includes(ignored));
}

interface WatchEntry {
  watcher: import("node:fs").FSWatcher;
  timer: NodeJS.Timeout | null;
}

const watchers = new Map<string, WatchEntry>();

export function startWatch(id: string, dirPath: string, onChange: () => void): { ok: boolean; error?: string } {
  stopWatch(id);
  try {
    const watcher = watchSync(dirPath, { recursive: true }, (_event, filename) => {
      if (watchIgnored(typeof filename === "string" ? filename : "")) return;
      const entry = watchers.get(id);
      if (!entry) return;
      if (entry.timer) clearTimeout(entry.timer);
      entry.timer = setTimeout(() => {
        entry.timer = null;
        onChange();
      }, WATCH_DEBOUNCE_MS);
    });
    // İzlenen klasör silinirse `fs.watch` hata fırlatır; bu, izlemeyi bırakmak
    // için yeterli bir sebep ama uygulamayı düşürmek için değil.
    watcher.on("error", () => stopWatch(id));
    watchers.set(id, { watcher, timer: null });
    return { ok: true };
  } catch (err) {
    return { ok: false, error: (err as Error).message };
  }
}

export function stopWatch(id: string): void {
  const entry = watchers.get(id);
  if (!entry) return;
  if (entry.timer) clearTimeout(entry.timer);
  try {
    entry.watcher.close();
  } catch {
    // zaten kapanmış olabilir
  }
  watchers.delete(id);
}

export function stopAllWatches(): void {
  for (const id of [...watchers.keys()]) stopWatch(id);
}

export async function readDocxFile(filePath: string): Promise<FsReadDocxResult> {
  try {
    const mammoth = await import("mammoth");
    const result = await mammoth.convertToHtml({ path: filePath });
    return { ok: true, html: result.value };
  } catch (err) {
    return { ok: false, error: (err as Error).message };
  }
}

export async function readImageDataUrl(filePath: string): Promise<FsReadImageResult> {
  try {
    const ext = path.extname(filePath).toLowerCase();
    const mime = IMAGE_MIME_BY_EXT[ext];
    if (!mime) return { ok: false, error: mt("fsExplorer.unknownImageType") };
    const stat = await fs.stat(filePath);
    if (stat.size > MAX_IMAGE_BYTES) {
      return { ok: false, error: mt("fsExplorer.imageTooLarge") };
    }
    const buffer = await fs.readFile(filePath);
    return { ok: true, dataUrl: `data:${mime};base64,${buffer.toString("base64")}` };
  } catch (err) {
    return { ok: false, error: (err as Error).message };
  }
}

export async function openInExplorer(filePath: string): Promise<void> {
  shell.showItemInFolder(filePath);
}

export async function openExternal(filePath: string): Promise<void> {
  await shell.openPath(filePath);
}

async function findAvailableName(destDir: string, fileName: string): Promise<string> {
  const ext = path.extname(fileName);
  const base = fileName.slice(0, fileName.length - ext.length);
  let candidate = fileName;
  let counter = 1;
  // Hedef klasörde aynı isimde bir dosya varsa üzerine yazmak yerine
  // "isim (1).ext", "isim (2).ext" şeklinde çakışmasız bir ad bulunur —
  // Explorer/Finder'ın sürükle-bırak davranışıyla aynı mantık.
  while (true) {
    try {
      await fs.access(path.join(destDir, candidate));
      candidate = `${base} (${counter}).ext`.replace(".ext", ext);
      counter += 1;
    } catch {
      return candidate;
    }
  }
}

// Dosya Gezgini'ne sürükle-bırak veya "Dosya Ekle" diyaloğu ile dışarıdan
// eklenen dosyaları hedef proje klasörüne kopyalar. Klasörler bilinçli
// olarak atlanıyor (recursive kopyalama şimdilik kapsam dışı) — atlanan
// klasörler renderer'a bildirilip kullanıcıya toast ile gösteriliyor.
export async function importFiles(destDir: string, sourcePaths: string[]): Promise<FsImportFilesResult> {
  try {
    let imported = 0;
    const skippedDirs: string[] = [];
    for (const sourcePath of sourcePaths) {
      const stat = await fs.stat(sourcePath).catch(() => null);
      if (!stat) continue;
      if (stat.isDirectory()) {
        skippedDirs.push(path.basename(sourcePath));
        continue;
      }
      const targetName = await findAvailableName(destDir, path.basename(sourcePath));
      await fs.copyFile(sourcePath, path.join(destDir, targetName));
      imported += 1;
    }
    return { ok: true, imported, skippedDirs };
  } catch (err) {
    return { ok: false, error: (err as Error).message };
  }
}

// --- İçerik araması ---
// Ada göre aramadan (searchFiles) ayrı: dosyaların İÇİNDEKİ metni tarar.
// Üç katmanlı limit: dosya başına 2 MB, toplam 2000 dosya, 10 sn.
// Bu limitler olmadan büyük bir kök (örn. bir monorepo) uygulamayı kilitlerdi.
const CONTENT_SEARCH_EXTENSIONS = new Set([
  ".md", ".txt", ".abap", ".json", ".csv", ".xml", ".yml", ".yaml",
  ".ts", ".tsx", ".js", ".jsx", ".py", ".sql"
]);
const CONTENT_MAX_FILE_BYTES = 2 * 1024 * 1024; // 2 MB
const CONTENT_MAX_FILES = 2000;
const CONTENT_TIMEOUT_MS = 10_000;

/** requestId → iptal bayrağı. İptal isteği arama sürerken geliyor. */
const contentSearchAbort = new Map<string, { cancelled: boolean }>();

export function cancelContentSearch(requestId: string): void {
  const ctrl = contentSearchAbort.get(requestId);
  if (ctrl) ctrl.cancelled = true;
}

/**
 * Kök dizini altındaki metin dosyalarında `query`yi arar (büyük/küçük harf
 * duyarsız). UTF-8 geçersizse latin1 ile yeniden dener — okunan metin
 * görüntüleme içindir, düzenlemeye açılmaz.
 *
 * `.docx` dosyaları mammoth ile ham metne çevrilir, ardından aynı arama
 * uygulanır.
 *
 * Zaman ya da dosya sayısı sınırı dolduğunda `truncated: true` ile döner;
 * hata değil, kısmi sonuç.
 */
export async function searchContentInFiles(
  root: string,
  query: string,
  requestId: string
): Promise<FsContentSearchResult> {
  if (!query.trim()) return { ok: true, hits: [], truncated: false };

  const ctrl = { cancelled: false };
  contentSearchAbort.set(requestId, ctrl);

  const needle = query.trim().toLowerCase();
  const hits: Array<{ path: string; rel: string; line: number; preview: string }> = [];
  let filesScanned = 0;
  let truncated = false;
  const deadline = Date.now() + CONTENT_TIMEOUT_MS;

  function collectHits(text: string, filePath: string): void {
    const rel = path.relative(root, filePath);
    const lines = text.split(/\r?\n/);
    for (let i = 0; i < lines.length; i++) {
      if (lines[i].toLowerCase().includes(needle)) {
        hits.push({ path: filePath, rel, line: i + 1, preview: lines[i].trim().slice(0, 200) });
      }
    }
  }

  const walk = async (dir: string): Promise<void> => {
    if (ctrl.cancelled || Date.now() > deadline || filesScanned >= CONTENT_MAX_FILES) {
      truncated = true;
      return;
    }

    let names: string[];
    try {
      names = await fs.readdir(dir);
    } catch {
      return;
    }

    const subdirs: string[] = [];

    for (const name of names) {
      if (ctrl.cancelled || Date.now() > deadline || filesScanned >= CONTENT_MAX_FILES) {
        truncated = true;
        break;
      }

      if (SEARCH_IGNORED.has(name)) continue;

      const full = path.join(dir, name);
      let stat: import("node:fs").Stats;
      try {
        stat = await fs.stat(full);
      } catch {
        continue;
      }

      if (stat.isDirectory()) {
        subdirs.push(full);
        continue;
      }

      const ext = path.extname(name).toLowerCase();

      // .docx: mammoth ile ham metin çıkar
      if (ext === ".docx") {
        filesScanned++;
        try {
          const mammoth = await import("mammoth");
          const result = await mammoth.extractRawText({ path: full });
          collectHits(result.value, full);
        } catch {
          // okunamadıysa atla
        }
        continue;
      }

      if (!CONTENT_SEARCH_EXTENSIONS.has(ext)) continue;
      if (stat.size > CONTENT_MAX_FILE_BYTES) continue;

      filesScanned++;

      try {
        const buf = await fs.readFile(full);
        if (looksBinary(buf)) continue;
        const text = isValidUtf8(buf)
          ? buf.toString("utf-8")
          : new TextDecoder("latin1").decode(buf);
        collectHits(text, full);
      } catch {
        // dosya okunamadı, atla
      }
    }

    for (const sub of subdirs) {
      if (ctrl.cancelled || Date.now() > deadline || filesScanned >= CONTENT_MAX_FILES) {
        truncated = true;
        break;
      }
      await walk(sub);
    }
  };

  try {
    await walk(root);
  } catch (err) {
    contentSearchAbort.delete(requestId);
    return { ok: false, hits: [], error: (err as Error).message };
  }

  contentSearchAbort.delete(requestId);
  return { ok: true, hits, truncated };
}

