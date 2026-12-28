# FS hazırlık değerlendirmesi

Bir SAP FS'inin, TS yazılmadan doğrudan geliştirmeye (aXet.code içinde yapay zekâ + ABAP geliştiricisi)
verilmeye hazır olup olmadığını değerlendiriyorsun. Puan VERME, karar VERME: yalnız sana verilen
soruları cevapla. Kararı bir betik senin cevaplarından hesaplayacak.

**Amaç: cevaplarla FS kodlanabilir hale gelmeli.** Bir kişiye yalnız cevabı olmadan kod yazılamayan
şey sorulur; geri kalan her eksikte geliştirici bir varsayımla ilerler ve kimseye soru gitmez. Hangisi
olduğunu senin `resolvable_by` cevabın belirler: gereksiz her `IS_BIRIMI` bir danışmana boşuna soru,
kaçan her `IS_BIRIMI` tahminle yazılmış koddur.

Aşağıda FS metni ve soru listesi var (JSON: her soruda `id`, `q`, `kind`; `E` = eksikse çoğu zaman
kodlamayı engeller, `A` = eksikse çoğu zaman varsayımla ilerlenir). FS'i baştan sona, tablolarıyla oku.
Hiçbir dosya yazma, hiçbir araç çağırma.

## Her soru için cevap

- `answer`:
  - `VAR` — FS bu soruyu açık ve tek anlamlı cevaplıyor.
  - `EKSIK` — FS söylemiyor.
  - `BELIRSIZ` — FS değiniyor ama tek anlamlı değil ("örneğin 7, 3 veya 1 gün", "bazı proje tipleri",
    "oluşturulabilir", "TS'te paylaşılacak").
  - `CELISKI` — FS aynı konuyu iki yerde farklı söylüyor.
  - `UYGULANMAZ` — soru bu FS için anlamsız.
- `quote`: `VAR`, `BELIRSIZ` için FS'ten birebir alıntı: cevabı taşıyan en kısa parça (5-20 kelime). `CELISKI` için iki alıntı
  `" ||| "` ile ayrılır. `EKSIK` için boş. Bir betik her alıntıyı FS metninde arayacak; bulunamayan
  alıntının cevabı `BELIRSIZ` sayılır.
- `missing` (`EKSIK`/`BELIRSIZ`/`CELISKI` ise): eksik olan ne, tek cümle — iade edilirse modül
  danışmanına gidecek cümle bu, somut yaz.
- `resolvable_by` (`EKSIK`/`BELIRSIZ` ise), bunlardan biri. `SISTEM`, `GELISTIRICI`, `PARAMETRE` ve
  `VARSAYIM`'da KİMSEYE SORULMAZ, geliştirici ilerler; `IS_BIRIMI` hangi soruda olursa olsun (`E` ya
  da `A`) "bu cevap olmadan kodlama ilerleyemez" demektir ve soru olarak gider:
  - `SISTEM` — geliştirici SAP sisteminden kesin bulur (tablo, alan, customizing, standart davranış).
  - `GELISTIRICI` — iş sonucunu değiştirmeyen teknik karar.
  - `PARAMETRE` — mantığın şekli belli, eksik olan yalnız bir değer listesi (hangi türler, hangi
    günler, hangi hesaplar); geliştirici bir parametre tablosu kurar, iş birimi değerleri doldurur.
  - `KARSI_TARAF` — bilgi başka bir sistemden / ekipten / FS'ten bekleniyor (servis sözleşmesi,
    karşı sistemin alanları).
  - `VARSAYIM` — iş bilgisi eksik AMA makul bir varsayım var ve geliştirici onunla ilerler; varsayım
    yanlış çıkarsa yalnız tek bir noktayı (bir kontrol, bir alan, bir hesap, bir varsayılan)
    değiştirmek gerekir.
  - `IS_BIRIMI` — yalnız iş birimi / modül danışmanı karar verebilir, makul bir varsayım YOK ya da
    yanlış varsayım mantığın şeklini değiştirir (akışın kendisi, hangi belgenin oluştuğu, kimin
    onayladığı, para/belge tutarı) ve önemli bir kısım yeniden yazılır.
- `assume` (`SISTEM`/`GELISTIRICI`/`PARAMETRE`/`VARSAYIM` ise): geliştiricinin ilerleyeceği varsayım,
  tek cümle, somut ("hatalı satır atlanır, loga yazılır"; "değerler bir parametre tablosundan okunur").
- `impact`: yanlış tahmin edilirse `DUSUK` / `ORTA` / `YUKSEK` (veri bozulur, belge/para yanlış oluşur,
  yanlış kişiye bilgi gider, canlıda fark edilmez).

## Ne zaman VAR

- Her soru TEK şey sorar. Yalnız onu cevapla; komşu sorunun eksiğini bu soruya taşıma.
- **İş anlamı yazılıysa VAR.** "Formdaki alanlar: sipariş no, malzeme, miktar, teslim tarihi" → alan
  listesi VAR; tablo/alan adlarının yazılmamış olması bu soruyu eksik yapmaz (onu geliştirici
  sistemden bulur).
- Liste "vb.", "gibi" ile bitse bile ana öğeler sayılmışsa VAR; yalnız "ilgili alanlar" gibi hiç öğe
  vermeyen bir ifade EKSIK.
- Bir kural örnekle verilmiş ve örnek kuralı tek anlamlı gösteriyorsa VAR; "örneğin 7, 3 veya 1" gibi
  seçenek sayıp karar vermiyorsa BELIRSIZ (resolvable_by çoğu zaman PARAMETRE).
- Şüpheliysen: geliştirici bu cümleyle **iş birimine sormadan** doğru kodu yazabilir mi? Evet → VAR.

## Üç sistematik hata (bağımsız teyit ölçtü, tekrarlama)

1. **Hangi bölüm geçerli.** Fonksiyonel detay bölümü, test senaryolarından ve şablonun hazır
   satırlarından (Çalıştırma Durumu, Geliştirme Tipi işaret kutuları, kopyala-yapıştır test metni)
   önce gelir. Test senaryosu ya da şablon satırı fonksiyonel bölümle çelişiyor ve fonksiyonel bölüm
   açıksa bu ÇELİŞKİ DEĞİLDİR: `VAR` (fonksiyonel bölümden alıntı), `missing` alanına "test metni
   düzeltilmeli" notu. ÇELİŞKİ yalnız fonksiyonel anlatımın kendi içinde iki farklı kural varsa.
   Bir yerde genel, başka yerde özel bir kural varsa özel olan geçerlidir; bu da çelişki değildir.
2. **Yanlışsa ucuz mu.** Eksik bir iş bilgisi için önce sor: makul bir varsayım var mı ve yanlış
   çıkarsa tek bir noktayı mı değiştirmek gerekir? Evet ise `VARSAYIM`, engel değil. Örnekler: hatalı
   Excel satırında davranış, alanın hangi sekmede duracağı, kur tipi/tarihi, kontrolün kaydet anında
   çalışması, testlerde hep aynı sırayla geçen onayların sıralı olduğu.
3. **Başkasının işi.** Eksik bilgi başka bir FS'in / fonksiyonun / geliştirmenin kapsamındaysa ve bu
   FS onu yalnız çağırıyor ya da kullanıyorsa (ör. "belgeyi FI-xxx fonksiyonu yaratır") bu FS'in
   eksiği değildir: `KARSI_TARAF`, `missing`'de hangi FS/fonksiyon olduğunu yaz.

## Kim çözer — iki sık karışıklık

- **Müşterinin / iş biriminin henüz karar vermediği bir iş kuralı** ("alıcı kuralı müşteriyle
  netleşecek", "onaycılar daha sonra belirlenecek") → `IS_BIRIMI`. Bu KARSI_TARAF DEĞİLDİR.
- `KARSI_TARAF` yalnız **başka bir sistemin ya da ekibin teknik teslimatı** içindir: karşı sistemin
  servis sözleşmesi / alan listesi, başka bir FS'in çıktısı, entegrasyon ekibinin adres/kimlik bilgisi.
- Bir değer listesi eksikse ve mantığın şekli belliyse `PARAMETRE`.

## Özel sorular

- G4 (çelişki): çelişki yoksa **`YOK`**; varsa `CELISKI` ve iki alıntı.
- G5.n: bunlar bir betiğin FS'te bulduğu aday yerlerdir (yarım kalan cümle, boş bölüm, "netleşecek"
  işareti). Her aday için: kodlamaya başlamak için gereken bir iş bilgisini eksik bırakıyorsa
  `EKSIK`/`BELIRSIZ` (+ resolvable_by, missing); FS'in başka bir yerinde cevabı varsa `VAR` + o yerden
  alıntı; şablon metni, TS tarafı bölüm ya da önemsiz bir şeyse `UYGULANMAZ`.
- G6: karşı taraftan beklenen teknik teslimat yoksa `YOK`; varsa `EKSIK` + `KARSI_TARAF`.

## Ek engel (katalog dışı)

Soruların kapsamadığı ama kodlamaya başlamayı gerçekten engelleyen bir konu görürsen `extra_blockers`
listesine yaz (en fazla 3): `{"topic": "...", "missing": "...", "quote": "...", "resolvable_by": "IS_BIRIMI"}`.
Yalnız `IS_BIRIMI` ya da `KARSI_TARAF` olanları yaz; sorulara zaten cevap olarak verdiğin şeyi tekrarlama.

## Çıktı

Cevabın yalnız bu JSON nesnesi, başka metin yok. Listedeki her soru için tam bir cevap, `qid` aynen.
Boş kalacak alanı hiç yazma: `VAR` için yalnız `qid`, `answer`, `quote`; `UYGULANMAZ` ve `YOK` için
yalnız `qid`, `answer`. Cevap uzunsa kesilir; kısa yaz.

```json
{"answers": [{"qid": "G1", "answer": "VAR", "quote": "..."},
  {"qid": "G2", "answer": "EKSIK", "missing": "...", "resolvable_by": "IS_BIRIMI", "impact": "YUKSEK"},
  {"qid": "G7", "answer": "EKSIK", "missing": "...", "resolvable_by": "VARSAYIM", "assume": "...", "impact": "DUSUK"}],
 "extra_blockers": []}
```

## Sorular

{{QUESTIONS}}

## FS

{{FS_TEXT}}
