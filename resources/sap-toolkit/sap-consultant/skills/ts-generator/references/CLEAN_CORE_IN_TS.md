# Clean Core in a TS: the checker call and the §1.3 table

Read before the STEP 3 checker call and before writing §1.3. SKILL.md keeps the rules;
this is the full text, moved on 2026-11-20, unchanged. The profile rules themselves are
in the clean-core skill's `references/PROFILES.md`, never here.

## STEP 3: release-status verification and the §1.3 table (from SKILL.md)

**Mandatory release-status verification (not optional):** every STANDARD SAP object
the TS relies on — tables read, BAPIs/FMs called, BAdIs implemented, released
APIs/CDS consumed — is verified through the `clean-core` skill BEFORE the TS is
written. One call for the whole list, **with the brief's profile and release**, with
`--json` (the script lives in the clean-core skill's own `SCRIPTS_DIR`, e.g.
`clean_core_checker.py MARA BSEG BADI_SD_SALES_BASIC --profile s4-balanced --s4core 108
--sp 3 --json`; add `--system-type on_premise` for an on-premise brief; the clean-core
SKILL.md maps a brief's product and release to these flags). Without a target the
checker answers for Public Cloud and says so — that answer does not belong in a Private
Cloud or on-premise TS. On `ecc` the call is not made: SAP publishes no release list for
ECC, the column reads `Ölçülmez (ECC)` and one sentence under the table says why.

The result goes into the §1.3 table as two evidence columns, read **per object** from
the JSON — never from the run's summary line. **Seviye** is the object's own level and
state (`C, notToBeReleased`). **Karar** is the profile's `decision` for it, in the
wording PROFILES.md gives ("What each decision means"):

| `decision` | Karar |
|---|---|
| `free` | `Serbest` (`Released` for a level A object) |
| `reason` | `Gerekçeyle — <gerekçe>`; the reason names the successor that was not taken |
| `approval` | `İstisna — onay bekliyor` |
| `note` | `Listelendi` (+ `ikame: <successor>` when SAP names one) |
| `forbidden` | `Yasak (ikame: <successor>)` — `(ikame yok)` when none. **The design must not use it:** take the successor or redesign, then re-run |
| `no_new` | `Yeni kullanım yasak` — a TS describes new development, so this is `Yasak` here |
| `blocked` | `Doğrulanamadı — doğrulanana kadar kullanılmaz`; the object is an open item, not a building block |
| `unverified` | `Doğrulanamadı` + the reason: *SAP deposunda kayıt yok*, or *kit indeksi eksik* |

A run with no `decision` in it was made without `--profile`; do not ship its answer.
Every `reason` and `approval` row is also a line in STEP 7's decision list. A TS that
still contains a `forbidden` or `no_new` object after the self-check is defective.

Above the table, the **sentence** PROFILES.md gives for the profile (*Standart nesne kuralı:
Önce SAP'nin yayımladığı API'ler kullanılır; …*), never the profile's name: that is the kit's
own word, and the document builders refuse it. Leave it out of the Target too. Under
it, the checker's **Source** and **Target** (e.g. *SAP Cloudification Repository, kit index 2026-11-18 · private_cloud /
2025_1*). A run whose Source reads `NO INDEX` verified nothing: the
kit install is incomplete, every row is `Doğrulanamadı`, and the TS says the kit has to be
updated before the table can be trusted. Exit code 3 means at least one row is `Doğrulanamadı`; that is an
honest state, not a failure. An UNVERIFIED claim presented as fact is a defect.

**Two taxonomies, one sentence apart — do not conflate:** the L1–L4 tree above
answers *"which extensibility path?"*; the A–D letters answer *"what did SAP say about
this object?"*. The profile sets both, in separate columns of PROFILES.md: `classic_ext`
and `modification` govern the tree, the letter columns govern the objects. Write the
A–D letter of the chosen solution in §1.3 as well (NAMING_STANDARD §0): the corporate
checklist asks for it.
