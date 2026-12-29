// Ortak sayfa başlığı bileşeni — başlık + açıklama + eylemler.
//
// Tasarım ilkesi: "daha fazla UI değil, daha güçlü hiyerarşi."
// Simge kutusu yok; h1 net tipografi; ince alt çizgi; sağda eylem yuvası;
// dar ekranda eylemler alta kırılır.

interface PageHeaderProps {
  /** Sayfa başlığı (h1). */
  title: string;
  /** İsteğe bağlı tek satır açıklama. */
  description?: string;
  /** Sağ taraf: arama, birincil/ikincil eylemler. */
  actions?: React.ReactNode;
}

/** Tüm tam ekran görünümlerde kullanılan ortak sayfa başlığı. */
export function PageHeader({ title, description, actions }: PageHeaderProps) {
  return (
    <header className="flex min-h-[52px] shrink-0 flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-line bg-sidebar px-5 py-3">
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-base font-bold leading-tight tracking-tight text-slate-100">
          {title}
        </h1>
        {description && (
          <p className="mt-0.5 line-clamp-1 text-xs leading-relaxed text-slate-400">
            {description}
          </p>
        )}
      </div>
      {actions && (
        <div className="shrink-0 flex items-center gap-2">{actions}</div>
      )}
    </header>
  );
}
