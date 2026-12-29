import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type {
  ActiveSapContext,
  AppConfig,
  AxetChatActivity,
  AxetChatMessage,
  AxetChatSendResult,
  AxetModelEntry,
  AxetUpdateInfo,
  ChatAttachment,
  ChatProject,
  ChatSessionsState,
  ProjectCard,
} from "../../app-electron/shared/types";
import ChatSessionPane from "./ChatSessionPane";
import ChatFilesPanel from "./ChatFilesPanel";
import ConfirmDialog from "./ConfirmDialog";
import ChatInstructionsDialog from "./ChatInstructionsDialog";
import ChatProjectDialog from "./ChatProjectDialog";
import ProjectCardDialog from "./ProjectCardDialog";
import { buildProjectCardContextBlock } from "../lib/projectCardPrompt";
import type { ChatMessage } from "./ChatBubble";
import { baseName, promptWithAttachments, toAttachments } from "../lib/attachments";
import { getRoleChips, appendChipText } from "../lib/promptSuggestions";
import { orderSessions } from "../lib/chatSessionGroups";
import { contextTierFor } from "../lib/contextTier";
import { ipcErrorMessage } from "../lib/ipcErrorMessage";
import { mergeToolStep } from "../lib/toolSteps";
import { enqueuePrompt, mergeQueuedIntoDraft, type QueuedPrompt } from "../lib/chatQueue";
import { settleAnswer } from "../lib/settleAnswer";
import { saveDelay } from "../lib/saveDelay";
import { draftBindingAfterSapChange } from "../lib/sapDraftBinding";
import { planRateRetry, rateLimitedTurn } from "../lib/chatRateRetry";
import { stallAction } from "../lib/chatStall";
import { normalizeRetryMax } from "../../app-electron/shared/agentErrors";
import type { ChatRateRetryState } from "./ChatRateRetryStrip";
import { useT } from "../i18n";
import { useChatStore } from "../stores/chatStore";
import { useChatOpen } from "../lib/useChatOpen";
import { deriveTitle, type ChatSession, type RecentEntry } from "../stores/chatTypes";
import type { AxetAgentEntry } from "../../app-electron/shared/agentTypes";

// axet-code güncelleme duyurusu için yoklama aralığı. Duyuru bulunana kadar
// çalışıp sonra duruyor; bulunmadığı sürece yaptığı tek şey bir config okuması.
// Yirmi saniye, ilk oturumun açılıp pankartı bize göstermesine yetiyor ve
// kullanıcıyı ekranı yenilemeye zorlamıyor.
const AXET_UPDATE_POLL_MS = 20_000;

// Isıtma (axetPrewarm.ts): taslak durulunca ve sohbet açılınca.
const PREWARM_DEBOUNCE_MS = 500;
const CHAT_OPEN_PREWARM_MS = 1_500;

// SAP'a bağlanınca App.tsx'in "bu sisteme bağlı bir sohbet aç" isteği.
// `nonce` şart: aynı sisteme arka arkaya bağlanmak AYNI projectDir/label
// nesnesini üretir ve effect bir daha tetiklenmezdi.
export interface SapChatRequest {
  projectDir: string;
  label: string;
  // Sohbetin ilk balonu olarak basılacak bağlantı özeti (App.tsx üretiyor).
  // Ajandan gelmiyor: bağlantı sonucunu launcher zaten biliyor, sordurmak
  // gereksiz bir tur olurdu.
  notice: string;
  nonce: number;
}

/**
 * Kullanıcı Dosya Gezgini'nden yeni bir klasör seçti ve ajan artık ORADA
 * çalışsın istiyor (kullanıcı isteği, 2026-09-23: *"ordan yol seçince axet in
 * çalışma yolu da orası olsun"*).
 *
 * `SapChatRequest`ten ayrı bir tip, çünkü olay başka: orada yeni bir bağlantı
 * var ve sohbet açılıyor; burada bağlantı aynı, yalnızca ajanın baktığı klasör
 * değişiyor. `nonce` aynı sebeple: aynı klasörü iki kez seçmek aynı nesneyi
 * üretir ve efekt bir daha tetiklenmezdi.
 */
export interface WorkDirRequest {
  dir: string;
  /** Kullanıcıya gösterilecek özet (klasör + kurulan yetenek sayısı). */
  notice: string;
  nonce: number;
}

interface Props {
  /**
   * Bu bileşen App.tsx'te ARTIK KOŞULLU RENDER EDİLMİYOR — sekme değişince
   * CSS ile gizleniyor ki akan cevaplar ve açık sohbet seçimi hayatta kalsın.
   * Bunun bedeli: gizliyken de canlı olması. Global klavye kısayolları bu
   * bayrakla susturuluyor; yoksa SAP Launcher'dayken basılan Ctrl+N,
   * görünmeyen bir panelde sessizce yeni sohbet açardı.
   */
  active: boolean;
  config: AppConfig | null;
  pushToast: (kind: "success" | "error", text: string) => void;
  recentEntries: RecentEntry[];
  /**
   * SAP bağlantısı başarılı olduğunda App.tsx buraya bir istek bırakıyor;
   * bu bileşen boş bir sohbete geçip onu o projeye bağlıyor. Bağlantı artık
   * terminal AÇMIYOR (kullanıcı isteği, 2026-09-04) — bağlanınca sohbete
   * düşülüyor.
   */
  sapChatRequest: SapChatRequest | null;
  /**
   * Dosya Gezgini'nde seçilen klasör aktif sohbetin çalışma klasörü olsun.
   * Yetenek kurulumu App.tsx tarafında BİTMİŞ oluyor (bkz. `adoptWorkDir`) —
   * buraya yalnızca sonucu uygulamak kalıyor.
   */
  workDirRequest: WorkDirRequest | null;
  /**
   * O an bağlı olunan SAP sistemi (bkz. app-electron/main/activeContext.ts).
   * `sapChatRequest`'ten FARKLI: o, "şimdi bağlandık, yeni sohbet aç" diyen
   * TEK SEFERLİK bir olay; bu ise sürekli bir durum. Bağlandıktan sonra elle
   * açılan yeni sohbetler de bu sayede aynı sisteme bağlanıyor — bağlantı
   * kurulduktan sonra "Yeni sohbet"e basmak, kullanıcıyı sessizce bağlamsız
   * bir sohbete düşürüyordu.
   */
  activeSap: ActiveSapContext | null;
  /** Çoklu sistem: bütün bağlı sistemler (sekme rozeti sohbetin klasörünün sistemi). */
  activeSystems?: ActiveSapContext[];
  /**
   * Klavye kısayolları penceresini açar (İş C — 2026-10-17).
   * F1 ve Ctrl+/ bu callback'i çağırıyor; pencere App.tsx'te render ediliyor.
   */
  onOpenShortcuts?: () => void;
  /** Bildirim tiklandiktan chat ekranina gec: App.tsx setActivity("axetCode") cagirir. */
  onSwitchToChat?: () => void;
}

// `axet-code run` her çağrıda TÜM geçmişi transkript olarak yeniden
// gönderiyor (bkz. axetChat.ts) — CLI'nin kendisi oturum hafızası
// tutmadığı için bu şart, ama sohbet uzadıkça hem gönderilen prompt boyutu
// hem (dolaylı olarak) yanıt süresi/maliyeti artar. Çok uzun sohbetlerde
// sadece SON N mesajı gönderiyoruz — en eski mesajlar bağlamdan düşüyor
// ama bu, "her mesajda tüm geçmişi sınırsız büyütme" yerine kabul edilebilir
// bir taviz (ChatGPT'nin kendi context-window kesme davranışıyla aynı ruh).
const MAX_HISTORY_MESSAGES = 24;

// Geçmiş tekrarının KARAKTER tavanı. Mesaj sayısı tek başına tavan değil:
// ölçüm (2026-09-07) `MAX_HISTORY_MESSAGES` dolu bir sohbette tekrarın
// 13.314 karakter (~3.800 jeton) olduğunu gösterdi ve önünde hiçbir sınır
// yoktu. Derin ABAP işinde tek bir ajan cevabı 5.000 karakter olabiliyor,
// yani 24 mesaj 100 KB'a çıkabilir.
//
// Tavanın ÖZET olmamasının sebebi ölçüm: özet çıkarmak fazladan bir model
// çağrısı demek (kısa turlar 5-25 sn) ve kazanılacak şey ~2.800 jeton —
// jeton zaten darboğaz değildi. Dahası kayan bir özet ajana YANLIŞ BİLGİ
// verirdi; kesip atmak yalnızca bağlam eksiltir.
const MAX_HISTORY_CHARS = 12_000;

// Henüz kaydedilmemiş "yeni sohbet" için sahte kimlik. Yeni sohbet AÇILDIĞINDA
// listeye bir kayıt eklenmiyor; ilk mesaj gönderilene kadar sadece boş bir
// composer var (ChatGPT/Claude/Gemini'nin üçünün de davranışı). Aksi hâlde
// "Yeni sohbet"e üst üste basan kullanıcı, listeyi hiç kullanılmamış boş
// kayıtlarla dolduruyordu.
const NEW_SESSION_ID = "__new__";

/**
 * Proje talimatını gönderilecek mesajın başına ekler.
 *
 * EKRANDA GÖRÜNEN mesaja dokunulmuyor — kullanıcı ne yazdıysa onu görüyor,
 * talimat yalnızca ajana giden metinde var.
 *
 * HER TURDA ekleniyor, sadece ilk mesajda değil. Tek sefer denendiğinde üç
 * ayrı yoldan kayboluyordu: (1) geçmiş son `MAX_HISTORY_MESSAGES` mesajla
 * sınırlı, uzun sohbette ilk mesaj pencereden düşüyor; (2) axet-code oturum
 * bağı düşünce (dallanma, bozuk oturum, klasör değişimi) yeni oturum ekrandaki
 * mesajlardan tohumlanıyor — talimat orada hiç yok; (3) var olan bir sohbet
 * sonradan bir projeye taşınabiliyor, o sohbetin "ilk mesajı" çoktan gitmiş
 * oluyor. Bedeli her turda talimat kadar jeton; `chatStore.ts` bunu 8000
 * karakterle sınırlıyor ve tipik bir talimat birkaç yüz karakter.
 */
function withProjectInstructions(
  text: string,
  project: ChatProject | null,
): string {
  const instructions = project?.instructions.trim();
  if (!project || !instructions) return text;
  return `[Proje talimatı — "${project.name}" projesindeki tüm sohbetlerde geçerli]\n${instructions}\n[Proje talimatı sonu]\n\n${text}`;
}

/** Proje kartı bağlamını istem başına ekler; kart yoksa değiştirmez. */
function withProjectCardContext(
  text: string,
  project: ChatProject | null,
): string {
  if (!project) return text;
  const block = buildProjectCardContextBlock(project.card, project.name);
  if (!block) return text;
  return `${block}\n\n${text}`;
}

// SAP'a bağlanınca sohbetin başına basılan karşılama balonunun kimliği.
// Ekranda asistan mesajı gibi görünüyor ama ajanın ÜRETTİĞİ bir tur değil —
// launcher'ın bağlantı sonucundan üretilen bir özet (bkz. App.tsx
// `handleCredentialsSubmit`). Bu yüzden ajana giden geçmişten süzülüyor:
// uydurma bir asistan turu göndermek, hem ajanın kendi oturum hafızasıyla
// çelişir hem de aynı bilgi zaten proje klasöründeki `sap-context.md`de var.
// Kimliğin sabit olması yeterli: mesaj kimlikleri yalnızca bir sohbetin kendi
// listesi içinde benzersiz olmak zorunda ve her sohbette bundan bir tane var.
// Kimlik ÖNEK: aynı sohbete birden fazla karşılama girebiliyor artık. Bir
// sisteme tekrar bağlanmak eski sohbeti açtığı için (bkz. sapChatRequest
// efekti) o sohbete YENİ bir karşılama ekleniyor — sabit tek bir kimlik
// kullanılsaydı React aynı `key`den iki tane görürdü.
const CONNECT_NOTICE_PREFIX = "connect-notice";
const CONNECT_NOTICE_ID = CONNECT_NOTICE_PREFIX;
// Çalışma klasörünün değiştiği bilgisi de AYNI kategoride: launcher'ın
// ürettiği bir özet, ajanın turu değil. Kimliği bilerek `CONNECT_NOTICE_PREFIX`
// ile başlıyor ki `isNotConnectNotice` onu da geçmişten elesin — uydurma bir
// asistan turunu ajana göndermek, kendi oturum hafızasıyla çelişirdi.
const WORKDIR_NOTICE_PREFIX = `${CONNECT_NOTICE_PREFIX}-workdir`;
const isNotConnectNotice = (m: ChatMessage) =>
  !m.id.startsWith(CONNECT_NOTICE_PREFIX);

/**
 * Ajana gönderilecek geçmişi kurar: bağlantı bildirimlerini eler, son
 * `MAX_HISTORY_MESSAGES` mesajı alır ve `MAX_HISTORY_CHARS` tavanını uygular.
 *
 * Üç çağrı yerinde de AYNI kural geçerli olsun diye burada: gönderme, yeniden
 * üretme ve "kaldığın yerden devam et" aynı geçmişi görmezse ajan aynı sohbetin
 * iki farklı hâlini görmüş olur.
 *
 * Tavan YENİDEN ESKİYE doğru uygulanıyor — en yeni mesajlar bağlamın en
 * değerli kısmı. En yeni mesaj tavanı tek başına aşsa bile TAM kalıyor:
 * mesajı ortadan kesmek yarım bir kod bloğu ya da yarım bir ABAP dökümü
 * göndermek demek olurdu ve bu, bağlam eksikliğinden daha kötü — yanlış bilgi.
 */
function buildHistoryForCall(messages: ChatMessage[]): AxetChatMessage[] {
  const recent = messages
    .filter(isNotConnectNotice)
    .slice(-MAX_HISTORY_MESSAGES)
    .map((m) => ({
      role: m.role,
      content: promptWithAttachments(m.content, m.attachments ?? []),
    }));

  const kept: AxetChatMessage[] = [];
  let chars = 0;
  for (let i = recent.length - 1; i >= 0; i -= 1) {
    const len = recent[i].content.length;
    // İlk (en yeni) mesaj koşulsuz giriyor; sonrakiler tavana bakıyor.
    if (kept.length > 0 && chars + len > MAX_HISTORY_CHARS) break;
    kept.unshift(recent[i]);
    chars += len;
  }

  // Düşen mesaj varsa ajan bunu BİLMELİ: sessizce kırpılmış bir geçmiş,
  // "daha önce sana söylemiştim" dendiğinde ajanın yanlış yere bakmasına
  // yol açıyor. Rolü `user`: bu, ajanın kendi cümlesi değil, ortamın notu.
  if (kept.length < recent.length) {
    kept.unshift({
      role: "user",
      content: `[Bu sohbetin daha eski ${recent.length - kept.length} mesajı uzunluk nedeniyle kısaltıldı.]`,
    });
  }
  return kept;
}

// Gelen bir etkinlik olayını oturuma işler.
//
// `tool` YENİ bir satır açıyor, `toolResult` ise açılmış satırı TAMAMLIYOR —
// yeni satır açmıyor. Çağrıyı ve sonucunu iki bağımsız satır olarak
// göstermek, terminaldeki `● çağrı` / `⎿ sonuç` düzenini bozar ve gösterge
// her araçta iki kat uzardı.
/** Akış tikinin periyodu (ms) — ~30 kare/sn. Bkz. `drainStreams`. */
const STREAM_TICK_MS = 33;
/** Kuyruğun kaç tikte erimesi hedefleniyor. 6 x 33 ms ≈ 200 ms. */
const STREAM_DRAIN_TICKS = 6;

function applyActivity(
  session: ChatSession,
  activity: AxetChatActivity,
): ChatSession {
  if (activity.phase === "toolResult") {
    const index = session.activitySteps.findIndex(
      (step) => step.callId === activity.callId,
    );
    // Çağrısını görmediğimiz bir sonuç sessizce atılıyor: bağlanacağı satır yok.
    if (index < 0) return session;
    const steps = session.activitySteps.slice();
    // Alanlar TEK TEK aktarılıyor, `...activity` ile değil: gelen olayın
    // `phase`'i "toolResult" ve `target`/`diff`'i boş — yayılsaydı çağrı
    // satırının aracı ve farkı üzerine boş değer yazardı.
    // `output` BURADA UNUTULMUŞTU (2026-09-05): tam araç çıktısı main
    // tarafından geliyordu ama bu birleştirmede düşüyor, ekranda hiçbir
    // satır açılabilir olmuyordu.
    steps[index] = {
      ...steps[index],
      result: activity.result,
      extraLines: activity.extraLines,
      output: activity.output,
      failed: activity.failed,
    };
    return { ...session, activitySteps: steps };
  }
  if (activity.phase === "askUser") {
    return { ...session, activity: "askUser", pendingAsk: activity };
  }
  // Sessizlik uyarısı. `activitySteps`e DOKUNMUYOR: uyarı bir adım değil, bir
  // durum — araç dökümüne satır eklerse tur bitince orada kalıcı bir "bekledi"
  // izi bırakırdı, oysa cevap geldiğinde geriye dönük anlatacak bir şey yok.
  if (activity.phase === "stalled") {
    return {
      ...session,
      activity: "stalled",
      pendingAsk: null,
      stalledMinutes: activity.minutes ?? 0,
    };
  }
  // Soru kutusu KAPANIYOR: askUser dışındaki her olay, turun devam ettiğini
  // (cevap işlendi) ya da bittiğini gösteriyor. Kalsaydı, artık bir kutu
  // yokken tuş gönderen ölü bir düğme olurdu.
  if (activity.phase === "tool") {
    // Aynı çağrının ikinci olayı yeni satır AÇMIYOR: ya girdisi tamamlanınca
    // gelen hedef/fark güncellemesi ya da yeniden bağlanan pencereye düşen
    // bir kopya. İkisi de mevcut satıra işleniyor (bkz. lib/toolSteps.ts).
    const merged = mergeToolStep(session.activitySteps, activity);
    if (merged) {
      return merged === session.activitySteps
        ? session
        : { ...session, activitySteps: merged };
    }
    return {
      ...session,
      activity: "tool",
      pendingAsk: null,
      stalledMinutes: 0,
      activitySteps: [...session.activitySteps, activity],
    };
  }
  // `stalledMinutes: 0` — `stalled` DIŞINDAKİ her olay bir belirtidir, yani
  // sessizlik bitmiştir. Main tarafı bunu ayrıca `thinking` yollayarak da
  // bildiriyor; burada sıfırlamak, o olayın kaybolduğu bir yolda uyarının
  // ekranda asılı kalmasına karşı ikinci kapı.
  return { ...session, activity: activity.phase, pendingAsk: null, stalledMinutes: 0 };
}

// --- Açılış ekranındaki öneri kartları ---
//
// SABİT ÜÇ TANE DEĞİL (kullanıcı isteği, 2026-09-04: *"burdaki önerilen
// sorular sürekli değişen mantıklı şeyler olsun"*). Eskiden ekranda her
// zaman aynı üç kart vardı ("mimariyi özetle / src'deki dosyaları listele /
// package.json'ı açıkla"); ikinci açılıştan sonra kimse okumuyordu.
//
// "Mantıklı" kısmı `scope` ile: karşılığı olmayan bir öneri GÖSTERİLMİYOR.
// Bağlı SAP sistemi yokken "SAP sistemlerimi özetle" demek ya boş bir cevap
// ya uydurma üretir. Öneri kartının işi, kullanıcıya yapabileceği bir şeyi
// hatırlatmak — yapamayacağı bir şeyi vaat etmek değil.
type SuggestionScope = "general" | "sap" | "connector";

const SUGGESTION_POOL: readonly { key: string; scope: SuggestionScope }[] = [
  { key: "sgArchitecture", scope: "general" },
  { key: "sgKeyFiles", scope: "general" },
  { key: "sgDependencies", scope: "general" },
  { key: "sgRecentChanges", scope: "general" },
  { key: "sgTests", scope: "general" },
  { key: "sgDebug", scope: "general" },
  { key: "sgCommitMessage", scope: "general" },
  { key: "sgTodos", scope: "general" },
  { key: "sgReadme", scope: "general" },
  { key: "sgExplainFile", scope: "general" },
  { key: "sgSetup", scope: "general" },
  { key: "sgSapSystems", scope: "sap" },
  { key: "sgAbapReport", scope: "sap" },
  { key: "sgSapDump", scope: "sap" },
  { key: "sgSapGuiAutomate", scope: "sap" },
  { key: "sgMailSummary", scope: "connector" },
  { key: "sgSharepointFind", scope: "connector" },
];

const SUGGESTION_COUNT = 3;

// Kısayol verileri src/lib/shortcuts.ts'e taşındı (İş C — 2026-10-17).
// Kısayol listesi artık App.tsx → ShortcutsModal üzerinden gösteriliyor.

// Tohumlanmış karıştırma (mulberry32). Düz `Math.random()` kullanılmıyor,
// çünkü seçim bir `useMemo` içinde yapılıyor: React aynı bağımlılıklarla
// gövdeyi tekrar çalıştırabildiği (StrictMode çift render, yeniden render)
// için kartlar kullanıcı hiçbir şey yapmadan gözünün önünde değişirdi.
// Tohum yalnızca "yeni sohbet"te değişiyor — yani kartlar tam olarak
// istendiği anda ve yalnızca o anda yenileniyor.
function seededShuffle<T>(items: readonly T[], seed: number): T[] {
  let state = seed >>> 0;
  const random = () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const out = items.slice();
  for (let i = out.length - 1; i > 0; i -= 1) {
    const j = Math.floor(random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

function freshSuggestionSeed(): number {
  return (Date.now() ^ Math.floor(Math.random() * 0xffffffff)) >>> 0;
}

// NOT — kenar çubuğunda bir ara TARİH BAŞLIKLARI vardı ("Bugün / Dün / Bu
// hafta / Daha eski", `groupLabelKey` + yapışkan başlıklar). Gemini düzenine
// geçerken kaldırıldı: referans arayüzde liste tek ve düz bir "Son" listesi;
// 240px'lik bir sütunda her birkaç satırda bir gelen başlık, listeyi asıl
// içerikten çok ayraçla dolduruyordu. Sıralama zaten `updatedAt`'e göre, yani
// "en yeni üstte" bilgisi başlık olmadan da duruyor. (Liste 2026-09-29'dan
// beri `ChatSidebar.tsx`'te.)

// axet.code'un ana ekranı — TEK bir sohbet yüzeyi. Sohbet listesi bu
// dosyada değil: kabuğun kenar çubuğunda (`ChatSidebar`, src/shell/Sidebar.tsx).
//
// BURADA ESKİDEN BİR "DASHBOARD" VARDI (istatistik kartları: aktif sohbet
// sayısı / SAP sistemi sayısı / sürüm, iki büyük buton, son sohbet kartları,
// son bağlantı listesi) ve uygulama açıldığında ilk gördüğün oydu. Kullanıcı
// kararıyla TAMAMEN kaldırıldı: "ben direkt ChatGPT/Claude/Gemini gibi bir şey
// istiyorum". Bir sohbet uygulaması açıldığında yazmaya hazır olmalı; o
// sayıların hiçbiri kullanıcının o an vermek istediği kararı beslemiyordu ve
// sohbete başlamak fazladan bir tıklama gerektiriyordu. Sürüm bilgisi zaten
// Ayarlar'da, sistem sayısı SAP Launcher sekmesinde.
//
// Sonuç: ekranda HER ZAMAN aynı arayüz var (ChatSessionPane) — sohbet
// seçiliyse mesajlarıyla, seçili değilse boş "yeni sohbet" hâliyle. İki ayrı
// açılış düzeni bakımı imkânsız bir çift-gerçeklik üretiyordu.
//
// Kullanıcı kararıyla artık gerçek `axet-code` TUI'sinin
// terminal görünümü BURADA hiç görünmüyor (bkz. PROJE-BILGI.md). Motor
// hâlâ gerçek `axet-code` — her mesaj `window.api.sendChatMessage` ile main
// process'te kendi kısa ömürlü `axet-code run` sürecinde çalıştırılıyor (bkz.
// axetChat.ts, axetHeadless.ts). Oturum hafızası axet-code'da: sohbet bir
// oturuma bağlı ve sonraki mesaj `--resume` ediyor; bağ düşerse yeni oturum
// önceki mesajlarla tohumlanıyor. SAP Launcher'ın kendi terminal panelinden TAMAMEN AYRI
// (kullanıcı kararı — bkz. PROJE-BILGI.md "kullanıcı kararları" bölümü).
//
// Görsel dil GEMİNİ referansına göre başladı (kullanıcı kararı, 2026-09-02 —
// bkz. PROJE-BILGI.md Faz 4): kenarlık yerine dolgu, hap köşeler. KENAR
// ÇUBUĞUNDA bu artık geçerli DEĞİL — aynı gün gelen ikinci geri bildirimle
// (*"soldaki paneli daha profesyonel şekilde düzenleyelim, borderler daha
// keskin olsun"*) kenar çubuğu (bugün `ChatSidebar`) gerçek kenarlıklara ve
// `rounded-md` köşelere geçti.
// Sohbet yüzeyi (ChatSessionPane) hâlâ büyük ölçüde yumuşak dilde.
//
// Model seçici bu dosyadan değil ChatSessionPane'in COMPOSER'INDAN yönetiliyor
// (seçim mantığı burada: `handleSelectModel`).
export default function AxetCodeHome({
  active,
  config,
  pushToast,
  recentEntries,
  sapChatRequest,
  workDirRequest,
  activeSap,
  activeSystems,
  onOpenShortcuts,
  onSwitchToChat,
}: Props) {
  const t = useT();
  const {
    sessions,
    setSessions,
    activeId,
    setActiveId,
    projects,
    setProjects,
    sessionsLoaded,
    setSessionsLoaded,
    deleteProject,
    resetSearch,
    registerChatCommands,
    exportMessage
  } = useChatStore();
  // Bir sonraki YENİ sohbetin kimliği, doğmadan önce. İlk mesajla doğan
  // sohbet bu kimliği devralıyor (bkz. handleSendNew); axet-code oturumu ise
  // ancak o ilk mesajın `run`'ında açılıyor — önceden ısıtılan süreç yok.
  const newChatIdRef = useRef<string>(crypto.randomUUID());
  // Henüz bir sohbete bağlanmamış taslak (bkz. NEW_SESSION_ID).
  const [newDraft, setNewDraft] = useState("");
  // Henüz bir sohbete bağlanmamış taslağın ekleri — `newDraft`'ın eşleniği.
  const [newAttachments, setNewAttachments] = useState<ChatAttachment[]>([]);
  // Taslağın SAP bağlamı. Kayıt ilk mesajda doğduğu için (bkz. handleSendNew)
  // bağlantı da o ana kadar burada bekliyor: bağlanıp hiçbir şey sormayan
  // kullanıcı, listede boş bir sohbet bulmuyor.
  const [newBinding, setNewBinding] = useState<{
    cwd: string;
    label: string;
  } | null>(null);
  // Taslağın bağlantı karşılaması (bkz. SapChatRequest.notice). `newBinding`
  // gibi taslakta bekliyor ve ilk mesajla birlikte sohbete taşınıyor —
  // yalnızca boş ekranda gösterilseydi kullanıcı yazar yazmaz kaybolur,
  // "hangi sisteme bağlıydım" bilgisi sohbette hiç kalmazdı.
  const [newNotice, setNewNotice] = useState<string | null>(null);
  // Taslağın PROJESİ — `newBinding`'in eşleniği. Bir projenin başlığındaki
  // "+" ile açılan yeni sohbet, ilk mesaj gönderilene kadar burada bekliyor;
  // kayıt doğduğunda (handleSendNew) sohbete taşınıyor.
  const [newProjectId, setNewProjectId] = useState<string | null>(null);
  // Taslak sohbetin listede nereye düşeceği. `handleNewSession`'a bir bağlantı
  // GEÇİLDİYSE (sisteme bağlandık ya da bir sistem grubunun "+"ına basıldı)
  // false, elle "Yeni sohbet" ise true. Başlangıçta true: uygulama açılışındaki
  // boş composer elle açılmış bir sohbet sayılıyor.
  const [newKeepInGeneral, setNewKeepInGeneral] = useState(true);
  // Bağlantı kesilince / başka sisteme geçilince taslak eski sistemin
  // klasöründe kalmasın (bkz. sapDraftBinding.ts). Karşılama balonu da o
  // bağlantınındı, onunla gidiyor.
  const previousSapDirRef = useRef<string | null>(activeSap?.projectDir ?? null);
  useEffect(() => {
    const previous = previousSapDirRef.current;
    const next = activeSap?.projectDir ?? null;
    previousSapDirRef.current = next;
    if (previous === next) return;
    const kept = draftBindingAfterSapChange(previous, next, newBinding);
    if (kept === newBinding) return;
    setNewBinding(kept);
    setNewNotice(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSap?.projectDir]);
  // Kullanıcının kendi kurduğu projeler (bkz. shared/types.ts `ChatProject`).
  // Sohbetlerle AYNI dosyada saklanıyorlar (chat-sessions.json): proje bir
  // sohbet düzenlemesi, ayrı bir dosya iki kaynağın birbirinden kayması
  // (silinmiş bir projeye ait sohbetler) demek olurdu. Durum `ChatStore`'da
  // (`projects`).
  // Ayar kutusu açık olan projenin kimliği (ad + talimat + silme).
  const [projectDialogId, setProjectDialogId] = useState<string | null>(null);
  // Proje kartı düzenleme kutusunun açık olduğu projenin kimliği.
  const [projectCardDialogId, setProjectCardDialogId] = useState<string | null>(null);
  // Kimlik SABİT, her render'da `crypto.randomUUID()` DEĞİL: id React `key`
  // olarak kullanılıyor, her render'da değişseydi balon her tuş vuruşunda
  // sökülüp yeniden kurulurdu (bkz. CONNECT_NOTICE_ID).
  const noticeMessage = useMemo<ChatMessage | null>(
    () =>
      newNotice
        ? {
            id: CONNECT_NOTICE_ID,
            role: "assistant",
            content: newNotice,
            createdAt: Date.now(),
          }
        : null,
    [newNotice],
  );
  // Taslak sohbetin GERÇEKTE kullanacağı bağlantı. `newBinding` yoksa aktif
  // SAP bağlamı devreye giriyor: bir sisteme bağlandıktan sonra açılan her
  // yeni sohbet o sisteme ait sayılıyor. `newBinding` ("şu an bağlandık"
  // olayı) her zaman önce gelir — nadir de olsa ikisi farklı olabilir.
  // Bağlamsız bir sohbet istemenin yolu, başlık çubuğundaki rozetten
  // bağlamı temizlemek.
  const effectiveNewBinding = useMemo(
    () =>
      newBinding ??
      (activeSap
        ? {
            cwd: activeSap.projectDir,
            label: `${activeSap.systemId} · ${activeSap.client}`,
          }
        : null),
    [newBinding, activeSap],
  );
  // Sohbet ajanı (`--agent`). axet-code ajan verilmezse yapılandırmadaki
  // `options.default_agent`'ı kullanıyor; seçici onu adıyla gösteriyor ve
  // seçim sohbete kaydediliyor. Yeni sohbetin seçimi ilk mesaja kadar burada.
  const [agentList, setAgentList] = useState<AxetAgentEntry[]>([]);
  const [defaultAgentName, setDefaultAgentName] = useState<string | null>(null);
  const [newAgent, setNewAgent] = useState<string | null>(null);
  const [models, setModels] = useState<AxetModelEntry[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [defaultModel, setDefaultModel] = useState<AxetModelEntry | null>(null);
  const [attaching, setAttaching] = useState(false);
  const [deleteId, setDeleteId] = useState<string | null>(null);
  // Kısayol listesi artık App.tsx'teki ShortcutsModal'da (İş C — 2026-10-17).
  // Açılış: F1 (buradaki handler) veya Ctrl+/ (useShellShortcuts) → onOpenShortcuts.
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  // Akış kuyruğu — istek kimliği -> henüz ekrana basılmamış metin.
  // Neden var: aşağıdaki `drainStreams` açıklamasına bak.
  const streamQueue = useRef(new Map<string, string>());
  const streamTimer = useRef<number | null>(null);
  // Diskten yükleme TAMAMLANANA kadar kaydetme yapılmaz. Bu bayrak olmadan
  // ilk render'daki boş `sessions=[]` state'i, yükleme cevabı gelmeden önce
  // debounce'lu kaydediciyi tetikleyip diskteki TÜM geçmişi silerdi.
  const loadedRef = useRef(false);
  // Aynı bilginin DURUM hâli: ref bir yeniden çizim tetiklemiyor, kurtarma
  // effect'inin (aşağıda) yükleme bittikten sonra çalışması ise buna bağlı.
  // Durum `ChatStore`'da (`sessionsLoaded`).
  // Öneri kartlarının tohumu — her "yeni sohbet"te yenileniyor (bkz.
  // SUGGESTION_POOL). Diske yazılmıyor: açılışta zaten yeni bir tohum
  // isteniyor.
  const [suggestionSeed, setSuggestionSeed] = useState(freshSuggestionSeed);
  // Dosya paneli TÜM sohbetler için ortak: her sohbette ayrı ayrı açmak
  // gerekseydi, panelin işi (ajanın yazdığını görmek) her yeni sohbette
  // yeniden hatırlanması gereken bir şey olurdu. Açık DOSYA ise sohbet başına
  // (bkz. ChatFilesPanel) — o gerçekten o sohbete ait.
  const [filesPanelOpen, setFilesPanelOpen] = useState(false);
  // Yönerge kutusunun açık olduğu KLASÖR (sohbet kimliği değil): dosya klasöre
  // ait, aynı klasördeki iki sohbet aynı yönergeyi görüyor.
  const [instructionsCwd, setInstructionsCwd] = useState<string | null>(null);

  // --- Sohbet geçmişini diskten yükle (yalnızca bir kez, mount'ta) ---
  // Bağımlılık listesi bilerek boş: `t`/`pushToast` değiştiğinde yeniden
  // çalışsaydı, o an ekranda açık olan canlı sohbetlerin üzerine diskteki
  // eski hâli yazardı.
  useEffect(() => {
    let cancelled = false;
    window.api
      .loadChatSessions()
      .then((result) => {
        if (cancelled) return;
        // `pending`/`requestId` diske YAZILMIYOR (bkz. shared/types.ts):
        // işaret ettikleri `axet-code` process'i uygulamayla birlikte öldü.
        setSessions(
          result.state.sessions.map((s) => ({
            ...s,
            messages: s.messages.map((m) => ({ ...m })),
            // Eski geçmiş dosyalarında `attachments` alanı yok — `?? []`
            // olmadan composer ilk render'da `undefined.length` ile patlardı.
            attachments: s.attachments ?? [],
            pending: false,
            requestId: null,
            activity: null,
            activitySteps: [],
            stalledMinutes: 0,
            pendingAsk: null,
            // Plan ve jeton sayacı diske YAZILMIYOR: ikisi de axet-code'un
            // oturumuna ait ve o oturum uygulama kapanınca ölüyor. Diskten
            // gelen eski bir plan, artık var olmayan bir işin listesi olurdu.
            todos: [],
            contextTokens: 0,
            contextLimit: 0,
            editUndo: null,
            queued: null,
            unseen: false,
            // Eski geçmişte bu alanlar yok — bağlamsız sohbet olarak açılıyorlar.
            cwd: s.cwd ?? null,
            sapLabel: s.sapLabel ?? null,
            projectId: s.projectId ?? null,
            // Alanın hiç olmaması "eski davranış": `cwd`'si olan eski
            // sohbetler sistem gruplarında kalmaya devam ediyor.
            keepInGeneral: s.keepInGeneral === true,
            agent: s.agent ?? null,
          })),
        );
        // Projeler sohbetlerden AYRI bir liste ama aynı dosyada. Artık var
        // olmayan bir projeye işaret eden sohbet kaybolmuyor: gruplama
        // bilinmeyen `projectId`'yi yok sayıp sohbeti "Sohbetler"e düşürüyor
        // (bkz. src/lib/chatSessionGroups.ts).
        setProjects(result.state.projects ?? []);
        // `result.state.activeId` BİLEREK yok sayılıyor (kullanıcı isteği,
        // 2026-09-04): uygulama her açılışta boş sohbet ekranıyla karşılasın,
        // son sohbetin yarım kalmış bağlamına düşmesin. Geçmiş listesi
        // solda duruyor, tıklayınca eskisi gibi açılıyor — kaybolan bir şey
        // yok, yalnızca AÇILIŞ noktası değişti. Alan diske hâlâ yazılıyor
        // (ChatSessionsState'in zorunlu alanı), sadece okunmuyor.
        //
        // Bu effect UYGULAMA ÖMRÜNDE BİR KEZ çalışıyor: App.tsx bu bileşeni
        // artık koşullu render etmiyor, sekme değişince CSS ile gizliyor.
        // Yani "boş sohbetle karşıla" davranışı gerçekten yalnızca AÇILIŞTA
        // geçerli — sekme değiştirip geri gelmek açık sohbeti kapatmıyor.
        if (result.recoveredFrom) {
          pushToast("error", t("axetCodeHome.historyCorrupt"));
        } else if (!result.ok && result.error) {
          pushToast(
            "error",
            t("axetCodeHome.historyLoadFailed", { message: result.error }),
          );
        }
      })
      .catch((err: Error) => {
        if (!cancelled)
          pushToast(
            "error",
            t("axetCodeHome.historyLoadFailed", { message: err.message }),
          );
      })
      .finally(() => {
        // Hata durumunda da açılıyor: yükleme başarısızsa kullanıcının bundan
        // SONRA yazdığı sohbetler yine de kaydedilebilmeli.
        if (cancelled) return;
        loadedRef.current = true;
        // Ref bir yeniden çizim tetiklemiyor; kurtarma effect'inin yükleme
        // bittikten SONRA çalışabilmesi için durum olarak da tutuluyor.
        setSessionsLoaded(true);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // --- Yarıda kalmış turların cevabını geri getir (açılışta bir kez) ---
  //
  // Uygulama bir tur sürerken kapanırsa cevap diske HİÇ yazılmıyor: akan mesaj
  // kayıt dışı bırakılıyor, üstelik 600 ms'lik debounce akış boyunca sürekli
  // sıfırlandığı için kayıt zaten çalışmıyor (bkz. aşağıdaki kayıt effect'i).
  // Sonuç, kullanıcının gördüğü hâliyle: soru duruyor, cevabın yerinde hiçbir
  // şey yok — ne metin ne açıklama. Metnin kendisi kayıp değil, axet-code onu
  // üretirken kendi veritabanına yazıyor; buradan geri getiriliyor.
  //
  // Ölçüt "son mesaj KULLANICI mesajı": cevabı olmayan tek durum bu. Kurtarma
  // bulamazsa hiçbir şey yapılmıyor — bu normal bir sonuç (tur hiç başlamamış,
  // klasör değişmiş ya da veritabanı silinmiş olabilir).
  const recoveredRef = useRef(false);
  const dirtySinceRef = useRef<number | null>(null);
  const saveFailedRef = useRef(false);
  // Y4: Pencere kapanmadan önce anlık kayıt. Ref, kayıt effect'inin en güncel
  // `doSave` fonksiyonunu taşır; mount-once flush effect'i buradan çağırır.
  const flushSaveRef = useRef<(() => Promise<void>) | null>(null);
  // App.tsx'in pushToast'ı her çizimde yeni; kayıt effect'i onu ref'ten okuyor,
  // yoksa her App çizimi kaydı yeniden kurardı.
  const pushToastRef = useRef(pushToast);
  pushToastRef.current = pushToast;
  useEffect(() => {
    if (recoveredRef.current || !loadedRef.current || !config) return;
    // O3: `recoveredRef.current = true` BURADAN KALDIRILDI.
    // Eskiden döngüden ÖNCE bayrak kuruluyordu; config nesnesi değişirse
    // (kimlik farkı, axetWorkspaceDir aynı) effect temizliği `cancelled = true`
    // yapıp hemen yeniden çalışırdı ve `recoveredRef` zaten `true` olduğu için
    // döngü hiç çalışmazdı — kurtarma sessizce iptal edilirdi. Bayrak artık
    // döngü BITTIKTEN SONRA kurulduğu için yalnızca gerçek tamamlanma bir daha
    // çalışmayı engeller; iptal edilmiş bir döngü yeniden denenebilir.
    const workspace = config.axetWorkspaceDir ?? "";
    let cancelled = false;

    (async () => {
      const found: Array<{ sessionId: string; message: ChatMessage }> = [];
      for (const session of sessions) {
        const last = session.messages[session.messages.length - 1];
        if (!last || last.role !== "user") continue;
        const cwd = session.cwd || workspace;
        if (!cwd) continue;
        try {
          const answer = await window.api.recoverChatAnswer(cwd, last.content, last.createdAt, session.id);
          if (!answer) continue;
          found.push({
            sessionId: session.id,
            message: {
              id: `${last.id}-recovered`,
              role: "assistant",
              content: answer.text,
              createdAt: Date.now(),
              // Tamamlanmış bir turu "yarıda kaldı" diye işaretlemek yanlış
              // olurdu: axet-code bitirmiş, yalnızca biz kaydedememişiz.
              ...(answer.finished ? {} : { interrupted: true }),
            },
          });
        } catch {
          // Kurtarma bir KOLAYLIK; başarısızlığı sohbeti açmayı engellememeli.
        }
      }
      if (cancelled) return;
      // Kurtarılacak bir şey bulunmadıysa da bayrak kuruluyor; bağımlılıklar
      // değişmediğinde effect yeniden çalışmaz, bayrak gereksiz ama zararsız.
      recoveredRef.current = true;
      if (found.length === 0) return;
      setSessions((prev) =>
        prev.map((s) => {
          const hit = found.find((f) => f.sessionId === s.id);
          // Bu arada kullanıcı yazmaya devam etmiş olabilir: son mesaj artık
          // kullanıcı mesajı değilse kurtarılan metin oraya AİT DEĞİL.
          if (!hit || s.messages[s.messages.length - 1]?.role !== "user")
            return s;
          return { ...s, messages: [...s.messages, hit.message] };
        }),
      );
    })();

    return () => {
      cancelled = true;
    };
    // O3: Bağımlılık `config` DEĞİL `config?.axetWorkspaceDir`. Config nesnesi
    // her App çiziminde yeni bir kimlik alabilir; biz yalnızca çalışma klasörü
    // değiştiğinde yeniden çalışmak istiyoruz. Önceden `config` vardı ve kimlik
    // değiştiğinde effect temizlenip kurtarma iptal ediliyordu (O3 bulgusu).
    // `sessions` BİLEREK bağımlılıkta değil: açıklaması yukarıdaki yorumda.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config?.axetWorkspaceDir, sessionsLoaded]);

  // --- Değişiklikleri diske yaz (debounce'lu) ---
  // bkz. src/lib/saveDelay.ts
  useEffect(() => {
    // Y4: `doSave` HER ZAMAN tanımlanıyor ve `flushSaveRef.current`'e yazılıyor.
    // `loadedRef.current` çizim zamanında değil ÇAĞRI ZAMANINDA okunuyor; böylece
    // yükleme henüz bitmemiş bir çizimde oluşturulan `doSave`, daha sonra flush
    // isteği geldiğinde `loadedRef.current = true` olduğu için doğru çalışır.
    // Erken dönüş, kapanışın IÇINDE değil çağrı anında yapılıyor.
    const doSave = async () => {
      if (!loadedRef.current) return;
      dirtySinceRef.current = null;
      const state: ChatSessionsState = {
        activeId,
        sessions: sessions.map((s) => {
          // Sıradaki mesaj ayrı alan olarak yazılmıyor, taslağa katılıyor
          // (bkz. chatTypes.ts `queued`).
          const composer = mergeQueuedIntoDraft(s.draft, s.attachments, s.queued);
          return {
            id: s.id,
            title: s.title,
            // Yarım kalmış (akan) mesaj diske yazılmaz — nihai metni zaten
            // akış bitince gelen `invoke` cevabı belirliyor.
            messages: s.messages
              .filter((m) => !m.streaming)
              .map((m) => ({
                id: m.id,
                role: m.role,
                content: m.content,
                ...(m.error ? { error: true } : {}),
                // Yalnızca dolu olduğunda yazılıyor — eklerin BÜYÜK çoğunluğu
                // yok ve her mesaja boş bir dizi koymak geçmiş dosyasını
                // gereksiz şişirirdi.
                ...(m.attachments && m.attachments.length > 0
                  ? { attachments: m.attachments }
                  : {}),
                // Araç dökümü — aynı gerekçeyle yalnızca doluysa yazılıyor.
                ...(m.steps && m.steps.length > 0 ? { steps: m.steps } : {}),
                // "Yarıda kaldı" notu diske de gidiyor: bir kez gösterilip
                // kaybolsaydı, kırpılmış cevap bir sonraki açılışta tam bir cevap
                // gibi görünürdü.
                ...(m.interrupted ? { interrupted: true } : {}),
                ...(m.haltReason ? { haltReason: m.haltReason } : {}),
                createdAt: m.createdAt,
              })),
            model: s.model,
            draft: composer.draft,
            ...(composer.attachments.length > 0 ? { attachments: composer.attachments } : {}),
            // Bağlamsız sohbetler geçmiş dosyasını boş alanlarla şişirmesin.
            ...(s.cwd ? { cwd: s.cwd } : {}),
            ...(s.sapLabel ? { sapLabel: s.sapLabel } : {}),
            ...(s.projectId ? { projectId: s.projectId } : {}),
            ...(s.keepInGeneral ? { keepInGeneral: true } : {}),
            // Ajan seçimi sohbete ait; seçilmediyse (axet varsayılanı) yazılmıyor.
            ...(s.agent ? { agent: s.agent } : {}),
            createdAt: s.createdAt,
            updatedAt: s.updatedAt,
          };
        }),
        projects,
      };
      await window.api
        .saveChatSessions(state)
        .then((result) => {
          // Hata BİR KEZ söyleniyor; düzelince tekrar söylenebilir hâle geliyor.
          if (result.ok) saveFailedRef.current = false;
          else if (!saveFailedRef.current) {
            saveFailedRef.current = true;
            pushToastRef.current("error", t("axetCodeHome.historySaveFailed", { message: result.error ?? "" }));
          }
        })
        .catch(() => {});
    };

    // Y4: Her çizimde flushSaveRef güncelleniyor — flush anında en güncel veri.
    // Yükleme bitmeden önce de yazılıyor; `doSave` çağrı anında kontrol ediyor.
    flushSaveRef.current = doSave;

    if (!loadedRef.current) return;
    if (dirtySinceRef.current === null) dirtySinceRef.current = Date.now();
    const delay = saveDelay(Date.now(), dirtySinceRef.current);
    const timer = setTimeout(doSave, delay);
    return () => clearTimeout(timer);
    // `projects` bağımlılıkta: bir projenin adını/talimatını değiştirmek
    // sohbet listesine dokunmuyor, bu olmadan değişiklik ancak bir sonraki
    // mesajla diske inerdi (ve arada kapatılırsa hiç inmezdi).
  }, [sessions, activeId, projects, t]);

  // Y4: Pencere kapanmadan önce anlık kayıt. Ana süreç `window:request-flush`
  // gönderiyor; renderer kaydı yapıp `chatSessions:flushed` ile onaylıyor.
  // Debounce effect'inin setTimeout'u iptal edilmiyor — flush anında zaten bir
  // timer varsa iki kez kayıt olur, bu zararsız. Mount-once effect: bağımlılık
  // dizisi kasıtlı olarak boş, `flushSaveRef` aracılığıyla her zaman en güncel
  // `doSave` fonksiyonu erişiliyor.
  useEffect(() => {
    const unsubscribe = window.api.onWindowRequestFlush(async () => {
      await flushSaveRef.current?.();
      window.api.chatSessionsFlushed();
    });
    return unsubscribe;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let cancelled = false;
    setModelsLoading(true);
    Promise.all([
      window.api.listAxetModels(),
      window.api.getAxetModelConfig(),
    ]).then(async ([modelsResult, configResult]) => {
      if (cancelled) return;
      if (modelsResult.ok) {
        setModels(modelsResult.models);
        setModelsError(null);
      } else {
        setModelsError(modelsResult.error ?? null);
      }
      // Kullanıcının sohbet için seçtiği varsayılan önce; yoksa axet-code'un kendi ayarı.
      const chosen = (await window.api.getConfig().catch(() => null))?.chatDefaultModel ?? null;
      // getConfig beklenirken bileşen kapanmış olabilir.
      if (cancelled) return;
      if (chosen) setDefaultModel(chosen);
      else if (configResult.ok && configResult.config) setDefaultModel(configResult.config.large);
      setModelsLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const activeSession = sessions.find((s) => s.id === activeId) ?? null;

  // Efektlerin sohbet listesini bağımlılığa almadan okuyabilmesi için ayna.
  // `sapChatRequest` efekti listeyi ARIYOR ama listenin değişmesiyle yeniden
  // çalışmamalı — aksi hâlde her mesaj yeni bir bağlantı karşılaması basardı.
  const sessionsRef = useRef<ChatSession[]>([]);
  useEffect(() => {
    sessionsRef.current = sessions;
  }, [sessions]);

  // Çalışma klasörü cevap AKARKEN değişen sohbetler. CLI oturumu burada
  // bekliyor, çünkü o an kapatmak yarım cevabı öldürürdü (bkz. aşağıdaki
  // `workDirRequest` efekti).
  const restartAfterPendingRef = useRef<Set<string>>(new Set());

  // Kullanıcının ŞU AN baktığı sohbet: sohbet ekranı açık ve o sohbet seçili.
  // Tur bittiğinde buna bakılıyor — bakılmayan sohbette biten cevap kenar
  // çubuğunda "yeni cevap" noktası bırakıyor (bkz. chatTypes.ts `unseen`).
  const watchingRef = useRef<string | null>(null);
  watchingRef.current = active ? activeId : null;

  // Sohbet açıldı (ya da sohbet ekranına dönüldü): noktası kalkıyor.
  useEffect(() => {
    if (!active || !activeId) return;
    setSessions((prev) =>
      prev.some((s) => s.id === activeId && s.unseen)
        ? prev.map((s) => (s.id === activeId ? { ...s, unseen: false } : s))
        : prev,
    );
  }, [active, activeId, setSessions]);

  // Turu biten, sırasında mesaj olabilecek sohbetler (bkz. `runPrompt` sonu).
  const flushQueueRef = useRef<Set<string>>(new Set());
  // "Şimdi gönder" istenen sohbetler: turları kesildiğinde sıradaki kutuya
  // dönmüyor, hemen gidiyor (kararlilik-2 R8d).
  const sendNowRef = useRef<Set<string>>(new Set());
  // Bu açılışta biten turlar: 429 otomatik denemesi yalnız bunlara bakıyor —
  // diskten yüklenen eski bir 429 hatası açılışta kendiliğinden yeniden
  // gönderilmemeli.
  const rateFreshRef = useRef<Set<string>>(new Set());
  // Takıldığı için durdurulan turlar → sessiz geçen dakika (kararlilik-2 R8c).
  const stallStopRef = useRef(new Map<string, number>());
  // "Durdur ve yeniden dene" istenen sohbetler: tur kapanınca sürdürülüyor.
  const stallRetryRef = useRef(new Set<string>());

  // "Yeni sohbet" artık kayıt OLUŞTURMUYOR — sadece boş composer'a dönüyor.
  // Gerçek kayıt ilk mesaj gönderilince doğuyor (handleSendNew).
  // `binding`: yalnızca SAP bağlantısından gelen çağrı doldurur; elle açılan
  // yeni sohbet bağlamsız başlar (önceki sistemin klasörü yapışıp kalmasın).
  // `notice`: yalnızca SAP bağlantısından gelen çağrı doldurur. Elle açılan
  // yeni sohbette `null` — bir önceki bağlantının karşılaması ekranda asılı
  // kalmamalı.
  // `projectId`: yalnızca bir projenin başlığındaki "+" doldurur. Genel "Yeni
  // sohbet" düğmesi projesiz açıyor — bir projeye girip çıkan kullanıcının
  // sonraki sohbetlerinin sessizce o projeye yapışması istenmiyor.
  const handleNewSession = useCallback(
    (
      binding: { cwd: string; label: string } | null = null,
      notice: string | null = null,
      projectId: string | null = null,
    ) => {
      setActiveId(null);
      setNewDraft("");
      setNewAttachments([]);
      setNewBinding(binding);
      setNewNotice(notice);
      setNewProjectId(projectId);
      // Gruplama artık `cwd`'ye değil sohbetin nasıl doğduğuna bakıyor: bir
      // bağlantı geçildiyse sistemine, geçilmediyse "Sohbetler"e. Elle açılan
      // sohbet `activeSap` yüzünden yine de bir `cwd` alabiliyor (bkz.
      // `effectiveNewBinding`) — ajan o klasörde çalışsın, ama listede
      // sistemin altına gömülmesin.
      setNewKeepInGeneral(binding === null);
      resetSearch();
      // Boş ekrana her dönüşte kartlar yenileniyor — "sürekli değişen" burada.
      setSuggestionSeed(freshSuggestionSeed());
      requestAnimationFrame(() => textareaRef.current?.focus());
    },
    [resetSearch],
  );

  // --- "Sisteme bağlan" → sohbet ---
  // Bağlantı başarılı olunca App.tsx yeni bir istek bırakıyor. `nonce`
  // bağımlılıkta: aynı sisteme tekrar bağlanmak da efekti yeniden tetikler.
  //
  // Kullanıcı isteği (2026-09-06): *"bağlandığım bir sisteme daha sonra tekrar
  // bağlandıysam önceden konuşmamızın olduğu sohbetten devam etsin"*. Önceden
  // her bağlantı koşulsuz olarak BOŞ composer'a düşürüyordu — dün o sistemde
  // ne konuşulduğunu bulmak kullanıcının işiydi.
  //
  // Eşleştirme anahtarı `cwd`: sohbette sistem uuid'si yok, proje klasörü
  // yolu ise o sisteme özel ve kalıcı (bkz. computeProjectDir). Windows'ta
  // yol karşılaştırması büyük/küçük harfe duyarsız — `handleInstructionsSaved`
  // de aynı şekilde eşleştiriyor.
  useEffect(() => {
    if (!sapChatRequest) return;
    const binding = {
      cwd: sapChatRequest.projectDir,
      label: sapChatRequest.label,
    };
    const key = sapChatRequest.projectDir.toLowerCase();
    // En son konuşulan eşleşme. `sessionsRef` kullanılıyor ki `sessions`
    // bağımlılığa girip her mesajda efekti yeniden çalıştırmasın.
    // `keepInGeneral` olanlar ELENİYOR: aynı klasörde çalışan ama kullanıcının
    // elle "Sohbetler"de açtığı bir sohbet, bağlanınca kaldığı yerden devam
    // ettirilecek "sistemin sohbeti" değil. Onu buraya çekmek, kullanıcının
    // bilerek genelde tuttuğu sohbete karşılama balonu iliştirmek olurdu.
    const prior = sessionsRef.current
      .filter((s) => !s.keepInGeneral && (s.cwd ?? "").toLowerCase() === key)
      .sort((a, b) => b.updatedAt - a.updatedAt)[0];

    if (!prior) {
      handleNewSession(binding, sapChatRequest.notice);
      return;
    }

    // Devam eden bir sohbetin ortasına dalmıyoruz: cevap akarken araya
    // karşılama balonu sıkıştırmak hem akışı bozar hem de kullanıcı o an
    // başka bir işin ortasındadır. Böyle bir durumda yeni sohbet açılıyor —
    // kullanıcının "sorun olursa yeni sohbet açsın" dediği durum.
    if (prior.pending) {
      handleNewSession(binding, sapChatRequest.notice);
      return;
    }

    setActiveId(prior.id);
    setNewNotice(null);
    resetSearch();
    setSessions((prev) =>
      prev.map((s) =>
        s.id === prior.id
          ? {
              ...s,
              // Bağlantı bilgisi TAZELENİYOR: sistemin proje klasörü aynı ama
              // etiketi (client/kullanıcı) değişmiş olabilir.
              cwd: sapChatRequest.projectDir,
              sapLabel: sapChatRequest.label,
              messages: [
                ...s.messages,
                {
                  id: `${CONNECT_NOTICE_PREFIX}-${sapChatRequest.nonce}`,
                  role: "assistant" as const,
                  content: sapChatRequest.notice,
                  createdAt: Date.now(),
                },
              ],
              updatedAt: Date.now(),
            }
          : s,
      ),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sapChatRequest?.nonce, resetSearch]);

  // --- Dosya Gezgini'nde seçilen klasör → ajanın çalışma klasörü ---
  // Kullanıcı isteği (2026-09-23): *"ordan yol seçince axet in çalışma yolu da
  // orası olsun"*. Yetenek kurulumu App.tsx'te bitmiş oluyor; burada sohbetin
  // bağlamasını değiştirip sohbetin bağlı axet-code oturumunu bırakıyoruz.
  //
  // Cevap AKARKEN bağ bırakılmıyor: `closeChatSession` tur sürerken hiçbir şey
  // yapmıyor (ana süreç bağı koruyor), yani çağrı boşa giderdi. Böyle bir
  // durumda sohbet kuyruğa alınıyor ve cevap biter bitmez bırakılıyor
  // (aşağıdaki efekt). Klasör bilgisi yine de HEMEN yazılıyor — bir sonraki
  // mesaj zaten yeni klasöre gidecek.
  useEffect(() => {
    if (!workDirRequest) return;
    const dir = workDirRequest.dir;

    // Açık bir sohbet yoksa seçim TASLAKTA bekliyor: ilk mesajla birlikte
    // doğacak sohbete taşınacak (bkz. `newBinding`).
    if (!activeId || activeId === NEW_SESSION_ID) {
      setNewBinding((prev) => ({ cwd: dir, label: prev?.label ?? baseName(dir) }));
      setNewNotice(workDirRequest.notice);
      return;
    }

    const targetId = activeId;
    // O2: `wasPending` güncelleme fonksiyonunun DIŞINDA okunuyor.
    // React Concurrent Mode'da `setSessions(fn)` çağrısındaki `fn`
    // geciktirilebilir; `fn` çalışmadan `wasPending`'i okursak daima
    // `false` kalır ve sohbet cevap üretirken de `closeChatSession`
    // çağrılırdı. `sessionsRef.current` her çizimde sessions ile eşlendiği
    // için daima en güncel değeri taşır.
    const wasPending = sessionsRef.current.find((s) => s.id === targetId)?.pending ?? false;
    setSessions((prev) =>
      prev.map((s) => {
        if (s.id !== targetId) return s;
        return {
          ...s,
          cwd: dir,
          messages: [
            ...s.messages,
            {
              id: `${WORKDIR_NOTICE_PREFIX}-${workDirRequest.nonce}`,
              role: "assistant" as const,
              content: workDirRequest.notice,
              createdAt: Date.now(),
            },
          ],
          updatedAt: Date.now(),
        };
      }),
    );
    if (wasPending) restartAfterPendingRef.current.add(targetId);
    else window.api.closeChatSession(targetId).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workDirRequest?.nonce]);

  // Cevabı akarken klasörü değişen sohbetler: akış biter bitmez CLI oturumu
  // bırakılıyor ki bir sonraki mesaj YENİ klasörde açılsın. Küme boşken bu
  // efekt ilk satırda dönüyor — `sessions` her jetonda değişiyor.
  useEffect(() => {
    if (restartAfterPendingRef.current.size === 0) return;
    for (const id of Array.from(restartAfterPendingRef.current)) {
      const session = sessions.find((s) => s.id === id);
      if (session?.pending) continue;
      restartAfterPendingRef.current.delete(id);
      window.api.closeChatSession(id).catch(() => {});
    }
  }, [sessions]);

  // Ctrl+N / Cmd+N — yeni sohbet. Bir metin alanındayken de çalışıyor
  // (Ctrl+N'in girişte anlamlı bir yerel karşılığı yok), ama tarayıcının
  // kendi "yeni pencere" davranışını bastırmak için preventDefault şart.
  // Yalnızca sekme ÖNDEYKEN bağlanıyor (bkz. `active`).
  useEffect(() => {
    if (!active) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        (e.ctrlKey || e.metaKey) &&
        !e.shiftKey &&
        !e.altKey &&
        e.key.toLowerCase() === "n"
      ) {
        e.preventDefault();
        handleNewSession();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [active, handleNewSession]);

  // Silme ARTIK onay istiyor: Faz 2'den önce sohbetler zaten uygulama
  // kapanınca kayboluyordu, şimdi kalıcılar — yanlışlıkla basılan bir "×"
  // aylarca birikmiş bir konuşmayı geri dönüşsüz siler.
  const handleDeleteSession = useCallback(
    (id: string) => {
      const target = sessions.find((s) => s.id === id);
      if (target?.pending && target.requestId) {
        window.api.cancelChatMessage(target.requestId).catch(() => {});
      }
      // Sohbetin axet-code oturum bağı da düşmeli (spec §9: sohbet silinince
      // bağlaması da silinir). Çalışan tur yukarıda iptal ediliyor.
      window.api.closeChatSession(id).catch(() => {});
      setSessions((prev) => prev.filter((s) => s.id !== id));
      setActiveId((current) => (current === id ? null : current));
      setDeleteId(null);
    },
    [sessions],
  );

  // Boş bir sohbette onay sormak gereksiz bir tıklama — hiçbir şey kaybolmuyor.
  const requestDeleteSession = useCallback(
    (id: string) => {
      const target = sessions.find((s) => s.id === id);
      if (!target || target.messages.length === 0) {
        handleDeleteSession(id);
        return;
      }
      setDeleteId(id);
    },
    [handleDeleteSession, sessions],
  );

  // Kenar çubuğunun çağırdığı işler (bkz. stores/chatStore.tsx
  // `ChatCommands`). Ref üzerinden: kayıt bir kere yapılıyor, her çağrı
  // o anki fonksiyona gidiyor. Kayıt `useLayoutEffect`'te, yani ilk
  // boyamadan önce: kullanıcı ilk karede tıklasa da komut boşa düşmüyor.
  const commandsRef = useRef({
    newSession: handleNewSession,
    requestDelete: requestDeleteSession,
    openProjectDialog: setProjectDialogId,
    openProjectCardDialog: setProjectCardDialogId,
    openShortcuts: () => onOpenShortcuts?.(),
  });
  commandsRef.current = {
    newSession: handleNewSession,
    requestDelete: requestDeleteSession,
    openProjectDialog: setProjectDialogId,
    openProjectCardDialog: setProjectCardDialogId,
    openShortcuts: () => onOpenShortcuts?.(),
  };
  useLayoutEffect(
    () =>
      registerChatCommands({
        newSession: (...args) => commandsRef.current.newSession(...args),
        requestDelete: (id) => commandsRef.current.requestDelete(id),
        openProjectDialog: (id) => commandsRef.current.openProjectDialog(id),
        openProjectCardDialog: (id) => commandsRef.current.openProjectCardDialog(id),
        openShortcuts: () => commandsRef.current.openShortcuts(),
      }),
    [registerChatCommands],
  );

  // Proje yönergeleri kaydedildikten sonra: O KLASÖRDE çalışan her sohbetin
  // axet-code oturum bağı bırakılıyor. Ölçüm (2026-09-05, eski kalıcı süreçte):
  // bağlam dosyaları oturum açılışında okunuyordu, süren bir oturum sonradan
  // yazılan AGENTS.md'yi GÖRMÜYORDU. `--resume` ile aynı oturuma dönmek bunu
  // tekrarlayabilir; bağ düşünce sonraki mesaj yeni oturumda (geçmiş
  // tohumlanarak) açılıyor. Sohbetin kendisi ve mesajları duruyor.
  //
  // `workspaceDir` DEĞİL `config?.axetWorkspaceDir` okunuyor: aynı değeri veren
  // o yardımcı değişken bu satırdan ÇOK SONRA tanımlanıyor ve bağımlılık dizisi
  // render sırasında değerlendiği için burada ona bakmak
  // "Cannot access 'workspaceDir' before initialization" ile TÜM ekranı
  // düşürüyordu. Dosyanın geri kalanı da (bkz. `handleOpenTerminal`) prop'u
  // doğrudan okuyor.
  const handleInstructionsSaved = useCallback(
    (cwd: string) => {
      const target = cwd.toLowerCase();
      const fallback = config?.axetWorkspaceDir ?? "";
      for (const s of sessions) {
        if ((s.cwd || fallback).toLowerCase() === target) {
          window.api.closeChatSession(s.id).catch(() => {});
        }
      }
    },
    [sessions, config?.axetWorkspaceDir],
  );

  // --- Projeler ---
  //
  // Kullanıcı isteği (2026-09-06): *"chat ekranının kısmında chat gpt deki
  // projeler yapısını ekleyelim"* → seçilen biçim: kendi kurduğun, adlandırdığın
  // ve KENDİ TALİMATI olan projeler. SAP sistem grupları bundan bağımsız ve
  // otomatik olarak durmaya devam ediyor. Proje kurma ve taşıma kenar
  // çubuğunda (`ChatSidebar`), ayar penceresi burada.
  const handleSaveProject = useCallback(
    (id: string, name: string, instructions: string) => {
      setProjects((prev) =>
        prev.map((p) =>
          p.id === id ? { ...p, name, instructions, updatedAt: Date.now() } : p,
        ),
      );
    },
    [],
  );

  const handleSaveProjectCard = useCallback(
    (id: string, card: ProjectCard) => {
      setProjects((prev) =>
        prev.map((p) =>
          p.id === id ? { ...p, card, updatedAt: Date.now() } : p,
        ),
      );
    },
    [],
  );

  // Silme kuralı (sohbetler silinmiyor, projeden çıkıyor) store'da; burada
  // yalnızca ekranın kendi durumu temizleniyor: taslağın projesi ve pencere.
  const handleDeleteProject = useCallback(
    (id: string) => {
      deleteProject(id);
      setNewProjectId((current) => (current === id ? null : current));
      setProjectDialogId(null);
    },
    [deleteProject],
  );

  // Model SOHBETE ait ve her turda `-m` ile gidiyor (spec 2026-10-16 §7):
  // axet-code'un global ayarına yazmak öteki sohbetlerin modelini de
  // değiştiriyordu. Yeni sohbetlerin varsayılanı bizim config'imizde.
  const handleSelectModel = useCallback(
    async (entry: AxetModelEntry) => {
      setDefaultModel(entry);
      if (activeId) {
        setSessions((prev) =>
          prev.map((s) => (s.id === activeId ? { ...s, model: entry } : s)),
        );
      }
      // Kaydedilemezse seçim bu oturumda yine geçerli (yukarıda uygulandı),
      // ama başarı bildirimi yalan olurdu: kullanıcı kalıcı olmadığını bilmeli.
      try {
        await window.api.saveConfig({ chatDefaultModel: entry });
      } catch (err) {
        // Electron öneki ve dosya yolu (kullanıcı adı) bildirimde gösterilmiyor.
        pushToast("error", t("modelSelector.saveFailed", { message: ipcErrorMessage(err) || "?" }));
        return;
      }
      pushToast("success", t("modelSelector.switched", { model: entry.model }));
    },
    [activeId, pushToast, t],
  );

  // Ajan SOHBETE ait ve her turda `--agent` ile gidiyor (model gibi);
  // axet-code yapılandırmasına YAZILMIYOR. null = axet varsayılanı.
  const handleSelectAgent = useCallback(
    (name: string | null) => {
      if (activeId) {
        setSessions((prev) => prev.map((s) => (s.id === activeId ? { ...s, agent: name } : s)));
      } else {
        setNewAgent(name);
      }
    },
    [activeId],
  );

  // `handleSend` ve `handleRegenerate` ORTAK gövdesi: istemi çalıştır, akan
  // cevabı sonlandır. Tek fark ikisinin çağrıdan ÖNCE mesaj listesine ne
  // yaptığı (biri kullanıcı mesajı ekler, diğeri eski cevabı atar).
  const runPrompt = useCallback(
    async (
      sessionId: string,
      text: string,
      history: AxetChatMessage[],
      model: AxetModelEntry | null,
      // Sohbete özel çalışma klasörü. SAP'a bağlanınca açılan sohbetlerde bu,
      // bağlantının proje klasörü — ajan `.conn_adt`/`sap-context.md`'yi ancak
      // orada çalışırsa görüyor. `null` ise genel çalışma alanına düşüyor.
      sessionCwd: string | null,
      // Sohbetin projesi. Sohbet listesinden okunmuyor, AÇIKÇA geçiliyor:
      // `handleSendNew` bu fonksiyonu `setSessions` çağrısının hemen ardından
      // çağırıyor ve yeni kayıt o an ne `sessions`'ta ne `sessionsRef`'te var.
      sessionProjectId: string | null = null,
      // Sohbetin ajanı (`--agent`); null = axet-code varsayılanı.
      sessionAgent: string | null = null,
    ) => {
      const requestId = crypto.randomUUID();
      setSessions((prev) =>
        prev.map((s) =>
          s.id === sessionId
            ? {
                ...s,
                pending: true,
                requestId,
                activity: null,
                activitySteps: [],
                stalledMinutes: 0,
                pendingAsk: null,
                updatedAt: Date.now(),
              }
            : s,
        ),
      );

      const cwd = sessionCwd || config?.axetWorkspaceDir || "";
      // `sessionId` main process'e de gidiyor: her sohbet bir axet-code
      // oturumuna bağlı ve sonraki mesaj onu `--resume` ediyor (bkz.
      // axetChat.ts), yani bir sohbetin hafızası CLI'ın kendisinde duruyor.
      // Proje talimatı ve kart bağlamı TEK YERDE ekleniyor: gönder / yeniden
      // üret / sürdür yollarının üçü de buradan geçiyor, üç ayrı çağrı yerine
      // burada yapılması birinin unutulmasını imkânsız kılıyor.
      const sessionProject = projects.find((p) => p.id === sessionProjectId) ?? null;
      const promptText = withProjectCardContext(
        withProjectInstructions(text, sessionProject),
        sessionProject,
      );
      // IPC kanalı kendisi çökerse (ör. renderer yeniden başladığında) sohbet
      // asla `pending: false`'a dönmüyordu — "Durdur" düğmesi sonsuza dek
      // kalıyordu (O1). try/catch ile sentetik bir hata sonucu üretiliyor;
      // akış aşağıdaki setSessions çağrısında normal olarak sonlanıyor.
      let result: AxetChatSendResult;
      try {
        result = await window.api.sendChatMessage(
          requestId,
          sessionId,
          cwd,
          model,
          history,
          promptText,
          sessionAgent,
        );
      } catch (err) {
        result = {
          ok: false,
          text: "",
          error: err instanceof Error ? err.message : String(err),
          cancelled: false,
        };
      }

      // Kuyrukta kalan artık metin ATILIYOR: aşağıda mesajın içeriği sonucun
      // tam metniyle değiştiriliyor, yani kaybolan bir şey yok. Bırakılsaydı
      // tamamlanmış cevabın sonuna tekrar eklenirdi.
      streamQueue.current.delete(requestId);
      // Seçilen ajan ana ajan olamıyor (kucukler-3): sohbetin seçimi
      // varsayılana dönsün; hata metni (chat.agentSubagentOnly) cevapta görünüyor.
      if (result.agentRejected) {
        setSessions((prev) => prev.map((s) => (s.id === sessionId ? { ...s, agent: null } : s)));
      }
      // Güncelleyici tembel çalışabiliyor; bayrak şimdi okunup siliniyor.
      const sendNow = sendNowRef.current.delete(sessionId);
      // Takıldığı için durdurulan tur: kaç dakika sessiz kaldığı (yoksa null).
      const stallStopped = stallStopRef.current.get(sessionId) ?? null;
      stallStopRef.current.delete(sessionId);

      setSessions((prev) =>
        prev.map((s) => {
          if (s.id !== sessionId || s.requestId !== requestId) return s;
          // Akış sırasında oluşturulmuş (varsa) yarım asistan mesajı — sonucu
          // ona YAZIYORUZ, yeni bir mesaj eklemiyoruz. Yoksa (hiç parça
          // gelmeden hata/iptal) sıfırdan oluşturulur.
          const last =
            s.messages.length > 0 ? s.messages[s.messages.length - 1] : null;
          const streamed = last?.streaming === true ? last : null;

          // `updatedAt` her sonlanmada tazeleniyor: cevabın gelişi de listedeki
          // sıralamayı etkileyen bir olay.
          // `as const` DEĞİL: `activitySteps: []` o zaman `readonly []` olur ve
          // `ChatSession`'ın değiştirilebilir dizisine atanamaz. Tip güvenliği
          // yerine `Pick` ile korunuyor — alan adı yanlış yazılırsa yine patlar.
          const done: Pick<
            ChatSession,
            | "pending"
            | "requestId"
            | "activity"
            | "activitySteps"
            | "stalledMinutes"
            | "pendingAsk"
            | "unseen"
            | "updatedAt"
          > = {
            pending: false,
            requestId: null,
            activity: null,
            activitySteps: [],
            stalledMinutes: 0,
            pendingAsk: null,
            unseen: watchingRef.current !== sessionId,
            updatedAt: Date.now(),
          };

          // Araç dökümü CEVABA TAŞINIYOR. `done` oturumdaki canlı listeyi
          // sıfırlıyor (bir sonraki tur temiz başlasın diye); buraya kopyalanmazsa
          // ajanın bu turda ne yaptığı ekrandan tamamen silinirdi — eski davranış
          // buydu ve "neden bu cevabı verdi" sorusunun karşılığı hiçbir yerde
          // kalmıyordu. Boşsa alan hiç eklenmiyor: araç çalıştırmayan cevaplar
          // geçmiş dosyasını boş dizilerle şişirmesin.
          const steps = s.activitySteps.filter((step) => step.phase === "tool");
          const withSteps = steps.length > 0 ? { steps } : {};

          // Tur başarısız bitince sıradaki mesaj GÖNDERİLMİYOR, kutuya geri
          // dönüyor: durdurmak "bekle" demek, hatadan sonra da kullanıcı
          // muhtemelen ne yazacağını değiştirecek. Başarıda ise yerinde
          // kalıyor ve aşağıdaki efekt onu gönderiyor.
          // "Şimdi gönder" ile kesilen turda sıradaki YERİNDE kalıyor ve hemen
          // gidiyor — kullanıcı tam olarak bunu istedi (bkz. handleSendQueuedNow).
          const restoreQueued = s.queued && !sendNow
            ? { ...mergeQueuedIntoDraft(s.draft, s.attachments, s.queued), queued: null }
            : {};

          if (result.cancelled && stallStopped !== null) {
            // Takıldığı için durduruldu (kararlilik-2 R8c): sessizce kesilmiş
            // gibi görünmesin. Yarım metin varsa "Devam et" ile sürdürülebilir,
            // yoksa sebep hata balonu olarak kalıyor ("Yeniden üret").
            const note = t("chatStall.autoStopped", { minutes: stallStopped });
            const partial = streamed?.content.trim() ?? "";
            const stopped: ChatMessage = partial
              ? { ...(streamed as ChatMessage), content: partial, streaming: false, interrupted: true, haltReason: note, ...withSteps }
              : { id: streamed?.id ?? crypto.randomUUID(), role: "assistant", content: note, error: true, createdAt: Date.now(), ...withSteps };
            return {
              ...s,
              messages: streamed ? s.messages.map((m) => (m.id === streamed.id ? stopped : m)) : [...s.messages, stopped],
              ...done,
              ...restoreQueued,
            };
          }

          if (result.cancelled) {
            // Kullanıcı durdurdu. Ekranda GÖRÜNEN yarım metni silmiyoruz —
            // kullanıcı onu zaten okudu, kaybolması "bir şey ters gitti"
            // hissi verirdi (ChatGPT de durdurulan cevabı bırakır). Hiç metin
            // gelmediyse yarım mesajı tamamen kaldır, boş balon kalmasın.
            if (!streamed) return { ...s, ...done, ...restoreQueued };
            const partial = streamed.content.trim();
            return {
              ...s,
              messages: partial
                ? s.messages.map((m) =>
                    m.id === streamed.id
                      ? {
                          ...m,
                          content: partial,
                          streaming: false,
                          ...withSteps,
                        }
                      : m,
                  )
                : s.messages.filter((m) => m.id !== streamed.id),
              ...done,
              ...restoreQueued,
            };
          }

          // EMNİYET AĞI ve "Devam et" kuralı: bkz. src/lib/settleAnswer.ts.
          const settled = settleAnswer(
            result,
            streamed ? streamed.content : "",
            t("axetCodeHome.chatGenericError"),
          );
          // Sıradaki mesaj yalnızca TAM bir cevaptan sonra gidiyor; yarıda
          // kalan tur da kullanıcıdan karar bekliyor.
          const failed = settled.error || settled.interrupted === true;
          const halt = settled.interrupted
            ? { interrupted: true as const, haltReason: settled.haltReason }
            : {};
          // Bağlayıcıların bu mesajda açık olup olmadığı cevaba İLİŞTİRİLİYOR:
          // "gerektiğinde" kipinde bu bir tahmin ve yanıldığında sebebi
          // görünür olmalı (bkz. ChatBubble `usedConnectors`).
          if (streamed) {
            return {
              ...s,
              messages: s.messages.map((m) =>
                m.id === streamed.id
                  ? {
                      ...m,
                      content: settled.content,
                      error: settled.error,
                      streaming: false,
                      usedConnectors: result.usedConnectors,
                      restartedReason: result.restartedReason,
                      ...withSteps,
                      ...halt,
                    }
                  : m,
              ),
              ...done,
              ...(failed ? restoreQueued : {}),
            };
          }
          const assistantMessage: ChatMessage = {
            id: crypto.randomUUID(),
            role: "assistant",
            content: settled.content,
            error: settled.error,
            createdAt: Date.now(),
            usedConnectors: result.usedConnectors,
            restartedReason: result.restartedReason,
            ...withSteps,
            ...halt,
          };
          return {
            ...s,
            messages: [...s.messages, assistantMessage],
            ...done,
            ...(failed ? restoreQueued : {}),
          };
        }),
      );
      // Sırada bir şey kaldıysa (yalnızca başarılı turda kalır) tur bitti
      // diye işaretleniyor; gönderim aşağıdaki efektte, yeni durum çizildikten
      // sonra yapılıyor.
      flushQueueRef.current.add(sessionId);
      rateFreshRef.current.add(sessionId);
    },
    [config?.axetWorkspaceDir, projects, t],
  );

  // İlk mesaj: sohbet TAM OLUŞMUŞ hâlde (kullanıcı mesajı + başlık içinde)
  // tek seferde ekleniyor. Önce boş sohbet ekleyip sonra mesajı iliştirmek,
  // arada bir render'da listede başlıksız boş bir satır göstermek demekti.
  const handleSendNew = useCallback(async () => {
    const text = newDraft.trim();
    const attachments = newAttachments;
    // Tek başına bir ek de gönderilebilir — bir görsel bırakıp hiçbir şey
    // yazmadan göndermek meşru bir kullanım.
    if (!text && attachments.length === 0) return;
    // Kimlik önceden üretiliyor; yeni sohbet ilk mesajla bu kimlikle oluşuyor.
    const id = newChatIdRef.current;
    newChatIdRef.current = crypto.randomUUID();
    const now = Date.now();
    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      createdAt: now,
      ...(attachments.length > 0 ? { attachments } : {}),
    };
    const session: ChatSession = {
      id,
      // Metin yoksa başlık ilk ekin adından — başlıksız bir satır listede
      // hiçbir şey anlatmıyor.
      title: deriveTitle(text || attachments[0].name),
      // Karşılama balonu sohbete de taşınıyor — sadece boş ekranda dursaydı
      // ilk mesajla birlikte kaybolur, kullanıcı geçmişe döndüğünde bu
      // sohbetin hangi sisteme ve hangi bağlantı durumuna ait olduğunu
      // göremezdi.
      messages: noticeMessage ? [noticeMessage, userMessage] : [userMessage],
      model: defaultModel,
      draft: "",
      attachments: [],
      pending: false,
      requestId: null,
      activity: null,
      activitySteps: [],
      stalledMinutes: 0,
      pendingAsk: null,
      todos: [],
      contextTokens: 0,
      contextLimit: 0,
      editUndo: null,
      queued: null,
      unseen: false,
      createdAt: now,
      updatedAt: now,
      // Taslakta bekleyen SAP bağlamı burada kalıcılaşıyor.
      cwd: effectiveNewBinding?.cwd ?? null,
      sapLabel: effectiveNewBinding?.label ?? null,
      // Proje aidiyeti de aynı şekilde: sohbet ancak burada doğduğu için
      // "hangi projede açtım" bilgisi ilk mesaja kadar taslakta bekliyordu.
      projectId: newProjectId,
      keepInGeneral: newKeepInGeneral,
      agent: newAgent,
    };
    setSessions((prev) => [...prev, session]);
    setActiveId(id);
    setNewDraft("");
    setNewAttachments([]);
    setNewBinding(null);
    setNewNotice(null);
    setNewProjectId(null);
    setNewKeepInGeneral(true);
    setNewAgent(null);
    // Geçmiş BOŞ gidiyor, karşılama balonu dahil değil: o balon ajanın
    // ürettiği bir tur değil, bizim bastığımız bir özet. Ajan aynı bilgiyi
    // zaten proje klasöründeki `sap-context.md`den okuyor (bkz. runPrompt'taki
    // `sessionCwd` notu), ikinci kez ve uydurma bir "asistan turu" olarak
    // göndermek gereksiz.
    await runPrompt(
      id,
      promptWithAttachments(text, attachments),
      [],
      defaultModel,
      session.cwd,
      session.projectId,
      session.agent ?? null,
    );
  }, [
    defaultModel,
    newAgent,
    newAttachments,
    effectiveNewBinding,
    newDraft,
    newKeepInGeneral,
    newProjectId,
    noticeMessage,
    runPrompt,
  ]);

  // Var olan sohbette bir tur başlat. Metin ya kutudan (`fromQueue` yok) ya
  // sıradan geliyor; fark yalnızca neyin boşaltıldığı — sıradan giderken
  // kullanıcının o arada kutuya yazmaya başladığı metin silinmemeli.
  const sendTurn = useCallback(async (session: ChatSession, queued?: QueuedPrompt) => {
    const sessionId = session.id;
    const text = (queued ? queued.text : session.draft).trim();
    const attachments = queued ? queued.attachments : session.attachments;
    if (!text && attachments.length === 0) return;

    // Geçmiş de `promptWithAttachments`ten geçiyor: geçmemesi hâlinde ajan,
    // iki mesaj önce konuşulan dosyanın yolunu kaybeder — ekran metninde o
    // yol yok, sadece çipin adı var.
    const historyForCall = buildHistoryForCall(session.messages);
    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      createdAt: Date.now(),
      ...(attachments.length > 0 ? { attachments } : {}),
    };
    const isFirstMessage = session.messages.length === 0;

    setSessions((prev) =>
      prev.map((s) =>
        s.id === sessionId
          ? {
              ...s,
              title: isFirstMessage
                ? deriveTitle(text || attachments[0].name)
                : s.title,
              messages: [...s.messages, userMessage],
              ...(queued ? { queued: null } : { draft: "", attachments: [] }),
              // Düzeltilmiş soru gönderildi: artık geri alınacak bir düzenleme
              // yok. Şerit burada silinmeseydi, kesilen kuyruğu yeni cevabın
              // ARDINA yapıştıran bir düğme olarak kalırdı.
              editUndo: null,
            }
          : s,
      ),
    );

    // Bekleyen bir düzenleme varsa (`editUndo`) dallandırma ŞİMDİ kesinleşiyor:
    // ajanın hafızası da o mesaja kadar geri sarılıyor, yoksa kesme yalnızca
    // bizim listemizde olur ve ajan hem eski hem düzeltilmiş soruyu görürdü.
    //
    // Sıfırlama KALEME BASILDIĞINDA DEĞİL BURADA: kalemde yapıldığında
    // düzenlemeden vazgeçen kullanıcı (geri al) da bedeli ödüyordu — axet-code
    // oturumu kapanmış, o oturumdaki ARAÇ SONUÇLARI gitmiş oluyordu. Kalıcı
    // oturum mimarisinin var olma sebebi tam olarak o sonuçları korumak
    // (bkz. axetHeadless.ts). Yukarı ok da artık düzenlemeyi
    // tek tuşa indirdiği için bu yanlışlıkla çok kolay tetiklenir hâle
    // gelmişti.
    if (session.editUndo)
      await window.api.resetChatHistory(sessionId).catch(() => false);
    await runPrompt(
      sessionId,
      promptWithAttachments(text, attachments),
      historyForCall,
      session.model,
      session.cwd,
      session.projectId,
      session.agent ?? null,
    );
  }, [runPrompt]);

  const handleSend = useCallback(async () => {
    if (!activeId) return handleSendNew();
    const session = sessions.find((s) => s.id === activeId);
    if (!session) return;
    if (session.pending) {
      // Cevap sürerken Enter mesajı SIRAYA koyuyor; tur başarıyla bitince
      // kendiliğinden gidiyor (bkz. `runPrompt` sonu ve aşağıdaki efekt).
      if (!session.draft.trim() && session.attachments.length === 0) return;
      // Tur SAP yazma onayını bekliyorsa (ya da birazdan bekleyecekse) onay
      // sonrası otomatik "devam et" gitmesin: kullanıcının yeni mesajı esas.
      if (session.requestId) window.api.releaseChatApprovalWait?.(session.requestId)?.catch(() => {});
      setSessions((prev) =>
        prev.map((s) =>
          s.id === activeId
            ? {
                ...s,
                queued: enqueuePrompt(s.queued, s.draft, s.attachments),
                draft: "",
                attachments: [],
              }
            : s,
        ),
      );
      return;
    }
    await sendTurn(session);
  }, [activeId, handleSendNew, sendTurn, sessions]);

  // Tur bitti: sırada mesaj varsa gönder. `runPrompt` işaretliyor, gönderim
  // burada — yeni durum (`pending: false`, cevap listede) çizildikten sonra,
  // yoksa geçmiş az önce gelen cevabı içermezdi.
  useEffect(() => {
    for (const id of [...flushQueueRef.current]) {
      const session = sessions.find((s) => s.id === id);
      if (session?.pending) continue;
      flushQueueRef.current.delete(id);
      if (session?.queued) void sendTurn(session, session.queued);
    }
  }, [sessions, sendTurn]);

  // Sıradaki mesajı kutuya geri al (değiştirmek için) ya da tamamen at.
  const handleUnqueue = useCallback(() => {
    if (!activeId) return;
    setSessions((prev) =>
      prev.map((s) =>
        s.id === activeId && s.queued
          ? { ...s, ...mergeQueuedIntoDraft(s.draft, s.attachments, s.queued), queued: null }
          : s,
      ),
    );
  }, [activeId]);

  const handleDropQueued = useCallback(() => {
    if (!activeId) return;
    setSessions((prev) => prev.map((s) => (s.id === activeId ? { ...s, queued: null } : s)));
  }, [activeId]);

  // Sıradakini HEMEN gönder: mevcut tur Durdur ile aynı yoldan kesiliyor
  // (axet-code süreci öldürülüyor; yarım araç çağrısı kaldıysa sonraki tur
  // yeni oturumu geçmişle tohumluyor, bkz. axetChat.ts `resumableSession`).
  // Tur bitince `runPrompt` bayrağı görüp sıradakini kutuya geri koymuyor ve
  // kuyruk efekti onu gönderiyor.
  const handleSendQueuedNow = useCallback(() => {
    const session = sessions.find((s) => s.id === activeId);
    if (!session?.queued || !session.pending || !session.requestId) return;
    sendNowRef.current.add(session.id);
    window.api.cancelChatMessage(session.requestId).catch(() => {});
  }, [activeId, sessions]);

  // Gönderilmiş bir kullanıcı mesajını düzenle: metni composer'a geri koy ve
  // sohbeti O MESAJDAN İTİBAREN kes. Sonrasındaki cevap(lar) düzeltilmiş
  // soruya ait olmadığı için bağlamda tutulmaları yanlış olurdu — üç referans
  // arayüz de aynı şeyi yapıyor.
  //
  // Kesilen kuyruk artık GERİ ALINABİLİR (`editUndo`): kesme kalıcıydı ve
  // uyarısızdı, yani yanlış mesajın kalemine basmak yarım sohbeti siliyordu.
  //
  // Ajanın hafızası da geri sarılıyor — ama BURADA DEĞİL, düzeltilmiş mesaj
  // gerçekten gönderildiğinde (`handleSend`). Kesme yalnızca bizim listemizde
  // kalsaydı arkadaki axet-code oturumu tüm geçmişi hatırlamaya devam eder,
  // ajan hem eski hem düzeltilmiş soruyu görürdü; yani dallandırma sadece
  // ekranda olurdu. Sıfırlamayı gönderime ertelemenin sebebi, vazgeçmenin
  // bedava olması: buradan sıfırlansaydı kalemine basıp fikrini değiştiren
  // kullanıcı da oturumdaki araç sonuçlarını kaybederdi.
  const handleEditMessage = useCallback(
    (messageId: string, content: string) => {
      if (!activeId) return;
      setSessions((prev) =>
        prev.map((s) => {
          if (s.id !== activeId) return s;
          const idx = s.messages.findIndex((m) => m.id === messageId);
          if (idx < 0) return s;
          return {
            ...s,
            messages: s.messages.slice(0, idx),
            editUndo: {
              messages: s.messages.slice(idx),
              draft: s.draft,
              attachments: s.attachments,
            },
            draft: content,
            // Ekler de composer'a geri geliyor: düzenlenen mesaj bir görselle
            // gönderildiyse, düzeltilmiş hâlinin o görseli kaybetmesi
            // kullanıcının istediği şey değil.
            attachments: s.messages[idx].attachments ?? [],
            updatedAt: Date.now(),
          };
        }),
      );
      requestAnimationFrame(() => {
        const el = textareaRef.current;
        if (!el) return;
        el.focus();
        // İmleç sona: kullanıcı çoğunlukla eklemek/düzeltmek için giriyor,
        // metni baştan seçili bulup yanlışlıkla silmesin.
        el.setSelectionRange(el.value.length, el.value.length);
      });
    },
    [activeId],
  );

  // Düzenlemeyi geri al: kesilen kuyruk ve composer'ın eski hâli birlikte
  // dönüyor. Ayrı ayrı dönselerdi, düzenlenmek üzere kutuya konan metin
  // kutuda kalır ve aynı mesaj iki yerde görünürdü.
  //
  // Ajanın hafızasına DOKUNULMAMIŞ oluyor: sıfırlama gönderime ertelendiği
  // için (bkz. `handleSend`) buraya gelen kullanıcı hiçbir şey kaybetmiyor —
  // axet-code oturumu, içindeki araç sonuçlarıyla birlikte olduğu gibi duruyor.
  const handleUndoEdit = useCallback(() => {
    if (!activeId) return;
    setSessions((prev) =>
      prev.map((s) => {
        if (s.id !== activeId || !s.editUndo) return s;
        return {
          ...s,
          messages: [...s.messages, ...s.editUndo.messages],
          draft: s.editUndo.draft,
          attachments: s.editUndo.attachments,
          editUndo: null,
          updatedAt: Date.now(),
        };
      }),
    );
  }, [activeId]);

  // Son cevabı at, AYNI istemi yeniden çalıştır.
  //
  // Ajanın hafızası da geri sarılıyor (bağ düşüyor, yeni oturum geçmişle
  // tohumlanıyor). Oturum `--resume` edildiği için bu şart: sarılmazsa ajan
  // az önceki cevabını hatırlıyor ve "yeniden üret" bir tekrar değil, kendi
  // cevabının üstüne konuşma oluyor — kullanıcının istediği şeyin tersi.
  const handleRegenerateSession = useCallback(async (targetId: string | null) => {
    if (!targetId) return;
    const session = sessions.find((s) => s.id === targetId);
    if (!session || session.pending) return;
    const msgs = session.messages;
    const lastIndex = msgs.length - 1;
    if (lastIndex < 0 || msgs[lastIndex].role !== "assistant") return;
    // Cevaptan geriye doğru en yakın kullanıcı mesajı = yeniden çalıştırılacak istem.
    let userIndex = lastIndex - 1;
    while (userIndex >= 0 && msgs[userIndex].role !== "user") userIndex -= 1;
    if (userIndex < 0) return;

    const prompt = promptWithAttachments(
      msgs[userIndex].content,
      msgs[userIndex].attachments ?? [],
    );
    const historyForCall = buildHistoryForCall(msgs.slice(0, userIndex));

    setSessions((prev) =>
      prev.map((s) =>
        s.id === targetId ? { ...s, messages: msgs.slice(0, lastIndex) } : s,
      ),
    );
    // BEKLENİYOR ama beklediği şey sıfırlamanın BİTMESİ değil, BAŞLAMASI:
    // sıfırlama IPC'si gönderim IPC'sinden önce gitmeli, yoksa yeni mesaj
    // eski oturuma gidip tarih de silinmemiş olurdu.
    await window.api.resetChatHistory(targetId).catch(() => false);
    await runPrompt(
      targetId,
      prompt,
      historyForCall,
      session.model,
      session.cwd,
      session.projectId,
      session.agent ?? null,
    );
  }, [runPrompt, sessions]);
  const handleRegenerate = useCallback(() => handleRegenerateSession(activeId), [activeId, handleRegenerateSession]);

  // Yarıda kalmış son cevabı KALDIĞI YERDEN sürdür (bkz. `interrupted`).
  //
  // `handleRegenerate`'in tersi: orada üretilmiş metin atılıyor, burada
  // korunuyor. Kullanıcı uygulamayı cevap üretilirken kapattığında
  // `axet-code run` süreci de ölüyor, ya da tur bir araçtan sonra hatayla
  // düşüyor; tur kendiliğinden devam edemiyor (axetChatRecovery yalnızca
  // o ana kadarki metni geri getirebiliyor). Sürdürmenin tek yolu yeni bir
  // tur — ama ajanın yarım metni görmesi şartıyla.
  const handleContinueSession = useCallback(async (sessionId: string | null) => {
    if (!sessionId) return;
    const session = sessions.find((s) => s.id === sessionId);
    if (!session || session.pending) return;
    const msgs = session.messages;
    const last = msgs.length > 0 ? msgs[msgs.length - 1] : null;
    // Yalnızca SON mesaj sürdürülüyor; ChatSessionPane düğmeyi zaten sadece
    // orada çiziyor, bu ikinci kapı IPC gecikmesine karşı.
    if (!last || last.role !== "assistant" || !last.interrupted || last.error)
      return;
    const targetMsgId = last.id;

    // Geçmişe YARIM CEVAP DA giriyor (`slice` son mesajı kesmiyor): ajan neyi
    // yazdığını görmeden "kaldığın yerden devam et" anlamsız bir istem olurdu.
    const historyForCall = buildHistoryForCall(msgs);

    await runPrompt(
      sessionId,
      t("axetCodeHome.continuePrompt"),
      historyForCall,
      session.model,
      session.cwd,
      session.projectId,
      session.agent ?? null,
    );

    // İki balon tek balona indiriliyor: kullanıcı açısından bu BİR cevap, ikiye
    // bölünmüş olması bizim kaza eserimiz. Devam üretilemediyse (hata/iptal/boş)
    // dokunulmuyor — yarım cevap uyarısıyla birlikte olduğu gibi kalsın ki
    // düğme yeniden denenebilir olsun.
    setSessions((prev) =>
      prev.map((s) => {
        if (s.id !== sessionId) return s;
        const tail =
          s.messages.length > 0 ? s.messages[s.messages.length - 1] : null;
        if (
          !tail ||
          tail.id === targetMsgId ||
          tail.role !== "assistant" ||
          tail.error
        )
          return s;
        const extra = tail.content.trim();
        if (!extra) return s;
        // Araç dökümleri de birleşiyor. Boşsa alan HİÇ eklenmiyor: geçmiş
        // dosyası boş dizilerle şişmesin (bkz. `runPrompt` içindeki aynı kural).
        const mergeSteps = (m: ChatMessage) => {
          const steps = [...(m.steps ?? []), ...(tail.steps ?? [])];
          return steps.length > 0 ? { steps } : {};
        };
        return {
          ...s,
          messages: s.messages
            .filter((m) => m.id !== tail.id)
            .map((m) =>
              m.id === targetMsgId
                ? {
                    ...m,
                    content: `${m.content.trimEnd()}\n\n${extra}`,
                    // Artık yarım değil: uyarı da düğme de kalkıyor.
                    interrupted: false,
                    haltReason: undefined,
                    ...mergeSteps(m),
                  }
                : m,
            ),
          updatedAt: Date.now(),
        };
      }),
    );
  }, [runPrompt, sessions, t]);
  const handleContinue = useCallback(() => handleContinueSession(activeId), [activeId, handleContinueSession]);

  // --- 429 sonrası otomatik deneme (kararlilik-2 R4, bkz. chatRateRetry.ts) ---
  // Zincir: son başarılı turdan beri gönderilen otomatik deneme sayısı. Bir
  // mesaja yalnızca bir kez karar veriliyor (`rateHandledRef`); kullanıcı yeni
  // mesaj yazarsa ya da tur başlarsa bekleyen deneme iptal ediliyor.
  const [rateRetry, setRateRetry] = useState<Record<string, ChatRateRetryState>>({});
  const rateAttemptsRef = useRef(new Map<string, number>());
  const rateHandledRef = useRef(new Map<string, string>());
  const rateTimersRef = useRef(new Map<string, { msgId: string; timer: ReturnType<typeof setTimeout> }>());
  const regenerateRef = useRef(handleRegenerateSession);
  regenerateRef.current = handleRegenerateSession;
  const continueRef = useRef(handleContinueSession);
  continueRef.current = handleContinueSession;
  const rateAuto = config?.agentAutoRetry ?? true;
  const rateMax = normalizeRetryMax(config?.agentRetryMax);

  const dropRateRetry = useCallback((sessionId: string) => {
    const pendingTimer = rateTimersRef.current.get(sessionId);
    if (pendingTimer) clearTimeout(pendingTimer.timer);
    rateTimersRef.current.delete(sessionId);
    setRateRetry((prev) => {
      if (!(sessionId in prev)) return prev;
      const next = { ...prev };
      delete next[sessionId];
      return next;
    });
  }, []);

  useEffect(() => {
    for (const s of sessions) {
      const last = s.messages.length > 0 ? s.messages[s.messages.length - 1] : null;
      const scheduled = rateTimersRef.current.get(s.id);
      if (scheduled && (s.pending || !last || last.id !== scheduled.msgId)) dropRateRetry(s.id);
      if (s.pending || !last) continue;
      const kind = rateLimitedTurn(last);
      if (!kind) {
        // Zincir başarılı (ya da 429 dışı) bir turla bitti.
        rateAttemptsRef.current.delete(s.id);
        if (rateRetry[s.id]?.exhausted) dropRateRetry(s.id);
        continue;
      }
      if (rateHandledRef.current.get(s.id) === last.id) continue;
      if (!rateFreshRef.current.delete(s.id)) continue;
      rateHandledRef.current.set(s.id, last.id);
      const attempts = rateAttemptsRef.current.get(s.id) ?? 0;
      const plan = planRateRetry(last, attempts, { auto: rateAuto, max: rateMax });
      if (!plan) {
        if (rateAuto && attempts > 0) setRateRetry((prev) => ({ ...prev, [s.id]: { attempt: attempts, max: rateMax, at: 0, exhausted: true } }));
        continue;
      }
      const sessionId = s.id;
      const timer = setTimeout(() => {
        rateTimersRef.current.delete(sessionId);
        rateAttemptsRef.current.set(sessionId, plan.attempt);
        setRateRetry((prev) => {
          const next = { ...prev };
          delete next[sessionId];
          return next;
        });
        void (plan.kind === "continue" ? continueRef.current(sessionId) : regenerateRef.current(sessionId));
      }, plan.delayMs);
      rateTimersRef.current.set(sessionId, { msgId: last.id, timer });
      setRateRetry((prev) => ({ ...prev, [sessionId]: { attempt: plan.attempt, max: rateMax, at: Date.now() + plan.delayMs } }));
    }
  }, [sessions, rateAuto, rateMax, dropRateRetry, rateRetry]);

  // Ekran kapanırken bekleyen zamanlayıcılar kalmasın.
  useEffect(() => {
    const timers = rateTimersRef.current;
    return () => {
      for (const { timer } of timers.values()) clearTimeout(timer);
      timers.clear();
    };
  }, []);

  // --- Asılı kalan tur (kararlilik-2 R8c, bkz. chatStall.ts) ---
  // Üst süre: 30 dk belirtisiz tur kendiliğinden durduruluyor. Durdurma Durdur
  // düğmesiyle aynı yoldan (axet-code süreci öldürülüyor); sonuç `runPrompt`'ta
  // "takıldı" notuyla yazılıyor.
  useEffect(() => {
    for (const s of sessions) {
      if (!s.pending || !s.requestId || stallStopRef.current.has(s.id)) continue;
      if (stallAction(s.activity, s.stalledMinutes) !== "autoStop") continue;
      stallStopRef.current.set(s.id, s.stalledMinutes);
      window.api.cancelChatMessage(s.requestId).catch(() => {});
    }
    // "Durdur ve yeniden dene": tur kapandı, sürdür.
    for (const id of [...stallRetryRef.current]) {
      const s = sessions.find((x) => x.id === id);
      if (!s) {
        stallRetryRef.current.delete(id);
        continue;
      }
      if (s.pending) continue;
      stallRetryRef.current.delete(id);
      const last = s.messages.length > 0 ? s.messages[s.messages.length - 1] : null;
      if (last?.role !== "assistant" || (!last.interrupted && !last.error)) continue;
      void (last.interrupted && !last.error ? continueRef.current(id) : regenerateRef.current(id));
    }
  }, [sessions]);

  const handleStallRetry = useCallback(() => {
    const s = sessions.find((x) => x.id === activeId);
    if (!s?.pending || !s.requestId) return;
    stallStopRef.current.set(s.id, s.stalledMinutes);
    stallRetryRef.current.add(s.id);
    window.api.cancelChatMessage(s.requestId).catch(() => {});
  }, [activeId, sessions]);

  const handleCancelRateRetry = useCallback(() => {
    if (!activeId) return;
    dropRateRetry(activeId);
  }, [activeId, dropRateRetry]);

  const handleCancel = useCallback(() => {
    if (!activeSession?.requestId) return;
    window.api.cancelChatMessage(activeSession.requestId).catch(() => {});
  }, [activeSession]);

  // Ajanın sorduğu sorunun cevabı. Kartı hemen kaldırıyoruz: cevap aynı
  // oturuma YENİ bir `axet-code run --resume` olarak gidiyor ve renderer için
  // tur devam ediyor — açık kalan bir kart ölü bir düğme olurdu.
  // Ana süreç de kendi tarafında aynı korumayı yapıyor
  // (bkz. axetChat.ts `answerChatQuestion`).
  const handleAnswerQuestion = useCallback(
    (index: number | number[], customText?: string) => {
      const requestId = activeSession?.requestId;
      if (!requestId) return;
      setSessions((prev) =>
        prev.map((s) =>
          s.id === activeSession.id ? { ...s, pendingAsk: null } : s,
        ),
      );
      window.api
        .answerChatQuestion(requestId, index, customText)
        .catch(() => {});
    },
    [activeSession],
  );

  // Ekleri taslağa iliştir. Eskiden dosya YOLU taslak metnine yazılıyordu;
  // artık ayrı bir alanda duruyorlar (kullanıcı geri bildirimi, 2026-09-02:
  // *"yolu gitmesin, chatte yukarıda gözüksün"*).
  //
  // Aynı dosya iki kez eklenmiyor: aynı görseli iki kez sürüklemek kolay ve
  // sonucu, prompt'a iki kez yazılan bir yol olurdu.
  const addAttachments = useCallback((sessionId: string, paths: string[]) => {
    if (paths.length === 0) return;
    const merge = (existing: ChatAttachment[]): ChatAttachment[] => {
      const known = new Set(existing.map((a) => a.path));
      return [
        ...existing,
        ...toAttachments(paths.filter((p) => !known.has(p))),
      ];
    };
    if (sessionId === NEW_SESSION_ID) {
      setNewAttachments(merge);
      return;
    }
    setSessions((prev) =>
      prev.map((s) =>
        s.id === sessionId ? { ...s, attachments: merge(s.attachments) } : s,
      ),
    );
  }, []);

  const removeAttachment = useCallback(
    (sessionId: string, attachmentId: string) => {
      if (sessionId === NEW_SESSION_ID) {
        setNewAttachments((prev) => prev.filter((a) => a.id !== attachmentId));
        return;
      }
      setSessions((prev) =>
        prev.map((s) =>
          s.id === sessionId
            ? {
                ...s,
                attachments: s.attachments.filter((a) => a.id !== attachmentId),
              }
            : s,
        ),
      );
    },
    [],
  );

  const handleAttachFiles = useCallback(async () => {
    setAttaching(true);
    try {
      const paths = await window.api.pickFiles();
      if (paths.length === 0) return;
      addAttachments(activeId ?? NEW_SESSION_ID, paths);
      requestAnimationFrame(() => textareaRef.current?.focus());
    } catch (err) {
      pushToast(
        "error",
        t("axetCodeHome.attachFailed", { message: (err as Error).message }),
      );
    } finally {
      setAttaching(false);
    }
  }, [activeId, addAttachments, pushToast, t]);

  const handleDraftChange = useCallback(
    (value: string) => {
      if (!activeId) {
        setNewDraft(value);
        return;
      }
      setSessions((prev) =>
        prev.map((s) => (s.id === activeId ? { ...s, draft: value } : s)),
      );
    },
    [activeId],
  );

  // Sistem paneli → chat composer köprüsü.
  // MonitorPanel / ExplorerPanel "Sohbette incele / açıkla" düğmesi özel olay
  // fırlatır; burada dinleyerek taslağı güncelleriz (göndermez).
  useEffect(() => {
    const handler = (e: Event) => {
      const text = (e as CustomEvent<{ text: string }>).detail?.text;
      if (typeof text === "string" && text) handleDraftChange(text);
    };
    window.addEventListener("axet:system-draft", handler);
    return () => window.removeEventListener("axet:system-draft", handler);
  }, [handleDraftChange]);

  // Gerçek akış aboneliği. Main process cevabı ÜRETİLDİKÇE `axetChat:chunk`
  // push ediyor (bkz. axetChat.ts / main/index.ts); burada ilgili sohbeti
  // `requestId` ile bulup son asistan mesajına ekliyoruz. İlk parça geldiğinde
  // akan mesaj daha yoksa oluşturuluyor.
  //
  // Abonelik BİR KEZ kuruluyor (bağımlılık listesi boş) ve state'e sadece
  // fonksiyonel `setSessions` ile dokunuyor — aksi hâlde her sohbet
  // değişikliğinde listener söküp takmak gerekirdi ve iki abonelik arasına
  // düşen parçalar kaybolabilirdi.
  // Kuyruğu ekrana akıtan tik.
  //
  // NEDEN KUYRUK VAR: axet-code cevabı veritabanına LOKMA LOKMA yazıyor.
  // Yoklama aralığını 250 ms'den 90 ms'ye indirmek metnin geliş ritmini
  // değiştirmedi (2026-09-05) — darboğaz bizim okumamız değil, satırın
  // kaynağa yazılma anı. Gelen parça doğrudan ekrana basılınca cevap yüzlerce
  // karakterlik bloklar hâlinde zıplayarak beliriyordu (kullanıcı: *"cevap
  // mesajını böyle kasarak yazıyor, seri şekilde yazması lazım"*).
  //
  // Pay her tikte kuyruğun SABİT BİR ORANI (1/6): kuyruk büyüdükçe hız da
  // büyüyor, yani büyük bir lokma geldiğinde geride kalmıyor — kuyruk her
  // zaman ~6 tikte (≈200 ms) eriyor. Sabit "n karakter/tik" olsaydı hızlı
  // cevaplarda gecikme birikirdi.
  //
  // Kare hızı bilinçli olarak 30/sn: `renderMarkdownLite` ölçümde 7,5 KB'lık
  // bir cevap için 1,07 ms (2026-09-05) ve `ChatBubble` memo'lu olduğu için
  // tik başına yalnızca AKAN balon yeniden çiziliyor.
  const drainStreams = useCallback(() => {
    const q = streamQueue.current;
    if (q.size === 0) {
      if (streamTimer.current !== null)
        window.clearInterval(streamTimer.current);
      streamTimer.current = null;
      return;
    }
    // Önce bu tikte basılacak paylar hesaplanıyor, sonra TEK bir state
    // güncellemesiyle uygulanıyor.
    const slice = new Map<string, string>();
    for (const [requestId, pending] of q) {
      const take = Math.max(3, Math.ceil(pending.length / STREAM_DRAIN_TICKS));
      slice.set(requestId, pending.slice(0, take));
      const rest = pending.slice(take);
      if (rest) q.set(requestId, rest);
      else q.delete(requestId);
    }
    setSessions((prev) =>
      prev.map((s) => {
        const text = s.requestId ? slice.get(s.requestId) : undefined;
        if (!text) return s;
        const last =
          s.messages.length > 0 ? s.messages[s.messages.length - 1] : null;
        if (last?.streaming === true) {
          return {
            ...s,
            messages: s.messages.map((m) =>
              m.id === last.id ? { ...m, content: m.content + text } : m,
            ),
          };
        }
        const streamingMessage: ChatMessage = {
          id: crypto.randomUUID(),
          role: "assistant",
          content: text,
          createdAt: Date.now(),
          streaming: true,
        };
        return { ...s, messages: [...s.messages, streamingMessage] };
      }),
    );
  }, []);

  useEffect(() => {
    return window.api.onChatChunk((requestId, text) => {
      if (!text) return;
      const q = streamQueue.current;
      q.set(requestId, (q.get(requestId) ?? "") + text);
      if (streamTimer.current === null) {
        streamTimer.current = window.setInterval(drainStreams, STREAM_TICK_MS);
      }
    });
  }, [drainStreams]);

  // Bileşen sökülürse zamanlayıcı arkada dönmesin.
  useEffect(() => {
    return () => {
      if (streamTimer.current !== null)
        window.clearInterval(streamTimer.current);
      streamTimer.current = null;
      streamQueue.current.clear();
    };
  }, []);

  // Alt sürecin aşama bildirimleri. Cevap beklenirken arayüzde yalnızca yanıp
  // sönen çubuklar vardı ve hiçbir şey söylemiyorlardı (kullanıcı bildirimi,
  // 2026-09-04). Kaynak `axet-code run -v`'nin canlı stderr'i (bkz.
  // axetChat.ts). Akış aboneliğiyle aynı desen: bir kez kuruluyor, state'e
  // yalnızca fonksiyonel `setSessions` ile dokunuyor.
  useEffect(() => {
    return window.api.onChatActivity((requestId, activity) => {
      setSessions((prev) =>
        // Eşleşme yoksa AYNI dizi döndürülüyor: geç kalmış bir bildirim
        // (istek çoktan bitmiş) boşuna bir render tetiklemesin.
        prev.some((s) => s.requestId === requestId)
          ? prev.map((s) =>
              s.requestId === requestId ? applyActivity(s, activity) : s,
            )
          : prev,
      );
    });
  }, []);

  // Ajanın planı + bağlam doluluğu. Ayrı bir kanal, ayrı bir abonelik: bu
  // olaylar saniyede bir ve yalnızca DEĞİŞTİĞİNDE geliyor (bkz.
  // axetHeadless.ts ilerleme yayını), etkinlik akışına karıştırılsalardı araç
  // dökümünü anlamsız satırlarla doldururlardı.
  // İş B — bildirim tıklandığında ana süreç "chat:open" gönderir.
  // AxetCodeHome her zaman takılı (CSS hidden, değil unmount) olduğu için
  // dinleyici uygulama ömrü boyunca aktif.
  useChatOpen({ onSwitchToChat, setActiveId });

  useEffect(() => {
    return window.api.onChatProgress((requestId, progress) => {
      setSessions((prev) =>
        prev.some((s) => s.requestId === requestId)
          ? prev.map((s) =>
              s.requestId === requestId
                ? {
                    ...s,
                    todos: progress.todos,
                    contextTokens: progress.contextTokens,
                    contextLimit: progress.contextLimit,
                  }
                : s,
            )
          : prev,
      );
    });
  }, []);

  // --- Isıtma (İş 1, 2026-10-16) ---
  // `axet-code run` istem gelmeden açılış işini yapıyor (güncelleme denetimi,
  // yetenek eşitleme, bağlayıcı kurulumu); süreç önceden açılıp stdin'de
  // bekletilince ilk cevap ~1 sn (bağlayıcısız) / ~4 sn (bağlayıcılı) erken
  // geliyor. Havuz ve kurallar ana süreçte (axetPrewarm.ts); anahtar tutmazsa
  // gönderim kendi sürecini açıyor, yani buradaki her çağrı ateşle-unut.
  //
  // Hedef bir REF'te, efektlerin bağımlılık listesinde DEĞİL: `sessions` akan
  // bir cevapta saniyede onlarca kez değişiyor ve efekti her seferinde söküp
  // takmak debounce sayacını sürekli sıfırlardı. Yeni sohbette kimlik önceden
  // üretilmiş `newChatIdRef`: ilk mesaj aynı kimlikle gidiyor ve ısıtmadan
  // faydalanıyor.
  const prewarmTargetRef = useRef<{
    cwd: string;
    model: AxetModelEntry | null;
    agent: string | null;
    chatId: string;
    messages: ChatMessage[];
    projectId: string | null;
  }>({ cwd: "", model: null, agent: null, chatId: "", messages: [], projectId: null });
  const activeDraft = activeId
    ? (sessions.find((s) => s.id === activeId)?.draft ?? "")
    : newDraft;
  useEffect(() => {
    const session = activeId ? (sessions.find((s) => s.id === activeId) ?? null) : null;
    prewarmTargetRef.current = {
      // runPrompt ile aynı klasör kuralı: sohbetin klasörü yoksa çalışma alanı.
      cwd: (session ? session.cwd : (effectiveNewBinding?.cwd ?? null)) || config?.axetWorkspaceDir || "",
      model: session ? session.model : defaultModel,
      agent: session ? (session.agent ?? null) : newAgent,
      chatId: session ? session.id : newChatIdRef.current,
      // Yeni sohbet geçmişsiz gidiyor (handleSendNew); karşılama balonu sayılmaz.
      messages: session ? session.messages : [],
      projectId: session ? session.projectId : newProjectId,
    };
  });

  const firePrewarm = useCallback((draft: string) => {
    const { cwd, model, agent, chatId, messages, projectId } = prewarmTargetRef.current;
    if (!chatId) return;
    try {
      // Bağlayıcı kararı gönderimdekiyle aynı metinden çıksın: proje talimatı
      // ve kart bağlamı dahil taslak + geçmişin son iki mesajı.
      const prewarmProject = projects.find((p) => p.id === projectId) ?? null;
      const text = withProjectCardContext(
        withProjectInstructions(draft, prewarmProject),
        prewarmProject,
      );
      const history = buildHistoryForCall(messages).slice(-2);
      window.api.prewarmChat(chatId, cwd, model, text, history, agent).catch(() => {});
    } catch {
      // ısıtma bir iyileştirme; gönderim yolunu etkilemez
    }
  }, [projects]);

  useEffect(() => {
    // Boş taslak: açılış ısıtması (aşağıda) zaten çalışıyor.
    if (!activeDraft.trim()) return;
    const timer = setTimeout(() => firePrewarm(activeDraft), PREWARM_DEBOUNCE_MS);
    return () => clearTimeout(timer);
    // firePrewarm BİLEREK yok: proje listesi değişince sayaç sıfırlanmasın.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeDraft]);

  // Sohbet AÇILINCA da ısıt — yazmaya başlanmasını bekleme. Gecikme debounce'tan
  // uzun: sohbetler arasında hızlı gezinmek her uğranan sohbet için süreç açmasın.
  // Yeni sohbet ekranında bağlam (SAP sistemi ya da klasör) ŞART: uygulamayı
  // hiçbir yere bağlanmadan açmak süreç açmıyor.
  const prewarmOpenKey = activeId ?? (effectiveNewBinding?.cwd ? `yeni:${effectiveNewBinding.cwd}` : "");
  useEffect(() => {
    if (!prewarmOpenKey) return;
    const timer = setTimeout(() => firePrewarm(activeDraft), CHAT_OPEN_PREWARM_MS);
    return () => clearTimeout(timer);
    // activeDraft BİLEREK yok: taslağa tepki vermek yukarıdaki efektin işi.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prewarmOpenKey]);

  // Ajan değişince önceden açık süreç yanlış ajanla bekliyor: doğru ajanla
  // yeniden hazırla (havuz anahtarı tutmayanı kendisi kapatıyor). İlk çizimde değil.
  const activeAgent = activeId ? (sessions.find((s) => s.id === activeId)?.agent ?? null) : newAgent;
  const agentPrewarmSeen = useRef(false);
  useEffect(() => {
    if (!agentPrewarmSeen.current) {
      agentPrewarmSeen.current = true;
      return;
    }
    if (!prewarmOpenKey) return;
    const timer = setTimeout(() => firePrewarm(activeDraft), PREWARM_DEBOUNCE_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeAgent]);

  // Ajan listesi (`agent list --json`, ana süreçte 10 dk önbellekli) ve
  // axet-code'un varsayılan ajanının adı (yapılandırmadan, yalnız okuma).
  const agentCwd =
    (activeId ? sessions.find((s) => s.id === activeId)?.cwd : effectiveNewBinding?.cwd) || config?.axetWorkspaceDir || "";
  const refreshAgents = useCallback(() => {
    try {
      window.api.axetAgents?.(agentCwd)?.then((list) => setAgentList(Array.isArray(list) ? list : [])).catch(() => {});
      window.api.axetDefaultAgent?.()?.then((name) => setDefaultAgentName(typeof name === "string" ? name : null)).catch(() => {});
    } catch {
      // seçici bilgisiz kalır; tur yine çalışır
    }
  }, [agentCwd]);
  useEffect(() => {
    refreshAgents();
  }, [refreshAgents]);

  // axet-code'un güncelleme duyurusu. Değer her turun stderr'inden okunup
  // axetCodeLatestSeen'e kalıcı olarak yazılıyor (bkz. axetCodeVersion.ts
  // `persistUpdateSeen`), yani uygulama daha hiç oturum açmamışken de dolu
  // olabiliyor.
  //
  // DUYURU GELENE KADAR yokluyor, sonra duruyor. Tek seferlik sorma yetmiyordu:
  // pankartı ancak bir axet-code oturumu açılınca görüyoruz, oysa bu ekran ondan
  // çok önce kuruluyor. İlk kurulumda config boş olduğu için uyarı hiç
  // görünmüyor, ancak uygulama bir dahaki açılışta çıkıyordu — kullanıcı da
  // haklı olarak *"mesajı göremiyorum"* dedi (2026-09-07).
  //
  // Yoklama BEDAVA: duyuru yokken `axetUpdateAvailable` config'i okuyup dönüyor,
  // hiçbir süreç açmıyor. Duyuru bulunduğu an aralık iptal ediliyor.
  const [axetUpdate, setAxetUpdate] = useState<AxetUpdateInfo | null>(null);
  useEffect(() => {
    if (axetUpdate) return;
    let done = false;
    const ask = () => {
      window.api
        .axetUpdateAvailable()
        .then((found) => {
          if (!done) setAxetUpdate(found);
        })
        .catch(() => {});
    };
    ask();
    const timer = setInterval(ask, AXET_UPDATE_POLL_MS);
    return () => {
      done = true;
      clearInterval(timer);
    };
  }, [axetUpdate]);

  // Havuzdan bu turun üç kartı. Bağımlılıklar bilerek dar: kullanıcı "yeni
  // sohbet"e basmadıkça (tohum) ya da bağlam gerçekten değişmedikçe (SAP
  // sistemi bağlandı / bir uygulama bağlandı) kartlar yerinde duruyor.
  const hasSapContext = recentEntries.length > 0;
  const hasConnectorContext = Object.values(
    config?.connectorEnabled ?? {},
  ).some(Boolean);
  const suggestionKeys = useMemo(() => {
    const eligible = SUGGESTION_POOL.filter(({ scope }) => {
      if (scope === "sap") return hasSapContext;
      if (scope === "connector") return hasConnectorContext;
      return true;
    });
    return seededShuffle(eligible, suggestionSeed)
      .slice(0, SUGGESTION_COUNT)
      .map(({ key }) => key);
  }, [hasConnectorContext, hasSapContext, suggestionSeed]);

  // Rol bazlı hazır istemler (İş 3 — 2026-10-17).
  // Çipler role göre hesaplanır; i18n metni yeni sohbet anında çözülür.
  const roleChips = useMemo(() => {
    const chips = getRoleChips(config?.skillProfile ?? null);
    return chips.map((c) => ({
      key: c.key,
      text: t(c.key as Parameters<typeof t>[0]),
      needsSap: c.needsSap
    }));
  }, [config?.skillProfile, t]);

  // Yeni sohbet için gerçek bir SAP bağlamı var mı?
  // activeSap !== null → bağlı sistem var → SAP araçları kullanılabilir.
  // effectiveNewBinding !== null yeterli değil: bir klasör seçimi de
  // newBinding kurar ama SAP bağlantısı olmayabilir (bkz. workDirRequest).
  const newSessionHasSap = activeSap !== null;

  // Rol çipi tıklandığında taslağa yazar (doluysa sonuna ekler).
  // Taslak boş değilse ve boşlukla bitmiyorsa önce boşluk eklenir (#8).
  const handleRoleChipClick = useCallback((text: string) => {
    const next = appendChipText(newDraft, text);
    handleDraftChange(next);
    // Küçük gecikme: state güncellemesi render'a düştükten sonra textarea'yı
    // odakla ve imleci sona taşı (#6).
    requestAnimationFrame(() => {
      const ta = textareaRef.current;
      if (!ta) return;
      ta.focus();
      ta.setSelectionRange(ta.value.length, ta.value.length);
    });
  }, [newDraft, handleDraftChange]);

  // En son dokunulan sohbet en üstte. Sohbetler artık kalıcı olduğu için
  // ekleme sırası (eskiler üstte) birkaç gün içinde kullanılamaz hâle gelir.
  const orderedSessions = useMemo(() => orderSessions(sessions), [sessions]);

  // Klavye kısayolları. Ctrl+N (yeni sohbet) yukarıda, sohbet İÇİ arama (Ctrl+F)
  // ChatSessionPane'de — buradakiler sohbetler ARASI olanlar.
  //
  // `orderedSessions`'a bağlı olduğu için bilinçli olarak BURADA duruyor,
  // yukarıdaki efektlerin yanında değil: `const` bir liste kendinden önceki bir
  // efektin bağımlılığı olamaz (TDZ) ve tsc bunu YAKALAMIYOR.
  //
  // Esc'in bir metin kutusundayken de çalışması bilinçli: kullanıcının
  // "durdur" demek isteyeceği an, çoğunlukla bir sonraki mesajı yazmaya
  // başladığı andır. Yerel bir Esc anlamı olan yerler (bahis menüsü, soru
  // kartındaki serbest metin) olayı kendileri yutuyor.
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented) return;
      const session = activeId
        ? (sessions.find((s) => s.id === activeId) ?? null)
        : null;
      // Kısayol penceresi artık App.tsx'teki Modal — Escape orada yakalanıyor.
      if (e.key === "Escape" && session?.pending && session.requestId) {
        e.preventDefault();
        window.api.cancelChatMessage(session.requestId).catch(() => {});
        return;
      }
      if (
        (e.ctrlKey || e.metaKey) &&
        (e.key === "ArrowUp" || e.key === "ArrowDown")
      ) {
        if (orderedSessions.length === 0) return;
        e.preventDefault();
        const at = orderedSessions.findIndex((s) => s.id === activeId);
        // Sohbet listesi açıkken (activeId yok) ilk/son sohbete giriliyor.
        const next =
          at < 0
            ? e.key === "ArrowDown"
              ? 0
              : orderedSessions.length - 1
            : (at + (e.key === "ArrowDown" ? 1 : -1) + orderedSessions.length) %
              orderedSessions.length;
        setActiveId(orderedSessions[next].id);
        return;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, activeId, orderedSessions, sessions]);

  const deleteTarget = deleteId
    ? (sessions.find((s) => s.id === deleteId) ?? null)
    : null;
  const projectDialog = projectDialogId
    ? (projects.find((p) => p.id === projectDialogId) ?? null)
    : null;
  const projectCardDialog = projectCardDialogId
    ? (projects.find((p) => p.id === projectCardDialogId) ?? null)
    : null;

  // Sohbete özel klasörü olmayan sohbetlerin kökü/çalışma klasörü.
  const workspaceDir = config?.axetWorkspaceDir ?? "";

  // Boş "yeni sohbet" yüzeyi. Gerçek bir kayıt değil — sadece ChatSessionPane'in
  // beklediği şekle bürünmüş bir taslak, böylece açılış ekranı ile sohbet ekranı
  // AYNI bileşen (ve aynı composer) oluyor.
  const newSessionView = {
    id: NEW_SESSION_ID,
    // Bağlantı karşılaması varsa boş ekran yerine O görünüyor: sisteme yeni
    // bağlanmış birine genel öneri kartları göstermek, elimizdeki tek somut
    // bilgiyi (bağlandık mı, bağlanamadık mı) saklamak demekti.
    messages: (noticeMessage ? [noticeMessage] : []) as ChatMessage[],
    model: defaultModel,
    agent: newAgent,
    draft: newDraft,
    attachments: newAttachments,
    pending: false,
    activity: null,
    activitySteps: [],
    stalledMinutes: 0,
    pendingAsk: null,
    todos: [],
    contextTokens: 0,
    contextLimit: 0,
    editUndo: null,
    queued: null,
  };

  // Performans: yalnız etkin sohbet + şu an akışta olan (en çok 3) mount
  // ediliyor. Önceki tasarım her sohbet için bir ChatSessionPane kuruyordu
  // ve gizlilere display:none uyguluyordu — 50 sohbetle 50 ağır bileşen
  // bellekte asılı kalıyordu. Mount edilmeyen sohbetin yerinde null dönüyor;
  // aktif hâle geldiğinde React onu mount ediyor, state'i temiz başlıyor.
  const mountedSessionIds = useMemo(() => {
    const ids = new Set<string>();
    // Her zaman: etkin sohbet
    if (activeId !== null) ids.add(activeId);
    // Her zaman: şu an akışta olan sohbetler (en çok 3 ile sınırlı)
    let streamCount = 0;
    for (const s of sessions) {
      if (s.pending && streamCount < 3) {
        ids.add(s.id);
        streamCount++;
      }
    }
    return ids;
  }, [activeId, sessions]);

  return (
    <div className="flex min-h-0 flex-1 overflow-hidden">
      <div className="relative min-h-0 min-w-0 flex-1 overflow-hidden bg-app">
        {sessions.map((session) => {
          if (!mountedSessionIds.has(session.id)) return null;
          return <ChatSessionPane
            key={session.id}
            session={session}
            active={active && activeId === session.id}
            models={models}
            modelsLoading={modelsLoading}
            modelsError={modelsError}
            attaching={attaching}

            axetUpdate={axetUpdate}
            registerTextarea={(el) => {
              if (activeId === session.id) textareaRef.current = el;
            }}
            onDraftChange={handleDraftChange}
            onSend={handleSend}
            onCancel={handleCancel}
            onAnswerQuestion={handleAnswerQuestion}
            onSelectModel={handleSelectModel}
            agents={agentList}
            defaultAgent={defaultAgentName}
            onSelectAgent={handleSelectAgent}
            onAgentMenuOpen={refreshAgents}
            onRegenerate={handleRegenerate}
            onContinue={handleContinue}
            onEditMessage={handleEditMessage}
            onUndoEdit={handleUndoEdit}
            onUnqueue={handleUnqueue}
            onDropQueued={handleDropQueued}
            onSendQueuedNow={handleSendQueuedNow}
            rateRetry={rateRetry[session.id] ?? null}
            onCancelRateRetry={handleCancelRateRetry}
            onStallRetry={handleStallRetry}
            onAttachFiles={handleAttachFiles}
            onFilesResolved={(paths) => addAttachments(session.id, paths)}
            onRemoveAttachment={(attachmentId) =>
              removeAttachment(session.id, attachmentId)
            }
            suggestionKeys={suggestionKeys}
            onSuggestionClick={(key) =>
              handleDraftChange(
                t(`axetCodeHome.${key}` as Parameters<typeof t>[0]),
              )
            }
            contextLabel={session.sapLabel}
            contextPath={session.cwd || workspaceDir}
            contextTier={contextTierFor(session.cwd || workspaceDir, activeSystems ?? activeSap)}
            onOpenInstructions={
              session.cwd || workspaceDir
                ? () => setInstructionsCwd(session.cwd || workspaceDir)
                : undefined
            }
            filesPanelOpen={filesPanelOpen}
            onToggleFilesPanel={
              session.cwd || workspaceDir
                ? () => setFilesPanelOpen((v) => !v)
                : undefined
            }
            filesPanel={
              // Panel yalnızca AÇIKKEN mount ediliyor: kapalıyken de yaşasaydı
              // her sohbet için bir dosya ağacı ve (görünürse) bir izleyici
              // boşuna ayakta kalırdı.
              filesPanelOpen ? (
                <ChatFilesPanel
                  rootDir={session.cwd || workspaceDir}
                  rootLabel={
                    session.sapLabel ?? t("axetCodeHome.contextWorkspace")
                  }
                  onClose={() => setFilesPanelOpen(false)}
                  active={active && activeId === session.id}
                />
              ) : undefined
            }
            onNewSession={handleNewSession}
            projectCardLabel={(() => {
              if (!session.projectId) return null;
              const proj = projects.find((p) => p.id === session.projectId);
              return proj?.card ? proj.name : null;
            })()}
            onOpenProjectCard={(() => {
              if (!session.projectId) return undefined;
              const pid = session.projectId;
              return () => setProjectCardDialogId(pid);
            })()}
            onExportMessage={exportMessage}
          />;
        })}

        {/* Hiçbir sohbet seçili değilken de EKRANDA AYNI ARAYÜZ var: boş bir
            sohbet. Uygulama açıldığında imleç zaten yazı kutusunda. */}
        <ChatSessionPane
          session={newSessionView}
          active={active && activeId === null}
          models={models}
          modelsLoading={modelsLoading}
          modelsError={modelsError}
          attaching={attaching}

          axetUpdate={axetUpdate}
          registerTextarea={(el) => {
            if (activeId === null) textareaRef.current = el;
          }}
          onDraftChange={handleDraftChange}
          onSend={handleSend}
          onCancel={handleCancel}
          onAnswerQuestion={handleAnswerQuestion}
          onSelectModel={handleSelectModel}
          agents={agentList}
          defaultAgent={defaultAgentName}
          onSelectAgent={handleSelectAgent}
          onAgentMenuOpen={refreshAgents}
          onRegenerate={handleRegenerate}
          onContinue={handleContinue}
          onEditMessage={handleEditMessage}
          onUndoEdit={handleUndoEdit}
          onUnqueue={handleUnqueue}
          onDropQueued={handleDropQueued}
          onSendQueuedNow={handleSendQueuedNow}
          onAttachFiles={handleAttachFiles}
          onFilesResolved={(paths) => addAttachments(NEW_SESSION_ID, paths)}
          onRemoveAttachment={(attachmentId) =>
            removeAttachment(NEW_SESSION_ID, attachmentId)
          }
          suggestionKeys={suggestionKeys}
          onSuggestionClick={(key) =>
            handleDraftChange(
              t(`axetCodeHome.${key}` as Parameters<typeof t>[0]),
            )
          }
          roleChips={roleChips}
          hasSapContext={newSessionHasSap}
          onRoleChipClick={handleRoleChipClick}
          // Yükleme bitmeden değil: diskte sohbetleri olan biri açılışta bir
          // anlığına tanıtımı görmesin.
          firstRun={sessionsLoaded && sessions.length === 0}
          contextLabel={effectiveNewBinding?.label ?? null}
          contextPath={effectiveNewBinding?.cwd || workspaceDir}
          contextTier={contextTierFor(effectiveNewBinding?.cwd || workspaceDir, activeSystems ?? activeSap)}
          onOpenInstructions={
            effectiveNewBinding?.cwd || workspaceDir
              ? () =>
                  setInstructionsCwd(effectiveNewBinding?.cwd || workspaceDir)
              : undefined
          }
          filesPanelOpen={filesPanelOpen}
          onToggleFilesPanel={
            effectiveNewBinding?.cwd || workspaceDir
              ? () => setFilesPanelOpen((v) => !v)
              : undefined
          }
          filesPanel={
            filesPanelOpen ? (
              <ChatFilesPanel
                rootDir={effectiveNewBinding?.cwd || workspaceDir}
                rootLabel={
                  effectiveNewBinding?.label ??
                  t("axetCodeHome.contextWorkspace")
                }
                onClose={() => setFilesPanelOpen(false)}
                active={active && activeId === null}
              />
            ) : undefined
          }
          onNewSession={handleNewSession}
          onExportMessage={exportMessage}
        />
      </div>

      <ConfirmDialog
        open={deleteTarget !== null}
        title={t("axetCodeHome.deleteConfirmTitle")}
        message={t("axetCodeHome.deleteConfirmMessage", {
          title: deleteTarget?.title ?? "",
          count: deleteTarget?.messages.length ?? 0,
        })}
        confirmLabel={t("axetCodeHome.deleteConfirmButton")}
        onConfirm={() => deleteId && handleDeleteSession(deleteId)}
        onCancel={() => setDeleteId(null)}
      />

      <ChatInstructionsDialog
        cwd={instructionsCwd}
        onClose={() => setInstructionsCwd(null)}
        onSaved={handleInstructionsSaved}
      />

      <ChatProjectDialog
        project={projectDialog}
        onClose={() => setProjectDialogId(null)}
        onSave={(name, instructions) =>
          projectDialog &&
          handleSaveProject(projectDialog.id, name, instructions)
        }
        onDelete={() => projectDialog && handleDeleteProject(projectDialog.id)}
      />

      <ProjectCardDialog
        projectId={projectCardDialog?.id ?? null}
        projectName={projectCardDialog?.name ?? ""}
        initialCard={projectCardDialog?.card}
        onClose={() => setProjectCardDialogId(null)}
        onSave={(card) =>
          projectCardDialog && handleSaveProjectCard(projectCardDialog.id, card)
        }
      />

      {/* Kısayollar penceresi App.tsx'e taşındı (İş C — ShortcutsModal). */}
    </div>
  );
}
