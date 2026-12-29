// FileTabs: dosya sekme cubugu - her sekme erisilebilir <button> elementi.
// D8: div+onClick yerine semantik button (klavye gezinme, ekran okuyucu).
//
// `dirty` işareti: kaydedilmemiş değişiklik olan sekme başlığının yanında
// küçük bir doldurulmuş daire gösteriliyor (● u+25CF).

import { FileText, X } from "lucide-react";
import { useT } from "../i18n";

export interface FileTab {
  path: string;
  name: string;
  /** Kaydedilmemiş değişiklik var mı. Varsa sekme başlığında nokta belirir. */
  dirty?: boolean;
}

interface Props {
  files: FileTab[];
  activeFilePath: string | null;
  onSelect: (path: string) => void;
  onClose: (path: string) => void;
  /** Sekme cubugunda ilk sıraya eklenen özel sekme (ör. "Sistem Detayı"). */
  systemTabLabel?: string;
  onBackToSystem?: () => void;
}

export default function FileTabs({
  files,
  activeFilePath,
  onSelect,
  onClose,
  systemTabLabel,
  onBackToSystem,
}: Props) {
  const t = useT();

  return (
    <div className="flex h-9 w-full min-w-0 shrink-0 items-center gap-1 overflow-x-auto border-b border-line bg-sidebar px-2">
      {systemTabLabel && onBackToSystem && (
        <button
          aria-pressed={activeFilePath === null}
          onClick={onBackToSystem}
          className={`shrink-0 whitespace-nowrap rounded-t-sm px-3 py-1.5 text-xs ${
            activeFilePath === null ? "bg-control text-white" : "text-slate-400 hover:bg-hover/60"
          }`}
        >
          {systemTabLabel}
        </button>
      )}
      {files.map((f) => {
        const isActive = activeFilePath === f.path;
        return (
          <button
            key={f.path}
            aria-pressed={isActive}
            onClick={() => onSelect(f.path)}
            className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-t-sm px-3 py-1.5 text-xs ${
              isActive ? "bg-control text-white" : "text-slate-400 hover:bg-hover/60"
            }`}
          >
            <FileText size={12} aria-hidden="true" />
            {f.name}
            {/* Kaydedilmemiş değişiklik göstergesi */}
            {f.dirty && (
              <span
                aria-label={t("docTabs.unsavedDot")}
                className="text-[9px] leading-none text-accent-400"
              >
                {t("docTabs.unsavedDot")}
              </span>
            )}
            <span
              role="button"
              tabIndex={0}
              onClick={(e) => {
                e.stopPropagation();
                onClose(f.path);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  e.stopPropagation();
                  onClose(f.path);
                }
              }}
              title={t("docTabs.closeTabTitle")}
              aria-label={t("docTabs.closeTabTitle")}
              className="cursor-pointer rounded p-0.5 hover:bg-active"
            >
              <X size={11} />
            </span>
          </button>
        );
      })}
    </div>
  );
}
