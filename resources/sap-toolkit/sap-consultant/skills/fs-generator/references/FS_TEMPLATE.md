# [FS-NO] — [GELİŞTİRME BAŞLIĞI]

<!-- Varsayılan NTT FS şablonu. Kullanıcı kendi şablonunu verdiyse ya da reçetede
     `doc_template:` satırı varsa başlıklar O şablondan gelir; aşağıdaki içerik kuralları
     yine geçerlidir. Köşeli alanlar reçeteden (CLAUDE.md), kullanıcı girdilerinden ve
     analiz dokümanlarından doldurulur. Reçete ek zorunlu bölüm tanımlıyorsa sona eklenir.

     KURALLAR (ts-generator'ın references/SPEC_LENGTH.md dosyası, tek yer):
     - Sayfa bütçesi kapsama göre, render sonrası ölçülür: basit 4, orta 8, karmaşık 14.
     - Bu geliştirmede karşılığı olmayan bölüm YAZILMAZ; numarası boş kalır ve en sondaki
       tek "Kapsam dışı bölümler:" satırına girer. "Bu geliştirmede arayüz yoktur." diye
       kapatılan bölüm yoktur.
     - Her zaman yazılır: 1, 2, 4, 5, 10, 11, 12.
     - Bilinmeyen ama gerekli olan (ör. yetki) kapsam dışı değildir: bölümde tek satır
       [Açık Konu] olarak yazılır ve 11'e girer.
     - Liste gibi olan her şey tablodur; her geliştirme için doğru olan paragraf yazılmaz. -->

## 1. Doküman Kontrolü

| Alan | Değer |
|---|---|
| FS No | [FS-<MODÜL>-<NNN> — reçetedeki numaralandırma] |
| Geliştirme No | [geliştirme kodu, ör. MM014 — geliştirme listesinden; yoksa satır silinir] |
| Jira No | [talep anahtarı, ör. SAP-11776; yoksa satır silinir] |
| Geliştirme Başlığı | [BAŞLIK] |
| Müşteri | [reçeteden] |
| Proje | [reçeteden] |
| Modül | [FI / SD / MM / ...] |
| WRICEF Tipi | [Report / Interface / Conversion / Enhancement / Form / Workflow] |
| Kapsam Düzeyi | [basit / orta / karmaşık — tip + bileşen sayısı] |
| SAP Ürün + Sürüm | [reçeteden] |
| Hazırlayan | [DANIŞMAN ADI] |
| Tarih | [YYYY-AA-GG] |
| Durum | Taslak |

### Değişiklik Geçmişi

| Sürüm | Tarih | Yazan | Açıklama |
|---|---|---|---|
| 0.1 | [TARİH] | [AD] | İlk taslak |

## 2. Amaç ve Kapsam

[Geliştirmenin iş amacı 2-4 cümle. Neyi kapsar, neyi KAPSAMAZ.]

## 3. Mevcut Durum (As-Is)

<!-- Bugünkü süreç/çözüm, kaynak dokümanlardan. Yeni bir ihtiyaçsa ve anlatılacak bir
     bugün yoksa yazılmaz (kapsam dışı satırı). -->

## 4. Hedef Süreç (To-Be)

[Numaralı adımlarla hedef akış. Her adım kaynak dokümana/kullanıcı cevabına dayanır.]

## 5. Fonksiyonel Gereksinimler

| No | Gereksinim | Kaynak |
|---|---|---|
| FR-001 | [Gereksinim cümlesi] | [doküman/görüşme referansı] |

## 6. İş Kuralları ve Doğrulamalar

<!-- TS bu kuralları numarasıyla anar, metnini kopyalamaz: her kural tek, net cümle. -->

| No | Kural | Hata Davranışı |
|---|---|---|
| BR-001 | [Kural] | [mesaj/engelleme/uyarı] |

## 7. Girdi / Çıktı ve Ekran Tasarımı

<!-- WRICEF tipine göre: seçim ekranı, ALV kolonları, form/arayüz yapısı. Alan listesi
     tablodur. Ekran maketi varsa (screen-mockup) her ekranın görüntüsü burada:
     `![Ekran 1 — Seçim ekranı](<yol>.png)` ve altında amacını anlatan bir cümle. -->

| Alan | Veri Öğesi | Zorunlu | Varsayılan |
|---|---|---|---|
| [alan adı] | [veri öğesi / tablo-alan] | [evet/hayır] | [değer] |

## 8. Yetkilendirme

<!-- Yalnız bu geliştirmeye özgü yetki kontrolü / rol. Girdi sessizse: tek satır
     [Açık Konu]. Özgü bir kontrol yoksa yazılmaz (kapsam dışı satırı). -->

## 9. Hata Yönetimi ve Loglama

<!-- Yalnız bu geliştirmeye özgü: 6'daki kuralların dışında kalan hata senaryoları, log /
     izleme / audit-trail ihtiyacı. Yoksa yazılmaz. -->

## 10. Test Senaryoları

| No | Senaryo | FR / BR | Beklenen Sonuç |
|---|---|---|---|
| TC-001 | [Adımlar] | [FR-001] | [Sonuç] |

## 11. Açık Konular ve Varsayımlar

[FS genelindeki tüm [Açık Konu], [Varsayım], [Bağımlılık], [Netleştirilmesi
Gereken Nokta] etiketlerinin toplu listesi — inceleyen tek bakışta görsün.]

Kapsam dışı bölümler: [3. Mevcut Durum (As-Is) · 8. Yetkilendirme — yalnız yazılmayanlar; hiçbiri yoksa satır yok]

## 12. Onay

| Rol | Ad | Tarih | İmza/Onay |
|---|---|---|---|
| İş Birimi | | | |
| Modül Danışmanı | | | |
| Proje Yöneticisi | | | |
