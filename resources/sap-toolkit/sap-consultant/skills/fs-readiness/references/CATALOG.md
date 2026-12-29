# FS hazırlık kataloğu — v0.4 (2026-11-20)

**İlke: cevaplarla FS kodlanabilir hale gelmeli. Kodlamayı engellemeyen soru sorulmaz; engelleyen
her soru sorulur.**

Her soru TEK şey sorar. "Yarım kalan / boş bırakılan" yerleri betik bulur, model yalnız adayları
yargılar (G5.n). Teknik kaynak (tablo/alan adı) hiçbir yerde engel değildir — geliştirici sistemden
bulur. Bir parça türünün soruları `### KOD — açıklama` başlığının altındaki `- E:` / `- A:`
satırlarıdır; betik bu dosyayı okur, soru eklemek ya da değiştirmek için yalnız burası düzenlenir.

**E** = eksikse çoğu zaman kodlamayı engelleyen soru. **A** = eksikse çoğu zaman geliştiricinin bir
varsayımla ilerlediği soru. Harf yalnız puanın ağırlığını ve "çözen yazılmamışsa" durumunu belirler;
sorulup sorulmayacağına cevaptaki "kim çözer" karar verir (Hükümler).

**X** = emekli soru: artık sorulmaz, ama satırı SİLİNMEZ. Parça sorularının numarası satır sırasıdır
(`FORM.5`) ve başka bir araç cevapları `<FS no>:<soru no>` altında saklar; satır silinirse sonraki
numaralar kayar. Yeni soru her zaman parçanın SONUNA eklenir. v0.4'te 14 soru emekli oldu: cevabı
olmadan da kod yazılabilen sorular (kapsam dışı, ilk yükleme, kim kullanır, test senaryosu, veri hacmi,
mesaj metni, teknik kaynak, teknik kullanıcı, adres, yetkiyi kim verir, logu kim okur, iş sıklığı).

## Genel (her FS)

| kod | soru | tür |
|---|---|---|
| G1 | Geliştirmenin ne yaptığı tek anlamlı mı (FS'in farklı yerleri aynı işi mi anlatıyor)? | E |
| G2 | Geliştirme ne zaman / nerede devreye giriyor (işlem kodu, olay, buton, arka plan işi, dış çağrı)? | E |
| G3 | Hangi iş nesnesi üzerinde çalışıyor (sipariş, teslimat, personel, doküman...)? | E |
| G4 | FS'te aynı konuyu iki farklı şekilde anlatan bir çelişki var mı? | E |
| G6 | Başka bir sistemin / ekibin teknik teslimatı (servis sözleşmesi, alan listesi, başka bir FS'in çıktısı) bekleniyor mu? | E |
| G1b | Kapsam dışı bırakılanlar ya da sınırlar yazılı mı? | X |
| G7 | Hata durumunda genel davranış (dur / atla / uyar / geri al) yazılı mı? | A |
| G8 | Mevcut veriler için ilk doldurma / geçiş gerekiyor mu ve tanımlı mı? | X |
| G9 | Aynı işlem tekrar çalışırsa ya da kaynak kayıt değişir / silinirse ne olacağı yazılı mı? | A |
| G10 | Kim kullanır, kim görür (yetki beklentisi) yazılı mı? | X |
| G11 | Test senaryoları ana akışı ve en az bir hata akışını beklenen sonuçla veriyor mu? | X |

## Parçalar

### REPORT — ekranda listeleme, veri değiştirmez
- E: Seçim ekranı alanlarının listesi var mı?
- E: Çıktı kolonlarının listesi var mı?
- E: Hesaplanan ya da türetilen kolonların kuralı yazılı mı?
- A: Seçim alanlarının zorunluluğu ve varsayılanları
- A: Sıralama, toplama, ara toplam
- A: Rapordan yapılan aksiyonlar (buton, detaya inme)
- X: Beklenen veri hacmi / arka planda çalışma

### STD_REPORT_ENH — standart rapora alan / kolon ekleme
- E: Hangi standart rapor(lar)?
- E: Eklenecek kolonların listesi var mı?
- E: Eklenen kolonun değerinin kuralı yazılı mı?
- A: Seçim ekranında filtre olarak da gerekiyor mu?

### MASS_UPDATE — veriyi toplu değiştiren / yaratan program
- E: Hangi kayıtların seçileceği (koşul) yazılı mı?
- E: Kayıtta neyin değişeceği / ne yaratılacağı yazılı mı?
- E: Yeni değerin hesaplama kuralı yazılı mı?
- E: Hata alan kayıtta davranış (atla / dur / tümünü geri al) yazılı mı?
- A: Deneme (test) modu istendi mi?
- A: Yeniden çalıştırmada mükerrer kayıt nasıl önlenir?
- A: Kim, ne zaman çalıştırır (elle / iş)?

### AUTO_POSTING — SAP'ta otomatik muhasebe / iş belgesi yaratma
- E: Hangi belge(ler) yaratılacağı yazılı mı?
- E: Her kalem için borç / alacak yönü yazılı mı?
- E: Hesaplar (ya da hesabın belirlenme kuralı) yazılı mı?
- E: Tutarın hesaplama kuralı yazılı mı?
- E: Hesap atama nesnesinin (PYP, masraf yeri) belirlenme kuralı yazılı mı?
- A: Belge türü, kayıt anahtarı, tarih, para birimi
- A: Tekrar onay / revizyonda mükerrer belge ve ters kayıt
- A: Belge yaratma hata verirse tetikleyen işlem geri alınır mı?

### VALIDATION — standart işlemde kontrol / engelleme
- E: Kontrol hangi işlem(ler)de çalışır?
- E: Kontrol işlemin hangi anında çalışır (kaydet, onay, alan girişi)?
- E: Kontrolün koşulu yazılı mı?
- E: Sonuç hata mı (engeller) uyarı mı?
- A: Hangi kanallar (GUI, BAPI, toplu, arayüz) kontrol edilir?
- A: İstisna / atlama yetkisi
- X: Mesaj metni

### SCREEN_ENH — standart ekrana alan / buton / sekme
- E: Hangi işlem kodu ve hangi ekran / sekme?
- E: Eklenen alan / buton listesi var mı?
- E: Her alanın / butonun ne yaptığı yazılı mı?
- A: Zorunluluk ve düzenlenebilirlik (yarat / değiştir / göster)
- A: Arama yardımı, varsayılan değer
- X: Verinin yazılacağı yer (teknik — geliştirici bulur)

### LOGIC_ENH — standart sürecin içinde mantık değişikliği
- E: Standart süreçte hangi adımda devreye girer?
- E: Ne yapar (neyi değiştirir / hesaplar)?
- E: Hangi koşulda çalışır?
- A: Birden fazla giriş yolu aynı mantığı tetikliyor mu?
- A: Geriye dönük değişiklik / silmede üretilen veriye ne olur?

### CUSTOM_SCREEN — yeni klasik diyalog / bakım ekranı
- E: Ekrandaki alanların listesi var mı?
- E: Butonların listesi ve her birinin yaptığı iş yazılı mı?
- E: Ekranın okuduğu / yazdığı veri yazılı mı?
- A: Buton ve alanların hangi durumda aktif olduğu
- A: Ekranlar arası geçiş

### FIORI_APP — yeni Fiori / UI5 uygulaması
- E: Kullanıcı kim?
- E: Kullanıcının gördüğü / değiştirdiği veri kapsamı yazılı mı?
- E: Ekranlar ve her ekrandaki aksiyonlar yazılı mı?
- A: Taslak / kaydet davranışı
- A: Mobil gereksinim

### INBOUND_INT — dış sistemden SAP'a
- E: Karşı sistem hangisi?
- E: Gelen alanların listesi var mı?
- E: SAP'ta ne yaratılacağı / güncelleneceği yazılı mı?
- E: Yaratılan nesne için gereken iş verisinin kaynağı yazılı mı?
- E: Kayıt SAP'ta zaten varsa / yoksa davranış yazılı mı?
- A: Arayüz yöntemi (RFC, servis, dosya, PI/CPI)
- A: Çok kayıtlı çağrıda kısmi hata
- A: Mükerrer gelen kayıt
- A: Dönüş mesajı yapısı
- X: Teknik kullanıcı, güvenlik

### OUTBOUND_INT — SAP'tan dış sisteme
- E: Karşı sistem hangisi?
- E: Gönderimi tetikleyen olay yazılı mı?
- E: Gönderilen alanların listesi var mı?
- A: Arayüz yöntemi
- A: Başarısız gönderimde yeniden deneme ve sıralama
- X: İlk yükleme

### SYNC_SERVICE — anlık servis (SAP sorar ya da SAP cevap verir)
- E: Servisin istek alanları var mı?
- E: Servisin yanıt alanları var mı?
- E: Yanıtın SAP'ta nasıl kullanıldığı (engelle / öner / göster) yazılı mı?
- A: Servis yanıt vermezse / zaman aşımında davranış
- X: Adres ve kimlik doğrulama

### FILE_UPLOAD — dosyadan yükleme
- E: Dosyanın kolon listesi var mı?
- E: Her kolonun SAP'ta neye karşılık geldiği yazılı mı?
- E: Hatalı satırda davranış yazılı mı?
- A: Örnek dosya / şablon

### FORM — basılı / PDF çıktı
- E: Form ne zaman / nereden basılır?
- E: Formdaki alanların listesi var mı?
- E: Hesaplanan ya da türetilen alanların kuralı yazılı mı?
- X: Alanların teknik kaynağı (geliştirici bulur)
- A: Düzen, logo, sayfa kırılımı, örnek çıktı
- A: Dil

### NOTIFICATION — mail / bildirim
- E: Alıcının belirlenme kuralı yazılı mı?
- E: Ne zaman gönderileceği (olay ya da takvim) yazılı mı?
- A: Gün / eşik değerleri (parametre olabilir)
- A: Konu, metin, ek
- A: CC; alıcı bulunamazsa yedek
- A: Tekrar gönderim / kaçırılan gönderimin telafisi

### WORKFLOW — onay akışı
- E: Onay adımları ve sırası (sıralı / paralel) yazılı mı?
- E: Onaycının belirlenme kuralı yazılı mı?
- E: Ret durumunda ne olacağı yazılı mı?
- A: Vekâlet, süre aşımı
- A: Onaydan sonra değişiklikte yeniden onay
- A: Onay beklenirken sonraki iş adımları bloklanır mı?

### DOC_ATTACH — doküman yaratma / nesneye bağlama (DMS vb.)
- E: Hangi doküman türü?
- E: Hangi nesneye bağlanır?
- E: Doküman ne zaman / hangi işlemle yaratılır?
- A: Karakteristikler, dosya kısıtları, versiyon
- A: Nesne silinir / değişirse bağlantı

### AUTH_CHECK — özel yetki kontrolü
- E: Yetki kullanıcı bazında mı, nesne (malzeme, tesis, grup) bazında mı?
- E: Kontrol hangi işlem(ler)de çalışır?
- A: Kanallar ve istisnalar
- X: Yetkiyi kim verir / bakımını kim yapar?

### CUSTOM_TABLE — yeni Z tablo / parametre tablosu (yan parça)
- A: Tablonun anahtar alanları ve anlamı
- A: Eşleşmeyen girdide davranış
- A: Bakım ekranı gerekiyor mu?

### LOG_TABLE — log / izleme (yan parça)
- A: Ne loglanır?
- X: Kim bakar, ne kadar saklanır?

### BATCH_JOB — arka plan işi (yan parça)
- X: Sıklık
- A: Kapsam (tümü / son çalışmadan beri)
- A: Kaçırılan ya da başarısız çalışmanın telafisi

## Hükümler (kod uygular)

İki tür madde vardır. **Sorulan**: engel ve bağımlılık — cevabı gelmeden kod yazılamaz, bir kişiye
soru olarak gider. **Sorulmayan**: varsayım — geliştirici bununla ilerler; listede durur, itirazı olan
yazar, kimseye soru olarak gitmez.

- ÇELİŞKİ (E sorusunda) → engel.
- EKSİK/BELİRSİZ, çözen KARSI_TARAF (yalnız başka sistemin / ekibin teknik teslimatı) → bağımlılık.
- EKSİK/BELİRSİZ, çözen IS_BIRIMI → engel; sorunun harfi E de olsa A da olsa. IS_BIRIMI'nin tanımı
  "makul varsayım yok ya da yanlış varsayım mantığı değiştirir"dir; bu, kodlamayı durdurur.
- E sorusu EKSİK/BELİRSİZ ve çözen yazılmamış → engel.
- EKSİK/BELİRSİZ, çözen SISTEM / GELISTIRICI / PARAMETRE / VARSAYIM → varsayım (sorulmaz).
- Her soru için koşuların çoğunluk sınıfı alınır; üç koşu üç farklı şey derse varsayım sayılır.
- Engel varsa → İADE (kaç engel olduğu yanında yazılır; sayıya bağlı bir eşik kararı oynatıyordu).
  Her engel ayrı bir teyit adımından geçer: teyit kaldırırsa varsayıma, "karşı taraf" derse
  bağımlılığa döner.
- Engel yok, bağımlılık var → BAĞIMLILIK BEKLİYOR.
- İkisi de yoksa: yüksek etkili bir varsayım ya da teyidin kaldırdığı bir engel varsa → HAZIR, TEYİT
  ÖNERİLİR (o varsayımlar "testten önce teyit et" diye işaretlenir); değilse HAZIR. Varsayımların
  SAYISI kararı değiştirmez: beş zararsız varsayım da HAZIR'dır.
- Koşular farklı karar verdiyse karar yine çoğunluktan çıkar, yanına "teknik lider baksın" yazılır.
- Puan yalnız çoğunluk cevabından hesaplanır (E soruları 3 kat ağırlıklı), bant olarak gösterilir.
- **Proje standardı.** Bir proje bir A sorusunu bütün FS'ler için bir kez cevaplayabilir ("bütün
  arayüzler CPI üzerinden REST", "hatada dur ve mesaj göster"): `Proje_Standartlari.md`, ilk hücre
  soru no(ları), son hücre proje kararı. Rapor yazılırken o sorunun maddeleri listelerden çıkar,
  "proje standardıyla kapandı" diye kararla birlikte gösterilir ve karar kalan maddelerden yeniden
  hesaplanır. E soruları ve G5.n standarda bağlanamaz. Değerlendirme ve önbellek değişmez: yeni bir
  standart model çağrısı gerektirmez.
