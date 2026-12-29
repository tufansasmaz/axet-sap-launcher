import { useEffect } from "react";
import { ExternalLink, FolderOpen, PanelRightClose } from "lucide-react";
import type { FsEntry } from "../../app-electron/shared/types";
import FileExplorer from "./FileExplorer";
import { useDocFiles } from "../lib/docFilesContext";
import { useT } from "../i18n";

interface Props {
  /** Sohbetin çalışma klasörü — ağacın kökü. */
  rootDir: string;
  rootLabel: string;
  onClose: () => void;
  /**
   * Panel EKRANDA mı. Gizli panellerde izleyici açılmıyor: her sohbetin kendi
   * paneli var ve hepsi mount hâlde duruyor (bkz. AxetCodeHome'daki mount
   * kalıcılığı notu), yani bu bayrak olmadan onlarca `fs.watch` aynı anda
   * çalışırdı.
   */
  active: boolean;
}

// axet.code sohbetinin sağındaki dosya paneli.
//
// Kullanıcı geri bildirimi (2026-09-04, üçüncü bir kişiden aktarıldı):
// *"dosya sistemleri de çok faydalı oluyor / kendi gidip txt vs yazıyor
// direkt göreyim müdahale edeyim"*. Bu cümlenin üç ayrı gereği var ve üçü de
// burada karşılanıyor:
//   1. GÖRMEK       → ağaç, sohbetin KENDİ çalışma klasörünü gösteriyor.
//   2. DİREKT       → `autoRefresh`: ajan dosyayı yazdığı anda ağaç tazeleniyor,
//                     YENİLE'ye basmak gerekmiyor.
//   3. MÜDAHALE     → dosya tıklanınca DocTabsViewer katmanında tam alanda açılıyor
//                     (bkz. App.tsx DocTabsViewer + lib/docFilesContext.tsx).
//
// Gezgin Sohbet ve Ajanlar > Dosyalar ile aynı bileşen (FileExplorer);
// FileViewer artık bu panelin içinde değil — DocFilesContext üzerinden
// ana içerik alanına taşındı (kullanıcı isteği, 2026-12-29).
export default function ChatFilesPanel({ rootDir, rootLabel, onClose, active }: Props) {
  const t = useT();
  const { openFile } = useDocFiles();

  // Kök değişince (başka bir sohbete/sisteme geçiş) zaten yeni sekme
  // beklenmiyor; açık sekmeler global — kullanıcı kendisi kapatır.
  // (Eskiden `setOpenFile(null)` ile yerel görüntüleyici temizleniyordu;
  //  artık burada temizlenecek yerel durum yok.)
  useEffect(() => {}, [rootDir]);

  const handleSelectFile = (entry: FsEntry) => {
    openFile(entry.path, entry.name);
  };

  return (
    // Soldaki kenar çubuğu gibi ana ekranın üstünde duran kart (kullanıcı
    // isteği, 2026-10-01); çevresindeki boşluk ChatSessionPane'deki sarmalayıcıda.
    <div className="flex h-full w-full flex-col overflow-hidden rounded-2xl border border-line-subtle bg-sidebar">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-line-subtle px-3 py-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <FolderOpen size={13} className="shrink-0 text-[var(--folder-icon)]" />
          <span className="truncate text-[11px] font-semibold uppercase tracking-wide text-slate-400">
            {t("chatFiles.title")}
          </span>
        </div>
        <div className="flex shrink-0 items-center gap-0.5">
        {/* Klasörü işletim sisteminin dosya gezgininde aç (kararlilik-2 R7).
            fs:openExternal yolu isPathAllowed'dan geçiyor. */}
        <button
          type="button"
          onClick={() => void window.api.openExternal(rootDir)}
          title={t("chatFiles.openInExplorer")}
          aria-label={t("chatFiles.openInExplorer")}
          className="cursor-pointer rounded p-1 text-slate-500 transition hover:bg-hover hover:text-slate-200"
        >
          <ExternalLink size={13} />
        </button>
        <button
          onClick={onClose}
          title={t("chatFiles.hide")}
          className="cursor-pointer rounded p-1 text-slate-500 transition hover:bg-hover hover:text-slate-200"
        >
          <PanelRightClose size={13} />
        </button>
        </div>
      </div>

      {/* Dosya açma artık DocTabsViewer katmanında tam alan; ağaç her zaman
          tam yükseklikte. Önceki tasarımda dosya açıkken ağaç üst %45'e
          çekiliyordu — bu kısıtlama kalktı. */}
      <div className="min-h-0 flex-1 overflow-hidden">
        <FileExplorer
          rootDir={rootDir}
          rootLabel={rootLabel}
          selectedPath={null}
          onSelectFile={handleSelectFile}
          autoRefresh={active}
          browsable
        />
      </div>
    </div>
  );
}
