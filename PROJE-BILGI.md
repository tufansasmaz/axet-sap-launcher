# PROJE-BILGI.md — aXet SAP Launcher (AI/Geliştirici Bağlamı)

Bu dosya, bu projeye tekrar dönen bir AI asistanının (veya geliştiricinin)
mimariyi hızlıca kavraması için yazıldı. Kod okumadan önce burayı oku.

## Güncel Mimari Özeti (2026-12-29 itibarıyla)

NTT Studio v1.10.0 — Electron 44 + React 18 + TypeScript masaüstü uygulaması.
Tek pencere, dört mod (Activity): **Axet Chat**, **aXet SAP Logon**,
**Ajanlar**, **Uygulamalar**. Script modu (`sapGuiScripting`) kodda saklı,
arayüzde gösterilmiyor (2026-10-01 kararı). Ajan özellikleri (Raporlar,
Görevler, Değişiklikler, Tarayıcı, Ekip belleği/Öğren) 2026-12 analizinde
kaldırıldı; Pano/Ajan ekleme/Ofis sadeleşti. Axet Chat axet-code headless
köprüsü üzerinden çalışıyor (node-pty/TUI değil, 1.8.3+). Araç kiti 65 skill.

## Analiz Turu — 2026-12-29

Bu turda analiz/birlesik dalında birleşen değişiklikler:

- **sadelestir**: 6 ajan özelliği kaldırıldı (Raporlar, Ajan yönetimi, Görevler,
  Değişiklikler, Tarayıcı, Ekip belleği/Öğren). URL → varsayılan tarayıcı.
- **veri**: Oturum DB hataları ve sessions dosyası yoksa çökme düzeltildi.
- **ekranlar**: Logon dil alanı (varsayılan EN) + client otomatik, Hazırlık
  sadeleşti, "Komut satırında aç" metin düzeltmesi, Dosyalar tam alan görünümü.
- **kit**: Araç kiti 65 skill'e güncellendi (2026.12.28+a237bf0c).
- **sohbet**: Sohbet yeniden düzenlemesi, hata açıklamaları, slash komutları
  (/model, /agent, /clear), performans iyileştirmeleri.
- **ajanlar**: Pano yeniden tasarımı, Ajan ekleme çok adımlı sihirbaz (4 adım),
  rol açılışta ajana enjeksiyonu, Ofis görünümü iyileştirmeleri.
- **birlesik**: Uygulamalar ekranı (apps modu), tüm dallar birleştirildi.
- **yapi**: Depo temizliği, test hızlandırma, belge güncellemeleri.

## Ne Bu Proje

`axet-sap-launcher` — Electron + React + TypeScript masaüstü uygulaması.
SAP Logon Workspaces'in `SAPUILandscape.xml` dosyasını okuyup müşteri/sistem
ağacını gösterir; kullanıcı bir sistem seçtiğinde ADT (SAP REST API)
endpoint'ini otomatik keşfeder, kimlik bilgilerini gerçek bir HTTP isteğiyle
doğrular, doğrulanmış bağlantı bilgilerini bir proje klasörüne yazar, SAP
toolkit skill'lerini o klasöre kopyalar ve `axet.code`'u çalıştıran bir
terminal açar.

`package.json:2-4` → `name: axet-sap-launcher`, açıklama Türkçe.

## Platform Dönüşümü (2026-08-27 başladı, 2026-12 tamamlandı)

Kullanıcı bu tek-amaçlı SAP Launcher uygulamasını **daha büyük bir platforma**
çevirmek istiyor: ana ekran artık OpenAI/Codex/Claude tarzı bir "AI chat"
deneyimi olan **axet.code** olacak (arka planda gerçek AI API'si YOK —
kullanıcının zaten kullandığı `axet.code` CLI'ının kendisi, gömülü terminal
üzerinden çalıştırılıyor), yanında bir sol **Activity Bar** (VS Code tarzı)
olacak ve bu barda **aXet SAP Launcher** (bu mevcut uygulamanın TAMAMI,
değişmeden) bir modül/aktivite olarak yer alacak. Kullanıcı ileride buraya
`axet.flows` gibi başka modüller de ekleyecek — mimari BUNU KOLAYLAŞTIRACAK
şekilde (aktivite listesi merkezi, `ActivityBar.tsx`) kuruldu.

**~~ÖNEMLİ — bu dönüşüm bitene kadar GitHub'a hiçbir release/push
YAPILMASIN~~ — BU YASAK KALKTI (kullanıcı, 2026-09-08:** *"commitle build al
yeni versiyonu setup dosyasıyla beraber git'e pushla"*). 2026-08-27'de konan
push/release yasağı 1.6.4 ile sona erdi; yayın yine de **kendiliğinden**
yapılmaz, kullanıcı açıkça istediğinde yapılır (bkz. bölüm 16, yayın
adımları).

**Kullanıcı kararları (bu dönüşümün kapsamını belirleyen):**
1. axet.code chat ekranı bir API key/gateway entegrasyonu GEREKTİRMİYOR —
   zaten var olan `axet.code` CLI'ı (gömülü terminal + `axetCommand`) bu
   işi görüyor, sadece SUNUM/ORGANİZASYON değişiyor.
2. axet.code'un genel-amaçlı sohbet oturumları ile bir SAP sistemine
   bağlanınca açılan terminal oturumu **AYRI iki liste** (birleştirilmedi —
   kullanıcı bilerek ayrı tercih etti).
3. axet.code'daki "+ Yeni Sohbet" **sabit bir varsayılan klasöre**
   (`AppConfig.axetWorkspaceDir`, Ayarlar'dan değiştirilebilir) açılıyor,
   her seferinde klasör SORULMUYOR.

**Adım 1 (bu turda TAMAMLANDI) — detaylar dosyanın SONUNDA, "Platform
Dönüşümü — Adım 1" başlığı altında.** Kısaca: `ActivityBar.tsx` (yeni),
`AxetCodeHome.tsx` (yeni), `App.tsx`'in JSX ağacı TitleBar altına
ActivityBar + iki aktiviteyi (axetCode/sapLauncher) koşullu render edecek
şekilde yeniden düzenlendi, `AppConfig.axetWorkspaceDir` eklendi.

**Sonraki adımlar (henüz YAPILMADI, kullanıcı önceliklendirecek)**:
- ~~axet.code ekranındaki "Bağlantılar" bölümü şu an sadece "Yakında"
  yazan bir placeholder~~ — BU NOT ESKİMİŞ: `AxetCodeHome.tsx`'teki
  "Bağlantılar" widget'ı artık gerçekten işlevsel (son SAP sistemleri
  gösteren bir hızlı-bağlan listesi) VE ayrıca 2026-08-29'da TAMAMEN AYRI
  bir "Uygulama Bağlantıları" Activity'si (Outlook/SharePoint için gerçek
  Microsoft Graph OAuth, bkz. aşağıdaki "Uygulama Bağlantıları" bölümü)
  eklendi — bu madde artık geçersiz, siliniyor.
- `axet.flows` veya benzeri yeni modüller — henüz talep gelmedi.
- İki oturum listesinin (axet.code genel + SAP Launcher'ın kendi terminal
  paneli) görsel/UX tutarlılığı ileride gözden geçirilebilir.

## Teknoloji Yığını

- **Electron 44** (main + preload + renderer üç ayrı build hedefi,
  `electron-vite` ile derleniyor — `electron.vite.config.ts`).
- **React 18 + TypeScript**, Tailwind CSS (CSS custom property tabanlı
  dark/light tema — `src/index.css`, `tailwind.config.js`).
- **fast-xml-parser** — SAPUILandscape.xml parse (tek gerçek runtime
  dependency, main process'te externalize edilmiyor —
  `electron.vite.config.ts:6`).
- **lucide-react** — ikonlar.
- **electron-builder** — Windows portable + unpacked dir hedefi
  (`package.json:35-55`, `win.target: ["dir","portable"]`).

## Klasör Yapısı

```
app-electron/
  main/            # Electron main process (Node.js tarafı)
    index.ts        # app lifecycle, BrowserWindow, TÜM ipcMain.handle kayıtları
    sapLandscape.ts  # SAPUILandscape.xml + include'ları parse eder
    adtDiscovery.ts  # host:port -> ADT HTTPS URL keşfi, SID doğrulama,
                     # sertifika trust, kimlik doğrulama (verifyCredentials)
    connectivity.ts  # basit TCP/TLS ping (yeşil/kırmızı nokta için)
    launcher.ts      # connectToSystem(): asıl "bağlan" akışının orkestrasyonu
    manualSystems.ts # elle eklenen sistemler (JSON persist, userData altında)
    manualMerge.ts   # manuel sistemleri SapLandscape ağacına enjekte eder
    sapToolkit.ts    # resources/sap-toolkit içindeki skill'leri proje
                     # klasörüne kopyalar
    fsExplorer.ts    # Dosya Gezgini paneli için listDir/readTextFile/
                     # readDocxFile/readImageDataUrl/openExternal — hepsi
                     # projectsBaseDir altına kilitli (isPathAllowed)
    store.ts         # AppConfig persist (userData/config.json)
  preload/index.ts   # contextBridge ile window.api yüzeyini tanımlar
  shared/types.ts     # main + renderer arasında paylaşılan TÜM tipler
                       # (tek gerçek kaynak — burayı değiştirince window.d.ts
                       # ve preload'u da güncelle)
src/
  App.tsx             # üst düzey state ve orkestrasyon (landscape, config,
                       # seçim, toast, modal açık/kapalı state'leri)
  window.d.ts          # window.api'nin TypeScript tarafı (preload'un aynası)
  components/
    Tree.tsx           # sol panel — özyinelemeli müşteri/sistem ağacı
    SystemPanel.tsx     # sağ panel — seçili sistem detayı + bağlan butonu
    CredentialsModal.tsx # kullanıcı adı/şifre/client formu
    AddSystemModal.tsx   # manuel sistem ekle/düzenle formu (aynı component)
    SettingsModal.tsx    # AppConfig formu
    TitleBar.tsx          # frame:false pencere için özel başlık çubuğu
    StatusDot.tsx          # erişilebilirlik renkli nokta
    Toast.tsx               # başarı/hata bildirimleri
    FileExplorer.tsx         # sağ panelde, VS Code tarzı proje klasörü ağacı
    FileViewer.tsx            # dosya önizleme (txt/docx/resim/fallback)
resources/sap-toolkit/    # abapGit bridge, ADT read-only Python server,
                           # office-tools skilleri — connectToSystem sırasında
                           # hedef proje klasörüne kopyalanır (sapToolkit.ts)
```

## Veri Akışı — "Sisteme Bağlan" Tam Akış

1. **Renderer**: `App.tsx handleCredentialsSubmit` → `window.api.connect(req)`
2. **Preload** (`preload/index.ts`) → `ipcMain.invoke("system:connect", req)`
3. **Main** (`main/index.ts` → `connectToSystem()` in `launcher.ts`):
   a. `sanitizeSegment()` ile müşteri path + sistem ID'den güvenli bir
      proje klasör yolu üretilir (`config.projectsBaseDir/.../SID`).
   b. **Cloud/BTP tespiti**: `service.type === "BTP/CLOUD"` ise ve kullanıcı
      client'ı boş bıraktıysa `DEFAULT_CLOUD_CLIENT = "100"` otomatik atanır.
   c. **URL çözümü**:
      - Manuel URL varsa: `normalizeAdtBaseUrl()` ile Fiori/UI path'leri
        temizlenir (sadece `scheme://host[:port]` kalır), doğrudan kullanılır.
      - Değilse: `discoverAdtEndpoint()` (`adtDiscovery.ts`) DIAG portundan
        (`32XX` formatı) HTTPS ICM portunu tahmin eder (`443XX`), HTTP
        redirect'i takip eder, `WWW-Authenticate` header'ından SID'i okuyup
        beklenen SID ile eşleştirir (yanlış host/DNS'i böyle yakalar), TLS
        sertifikasını alır ve güvenilir değilse kullanıcıya parmak iziyle
        sorar (`CertTrustDialog`); onaylanırsa yalnızca pin kaydedilir.
        Windows sertifika deposuna artık HİÇBİR ŞEY kurulmuyor (2026-09-28).
   d. **Kimlik doğrulama**: `verifyCredentials()` — gerçek bir
      `GET /sap/bc/adt/discovery` isteği, Basic Auth ile. 200 = başarılı,
      401 = kimlik hatası, diğer = beklenmeyen. Birincil URL ağ hatası
      verirse (401 değil) alternatif URL denenir.
   e. Doğrulama başarısızsa burada durur, terminal AÇILMAZ, hata mesajı
      renderer'a döner.
   f. Başarılıysa: `.conn_adt` (plaintext kimlik + doğrulanmış URL) ve
      `adt-tool.ps1` (PowerShell ADT client, SALT OKUNUR: yalnızca GET/HEAD;
      sertifika zincir ya da onaylı parmak iziyle doğrulanıyor) yazılır, `.gitignore`'a `.conn_adt` eklenir.
   g. `testAdtToolScript()` — yazılan PS script'i gerçekten çalıştırıp
      self-test yapar (Node.js'in TLS doğrulamasıyla PowerShell'in TLS
      davranışı farklı olabildiği için).
   h. `installSkillsIntoProject()` (`sapToolkit.ts`) — `resources/sap-toolkit`
      altındaki sabit `SKILLS` map'inde listelenen skill klasörlerini
      (`SKILL.md` içerenleri) proje klasöründeki `.axet-code/skills/`'e
      kopyalar.
   i. `buildContextMarkdown()` — tüm bu bilgiyi (müşteri, sistem, doğrulama
      notları, kullanılabilir skiller, cloud/SAML özel notları) `sap-context.md`
      olarak yazar. **`mergeWithExistingNotes()`** ile dosyanın en altındaki
      kullanıcı notları (`NOTES_MARKER`'dan sonrası) her yeniden bağlanışta
      korunur, üstündeki otomatik bilgi güncellenir.
   j. `launchTerminal()` — `config.terminal` "wt" ise Windows Terminal
      (`wt.exe`) yeni tab, başarısız olursa veya "cmd" ise `cmd.exe /k`
      ile proje klasöründe `config.axetCommand` (varsayılan `axet-code -y`)
      çalıştırılır.
4. **Main → Renderer**: `ConnectResult { ok, verified, projectDir, message,
   trustedCertificates?, effectiveClient? }` döner.
5. `index.ts`de `result.ok` ise `saveLastCredential()` ile kullanıcı adı ve
   **gerçekte kullanılan client** (`effectiveClient` — cloud default
   uygulanmışsa "100") persist edilir; bir dahaki bağlanışta otomatik dolar.
   `trustedCertificates` varsa `store.ts`'e kaydedilir (onaylı pin'ler;
   Node, adt-tool.ps1, Python ve SAML penceresi bunlarla doğruluyor).

## Önemli Tasarım Kararları / Gotcha'lar

- **Çoklu sistem (2026-11-12, `ozellik/coklu-sistem`).** Tasarım:
  `docs/superpowers/specs/2026-11-12-coklu-sistem-design.md`, rapor
  `.superpowers/coklu-sistem-rapor.md`. Sistem = proje klasörü
  (`app-electron/main/sapSystems.ts`): sistem başına ADT portu (ilk 8787,
  sonra 8800–8899), RFC portu (ilk 8788), **jeton yalnız kayıtta**.
  `process.env.ABAP_HTTP_TOKEN` ARTIK YAZILMIYOR (açılışta mirası da
  siliniyor, `scrubInheritedAdtEnv`); her süreç açılırken `applyAdtEnv(env,
  cwd)` klasörünün sisteminin `ABAP_HTTP_TOKEN`/`ABAP_HTTP_URL`/
  `ABAP_HTTP_PORT`'unu koyuyor (klasör sisteme ait değilse odaktaki).
  Yeni bir spawn yolu eklerken bunu unutma; yoksa ajan hiçbir sunucuyu
  açamaz. Vendored motor değişmedi (`--port` + ortam). `ActiveContext.sap` =
  odaktaki sistem, `systems` = hepsi. En çok 4 sistem, aşınca LRU kesiliyor.
  8787'de yabancı süreç varsa bağlantı düşmüyor, dinamik porta geçiliyor.

- **`Menu.setApplicationMenu(null)` KULLANILMAZ.** Daha önce böyleydi ve
  Windows'ta Ctrl+V (yapıştır) input alanlarında çalışmıyordu — çünkü
  Electron'da klavye kısayolları (cut/copy/paste/selectAll) bir uygulama
  menüsündeki Edit-rol accelerator'larına bağlıdır, menü `null` olunca bu
  kısayollar da kaybolur. Şu an `main/index.ts`de sadece Edit rollerini
  içeren, görsel olarak hiçbir yerde render edilmeyen (frame:false zaten
  pencereyi gizliyor) bir `Menu.buildFromTemplate([...])` kayıtlı. **Bunu
  tekrar `null` yapma.**
- **`.conn_adt` düz metin şifre içerir.** Bilerek — yerel makine, tek
  kullanıcı senaryosu. `.gitignore`'a otomatik ekleniyor ama şifreleme
  (Electron `safeStorage` / Windows Credential Manager) yapılmıyor. Bu
  bilinen bir güvenlik borcu — kullanıcıya önerildi, henüz uygulanmadı.
- **Cloud sistem tespiti dört yerde ayrı ayrı yapılıyor** ve hepsi tek bir
  kurala bakmak ZORUNDA: `service.type === "BTP/CLOUD"`. Yerler:
  `launcher.ts` `connectToSystem` (client default'u için), `launcher.ts`
  `buildContextMarkdown` (not metni için), `sapLogon.ts` `canOpenInSapLogon`
  (SAP GUI kapısı) ve `SystemPanel.tsx` (o butonun görünürlüğü — main'deki
  kapıyla AYNI olmalı, ayrışırsa buton ya kaybolur ya da tıklanınca
  `missingHostOrPort` döner).
  Bu kural eskiden `Boolean(manualAdtUrl) || type === "BTP/CLOUD"` idi.
  Artık on-prem sistemlere de elle ADT adresi girilebildiği için
  `manualAdtUrl` bir cloud göstergesi DEĞİL — o hâliyle bırakılsaydı ADT
  adresi girilen bir on-prem sistem SAML/BTP notları alır, RFC gateway
  yedeği sessizce devre dışı kalır ve "SAP Logon'da Aç" kaybolurdu.
- **`DEFAULT_CLOUD_CLIENT = "100"`** (`launcher.ts:10`) — kullanıcı client
  alanını boş bırakırsa cloud/BTP sistemlerde otomatik atanır. Sebep: bazı
  ADT endpoint'leri `sap-client` parametresi olmadan 400/404 dönüyor. Bu
  sistemin gerçek client'ı DEĞİL, sadece ADT isteklerinin geçmesi için.
- **Manuel sistemler** `manual-systems.json`'da (`app.getPath("userData")`)
  saklanır, SAP Logon'un XML'inden bağımsızdır. `mergeManualSystems()`
  (`manualMerge.ts`) bunları her `landscape:get` çağrısında sentetik bir
  `"manual-systems-root"` uuid'li köke sarıp gerçek ağacın **başına** ekler;
  `Tree.tsx:113-117`de bu kök özel olarak pinlenip her zaman en üstte
  gösterilir (alfabetik sıralamaya girmez).
- **Manuel sistem düzenleme**: `AddSystemModal` tek component, `editing?:
  EditingManualSystem | null` prop'una göre ekleme/düzenleme modu arasında
  geçiş yapar (`isEditing = Boolean(editing)`). `App.tsx handleEditManual`
  seçili `SapService`'i `EditingManualSystem` şekline çevirip modalı açar.
  IPC: `manualSystems:update` (`main/index.ts`, `manualSystems.ts
  updateManualSystem`).
- **`SapService.isManual`** flag'i, Düzenle/Sil butonlarının SystemPanel'de
  gösterilip gösterilmeyeceğini belirler — SAP Logon'dan gelen gerçek
  sistemlerde bu flag yok, silinemez/düzenlenemezler (kaynak dosya SAP
  Logon'un kendisi).
- **`shared/types.ts` tek doğruluk kaynağı.** Yeni bir IPC endpoint/tip
  eklerken sırasıyla: `shared/types.ts` → `main/index.ts` (ipcMain.handle)
  → `preload/index.ts` (api yüzeyi) → `src/window.d.ts` (renderer tip
  tanımı) → gerçek component. Bu zinciri atlarsan `npm run typecheck`
  patlar.
- **SAPUILandscape.xml otomatik konum**: `sapLandscape.ts:36-38` —
  `homedir()/AppData/Roaming/SAP/Common/SAPUILandscape.xml`. Her bilgisayarda
  o bilgisayarın kendi SAP Logon listesini okur, taşınabilir/hardcode değil.
  `<Includes><Include url="...">` üzerinden merkezi/network landscape
  dosyalarını da otomatik birleştirir (`includePaths()`). Kullanıcı farklı
  bir yol kullanıyorsa `AppConfig.landscapePathOverride` ile ayarlardan
  override edilebilir.
- **SAP Logon Memo alanı**: `getServiceCredentials()` (`sapLandscape.ts:197`)
  SAP Logon XML'indeki `<Service Memo="...">` alanını satır satır okuyup
  1. satırı kullanıcı adı, 2. satırı şifre olarak kabul eder — bu SAP
  Logon'un kendi konvansiyonu, biz icat etmedik.

## Build / Çalıştırma Komutları

```bash
npm run dev          # electron-vite dev (hot reload)
npm run build         # sadece derle (dist/ + dist-electron/)
npm run build:win      # derle + electron-builder --win (release/ altına
                        # win-unpacked/ klasörü VE portable .exe üretir)
npm run typecheck       # tsc --noEmit, web + node projeleri ayrı ayrı
npm run preview          # electron-vite preview
```

`package.json:51-54` → `win.target: ["dir", "portable"]` — build:win her
ikisini de üretir. `dir` hedefi (`release/win-unpacked/`) tamamen
self-contained, kopyala-çalıştır tarzı dağıtım için; `portable` tek
`.exe` dosyası.

## Değişiklik Yaparken Kontrol Listesi

1. `shared/types.ts`'te tip değişikliği yaptıysan main + preload +
   window.d.ts zincirini güncelle (yukarı bakınız).
2. Yeni bir IPC handler eklediysen `npm run typecheck` çalıştır — main ve
   web projeleri ayrı tsconfig ile derleniyor, ikisi de geçmeli.
3. UI'da yeni bir tıklanabilir eleman eklersen `cursor-pointer` class'ını
   unutma (proje genelinde bilinçli olarak her button'a ekleniyor, tarayıcı
   varsayılanı `cursor: default` bırakıyor çünkü Tailwind preflight
   button'ları resetliyor).
4. `launcher.ts`'teki `connectToSystem()`'a dokunuyorsan hem başarı hem
   hata path'lerindeki `return` ifadelerinin `ConnectResult` şeklini tam
   karşıladığından emin ol (özellikle yeni alan eklediysen).
5. Değişiklik sonrası `npm run build:win` ile gerçek bir portable/dir
   build alıp `release/win-unpacked/aXet SAP Launcher.exe`'yi manuel test
   etmek, sadece typecheck'ten daha güvenilir (Electron-spesifik native
   davranışlar — pencere, terminal açma, sertifika store gibi şeyler
   derleme zamanında yakalanmaz).

## SAProuter Üzerinden Bağlanan Sistemler

SAP Logon'da bazı sistemler doğrudan değil, bir **SAProuter**
(`<Landscape><Routers><Router router="/H/.../S/3299">`) üzerinden
tanımlıdır — `Service`'in `@_routerid` alanı bu router'a işaret eder
(`sapLandscape.ts` `collectRouters`/`toService`), ve `SapService.routerString`
alanında ham `/H/host/S/port/...` rota string'i taşınır.

**Kök sebep (eski davranış, artık düzeltildi)**: `adtDiscovery.ts` /
`connectivity.ts` bu `routerString`'i **hiç okumuyordu** — sadece
`sap-context.md`'ye not olarak yazılıyordu; gerçek TCP/TLS bağlantısı her
zaman `service.host:port`'a **doğrudan** açılmaya çalışılıyordu. SAP Logon
(SAPGUI) bu sistemlere kendi NI protokolü içinde router'ı tünelleyerek
bağlanabildiği için kullanıcı "SAP Logon'da girebiliyorum" diyordu, ama
launcher düz TCP/HTTPS denediği ve hedef host VPN/ağdan doğrudan erişilemez
olduğu için bağlanamıyordu.

**Çözüm — `app-electron/main/sapRouter.ts` (yeni dosya)**: SAProuter'ın
"NI_ROUTE" tel protokolünü (pysap/SecureAuthCorp'un `SAPRouter.py`
implementasyonuyla aynı format — 4 byte big-endian NI length framing +
`NI_ROUTE\0` header + hop listesi `hostname\0 port\0 password\0`) elle
implemente eder:
- `parseRouteString(routerString)` — `/H/host/S/port/P/pass` segmentlerini
  hop listesine çevirir (birden fazla router hop'u zincirlenebilir).
- `buildFullRoute(routerString, finalHost, finalPort)` — router zincirinin
  sonuna gerçek hedefi (`service.host:port`, veya ADT keşfinde hesaplanan
  `443xx` ICM portu) ekler.
- `connectThroughRouter(hops)` — ilk hop'a (router'ın kendisi) TCP bağlanır,
  `route_talk_mode = NI_RAW_IO` ile route isteği gönderir, `NI_PONG` yanıtını
  bekler; kabul edilirse soket bundan sonra **hedefe şeffaf bir byte
  pipe'ıdır** (router artık her şeyi ham TCP gibi ileri-geri iletir).
- `tlsConnectThroughRouter(...)` — bu ham soketi `tls.connect({ socket })`
  ile TLS'e yükseltir (SNI = gerçek hedef host).
- `httpRequestOverSocket(...)` — bu TLS soketi üzerinden elle yazılmış basit
  bir HTTP/1.1 istemci (Node'un `https.request`'i kendi soketini açtığı için
  var olan tünellenmiş bir soketi kullanamıyor — bu yüzden minimal, tek
  seferlik, `Connection: close` tabanlı bir istemci elle yazıldı).

`adtDiscovery.ts`'teki `discoverAdtEndpoint`, `verifyCredentials`,
`probeRealm`, `getPeerCertPem` fonksiyonlarına opsiyonel bir `routerString`
parametresi eklendi — varsa yukarıdaki router-tünelli yol kullanılır (ve
HTTP redirect üzerinden hostname keşfi, router varken atlanır — o da ayrıca
tünellenmesi gereken bir istektir ve router tanımlı sistemlerde host zaten
belirli/sabit). `connectivity.ts`'teki `checkConnectivity` de
`service.routerString` varsa yeşil/kırmızı nokta kontrolünü router üzerinden
yapar (`checkRouter`). `launcher.ts` `connectToSystem()` bu parametreyi
`req.service.routerString`'den geçirir.

**Önemli**: `route_talk_mode = NI_RAW_IO` (ham mod) kullanılıyor —
`NI_MSG_IO` (varsayılan) seçilseydi router sonrası trafiğin de 4-byte NI
length prefix'i taşıması gerekirdi, bu da düz HTTPS/TLS için uygun değildir.
Bu detayı değiştirme.

### Gerçek müşteri A ile canlı doğrulama (2026-08-07) — bulgu ve KESİN sınır

Müşteri A sistemleri (`SID-A1`/`SID-A2`, router `/H/<router-A>`) üzerinde gerçek,
canlı bir SAProuter'a karşı bizzat test edildi (VPN kapalı, ofis ağından).
Sonuç **kod tarafında bir hata değil, altyapı/izin (ACL) kısıtı**:

- `NI_RAW_IO` (talk_mode=1) ile `<ip-A>:3200` VE `<ip-A>:44300`
  (ADT'nin gerçek HTTPS/ICM hedefi) rotası router tarafından **`-94`
  (`NIEROUT_PERM_DENIED`) ile REDDEDİLDİ** — router paketi doğru parse etti
  (temiz, doğru host/port'lu bir `NI_RTERR` döndü), yani protokol
  implementasyonu doğru; router'ın `saprouttab` izin tablosunda bu
  makinenin genel IP'sinden o hedefe **ham tünelleme** izni yok.
- `NI_MSG_IO` (talk_mode=0) ile rota **kabul edildi** (`NI_PONG`) — SAP
  GUI'nin DIAG bağlantısının neden hatasız çalıştığı da bu: DIAG, SAP'ın
  kendi NI-mesaj tabanlı protokolü olduğu için bu mod altında native olarak
  akar ve router'ın ACL'i (muhtemelen bilinçli olarak) bunu ayrı/daha gevşek
  bir kuralla izin veriyor.
- Ama `NI_MSG_IO` kabul edilse bile **ADT/HTTPS için kullanılamaz**: bu
  modda router client↔router hattında NI 4-byte length framing zorunlu
  kılıyor (test edilip doğrulandı — framesiz gönderilen ham TLS
  ClientHello `ECONNRESET` ile koptu). Framing eklenip tekrar denendiğinde
  router paketi client'tan doğru aldı ama **hedefe (ICM'nin düz
  HTTPS dinleyicisi) ilettiğinde hedef bağlantıyı kopardı**
  (`NI_RTERR -95 "connection to partner ... broken"`, `NiIRead` hatası) —
  çünkü ICM'nin HTTPS portu SAP NI protokolünü anlamıyor, sadece dispatcher/
  gateway/message server gibi gerçek SAP kernel servisleri NI-framed
  mesajları anlar. Yani `NI_MSG_IO` sadece SAP-native servislere (DIAG,
  RFC, message server) rota açar, düz TLS/HTTP'ye asla açamaz.

**Sonuç (o anki bilgiyle)**: Bu router konfigürasyonunda **ADT/HTTPS trafiği
NI protokolü seviyesinde tünellenemez** (`NI_RAW_IO` → -94, `NI_MSG_IO` →
hedefe iletilince -95) — asıl kalıcı çözüm hâlâ router'da (`saprouttab`'a
ayrı bir `P` satırı), ama pratik bir workaround bulundu, aşağıya bak.

`sapRouter.ts`'e bu yüzden `parseRouterError()`/`describeRouterFailure()`
eklendi — `NI_RTERR` yanıtındaki `return_code`'u (özellikle `-94`) ayrıştırıp
kullanıcıya "bu router seni engelliyor, Basis'e ADT portu için raw-tünel
izni ekletmen gerekiyor" mesajını net biçimde veriyor; kod tekrar `NI_MSG_IO`
fallback'ine **geçmiyor** çünkü yukarıda kanıtlandığı gibi bu HTTPS için
kesin olarak işe yaramıyor ve zaman kaybettirir.

## RFC Bridge — pratik workaround (Basis'i beklemeden bağlanma)

Yukarıdaki `-94` durumunda kalıcı çözüm Basis'in `saprouttab`'a satır
eklemesi olsa da, kullanıcı bunu beklemek istemedi ("SAP Logon'da
bağlanabiliyorum, bizim uygulamamız da bir yolunu bulsun"). Çözüm: SAP
Logon'un DIAG bağlantısı zaten `NI_MSG_IO` (native SAP protokolü) ile
çalışıyor ve router bunu engellemiyor — **RFC bağlantısı da aynı native SAP
protokolü ailesinden**, dolayısıyla router'ın izin verdiği kanaldan geçer.
SAP'ın resmi olarak dokümante etmediği ama Eclipse ADT'nin de kullandığı
`SADT_REST_RFC_ENDPOINT` fonksiyon modülü, ADT REST isteklerini RFC
üzerinden proxy'ler (topluluk projesi referansı:
`github.com/enricoandreoli/adt-rfc-bridge`).

**Mimari**: `resources/sap-toolkit/abaper/skills/sap-adt-readonly/scripts/`
altına iki yeni Python script eklendi:
- **`adt_rfc_probe.py`** — RFC bağlantısını (pyrfc + `saprouter` parametresi)
  açar, `RFC_PING` ile kanalı doğrular, `RFC_GET_FUNCTION_INTERFACE` ile
  `SADT_REST_RFC_ENDPOINT`'in gerçek parametre/alan adlarını bastırır (bu
  alan adları — `REQUEST_LINE`/`HEADER_FIELDS`/`MESSAGE_BODY`,
  `STATUS_LINE` — resmi API olmadığı için SAP sürümüne göre değişebilir,
  probe bunu doğrulamadan bridge'e güvenme).
- **`adt_rfc_bridge.py`** — `127.0.0.1:8788`'de yerel bir HTTP server açar,
  her isteği `SADT_REST_RFC_ENDPOINT` RFC çağrısına çevirip cevabı gerçek
  bir HTTP response'a geri çevirir. **Kilit tasarım kararı**: mevcut
  `sap_adt_lib.py`/`adt_readonly_server.py` kodu **hiç değiştirilmedi** —
  onlar zaten sadece `ADT_SAP_URL`'e düz `requests` HTTP isteği atıyor;
  `.conn_adt`'ta `ADT_SAP_URL=http://127.0.0.1:8788` yazınca bu bridge'e
  gidiyorlar, aradaki farkı hiç bilmiyorlar. Bu yüzden 20 read-only tool
  sıfır ek kodla RFC üzerinden de çalışıyor.

**Launcher entegrasyonu (`launcher.ts`)**: `connectToSystem()` router
üzerinden `verifyCredentials` çağırdığında `-94`/`NIEROUT_PERM_DENIED`
mesajını (`isRouterPermissionDenied()`) tespit ederse, **hard-fail
etmiyor** — `rfcBridge` config'i (ashost, sysnr, saprouter, bridgePort)
hesaplıyor, `.conn_adt`'a normal alanların yanına `ADT_RFC_MODE=true` +
`ADT_RFC_ASHOST`/`ADT_RFC_SYSNR`/`ADT_RFC_SAPROUTER`/`ADT_RFC_BRIDGE_PORT`
yazıyor, `ADT_SAP_URL`'i yerel bridge adresine çeviriyor, terminali açıyor
ve `sap-context.md`'ye ("SAProuter RFC Bridge Modu" bölümü) tam kurulum
adımlarını yazıyor. `ConnectResult.verified: false` döner (bu launcher HTTP
ile doğrulayamıyor — gerçek doğrulama `adt_rfc_probe.py` ile RFC seviyesinde
yapılır) ama `ok: true` — terminal açılır, kullanıcı/agent kuruluma devam
edebilir. `adt-tool.ps1` bu modda yazılmaz (düz HTTPS kullanıyor, bu
sistemde işe yaramaz).

**Bilinçli dış bağımlılık (kod tarafında çözülemez)**: RFC bağlantısı
**lisanslı SAP NW RFC SDK** gerektirir — bu asistan/launcher bunu kullanıcı
adına indiremez (SAP S-user kimlik doğrulaması zorunlu, SAP'ın lisansı
yeniden dağıtımı yasaklıyor). Kullanıcı kendi S-user'ıyla
`support.sap.com/en/product/connectors/nwrfcsdk.html`'den indirip
`SAPNWRFC_HOME` ayarlayıp `pip install pyrfc` yapmalı — bu adımlar
`SKILL.md`'nin "Router-only sistemler (RFC bridge)" bölümünde detaylı.

**Test durumu**: `sapRouter.ts`/`adtDiscovery.ts`/`connectivity.ts` gerçek
Müşteri A router'ına karşı canlı test edildi (yukarıdaki bulgu). `launcher.ts`'in
RFC-bridge dallanması da müşteri A'nın gerçek parametreleriyle (`tsx` +
geçici `electron` stub'ıyla, Electron çalışma zamanı dışında) end-to-end
çalıştırılıp `.conn_adt`/`sap-context.md` çıktısı doğrulandı. **Ancak
`adt_rfc_bridge.py`/`adt_rfc_probe.py`'nin kendisi gerçek bir SAP NW RFC
SDK + pyrfc kurulumuna karşı test edilmedi** (bu makinede SDK yok, lisanslı
— kullanıcı kendi S-user'ıyla kurup ilk denemeyi yapmalı). Alan adları
(`REQUEST_LINE` vb.) resmi olmayan bir API'den geldiği için `adt_rfc_probe.py`
ile doğrulanmadan `adt_rfc_bridge.py`'ye güvenilmemeli.

### AÇIK DURUM / BEKLEYEN İŞ (2026-08-07 itibarıyla) — sonraki oturum buradan devam etsin

**GÜNCEL DURUM (2026-08-23)**: Aşağıdaki blokaj kullanıcı tarafındaki resmi
"Software Download" yetkisi açısından hâlâ çözülmedi, AMA bunun uygulamanın
kullanıcı deneyimini bloklaması artık gerekmiyor — kullanıcı elinde bulunan
çalışan bir SDK+pyrfc kopyası uygulamaya gömüldü (bkz. "Gömülü RFC Runtime"
bölümü, en altta). Yani "Sonraki oturumda yapılacaklar" altındaki Yol 1/Yol 2
hâlâ geçerli birer organizasyonel iyileştirme ama artık **launcher'ın RFC
bridge özelliğinin çalışması bunlara bağımlı değil**.

**Blokaj**: Kullanıcının SAP S-user'ı var ama SAP Support Portal'da
"Software Download" yetkisi yok — sadece SAP NetWeaver Developer Studio
(NWDS) indirebiliyor. Araştırıldı: NWDS'nin eski sürümleri plugin
klasöründe rastlantısal bir `sapjco.jar` (JCo 2.x, native `.dll` YOK)
barındırabiliyor ama bu resmi/lisanslı bir dağıtım kanalı değil, RFC bridge
için güvenilir/yeterli değil. JCo'nun kendisi de NW RFC SDK ile **aynı
S-user "Software Download" yetkisini** gerektiriyor — NWDS üzerinden bir
kısayol yok. Tek resmi bypass, SAP BTP Cloud Foundry trial + Java
Buildpack + Connectivity/Destination servisleri (JCo native runtime'ı
otomatik sağlar) — ama bu ayrı bir Java uygulaması + Cloud Connector +
BTP subaccount kurulumu gerektiren, bu launcher'ın kapsamı dışında ayrı bir
altyapı projesi; henüz başlanmadı.

**Kullanıcıya önerilen, paralel yürütülebilecek iki yol** (ikisi de
organizasyonel — kod tarafında bekleyen bir şey yok):
1. Şirketin SAP kullanıcı yöneticisinden (Basis/IT) S-user'a "Software
   Download" yetkisi ekletmek (SAP Note 1037575 sürecine göre) — gelince
   `support.sap.com/en/product/connectors/nwrfcsdk.html`'den SAP NW RFC
   SDK indirilip `pip install pyrfc` yapılabilir, `adt_rfc_probe.py` zaten
   hazır ve bekliyor.
2. Basis/network ekibine müşteri A router'ının `saprouttab`'ına bu makinenin
   genel IP'sinden hedef `host:44300`'e (ADT/ICM HTTPS portu) bir **`P`
   (permit, `S` DEĞİL)** satırı ekletmek — bu muhtemelen RFC SDK
   zincirinden daha hızlı, tek config satırı. Eklenirse `.conn_adt`'ta
   `ADT_RFC_MODE=false` yapıp `ADT_SAP_URL`'i doğrudan keşfedilen HTTPS
   adresine (`https://<ip-A>:44300` gibi, `sap-context.md`'de yazılı)
   çevirmek yeterli — RFC bridge'e hiç ihtiyaç kalmaz.

**Şu anki kod durumu** (her ikisi de tam çalışır, hiçbir şeyin
tamamlanmasını beklemiyor):
- `sapRouter.ts`, `adtDiscovery.ts`, `connectivity.ts` — router NI_ROUTE
  protokolü, `-94` tespiti, açıklayıcı hata mesajları: TAMAMLANDI, canlı
  test edildi.
- `launcher.ts` — `-94` tespit edilince RFC bridge moduna otomatik geçiş,
  `.conn_adt`/`sap-context.md` yazımı: TAMAMLANDI, canlı test edildi
  (müşteri A parametreleriyle end-to-end).
- `adt_rfc_probe.py`, `adt_rfc_bridge.py` — yazıldı, syntax-check geçti,
  **ama gerçek pyrfc/SAP NW RFC SDK kurulumuna karşı hiç çalıştırılmadı**
  (kullanıcıda SDK yok). `SADT_REST_RFC_ENDPOINT`'in alan adları
  (`REQUEST_LINE`/`HEADER_FIELDS`/`MESSAGE_BODY`/`STATUS_LINE`) topluluk
  kaynağından (`adt-rfc-bridge` GitHub projesi) alındı, resmi SAP API'si
  değil — `adt_rfc_probe.py`'nin `RFC_GET_FUNCTION_INTERFACE` çıktısıyla
  müşteri A sisteminde doğrulanması gerekiyor, henüz yapılamadı.

**Sonraki oturumda yapılacaklar (kullanıcı yetki/izin haberi verince)**:
- Yol 1 gerçekleşirse: kullanıcıya SDK indirme + `SAPNWRFC_HOME` +
  `pip install pyrfc` adımlarını yaptır, `adt_rfc_probe.py`'yi çalıştır,
  çıkan `SADT_REST_RFC_ENDPOINT` parametre isimlerini
  `adt_rfc_bridge.py`'nin marshalling kısmıyla (yaklaşık satır 130-160,
  `RfcAdtClient.request()`) karşılaştır, uyumsuzsa düzelt, sonra
  `adt_rfc_bridge.py`'yi başlatıp `%sap-adt-readonly` ile gerçek bir
  `adt_get_source`/`adt_search` çağrısı dene.
- Yol 2 gerçekleşirse: `launcher.ts`'e dokunmadan, kullanıcıya elle
  `.conn_adt`'ta `ADT_RFC_MODE=false` + `ADT_SAP_URL=<gerçek https url>`
  yapmasını söyle (veya bir "tekrar bağlan" akışı ekleyip
  `discoverAdtEndpoint`'i router olmadan tekrar dene — bu henüz
  otomatikleştirilmedi, launcher şu an ilk `-94` sonrası bir daha ham HTTPS
  denemiyor).

## SAProuter İzin Reddi -93 de Görülebiliyor, Sadece -94 DEĞİL (2026-08-24, TAMAMLANDI) — canlı bulgu

**Şikayet**: Müşteri E'nin router'ına bağlanılabiliyordu (RFC bridge otomatik
başlatma -94 tespitiyle çalışıyordu) ama başka bir router'lı sistemde
`Bağlantı hatası (SAProuter): SAProuter rotayı reddetti (return_code=-93).
Detay: STWDPWDPA1: route permission denied (...)` hatasıyla terminal hiç
açılmıyordu — RFC bridge fallback'i tetiklenmiyordu.

**Kök sebep**: `sapRouter.ts` `describeRouterFailure()` sadece
`returnCode === -94` durumunda "izin reddi" olarak sınıflandırıp
`launcher.ts`'in aradığı `NIEROUT_PERM_DENIED`/`-94` işaretini mesaja
koyuyordu. Bu sistemde router **-93** döndürdü — SAP'nin resmi NI hata kodu
tablosunda (Note 63342) -93 aslında `NIEROUT_INTERN` (router-içi genel hata)
anlamına gelir, AMA bu router'ın gerçek yanıt metni ("route permission
denied") kod numarasından bağımsız olarak izin reddini açıkça söylüyordu.
Yani kod numarası router sürümüne göre değişebiliyor, metin değişmiyor —
sadece `-94` kontrolü kırılgan çıktı.

**Çözüm**: `sapRouter.ts`'e `isPermissionDeniedDetail(returnCode, detail)`
eklendi — `returnCode === -94` VEYA router'ın döndürdüğü ham detay metninde
(regex, case-insensitive) `"permission denied"` geçiyorsa izin reddi olarak
sınıflandırılıyor (kod numarasına bakılmaksızın). `describeRouterFailure()`
artık bu ortak fonksiyonu kullanıyor ve mesaja her zaman `ROUTER_PERM_DENIED`
marker'ını (yeni, `NIEROUT_PERM_DENIED`/`-94` ile birlikte, geriye
uyumluluk için) yazıyor. Yeni **export edilen**
`isRouterPermissionDeniedMessage(message)` — `launcher.ts`'teki eski yerel
`isRouterPermissionDenied()` fonksiyonu silindi, artık bu tek doğruluk
kaynağına delege ediyor (`const isRouterPermissionDenied =
isRouterPermissionDeniedMessage`) — mantık iki dosyada ayrı ayrı
yaşamıyor/kayamıyor.
- `launcher.ts`/`sap-context.md`'deki kullanıcıya görünen "-94
  NIEROUT_PERM_DENIED" metinleri de genelleştirildi ("router sürümüne göre
  -94/NIEROUT_PERM_DENIED veya -93 gibi farklı bir return_code ile
  bildirilebilir, ikisi de aynı anlama gelir") — agent artık sadece -94
  gördüğünde değil, metinde "permission denied" gördüğünde de doğru teşhise
  ulaşıyor.
- **Sonradan (2026-09-05) daraltıldı**: geriye uyumluluk için duran üçüncü
  koşul `message.includes("-94")` idi ve fazla genişti — hata mesajında host
  adı da geçtiği için `sapqas-94.firma.local` gibi bir ad testi geçiriyor,
  router'ı sadece ERİŞİLEMEZ olan bir sistemde launcher izin reddi sanıp RFC
  bridge'i başlatmaya kalkıyor ve kullanıcı gerçek sebebi hiç görmüyordu.
  Artık `BARE_94_REGEX = /(^|[^\w.\-])-94($|[^\w.\-])/`: `return_code=-94` ve
  `(-94,` geçiyor, `sapqas-94` ve `-940` geçmiyor.
- `npm run typecheck` ve `npm run build` temiz geçti.
- **Not**: `-93`'ün SAP'nin resmi tablosunda farklı bir anlama (NI-internal
  error) gelmesi kasıtlı olarak görmezden gelinmedi — kontrol sadece kod
  numarasına değil, gerçek router metnine bakıyor, bu yüzden gerçekten
  ilgisiz bir -93 (ör. router'ın kendi içinde çöktüğü bir durum, metninde
  "permission denied" GEÇMEYEN) hâlâ genel/açıklamasız hata olarak kalır,
  yanlışlıkla RFC bridge moduna düşürülmez.

## Bilinen Eksikler / Gelecek İşler (kullanıcıya önerildi, henüz yapılmadı)

- ~~`.conn_adt` şifre şifrelemesi (Electron `safeStorage`).~~ — **KISMEN
  ÇÖZÜLDÜ (2026-08-29)**: `AppConfig.lastCredentials` (config.json'daki SAP
  şifreleri) artık `safeStorage` ile şifreleniyor, bkz. "Uygulama Genelinde
  Eksik Denetimi" bölümü. `.conn_adt` dosyasının KENDİSİ hâlâ düz metin —
  bu BİLEREK değiştirilmedi (dış tüketicileri var, aşağıda detay).
- ~~Otomatik güncelleme (`electron-updater`).~~ — bu madde ESKİMİŞ, aşağıdaki
  "GitHub'a Taşınma + Otomatik Güncelleme" bölümünde çok önce tamamlandı.
- Aktivite/audit log (kim ne zaman hangi sisteme bağlandı) — sadece son 10 bağlantı `AppConfig.connectionHistory`'de tutuluyor, kalıcı/detaylı bir audit log değil.


---

## Kronolojik Geliştirme Geçmişi

2026-08-14 tarihinden itibaren ayrıntılı kronolojik geliştirme notları
ayrı bir arşiv dosyasına taşındı:

**[docs/gecmis/PROJE-BILGI-gecmis.md](docs/gecmis/PROJE-BILGI-gecmis.md)**