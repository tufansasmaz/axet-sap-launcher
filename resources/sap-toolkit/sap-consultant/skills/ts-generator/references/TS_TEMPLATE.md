# [WRICEF-ID] — [BAŞLIK]

<!-- The kit's TS template (Kit-4, 2026-11-19). Headings are written in the document's language
     (DOCUMENT_LANGUAGE.md); this file holds the Turkish column. Guidance sits in comments like
     this one, which no renderer prints.

     THE RULES (SPEC_LENGTH.md, the one place for them):
     - Page budget by scope, measured after rendering: simple 5, medium 10, complex 18.
     - A section with nothing project-specific to say is NOT written. Its number stays free
       (references keep their meaning) and it goes on the ONE closing line at the end.
     - Always written: Doküman Kontrolü, 1.1, 1.3, 2.1, 2.5, 2.12, 4.
     - The FS is referenced, never copied: (FR-002), (BR-003).
     - Tables, not prose. No paragraph that would be true of any development.
     - A customer template (brief: doc_template:) replaces these headings, not these rules. -->

## Doküman Kontrolü

| Alan | Değer |
|---|---|
| TS No | [reçetedeki numaralandırma] |
| FS No | [kaynak FS ve sürümü] |
| Geliştirme No | [yoksa satır silinir] |
| Jira No | [yoksa satır silinir] |
| Başlık | [iş başlığı] |
| Müşteri | [reçeteden] |
| Proje | [reçetedeki Proje adı] |
| Modül | [MM / SD / FI / ...] |
| WRICEF Tipi | [Report / Interface / Conversion / Enhancement / Form / Workflow] |
| Kapsam Düzeyi | [basit / orta / karmaşık — tip + nesne sayısı, ör. Report, 3 nesne] |
| SAP Ürün + Sürüm | [reçeteden] |
| Hazırlayan | [AD] |
| Tarih | [YYYY-AA-GG] |
| Durum | Taslak |

### Revizyon Geçmişi

| Sürüm | Tarih | Yazan | Açıklama |
|---|---|---|---|
| 0.1 | [TARİH] | [AD] | İlk taslak |

## 1. Teknik Bağlam

### 1.1 Genel Bakış

<!-- 2-4 sentences: what is built and why this technical approach (the rejected alternative in
     one clause). The business purpose is the FS's: cite it ("FS Böl. 2"), do not retell it.
     Name the FS requirements this TS covers by number: FR-001…FR-006, BR-001…BR-004. -->

[Yaklaşım ve gerekçe. Karşılanan gereksinimler: FR-[...], BR-[...].]

### 1.2 Teknik Mimari

<!-- medium / complex only: ONE Mermaid flowchart of the components and the systems.
     simple: leave out (out-of-scope line). -->

### 1.3 Clean Core Değerlendirmesi

<!-- The profile's sentence from PROFILES.md (never its name), the evidence table (one row per STANDARD object the design uses), the
     checker's Source/Target line. Wording per decision: SKILL.md STEP 3 and the clean-core
     skill's PROFILES.md — not restated here. Plus the A–D level of the chosen solution. -->

Standart nesne kuralı: [PROFILES.md'deki cümle] · Çözümün seviyesi: [A/B/C/D]

| Standart Nesne | Kullanım | Seviye | Karar |
|---|---|---|---|
| [MARA] | [okuma] | [C, notToBeReleased] | [Serbest] |

### 1.4 Varsayımlar

<!-- Only assumptions THIS design makes, each one line, tagged in the text where it bites.
     None: leave out. -->

### 1.5 Bağımlılıklar

<!-- Other developments, transports, customizing or a team this one waits for. None: leave out. -->

## 2. Çözüm Tasarımı

### 2.1 Nesne Listesi

<!-- Every Z/Y object created or changed — this row count is the scope's object count.
     Names from NAMING_STANDARD.md with the <ZPKG> placeholder. Doğrulama only when STEP 5a ran. -->

| Nesne Tipi | Nesne Adı | Açıklama | FR / BR | Doğrulama |
|---|---|---|---|---|
| [Program] | [`<ZPKG>_P_[AD]`] | [ne yapar, ≤ 8 kelime] | [FR-001] | [✓ doğrulandı] |

### 2.1a Sınıf ve Arayüz Metot İmzaları

<!-- Classes and interfaces only: the public methods as ABAP signatures, one code block.
     No class in the design: leave out. -->

### 2.1b CDS ve RAP Detayı

<!-- CDS / RAP only: the view stack (one line per view), key, associations, BDEF behaviour.
     Otherwise leave out. -->

### 2.2 Veri Modeli ve Yapılar

<!-- Own tables and structures: one field table per object. Only standard types used: leave out. -->

### 2.3 Girdi

<!-- What the program reads besides the screen (files, IDocs, a queue, a table it polls).
     A report whose only input is its selection screen: leave out — §2.6 has the screen. -->

### 2.4 Çıktı

<!-- What it writes or sends besides the screen (a file, an IDoc, a document, a mail).
     A report whose only output is its ALV: leave out — §2.6 has the list. -->

### 2.5 İşlem Mantığı

<!-- Numbered pseudocode per method/form, code-translatable. Each step that implements an FS
     rule cites it — "4. Malzemeyi atla (BR-002)" — and does NOT repeat the rule's text.
     Logic detail is where length is earned; everything else is short. -->

1. [Adım] ([FR-001])
2. [Adım] ([BR-001])

### 2.5a Enhancement ve BAdI Detayı

<!-- Enhancements only: spot / BAdI / exit, filter, implementation class, what it changes. -->

### 2.6 Kullanıcı Arayüzü Tasarımı

<!-- Every screen as a picture EMBEDDED here (SKILL.md "§2.6") — never "see the FS's screens":
     not every reader has the FS. Then only what the FS does not say:
     parameter → data element, obligatory, F4, check; ALV field catalogue; Dynpro modules.
     No screen at all: leave out. -->

### 2.7 Doğrulamalar

<!-- The messages: one row each, full text with placeholders. The rule behind a message is
     cited by number, not restated. -->

| Sınıf | No | Tip | Metin | FR / BR |
|---|---|---|---|---|
| [`<ZPKG>_MSG`] | [001] | [E] | [Tam mesaj metni &1] | [BR-001] |

### 2.8 Hata Yönetimi

<!-- Only what is specific: exception classes, what is rolled back, what the user or the
     job log sees. "Errors are logged" is not specific. Nothing beyond §2.7: leave out. -->

### 2.9 Veri Eşleme

<!-- Interface / conversion / form: source → target field table. Otherwise leave out. -->

| Kaynak | Hedef | Kural |
|---|---|---|
| [kaynak alan] | [hedef alan] | [1:1 / dönüşüm / (BR-003)] |

### 2.10 Yetkilendirme

<!-- Only an authorization object, field or role this development adds or checks, and where.
     The standard role concept is not news: no project-specific check → leave out. -->

| Yetki Nesnesi | Alan | Değer | Kontrol Noktası |
|---|---|---|---|
| [M_MATE_WRK] | [WERKS] | [seçim ekranındaki üretim yeri] | [AT SELECTION-SCREEN] |

### 2.11 Fonksiyonel Olmayan Gereksinimler

<!-- Only numbers this development must meet: volume, run time, schedule, retention.
     None given or derivable: leave out. -->

| Konu | Hedef |
|---|---|
| [hacim / süre / zamanlama] | [sayı] |

### 2.12 Test Senaryoları

<!-- One row per scenario; every FR/BR the TS covers is in at least one row. Steps short —
     the test document (process-test, abap-unit-test) expands them. -->

| No | Senaryo | FR / BR | Beklenen Sonuç |
|---|---|---|---|
| [TC-001] | [adımlar, tek cümle] | [FR-001] | [sonuç] |

### 2.13 Transport ve Dağıtım Planı

<!-- Only steps beyond "one transport, DEV → QA → PRD": manual steps, customizing, order,
     a job to schedule. Nothing beyond the standard: leave out. -->

| Adım | Açıklama | Sorumlu |
|---|---|---|
| [1] | [manuel adım] | [rol] |

### 2.14 Ek

<!-- Material the developer needs and the sections above cannot hold. Usually left out. -->

## 3. Diyagramlar

<!-- simple: leave out. medium: at most 2 Mermaid diagrams, complex: at most 4 — only a
     diagram that shows what no table above shows (a sequence across systems, a state model).
     A diagram that redraws §2.5 or §2.1 is length without information. -->

## 4. Karar bekleyen noktalar

<!-- Every assumption, open item, Clean Core exception and "teyit gerekli" naming note, one
     row each. None: "Karar bekleyen nokta yok." — this section is always written. -->

| No | Konu | Kim karar verir | Yer |
|---|---|---|---|
| [1] | [tek cümlede ne belirsiz] | [rol] | [§2.5] |

<!-- The closing line, only when something was left out — the LAST line of the document: -->

Kapsam dışı bölümler: [1.2 Teknik Mimari · 2.2 Veri Modeli ve Yapılar · 3. Diyagramlar]
