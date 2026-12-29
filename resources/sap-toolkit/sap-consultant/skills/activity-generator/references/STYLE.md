# How a block is written

These rules came out of many correction rounds on real worklog text. `scripts/activity_check.py`
enforces the countable ones; the rest are yours.

The reader is the person who approves the hours. A good block lets them open the code and
find every sentence in it. A block that sounds big but names nothing gives them nothing to
check, and is the one that gets questioned.

## Shape

- `**Blok 1**`, `**Blok 2**` ... each followed by **one paragraph**. Never a list.
- Short sentences: **one action each, about 4-7 words**. A comma that would start a second
  action means two sentences instead.
- Punctuation: `.` and `,` only. No arrows (`→`, `->`), semicolons, dashes as connectors.
  A chain is spelled out: "VBPA okundu. Bulunan müşteri için KNA1 okundu." — not "VBPA → KNA1".
- Turkish, passive past tense: `yapıldı`, `edildi`, `kuruldu`, `eklendi`, `tanımlandı`,
  `güncellendi`, `düzenlendi`, `implement edildi`, `haritalandı`. The sentence says what was
  done to the system, not what someone thought or decided.
- No storytelling connectors ("önce", "sonra", "bunun ardından", "daha sonra"), no first
  person.

## Say what was done, at the level of detail the code has

A block shows the work by naming its real mechanics, never by describing it with adjectives.

- **No empty adjectives**: "kapsamlı", "detaylı", "uçtan uca", "tüm senaryolar göz önünde
  bulundurularak", "performans ve tutarlılık gözetilerek", or any word that fits every task.
  They say nothing a reviewer can check.
- **Name the mechanics instead**: which condition or branch was added (`parvw = 'MG'` vs
  `'OD'`, an initial check, a unit-of-measure fallback), how many fields, partner roles or
  joins were involved, what a loop accumulates field by field, which `sy-subrc` or exception
  path was handled, which chain was walked (table A by key to table B, then table C).
- **One real step per sentence.** Where one sentence covers two distinct steps the code
  shows, write two sentences, each naming its own step. Where the code does a step in
  sub-steps (a read, a filter, a merge into the output), each sub-step is its own sentence.
- **Nothing beyond the code.** Every table, FM, field or step comes from what Step 1 read.
  When the source has no more detail for a block, the block is shorter.

## Each step in its technical term

A block reads like the worklog of a developer who knows the system: every step is said in
the term an ABAP reviewer uses for it, and with the strongest verb the code supports.

- **How data was read**: `INNER JOIN`, a join chain over three tables, `FOR ALL ENTRIES`,
  `SELECT SINGLE` by key, a CDS view and its association, a buffered read.
- **How it was held and shaped**: `SORTED` / `HASHED` internal tables, `READ TABLE` by key,
  `COLLECT` or `LOOP AT ... GROUP BY` totals, `VALUE` / `CORRESPONDING` / `REDUCE` / `FILTER`
  expressions, a field catalog.
- **How it was guarded**: `AUTHORITY-CHECK` and the authorization object, an `ENQUEUE` /
  `DEQUEUE` lock, `TRY ... CATCH` and the exception class, the `sy-subrc` branches, a
  message class, `COMMIT WORK` or `BAPI_TRANSACTION_COMMIT` and the rollback path.
- **How it was built**: a class and its methods, an interface implemented, a BAdI or user
  exit implementation, an ALV with `CL_SALV_TABLE` or `CL_GUI_ALV_GRID` and its event
  handlers, a selection screen with its validations and F4 helps, an RFC interface and its
  parameters.
- **The verb fits the step**: `okundu` for a read, `eklendi` for one field, `kurgulandı` or
  `tasarlandı` for a flow of several steps, `entegre edildi` for a call into another module
  or BAPI, `implement edildi` for a method, exit or BAdI, `parametrik hale getirildi` for a
  value moved into a table.
- **The size the code has**: "3 partner rolü", "5 alanlı yapı", "4 tablolu join", "2
  ayrı hata yolu". A number the code shows is an anchor a reviewer can count.

Use only the terms the code really has: a `FOR ALL ENTRIES` that is not in the source is not
written.

## Custom objects by kind, never by name

Z/Y objects (tables, structures, views, CDS, data elements, function modules, classes,
programs) are never named: a long customer name tells the reader nothing and only takes
the space. Say what kind it is, how many, and what it is for:

- "Z'li 3 tablo ve SM30 bakım ekranları yaratıldı."
- "Manuel oranlar Z'li oran tablosundan okundu."
- "Kaydet adımı Z'li başlık ve kalem tablolarına yazdı."
- "Z'li RFC modülü 3 parametre ile kuruldu."

Fields keep their names (`PAKET1`, `QMTXT`). A field whose name starts with Z or Y
(`ZZBRAND`) is a Z name too: say "müşteri alanı". `scripts/activity_check.py` refuses a Z/Y
name.

## What a block names

**Does name** (whatever the code actually contains), the standard SAP objects:
- **Tables**: `VBAK`, `VBAP`, `LIKP`, `LIPS`, `VBPA`, `KNA1`, `ADRC`, `MARA`, `EKKO`,
  `ACDOCA`.
- **Function modules, BAPIs, RFCs** that carry meaning: `CLAF_CLASSIFICATION_OF_OBJECTS`,
  any `BAPI_*`.
- **CDS views, classes, BAdIs, authorization objects**: `I_SALESDOCUMENT`, `CL_SALV_TABLE`,
  `BADI_SD_SALES`, `M_BEST_EKO`.
- **Logic**: conditions, field edit toggles, totals and `SUM`, loop accumulation, row
  copy/delete, authority checks, exit/BAdI logic, the number of parameters on an RFC
  interface ("3 parametre ile import alındı"), grouping and totalling, mail and attachment
  assembly.
- Method names that stand for real logic (`GET_ITEMS`, `HANDLE_DATA`), sparingly.

**Does not name**:
- **Any Z/Y object name**, including the program's own, even when it was created or changed
  (above: say the kind).
- **Standard form plumbing**: `FP_JOB_OPEN`, `FP_JOB_CLOSE`, `FP_FUNCTION_MODULE_NAME`,
  `SSF_*`, `CONVERT_OTF`, `OPEN_FORM` / `WRITE_FORM` / `CLOSE_FORM`. Every form uses them
  the same way. At most one sentence per block about the outcome ("form bulunamama durumu
  ayrı kontrol edildi"), and the rest of the block still carries real anchors.
- **More than two structure / data element names in the whole text**: prefer "header ve
  kalem taşıma yapısı", "adres alanları".
- **Test or throwaway work**: "mock veri ile test edildi", "önizleme yapıldı, sonra
  kaldırıldı". Mention the lasting logic a preview proved, not the preview.
- **Instant actions**: activating, saving, generating, releasing, syntax check. **Never
  "aktive edildi" / "aktifleştirildi"**, not even as a trailing clause: it is not work
  content. "Adres alanları düzeltildi." and stop.
- **A "kontrol edildi" / "gözden geçirildi" that does not say what.** "Toplam tutar alanı
  LIPS miktarına göre tekrar kontrol edildi." is a sentence; "Toplam alanları tekrar kontrol
  edildi." is not. No anchor available: drop the sentence.

## Anchor density

At least **half of the sentences** that stay in a block carry an anchor: a real table,
field, structure, FM/BAPI, CDS, class, method, a named condition or value, a number the code
shows, or a custom object by its kind ("Z'li oran tablosu", "SM30 bakım ekranı"). A sentence like "hata
anında kapatma adımı ayrıca çalıştırıldı" carries none. Where the code really offers only
generic steps for a stretch (form calls), keep that to one or two sentences and let the rest
of the block carry the surrounding logic.

## Length

`available = limit - prefix length`; with the defaults 175 - 20 = 155. The time-entry field
itself cuts at 200 (measured on a real entry cut off mid-word); the kit counts against 175
so a block never comes near that edge. A project with another field sets its own.

- Use the space for real detail: aim for **130-155**. Under 130, look in the source for one
  more real step (another table read, another condition, another field handled). When the
  code has no more, accept the shorter block; never pad.
- Over the limit: remove **whole sentences**, never cut inside one, never reorder what
  stays. Drop the sentences **without an anchor first**, wherever they sit; then the least
  specific anchored one. Never reword a sentence shorter by dropping its table or FM name.
- If even the shortest true sentence does not fit (a very long prefix), say so instead of
  cutting.
- Each block is shown with `(paragraph NNN + prefix MM = TTT/LLL)`.
