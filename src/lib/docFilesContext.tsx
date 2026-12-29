// Belge sekmeleri bağlamı (DocFilesContext).
//
// Sohbet, Ajanlar ve Logon modlarında dosya açma/kapatma/kaydetme
// durumunu tek noktadan yönetir. FileViewer'ı doğrudan içeren her bileşen
// (`ChatFilesPanel`, `FilesView`) sekme açma/kapatma için bu bağlamı kullanır;
// App.tsx bağlamı sağlar ve ana içerik alanında FileViewer'ı gösterir.
//
// Kaydedilmemiş değişiklik (dirty) durumu: FileViewer `onDirtyChange` ile
// bildirir; sekme kapatılmak istendiğinde dirty ise onay istenir.

import {
  createContext,
  useCallback,
  useContext,
  useRef,
  useState,
  type ReactNode
} from "react";

export interface DocFileTab {
  path: string;
  name: string;
  /** Kaydedilmemiş değişiklik var mı. */
  dirty: boolean;
}

export interface DocFilesCtx {
  files: DocFileTab[];
  activePath: string | null;
  /** Dosyayı aç (zaten açıksa aktif et). */
  openFile: (path: string, name: string) => void;
  /** Dosyayı kapat. Kaydedilmemiş değişiklik varsa `onConfirmNeeded` çağrılır. */
  requestClose: (path: string) => void;
  /** Aktif dosyayı değiştir. */
  setActivePath: (path: string) => void;
  /** FileViewer'dan gelen dirty bilgisini güncelle. */
  setDirty: (path: string, dirty: boolean) => void;
  /**
   * Kaydedilmemiş değişiklik varken kapatma onayı bekleniyor:
   * { path, name } ikilisi — Provider bu bilgiyle ConfirmDialog açar.
   */
  pendingClose: { path: string; name: string } | null;
  /** Onay alındı: gerçekten kapat. */
  confirmClose: () => void;
  /** Onay iptal edildi: kapatma. */
  cancelClose: () => void;
}

const STUB: DocFilesCtx = {
  files: [],
  activePath: null,
  openFile: () => {},
  requestClose: () => {},
  setActivePath: () => {},
  setDirty: () => {},
  pendingClose: null,
  confirmClose: () => {},
  cancelClose: () => {}
};

export const DocFilesContext = createContext<DocFilesCtx>(STUB);

/** DocFilesContext tüketimi. */
export function useDocFiles(): DocFilesCtx {
  return useContext(DocFilesContext);
}

/** Bağlamı sağlayan sarmalayıcı (App.tsx'te kullanılır). */
export function DocFilesProvider({ children }: { children: ReactNode }) {
  const [files, setFiles] = useState<DocFileTab[]>([]);
  const [activePath, setActivePathState] = useState<string | null>(null);
  const [pendingClose, setPendingClose] = useState<{ path: string; name: string } | null>(null);
  // Mevcut dosya listesini dinleyicilerden okumak için ref.
  const filesRef = useRef<DocFileTab[]>(files);
  filesRef.current = files;

  const openFile = useCallback((path: string, name: string) => {
    setFiles((prev) => {
      if (prev.some((f) => f.path === path)) return prev;
      return [...prev, { path, name, dirty: false }];
    });
    setActivePathState(path);
  }, []);

  const setActivePath = useCallback((path: string) => {
    setActivePathState(path);
  }, []);

  const setDirty = useCallback((path: string, dirty: boolean) => {
    setFiles((prev) =>
      prev.map((f) => (f.path === path ? { ...f, dirty } : f))
    );
  }, []);

  // Gerçek kapatma işlevi (onay alındıktan sonra da kullanılıyor).
  const doClose = useCallback((path: string) => {
    setFiles((prev) => {
      const next = prev.filter((f) => f.path !== path);
      setActivePathState((cur) => {
        if (cur !== path) return cur;
        if (next.length === 0) return null;
        // Kapatılan sekmenin solundaki sekmeye geç.
        const idx = prev.findIndex((f) => f.path === path);
        return next[Math.max(0, idx - 1)].path;
      });
      return next;
    });
    setPendingClose(null);
  }, []);

  const requestClose = useCallback((path: string) => {
    const tab = filesRef.current.find((f) => f.path === path);
    if (!tab) return;
    if (tab.dirty) {
      setPendingClose({ path, name: tab.name });
    } else {
      doClose(path);
    }
  }, [doClose]);

  const confirmClose = useCallback(() => {
    if (pendingClose) doClose(pendingClose.path);
  }, [pendingClose, doClose]);

  const cancelClose = useCallback(() => {
    setPendingClose(null);
  }, []);

  return (
    <DocFilesContext.Provider
      value={{
        files,
        activePath,
        openFile,
        requestClose,
        setActivePath,
        setDirty,
        pendingClose,
        confirmClose,
        cancelClose
      }}
    >
      {children}
    </DocFilesContext.Provider>
  );
}
