// Uygulamanın hangi ekranda olduğu. Değerler `ActivityBar`'dan aynen
// taşındı (2026-09-29): config'e ya da başka bir yere yazılmıyorlar ama
// `axetFlows` / `axetFlowsLive` o ekranlar geri açılırsa diye duruyor.
export type Activity =
  | "dashboard"
  | "axetCode"
  | "sapLauncher"
  | "axetFlows"
  | "axetFlowsLive"
  | "sapGuiScripting"
  | "terminal"
  | "readiness"
  | "apps";

// Kenar çubuğunda listesi olan ekranlar; mod seçicinin sekmeleri bu sırada.
//
// Script (`sapGuiScripting`) kullanıcı kararıyla gizli (2026-10-01): kodu,
// tipi ve listesi duruyor, yalnız seçiciye ve Ctrl+N kısayoluna girmiyor.
// Geri açmak için diziye Logon'dan sonra eklemek yetiyor.
//
// Pano (`dashboard`) bir mod DEĞİL (kullanıcı isteği 2026-12-29): Hazırlık gibi
// sol panelin altındaki düğmeyle açılır; açıkken listede son mod kalır.
export type SidebarMode = "axetCode" | "sapLauncher" | "sapGuiScripting" | "terminal" | "apps";

// Sohbet Ctrl+1; Logon Ctrl+2; Ajanlar Ctrl+3; Uygulamalar Ctrl+4.
export const SIDEBAR_MODES: SidebarMode[] = ["axetCode", "sapLauncher", "terminal", "apps"];

// Tip koruması gizli modu da tanıyor; yoksa `SidebarMode` tipiyle çelişirdi.
const ALL_SIDEBAR_MODES: SidebarMode[] = ["axetCode", "sapLauncher", "sapGuiScripting", "terminal", "apps"];

export function isSidebarMode(activity: Activity): activity is SidebarMode {
  return (ALL_SIDEBAR_MODES as Activity[]).includes(activity);
}

// Kenar çubuğunun ortasında hangi modun listesi duruyor. Hazırlık gibi
// listesi olmayan bir ekrandayken son modunki kalıyor (spec §6.2): liste
// boşalıp geri dolmuyor, kullanıcı nereden geldiğini görüyor.
export function listModeOf(activity: Activity, last: SidebarMode): SidebarMode {
  return isSidebarMode(activity) ? activity : last;
}
