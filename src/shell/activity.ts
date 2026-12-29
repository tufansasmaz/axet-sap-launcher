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
// Pano (`dashboard`) ilk sıraya girdi: Ctrl+1 kısayolu; uygulama ilk açılışta
// buradan başlar (2026-12-29).
export type SidebarMode = "dashboard" | "axetCode" | "sapLauncher" | "sapGuiScripting" | "terminal" | "apps";

// Pano Ctrl+1; Sohbet Ctrl+2; Logon Ctrl+3; Ajanlar Ctrl+4; Uygulamalar Ctrl+5.
export const SIDEBAR_MODES: SidebarMode[] = ["dashboard", "axetCode", "sapLauncher", "terminal", "apps"];

// Tip koruması gizli modu da tanıyor; yoksa `SidebarMode` tipiyle çelişirdi.
const ALL_SIDEBAR_MODES: SidebarMode[] = ["dashboard", "axetCode", "sapLauncher", "sapGuiScripting", "terminal", "apps"];

export function isSidebarMode(activity: Activity): activity is SidebarMode {
  return (ALL_SIDEBAR_MODES as Activity[]).includes(activity);
}

// Kenar çubuğunun ortasında hangi modun listesi duruyor. Hazırlık gibi
// listesi olmayan bir ekrandayken son modunki kalıyor (spec §6.2): liste
// boşalıp geri dolmuyor, kullanıcı nereden geldiğini görüyor.
export function listModeOf(activity: Activity, last: SidebarMode): SidebarMode {
  return isSidebarMode(activity) ? activity : last;
}
