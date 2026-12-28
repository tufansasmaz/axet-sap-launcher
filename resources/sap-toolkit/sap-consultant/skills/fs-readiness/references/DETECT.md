# Parça tespiti

Aşağıda bir SAP geliştirme FS'i (fonksiyonel spesifikasyon) var. **Bu geliştirme gerçekte hangi
parçalardan oluşuyor?** FS'in üzerindeki "Geliştirme Tipi" etiketine (Enhancement, Report...)
güvenme: projelerde çok farklı işler aynı etiketle (çoğu zaman "Enhancement") işaretleniyor. İçeriğe bak.

Bir FS çoğu zaman birden fazla parçadır. Örnek: "vadesi yaklaşan işlemler için hatırlatma maili"
= arka plan işi + mail/bildirim (+ belki log tablosu).

## Rehber katalog (kafes değil)

Uyan bir tür varsa onu kullan. Uymuyorsa `YENI:<KISA_AD>` yaz ve nedenini `note`'ta söyle; zorla en
yakın türe sokma.

| kod | anlamı |
|---|---|
| REPORT | ekranda listeleme/rapor (ALV vb.), veri değiştirmez |
| STD_REPORT_ENH | standart bir SAP raporuna alan/kolon ekleme |
| MASS_UPDATE | veriyi toplu değiştiren/yaratan program (virman, güncelleme, toplu kayıt) |
| AUTO_POSTING | SAP'ta otomatik muhasebe / iş belgesi yaratma |
| VALIDATION | standart işlemde kontrol/engelleme/uyarı (doğrulama, ikame dahil) |
| SCREEN_ENH | standart ekrana alan/buton/sekme ekleme |
| LOGIC_ENH | standart sürecin içinde (BAdI/exit) mantık değiştirme, ekran değil |
| FIORI_APP | yeni Fiori/UI5 uygulaması |
| CUSTOM_SCREEN | yeni klasik (GUI) diyalog/bakım ekranı, rapor değil |
| OUTBOUND_INT | SAP'tan dış sisteme veri gönderme |
| INBOUND_INT | dış sistemden SAP'a veri alma, SAP'ta yaratma/güncelleme |
| SYNC_SERVICE | anlık servis: SAP bir servisi sorar ya da SAP bir sorguya cevap verir |
| FILE_UPLOAD | dosyadan (Excel vb.) veri yükleme |
| FORM | basılı/PDF çıktı, form, etiket |
| NOTIFICATION | mail/bildirim gönderme |
| WORKFLOW | onay akışı / iş akışı |
| DOC_ATTACH | doküman (DMS vb.) yaratma / bir nesneye bağlama |
| AUTH_CHECK | özel yetki kontrolü geliştirmesi |
| CUSTOM_TABLE | yeni Z tablo + bakım (parametre tablosu dahil) |
| LOG_TABLE | log/izleme tablosu ve onun raporu |
| BATCH_JOB | zamanlanmış arka plan işi (tetikleyici olarak) |

## Kurallar

- `quote` FS metninden **kelimesi kelimesine** kopyalanır (5-25 kelime); bir betik kontrol eder,
  uydurulan alıntı geçersiz sayılır. Tablo hücresinden alıntı yapılabilir, `|` işaretlerini katma.
- Tam bir parça `primary: true` (geliştirmenin ana gövdesi).
- Yan parçayı da yaz (log tablosu, parametre tablosu, mail) ama FS'te gerçekten istenmişse; tahmin etme.
- Değerlendirme, puan, eksik listesi YAPMA. Yalnız "bu ne" sorusu.
- Hiçbir dosya yazma, hiçbir araç çağırma: cevabın yalnız aşağıdaki JSON nesnesi.

```json
{"summary": "<geliştirme ne yapıyor, tek cümle>",
 "components": [{"type": "NOTIFICATION", "what": "<bu parça ne yapıyor>", "quote": "<birebir alıntı>",
                 "primary": true}],
 "note": "<varsa: YENI tür gerekçesi, kararsız kaldığın nokta>"}
```

## FS

{{FS_TEXT}}
