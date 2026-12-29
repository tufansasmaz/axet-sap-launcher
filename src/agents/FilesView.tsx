// Ajanlar > Dosyalar (kararlilik-2 R7).
//
// Kullanıcı: "Ajanlarda dosya görüntüleme yok. Dosya görüntüleme kısmında dosya
// dizinini açacak bir buton yok." Ekibin proje klasörü: ağaç + belge sekmeleri.
// Gezgin Sohbet'in Dosyalar paneli ile aynı bileşen (FileExplorer); FileViewer
// artık bu görünümün içinde değil — DocFilesContext üzerinden ana içerik
// alanında DocTabsViewer katmanına taşındı (kullanıcı isteği, 2026-12-29).
//
// Kök renderer'dan gelmiyor: ana süreç alan kaydından okuyor ve okuma iznini o
// köke veriyor (`agents:filesRoot`). "Gezgin'de aç" da aynı kayıttan
// (`changes:openRoot`).
import { useEffect, useState } from "react";
import { FolderOpen } from "lucide-react";
import type { FsEntry } from "../../app-electron/shared/types";
import FileExplorer from "../components/FileExplorer";
import { useDocFiles } from "../lib/docFilesContext";
import { useT } from "../i18n";
import type { TerminalWorkspace } from "../stores/terminalTypes";
import { TOOL_BUTTON } from "../ui/buttons";

export default function FilesView({ workspace, visible = true }: { workspace: TerminalWorkspace; visible?: boolean }) {
  const t = useT();
  const [root, setRoot] = useState<string | null | undefined>(undefined);
  const { openFile } = useDocFiles();

  useEffect(() => {
    let cancelled = false;
    setRoot(undefined);
    window.api
      .agentsFilesRoot(workspace.id)
      .then((dir) => {
        if (!cancelled) setRoot(dir);
      })
      .catch(() => {
        if (!cancelled) setRoot(null);
      });
    return () => {
      cancelled = true;
    };
    // Kök klasör değişince (RepoChip "Değiştir") yeniden sorulsun.
  }, [workspace.id, workspace.root]);

  const handleSelectFile = (entry: FsEntry) => {
    openFile(entry.path, entry.name);
  };

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-app pl-14">
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-line-subtle px-4 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <FolderOpen size={14} className="shrink-0 text-[var(--folder-icon)]" />
          <span className="text-xs font-semibold text-slate-200">{t("agentFiles.title")}</span>
          {root && (
            <span className="truncate font-mono text-2xs text-slate-500" title={root}>
              {root}
            </span>
          )}
        </div>
        {root && (
          <button type="button" onClick={() => void window.api.changesOpenRoot(workspace.id)} className={TOOL_BUTTON}>
            {t("agentFiles.openInExplorer")}
          </button>
        )}
      </div>

      {root === null && (
        <div className="flex flex-1 items-center justify-center p-6 text-xs text-slate-500">{t("agentFiles.noRoot")}</div>
      )}

      {root && (
        <div className="min-h-0 flex-1 overflow-hidden">
          <FileExplorer
            rootDir={root}
            rootLabel={workspace.name}
            selectedPath={null}
            onSelectFile={handleSelectFile}
            autoRefresh={visible}
          />
        </div>
      )}
    </div>
  );
}
