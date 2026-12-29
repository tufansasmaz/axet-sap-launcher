---
name: hr-diagnose
description: >
  Find what is inconsistent in SAP HCM data and setup, explain an HR error, and say why a user
  cannot see an employee: time constraint 1 gaps and overlaps, active employees without a core
  infotype, IT0001 positions missing or in another org unit, payroll areas without a control
  record or basic pay; an error message, text or payroll log matched to a catalog of met errors,
  its cause read from the system, with customizing, data, development or question proposals; a
  user's P_ORGIN against an employee. Reads only. Use for "tutarsızlık", "neden göremiyor",
  "yetki", "P_ORGIN", "pozisyon", "kontrol kaydı", "eksik infotype", "veri kontrolü", "HR teşhis",
  "migration sonrası kontrol", "hata analizi", "bu hata ne", "çözüm öner", "bordro hatası",
  "işe alım hatası", "No entry in table".
allowed-tools: Bash(python:*), Bash(py:*), Read, Write, Grep, Glob
author: "NTT DATA SAP kit"
---

# hr-diagnose: HR data and setup checked, authorization explained

> **NTT Studio uyarlaması — MCP ve `adt_call.py` yok, HTTP var.** `adt_*` araçları yerel ADT
> kapısından çağrılır: `POST $ABAP_HTTP_URL/tool/<araç>` (ortamda yoksa `http://127.0.0.1:8787`),
> başlık `Authorization: Bearer $ABAP_HTTP_TOKEN` (jetonu ekrana basma, dosyaya yazma). Aşağıda
> `py <SCRIPTS_DIR>/adt_call.py <araç> '<json>'` geçen her yer aynı JSON gövdeyle bu istek demek;
> sunucuyu kendin başlatma. Kapının ardındaki yüzey role ve sisteme göre değişir: teknik danışman
> + DEV'de yazma araç seti (her yazma NTT Studio'da onay penceresi açar), diğer her durumda salt
> okunur araç seti; `GET /health` listeyi verir. `<SCRIPTS_DIR>` bu skill'in kendi `scripts/` klasörü.
>
> - `hr_rfc.py`'nin `sql` yolu NTT Studio'da `adt_sql`'i doğrudan bu HTTP kapısından okur.
> - QA/PRD'de kişisel veri tabloları (PA*, HRP*, PCL*...) `GR_PII` ile reddedilir; betik onay
>   geçmez. Kullanıcı açıkça "onay" derse `adt_sql`'i `acknowledge_risk=true` ve onun cevabıyla
>   (`approval_text`) kendin çağır — onayı asla kendin verme.
> - Bu skill okur; uyarlamayı ya da test verisini YAZAN `hr-config` / `hr-test-data` bu dağıtımda yok.

> **Status: run on NS4 (S/4HANA HCM 102, 27.11.2026)** over all 83 employees: twelve checks (three on time management since 30.11.2026), 8 real
> findings in three checks after calibration (it started at 253, see `references/CHECKS.md`), each
> one verified by an independent query; `auth` for a user with SAP_ALL and for a user with ten
> role-generated P_ORGIN authorizations. **Not measured:** a customer system's volume, structural
> authorization (it is reported, not walked), a context-dependent P_ORGINCON.

## Rules

- **Reads only.** Free SQL through the project's ADT surface (`adt_call.py adt_sql`). A workspace
  that pins SQL shut (QA, production) answers with that refusal, exit 2; a QA read exception in
  the project's brief is the only way it reads there.
- **A finding is a fact with its numbers, not a fix.** Report the employee, the record and what
  differs. A correction is the consultant's: master data with `hr-test-data` (infotype
  operations, never a table row), customizing with `hr-config`, OM in PP01 or by the developer.
- **Information is not an error.** C3 (default position) and C8 (a control record far behind)
  describe a state; they are printed as `[INFO]` and do not count.
- **Personal data on DEV is the role's work**: show names and numbers as they are.

## Commands

```bash
py <SCRIPTS_DIR>/hr_diagnose.py checks --cwd . [--date 20260115] [--pernr 79 --pernr 85] [--only C2,C6]
py <SCRIPTS_DIR>/hr_diagnose.py auth   --cwd . --user <USER> --pernr 79 [--infty 0008] [--date ...]
```

`--cwd` is the project's system folder. Exit 0 nothing found, 1 findings, 2 could not read.

`auth` reads what the system itself checks: the user's profiles from the user master (`UST04`,
composites opened through `UST10C`), their P_ORGIN authorizations and values (`UST10S`, `UST12`),
SAP_ALL included. Roles only explain where a profile comes from. On NS4 a reading from roles
alone said "no access" for a user with SAP_ALL as a direct profile.

The checks, what each one reads and what it found on NS4: `references/CHECKS.md`.

## An error: cause and proposals (`hr_errors.py`)

```bash
py <SCRIPTS_DIR>/hr_errors.py explain --cwd . --message "RP 136" [--vars TR]
py <SCRIPTS_DIR>/hr_errors.py explain --cwd . --text "<the error as the screen or log shows it>"
py <SCRIPTS_DIR>/hr_errors.py explain --cwd . --log tmp/backups/PAYSIM_<pernr>_<ts>.txt
py <SCRIPTS_DIR>/hr_errors.py list
```

The catalog (`references/ERRORS.json`) holds errors that were met, each with the reads that tell
its causes apart. **The code picks the cause** from those reads; tell the consultant the cause and
the numbered proposals as printed, with their kind:

- **uyarlama**: customizing. If the consultant chooses it, `hr-config` writes it: its printed
  command first without `--yes` (check mode, on their request), then with `--yes` after their yes.
  Fill the `<...>` values with them; never guess a period, a schema or a request.
- **veri**: master data, through `hr-test-data` the same way.
- **gelistirme**: code. Do not write it; offer an FS with `fs-generator` (its HR sections) for the
  developer.
- **soru**: only the project knows; ask it.

An error the catalog does not know (exit 1) is shown with SAP's own message and long text and is
appended to `work/hr/unknown_errors.jsonl`. Then say so: there is no kit proposal; reason from
SAP's text and the system with the consultant, and mark your own reasoning as such. That file is
what new catalog entries are made from.

