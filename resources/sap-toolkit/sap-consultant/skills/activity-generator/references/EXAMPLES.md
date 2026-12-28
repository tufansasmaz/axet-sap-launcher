# Reference examples

Approved texts, kept for their shape. Custom objects are named by their kind ("Z'li oran
tablosu"), never by their Z name; the standard SAP tables, fields, BAPIs and classes are
real. Every example passes `scripts/activity_check.py` with the default 175 / 20 (the
skill's test runs it). A project keeps its own approved shapes in
`work/.state/activity-generator/EXAMPLES.json` (`activity_state.py example list`); those win
where the two differ.

## 1. SD delivery output, 2 blocks (an anchor in every sentence)

**Blok 1**
Alıcı partneri VBPA'dan PARVW rolüne göre okundu. ADRC'den açık adres çözümlendi. Satır
miktarı ve brüt ağırlık LIPS döngüsünde kümüle edildi.

**Blok 2**
Malzeme karakteristikleri CLAF_CLASSIFICATION_OF_OBJECTS ile okundu. Ülke metni T005T'den
çözümlendi. Toplam tutar alanı kalem toplamıyla mutabık kılındı.

## 2. Treasury valuation report, 6 blocks (one phase per block)

**Blok 1**
Seçim ekranı zorunlu alan validasyonlarıyla kurgulandı. RFHA için D03 filtreli F4 yardımı
geliştirildi. VTBFHA'dan vadesi gelmemiş işlemler okundu.

**Blok 2**
VTBFHAPO üzerinden alış ve satış bacakları ayrıştırıldı. Nominal tutar ve WAERS bacak
bazında belirlendi. Hesaplama için SORTED iç tablolar kuruldu.

**Blok 3**
Manuel forward oranları Z'li oran tablosundan okundu. Spot kurlar TCURR'dan çekildi. Kur ve
oran verileri işlem bazında READ TABLE ile eşleştirildi.

**Blok 4**
Kalan gün hesabı ACT/365 konvansiyonuyla implement edildi. Dövizli PV tutarları TRY'ye
çevrildi. Alış ve satış bacaklarının farkından net NPV hesaplandı.

**Blok 5**
ACDOCA ve BKPF join'i ile önceki değerleme kayıtları okundu. Kümülatif bakiye hesaplandı.
Güncel NPV ile karşılaştırılarak değerleme deltası belirlendi.

**Blok 6**
Delta tutarına göre muhasebe satırları oluşturuldu. Journal Entry API payload'u hazırlandı.
Bacak bazında gruplanmış ALV raporu CL_SALV_TABLE ile kuruldu.

## 3. Packing and quality screens, 4 blocks (a custom log table by its kind)

**Blok 1**
Paket sayısı artırma mantığı yeniden kurgulandı. PAKET1 ve PAKET2 güncelleme mantığı
yenilendi. HANDLE_DATA metotları olay bazında implement edildi.

**Blok 2**
Satır kopyalama ve silme mantıkları implement edildi. İşlem logu Z'li log tablosuna yazıldı.
Detay fonksiyonunda QMTXT alanı BEGDA ile güncellendi.

**Blok 3**
AQL hata giriş ekranlarına puan alanları eklendi. Operasyon ve yarı mamul alanları
tanımlandı. Muayene partisi verileri QALS ve TQ34 tablolarından okundu.

**Blok 4**
Detay fonksiyonuna ara final koşulu eklendi. Karakteristik değerleri AUSP ve CABN join'i ile
okundu. ASORT alanı çağıran ekrana geri döndürüldü.

## 4. SD delivery and packing, 2 blocks (custom header and item tables)

**Blok 1**
Teslimat listesi LIKP ve LIPS join'i ile okundu. Sevk carisi VBPA'dan okundu. Ambalaj
malzemesi listesi MARA ve MAKT ile BOM hiyerarşisinden türetildi.

**Blok 2**
Paket ağırlığı MARA birim ağırlığıyla hesaplandı. Ambalaj ve adet tutarlılık kuralı
eklendi. Kaydet adımı Z'li başlık ve kalem tablolarına yazdı.

## 5. Purchase order approval, 2 blocks (new custom tables and their maintenance)

**Blok 1**
Z'li 3 tablo ve SM30 bakım ekranları yaratıldı. Onay seviyesi EKKO ve EKPO tutarına göre
belirlendi. M_BEST_EKO yetkisi AUTHORITY-CHECK ile doğrulandı.

**Blok 2**
Siparişler BAPI_PO_CHANGE ile güncellendi. Hata yolunda BAPI_TRANSACTION_ROLLBACK
işletildi. Onay geçmişi Z'li log tablosuna zaman damgasıyla yazıldı.
