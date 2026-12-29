/**
 * SystemPanel → ChatComposer taslak köprüsü.
 *
 * MonitorPanel veya ExplorerPanel'deki "Sohbette incele / açıkla" düğmesi
 * bu fonksiyonu çağırır; AxetCodeHome'daki dinleyici taslağı günceller.
 * Token/şifre asla taşınmaz; yalnız nesne adı veya başlık metni gider.
 */
export const SYSTEM_DRAFT_EVENT = "axet:system-draft";

export interface SystemDraftDetail {
  text: string;
}

/**
 * Sohbet taslağını ayarlamak için özel olay fırlatır.
 * Metin 500 karakterle kırpılır — büyük stacktrace'ler compose'a sığmaz.
 */
export function dispatchSystemDraft(text: string): void {
  const trimmed = text.slice(0, 500);
  window.dispatchEvent(
    new CustomEvent<SystemDraftDetail>(SYSTEM_DRAFT_EVENT, {
      detail: { text: trimmed },
    })
  );
}
