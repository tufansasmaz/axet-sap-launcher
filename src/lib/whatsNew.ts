// Yenilikler veri dosyası.
// Her kayıt: sürüm numarası + tr/en madde listeleri.
// tr/en madde sayıları eşit olmalı (test bunu zorluyor).

export interface WhatsNewEntry {
  version: string;
  items: {
    tr: string[];
    en: string[];
  };
}

export const WHATS_NEW_DATA: readonly WhatsNewEntry[] = [
  {
    version: "1.12.0",
    items: {
      tr: [
        "Terminaller dengeli ızgarada açılıyor; hazır yerleşimler (eşit ızgara, yan yana, alt alta, odak) bölme sayacının yanındaki düğmede.",
        "Dosyaya tıklayınca tam boy sekmede açılır ve düzenlenebilir (Ctrl+S kaydet, Ctrl+W kapat).",
        "Uygulamalar: her işte ne işe yarar / ne zaman kullanılır / ne gerekir / ne üretir bilgisi; formla yan yana sade yerleşim; sade başlık.",
        "Lider ajan basit işler için daha hafif model seçebilir; ajana yazılıp gönderilmeyen mesaj artık gönderiliyor.",
        "Bildirim zili sol panelde daralt düğmesinin altında; Ajan ekle penceresinde rol seçimi netleşti."
      ],
      en: [
        "Terminals open in a balanced grid; preset layouts (equal grid, side by side, stacked, focus) in the button next to the pane count.",
        "Clicking a file opens it full size in a tab, editable (Ctrl+S save, Ctrl+W close).",
        "Apps: each job shows what it is for, when to use it, what it needs and what it produces; cleaner layout beside the form; simpler header.",
        "The lead agent can pick a lighter model for simple tasks; messages typed to an agent but left unsent are now sent.",
        "Notification bell moved under the sidebar collapse button; role selection in Add agent is clearer."
      ]
    }
  },
  {
    version: "1.11.0",
    items: {
      tr: [
        "Uygulamalar'a 9 yeni iş: kod kalite karnesi, ATC düzeltme önerileri, değişiklik talebi boyutlandırma, teslim dokümanı, kullanıcı dokümanı, Excel karşılaştırma, customizing kontrol listesi, haftalık durum raporu, S/4 dönüşüm kapsamı.",
        "Logon'da sistem ayrıntısı sekmeli: Genel, Transportlar, Karşılaştır, Monitör, Gezgin.",
        "Monitör: son dump'lar ve iptal olan job'lar (salt okunur; dump değerleri gösterilmez).",
        "Gezgin: paket ağacı, nesne arama, kaynak, nerede kullanılıyor ve sürüm geçmişi; \"Sohbette açıkla\" ile sohbete taşı.",
        "Dosyalar'da içerikte arama (Word dahil); Uygulama Bağlantıları tek satırlık sade görünümde."
      ],
      en: [
        "9 new jobs in Apps: code quality scorecard, ATC fix proposals, change request sizing, handover document, end-user guide, Excel comparison, customizing checklist, weekly status report, S/4 conversion scope.",
        "System details in Logon are now tabbed: General, Transports, Compare, Monitor, Explorer.",
        "Monitor: recent dumps and cancelled jobs (read-only; dump values are not shown).",
        "Explorer: package tree, object search, source, where-used and version history; send to chat with \"Explain in chat\".",
        "Content search in Files (including Word); App Connections shown as simple one-line rows."
      ]
    }
  },
  {
    version: "1.10.0",
    items: {
      tr: [
        "Uygulamalar ekranı: FS/TS, BBP, toplantı notu, mockup, Clean Core, dump analizi, RAP ve daha fazlası hazır iş olarak; şablon kaydet/paylaş, Ctrl+K ile aç. RAP önce taslak üretir, SAP'ye yalnız onayınla DEV'e yazar.",
        "Pano: sistemler, dikkat isteyenler, son sohbet ve çıktılar, jeton özeti, transportlarım — sol panelin altındaki düğmeden; başlıkta bildirim zili.",
        "Proje kartı (paket/transport/sistemler), Transportlarım ve iki sistem arasında kaynak karşılaştırma (salt okunur), sohbeti Word/PDF olarak kaydetme.",
        "Sohbet: soru kartında yalnız soru, hatalarda kısa neden, / komutları, daha hızlı yazma; axet.code 1.6 uyumu; çalışma klasörü yoksa oluşturuluyor.",
        "Ajanlar: rol açılışta iletiliyor, 4 adımlı ekleme sihirbazı, canlı Ofis, durum hataları düzeldi. Logon'da Dil (varsayılan EN) ve otomatik client; notlar varsayılan gizli.",
        "Kaldırılanlar: Raporlar, Ajan yönetimi, Görevler, Değişiklikler, gömülü Tarayıcı, Ekip belleği, SAP Logon'da Aç, AUTH+. Kit 62 skill; kurulum küçüldü."
      ],
      en: [
        "Apps screen: FS/TS, BBP, meeting notes, mockups, Clean Core, dump analysis, RAP and more as ready-made jobs; save/share templates, open with Ctrl+K. RAP drafts first and writes to DEV only after your approval.",
        "Dashboard: systems, items needing attention, recent chats and outputs, token summary, my transports — from the button at the bottom of the left panel; notification bell in the title bar.",
        "Project card (package/transport/systems), My transports and source comparison between two systems (read-only), save a chat as Word/PDF.",
        "Chat: question cards show only the question, short reasons on errors, / commands, faster typing; axet.code 1.6 support; missing working folder is created.",
        "Agents: role sent on start, 4-step add wizard, livelier Office, status fixes. Logon has Language (default EN) and automatic client; notes hidden by default.",
        "Removed: Reports, Agent management, Tasks, Changes, embedded Browser, Team memory, Open in SAP Logon, AUTH+. Kit has 62 skills; smaller installer."
      ]
    }
  },
  {
    version: "1.9.5",
    items: {
      tr: [
        "NTT becerileri güncel kite eşitlendi: yeni Fiori taslak ve geliştirme turu becerileri, daha fazla SAP aracı.",
        "BAdI implementasyonu ve bakım ekranı üreteçleri eklendi: yalnız DEV'de, yalnız teknik danışman, her işlemde onay ve transport.",
        "QA/PRD'de dump değişken değerleri kişisel veri onayı olmadan verilmiyor.",
        "Bildirimlerde ve Görev Yöneticisi'nde uygulama adı artık \"NTT Studio\".",
        "Uzun süre kullanılmayan sistemin sunucusu uyutuluyor (ayarlanabilir); Genel bellek ajan açılışına özetleniyor.",
        "Sohbet ajan seçicisi yalnız ana ajan olabilenleri gösteriyor."
      ],
      en: [
        "NTT skills synced with the latest kit: new Fiori mockup and developer walkthrough skills, more SAP tools.",
        "BAdI implementation and maintenance view generators added: DEV only, technical consultant only, approval and transport for every action.",
        "On QA/PRD, dump variable values are not returned without personal-data consent.",
        "Notifications and Task Manager now show \"NTT Studio\" as the app name.",
        "Servers of systems idle for a long time are put to sleep (configurable); General memory is summarised when agents start.",
        "The chat agent picker only lists agents that can run as the main agent."
      ]
    }
  },
  {
    version: "1.9.4",
    items: {
      tr: [
        "Aynı anda birden fazla SAP sistemine bağlı kalabilirsin (en çok 4); her sohbet ve ajan kendi sistemiyle çalışır.",
        "ADT sunucusunun açılmaması, \"This app can't run on your PC\" penceresi ve sistemler arası geçiş sorunları düzeltildi; ajan SAP'ye erişemiyorsa nedeni yazıyor.",
        "Sohbette takılma kartı (Durdur / Yeniden dene), \"Şimdi gönder\", istek sınırında (429) otomatik yeniden deneme.",
        "Sohbette ajan seçici: hangi axet ajanıyla çalıştığın görünüyor ve değiştirilebiliyor.",
        "Ajanlar'da dosya görüntüleyici ve \"Gezgin'de aç\"; not alanında şifreye benzeyen satırlar gizleniyor.",
        "axet-code 1.5.1 uyumu; en düşük sürüm 1.4.1."
      ],
      en: [
        "Stay connected to several SAP systems at once (up to 4); each chat and agent works with its own system.",
        "Fixed the ADT server not starting, the \"This app can't run on your PC\" popup and switching between systems; if the agent can't reach SAP, the reason is shown.",
        "Chat: stuck-turn card (Stop / Retry), \"Send now\", automatic retry on rate limits (429).",
        "Agent picker in chat: see and change which axet agent you are working with.",
        "File viewer and \"Open in Explorer\" in Agents; password-like lines in notes are hidden.",
        "axet-code 1.5.1 support; minimum version 1.4.1."
      ]
    }
  },
  {
    version: "1.9.3",
    items: {
      tr: [
        "Kabukta başlattığın axet-code/Claude ajan olarak tanınıyor; rol ve bellek verilebiliyor. Logon'dan açılan ajan sistem adıyla geliyor.",
        "Ajan yönetiminde ajanı başka ekibe taşıma ve rolünü değiştirme.",
        "Bellek: \"Kimlik ve kurallar\" sekmesi, tüm ekiplerin gördüğü \"Genel\" bellek, Raporlar'da \"Belleğe ekle\".",
        "Lider görevleri uygulama kapanınca kaybolmuyor.",
        "Akış geçmişi gün bazlı (7/14/30 gün); Pano ve Raporlar tüm aralığı görüyor.",
        "Ofiste gündüz/gece seçimi kalıcı; terminal açılışındaki hata giderildi."
      ],
      en: [
        "axet-code/Claude started in a shell is recognised as an agent and can get a role and memory. Agents opened from logon are named after the system.",
        "Move an agent to another team and change its role from Agent management.",
        "Memory: \"Identity & rules\" tab, shared \"General\" memory for all teams, \"Add to memory\" in Reports.",
        "Lead tasks survive an app restart.",
        "Flow history is day-based (7/14/30 days); Dashboard and Reports see the whole range.",
        "Day/night choice in the office is remembered; fixed an error when terminals open."
      ]
    }
  },
  {
    version: "1.9.2",
    items: {
      tr: [
        "Ajan artık yalnız gerçek bir görev gelince \"çalışıyor\" oluyor; açılışta yanlışlıkla çalışıyor görünmüyor, bitince daha hızlı \"bitti\" oluyor.",
        "Akış'ta ajanın cevabı görünüyor: kesin kaynak yoksa terminal ekranından okunuyor (≈).",
        "Uzun Claude oturumları da kesin kaynakla izleniyor.",
        "Terminalde sol kenardaki yazı kayması düzeldi; yüzen görünüm düğmesi terminalin üstüne binmiyor."
      ],
      en: [
        "An agent now shows \"working\" only when a real task arrives; it no longer looks busy right after opening and shows \"done\" sooner.",
        "Flow shows the agent's answer: read from the terminal screen when there is no exact source (≈).",
        "Long Claude sessions are tracked from the exact source too.",
        "Fixed text shifting at the left edge of the terminal; the floating view button no longer covers the terminal."
      ]
    }
  },
  {
    version: "1.9.1",
    items: {
      tr: [
        "Lider işi ekibe gerçekten dağıtıyor; Claude da lider olabiliyor. Claude ajanlarının durumu ve cevabı Akış'ta görünüyor.",
        "SAP yazma onayından sonra sohbet ve ajan kendiliğinden devam ediyor; \"devam et\" yazmaya gerek yok.",
        "Akış'a dosya ekleme; konuşmalardan belleğe otomatik not (geri alınabilir).",
        "Terminal ekranındayken ajan yanlışlıkla \"çalışıyor\" görünmüyor; Akış'tan yazma terminal açıkken de çalışıyor.",
        "Ofis yenilendi (soru ve konuşma balonları, bilgi kartı, gündüz/gece); Ajan yönetimi, Görevler, Raporlar ve Pano düzeni yenilendi.",
        "NTT beceri ve eklentileri güncellendi; yerel Claude kurulumu tanınıyor."
      ],
      en: [
        "The lead really hands work to the team; Claude can be a lead too. Claude agents' status and answers show in Flow.",
        "After an SAP write approval, chat and agents continue on their own; no need to type \"continue\".",
        "Attach files in Flow; automatic memory notes from conversations (undoable).",
        "Agents no longer look \"working\" just because the Terminal view is open; sending from Flow works while the terminal is open.",
        "Refreshed office (question and speech bubbles, info card, day/night); refreshed Agent management, Tasks, Reports and Dashboard layouts.",
        "NTT skills and plugins updated; a local Claude install is recognised."
      ]
    }
  },
  {
    version: "1.9.0",
    items: {
      tr: [
        "Ajanlar ekranı yenilendi: piksel ofis, Pano (grafikler), Raporlar, Ajan yönetimi, Görevler, Değişiklikler ve Tarayıcı kenardaki düğme grubunda.",
        "Lider ajan kendi ekibini kurar: işi böler, gerekirse ajan açar, görev verir, sonuçları toplar; hataları ve takılan işleri takip eder.",
        "Bellek artık ikinci beyin: not haritası, arama, bağlantılar ve konuyu araştırıp belleğe yazan \"Öğren\" görevleri.",
        "Akış: ajanların canlı aşaması, son cevabı, soruya kendi cevabını yazma; ajanlar birbirine soru sorabiliyor (ntt-team).",
        "Hata olunca neden yazıyor; geçici hatalarda (istek sınırı, servis) kendiliğinden yeniden deniyor, aynı anda çalışan ajan sınırlanıyor.",
        "axet-code açılış seçimi otomatik; Araçlar'dan Claude Code / Gemini / Codex tek tıkla kurulur; yerel adresler gömülü tarayıcıda açılır."
      ],
      en: [
        "Redesigned Agents screen: pixel office, Dashboard (charts), Reports, Agent management, Tasks, Changes and Browser in the side button group.",
        "A lead agent builds its own team: splits the work, opens agents when needed, assigns tasks, gathers results; tracks errors and stuck work.",
        "Memory is now a second brain: note map, search, links and \"Learn\" tasks that research a topic and write it into memory.",
        "Flow: live agent phase, last answer, write your own answer to a question; agents can ask each other (ntt-team).",
        "Errors show their cause; temporary errors (rate limit, service) are retried automatically and concurrent agents are limited.",
        "axet-code startup choice is automatic; install Claude Code / Gemini / Codex from Tools in one click; local addresses open in the embedded browser."
      ]
    }
  },
  {
    version: "1.8.3",
    items: {
      tr: [
        "Sohbet artık görünmez terminal kullanmıyor: daha sağlam ve ilk cevap daha hızlı (yazmaya başlayınca hazırlanıyor).",
        "Ajan araç çalıştırdıktan sonra hata olursa mesaj kendiliğinden tekrar gönderilmiyor; \"Devam et\" ile karar sizde.",
        "Pencere arka plandayken tur bitince ya da ajan soru sorunca Windows bildirimi (Ayarlar'dan kapatılabilir).",
        "Klavye kısayolları penceresi: Ctrl+/ ya da F1.",
        "Ayarlar → Veri ve gizlilik: sohbet geçmişi, günlük ve kayıtların yeri ve boyutu; temizleme.",
        "Terminal: bölmeleri sağa/alta bölme, sürükleyip yerleştirme, bölmeye ad ve renk, bölme başına yazı boyutu."
      ],
      en: [
        "Chat no longer uses a hidden terminal: more stable and first response is faster (warms up as you start typing).",
        "When the agent encounters an error after running a tool, the message is no longer retried automatically — use \"Continue\" to decide.",
        "Windows notification when a turn ends or the agent asks a question while the window is in the background (can be turned off in Settings).",
        "Keyboard shortcuts window: Ctrl+/ or F1.",
        "Settings → Data & privacy: location and size of chat history, logs, and recordings; clear options.",
        "Terminal: split panes right/down, drag and drop, name and color per pane, font size per pane."
      ]
    }
  }
];

export interface ShouldShowArgs {
  seenVersion: string;
  appVersion: string;
}

/**
 * Yenilikler penceresinin gösterilip gösterilmeyeceğini hesaplar.
 *
 * - seenVersion === appVersion → zaten gösterilmiş → GÖSTERILMEZ.
 *   (defaultConfig artık app.getVersion() yazar; ilk kurulumda bu eşit olur.)
 * - seenVersion farklıysa (boş, "0", eski sürüm) ve veri dosyasında bu
 *   sürüm için kayıt varsa → GÖSTERILIR.
 *   (Eski sürümden yükseltme = "" veya eksik alan = "0"; her ikisi de gösterilmeli.)
 */
export function shouldShowWhatsNew({ seenVersion, appVersion }: ShouldShowArgs): boolean {
  if (seenVersion === appVersion) return false;
  return WHATS_NEW_DATA.some((e) => e.version === appVersion);
}

/**
 * Mevcut appVersion için veri kaydını döner.
 * Yoksa null.
 */
export function getWhatsNewEntry(appVersion: string): WhatsNewEntry | null {
  return WHATS_NEW_DATA.find((e) => e.version === appVersion) ?? null;
}

/**
 * WhatsNewModal kapanış işleyicisini oluşturur.
 * close(): modal durumunu kapatır.
 * saveConfig(): seenVersion'ı kaydeder — KAPANIŞTA, açılışta değil.
 *
 * Saf fonksiyon → izole test edilebilir.
 */
export function buildWhatsNewCloseHandler(params: {
  appVersion: string;
  close: () => void;
  saveConfig: (cfg: { whatsNewSeenVersion: string }) => void;
}): () => void {
  return () => {
    params.close();
    if (params.appVersion) {
      params.saveConfig({ whatsNewSeenVersion: params.appVersion });
    }
  };
}
