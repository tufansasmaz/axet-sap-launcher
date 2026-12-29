# NTT Studio — Kullanım Rehberi

Bu uygulama, SAP Logon'da tanımlı müşteri/sistem listeni okuyup seçtiğin
sisteme bir tık ile bağlanmanı, ardından o sistem üzerinde **axet.code ile
sohbet ederek** çalışmanı sağlar. Amaç: her SAP sistemine bağlanırken
host/port/ADT URL keşfi, kimlik doğrulama, sertifika güveni gibi işleri
elle tekrar tekrar yapmak zorunda kalmamak.

> Uygulamanın adı **NTT Studio**. Depo ve eski belgelerde geçen "aXet SAP
> Launcher" aynı uygulamanın önceki adı; SAP Launcher artık uygulamanın
> içindeki modüllerden biri.

## Soldaki Ray — Modüller

Sol paneldeki mod seçiciden (2×2) modüller arasında geçersin:

- **Sohbet** (**Ctrl+1**) — Asıl çalışma ekranı. Bağlandığın sistem bağlamında
  sohbet edersin (arkada çalışan araç `axet-code`).
- **Logon** (**Ctrl+2**) — Müşteri/sistem ağacı, bağlanma, proje klasörü.
- **Ajanlar** (**Ctrl+3**) — Birden çok yapay zekâ ajanını kendi
  terminallerinde yan yana çalıştırırsın; ayrıntı: "Ajanlar Ekranı".
- **Uygulamalar** (**Ctrl+4**) — FS, BBP, test senaryosu, RAP gibi hazır işler;
  arka planda axet.code'da çalışır. Ayrıntı: "Uygulamalar Ekranı".

Sol panelin altında **Pano**, **Hazırlık** ve **Uygulama Bağlantıları**
düğmeleri durur. Pano bir mod değildir: açıkken soldaki liste son modunda
kalır. Ayrıntı: "Pano Ekranı".

Rayın altında **Hazırlık** (stetoskop ikonu), hemen altında **Uygulama
Bağlantıları** (fiş ikonu — Outlook/SharePoint gibi aXet bağlayıcıları),
açık/koyu tema, dil (TR/EN) ve **Ayarlar** var. Bağlayıcılardan en az biri
bağlıysa fiş ikonunun üstünde küçük bir nokta belirir. Bu pencere **Esc**
ile kapanır.

## Hazırlık Ekranı

Stetoskop ikonu, bir tur başlamadan önce doğru olması gereken her şeyi tek
ekranda toplar.

En üstte **Hazır mısın?** listesi durur: dört adım (dil ve rol, proje
klasörü, axet.code, en az bir SAP bağlantısı) tek sütunda, her satırda kısa
bir açıklama ve tek bir **Şimdi yap** düğmesi. Eksik adımlar listenin
başına çıkar ve vurgulanır, tamamlananlar sade kalır. Ortam teşhisi
sürerken axet.code satırında "Denetleniyor…" yazar; dört adım da tamamsa
liste tek satırlık "Her şey hazır" özetine iner.

Altındaki **Ayrıntılar** geniş ekranda iki sütundur — solda makine (ortam
teşhisi, ajanın gördüğü dosya), sağda senin verdiklerin (reçete,
yetenekler); dar ekranda tek sütun:

- **Proje reçetesi** — Ajanın bu projede neyi bileceği. Müşteri, kapsam,
  kısıtlar; sen yazarsın, ajan her turda okur.
- **Yapay zekâ yetenekleri** — Danışman rolü ve o role ait yetenekler
  (aşağıda ayrıntılı).
- **Ortam teşhisi** — Makine bu işi taşıyabiliyor mu (axet-code sürümü,
  Python, RFC bileşenleri, disk). Sorunlu satırlar listenin başındadır ve
  kartın başlığında sorun sayısı yazar. Bir arıza varsa raydaki stetoskop
  ikonunun üstünde nokta belirir.
- **Ajan ne görüyor** — `sap-context.md` dosyasının kendisi. Ajana giden
  bağlamı doğrulamak için okunur.

### Danışman rolü ve yetenekler

**Uygulamayı ilk açtığında** karşına çıkan ilk pencere bunu sorar: modül
danışmanı mısın, teknik danışman mı? İki seçenek var, üçüncüsü yok.

Bu pencerenin üç kuralı var ve bilerek böyle:

- **Zorunludur.** İptal düğmesi yoktur, önceden seçili bir rol gelmez.
  Bir rol seçmeden onay düğmesi açılmaz.
- **Bir kere sorulur.** Daha önce rol seçilmişse bir daha çıkmaz.
- **Kalıcıdır.** Seçtiğin rol sonradan değiştirilemez — ne Hazırlık
  ekranından ne başka bir yerden. Hazırlık ekranında rolün yalnızca
  kilit ikonuyla **yazar**.

Rol yalnızca bir etiket değil — ajanın müşteri sisteminde
**yapabileceklerini** belirler, çünkü ajan sadece kurulu yetenekleri
kullanabilir. Seçimin **bağlandığın bütün SAP sistemleri** için geçerlidir;
sistem başına ayrı bir rol yoktur.

- **Modül danışmanı** seçersen sisteme yazan hiçbir yetenek kurulmaz.
  **Teknik danışman** seçersen kod denetimi, ekran üretimi ve abapGit de
  kurulur.
- Sayılarla: modül danışmanı 36, teknik danışman 46 yetenek alır; katalogda
  toplam 65 var. İkisinin de aldığı **danışmanlık döngüsü** paketi şunları
  kapsıyor: talep kapsamı çıkarma (`sap-cr-scope`), devir dosyası
  (`sap-cr-handover`), arıza analizi (`sap-incident`), mevcut durum
  dokümanı (`as-built-doc`), test senaryoları (`test-scenarios`), S/4HANA
  dönüşüm kapsamı (`conversion-scope`) ve SAP GUI ekran yakalama
  (`sapgui-screenshots`). Teknik danışman ayrıca ATC toplu düzeltme,
  Datasphere ve UI5/CAP/Basis/otomasyon paketlerini alır; modül danışmanı
  iş süreç dokümanı (`bbp-creator`), son kullanıcı kılavuzu
  (`sap-enduser-doc`) ve Celonis modelleyicisini alır.
- Onaylamadan önce pencerede, seçtiğin rolle hangi yeteneklerin kurulacağı
  ad ad listelenir. Kararı listeye bakarak ver.
- Katalogdan elle kurduğun yetenekler role bağlı değildir; onlar her iki
  rolde de kurulabilir ve kaldırılabilir.
- **`sapgui-screenshots` canlı sistemde dikkat ister.** Bu yetenek ADT'ye
  değil, açık duran SAP GUI penceresine bakar ve gezinmek için gerçek
  tuşlara basar (Enter, F8, alan doldurma). Yani salt-okunur kapının
  dışındadır. Kural: PRD'de yalnızca görüntüleme işlemleri (SE16 display,
  ST22, SE09 görüntüleme) yakalanır; kılavuz için işlem adımı gerekiyorsa
  DEV/QA'da yakalanır. Yanlışlıkla basılan bir Kaydet geri alınamaz.
- **`sap-enduser-doc` ek kurulum ister.** HTML/PDF kılavuz üretmek için
  Node 18+, skill klasöründe bir `npm install` (playwright, marked, sharp,
  mermaid) ve yerel bir Chromium gerekir. Bunların hiçbiri uygulamayla
  gelmiyor ve otomatik kurulmuyor. Kullanmadan önce skill klasöründe
  `node scripts/precheck.js` çalıştır; eksikleri o söyler.
- Doğru seçmek önemli: dar rol ajanı iş yapamaz hâle getirir, geniş rol ise
  müşteri sisteminde istemediğin bir yeteneği masaya koyar. Değiştirme
  şansın olmadığı için uyarı da o pencerededir.

### Uygulama Bağlantıları

Fiş ikonundaki pencerede Outlook ve SharePoint tek sütunlu bir liste olarak
durur: her satırda durum rozeti (Bağlı / Bağlı değil / Başarısız /
Bağlanıyor), son doğrulamanın sonucu ve tarihi, sağda tek eylem
(**Bağlan** ya da **Bağlantıyı Kes** + yeniden doğrula). Doğrulama
başlatılamazsa (ör. axet-code süreci açılamadı) hata satırda yazar ve rozet
"Başarısız" olur; "Bağlantıyı Kes" kaydedilemezse satır yeniden "Bağlı"
gösterir — ekran diskteki hâlden farklı bir şey söylemez.

### Tur başına bedel (Uygulama Bağlantıları)

Fiş ikonundaki pencerede, açık bağlayıcıların bir tura ne kadar bağlam
maliyeti getirdiği yazar. Sayı artık kayıt başına sabit değil, **bağlayıcı
türüne göre**: ölçülen değerler Outlook 25, SharePoint 17 araç
(2026-09-08'de bağlayıcı penceresinden okundu). Toplam, açık kayıtların
kendi sayılarının toplamıdır; kapalı kayıtlar sayıya girmez. Henüz
ölçülmemiş türde bir bağlayıcı varsa ölçülenlerin ortalaması kullanılır ve
ekranda **bunun bir tahmin olduğu açıkça yazar**.

## SAP Launcher Ne Yapar (özet)

1. Bilgisayarındaki **SAP Logon** (SAPUILandscape.xml) dosyasını okur,
   müşteri/sistem ağacını sol panelde gösterir.
2. Bir sisteme tıklayıp "axet.code'da Aç" dediğinde:
   - Sistemin gerçek ADT (REST API) adresini otomatik bulur (SAPGUI dispatcher
     portundan HTTPS/ICM portunu hesaplar, doğru host'u DNS/redirect ile
     doğrular).
   - Girdiğin kullanıcı adı/şifreyle SAP'a gerçek bir istek atıp kimlik
     bilgilerini **doğrular** (başarısızsa terminal açmaz, hatayı gösterir).
   - Sertifika güvenilir değilse Windows sertifika deposuna otomatik ekler.
   - Belgelerim klasöründe (ayarlardan değiştirilebilir) müşteri/sistem
     adına göre bir alt klasör açar, içine bağlantı bilgilerini ve SAP
     araçlarını (skill'ler) yerleştirir.
   - Uygulama **axet.code modülüne geçip bu sistem için bir sohbet açar**
     — harici bir pencere açılmaz. Doğrudan yazmaya başlayabilirsin.
   - Gömülü terminale hâlâ ihtiyacın olursa alt panelden ulaşırsın; her
     bağlantı orada kendi sekmesinde birikir.

## Ekranın Bölümleri

- **Üst arama çubuğu**: Müşteri/sistem adına göre anlık filtre.
  **Ctrl+F** (veya Cmd+F) her an arama kutusuna atlar; kutudayken **Esc**
  veya yanındaki **X** ile aramayı tek tıkla temizlersin.
- **Sistem Ekle**: SAP Logon'da olmayan bir sistemi (örn. bir BTP/Cloud
  sistemi veya farklı bir on-premise sistemi) elle eklemek için.
- **SAP Logon'dan Getir**: SAP Logon dosyanda yaptığın değişiklikleri (yeni
  eklenen sistemler vb.) yeniden okur.
- **Güneş/Ay ikonu**: Açık/koyu tema.
- **Ayarlar**: Proje klasörü, axet.code komutu, terminal tipi,
  SAP Logon dosya yolu gibi ayarlar.
- **Alt panel — Gömülü Terminal**: Bir sisteme bağlandığında burada yeni
  bir sekme açılır; birden fazla sisteme bağlanırsan hepsi burada sekme
  sekme birikir. Sekmeye tıklayınca o terminale geçersin, X ile kapatırsın,
  panelin üstündeki oku tıklayarak paneli tamamen kapatıp açabilirsin,
  panelin üst kenarından sürükleyerek yüksekliğini ayarlayabilirsin.
  **Terminal bölmeleri**: her terminal başlık çubuğundaki "Sağa böl" / "Alta
  böl" düğmesiyle bölünebilir; bölmeleri başlıktan sürükleyip kenara bırakarak
  yeniden düzenleyebilirsin. Her bölmeye ayrı **ad ve renk** verilebilir.
  **Yazı boyutu**: Ctrl+Tekerlek ya da Ctrl+= / Ctrl+- / Ctrl+0 ile bölme
  başına ayarlanır, diğer bölmeler etkilenmez. Küçültülen bölmeler altta
  şerit hâlinde görünür.
- **Sol panel — Son Bağlanılanlar**: Arama kutusu boşken sol panelin en
  üstünde en son bağlandığın (en fazla 5) sistem, en yeniden en eskiye
  görünür. Tıklayınca doğrudan o sisteme geçer.
- **Sol panel — Müşteri/sistem ağacı**: Yanındaki renkli nokta erişilebilirlik
  durumunu gösterir (gri=bilinmiyor, sarı=kontrol ediliyor, yeşil=erişilebilir,
  kırmızı=erişilemiyor/VPN sorunu). Uygulama açılışta/listeyi yeniden
  yüklediğinde **tüm sistemleri otomatik ve paralel olarak** tarar — noktalar
  kendiliğinden dolar, tek tek tıklayıp kontrol etmen gerekmez.
  **Klavye ile gezinebilirsin**: ağaca tıkladıktan/Tab ile geçtikten sonra
  **↑/↓** satırlar arasında gezinir, **→/←** bir klasörü açar/kapatır,
  **Enter** (veya Space) odaktaki klasörü açar-kapatır ya da odaktaki
  sisteme geçer. Fare ile tıklamak da klavye odağını o satıra taşır —
  ikisini birbirine geçişli kullanabilirsin.
- **Sağ panel**: Seçili sistemin detayları, en son ne zaman bağlandığın
  ("Son bağlantı: 3 saat önce" gibi, hiç bağlanılmadıysa "Henüz
  bağlanılmadı") ve "axet.code'da Aç" butonu. ADT adresi/host:port ve
  UUID satırlarının yanındaki kopyala ikonuyla bu değerleri tek tıkla
  panoya alabilirsin.

## SAP Araç Sekmeleri

Sistem detay paneli beş sekmeye ayrılmıştır. SAP gerektiren sekmeler
(Transportlar, Karşılaştır, Monitör, Gezgin) yalnızca o sisteme **bağlıyken**
etkindir; bağlı değilken sekmeler soluk görünür ve üzerine gelince neden
görüntülenmediğini açıklayan bir ipucu çıkar.

Seçili sekme, sistem başına tarayıcı yerel belleğine kaydedilir; sistemi
değiştirip geri döndüğünde son bıraktığın sekmede açılır.

**Tüm sekmeler yalnız salt okunur.** Oluşturma, silme veya herhangi bir yazma
işlemi yapılmaz; yazma yolu her zaman NTT Studio onay kapısından geçer.

### Monitör sekmesi

Bağlı sistemin anlık durumunu gösterir. İçerik **otomatik yüklenir**; "Yenile"
düğmesiyle güncellenebilir.

**Son Kısa Dump'lar** — `adt_dumps` ile çekilen son 10 kısa dump. Her satırda:
- Hata başlığı (örn. `SYNTAX_ERROR`, `ACCESS_VIOLATION`)
- Tarih

Dump'ın **değer, stack veya kullanıcı** bilgileri hiçbir zaman ekranda
gösterilmez (veri gizliliği kuralı). "Sohbette incele" düğmesine basınca
dump başlığı (yalnız başlık) sohbet taslağına eklenir; gönderme işlemi
sana bırakılır.

**İptal Edilen Arka Plan İşleri (son 24 saat)** — `TBTCO` tablosundan
`STATUS='A'` olan işler. Her satırda: iş adı (JOBNAME) ve başlangıç tarihi/saati.
Kullanıcı adı kolonu hiçbir zaman gösterilmez.

### Gezgin sekmesi

ABAP nesnelerini paket ya da ada göre göz atmana olanak tanır.

**Paketi Aç** — Paket adını (örn. `ZPACK`, `$TMP`) yaz ve `Paketi Aç`
düğmesine bas. Paketin nesne listesi alt alta sıralanır.

**Nesne Ara** — Joker destekli nesne adı (örn. `ZCL_*`, `Z_MY_*`) girerek
`Ara` düğmesine bas. Arama `adt_search` ile yapılır.

Listedeki bir nesneye tıklayınca aşağıda üç alt sekme açılır:

| Sekme | İçerik |
|---|---|
| **Kaynak** | `adt_get_source` ile alınan ABAP kaynak kodu, sözdizimi vurgulamalı |
| **Nerede Kullanılıyor** | `adt_where_used` sonuçları: kullanan nesnelerin adı ve tipi |
| **Sürüm Geçmişi** | `adt_revisions`: değişiklik tarihi ve sürüm bilgisi |

Her sekme ilk açıldığında tembelce yüklenir (başka sekmeye hiç geçmediysen o
sekmenin verisi çekilmez). "Sohbette açıkla" düğmesiyle nesne adı ve tipi
sohbet taslağına eklenir; gönderme işlemi sana bırakılır.

Güvenlik notu: paket ve nesne adı girdisi yalnız güvenli karakterlere izin
verir (SQL enjeksiyon koruması). Sorgu asla veri tablosuna gitmez; yalnız
DDL/kaynak nesne bilgisi okunur.

## Transportlarım ve Sistem Karşılaştırma

Bu iki sekme, bağlı sistemin sağ panelinde (sistem detay bölümü) bulunur.
**Yalnız salt okunur** — oluşturma, silme veya herhangi bir yazma işlemi
yapılmaz.

### Transportlarım

Panele girince o sistem için açık (değiştirilebilir, durum D) transport
isteklerin listesi yüklenir. Her satırda:

- Transport numarası ve durum harfi (D = değiştirilebilir, R = yayınlandı,
  L = kilitli)
- Açıklama, sahip (CTS'teki AS4USER), hedef sistem (TARSSYSTEM)

Bir satıra tıklayınca o transport'un e071 nesneleri açılır: program kimliği,
nesne tipi ve nesne adı. Yenile düğmesiyle liste manuel olarak tazelenebilir.

> **Not:** ADT sunucusu çalışmıyorsa veya sistem bağlı değilse panel boş
> durum gösterir; hata mesajı görürsen sisteme yeniden bağlanmayı dene.

### Sistem Karşılaştırma

En az iki sisteme aynı anda bağlıyken bu kart görünür.

1. **Sol Sistem** ve **Sağ Sistem** açılır listesinden iki sistemi seç.
2. **Nesne Tipi** (Sınıf, Program, Fonksiyon Modülü, CDS Görünümü veya
   Tablo Yapısı) seç.
3. **Nesne Adı** alanına nesne adını yaz (büyük harfe çevrilir).
4. Sınıf karşılaştırmasında hangi bölümün gösterileceğini seçebilirsin
   (Tümü, Ana, Tanımlar, Gerçeklemeler, Test Sınıfları). Fonksiyon
   modülü için Fonksiyon Grubu adı gerekir.
5. **Karşılaştır** düğmesine bas.

Sonuç olarak:
- **Aynı** — iki sistemde kaynak birebir aynı.
- **Farklı (N satır)** — kaç satırın değiştiği ve yan yana fark
  tablosu (sol=silinmiş/kırmızı, sağ=eklenen/yeşil, değişen=sarı).
- **Sol/Sağ sistemde yok** — nesne yalnız bir tarafta mevcut.

PII güvencesi: **tablo içeriği değil yalnız kaynak/yapı** okunur —
`adt_get_source` çağrısı yapılır, `adt_sql` ile veri seçilmez.

## Manuel Sistem Ekleme/Düzenleme/Silme

SAP Logon'da olmayan sistemler (örn. bir müşterinin BTP ABAP Environment'ı)
"Sistem Ekle" ile eklenebilir:

- **On-Premise**: Host (IP/hostname) ve SAPGUI DIAG portu ver — ADT adresi
  otomatik keşfedilir (SAP Logon sistemleri gibi).
- **BTP / Cloud**: Doğrudan ADT/sistem URL'ini yapıştır. Keşif yapılmaz,
  URL'e direkt bağlanılır.

Manuel eklenen sistemler sol panelde **"Manuel Eklenen Sistemler"** grubunda,
her zaman listenin en üstünde görünür. Bir manuel sistemi seçtiğinde sağ
panelde başlığın yanında **Düzenle** ve **Sil** butonları çıkar:

- **Düzenle**: Aynı formu, mevcut bilgilerle dolu şekilde açar; bilgileri
  güncelleyip kaydedebilirsin.
- **Sil**: Sistemi listeden kalıcı olarak kaldırır — geri alınamayacağı için
  önce bir onay penceresi çıkar.

Manuel sistem listeni bir JSON dosyasına **dışa aktarıp** başka bir
bilgisayara/kullanıcıya **içe aktarabilirsin** — Ayarlar penceresindeki
"Manuel Sistemler" bölümünden (bkz. aşağıdaki Ayarlar bölümü).

## Sistem Önem Derecesi (DEV / QA / PRD)

Sağ panelde her sistemin üstünde bir **önem derecesi** rozeti (DEV/QA/PRD)
görebilirsin:

- Sistem adında/ID'sinde "PRD", "PROD", "QA", "TEST", "DEV" gibi kalıplar
  varsa uygulama otomatik bir tahminde bulunur (rozetin yanında
  "(otomatik tahmin)" yazar).
- Sağ paneldeki **DEV / QA / PRD** butonlarına tıklayarak bu tahmini
  değiştirebilir veya elle atayabilirsin — bu tercih kalıcıdır (bilgisayarda
  saklanır), tekrar seçmen gerekmez. "Temizle" ile elle atanmış etiketi
  kaldırıp otomatik tahmine dönebilirsin.
- Bir sistem **PRD** olarak işaretliyse, "axet.code'da Aç" butonunun
  üzerinde belirgin bir **uyarı** görünür — yanlışlıkla production'a
  bağlanma riskini azaltmak için.
- Bu etiketler sadece görsel bir hatırlatmadır; bağlantı davranışını
  değiştirmez.

### Yorum / Not alanında şifre

Sistem kartındaki **Yorum / Not** alanı düz metin saklanır. Notta şifreye
benzeyen bir şey varsa — "şifre/parola/password/pwd: …" gibi bir satır ya da
kullanıcı adı satırının hemen altındaki tek kelimelik satır — ekranda
**maskeli** (••••) görünür; üstteki **Göster** ile açıp düzenleyebilir,
**Gizle** ile yeniden maskeleyebilirsin. Not silinmez ya da değiştirilmez;
böyle bir notu kaydedince "şifre içeriyor gibi" uyarısı çıkar. Şifreyi
burada değil, bağlanma penceresinde (şifreli saklanır) tut.

## Sisteme Bağlanma (Kimlik Bilgileri)

"axet.code'da Aç" dediğinde bir kimlik bilgisi penceresi açılır:

- **Kullanıcı Adı / Şifre / Client**: Bu alanlara normal şekilde
  **yapıştırma (Ctrl+V) yapabilirsin** — kopyala/yapıştır tüm alanlarda
  çalışır. Şifre alanının yanındaki göz ikonuyla yazdığını görünür/gizli
  yapabilirsin (yanlış girip girmediğini kontrol etmek için).
- Daha önce bu sisteme bağlandıysan kullanıcı adı ve client otomatik
  doldurulur (şifre SAP Logon'daki Memo alanında saklıysa o da gelir).
  **Client**, SAP Logon landscape tanımında kayıtlıysa ilk bağlantıda da
  otomatik gelir.
- **Dil**: Bağlantıda kullanılacak SAP GUI oturum dili (varsayılan **EN**;
  en çok 2 harf, otomatik büyük harf). SAP sistemine giden `saplanguage`
  parametresidir.
- **Cloud/BTP sistemlerde Client alanı boş bırakılabilir** — boş
  bırakılırsa uygulama otomatik olarak varsayılan bir client (100) atar,
  tekrar sormaz. Bu, bazı ADT uçlarının client parametresi istemesinden
  kaynaklanan hataları önler; sistemin "gerçek" client'ı olduğu anlamına
  gelmez.
- Kimlik bilgileri yanlışsa (401) veya sistem ağdan erişilemezse net bir
  hata mesajı gösterilir, hiçbir şey açılmaz.
- **Nerede açılacağı**: **Bağlan** bağlantıyı Ayarlar > Genel > "SAP
  sistemine bağlanınca" seçimine göre açar (varsayılan Sohbet; düğmenin
  solunda "Sohbette açılır" / "Ajan terminalinde açılır" yazar). Yanındaki
  ok tek seferlik başka bir yer seçtirir:
  - **Sohbette aç** — bağlantının klasörüne bağlı yeni bir sohbet (eski
    davranış).
  - **Terminalde aç (ajan)** — Ajanlar ekranına geçer, o sisteme bağlı
    alanda (yoksa boş seçili alanı bağlar, o da yoksa yeni alan açar)
    bağlantının klasöründe bir axet-code ajan bölmesi açar ve odaklar.
    Ajanın adı "<SID> ajanı" (ör. "ED1 ajanı"), rolü Varsayılan; Akış'a
    "SAP <SID> için ajan açıldı (<ekip>)" notu düşer — ajan seçili ekip
    değil o sisteme bağlı ekipteyse hangisi olduğunu buradan görürsünüz.
  - **Komut satırında aç** — aynı yerde, Ayarlar'daki kabukla (cmd/PowerShell)
    düz bir kabuk bölmesi. Bu bölmede (ya da herhangi bir kabuk bölmesinde)
    `axet-code`, `claude`, `codex`, `gemini` ya da Claude'un kurumsal
    başlatıcısıyla başlayan bir satırı Enter'la gönderirseniz bölme ajan
    olarak tanınır: ekip listesinde ve ofiste "kabukta başlatıldı"
    işaretiyle görünür, durumu okunur, Akış'a not düşer. Motor kapanıp
    kabuk istemi dönünce bölme yeniden düz kabuktur; kayıtlı düzende de
    kabuk olarak kalır (yeniden açılışta motoru tekrar başlatınca yine
    tanınır). Komutu ↑ (ya da F3/F8) ile geçmişten çağırıp Enter'a
    basarsanız satır tamponda görünmez; o zaman motorun açılış ekranı
    (axet-code başlığındaki "NTT DATA, Inc." + sürüm, Claude'un karşılama
    kutusu) 30 sn içinde görülünce bölme yine tanınır. Esc ile silinen satır
    (cmd/PowerShell) da sayılmaz. Bu bölmeye **Rol ver** ile rol ve kalıcı
    bellek verebilirsiniz: kayıt bölmede kalıcıdır (bölme kabuk kalır),
    motor her açıldığında rol ve bellek kullanılır; rolü olan kabuk ajanı
    ekip köprüsünde ve liderin listesinde rolüyle görünür.
  Üçünde de çalışma klasörü bağlantının klasörüdür; `.conn_adt`,
  `sap-context.md` ve QA/PRD salt okunur kuralı sohbettekiyle aynıdır.
  Ayar "Her seferinde sor" ise düğme **Bağlan…** olur ve menüyü açar.

### Aynı anda birden fazla sistem

Birden fazla sisteme **aynı anda** bağlı kalabilirsin (en çok 4). Yeni bir
sisteme bağlanmak öncekini düşürmez: her sistemin kendi ADT sunucusu (ilk
sistem 8787'de, sonrakiler 8800–8899 arasında boş bir portta), varsa kendi RFC
köprüsü (ilk 8788) ve DEV'de kendi onay oturumu vardır.

- **Başlık çubuğu**: her bağlı sistem bir çip (SID · client / kullanıcı ·
  kademe). Çipe tıklamak o sistemi **odağa** alır ve Logon'da gösterir; yeni
  sohbet ve ajan bölmesi odaktaki sistemin klasöründe açılır. Çipin **X**'i
  yalnızca o sistemi keser.
- **Her sohbet/bölme kendi sistemiyle çalışır**: sistem, sohbetin/bölmenin
  klasöründen belirlenir. DEV klasöründeki sohbet DEV'in sunucusuna, PRD
  klasöründeki PRD'ninkine gider; birinin anahtarı ötekini açmaz. QA/PRD salt
  okunur kuralı ve DEV yazma onayı sistem başınadır — onay penceresi hangi
  sistemin (SID / client / kullanıcı) yazması olduğunu söyler.
- **Logon**: bağlı her sistemin başlığında "Bağlı · client / kullanıcı"
  işareti ve "Ajan bu sistemde" öbeği (odakta olmasa da) görünür.
- **Sınır**: beşinci sisteme bağlanınca en uzun süredir kullanılmayan sistemin
  bağlantısı kesilir ve bağlantı mesajında adıyla söylenir.
- Bağlantıdan **önce** açılmış bir terminal o sistemin anahtarını görmez;
  bölmeyi yeniden aç.
- **Boştaki sistem uyur**: bağlı bir sistem Ayarlar → Genel → "Boştaki
  sistemin sunucusunu kapat" süresi boyunca (varsayılan 30 dk; Kapalı
  seçilebilir) hiç ADT isteği almazsa ADT sunucusu ve RFC köprüsü kapanır.
  Sistem bağlı listesinde kalır, çipinde **uyuyor** yazar. Çipe tıklayınca ya
  da o sistemin klasöründe yeni sohbet turu/bölme açılınca aynı portta, yeni
  bir anahtarla yeniden açılır. O sisteme bağlı **açık bir ajan bölmesi**,
  çalışan bir sohbet turu ya da **bekleyen bir onay** varsa sistem asla
  uyutulmaz (bölmenin anahtarı geçersiz kalırdı).

### Bağlantıyı kesmek ve başka sisteme geçmek

Başlık çubuğundaki sistem çipinin **X**'i o sistemin bağlantısını gerçekten
keser: o sistemin ADT sunucusu, varsa RFC köprüsü ve DEV onay oturumu kapanır;
öteki sistemlere dokunulmaz. Aynı sisteme yeniden bağlanmak köprüyü yeni
kimlik bilgileriyle yeniden başlatır; açık sohbet ve bölmelerin anahtarı
değişmez. Bağlantı bildirimindeki skill sayısı, projeye kopyalananlarla
birlikte genel klasördeki (`%LOCALAPPDATA%\axet-code\skills`) yetenekleri de sayar.

## Bağlandıktan Sonra Açılan Klasörde Ne Var

Her sistem için oluşturulan proje klasöründe:

- **`.conn_adt`**: Doğrulanmış bağlantı bilgileri (ADT URL, kullanıcı,
  şifre, client). **Asla paylaşma / commit etme** — otomatik `.gitignore`'a
  eklenir.
- **`adt-tool.ps1`**: PowerShell ile SAP'tan ADT üzerinden OKUMAK için basit bir
  yardımcı script (fallback). Salt okunur: yalnızca GET/HEAD gönderir.
- **`sap-context.md`**: axet.code'un session başında okuyacağı, sistemle
  ilgili tüm bilgiyi (müşteri, sistem, doğrulama notları, kullanılabilir
  skill'ler) içeren dosya. Sen bu dosyanın en altındaki "Notlar" bölümüne
  serbestçe not ekleyebilirsin — yeniden bağlanınca silinmez, korunur.
- **`.axet-code/skills/`**: SAP sistemine **yazan** yetenekler (abapGit
  teslim akışı, ekran üretimi) buraya, yani sistem başına kurulur — PRD
  sistemlerde bu yetenekler hiç kurulmaz, kapı burada. Diğer yetenekler
  genel klasörde durur (aşağıya bakın). Hepsi terminalde `%skill-adı`
  yazarak çağrılır.
- **`.axet-code/lib/` ve `.axet-code/scripts/`**: Skill'lerin ortak
  kullandığı Python dosyaları. Bunlar tek bir skill'e ait olmadığı için
  `skills/` klasörünün *dışında* durur ve ihtiyaç duyan bir yetenek
  kuruluysa birlikte kopyalanır. `lib/redact.py` doküman üretiminde
  TCKN/vergi numarası maskelemesini (`--redact-pii`) yapan dosyadır; bu
  klasörü elle silme, maskeleme sessizce devre dışı kalır. Rol değişip
  ihtiyaç duyan yetenekler kaldırıldığında uygulama bunları da temizler
  (yalnızca kendi bıraktığı kopyayı — senin koyduğun aynı adlı bir klasöre
  dokunmaz).

### Genel yetenekler (`%LOCALAPPDATA%\axet-code\skills`)

SAP sisteminde **hiçbir değişiklik yapmayan** yetenekler proje klasörüne
değil, axet.code'un genel klasörüne kurulur. Sebebi basit: bir SAP sistemine
bağlı olmayan düz sohbetler hiçbir proje klasöründe çalışmaz, dolayısıyla
eski kurguda o sohbetler **tek bir yetenek bile göremiyordu**.

- Kurulum **rolü seçtiğiniz anda** olur; sisteme bağlanmayı beklemez.
- Uygulama güncellenince (yeni toolkit sürümü) ya da klasör elle silinince
  açılışta kendiliğinden tazelenir.
- **Ayarlar → Yapay zekâ yetenekleri → Genel yetenekler → Yönet** ile listeyi
  görebilir, istemediğiniz yeteneği kapatabilirsiniz. Kapatılan yetenek
  diskten kaldırılır.
- Liste üç kümede gösterilir: **Ortak** (iki rolün de kullandıkları), **Modül
  danışmanı** ve **Teknik danışman**. Rolünüzün dışındaki yetenekler
  görünür ama **kilitlidir** — açılamazlar. Rol seçimi kalıcıdır ve bu ekran
  rolün verdiğini kısabilir, genişletemez.
- Bir anahtarı çevirdiğinizde açık sohbet oturumları kapatılır: axet.code
  yetenek listesini yalnızca süreç açılışında okur, kapatılmasa değişiklik
  aynı sohbette hiçbir şeyi değiştirmezdi.

## Axet Chat Sohbet Ekranı

Bir sisteme bağlandıktan sonra asıl çalışma burada yapılır. Sol kenar
çubuğunda **Yeni sohbet** ve **Yeni proje** düğmeleri, altında sohbet
listesi ve bağlanılan sistemler var.

- **Her mesaj kısa ömürlü bir `axet-code run` süreciyle çalışır** (görünmez,
  TUI/PTY yok). **axet-code 1.4.1 veya üstü** gereklidir (1.5.1 ile denendi); eski, eksik ya da
  bozuk sürüm açık hata gösterir.
- **İlk mesaj ~1 saniye içinde başlar.** Yazmaya başlayınca süreç arka planda
  önceden hazırlanır; bağlayıcı gerektiren sistemlerde bağlayıcı yüklemesi ek
  ~4 saniye alır. Süreç her turda ayrı başladığı için "oturum ısınması"
  beklenmez. Uygulama çökse ya da Görev Yöneticisi'nden kapatılsa bile
  önceden hazırlanan süreç onunla birlikte kapanır; boş bir istemle kendi
  başına çalışmaz.
- **Ajan seçici** (yazı kutusunda, model seçicinin solunda): sohbetin hangi
  axet-code ajanıyla çalışacağını gösterir ve seçtirir. Bir şey seçmezsen
  axet-code kendi ayarındaki varsayılan ajanı kullanır; seçici bunu adıyla
  yazar, ör. **axet varsayılanı (security)**. Varsayılan genel amaçlı değilse
  (güvenlik/yetki odaklı ya da kısıtlı izinli) simge sarı olur ve genel
  işler için **coder** seçmeni önerir. Seçim yalnız o sohbete kaydedilir ve
  her mesajda `--agent` ile gider; axet-code ayarların değişmez. Menüyü
  açınca liste ve varsayılan yeniden okunur (axet-code'da varsayılanı
  değiştirdiysen hemen görünür). Yalnız alt ajan olarak çalışabilen ajanlar
  listede yok: kendi/proje ajanlarında tanım dosyasındaki `mode: subagent`
  okunur, yerleşiklerden `guide` ve `task` gizlidir. Yine de seçilen ajan
  ana ajan olamazsa cevapta "Bu ajan yalnız alt ajan olarak çalışabilir;
  başka ajan seç" yazar ve seçim varsayılana döner.
- **Slash komutları**: Mesaj kutusuna `/` yazınca açılan menüden seç ya da
  doğrudan yaz: **`/model`** (yapay zekâ modelini değiştir), **`/agent`**
  (ajan seç), **`/clear`** (yeni sohbet başlat).
- **Araç çalıştıktan sonra düşen tur yeniden gönderilmez** — ekranda "Devam
  et" butonu çıkar, tıklayınca ajan kaldığı yerden devam eder.
- **Soru kartı**: Ajan seçenek sunduğunda (ask_user) ekranda seçenek butonları
  görünür; tıklayarak ya da yazarak yanıt verebilirsin.
- **SAP yazma onayı (DEV)**: Ajan SAP'a yazmak istediğinde NTT Studio onay
  penceresi açılır; cevap göstergesi "SAP yazma onayını bekliyor" yazar ve
  tur **açık kalır**. Ajan kararı yaklaşık 45 saniye aynı adımda bekler: bu
  sürede onaylarsan yazma hemen yapılır ve ajan kaldığı yerden sürer. Daha
  geç onaylarsan ajan aynı sohbette kendiliğinden ve bir kez "Onaylandı,
  kaldığın yerden devam et" mesajıyla sürer; iki durumda da "devam et"
  yazman gerekmez ve onay tek kullanımlıktır (aynı yazma iki kez yapılmaz). **Reddedersen** cevabın altına "reddedildi"
  notu düşer, ajan durur ve yazma yapılmaz. Onay **10 dakika** cevapsız
  kalırsa süre dolar, yazma yapılmaz (istersen "devam et" yazarsın). Beklerken
  **Durdur** turu kapatır; **yeni mesaj yazarsan** otomatik devam gönderilmez,
  senin mesajın gider. Onay hiçbir zaman sen pencereden vermeden verilmez;
  transport onayı ve QA/PRD salt okunur kuralı aynen geçerlidir.
- **Dump'taki alan değerleri (QA/PRD)**: Ajan bir kısa dump'ı (ST22) her
  sistemde okuyabilir: liste, hata analizi, kaynak kesiti ve çağrı yığını
  serbesttir. Dump'taki değişken değerleri ("Chosen variables", sistem
  alanları, tablo içerikleri) QA/PRD'de müşteri ya da kişisel veri
  taşıyabilir; ajan bunları ancak sen sohbette açıkça "onay" dersen okur.
  Bu kural kodla uygulanır, ajanın isteğine bağlı değildir.
- **Hazır istemler**: Sistem bağlandığında rolüne göre önerilen başlangıç
  sorularını gösteren bir kart açılır.
- **Windows bildirimi**: Uygulama arka plandayken ajan cevabını bitirince
  bildirim gelir. Ayarlar > Genel > Masaüstü bildirimleri'nden kapatılabilir.
- **Arkada ne olduğunu görürsün.** Cevap beklenirken gösterge ajanın hangi
  aracı çalıştırdığını, hedefini, kaçıncı adımda olduğunu ve geçen süreyi
  yazar. Satıra tıklayarak aracın çıktısını açabilirsin.
- **Sohbetler sisteme göre gruplanır** ve projelere ayrılabilir. Bir sohbet
  hangi bağlantıdan doğduysa o grupta kalır.
- **Sohbeti PDF, Word (.docx) veya Markdown olarak dışa aktarabilirsin.**
  Kenar çubuğundaki indirme simgesi **tüm sohbeti**, her asistan cevabının
  yanındaki "Belge olarak kaydet" simgesi ise **yalnızca o cevabı** dışa
  aktarır. Kayıt sonrası klasör otomatik açılır. İçerik dışa aktarılmadan önce
  olası şifreler ve tokenlar gizlilik süzgecinden geçirilir.
- **Sohbetin yanında dosya paneli** açılır; ajanın dokunduğu dosyaları
  anında görür, istersen müdahale edersin. Panelin başlığındaki
  **Klasörü Gezgin'de aç** düğmesi sohbetin klasörünü Windows Gezgini'nde açar.
- **Sıradaki mesaj**: Ajan çalışırken yazdığın mesaj sıraya girer ve tur
  bitince kendiliğinden gider. Sıra şeridindeki düğmelerle onu **kutuya geri
  alıp düzenleyebilir**, **sıradan çıkarabilir** ya da **Şimdi gönder** ile
  mevcut turu durdurup hemen gönderebilirsin (Durdur ile aynı yoldan kesilir;
  yarım kalan araç çağrısı varsa ajan yeni oturumda kaldığı yerden sürer).
- **İstek sınırı (429)**: Portal "429 Too many tokens / too many requests"
  verip tur düşerse sohbet artan beklemeyle (10 sn, 30 sn, 90 sn) kendiliğinden
  yeniden dener: ajan araç çalıştırdıysa kaldığı yerden devam eder, hiçbir şey
  yapmadıysa aynı soruyu yeniden gönderir. Bekleme şeridindeki **X** denemeyi
  iptal eder. Deneme sayısı ve açma/kapama Ajanlar'la ortak: Ayarlar >
  Ajanlar > "Otomatik yeniden dene" / "En çok deneme". Sınıra sık takılıyorsan
  büyük analizi parçalara böl (önce liste, sonra tek tek ayrıntı).
- **Takılan tur**: Ajandan 5 dk hiçbir ilerleme gelmezse cevap göstergesinin
  altında "takılmış olabilir" kartı çıkar: **Durdur** ya da **Durdur ve
  yeniden dene**. 30 dk ilerlemesiz kalan tur kendiliğinden durdurulur ve
  cevap "takıldı" notuyla kalır (yarım metin varsa **Devam et** ile sürer).
  Soru kartı ve SAP onay beklemesi bu süreye girmez.
- **Geçmiş her mesajda baştan gönderilmez.** Oturum kurulurken sohbetin son
  24 mesajı (en fazla 12.000 karakter) ajana bir kere aktarılır, sonrası
  yalnızca yazdığın mesajdır. Sohbet çok uzunsa en eski mesajlar düşer ve
  ajana kaç mesajın kısaltıldığı açıkça söylenir — yani "sana daha önce
  söylemiştim" dediğinde ajan neyi görmediğini bilir.
- **axet-code sürümü eskiyse** sohbet açılışında uyarı çıkar. Güncelleme
  Intune Company Portal üzerinden yapılır; uygulama kendi başına axet-code
  güncelleyemez. axet-code 1.5.1 ve sonrası güncellemeyi kendisi kurabildiğini
  bildirirse uyarı bunu söyler; kurulum sırasında açık axet-code bölmelerini
  kapatın (program kullanımdayken kurulum exe'yi bozabiliyor). Portal kurulu
  sürümü artık kabul etmiyorsa uyarı "Zorunlu güncelleme" diye başlar.

## Ayarlar

Sol sütunun üstündeki **Ayar ara** kutusu ayarın adıyla arar (bölümün adını
bilmen gerekmez); eşleşmeyen bölümler listeden çekilir.

- **Genel**
  - **Proje klasörü**: Her müşteri/sistem için alt klasörlerin
    oluşturulacağı kök dizin (varsayılan: Belgelerim\aXet SAP Projects).
  - **SAP sistemine bağlanınca**: Sohbette aç (varsayılan) / Ajan
    terminalinde aç / Her seferinde sor. Bkz. "Sisteme Bağlanma".
  - **Boştaki sistemin sunucusunu kapat**: Kapalı / 15 / 30 (varsayılan) /
    60 / 120 dk. Bkz. "Aynı anda birden fazla sistem".
  - **Masaüstü bildirimleri**: Sohbet turu bitince, ajan seni beklerken ya
    da panoda görev değişince — yalnız pencere odak dışındayken.
- **Görünüm**: Vurgu rengi, tema, sohbet yazı boyutu ve satır sıklığı (eski
  "Sohbet görünümü" bölümü buraya katıldı).
- **axet.code**: Çalışma klasörü — yeni sohbetler ve kökü seçilmemiş
  alanlardaki ajanlar burada açılır.
- **Ajanlar ve terminal**
  - **axet.code çalıştırma komutu**: Ajan bölmesinde çalıştırılan komut
    (varsayılan: `axet-code -y`).
  - **Gömülü terminal kabuğu**: cmd.exe veya PowerShell — Ajanlar ekranındaki
    kabuk ve ajan bölmeleri bu kabukla açılır, harici pencere açılmaz.
  - **Ajan başlarken ekip belleği özeti**: Belleği açık ajanın ilk satırına
    ekibin önemli notlarının kısa özeti eklenir (varsayılan açık). Özetin
    sonunda **Genel** notlardan da kısa bir bölüm var: türe (karar önce) ve
    yeniliğe göre en çok 3 başlık; toplam uzunluk sınırı (700 karakter) aynı,
    ekip notları önce gelir.
  - **Lider ajan ekip kurabilsin** (varsayılan açık), **Lider açılışlarını
    onayla** (varsayılan kapalı) ve **Ekip başına lider açımı ajan** (varsayılan
    4): bkz. Ajanlar Ekranı → Lider ve otomatik ekip.
- **SAPUILandscape.xml yolu**: Normalde otomatik bulunur
  (`%APPDATA%\SAP\Common\SAPUILandscape.xml`). SAP Logon'un dosyası farklı
  bir yerde tutuluyorsa burada elle belirtilir.
- **Manuel Sistemler — Dışa Aktar / İçe Aktar**: "Dışa Aktar" tüm manuel
  eklediğin sistemleri bir JSON dosyasına yazar (dosya konumunu sen
  seçersin). "İçe Aktar" bir JSON dosyasından sistemleri okuyup mevcut
  listene ekler — aynı ad+sistem ID+host/URL'e sahip kayıtlar tekrar
  eklenmez (otomatik atlanır), sonunda kaç kayıt eklendiği/atlandığı
  bildirilir. Bu, manuel sistem tanımlarını takım arkadaşlarınla veya
  başka bir bilgisayarınla paylaşmak için kullanılır.
- **Veri ve gizlilik**: Yerel sohbet geçmişini ve önbellek dosyalarını
  temizleme seçenekleri bu bölümde yer alır.

## Dosya Gezgini ve Dosya Önizleme

Sağ paneldeki sistem detayının yanında, VS Code'a benzer bir **Dosya
Gezgini** paneli açılır — bu, o sistem için oluşturulan proje klasörünün
(`.conn_adt`, `sap-context.md`, `.axet-code/skills/` vb.) canlı bir ağacıdır:

- Klasörler tıklanınca açılır/kapanır (VS Code gibi tembel/lazy yüklenir).
- Bir dosyaya tıklayınca üstte bir **sekme** açılır ve içeriği ana panelde
  gösterilir — birden fazla dosya açıp sekmeler arasında geçebilirsin,
  "Sistem Detayı" sekmesiyle sistem bilgisi paneline geri dönebilirsin.
  Aynı yöntem **Sohbet > Dosyalar panelinde** ve **Ajanlar > Dosyalar
  görünümünde** de geçerlidir; tıklanan dosya ana içerik alanını tümüyle
  kaplayarak açılır. Birden fazla dosya açık olabilir; sekme çubuğunda
  kaydedilmemiş değişiklik olan sekmeler bir nokta (●) ile işaretlenir.
  - **Ctrl+S** → aktif sekmeyi kaydet
  - **Ctrl+W** → aktif sekmeyi kapat (kaydedilmemiş değişiklik varsa onay istenir)
- **Metin dosyaları** (`.txt`, `.md`, `.json`, `.xml`, `.ps1`, `.log`, kaynak
  kodu dosyaları vb.) doğrudan okunabilir biçimde gösterilir.
- **Word (.docx)** dosyaları biçimlendirilmiş (başlık, paragraf, tablo)
  olarak gösterilir.
- **Resimler** (`.png`, `.jpg`, `.gif`, `.svg` vb.) doğrudan görüntülenir.
- Uygulama içinde gösterilemeyen dosya türleri (PDF, Excel, PowerPoint,
  zip vb.) için "Harici Programda Aç" veya "Klasörde Göster" butonları
  çıkar — sistemin varsayılan programıyla açılır.
- Bu panel henüz bağlanılmamış bir sistem için "Bu sistem için proje
  klasörü henüz yok" mesajı gösterir; "axet.code'da Aç" ile bir kere
  bağlanınca klasör oluşur ve içerik burada görünür. Panelin sağ kenarını
  sürükleyerek genişliğini ayarlayabilirsin.

## Diğer Bilgisayara Taşıma / Kurulum

Üç yol var (`X.Y.Z` yerine güncel sürüm numarası gelir):

- **`NTT-Studio-Setup-X.Y.Z.exe`** kurulum dosyasını çalıştır — masaüstü/
  başlat menüsü kısayolu oluşturur. **Otomatik güncelleme sadece bu yolla
  kurulan sürümlerde çalışır.** Önerilen yol. Ya da
- **`aXet-Studio-X.Y.Z-portable.exe`** tek dosyasını çalıştır (kurulum yok,
  güncelleme de yok). Ya da
- `release/win-unpacked/` klasörünü olduğu gibi kopyala, içindeki
  `NTT Studio.exe`'yi çalıştır.

Dosyalar [Releases](https://github.com/tufansasmaz/axet-sap-launcher/releases)
sayfasında. İmzalanmadıkları için Windows SmartScreen ilk çalıştırmada uyarı
gösterebilir — "Daha fazla bilgi" → "Yine de çalıştır".

Her bilgisayarda SAP Logon'un landscape dosyası kendi standart konumundan
otomatik okunur — farklı bilgisayarlarda farklı SAP sistemleri tanımlıysa,
uygulama o bilgisayardaki listeyi gösterir. Eğer SAP Logon'un dosyası
standart olmayan bir yoldaysa, Ayarlar'dan bir kere elle yol belirtilir.

## Güncellemeler

Ayarlar penceresinde "Sürüm ve destek" bölümünden (destek e-posta adresi ve
**Sorun bildir…** de burada):

- **Token gerekmiyor.** Depo public olduğu için güncelleme kontrolü ve
  indirme kimlik doğrulaması olmadan çalışır. (Eski sürümlerde bir GitHub
  erişim anahtarı istenirdi; o alan tamamen kaldırıldı.)
- **Açılışta otomatik kontrol et**: Açıkken uygulama her açılışta sessizce
  yeni sürüm olup olmadığına bakar.
- **Şimdi Kontrol Et**: Elle tetiklemek için.
- Yeni bir sürüm bulunursa indirme ilerlemesi gösterilir; indirme
  tamamlanınca **"Şimdi Yeniden Başlat ve Kur"** butonuna basman yeterli —
  uygulama kapanıp yeni sürümle yeniden açılır.
- **Sadece Setup.exe ile kurulan sürümler güncelleme alabilir** — portable
  `.exe`'yi kullanıyorsan yeni sürümü elle indirip değiştirmen gerekir.
- **Güncellendikten sonra Yenilikler penceresi** bir kez otomatik açılır ve
  yeni sürümde neler değiştiğini özetler.

## Ajanlar Ekranı

Birden çok yapay zekâ ajanının yan yana çalıştığı ekran. SAP'ye bağlı değil:
herhangi bir klasörde ya da Git deposunda kullanılabilir. **Sohbet de bu
ekranın parçası**: soldaki rayda **Axet Chat** ve **Ajanlar** aynı ekranı açar
(Sohbet sekmesi ya da ekibin son açık sekmesi). Sekme değiştirmek hiçbir şeyi
kapatmaz; akan cevap, taslak ve terminaller yerinde kalır.

- **Üst şerit** tek, alçak bir satırdır: solda ekip sekmeleri ve **+ Ekip**
  (sekme çoksa satır yatay kayar), yanında ekibin **proje klasörü**, sağda bölme
  sayısı, **+ Kabuk** ve **+ Ajan**. Sohbet ekranındayken bu şerit görünmez
  (çalışma alanı yalnız Ajanlar'da).
- **Proje klasörü**: ekibin çalıştığı klasör. Yeni ajanlar ve kabuklar bu
  klasörde açılır (menüdeki **Kök klasör…** ile aynı ayardır; elle seçilen
  klasör SAP bağını kaldırır). Seçili değilse şeritte **Proje klasörü seç**
  düğmesi vardır (ipucunda şu an kullanılan varsayılan klasör yazar).
  Seçiliyse klasörün adı bir çip olarak görünür; tıklayınca küçük bir panel
  açılır: klasörün tam yolu, durumu ve **Başka klasör seç**,
  **Klasörü Gezgin'de aç**, **Bağı kaldır** düğmeleri (Esc ya da dışarı
  tıklamak kapatır). Klasör seçince çip hemen yeni adı gösterir ve kısa bir
  süre "Kontrol ediliyor…" yazar.
  - Panel klasör git deposu değilse bunu söyler ve **Git deposu başlat**
    düğmesi sunar (klasörde `git init` çalışır; dosyalarına dokunulmaz).
    Bilgisayarda git kurulu değilse kurulum komutunu (`winget install
    Git.Git`) kopyalayabilirsin; kurduktan sonra NTT Studio'yu yeniden
    başlat. Klasör silinmiş ya da taşınmışsa **Başka klasör seç** ile yenisini
    seçersin. Bu durumlarda çip kehribar olur ve sebebi yazar.
- **Ekip sekmeleri**: her ekip bir çalışma alanıdır. Sekmede ad,
  ajan sayısı ve gerekiyorsa kehribar (soru bekleyen ajan) ya da kırmızı
  (başarısız alt görev) bir sayı görünür. Tıkla ya da ok tuşlarıyla seç; çift
  tık ya da **F2** ile yeniden adlandır. Sağ tık ya da seçili sekmenin **…**
  düğmesi: Yeniden adlandır, **Kök klasör…**, **Doğrulama komutları…**, SAP
  bağla/çöz, Kapat (canlı terminal ya da görev varsa sorar). En fazla 6 ekip.
- **+ Ekip**: boş bir ekip ya da hazır şablon. **SAP geliştirme** (lider,
  geliştirici, test), **Analiz** (lider, analist), **Destek** (tek ajan).
  Şablon ajanları axet-code ile, ekibin varsayılan klasöründe açar; rol yalnız
  bir etikettir, rol kapısı ve SAP kuralları aynen geçerlidir.
- **Görünüm rayı** (içerik alanının sol kenarı, alt alta simgeler):
  **Terminal, Ofis, Dosyalar, Araçlar**. Simgenin üstüne gelince adı
  görünür; seçili olanın solunda vurgu çizgisi vardır. Klavyeyle
  yukarı/aşağı ok, Home/End. Sohbet'e sol menüdeki **Axet Chat** düğmesiyle
  dönülür. Seçim ekip başına hatırlanır; yeni ekip **Ofis**'te açılır.
  Simgenin köşesindeki küçük sayı bekleyen işi gösterir: **Ofis** soru soran
  ajan sayısı (sıfırsa sayı çıkmaz). Terminal bölme düzenidir (değişmedi).
  Üst şeritteki **Kabuk** cmd/PowerShell bölmesi, **+ Ajan** çok adımlı
  sihirbazla yeni ajan açar: önce motor kartları (axet-code, Claude Code,
  Codex, Gemini CLI ya da özel komut), sonra rol kartları (Lider, Geliştirici,
  Analist, Test, İnceleme, Varsayılan ya da kendin yaz), ardından ad, son
  adımda klasör ve renk. Seçilen rol ajan motoruna açılışta iletilir;
  kurulu olmayan motorun kartında "Kurulu değil" yazar ve seçilemez.
- **Araçlar** (raydaki son simge, anahtar): ajan motorlarının listesi. Her
  motorun yanında kurulu olup olmadığı ve sürümü, altında programın yolu
  yazar. Kurulu değilse tek satırlık kurulum komutu (ör. `npm install -g
  @google/gemini-cli`) ve **kopyala** düğmesi çıkar.
  - **Kur** (kurulu motorda **Güncelle**): kısa bir onay penceresi
    çalışacak komutu aynen gösterir (**Kur** / **Vazgeç**). Onaylayınca
    etkin alanda "Kurulum: <motor>" adlı bir cmd bölmesi açılır ve komut
    orada, gözünün önünde çalışır; gizli arka plan kurulumu yok. İstenirse
    kimlik doğrulamayı o bölmede yap. Başarıyla biterse bölmenin kabuğu
    kapanır ve satır kendiliğinden yenilenir ("Kurulu · sürüm"); hata olursa
    çıktı bölmede kalır. İstediğin an **Yeniden denetle** de olur.
  - Komutlar sabittir: Claude Code `npm install -g @anthropic-ai/claude-code`,
    Codex `npm install -g @openai/codex`, Gemini CLI `npm install -g
    @google/gemini-cli`. npm bulunamazsa düğme **Önce Node.js kur** olur
    (`winget install OpenJS.NodeJS.LTS`); Node kurulduktan sonra yeni PATH
    için uygulamayı yeniden başlatman gerekebilir.
  - Aynı motorun kurulumu sürerken düğme **Kuruluyor…** olarak kilitlidir.
    Bölme açılamazsa (etkin alan yok, bölme sınırı dolu) satırda nedenini
    söyleyen bir uyarı çıkar.
  - axet-code kurum içi yükleyiciyle (MSI) kurulur; burada Kur düğmesi yok.
  Soldaki yuvarlak düğme **varsayılan motoru** seçer. Oturum açma ve
  API anahtarları motorun kendi terminalinde yapılır; uygulama bunları
  görmez, saklamaz.
- **Akış** (sol sütun; Sohbet sekmesinde yerini sohbet listesi alır):
  - Üstte ekibin adı, kaç ajanın çalıştığı ve kaçının soru beklediği, SAP
    bağı; sağdaki kitap simgesi **Bellek** görünümünü açar.
  - **Ekip**: her ajan TEK satır — renk çizgisi, ad, rol, panodan aldığı iş
    ve sağda durum çipi (Çalışıyor, Soru soruyor, Boşta 3 dk, Bitti, Hata).
    Tıklayınca Terminal'de o ajanın terminali öne gelir. **≈** durumun tahmini
    olduğunu söyler (motorun kendi kaydı okunamıyor). axet-code açılışta
    "Choose your development tool" (yeni klasörde model) seçimi gösterir.
    **Ayarlar → Ajanlar ve terminal → "axet-code açılış seçimini otomatik
    yap"** (varsayılan açık) bu pencereyi senin yerine seçer: **Geliştirme
    aracı** (aXet.Code — axet-code'un kendi vurguladığı — ya da Codex) ve
    isteğe bağlı **Model** (boşsa axet-code'un son kullandığı; doluysa model
    penceresinin arama kutusuna yazılıp ilk eşleşme seçilir). Sen o an
    terminale yazıyorsan beklenir, pencereye kendin dokunduysan karışılmaz.
    Akış'ta ajan başına bir kez sessiz bir not düşer: "axet-code aracı
    otomatik seçildi (aXet.Code / model …)". İki denemede olmazsa "Araç
    seçimi otomatik yapılamadı — terminalde seç" yazar. Lider'in açtığı
    ajanlar da bundan yararlanır; Sohbet ekranı etkilenmez. Ayar kapalıysa
    (ya da seçim olmadıysa) seçim terminalde yapılmadan ajan hazır sayılmaz: pano işi gönderilmez
    (gönderilseydi seçim penceresinde kaybolurdu). Akış'tan yazdığın mesaj ise
    **kuyruğa** girer: Akış'ta "araç seçimi bekleniyor" kartı çıkar
    (**Terminalde aç**, **Vazgeç**); seçimi terminalde yapınca mesaj
    kendiliğinden ve bir kez gider. O an gidemezse kart sebebini yazar,
    **Yeniden gönder** senin tıklamanla bir kez daha dener. (axet-code'da bu
    pencereyi atlatan bir bayrak ya da ayar yok; model bayrağı da yalnız
    `axet-code run`'da var, bu yüzden seçim tuşla yapılıyor.) Seçimi yapıp
    ilk mesajı gönderince durum kesinleşir. Yeniden başlatma gerektiğinde
    satırda ok simgesi görünür. Motor adı ipucundadır; axet-code sürüm uyarısı varsa
    satırda görünür. Ekipte hiç ajan yoksa burada **İlk ajanını ekle** çıkar.
    Durum kesin bilinen (axet-code kaydına bağlı) ajan çalışırken çipte
    **aşaması** yazar: düşünüyor, dosya okuyor, dosya düzenliyor, komut
    çalıştırıyor, arıyor, cevap yazıyor; üstüne gelince hedefi de görünür
    (ör. "dosya okuyor: rapor.ts"; şifre/jeton benzeri değerler maskelenir).
  - **Olaylar**: her satırda kim (renk, ad, rol), ne (başladı, cevap, hata,
    soru, iş, doğrulandı, başarısız, kayıt, bilgi çipi) ve saat; altında kısa
    açıklama. Her görev **tek kart**: "başladı" kartının altındaki aşama satırı
    canlı güncellenir; ajan işini bitirince (ya da hata verince) aynı kart
    cevap kartına dönüşüp en alta iner. **Son cevap** kartta görünür (en çok
    dört satır; **Devamını göster** ile tamamı, **Terminalde aç** ile
    terminali). Durumu kesin bilinen ajanlarda (axet-code'un kendi kaydı, Claude
    Code'un oturum dökümü — `--continue` ile büyümüş eski oturumlar ve Claude'u
    açan özel komutlar dahil) cevap kayıttan okunur. Tahmini ajanda cevap terminal
    ekranından çıkarılır (Claude Code ve axet-code ekranı tanınır, öbürlerinde
    istemden sonraki son anlamlı blok; kutu çizgileri, ilerleme göstergeleri ve
    altbilgiler ayıklanır) ve kartın altında "≈ Terminal ekranından okundu
    (tahmini)" yazar; çıkarılamazsa "Cevap terminalde" denir. Şifre/jeton benzeri
    değerler «gizli» diye maskelenir, en çok 2000 karakter tutulur.
    Durumu **tahmini** olan ajanda (≈) terminaldeki hareket tek başına olay
    sayılmaz: açılış ekranı, tuş yankısı ya da ekran yenilemesi "başladı/bitti"
    yazdırmaz; ekip satırındaki durum da istem gönderilmeden "Çalışıyor"a geçmez
    (motor komutu ve axet-code araç seçimi istem sayılmaz; yalnız senin bölmede
    Enter'la gönderdiğin satır ya da Akış/lider/pano gönderimi). Ajana bir istem
    gönderilip ardından çıktı gelirse "Çalışıyor (tahmini)" kartı çıkar; motorun
    tur sonu işareti (Claude Code "✻ … for Ns", axet-code "◇ model via … Ns")
    görülüp çıktı 2 sn durunca ya da çıktı 20 sn durunca "Bitirmiş görünüyor
    (tahmini)" kartı çıkar; ikisi de ≈ işaretlidir. Kesin bağ
    kurulamadığında Akış sebebini bir kez **bilgi** kartıyla söyler: istem
    birden çok oturumda bulundu, oturum kaydı okunamadı, istem 60 sn içinde
    kayda düşmedi ya da motorun (Claude Code, Codex, Gemini, özel komut) kesin
    kaynağı yok. Gönderdiğin mesajlar "Sen → ajan" balonu olarak görünür. En yenisi
    altta. Geçmiş **kalıcıdır**: ekip başına Akış geçmişi süresi kadar gün (en
    çok 5000 olay) uygulama verisinde saklanır (şifre/jeton benzeri değerler
    maskelenerek); Akış listesi bunların son 500'ünü gösterir ve uygulama
    yeniden açılınca geri gelir. "Akış" başlığının yanındaki çöp kutusu, onay
    sorduktan sonra o ekibin geçmişini siler; ekibi kapatınca geçmişi de
    silinir.
  - **Ajanlar birbirine soru sorabilir**: her ajanın terminalinde `ntt-team`
    aracı vardır. `ntt-team list` ekip üyelerini (ad, rol, durum),
    `ntt-team ask <ajan> "<soru>"` soruyu o ajana Akış yoluyla iletip
    cevabını bekler ve döndürür (en çok 3 dk), `ntt-team feed` ekibin son
    olaylarını gösterir. Ekipte iki ya da daha çok ajan varsa Akış'tan bir
    ajana yazdığın ilk mesajın sonuna bu araç kısaca tanıtılır; yani "Ali'ye
    raporun durumunu sor" demen yeter. Ajanlar arasındaki soru ve cevaplar
    Akış'ta "Ayşe → Ali" kartı olarak görünür. Hedef ajan meşgulse, soru
    bekliyorsa ya da açılış seçimindeyse soru gitmez ve soran ajana sebebi
    söylenir. Araç yalnız bu bilgisayarda (127.0.0.1) ve yalnız o ajanın
    terminaline özel, uygulama kapanınca geçersiz olan bir anahtarla çalışır;
    anahtar diske yazılmaz.
  - **Soru kartları**: ekibin cevap bekleyen soruları. axet-code'un seçenekli
    sorusunu tek tıkla cevaplarsın. Seçeneklerin hiçbiri uymuyorsa altındaki
    **Kendi cevabını yaz** kutusuna yazıp **Gönder**'e bas: cevap axet-code'un
    soru kutusundaki "Other" satırından ajana gider (ajan bunu "kullanıcı kendi
    cevabını yazdı" olarak görür). Metin tek satıra indirilir, en çok 500
    karakter; parola/anahtar gibi görünen parçalar «gizli» olarak gider. Her
    soruya bir kez gönderilir. Terminalde o soruya dokunduysan, çok seçimli
    bir soruysa ya da ajan axet-code değilse **Terminale git**.
  - **Mesaj kutusu** (en alt): kutunun altındaki **@ kime?** çipine tıkla ya
    da **@** yaz, listeden ajanı seç (ok tuşları + Enter); seçilen ajan çipte
    görünür, **×** kaldırır. Mesajı yaz, **Enter** gönderir, **Shift+Enter**
    yeni satır açar (kutu yazdıkça büyür); sağdaki ok düğmesi de gönderir.
    Satırlar ajana tek satır olarak birleşip gider (en çok 2000
    karakter, `!` ile başlayamaz). Ajan çalışıyor, soru bekliyor ya da
    terminalinde yarım bir satır varsa gönderilmez, sebebi yazılır; kendiliğinden
    yeniden denenmez. Ajan seçmeden Enter: "Bir ajan seç (@)". Ekipte iki ya da
    daha çok ajan varsa listenin başında **@ekip** vardır: aynı tek satır
    sırayla bütün ajanlara gider. Sonuçta kaçına gittiği ve gitmeyenlerin
    sebebi (meşgul, soru bekliyor, çalışmıyor…) yazılır; gitmeyenler için
    yeniden denenmez, hepsi gitmediyse metin kutuda kalır.
- **Bellek** (Akış başlığındaki kitap simgesi): solda
  bütün ekiplerin ajanları (ekip adıyla gruplu; satırda belleğin boyutu ve
  son değişikliği), sağda seçili ajanın kalıcı belleği. Düzenle, **Kaydet** ya da **Değişiklikleri at**.
  Kaydedilmemiş bir metinle başka ajana geçersen metin taslak olarak saklanır
  (listede "kaydedilmedi"), geri dönünce "geri getirildi" notuyla gelir.
  Ajan bu arada dosyayı değiştirdiyse hiçbir şey ezilmez; **Yeniden yükle**
  diskteki hâli getirir. Üstteki **Bellekte ara** kutusu bütün ajanların
  belleğinde arar; sonuca tıklayınca o ajan açılır. Belleği kapalı ajanda
  **Belleği etkinleştir** düğmesi vardır. Bellek dosyasına şifre ya da jeton
  yazma.
- **Ofis**: varsayılan yakınlık alanı doldurur; taşan kısmı sürükleyerek
  kaydırırsın (küçük harita yok), **−/+** ya da tekerlekle yumuşakça yakınlaşır,
  ortadaki değere tıklayınca varsayılana dönersin. Ajanların durumu tahmini
  olsa da sunucu ışıkları ve ekranlar yavaşça çalışır (Windows'ta "animasyon
  efektleri" kapalıysa hareket yoktur).
- **Bildirim**: bir ajan soru sorunca, işini bitirince ya da hata verince
  uygulamanın içinde kısa bir bildirim çıkar (soru kehribar, bitti yeşil,
  hata kırmızı); tıklarsan Ajanlar ekranı ve o ajan açılır, Akış'taki kartı en
  altta durur. Aynı olay için tek bildirim. O ekibi zaten görüyorsan bildirim
  kısa kalır; başka ekrandaysan daha uzun kalır ve soldaki **Ajanlar**
  düğmesinde okunmamış sayısı çıkar (Ajanlar'ı açınca sıfırlanır). Tahmini
  ajanın bitişi "bitirmiş görünüyor (tahmini)" diye yazılır. Pencere arka
  plandayken ayrıca Windows bildirimi gelir (yalnız durumu kesin bilinen
  ajanlar için). Ayarlar → Genel: **Ajan bildirimleri** bunların hepsini
  açıp kapatır (varsayılan açık); Windows bildirimi için **Masaüstü
  bildirimleri** de açık olmalı.
- SAP yazma onayı ve QA/PRD salt okunur kuralları ajanlar için de aynen
  geçerlidir. Bölmedeki ajan onay istediğinde Akış'ta "SAP yazma onayı
  bekleniyor" kartı çıkar. Pencereden onaylayınca ajan devam eder; ajan o
  sırada bitmişse bölmeye **bir kez** "Onaylandı, kaldığın yerden devam et"
  gider (sen yazıyorsan ya da ajan meşgulse sırasını bekler) ve Akış'a
  "onaylandı, devam ettirildi" düşer. Reddedersen yalnız Akış'ta not çıkar,
  ajana bir şey gönderilmez. Onay isteği kimin olduğuna isteği yapan sürece
  bakılarak bağlanır; aynı klasörde birden çok oturum çalışıyorken bu
  belirlenemezse Akış'ta "hangi oturum?" notu çıkar ve kendiliğinden devam
  edilmez — o durumda ilgili ajana sen yaz. Bir ekipte en fazla 9 bölme (ajanlar dahil). Eski Terminal
  düzenin kaybolmaz; eski axet-code bölmeleri axet-code ajanı olarak açılır.
  Bu dönüşüm tek yönlüdür: daha eski bir sürüme (1.8.x) dönersen ajan
  bölmeleri o sürümde açılmaz.

### Lider ve otomatik ekip

Ekibe **Lider** rolünde bir ajan eklersen (+ Ajan → Rol: Lider) iş vermenin en
kısa yolu ona iş vermektir: lider işi parçalar, önce ekipteki boştaki uygun
ajanı kullanır, yoksa uygun rolde yeni ajan açar, görev verir, sonuçları toplar
ve sana kısa bir özet verir. Açtığı ajanları iş bitince kapatmaz — sonraki işler
için ekipte kalırlar; kapatmasını istersen söyle ya da Ajanlar ekranından kapat.

- **Nasıl başlar**: Akış'ta lidere ya da **@ekip**'e yaz. Ekipte Lider varsa
  @ekip mesajı yalnız lidere gider ("İş Lider … ajanına gitti"); ekibi o
  dağıtır. Lider yoksa mesaj eskisi gibi her ajana ayrı gider ve altında
  **Lider ekle** önerisi çıkar (tıklayınca ekleme penceresi Lider rolüyle
  açılır). Lidere Akış'tan giden ilk mesajın sonuna kısa bir yöneticilik
  rehberi eklenir (ekip tek kişiyse de).
- **Liderin araçları** (yalnız Lider rolündeki, senin açtığın ajanda çalışır):
  `ntt-team spawn --rol Geliştirici|Analist|Test|İnceleme [--ad <ad>] [--motor <motor>] [--model <model>] [--gorev "<ilk görev>"]`
  ekibin alanında (ekibin depo kökünde, yoksa liderin klasöründe) yeni ajan
  bölmesi açar; ilk görev, ajan hazır olunca (axet-code'un açılış araç
  seçimi kapanınca) kendiliğinden gider. `--model` ile spawn anında model
  belirlenebilir (ör. `--model haiku` basit arama/özetleme görevi için,
  varsayılanda motor kendi modelini kullanır; axet-code TUI kipinde yoksayılır).
  `ntt-team assign <ajan> "<görev>"` görev verir ve **G-xxxx** takip kimliği
  döndürür; `ntt-team wait <G-xxxx>` görevin sonucunu bekler (varsayılan 25 sn, bitmediyse yeniden çağrılır;
  `--sure` ile en çok 10 dk). Ajandan cevabının son satırını `GOREV-SONUC <kimlik>: <özet>`
  yazması istenir; sonuç bu kimlikle eşleştirilir, başka bir işin cevabı bu
  görevin sonucu sayılmaz. Claude/Codex/Gemini gibi kesin okuyucusu olmayan
  motorlarda da bu satır terminal çıktısından okunur; satır yoksa "cevap
  terminalinde" denir. `ntt-team status` ekip üyelerini, durum/aşamayı ve
  aktif görevleri gösterir; `ntt-team close <ajan>` yalnız liderin kendi
  açtığı ajanı kapatır — senin açtığın ajanlara dokunamaz.
- **Akış'ta görünür**: "Ayşe → yeni ajan açtı: Test (Test)", "Ayşe → Test"
  (görev), "Test → Ayşe" (sonuç), "Ayşe → ajanı kapattı" kartları. Ofiste
  liderden göreve giden ajana ışın çizilir. Liderin açtığı ajanların ekip
  satırında küçük bir dal işareti vardır. İzleri Akış geçmişindedir.
- **Sınırlar ve güvenlik**: ekip başına en çok 4 lider-açımı ajan (Ayarlar →
  Ajanlar ve terminal → "Ekip başına lider açımı ajan"), toplam 9 bölme, aynı anda en
  çok 2 açılış. Lider kendini çoğaltamaz (Lider rolünde ajan açamaz), açtığı
  ajanlar ekip kuramaz. Açılan ajan liderle aynı alanda çalışır: aynı SAP
  bağı, aynı beceri profili (modül danışmanı profilinde geliştirme yetkisi
  yine yoktur; rol etiketi yetki vermez). Motor yetkisi yalnız aşağı iner:
  onaysız çalışan axet-code'u (`-y`) yalnız axet-code lideri açabilir, serbest
  komutlu "özel" motor hiç açılamaz. Şifre ya da jeton aktarılmaz.
- **Ayarlar** (Ajanlar ve terminal): **Lider ajan ekip kurabilsin** (varsayılan
  açık; kapalıyken lider yalnız var olan ajanlara görev verebilir) ve **Lider
  açılışlarını onayla** (varsayılan kapalı; açıkken her açılış Akış'ta **Aç /
  Reddet** kartıyla bekler, 5 dk cevapsız kalırsa reddedilir).
- Liderin görevleri ekip başına diske de yazılır
  (`%APPDATA%\<uygulama>\lead-tasks\<ekip>.json`; atomik, ekip başına en çok
  100 görev, şifre/token süzülür). Uygulama kapanıp açılınca bitmemiş görevler
  **"uygulama yeniden başladı — durum bilinmiyor"** olarak işaretlenir: lider
  kaydolunca ona tek satır bilgi gider, Akış'ta **"yeniden başladı"** kartı
  çıkar; lider `ntt-team status` (kesilen görevler listesi) ve `ntt-team wait
  G-xxxx` ile görür, gerekirse yeniden atar. Görev kimlikleri eskilerle
  çakışmaz.
- **Hata ve takılma liderin sorumluluğunda**: liderin verdiği görevde ajan hata
  verirse görev hemen düşmez; geçici hatada uygulama önce kendisi yeniden dener
  (aşağıya bak). Denemeler tükenince ya da hata kalıcıysa (model, yetki) görev
  hata sınıfı ve deneme sayısıyla düşer, Akış'ta **"Ali → Ayşe · hata"** kartı
  çıkar ve lidere kendiliğinden bir satır gider (lider meşgulse boşalınca):
  "G-xxxx Ali: istek sınırı (429), deneme 3/3 tükendi. Öneri: …". `ntt-team wait`
  de sınıfı, deneme sayısını ve öneriyi döndürür. Lider görevi boştaki başka
  ajana verirse **"yeniden atadı"**, yeni ajan açarsa "yeni ajan açtı · G-xxxx
  yerine" kartı görünür. Aynı görev en çok 2 kez yeniden atanır; sonra lider
  sana bildirir. Atanmış görev uzun süre aşama değiştirmezse (varsayılan 10 dk)
  lidere **"takıldı"** satırı gider; lider `ntt-team ask` ile durumu sorabilir.
  Senin kendi verdiğin işte hata olursa lider yalnız bilgilendirilir, işine
  karışmaz. Aynı olay için lidere tek satır gider.

### Ajan hata verince

Ajan bir model ya da servis hatası alınca Akış'taki kartı hatanın kısa nedenini
gösterir: **servis geçici olarak kapalı** (5xx), **istek sınırı** (429),
**ağ / zaman aşımı**, **kimlik / yetki** (401/403), **model bulunamadı**,
**bağlam doldu**, **oturum geçmişi bozuk**, **güvenlik politikası engeli** ya da
**bilinmeyen hata**. Altında **Ayrıntı** satırında ham iletinin kısa, gizlisi
süzülmüş hali durur. axet-code'da neden oturum kaydından (kesin) okunur;
Claude Code/Codex/Gemini'de terminalin son hata satırından tahmin edilir (≈).

- **Otomatik yeniden deneme** (Ayarlar → Ajanlar ve terminal → "Ajan
  hatalarında otomatik yeniden dene", varsayılan açık; "En çok deneme" 1–5,
  varsayılan 3): yalnız geçici sınıflarda (servis, istek sınırı, ağ). 10 sn,
  30 sn, 90 sn bekler (biraz sapmalı); kartta geri sayım ve **İptal** vardır.
  axet-code'da oturum korunur, ajana "kaldığın yerden devam et" gider; öbür
  motorlarda son istem yinelenir. Sen o arada terminalde yazarsan ya da ajan
  başka işe geçerse deneme yapılmaz. Bildirim yalnız hata kesinleşince (deneme
  yok ya da bitti) ve bir kez gelir.
- **Kalıcı hatada** otomatik deneme yoktur; kart ne yapacağını söyler (ör.
  model bulunamadıysa Ayarlar → axet-code modeli'nden geçerli model seç).
- **Yeniden dene**: ajanın en son hata kartındaki düğme isteği hemen yeniden
  gönderir (sayaç sıfırlanır).
- **Aynı anda çalışan ajan (axet-code)** (varsayılan 2, "Sınırsız" seçilebilir):
  aynı hesaptan çok ajan aynı anda istek atınca 429 geliyor (ölçüm: 429 anlarında
  2–4 ajan çalışıyordu). Lider görevleri, pano dağıtımı ve otomatik denemeler
  bu sınırı aşmaz; fazlası sırada bekler (Akış'ta **"sırada"** kartı). Lider
  sınırdan muaftır. Bir ajan 429 alınca aynı motorun otomatik gönderimleri
  ekipçe kısa süre (20 sn'den başlayıp artan) bekler. Senin terminalde ya da
  Akış'tan yazdığın mesaj bu kapıya takılmaz.
- **Lider görevinde takılma uyarısı** (varsayılan 10 dk; Kapalı/5/10/20/30).
- **Takılmış görünen ajan**: Çalışıyor görünüp 20 dk hiçbir ilerleme
  kaydetmeyen axet-code ajanının kartı kehribar renkte "N dk ilerleme yok —
  takılmış olabilir" yazar ve yanında **yeniden başlat** düğmesi çıkar.
  Durum yalnız kesin kaynaktan (axet-code veritabanı) okunduğunda gösterilir;
  tahmini durumda (≈) söylenmez.

### Ofis görünümü

**Ofis** sekmesi (yeni ekiplerde varsayılan) ekipteki ajanları kuşbakışı,
piksel çizimli bir ofiste gösterir: üstte açık ofis (masalar, ortada lider
masası, toplantı masası, köşelerde dinlenme alanı), altta **Mutfak**,
**Lider**, **Sunucu** ve **Dinlenme** odaları. Yeni bir bilgi üretmez;
Akış'taki durumu ve panodaki alt görevi tek bakışta özetler. Ofis sağdaki
alanı tam kaplar.

- **Yerleşim**: lider rolündeki ajan ortadaki lider masasında, ötekiler
  soldan sağa çalışma masalarında oturur. Masalar dolarsa (sekizden fazla
  çalışan) taşanlar toplantı masasının taburelerinde çalışır.
- **Çalışıyor**: ekran akar, eller yazar. Durumu tahmini (≈) olan
  ajanlarda (Claude Code, Codex, Gemini, özel komut) aynı poz durağandır;
  hareket yalnız kesin durumda olur.
- **Soru soruyor**: ekran sarı yanıp söner; axet-code ajanında sorunun ilk
  60 karakteri başın üstündeki sarı piksel balonda ("?" rozeti ve **SORU**
  başlığıyla, en çok üç satıra sarılarak) yazar; balon yakınlıktan bağımsız
  keskin okunur. Tahmini durumda sarı bir "?" çıkar. Cevabı Akış'taki soru
  kartından ya da terminalden verirsin.
- **Konuşma balonu**: ajan bir şey deyince başının üstünde beyaz piksel
  balon birkaç saniye görünür: işini bitirince cevabının ilk satırı (cevap
  terminaldeyse "Bitti!"), kesin durumda aşaması değişince "dosya okuyor…"
  gibi kısa bir söz (ajan başına seyrek), panodan iş alınca "Tamam,
  başlıyorum". Balon açıkken soru balonu geri çekilir. Tahmini durumdaki
  ajanda "bitti" balonu yalnız güvenilir turda çıkar: tur senin gönderdiğin
  bir istemle başlamış ve motorun tur sonu işaretiyle (Claude Code "✻ … for
  Ns", axet-code "◇ model via … Ns") bitmiş olmalı; metin terminal ekranından
  okunan son cevabın ilk satırıdır. Yalnız sessizlikle biten turda balon
  çıkmaz; aynı ajan için en çok 20 saniyede bir.
- **Bilgi kartı**: karakterin üstüne gelince (ya da Tab ile odaklanınca)
  yanında küçük bir kart açılır: ad, rol, durum, şu anki aşama, panodaki
  görev (yoksa "Şu an görevi yok"), soru ve son cevabın özeti.
- **Boşta / Bitti**: karakter masasından kalkıp mutfağa, kanepeye, koşu
  bandına ya da toplantı masasına yürür, bir süre oyalanıp başka yere geçer;
  kahve alırsa masasına kupayla döner. İş gelince masasına yürür. "Boşta
  3 dk" gibi süre yazar. **Hata**: ekranda ve başın üstünde kırmızı "!".
  **Bilinmiyor**: durum henüz gelmediyse karakter soluktur.
  **Kurulu değil**: motor bu bilgisayarda yoksa masa boştur.
- Panodan bir alt görev atanınca liderden (lider yoksa koridordan) o ajana
  bir ışın gider ve lider kısa bir balonla kime verdiğini söyler.
- Karakterin altında adı ve durum çipi; ajan panodan bir alt görev
  yürütüyorsa başlığı (uzunsa kısaltılır, üstüne gelince tamamı görünür).
- Karaktere tıklayınca (ya da Tab ile gelip Enter/Space) **Terminal**
  sekmesine geçilir ve o ajanın terminali öne gelir; küçültülmüşse geri
  açılır. Seçili/odaktaki ajanın adı ve ayağının altındaki halka vurgu
  rengindedir.
- **Üst çubuk** (sağ üst): ekip adı ve "2/4 aktif" (çalışan + soru soran
  ajan / toplam), saat düğmesi ve yakınlık.
- **Kamera**: sürükleyerek kaydırılır, fare tekerleği ya da sağ üstteki
  **−** / **+** ile yumuşakça yakınlaşır (tekerlekte imlecin altındaki yer
  sabit kalır); ortadaki değer düğmesi varsayılana döner. İlk açılışta
  kamera masaların olduğu üst kısımdadır. Küçük harita yoktur.
- **Gündüz / gece**: **Saat** düğmesi otomatik → gündüz → gece arasında
  döner; seçim bu bilgisayarda kaydedilir, ofis yeniden açılınca aynı kalır. Otomatikte ofis bilgisayarın saatini izler;
  akşam kararır, masa ekranları ve tavan lambaları yanar, gündüz
  pencerelerden güneş düşer.
- Düz terminaller ofiste görünmez; sol alt köşede sayıları yazar. Ajan
  yoksa "Ofiste kimse yok" ve **Ajan** düğmesi çıkar.
- Ofisteyken terminaller kapanmaz, yalnız gizlenir. Ofis ekranda değilken
  çizim durur. Windows'ta "Animasyon efektlerini göster" kapalıysa (hareketi
  azalt) ofiste hiçbir şey kıpırdamaz ve ofis (Saat otomatikteyken) gündüz kalır.
- **Çizimler**: karakterler, eşya ve zeminler uygulamanın kendi kodla
  çizilmiş piksel çizimleridir; dış görsel paketi kullanılmaz.

### Dosyalar

Görünüm rayındaki **Dosyalar** ekibin proje klasörünü (depo çipindeki
klasör; yoksa genel çalışma klasörü) ağaç olarak gösterir. Dosyaya tıklayınca
yanında **salt okunur** önizleme açılır (2 MB üstü kırpılır, ikili dosya
açılmaz; Word/görsel/PDF önizlemesi Sohbet'teki panelle aynı). Ajanlar
yazdıkça ağaç kendiliğinden tazelenir. Üstteki **Gezgin'de aç** klasörü
Windows Gezgini'nde açar.

**Dosyalarda ara** (büyüteç simgesi, araç çubuğu sağ ucu): metin dosyalarında
(md, txt, ts/js, py, abap, json, csv, xml, yml, sql) ve Word belgelerinde
(.docx) büyük/küçük harfe duyarsız içerik araması yapar. Sonuçlar dosya adı,
satır numarası ve kısa önizleme olarak listelenir; tıklayınca dosya görüntüleyicide
o satıra gidilir. İptal düğmesiyle durdurulabilir. Sınırlar: dosya başına 2 MB,
toplamda 2.000 dosya, 10 saniye; `node_modules`, `.git` ve `.axet-code`
klasörleri atlanır.

### Terminal bölme yerleşimi

#### Yeni terminal eklerken

**+ Terminal** veya **+ Ajan** menü düğmelerine tıklayınca yeni bölme dengeli ızgaraya eklenir. 2 bölme → yan yana, 3 bölme → sol boydan / sağda ikili sütun, 4+ → satır satır ızgara. Bölmeler eşit alan alır; eski "sağa küçülerek gitme" sorunu giderildi.

#### Explicit (elle) bölme

Bölme başlığındaki **Sağa böl** / **Alta böl** düğmeleri, o bölmeyi tam olarak o yönde ikiye böler ve yalnızca o bölmenin payını etkiler.

#### Ayırıcı sürükle

İki bölme arasındaki **ayırıcıya** tıklayıp sürükle → serbest boyutlandırma.  
Ayırıcıya odaklanıp **← → ↑ ↓** ok tuşlarıyla da ayarlanır.  
Ayırıcıya **çift tıkla** → o bölmenin çocukları eşitlenir.

#### Bölme taşı / yer değiştir

Bölme başlığından **sürükle**, hedef bölmenin üzerine bırak:  
- **Ortaya** bırak → iki bölme yer değiştirir (xterm yeniden kurmaz).  
- **Kenara** bırak → kaynak oradan çıkar, hedefin o tarafına girer.  
- **Esc** → iptal.

#### Hazır yerleşimler

2+ bölme açıkken sağ üst köşede **ızgara simgesi** düğme belirir.  
Tıkla ve seç:

| Seçenek | Sonuç |
|---------|-------|
| Eşit ızgara | dengeli ızgara (varsayılan ekleme davranışı ile aynı) |
| Yan yana | Tüm bölmeler tek row split, eşit pay |
| Alt alta | Tüm bölmeler tek column split, eşit pay |
| Odak (biri büyük) | İlk bölme ~2/3, geri kalanlar sütun halinde 1/3 |

Hazır yerleşim, bölmeleri kapatıp açmaz; yalnızca ağacı yeniden kurar.


## Uygulamalar Ekranı

Raydaki **Uygulamalar** sekmesi (ızgara ikonu, **Ctrl+4**) hazır işleri kart
olarak listeler: Keşif özeti, Clean Core analizi, S/4 dönüşüm kapsamı,
Fit-Gap kontrolü, BBP, Kütüphane eşleştirme, FS/TS oluşturma, FS/TS inceleme,
CR boyutlandırma, ATC düzeltme kuyruğu, Customizing kontrol listesi, Kod kalite
karnesi, ekran ve Fiori taslağı, RAP Companion, Teslim dokümanı, Kullanıcı
dokümanı, Test senaryosu, Excel karşılaştırma, dump ve kök neden analizi,
Haftalık durum raporu. Kartlar SAP Activate fazlarına göre gruplanır
(Presales … Run); kenar çubuğundan faza süzebilir, arayabilirsin.

- Her uygulama arka planda **axet.code**'da, sohbetle aynı yoldan ve bizim
  yeteneklerimizle (skill) çalışır; axet.flows'a bağlanmaz. Kartı aç, formu
  doldur, **Oluştur**'a bas. İlerleme (araç adımları) ekranda görünür,
  **Durdur** ile kesebilirsin. Ajan bir şey sorarsa soru kartı çıkar.
- **Bilgi kutusu** — Her uygulamayı açınca geniş ekranda formun sağında,
  dar ekranda formun üstünde kısa bir kılavuz çıkar: ne işe yarar, ne zaman
  kullanılır, hangi girdiler gerekir, ne tür çıktı üretir ve SAP'ye dokunup
  dokunmadığı. Çalıştırma başlayınca bilgi kutusu kapanır.
- Çıktılar seçtiğin çalışma klasörüne (bağlı sistemin proje klasörü ya da
  varsayılan çalışma klasörü) `uygulama-ciktilari\<uygulama>\<tarih>` altına
  yazılır. Üretilen dosyalar listede; tıklayınca sağda açılır ve
  düzenlenebilir. **Sohbette devam et** aynı oturumu Axet Chat'te açar.
- Rozetler: **SAP sistemi gerekir** (önce Logon'dan bağlan), **SAP'ye yazar**,
  **Belge üretir**. Rolünde kurulu olmayan bir yetenek isteyen kart soluk
  görünür ve nedenini yazar.
- **RAP Companion** yalnız teknik danışmana görünür ve SAP'ye en son yazar:
  1. **Taslağı oluştur** — ajan SAP erişimi olmadan yalnız dosya üretir
     (`uygulama-ciktilari\rap\<ad>`: plan, tablo, CDS, BDEF, SRVD, SRVB,
     sınıf).
  2. **İnceleme** — her dosyayı açıp elle düzenleyebilir, bir adımı
     **yeniden üretebilir**, yazılmasını istemediğin dosyanın işaretini
     kaldırabilirsin.
  3. **Onayla ve DEV'e yaz** — yalnız sistem DEV ise ve onay kutusunu
     işaretlediysen etkin. Paket formda zorunludur, tahmin edilmez. Yazma
     sırasında her işlem için NTT Studio onay penceresi ve transport onayı
     yine çıkar.
- Karşılığı NTT Studio'da olmayan launcher uygulamaları en altta "Daha fazla
  uygulama" listesindedir; tıklayınca axet.flows varsayılan tarayıcıda açılır.
- **Şablonlar** — sık doldurduğun formu şablon olarak kaydedebilirsin: formu
  doldur, **Şablon Kaydet** düğmesine bas, bir ad ver. Aynı uygulamada
  "Şablondan Doldur" listesi çıkar; kalem ile yeniden adlandır, çöp kutusu ile
  sil. **Dışa Aktar** JSON dosyasına kaydeder, **İçe Aktar** başka makineden
  getirilen dosyayı yükler (dosya yolları ve sır içerikli alanlar otomatik
  temizlenir). Şablonlar `%APPDATA%\NTT Studio\app-templates.json` dosyasında
  saklanır; bozulursa yedeklenerek boş başlar.
- **Komut paletinden uygulama açma** — **Ctrl+K** paletinde uygulama adları ve
  eş anlamlıları ("FS oluştur", "teknik doküman", "dump", "mockup"…)
  aranabilir. Seçilince Uygulamalar ekranı açılır ve ilgili uygulamanın formu
  görünür (çalıştırmaz). Rolde veya bağlı sistemde eksiklik varsa öğe soluk
  görünür ve kısa neden yazılır. Kayıtlı şablonlar "Şablon: &lt;Uygulama&gt; —
  &lt;Şablon adı&gt;" biçiminde aynı paletten erişilebilir; seçilince form otomatik
  dolar.

## Proje Kartı

Kenar çubuğundaki bir projeye gelince **kart ikonu** (kredi kartı simgesi)
görünür. Tıklayınca o projeye ait bağlam kartı açılır.

### Ne saklıyor?

| Alan | Açıklama |
|---|---|
| Müşteri / proje adı | Yalnız **yerel** veridir; paylaşılmaz, dışa aktarılmaz. |
| Bağlı SAP sistemleri | Mevcut sistem listesinden seçilir; SID + DEV/QA/PRD rolü. |
| Varsayılan paket | **Kullanıcı yazar** — asistan **asla** tahmin etmez. Boşsa asistan sana sorar. |
| Varsayılan transport | Aynı kural: boşsa asistan sorar, uygulama tahmin etmez. |
| Proje kuralları / notlar | İsim standartları, kısıtlar, dikkat edilecekler. |
| Belge dili | Türkçe / İngilizce / Belirtilmemiş. |

### Nasıl kullanılıyor?

- **Sohbet turlarında**: her mesajın başına kısa bir `[Proje kartı]` bloğu
  eklenir — paket ve transport doldurulmuşsa değerleri, boşsa `[BİLİNMİYOR —
  kullanıcıya sor]` satırı yazar. Asistan boş alanı tahmin etmek yerine sana
  sorar.
- **Uygulamalar formunda**: RAP Companion'da paket alanı, karttan otomatik
  dolar (ama değiştirebilirsin). Transport onay penceresi yine çıkar — kart
  bunu atlamaz.
- **Sohbet başlığında**: kart dolu bir projede mesaj listesinin üstünde
  küçük bir bant görünür; tıklayınca kartı yeniden düzenleyebilirsin.

### Gizlilik

Müşteri / proje adı **yalnızca senin bilgisayarında** saklanır (`chat-sessions.json`).
Ajana gönderilen mesaj içinde kart bağlamı bulunur ama bu Anthropic'in normalde
görüntülediği veriden farklı değildir; ek olarak dışarı iletilen bir kanal yoktur.

## Pano Ekranı

Sol panelin altındaki **Pano** düğmesi açar; uygulama ilk açılışta da Pano ile başlar.

- **Dikkat şeridi** (üstte, yalnız varsa görünür): bekleyen SAP yazma onayı,
  soru soran ajan sayısı, hata alan ajan sayısı. Her satır tıklanabilir;
  ilgili ekrana (SAP Launcher ya da Ajanlar) götürür.
- **Sistemler**: bağlı sistemlerin listesi. Her sistem için SID, kullanıcı,
  kademe rozeti ve bağlantı durumu gösterilir. "Sohbette aç" Axet Chat'e geçer.
- **Ajanlar özeti**: çalışıyor / bekliyor / hatalı sayıları ve Ajanlar'a git
  bağlantısı.
- **Son sohbetler**: en son 5 sohbet başlığı; tıklayınca Axet Chat'e geçer.
- **Son uygulamalar**: en son 5 kullanılan uygulama adı; tıklayınca
  Uygulamalar ekranına geçer.
- **Jeton & Süre**: bugün ve son 7 günde axet-code oturumlarında kullanılan
  jeton ve tur sayısı (yalnız yerel veri). Veri yoksa kart görünmez, ağa
  bağlanmaz.
- **Transportlarım**: bağlı DEV sistemlerin açık transportları (salt okunur); DEV bağlı değilse ne yapacağını söyler.

## Bildirim Merkezi

Sol paneldeki mod ızgarasının sağında, **daralt düğmesinin hemen altında**
**zil ikonu** (**🔔**) bulunur. Daraltılmış şeritte de görünür. Okunmamış
bildirim varsa köşesinde sayı görünür.

- Zile tıklayınca panel açılır: son bildirimlerin listesi (en yeni üste).
- **Tümünü okundu say** düğmesiyle tüm bildirimler temizlenebilir.
- Her bildirime tıklayınca ilgili ekrana geçilir ve bildirim okundu olarak
  işaretlenir.
- Bildirimi kapatmak (Escape) veya panel dışına tıklamak paneli kapatır.

Bildirim kaynakları:
- Ajan bitti, soru sordu ya da hata aldı (sadece sen ekranın dışındayken).
- SAP yazma onayı bekleniyor.

Bildirimler yalnız bu makinede ve bu tarayıcı profilinde saklanır
(localStorage, en çok 200 kayıt). Bozuk dosya otomatik sıfırlanır.
Aynı kaynak birden çok kez bildirim gönderirse sayaç artar, yeni satır
açılmaz.

## Klavye Kısayolları

**Ctrl+/** (veya **F1**) tuşlarına basarak Klavye Kısayolları penceresini
açabilirsin. Pencere uygulamadaki tüm kısayolları listeler.

## Sık Sorulan Sorunlar

- **Ayarlarım birden varsayılana döndü**: Ayar dosyası (config.json)
  okunamazsa uygulama varsayılanlarla açılır ama bozuk dosyayı silmeden önce
  aynı klasöre `config.json.bozuk-<tarih>` olarak yedekler
  (`%APPDATA%\axet-sap-launcher`). Ayar dosyası artık yarıda kalmayacak
  şekilde (önce geçici dosyaya) yazılıyor.
- **RFC köprüsü "portu NTT Studio dışında bir süreç tutuyor"**: 8788'i
  uygulamanın başlatmadığı bir süreç tutuyor (çoğunlukla önceki bir oturumdan
  kalan köprü). O süreci kapat ya da bilgisayarı yeniden başlat, sonra yeniden
  bağlan.
- **Sohbete eklediğim dosyaya tıklayınca**: belge ve görseller (png, jpg,
  pdf, docx, xlsx, md, txt…) proje klasörü dışında olsalar da varsayılan
  uygulamayla açılır; çalıştırılabilir ya da tanınmayan dosyalar yalnızca
  klasörde gösterilir.
- **"Bu sisteme ağ üzerinden erişilemiyor"**: VPN bağlı değil veya sistem
  şu an kapalı/erişilemez olabilir.
- **401 Unauthorized**: Kullanıcı adı/şifre yanlış veya hesap kilitli.
- **SAML SSO hatası (Cloud sistemlerde)**: Bazı BTP/Cloud sistemleri SAML
  ile giriş ister; `sap-context.md` dosyasında bu durum için adım adım
  çözüm (tarayıcı ile giriş, cookie kaydetme) otomatik yazılır.
- **Sertifika hatası**: Uygulama kendisi sertifikayı güvenilir listeye
  eklemeye çalışır; başarısız olursa not olarak `sap-context.md`'ye yazılır.
- **"Route permission denied" / -94 (SAProuter'lı sistemler)**: Bazı
  müşterilerin SAProuter'ı SAP Logon'un kullandığı native bağlantıya izin
  verirken ADT'nin düz HTTPS'ini engeller. Bu durumda uygulama artık bir
  **RFC bridge**'i kendisi otomatik başlatır ve kimlik bilgilerini RFC
  üzerinden doğrular — gereken Python + pyrfc + SAP NW RFC SDK uygulamaya
  gömülü geldiği için **hiçbir şey kurman gerekmez**; terminal açılır ve
  `%sap-adt-readonly` doğrudan çalışır. Çok nadir bir durumda (uygulama
  kurulumu bozuksa) otomatik başlatma başarısız olabilir; bu durumda
  `sap-context.md`'deki "RFC Bridge Modu" bölümü ne yapman gerektiğini
  yazar.
- **VPN açık ama "Zaman aşımı" veriyor, hâlbuki Eclipse/SAP GUI aynı VPN'den
  bağlanabiliyor (SAProuter'ı OLMAYAN sistemler)**: Bazı kurumsal ağlarda
  firewall, SAP'ın native protokollerine (SAP GUI DIAG, RFC/gateway
  portuna) izin verirken ADT'nin kullandığı düz HTTPS'i tamamen engeller —
  bu durumda Eclipse ADT da (fark etmeden) RFC üzerinden bağlanıyor
  olabilir. Uygulama bunu artık kendisi tespit eder: SAP'ın native gateway
  portu (DIAG portu + 100) erişilebilirse otomatik olarak **doğrudan RFC
  bridge** moduna geçer (SAProuter gerekmez), terminal normal şekilde
  açılır. Bu da başarısız olursa, port kesinlikle firewall/VPN tarafında
  engelli demektir — IT/network ekibine bu makineden ilgili sisteme
  HTTPS erişimi açtırman gerekir.
- **Uygulama açılırken yavaş/donuk hissediliyor**: Genellikle SAP Logon'un
  landscape dosyasındaki **network Include** (merkezi/paylaşılan landscape)
  dosyalarından biri VPN kapalıyken/ağ yavaşken okunmaya çalışıldığı için
  olur. Uygulama artık bu okumaları paralel ve zaman sınırlı (4 saniye)
  yapıyor, tek bir ulaşılamayan ağ yolu tüm açılışı kilitlemiyor — ama VPN
  bağlıysa ve ağ hâlâ yavaşsa ilk açılış birkaç saniye sürebilir, bu
  normaldir. Bildirimler (toast) art arda aynı mesajı gösteriyorsa
  yığılmaz, "×3" gibi bir sayaçla tek toast'ta birleşir; bir toast'a
  tıklayarak hemen kapatabilirsin.
- **Dışarıdan (Notepad, tarayıcı vb.) kopyaladığım hiçbir şeyi yapıştıramıyorum
  (uygulama içinde kopyaladığım bir şeyi yapıştırabiliyorum)**: Bu bir
  uygulama hatası değil — bilgisayarın şirketin **Windows Information
  Protection (WIP)** güvenlik politikası altındaysa, Windows bilinçli olarak
  izin listesine eklenmemiş uygulamaların (bu uygulama dahil) panodaki gerçek
  veriyi okumasını engeller; uygulama sadece panoda bir şey olduğunu görebilir,
  içeriği asla alamaz. **Çözüm**: BT/güvenlik ekibine bu uygulamayı
  (`NTT Studio.exe`) WIP'in "İzin Verilen Uygulamalar" listesine
  ekletmeni iste — bu tek gerçek çözüm, uygulama kendi başına bu engeli
  aşamaz. Uygulama İÇİNDE kopyala-yapıştır (bir sistem adını başka bir alana,
  vb.) bu kısıtlamadan etkilenmez, normal çalışır.

- **Sohbette cevap balonu BOŞ geliyor**: Bu artık sessizce olmuyor — uygulama
  metinsiz bir turu başarılı saymıyor, balonu hata olarak işaretleyip ne
  olduğunu yazıyor. Mesaj "yedek kipte çalıştı" diyorsa sol alttaki
  **Hazırlık** ekranından bir proje klasörü seç: kalıcı kip ancak o zaman
  açılıyor. Aynı mesajı "Yeniden üret" ile bir kez daha denemek de çoğu
  durumda yeter; tekrarlıyorsa axet-code sürümünü Company Portal'dan güncelle.
- **Açılışta Windows "This app can't run on your PC" penceresi çıkıyor, model
  seçici "Yükleniyor..." kalıyor**: axet-code'un program dosyası
  (`axet-code.exe`) bozulmuş — çoğunlukla axet-code kendini güncellerken
  program açık kaldığı için dosya 0 bayta düşüyor. NTT Studio artık bozuk
  dosyayı **hiç çalıştırmıyor** (pencere çıkmaz) ve Hazırlık ekranında
  "axet-code program dosyası bozuk" der. Kurtarma: NTT Studio'yu ve tüm
  axet-code pencerelerini kapat, `%LOCALAPPDATA%\axet-code\bin\axet-code.exe`
  dosyasını sil, axet-code'u **Company Portal**'dan yeniden yükle.
  `%TEMP%\axet-code-update.msi` duruyorsa Win+R ile
  `msiexec /fa "%TEMP%\axet-code-update.msi"` de onarır.
- **"Ajan bu sistemde: ADT sunucusu çalışmıyor"** (8787 açılmıyor, ama SAP
  bağlantısı/PING çalışıyor): Logon ekranındaki o öbek artık altına **"Son
  açma denemesi: ..."** satırıyla nedenini de yazıyor; günlükte de
  `adt.sunucu ... sebep=...` satırı var. Sık nedenler:
  - `mcp`/`requests`/`python-dotenv` kurulu değil → Hazırlık'taki Doktor
    satırının verdiği `py -m pip install ...` komutunu çalıştır.
  - "Python başlatıcısı yorumlayıcıyı açamadı" → PATH'teki bir `python3.exe`
    bozuk ya da başka mimari. `where python3` ile bulup kaldır/düzelt.
    (Sunucu artık `py -3` ile açılıyor, yani Doktor'un "tamam" dediği Python'u
    kullanıyor; PATH'teki başka bir `python3.exe` onu ele geçiremiyor.)
  - Port dolu → 8787'yi başka bir uygulama kullanıyor. Artık bağlantı bu
    yüzden düşmüyor: sistem 8800–8899 arasında boş bir porta geçer
    (`sap-context.md` gerçek portu yazar).
  Ajanın kendi başlattığı eski bir sunucu 8787'yi tutuyorsa (ör. DEV'de
  "yalnızca 20 salt okunur araç var, yazma yok" diyorsa) **sisteme yeniden
  bağlanmak** artık onu kapatıp doğru sunucuyu açıyor.
- **Sohbette yalnızca "EOF" ya da "Not authenticated" görünüyor / sıfırdan
  kurulumda "cevap metni üretmedi"**: axet-code'un ilk kurulumu (giriş, proje,
  model seçimi) bitmemiş; sohbet axet-code'u penceresiz çalıştırdığı için bu
  soruları soramıyor. Ajanlar ekranında bir axet-code ajanı aç (ya da
  terminalde `axet-code` yaz), girişi ve model seçimini bitir, sonra mesajı
  yeniden gönder. Uygulama bu durumda artık doğrudan bunu söylüyor.
- **Bir arıza tekrar ediyor, destek istiyorsun**: Uygulama kendi günlüğünü
  `%APPDATA%\axet-sap-launcher\logs\ntt-studio.log` dosyasına yazıyor. Bu
  dosyayı gönül rahatlığıyla gönderebilirsin: içinde **yalnızca sayaçlar ve
  durumlar** var (hangi kip, kaç mesaj, kaç araç, sürüm). Yazdığın mesajlar,
  ajanın cevapları, dosya içerikleri ve şifreler bu dosyaya **hiçbir zaman**
  yazılmaz.
