# NTT Studio (aXet SAP Launcher)

SAP sistemlerine bağlanmayı, bağlandığın sistem üzerinde **axet.code** ile
sohbet ederek çalışmayı ve SAP GUI'yi otomatikleştirmeyi tek pencerede
toplayan masaüstü uygulaması.

> Depo adı hâlâ `axet-sap-launcher`; uygulamanın kendisi **NTT Studio**
> adıyla paketleniyor. İkisi aynı proje.

## Modüller

Soldaki dikey çubukta dört mod var:

| Mod | Ne yapar |
| --- | --- |
| **Axet Chat** | Bağlandığın sistem bağlamında sohbet — asıl çalışma ekranı |
| **aXet SAP Logon** | Müşteri/sistem ağacı, bağlanma, proje klasörü |
| **Ajanlar** | Çoklu ajan ekipleri — akış, terminal, ofis, dosyalar |
| **Uygulamalar** | Hazır iş akışları — FS/TS, BBP, RAP Companion ve daha fazlası |

Rayın altında: **Hazırlık** (proje reçetesi, danışman rolü/yetenekler, ortam
teşhisi, ajana giden bağlam), **Uygulama Bağlantıları** (Outlook/SharePoint
gibi aXet bağlayıcıları), tema, dil ve ayarlar.

## Özellikler

**Bağlantı**

- SAP Logon'un `SAPUILandscape.xml` dosyasını otomatik okuyup müşteri/sistem
  ağacını gösterir (network include dosyaları dahil).
- Sisteme tıklayınca ADT (SAP REST API) endpoint'ini otomatik keşfeder,
  girilen kimlik bilgilerini gerçek bir HTTP isteğiyle doğrular.
- SAProuter üzerinden bağlanan sistemler için native NI_ROUTE protokol
  desteği + RFC bridge fallback'i.
- SAML SSO ile giren Cloud/BTP sistemlerde tarayıcı girişi otomatik yürür,
  oturum çerezi uygulamaya geri alınır.
- Doğrulanmış bağlantı bilgilerini bir proje klasörüne yazar
  (`.conn_adt`, `adt-tool.ps1`, `sap-context.md`).
- SAP toolkit yeteneklerini (65 skill) danışman rolüne göre otomatik olarak
  proje klasörüne kopyalar: ADT salt-okunur araçları, abapGit teslim akışı,
  danışmanlık döngüsü (talep kapsamı → geliştirme → devir → arıza analizi),
  Office doküman araçları, S/4HANA dönüşüm kapsamı, ATC toplu düzeltme,
  Celonis, Datasphere ve SAP ekosistem paketleri (UI5/CAP/Basis/otomasyon).
  Skill klasörünün dışında duran paylaşılan dosyalar (`lib/`, `scripts/`) da
  birlikte kurulur.
- Manuel sistem ekleme/düzenleme/silme, JSON dışa/içe aktarma.
- Sistem önem derecesi etiketleme (DEV/QA/PRD) ve otomatik tahmin.
- Bağlantı geçmişi, açılışta toplu erişilebilirlik taraması.

**Hazırlık**

- Proje reçetesi, danışman rolü + yetenekler, ortam teşhisi ve ajana giden
  bağlam dosyası tek ekranda; genişliğe göre 1/2/3 sütun.
- Danışman rolü uygulamanın **ilk açılışında** zorunlu olarak sorulur (iki
  seçenek: modül / teknik), **kalıcıdır** ve bütün SAP sistemleri için
  geçerlidir; Hazırlık ekranında yalnızca kilitli olarak görünür.
- Seçilen role göre yetenekler **gerçekten değişir**: role ait olmayanlar
  projeden kaldırılır, ait olanlar kurulur.
- Uygulama bağlantılarının tur başına bağlam maliyeti, bağlayıcı **türüne
  göre** ölçülmüş sayılarla gösterilir; ölçülmemiş tür varsa tahmin
  olduğu açıkça yazılır.

**Sohbet (Axet Chat)**

- Bağlandığın sistem için doğrudan sohbet açılır; her sohbet axet-code
  headless köprüsü üzerinden kendi oturumunu kullanır.
- Sohbetler sisteme göre gruplanır, projelere ayrılabilir.
- Sohbetin yanında canlı dosya paneli: ajanın dokunduğu dosyaları görürsün.
- Ajanın hangi aracı çalıştırdığı, kaçıncı adımda olduğu ve ne kadar
  sürdüğü canlı göstergede yazar.
- `/model`, `/agent`, `/clear` slash komutları ve hata açıklamaları.

**Genel**

- Ajanlar ekranı: çoklu ajan ekipleri, akış, terminaller, ofis, dosyalar.
- Uygulamalar ekranı: SAP Activate fazlarına göre gruplu hazır iş akışları.
- VS Code tarzı Dosya Gezgini + dosya önizleme (`.docx`, metin, resim).
- Türkçe/İngilizce arayüz.
- Otomatik güncelleme (GitHub Releases üzerinden, `electron-updater`) —
  depo public olduğu için **token gerekmez**.

## Teknoloji Yığını

Electron 44 + React 18 + TypeScript, Tailwind CSS, `electron-vite` build
sistemi, `@lydell/node-pty` + `@xterm/xterm` (ajan terminalleri),
`better-sqlite3` (axet-code oturum veritabanını okumak için),
`fast-xml-parser`, `mammoth` (docx önizleme).

## Geliştirme

```bash
npm install
npm run dev          # electron-vite dev (hot reload)
npm run typecheck    # tsc --noEmit, web + node projeleri ayrı ayrı
npm run build         # sadece derle
npm run build:win      # derle + electron-builder --win (dir + portable + nsis)
```

## Kurulum (kullanıcılar için)

En son sürümü [Releases](https://github.com/tufansasmaz/axet-sap-launcher/releases)
sayfasından indir:

- **`NTT-Studio-Setup-X.Y.Z.exe`** — kurulum dosyası, masaüstü/başlat
  menüsü kısayolu oluşturur. **Otomatik güncelleme sadece bu yolla kurulan
  sürümlerde çalışır.**
- **`aXet-Studio-X.Y.Z-portable.exe`** — kurulum gerektirmeyen tek
  dosya (güncelleme almaz).

Dosyalar imzalanmıyor; Windows SmartScreen ilk çalıştırmada uyarı
gösterebilir ("Daha fazla bilgi" → "Yine de çalıştır").

Detaylı kullanım için [`KULLANIM-REHBERI.md`](./KULLANIM-REHBERI.md)'ye,
mimari/geliştirici notları için [`PROJE-BILGI.md`](./PROJE-BILGI.md)'ye bak.

## Lisans

Bu proje NTT DATA bünyesinde geliştirilmiştir, dahili kullanım
amaçlıdır.
