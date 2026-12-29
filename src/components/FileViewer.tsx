import { useEffect, useRef, useState, type MouseEvent } from "react";
import { AlertTriangle, FileWarning, FolderOpen, ExternalLink, Pencil, Save, ZoomIn, ZoomOut } from "lucide-react";
import { useT } from "../i18n";
import { btn } from "../ui/buttons";
import { resolveDocxLink, sanitizeDocxHtml } from "../lib/sanitizeDocxHtml";
import { renderMarkdownLite } from "../lib/markdownLite";
import { highlightCode } from "../lib/highlightLite";

interface Props {
  path: string;
  name: string;
  /**
   * Metin dosyalarında "Düzenle" düğmesini açar (kullanıcı isteği: ajanın
   * yazdığı dosyayı *"direkt göreyim müdahale edeyim"*). SAP Launcher
   * ekranındaki önizlemede KAPALI — orası bilinçli olarak salt okunur.
   * Kırpılmış (truncated) dosyalarda düzenleme yine kapalı: ekrandaki metni
   * kaydetmek dosyanın geri kalanını SİLERDİ.
   */
  editable?: boolean;
  /**
   * Dosya diskte değiştiğinde artan bir sayaç. Değişince içerik yeniden
   * okunuyor — ajan aynı dosyayı tekrar yazdığında ekranda eski hâli
   * kalmasın. Düzenleme kipinde YOK SAYILIYOR: kullanıcının yazdıklarının
   * üzerine gelen bir tazeleme, kaybedilen emek demek.
   */
  reloadToken?: number;
  /**
   * Kaydedilmemiş değişiklik durumu değişince çağrılır. Belge sekmeleri
   * (DocFilesContext) bu bilgiyle sekme başlığına kaydedilmemiş nokta koyar.
   */
  onDirtyChange?: (dirty: boolean) => void;
}

type LoadState =
  | { kind: "loading" }
  | { kind: "text"; content: string; truncated: boolean; notUtf8?: boolean }
  | { kind: "docx"; html: string }
  | { kind: "image"; dataUrl: string }
  | { kind: "unsupported" }
  | { kind: "error"; message: string };

const IMAGE_EXTENSIONS = new Set([".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico"]);
// Uygulama içinde asla render edilmeye çalışılmayacak, doğrudan "harici aç"
// önerilecek uzantılar (pdf gibi ikili formatlar için Chromium <embed>
// desteği ortama göre değişken davranabiliyor — güvenli taraf: yönlendir).
const UNSUPPORTED_EXTENSIONS = new Set([".pdf", ".xlsx", ".xls", ".pptx", ".zip", ".exe"]);

const MARKDOWN_EXTENSIONS = new Set([".md", ".mdx", ".markdown"]);

// CSV/TSV ayrıştırma: RFC-4180 benzeri basit bölme (tırnak içi virgülü doğru işler).
function parseCsv(content: string, sep: string): string[][] {
  return content
    .split(/\r?\n/)
    .filter((line) => line.trim() !== "")
    .map((line) => {
      const cells: string[] = [];
      let cur = "";
      let inQ = false;
      for (let i = 0; i < line.length; i++) {
        const ch = line[i];
        if (inQ) {
          if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; }
          else if (ch === '"') inQ = false;
          else cur += ch;
        } else if (ch === '"') {
          inQ = true;
        } else if (ch === sep) {
          cells.push(cur); cur = "";
        } else {
          cur += ch;
        }
      }
      cells.push(cur);
      return cells;
    });
}

// highlightCode'dan dil belirlemek için uzantı → lang eşlemesi.
const EXT_TO_LANG: Record<string, string> = {
  ".ts": "ts", ".tsx": "ts", ".js": "js", ".jsx": "js",
  ".py": "python", ".sh": "sh", ".bash": "bash", ".zsh": "zsh",
  ".sql": "sql", ".abap": "abap", ".cds": "cds", ".ddl": "ddl",
  ".yaml": "yaml", ".yml": "yaml", ".toml": "toml",
  ".ps1": "ps1", ".psm1": "ps1",
  ".ini": "ini", ".env": "ini",
};

function extOf(name: string): string {
  const idx = name.lastIndexOf(".");
  return idx === -1 ? "" : name.slice(idx).toLowerCase();
}

// DOCX önizlemesindeki bağlantılar tarayıcının kendi davranışına
// bırakılmıyor: bir http(s) bağlantısı ana pencereyi — `window.api` ile
// birlikte — başka bir sayfaya götürürdü, orta tık yeni pencere açardı.
// Sayfa içi bağlantı önizlemede kalıyor, web/e-posta sistem tarayıcısına
// gidiyor (bkz. resolveDocxLink).
function handleDocxLinkClick(event: MouseEvent<HTMLDivElement>) {
  const anchor = (event.target as Element | null)?.closest?.("a");
  if (!anchor || !event.currentTarget.contains(anchor)) return;
  event.preventDefault();
  event.stopPropagation();
  const action = resolveDocxLink(anchor.getAttribute("href"));
  if (action.kind === "anchor") {
    const target = Array.from(event.currentTarget.querySelectorAll("[id]")).find((el) => el.id === action.id);
    target?.scrollIntoView({ block: "start" });
  } else if (action.kind === "external") {
    window.api.openExternalUrl(action.url).catch(() => {});
  }
}

export default function FileViewer({ path, name, editable = false, reloadToken = 0, onDirtyChange }: Props) {
  const t = useT();
  const [state, setState] = useState<LoadState>({ kind: "loading" });
  // Resim yakınlaştırma: 1 = %100, adım 0.25.
  const [zoom, setZoom] = useState(1);
  // `null` = okuma kipi. Doluysa düzenleme kipindeyiz ve taslak burada.
  const [editDraft, setEditDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  // Düzenlerken gelen disk tazelemelerini yok saymak için: effect'in
  // bağımlılığı olmadan okunması gerekiyor.
  const editingRef = useRef(false);
  editingRef.current = editDraft !== null;

  // Dosya değişince düzenleme kipinden çıkılıyor — başka bir dosyayı açıp
  // öncekinin taslağını taşımak sessiz bir veri kaybı olurdu.
  // Yakınlaştırma da sıfırlanıyor: yeni dosya kendi varsayılanıyla açılsın.
  useEffect(() => {
    setEditDraft(null);
    setSaveError(null);
    setZoom(1);
    // Yeni dosyaya geçilince dirty sıfırlanıyor.
    onDirtyChange?.(false);
    // onDirtyChange kasıtlı olarak bağımlılık listesinde yok: prop referansı
    // değişmesi bu efekti tetiklememeli (path ile path'e bağlı).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path]);

  useEffect(() => {
    if (editingRef.current) return;
    let cancelled = false;
    setState({ kind: "loading" });
    const ext = extOf(name);

    const load = async () => {
      if (ext === ".docx") {
        const result = await window.api.readDocxFile(path);
        if (cancelled) return;
        setState(
          result.ok
            ? { kind: "docx", html: sanitizeDocxHtml(result.html ?? "") }
            : { kind: "error", message: result.error ?? t("fileViewer.docxReadError") }
        );
        return;
      }
      if (IMAGE_EXTENSIONS.has(ext)) {
        const result = await window.api.readImageDataUrl(path);
        if (cancelled) return;
        setState(
          result.ok
            ? { kind: "image", dataUrl: result.dataUrl ?? "" }
            : { kind: "error", message: result.error ?? t("fileViewer.imageReadError") }
        );
        return;
      }
      if (UNSUPPORTED_EXTENSIONS.has(ext)) {
        setState({ kind: "unsupported" });
        return;
      }
      // Bilinmeyen/özel uzantılı dosyalar (.conn_adt, .gitignore gibi nokta ile
      // başlayanlar dahil) da metin olarak denenir — gerçekten ikiliyse
      // readTextFile kendisi "binary içerik" hatasıyla döner, biz de
      // "unsupported" görünümüne düşeriz.
      const result = await window.api.readTextFile(path);
      if (cancelled) return;
      if (result.ok) {
        setState({ kind: "text", content: result.content ?? "", truncated: Boolean(result.truncated), notUtf8: result.notUtf8 });
      } else {
        setState({ kind: "unsupported" });
      }
    };

    load();
    return () => {
      cancelled = true;
    };
  }, [path, name, reloadToken]);

  const handleSave = async () => {
    if (editDraft === null) return;
    setSaving(true);
    setSaveError(null);
    const result = await window.api.writeTextFile(path, editDraft);
    setSaving(false);
    if (!result.ok) {
      setSaveError(result.error ?? t("fileViewer.saveError"));
      return;
    }
    // Ekranda görünen metin artık diskteki metin — yeniden okumaya gerek yok
    // ve okumak, izleyicinin tetiklediği tazelemeyle yarışırdı.
    setState({ kind: "text", content: editDraft, truncated: false });
    setEditDraft(null);
    onDirtyChange?.(false);
  };

  if (state.kind === "loading") {
    return <div className="flex h-full items-center justify-center text-sm text-slate-500">{t("common.loading")}</div>;
  }

  if (state.kind === "error" || state.kind === "unsupported") {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 text-center text-slate-500">
        <FileWarning size={32} className="opacity-50" />
        <p className="max-w-sm text-sm">{state.kind === "error" ? state.message : t("fileViewer.unsupported")}</p>
        <div className="flex gap-2">
          <button
            onClick={() => window.api.openExternal(path)}
            className={btn("neutral", "md")}
          >
            <ExternalLink size={13} /> {t("fileViewer.openExternal")}
          </button>
          <button
            onClick={() => window.api.openInExplorer(path)}
            className={btn("neutral", "md")}
          >
            <FolderOpen size={13} /> {t("fileViewer.showInFolder")}
          </button>
        </div>
      </div>
    );
  }

  if (state.kind === "image") {
    return (
      <div className="flex h-full flex-col overflow-hidden">
        {/* Yakınlaştırma araç çubuğu */}
        <div className="flex shrink-0 items-center gap-1 border-b border-line-subtle px-3 py-1.5">
          <button
            title={t("fileViewer.zoomOut")}
            aria-label={t("fileViewer.zoomOut")}
            onClick={() => setZoom((z) => Math.max(0.25, parseFloat((z - 0.25).toFixed(2))))}
            className={btn("ghost", "sm")}
            disabled={zoom <= 0.25}
          >
            <ZoomOut size={13} />
          </button>
          <span className="min-w-[3.5rem] text-center font-mono text-xs text-slate-400">
            {Math.round(zoom * 100)}%
          </span>
          <button
            title={t("fileViewer.zoomIn")}
            aria-label={t("fileViewer.zoomIn")}
            onClick={() => setZoom((z) => parseFloat((z + 0.25).toFixed(2)))}
            className={btn("ghost", "sm")}
          >
            <ZoomIn size={13} />
          </button>
        </div>
        {/* Resim alanı */}
        <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto p-6">
          <img
            src={state.dataUrl}
            alt={name}
            className="rounded-sm"
            style={{ transform: `scale(${zoom})`, transformOrigin: "center", transition: "transform 0.15s ease" }}
          />
        </div>
      </div>
    );
  }

  if (state.kind === "docx") {
    return (
      // DOCX önizlemesi bilinçli olarak bir "kâğıt sayfası" taklit ediyor, bu
      // yüzden renkleri TEMADAN BAĞIMSIZ ve literal. Daha önce `bg-white` +
      // `text-slate-900` yazıyordu; `bg-white` uygulamanın `white` token'ına
      // (`--ink-strong-rgb`) bağlı olduğu için AÇIK temada zemin koyuya
      // (41 39 36) dönüyor, `text-slate-900` ise tanımsız olduğu için
      // Tailwind'in kendi koyu #0f172a'sını alıyordu — yani açık temada
      // koyu üstüne koyu, okunamayan bir sayfa.
      <div className="h-full overflow-y-auto bg-[#ffffff] px-10 py-8">
        <div className="mx-auto max-w-3xl text-[#1a1a1a] [&_h1]:mb-3 [&_h1]:text-2xl [&_h1]:font-bold [&_h2]:mb-2 [&_h2]:text-xl [&_h2]:font-semibold [&_p]:mb-3 [&_table]:border-collapse [&_td]:border [&_td]:border-[#d4d4d4] [&_td]:p-1.5 [&_th]:border [&_th]:border-[#d4d4d4] [&_th]:p-1.5">
          {/* state.html sanitizeDocxHtml'den geçmiş hâli (yükleme sırasında). */}
          <div
            onClick={handleDocxLinkClick}
            onAuxClick={handleDocxLinkClick}
            dangerouslySetInnerHTML={{ __html: state.html }}
          />
        </div>
      </div>
    );
  }

  // Kırpılmış dosya düzenlenemez: ekranda dosyanın yalnızca ilk 2MB'ı var,
  // onu kaydetmek geri kalanını silmek olurdu (bkz. fsExplorer MAX_TEXT_BYTES).
  // UTF-8 olmayan dosya da düzenlenemez: içerik zaten bozuk.
  const canEdit = editable && !state.truncated && !state.notUtf8;
  const isEditing = editDraft !== null;

  // Format belirleme — uzantıya göre.
  const isMarkdown = MARKDOWN_EXTENSIONS.has(extOf(name));
  const isCsv = extOf(name) === ".csv";
  const isTsv = extOf(name) === ".tsv";
  const isJson = extOf(name) === ".json";
  const codeLang = EXT_TO_LANG[extOf(name)] ?? "";

  // JSON: geçerli JSON ise güzel biçimlendi; değilse düz metin.
  let jsonPretty: string | null = null;
  if (isJson && !isEditing) {
    try { jsonPretty = JSON.stringify(JSON.parse(state.content), null, 2); }
    catch { jsonPretty = null; }
  }

  // CSV/TSV tablo verisi.
  const csvRows = (isCsv || isTsv) && !isEditing ? parseCsv(state.content, isTsv ? "\t" : ",") : null;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* UTF-8 olmayan dosya uyarısı — düzenleme kapalı, içerik bozuk olabilir */}
      {state.notUtf8 && (
        <div
          role="alert"
          className="flex shrink-0 items-center gap-2 px-4 py-2 text-xs"
          style={{
            backgroundColor: "var(--status-warning-bg)",
            color: "var(--status-warning-text)",
            borderBottom: "1px solid var(--status-warning-border)"
          }}
        >
          <AlertTriangle size={13} className="shrink-0" />
          <span>{t("fileViewer.notUtf8")}</span>
        </div>
      )}
      {state.truncated && (
        <div
          className="shrink-0 px-4 py-2 text-xs"
          style={{
            backgroundColor: "var(--status-warning-bg)",
            color: "var(--status-warning-text)",
            borderBottom: "1px solid var(--status-warning-border)"
          }}
        >
          {t("fileViewer.truncated")}
        </div>
      )}
      {canEdit && (
        <div className="flex shrink-0 items-center gap-2 border-b border-line-subtle px-3 py-1.5">
          {isEditing ? (
            <>
              <button
                onClick={handleSave}
                disabled={saving}
                className={btn("primary", "sm")}
              >
                <Save size={12} /> {saving ? t("common.loading") : t("fileViewer.save")}
              </button>
              <button
                onClick={() => {
                  setEditDraft(null);
                  setSaveError(null);
                  onDirtyChange?.(false);
                }}
                className={btn("ghost", "sm")}
              >
                {t("common.cancel")}
              </button>
              {saveError && <span className="truncate text-[11px] text-[var(--status-danger-text)]">{saveError}</span>}
            </>
          ) : (
            <button
              onClick={() => setEditDraft(state.kind === "text" ? state.content : "")}
              className={btn("ghost", "sm")}
            >
              <Pencil size={12} /> {t("fileViewer.edit")}
            </button>
          )}
        </div>
      )}
      {isEditing ? (
        <textarea
          value={editDraft}
          onChange={(e) => {
            setEditDraft(e.target.value);
            // İlk değişiklikte dirty=true bildir (başlangıç değerinden farklılaştı).
            if (state.kind === "text" && e.target.value !== state.content) {
              onDirtyChange?.(true);
            }
          }}
          spellCheck={false}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
              e.preventDefault();
              handleSave();
            }
          }}
          className="min-h-0 flex-1 resize-none bg-app p-4 font-mono text-xs text-slate-200 outline-none"
        />
      ) : isMarkdown ? (
        // Markdown: renderMarkdownLite ile biçimlendirilmiş HTML
        <div className="min-h-0 flex-1 overflow-y-auto p-4 text-sm text-slate-200">
          {renderMarkdownLite(state.content)}
        </div>
      ) : csvRows ? (
        // CSV/TSV: tablo görünümü
        <div className="min-h-0 flex-1 overflow-auto p-4">
          <div className="overflow-x-auto rounded-lg border border-line">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="bg-card/60">
                  {(csvRows[0] ?? []).map((h, i) => (
                    <th key={i} className="border-b border-line px-2.5 py-1.5 text-left font-semibold text-slate-300">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {csvRows.slice(1).map((row, ri) => (
                  <tr key={ri} className="border-b border-line/60 last:border-b-0">
                    {(csvRows[0] ?? []).map((_, ci) => (
                      <td key={ci} className="px-2.5 py-1.5 align-top text-slate-400">
                        {row[ci] ?? ""}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : isJson && jsonPretty !== null ? (
        // JSON: pretty-print
        <pre className="min-h-0 flex-1 overflow-auto whitespace-pre p-4 font-mono text-xs text-slate-200">
          {jsonPretty}
        </pre>
      ) : codeLang ? (
        // Kod dosyası: satır numaraları + sözdizimi renklendirmesi
        <div className="min-h-0 flex-1 overflow-auto p-4">
          <table className="w-full border-collapse font-mono text-xs" aria-label="source">
            <tbody>
              {state.content.split("\n").map((line, i) => (
                <tr key={i}>
                  <td
                    className="w-10 select-none pr-4 text-right text-slate-600"
                    aria-hidden
                  >
                    {i + 1}
                  </td>
                  <td className="text-slate-200">
                    <span>{highlightCode(line, codeLang)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        // Düz metin
        <pre className="min-h-0 flex-1 overflow-auto whitespace-pre-wrap break-words p-4 font-mono text-xs text-slate-200">
          {state.content}
        </pre>
      )}
    </div>
  );
}
