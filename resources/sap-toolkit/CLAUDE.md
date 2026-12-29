# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A **distribution of skills**, not an application. It adapts the NTT marketplace plugins
(`sap-consultant`, `abapgit-bridge`, `office-tools`, `axet-flows`, `ntt-s4-migrator`,
`ntt-atc-batch-remediator`, `celonis`, `sap-datasphere`, `sap-ecosystem`,
`sapgui-scriptter`) into self-contained skill folders that install into a
project's `.axet-code/skills/` directory for **aXet.code** (NTT DATA's Crush-based CLI,
which has no plugin/marketplace system and cannot use MCP). There is no build step, no
lint config, and no test suite — each skill is a `SKILL.md` plus standalone Python scripts.

The full user/agent-facing documentation lives in `README.md`; read it for install flows,
SAP API policy, and per-skill descriptions. This file covers what isn't obvious from a
single file.

## Non-negotiable: writing to SAP is confined to DEV, and to one role

Until 2026-09-23 this toolkit could not write to SAP at all. That changed by user
decision (*"artık sap sistemlerindeki readonly modu kaldırabiliriz dev sistemde
geliştirme, deploy gibi işlemleri yapabiliriz"*) — but the gate did not disappear, it
**moved**, and there are now four of them. They are deliberately redundant; do not
collapse them into one.

| # | Gate | Where | What it sees |
|---|---|---|---|
| 1 | which skills are installed | `planSkills()` in the launcher's `skillProfiles.ts` | role + tier |
| 2 | which server is started on 8787 | `adtServerScriptFor()` in `launcher.ts`, fed from `SkillInstallResult.adtWriteSurface` | role + tier |
| 3 | the engine's own `require_writable()` | `sap-adt/scripts/guardrails.py`, `_WRITABLE_TIERS = {"DEV"}`; in both 8787 wrappers `get_active_tier` is wrapped by `ntt_tier.py` (tier from the launcher's env `NTT_STUDIO_SAP_TIER`, `.conn_adt` may only tighten it) | tier only |
| 4 | NTT Studio write approval | `sap-adt/scripts/adt_gated_server.py` (32 write tools; `adt_edit_source`/`adt_edit_method` not registered at all) and `abapgit-deploy/scripts/tier_gate.py` (`require_write_approval`) ask the launcher's approval endpoint (`app-electron/main/sapWrite/`) | every single write: work mode, transport, review record |

Gate 3 **cannot see the role**, which is why gate 2 has to exist: skills are documentation
the agent reads, but the HTTP port is the surface it actually calls. If those two were
computed separately they could disagree, and a module consultant on a DEV system would
read `sap-adt-readonly` in its skill list while `adt_push` was being served on 8787.

Two rules protect the role gate specifically:

- **`planSkills` swaps the engine name DOWNWARDS ONLY.** A role whose list says
  `sap-adt-readonly` keeps it on a DEV system. Role promotion comes from the role's own
  list, never from the tier — a two-way map would make "DEV" mean "promote everyone".
- **A module consultant never receives a write-capable skill**, and that is enforced by
  the profile lists, not by a runtime check: `sap-adt`, `screen-gen`, `adobe-gen`, `sap-tcode-tmg-gen`, `sap-badi-impl-gen`,
  `sap-object-transfer` and every `abapgit-*` writer appear only under
  `technical-consultant` (user, 2026-09-23: *"modül danışmanları asla geliştirme
  yapamasınlar"*).

When touching `sap-consultant/skills/sap-adt-readonly/scripts/adt_readonly_server.py`,
preserve its two internal locks:

- **Belt** — `ADT_READONLY=true` is set *before* the engine is imported, so every write
  path refuses at source (`GR_READONLY`).
- **Suspenders** — the 34 write-capable tools are removed from the registry before the
  transport starts, so they are neither listed nor callable (`404 unknown_tool`).
  Unsetting `ADT_READONLY` afterwards does not bring them back.

Its **drift pin** is load-bearing: every tool the engine registers must be classified
ALLOW / GATED / DENY, and an unclassified one makes the server refuse to start, naming it.
A new upstream write tool therefore cannot silently inherit "exposed".

The engine under `sap-adt/scripts/` is **vendored verbatim** from upstream. Do not edit it
to add features here — the read-only and the gated server both wrap it unchanged and import it
from its sibling folder rather than keeping a second copy.

## How SAP is reached (the MCP workaround)

aXet.code can't speak MCP stdio, so SAP ADT runs behind a localhost HTTP server holding
**one persistent SAP session**. Two entrypoints, one engine, exactly one running:

```bash
# Read-only surface — 27 tools (30 as NTT Studio starts it: + adt_sql, adt_dumps, adt_dump_detail; adt_spool_read and adt_unit_test stay closed). NOTE: --http is mandatory; without it this speaks MCP stdio.
ADT_CWD=$(pwd) py sap-consultant/skills/sap-adt-readonly/scripts/adt_readonly_server.py --http --port 8787

# Write surface — 68 tools: the engine's 65 minus adt_edit_source/adt_edit_method, behind the approval layer, + adt_dump_detail, + 4 axet_* tools (axet_rfc_uret: RFC generators).
# Technical consultant + DEV only. The LAUNCHER starts it with ADT_APPROVAL_URL/ADT_APPROVAL_TOKEN;
# started by hand it has neither, and refuses every write with approval_unavailable.
ADT_CWD=$(pwd) py sap-consultant/skills/sap-adt/scripts/adt_gated_server.py --http --port 8787

# Health / auth — /health names the surface and lists the tools. Ask it; never guess.
python -c "import requests; print(requests.get('http://127.0.0.1:8787/health').json())"
python -c "import requests; print(requests.post('http://127.0.0.1:8787/tool/adt_logon', json={}).json())"
```

Endpoints: `GET /health`, `GET /tools`, `POST /tool/<name>` (JSON kwargs body). Optional
bearer auth via `ABAP_HTTP_TOKEN`. **Never call the Python scripts directly** for SAP work
— a fresh process per call spawns a new SAP session and bypasses every gate above.

Three read tools are additionally gated on the read-only surface, each behind its own
variable, because "read-only" reads as "harmless" and these are not: `adt_sql`
(`ADT_RO_ALLOW_SQL`), `adt_unit_test` (`ADT_RO_ALLOW_UNIT_TEST`), `adt_dumps`
(`ADT_RO_ALLOW_DUMPS`). **NTT Studio opens `adt_sql` and `adt_dumps` on every tier and
keeps `adt_unit_test` closed** (user decision 2026-10-15: a module consultant could not
read a single table or dump to find a fault). The launcher sets the two variables on
the 8787 child only (`adtReadonlyServerManager.ts`), deletes an inherited
`ADT_RO_ALLOW_UNIT_TEST`, and does not adopt an older read-only server that lacks
`adt_sql` — 21 tools, 22 since `adt_dump_detail` (2026-10-16: `ADT_RO_ALLOW_DUMP_DETAIL`,
also opened on every tier; `adt_dumps` lists dumps but its `uri` does not open, so the agent
could see that something dumped and not where). The engine's `GR_PII` guard still answers for sensitive tables on
QA/PRD; the agent is told to get the user's "onay" rather than supply it.

Credentials come from a `.conn_adt` file (see `.conn_adt.example`; gitignored). SAML/BTP
variants exist — run `scripts/login_saml_sso.py` once for SAML.

## Installation model (why the folder layout matters)

Skills are installed **per project**, not user-global, into `<project>/.axet-code/skills/`,
and aXet.code discovers them at **startup** (restart required after install). The installers
`scripts/link-skills.{sh,ps1}` map 17 skill folders (see the `SKILLS` array) into that dir.

> In the launcher the real installer is `installSkillsIntoProject()`; the source of truth
> for *which* skills a project gets is `SKILL_CATALOG` + `PROFILE_SKILLS` in
> `app-electron/main/skillProfiles.ts` (65 skills as of 2026-12-28), not the `SKILLS`
> array in the shell scripts below. Those scripts are for using this toolkit standalone
> and have not tracked the catalog since 2026-09-08 — `toolkit-version.json` is the
> authoritative inventory. The answer also depends on the **role**: a project does not get
> "the skills", it gets its consultant profile's skills.

- **Copy mode is the default** (`--copy` / `-Copy`) because some aXet.code scanners don't
  follow symlinks. Copies are a snapshot → re-run after `git pull`. If adding/removing a
  skill, update the `SKILLS` list in **both** `link-skills.sh` and `link-skills.ps1`.
- The plugin sub-folder structure (`office-tools/skills/` + `office-tools/lib/`) is
  preserved intact because office scripts import the shared masker `lib/redact.py` and the
  house theme `lib/theme.py` via a path relative to their plugin root.

### Shared files that live OUTSIDE the skill folder

Two folders are deliberately not part of any skill, and the scripts reach up past the
skill boundary to find them:

| Source | Installed as | Reached by | Used by |
| --- | --- | --- | --- |
| `office-tools/lib` **+** `sap-consultant/lib` | `<project>/.axet-code/lib` (MERGED) | `sys.path.insert(0, .../scripts/../../../lib)` | `office-docx`, `office-pdf`, `office-pptx`, `office-manual`, `office-excel-read`, `office-excel-transform`, `office-excel-report`, `library-match`, `fast-scan-question-generator`, `project-store` |
| `sap-consultant/scripts` | `<project>/.axet-code/scripts` | `py "${CLAUDE_PLUGIN_ROOT}/scripts/<x>.py"` | `abap-code-checker`, `fs-generator`, `ts-generator`, `sap-cr-scope`, `sap-cr-handover`, `sap-incident` |

The **merge** in the first row is forced by our install layout, not a convenience.
Upstream every plugin has its own `lib/`, and `../../../lib` from
`<plugin>/skills/<name>/scripts` lands inside that plugin. We flatten the plugin layer
away — every skill sits at `.axet-code/skills/<name>` — so the same expression resolves
to ONE `.axet-code/lib` for all of them. Hence `SharedAsset.paths` is a list copied in
order into a single destination, and a filename colliding between two sources would
silently let the last one win (`tests/skillCatalogFiles.test.ts` fails if one ever does).

> `sap-consultant/lib/onedrive.py` was **never packaged until 2026-09-23** and the
> failure was silent in the usual way: the import falls back to `candidate_roots = None`,
> so `fast-scan-question-generator` could not discover a synced SharePoint library at all
> (`checks = []` → `not_found`) and only worked when a consultant set
> `FAST_SCAN_SOURCE_ROOT` by hand. `project-store` carries its own fallback and merely
> lost the registry-based discovery.

The launcher copies both — see `SHARED_ASSETS` in `app-electron/main/skillProfiles.ts` and
`installSharedAssets()` in `sapToolkit.ts`. **Before 2026-09-08 it copied neither**, and
the failure was invisible rather than loud: `redact.py` missing means `--redact-pii`
(TCKN/tax-ID masking) silently turns itself off and the document is produced unmasked.
`tests/skillCatalogFiles.test.ts` now scans every bundled skill for these two access
patterns and fails if a skill needs a shared folder that no `SHARED_ASSETS` entry lists.

`${CLAUDE_PLUGIN_ROOT}` itself does not exist in this distribution — there is no plugin
root and aXet.code never sets the variable. Each affected `SKILL.md` carries an adaptation
note telling the agent to read it as `.axet-code/scripts/`.

## Skill anatomy

Every `skills/<name>/` folder has:
- `SKILL.md` — YAML frontmatter (`name`, `description` with trigger keywords) + prose. The
  `description` drives skill matching, so keep triggers accurate when editing.
- `scripts/` — standalone Python entrypoints (office skills are CLI: `py <script>.py
  --input ... --output ...`; `--redact-pii` on `office-pdf`/`-pptx`/`-docx` masks TCKN/tax
  IDs).
- `references/` — deeper docs loaded on demand.

## Dependencies

`pip install -r requirements.txt`. Notable: the read-only server imports the vendored ADT engine
which imports `mcp` (FastMCP); `office-pdf` needs Playwright Chromium installed on demand
(`py -m playwright install chromium`); `office-pptx`'s `generate_slides.py --render` needs Marp
(`npm install -g @marp-team/marp-cli`). `abapgit-bridge` is stdlib-only.

## fs-generator & ts-generator span two plugin groups

`sap-consultant/skills/fs-generator/` (author an FS from requirements + a template) and
`sap-consultant/skills/ts-generator/` (convert that FS into a TS) are a pair — the FS
produced by the first feeds the second. Both are read-only toward SAP (they produce
documents), and both render PDFs by shelling out to
`office-tools/skills/office-pdf/scripts/md_to_pdf.py`, resolved relative to `__file__` for
the repo clone and the installed sibling-skill layout (override with `OFFICE_PDF_SCRIPT`) —
`fs-generator/scripts/render_pdf.py` (single file) and `ts-generator/scripts/merge_and_pdf.py`
(merges 5 parts). If you relocate any of these, keep the resolvers in sync. PDF text
extraction is Node (`extract_pdf.js` + `pdfjs-dist`, its own `npm install`); everything else
is Python stdlib. Both are intentionally interactive — `fs-generator` is strictly grounded
(no hallucination; the prompt is credited to Dersim Tas) and `ts-generator` must ask
clarification questions and wait before emitting the TS.

> `fs2ts` was this pair's older half and was removed on 2026-09-07: its `description`
> triggered on the same phrases as `ts-generator`'s, so the agent picked between two
> near-identical skills by chance.

## Version stamping

`toolkit-version.json` at this root carries a **content-derived** version plus a per-skill
hash — generated by `build/genToolkitVersion.cjs` in the launcher repo, which runs as part
of `npm run prebuild`. Do not hand-edit it; change a skill and re-run the generator. The
launcher writes the same version into `<project>/.axet-code/skills/.version` on install,
which is the only way to answer "are this project's skills current?".

## What does NOT go into the project copy

`installSkillsIntoProject()` (launcher, `app-electron/main/sapToolkit.ts`) copies all
three ADT skills — `sap-adt`, `sap-adt-readonly`, `sap-adt-router-bridge` — **without
their `scripts/` directories** (`excludeDirs: ["scripts"]` on each). Two reasons, and both
matter:

- The engine is the full ADT server, write paths included. The skills themselves instruct
  the agent to talk to the HTTP server and never run the scripts, so a copy in the agent's
  working tree is exposure with no upside.
- The wrapper imports the engine from `../sap-adt/scripts` and **refuses to start** if it
  is missing, so the three must stay siblings. Excluding `scripts` from every project copy
  is what guarantees the server always starts from this toolkit root, where they are.

If that exclusion is ever lifted for one of the three, the sibling relationship breaks.

**A script that reaches for the engine by path is a bug in this distribution.** Upstream's
`test-scenarios/scripts/scan_doc_types.py` does exactly that; ours talks to the HTTP gate
instead. See the local-patch table below.

## abapGit is still the path to QA and production

Writing is open on DEV now, but only there and only for the technical consultant. **QA and
production are reached by transport, never by `adt_push`** — a direct write desynchronises
the system from the request that is supposed to describe it, and the first symptom is a
defect nobody can reproduce after the next import.

Where a transport is not the vehicle, use the `abapgit-workflow` skill: Claude edits
`src/`, `abapgit-export-zip` packs a ZIP, the developer imports it in SAPGUI, and
`abapgit-import-status-zip` ingests activation errors back into `.abapgit-status/`. It is
developer-in-the-loop by design; there is no SAP-side automation.

None of this replaces the older rule: **every SAP write needs a named human's approval and
a transport they confirmed.** Gate 4 is the window where that human says yes; it asks, it
does not decide for them — the agent still confirms transport and package in the chat.

## Upstream'den AYRILAN dosyalar (yenilerken üstüne yazma)

Paket, `global-innovation-lab/ntt-claude-marketplace` deposunun bir uyarlamasi.
Depo salt okunur kullaniliyor: oraya hicbir sey yazilmiyor. Buradan yukari akisi
tazelerken asagidaki dosyalarin uzerine YAZMA -- hepsi bilincli bir uyarlama
tasiyor ve `git diff` ile kurtarilamayacak sekilde kaybolur:

Her uyarlanan dosya bir isaret tasiyor: govdesinde **`NTT Studio`** gecen her dosya bu
tablodadir. Bir senkrondan sonra `grep -rl "NTT Studio" resources/sap-toolkit` say -- eksik
cikan sayi, ustune yazilmis bir uyarlamadir. 2026-09-23'te tam da bu oldu: toptan bir
`cpSync` 11 dosyanin uyarlama blogunu sildi ve `git diff` disinda hicbir yerde gorunmedi.

| Dosya | Ne degistirildi | Neden |
| --- | --- | --- |
| `sap-consultant/skills/sap-adt/SKILL.md` | `description`'a + govdenin basina "MCP degil, HTTP" blogu (8787, bearer token, "`adt_*` gormemek bagli olmamak degil"); ardindan "SAP DEV yazma onayi" blogu (mod, `approval_pending`, `source_file`, `kritik_bulgu`) | 2026-09-24, SID-I: ajan `adt_*` araci goremeyince "bagli degilim" dedi, tek cagri yapmadi. `tests/skillHttpAdaptation.test.ts` + `tests/sapWriteGateContract.test.ts` kilitliyor |
| `.../sap-adt/scripts/adt_gated_server.py`, `gated_collect.py`, `gated_quality.py` + `test_gated_quality.py`, `test_gated_collect.py`, `test_gated_flow.py` | YENI dosyalar (yukari akista yok): motoru import edip 28 yazan araci NTT Studio onayina bagliyor; `axet_teslim`, `axet_abapgit_onay`, `axet_inceleme_kaydet` | 2026-09-24 kullanici karari: DEV'e her yazma onaylanir, kritik inceleme bulgusu kesin engel. Motor degismedi. `py -3 test_gated_*.py` + `tests/sapWriteGateContract.test.ts`. 2026-11-12 kit senkronu (motor 65 arac): 9 yeni okuyan arac SERBEST; `adt_create_service_definition` (SRVD, kalite kapisi), `adt_write_class_include` (include dosyasinin incelemesi + include'a karsi fark), `adt_write_text_elements` TRANSPORT_ONAYLI; `adt_leftover_sessions` HER_SEFER; `adt_edit_source`/`adt_edit_method` KAPALI (kayittan siliniyor: kaynagi motorun gecici dosyasinda duzenleyip push ediyorlar, inceleme kaydi o dosyayi goremez) |
| `.../abap-code-review/SKILL.md` | 8. adim: inceleme bitince `axet_inceleme_kaydet` (bulgu sayilari, kaynak dosyalari; FUGR/FUNC notu) | Kalite kapisi inceleme kaydi olmadan yazdirmiyor |
| `sap-consultant/skills/sap-adt-readonly/SKILL.md` | Ayni blok + "8790 degil 8787" + `/tools` (sap-adt kurulu olmayabilir) | 1.6.7'deki "aXet.code edition" d2cb667 senkronunda ezilmisti; ayni test |
| `.../screen-gen/SKILL.md`, `.../sap-object-transfer/SKILL.md` | MCP araci/oturumu = 8787'ye POST; transfer icin `--port 8787` | `transfer_deploy.py` varsayilani 8786 |
| `.../sap-adt-router-bridge/scripts/adt_rfc_bridge.py` + SKILL.md basi | Script: yukari akisinki DEGIL, launcher'la sahada calisan eski surum (`.conn_adt`'ten `ADT_RFC_*`, `--port`, `/health`, router'siz calisma). SKILL.md: "launcher baslatir, 8788, `.env`/8410/`selftest` burada gecersiz" blogu | 2026-09-24, SID-E: d2cb667 senkronu script'i `.env`'den `RFC_ASHOST` bekleyen, router'i zorunlu tutan, 8410'da dinleyen ve `/health`'i olmayan surumle degistirdi; router'li her sistem "RFC_ASHOST is not set" ile bagli degil kaldi (v1.6.8 dahil). `tests/rfcBridgeContract.test.ts` kilitliyor |
| `.../abap-code-checker/SKILL.md` | MCP -> HTTP; hangi yuzey acik; `adt_unit_test` kapisi; `${CLAUDE_PLUGIN_ROOT}` | aXet.code MCP konusamiyor; yuzey role+tier'a gore degisiyor |
| `.../as-built-doc/SKILL.md` | ayni sekil, `adt_sql` kapisi | ayni |
| `.../sap-cr-scope/SKILL.md` | ayni sekil + `case.py` notu | ayni |
| `.../sap-cr-handover/SKILL.md` | ayni sekil + "release bu skill'in isi degil" | ayni |
| `.../sap-incident/SKILL.md` | ayni sekil; §8'in DEV yolu artik GERCEKTEN calisiyor | Yazma yuzeyi teknik danisman + DEV'de aciliyor |
| `.../sap-incident/references/solution-proposal.md` | Ayni push adimina rol/tier notu | ayni |
| `.../sap-adt/scripts/ntt_tls_pin.py` + `test_ntt_tls_pin.py` | YENI dosyalar (yukari akista yok): `SAPADTClient.__init__` sinif duzeyinde sariliyor, oturuma iki `HTTPAdapter` monte ediliyor -- SAP adresine pin varsa `assert_fingerprint` (SHA-256, `.conn_adt`'teki `ADT_SAP_CERT_SHA256`, yoksa ortam), geri kalan her https'e zorunlu `verify=True`. `adt_gated_server.py` ve `adt_readonly_server.py` motoru import ettikten hemen sonra `install()` cagiriyor | Motorun oturumu `verify=False` idi (ADT_SAP_SSL_VERIFY varsayilani + `auth/i_auth_provider.py` istek basina `verify=False`): Basic Auth araya giren her sunucuya gidiyordu. Motor degismedi. `py -3 test_ntt_tls_pin.py` (yerel sahte TLS sunucusu). 2026-09-28 (T3/O3): `install_global()` + `OsTrustAdapter` eklendi (asagidaki satir); `PinnedAdapter.proxy_manager_for` vekil (HTTPS_PROXY) yolunda da `assert_fingerprint` veriyor -- onsuz vekil uzerinden giden istek HIC dogrulanmiyordu |
| `python-site/sitecustomize.py` + `.../sap-adt/scripts/test_ntt_tls_global.py` | YENI dosyalar (yukari akista yok): NTT Studio bu klasoru ajan terminaline, sohbet ajanina ve 8787 sunucusuna `PYTHONPATH` olarak veriyor (`app-electron/main/pythonSiteEnv.ts`). `requests.adapters` yuklenince `ntt_tls_pin.install_global()` (`HTTPAdapter.send` sinif duzeyinde: `.conn_adt` `ADT_SAP_URL` + pin -> pin; `verify=False` -> REQUESTS_CA_BUNDLE ya da OS guven deposu + certifi; cagiranin `verify=True`/CA yolu degismiyor), `sap_adt_lib` yuklenince `install()`. Yoldaki bir sonraki `sitecustomize`'i da calistiriyor | Skill script'leri kendi `requests` cagrilarinda `verify=False` yaziyor (`login_saml_sso.py` session.verify, `auth/jwt_auth_provider.py` istemci sirri, `clean_core_checker.py`, `sap_docs_search.py`); `install()` yalnizca motorun oturumunu kapsiyordu. Vendored dosyalar degismedi. Kapsamadigi: `python -I/-E/-S`, gomulu `._pth` Python, requests disi istemciler. `py -3 test_ntt_tls_global.py` (yerel sahte TLS + CONNECT vekili) |
| `.../sap-adt/scripts/ntt_dump_detail.py` + `test_ntt_dump_detail.py` | YENI dosyalar (yukari akista yok): `adt_dump_detail` araci motorun FastMCP kaydina ve modul global'ine ekleniyor (iki 8787 sunucusu da siniflandirmadan ONCE `install(engine, guardrails)` cagiriyor; salt-okurda GATED `ADT_RO_ALLOW_DUMP_DETAIL`, gated'da SERBEST). `GET /sap/bc/adt/runtime/dump/<id>` (bolumler + `termination` baglantisi: include + satir) ve `.../formatted` (duz metin); yalniz gelistirici bolumleri, "Chosen Variables" istenirse ve QA/PRD'de GR_PII onayiyla, sistem/kullanici/BASIS bolumleri hic. 2026-11-12: `install()` motorun `adt_dumps`'ini da `gate_adt_dumps` ile yeniden kaydediyor (imza degisirse kurulum durur): DEV disinda `dump=` ile varsayilan bolumler disindaki her bolum (Chosen variables, Contents of system fields, Directory of Application Tables...) ayni GR_PII onayini istiyor; onaysiz acik istek reddedilir, onekle gelen bolum `withheld`'e duser; liste kipi serbest | 2026-10-16, gercek bir sistemde olculdu: `adt_dumps`'in verdigi `adt://SID/.../runtime/dumps/<id>` adresi dogrudan acilmiyor (`vit` yolu 404); ajan dump'in oldugunu goruyor, nerede oldugunu goremiyordu. Motor degismedi. `py -3 test_ntt_dump_detail.py` + `test_readonly_surface.py` + `test_gated_flow.py` |
| `sap-consultant/skills/sap-adt-readonly/scripts/adt_readonly_server.py` | Motor import'undan sonra `ntt_tls_pin.install()` ve `ntt_ns_url.install()` (+ `_assert_origin`) | Ayni TLS kurali salt-okur yuzeyde de; kimlik bilgisi salt-okurda da ayni kimlik bilgisi. Ad alanli nesne adresi: asagidaki satir |
| `.../sap-adt/scripts/ntt_ns_url.py` + `test_ntt_ns_url.py` | YENI dosyalar (yukari akista yok): `SAPADTClient.__init__` sinif duzeyinde sariliyor, oturumun `request`'i yoldaki `//ns/` parcalarini `/%2fns%2f` yapiyor; sorgu dizgisi ve motor disi oturumlar degismiyor. `adt_gated_server.py` ve `adt_readonly_server.py` ikisi de `install()` cagiriyor | 2026-10-15, bir modul danismani: `/ITETR/CL_EHO_BANK_SERVICE*` `adt_search`'te var, `adt_get_source`'ta hepsi 404; `CL_GUI_ALV_GRID` sorunsuz. Motor adresi `classes/{name.lower()}` ile 30'dan fazla yerde kuruyor ve `/` kodlamiyor (`classes//itetr/...`); ADT `%2f` bekliyor. Motor degismedi. `py -3 test_ntt_ns_url.py` (yerel sahte HTTP) |
| `.../sap-adt/scripts/ntt_tier.py` + `test_ntt_tier.py` | YENI dosyalar (yukari akista yok): `guardrails.get_active_tier` sariliyor -- ortamdaki `NTT_STUDIO_SAP_TIER` (launcher `config.systemTiers`'tan koyuyor) ile `.conn_adt`'teki `ADT_SAP_TIER`'in DAHA KISITLAYICI olani. Ortam degeri motor import edilmeden ONCE yakalaniyor (`load_dotenv(override=True)` `.conn_adt`'yi ortama yukluyor). `adt_gated_server.py` ve `adt_readonly_server.py` ikisi de `install()` cagiriyor; gated sunucu ortam kademesi DEV degilse hic baslamiyor | Kademe kararinin tek kaynagi ajanin duzenleyebildigi `.conn_adt` idi: `ADT_SAP_TIER=DEV` yazmak ya da satiri silmek (motor yoksa DEV varsayiyor) QA/PRD'de GR_TIER ve GR_PII kapilarini aciyordu. `guardrails.py` degismedi. `py -3 test_ntt_tier.py` |
| `.../sap-adt/scripts/ntt_binding.py` + `test_ntt_binding.py` | YENI dosyalar (yukari akista yok): launcher `.conn_adt`'ye yazdigi adres/client/kullaniciyi (`app-electron/main/sapBinding.ts`, ayni nesne) 8787 sunucusunun ortamina `NTT_STUDIO_SAP_URL`/`_CLIENT`/`_USER` olarak koyuyor; parola yok. Deger motor import edilmeden ONCE yakalaniyor. `adt_gated_server.py` ve `adt_readonly_server.py` kayitli her araci en distan sariyor: her cagridan once `ADT_CWD`, oradaki `.conn_adt`, motorun bulacagi `.conn_adt` (`find_conn_file`), ortamdaki `ADT_SAP_*`, motorun modul degiskenleri ve canli istemci karsilastiriliyor (adres normalize, client/kullanici buyuk-kucuk harf duyarsiz); fark varsa SAP'a gitmeden `binding_mismatch` + gated'da `/events` `baglanti_uyusmazligi`. Ortamda adres yoksa eski davranis + uyari | `.conn_adt` ajanin klasorunde: adresi baska bir sisteme (QA/PRD) cevirmek onay penceresi baglanilan sistemi gosterirken yazmayi baska sisteme gonderiyordu. Motorun `require_binding_current`'i yalnizca push'ta, yalnizca adrese ve eski oturuma bakiyor. Motor degismedi. `py -3 test_ntt_binding.py` + `tests/adtHttpToken.test.ts` |
| `.../sap-adt/scripts/credential_charset.py` | YENI dosya (yukari akista yok) | Basic Auth baytlari tek yerden uretiliyor; varsayilan UTF-8, `.conn_adt`'taki `ADT_SAP_PW_CHARSET` satiri elle ezebiliyor |
| `.../sap-adt/scripts/sap_adt_lib.py` | `auth_string.encode('ascii')` -> `encode_basic_credentials()` | ASCII disi sifre EskiDEN UnicodeEncodeError ile patliyordu |
| `.../sap-adt/scripts/auth/basic_auth_provider.py` | sabit `.encode('utf-8')` -> ayni fonksiyon | Motorun iki auth yolu da ayni baytlari uretsin; ADT_SAP_PW_CHARSET ikisine birden islesin |
| `.../test-scenarios/SKILL.md` | MCP -> HTTP + `ADT_RO_ALLOW_SQL` notu | ayni |
| `.../test-scenarios/scripts/scan_doc_types.py` + `test_scan_doc_types_gate.py` | ADT motoru import'u -> `ReadOnlyHttpClient`; tablo okuma karari script'in ortaminda degil sunucunun `/health` arac listesinde (`adt_sql` yoksa cikis 2); anahtar `ABAP_HTTP_TOKEN` (yedek `ADT_RO_TOKEN`) | `../../sap-adt/scripts` kurulu agacta HIC yok (`excludeDirs`). 2026-10-15: launcher `ADT_RO_ALLOW_SQL`'i yalniz 8787 cocuguna veriyor, ajanin terminaline degil; eski kontrol sunucu acikken de reddediyordu, `ADT_RO_TOKEN` adi da ajana hic verilmiyordu (401). `py -3 test_scan_doc_types_gate.py` |
| `.../sap-enduser-doc/SKILL.md` | MCP -> HTTP + npm bagimliligi uyarisi | ayni |
| `.../fs-generator/SKILL.md`, `.../ts-generator/SKILL.md` | `${CLAUDE_PLUGIN_ROOT}` notu | Eklenti koku yok |
| `sapgui-scriptter/skills/abapgit-deploy/scripts/tier_gate.py` + yazan 9 script (`abapgit_deploy.py`, `abapgit_bootstrap.py`, `gui_import_zip.py`, `gui_activate_package.py`, `gui_stage_commit.py`, `gui_run_zabapgit_auto.py`, `gui_run_zabapgit_bootstrap.py`, `gui_run_zabapgit_bootstrap_multi.py`, `gui_run_zabapgit_deploy_multi.py`) | `require_dev_tier` (DEV kapisi) + `require_write_approval`: SAP GUI'ye dokunmadan once 8787'ye `axet_abapgit_onay` sorusu; cikis 3 = onay bekliyor, 2 = ret. `gui_import_zip.py` ve `gui_run_zabapgit_auto.py`'ye `--package` eklendi (onay yerel paketi, `$TMP`, bilsin diye; `abapgit_deploy.py` alt adima gecirir) | Yazma yalnizca DEV'de ve onayla. `tests/tierWriteGates.test.ts` |
| `.../abapgit-deploy/scripts/test_tier_gate_approval.py` | YENI: sahte 8787 ile onay davranisi (`py -3`) | CI'da Python yok |
| `sapgui-scriptter/skills/abapgit-deploy/SKILL.md` | "SAP DEV yazma onayi" blogu (cikis 3 + `approval_pending:`, cikis 2 + `REFUSED [GR_APPROVAL]`, FUGR incelemesi) | Ajan cikis 3'u ariza sanip dolanmasin |
| `sapgui-scriptter/skills/sapgui-screenshots/SKILL.md` | "PRD'de sadece goruntuleme" kurali | Tus basabiliyor, yanlislikla kaydedebilir; ADT tier kapisi buraya UZANMIYOR |
| `requirements.txt`, `CLAUDE.md`, `README.md`, `toolkit-version.json` | Bu dagitima ait | Yukari akista yok |
| `.../fast-scan-question-generator/SKILL.md`, `.../project-store/SKILL.md` + `scripts/project_store.py`, `.../ts-generator/references/NAMING_STANDARD.md` + `NAMING_STANDARD_HISTORY.md`, `.../sap-adt/references/RAP_CDS_OBJECTS.md` + `WORKFLOWS.md` | Musteri adlari, proje kodlari, SID'ler ve bir transport numarasi yer tutucuya cevrildi (`musteri-k-enerji`, `Customer K`, `SID-J`, `XXXK901433`); anlatilan olcum ve kural ayni | **Bu depo PUBLIC** (2026-09-28 temizligi). Yukari akistan tazelerken gercek adlar geri gelir: senkrondan sonra bu dosyalari yeniden tara. `sap-adt/scripts/` altindaki motor dosyalarinda kalanlar bilerek duzenlenmedi |

| `.../library-match/scripts/write_results.py`, `.../fast-scan-question-generator/scripts/write_workbook.py` | Yukari akisin `HERE.parents[3] / "office-tools" / "lib"` satirinin altina `../../../lib` (= `.axet-code/lib`) eklendi | 2026-10-20 kit senkronu: kurulu agacta `office-tools/lib` `.axet-code/lib`'e kuruluyor; yukari akis yolu orada yok ve `xlsx_theme` sert import. `SHARED_ASSETS` lib `requiredBy`'ina iki skill + `office-excel-compare`/`-report`/`office-slides` eklendi |
| `.../project-store/scripts/orbit_html.py`, `orbit_publish.py`, `orbit_client.py` | Musteri adi ve Orbit proje anahtarlari yer tutucuya cevrildi (`Customer K`, `PRJK`, `PRJM`, `musteri-q`); yalnizca yorum/ornek | Bu depo PUBLIC (2026-10-20 kit senkronu) |
| `.../dev-memory/`, `.../activity-generator/`, `.../abap-unit-test/`, `.../process-test/`, `.../hr-diagnose/`, `.../sf-hcm-integration/`, `.../abap-json-architect/`, `.../fs-readiness/` SKILL.md | Basa "MCP ve `adt_call.py` yok, HTTP var" (ya da `SCRIPTS_DIR`) blogu; `process-test`/`abap-unit-test`'te "belge yaratilmaz", `adt_unit_test` kapali; HR'de `GR_PII` | 2026-12-28 kit senkronu: yeni skill'ler. `dev-memory`, `dev-walkthrough`'un yerini aldi (yukari akis) |
| `sap-adt/scripts/adt_call.py`, `sap-adt-readonly/scripts/adt_call.py` | **DAGITILMIYOR** (yukari akista var) | Cevap veren sunucu bulamayinca onay katmani OLMAYAN `adt_mcp_server.py`'yi kendisi baslatiyor. Skill notlari `adt_call.py <arac> '<json>'` = `POST $ABAP_HTTP_URL/tool/<arac>` diyor. Ona dayanan betikler (`odata_contract.py`, `transport_deps.py`, `transfer_*`) bu dagitimda calismaz -- bilerek |
| `.../sap-adt/scripts/ntt_tier.py` | `tier_and_source(conn_dir)` de sariliyor | Yeni motorda yazma kapisi (`require_writable_tier`, `write_refusal`, `write_gate`) `get_active_tier`'i degil `tier_and_source`'u cagiriyor; yalniz `get_active_tier` sarilinca `.conn_adt`'deki DEV satiri QA/PRD sabitlemesine ragmen yazmayi aciyordu (olculdu: `test_ntt_tier.py`) |
| `.../sap-adt/scripts/adt_gated_server.py` + `gated_collect.py` | 6 yeni arac siniflandi: `adt_find_enhancement`/`adt_odata`/`adt_runtime_errors` SERBEST; `adt_write_function_group_include`/`adt_set_description` TRANSPORT_ONAYLI; `adt_add_transport_task` HER_SEFER. Uretec modlari: `CHECK`/`STATUS_READ`/`GET_CONTEXT`/`RENDER` serbest, `STATUS_GENERATE`/`SET_LAYOUT_TYPE` transport onayli, `INSTALL` her seferinde `JENERATOR_KUR` penceresi. `add_task` yikici bayrak (pencerede uyari) | 2026-12-28 kit senkronu; yuzey 68 -> 74, salt okur 30 -> 31 (`adt_find_enhancement`) |
| `.../sap-adt/scripts/ntt_rfc_uret.py` | Izinli FM'lere `ZND_FM_AREA_MENU` (SE43), `ZND_FM_VIEW_CLUSTER` (SE54), `ZND_FM_NUMRANGE_GEN` (SNRO); READ modu pencere acmaz (`oku`). `ZND_FM_CUST_DATA` bilerek YOK | Uyarlama/bakim tablosu SATIRI yazmak gelistirme degil musteri verisi; `table_rows.py`/`cust_data.py` `bilinmeyen_uretec` ile reddedilir |
| `.../sap-tcode-tmg-gen/scripts/soap_rfc.py` (+ badi kopyasi) | `write_refusal(cwd, what)` eklendi (DEV degilse `REFUSED [GR_TIER]` + cikis 2, motoru import etmez); `call_rfc(write=...)` kabul ediliyor ama muafiyet yok | Yukari akis betikleri artik once `write_refusal` soruyor |
| `.../hr-diagnose/scripts/hr_rfc.py` (+ `sf-hcm-integration`, `sap-tcode-tmg-gen` kopyalari) + `test_ntt_hr_sql.py` | `sql()` `adt_call.py` alt sureci yerine `$ABAP_HTTP_URL/tool/adt_sql` (Bearer) | `adt_call.py` dagitilmiyor; QA/PRD'de `GR_PII` reddi aynen geciyor |
| `.../sap-enduser-doc/scripts/save_guard.js`, `sapgui_drive.py`, `desktop_drive.py` + SKILL.md | `"allowSave"` yok sayiliyor: kaydeden / deftere nakleden / ters kayit yapan her adim reddedilir | Yukari akista ajan sohbetteki "evet"ten sonra SAP'ta test belgesi kaydedebiliyordu; bu skill modul danismaninda da var ve NTT Studio onay penceresinden gecmiyor. `tests/tierWriteGates.test.ts` |
| `.../screen-gen/scripts/generate_screen.py`, `bootstrap_fm.py`, `.../adobe-gen/scripts/generate_adobe.py` | 3 yollu birlestirme: AXET-TIER-GATE (`_tier_refusal` / `require_writable`) korunarak yukari akisin `_customer_program`, `subscreen`, parametre kaybi uyarisi alindi | 2026-12-28 kit senkronu |
| `.../test-scenarios/scripts/scan_doc_types.py` + `test_scan_doc_types_gate.py` | HTTP istemcisine `run_sql_query` yuzu (yukari akisin `scan_hr`'i onu cagiriyor); varsayilan adres `ADT_RO_URL` > `ABAP_HTTP_URL` > 8787 | Coklu sistem; test 4 sutunlu yeni sorgu bicimine guncellendi |
| `.../sap-adt/SKILL.md` (DEV notu), `.../sap-adt-readonly/SKILL.md`, `.../sap-adt-readonly/scripts/adt_readonly_server.py` + `test_readonly_surface.py`, `.../sap-incident/references/investigation-loop.md` | Arac sayilari (DEV 68 / salt-okur 30; motor 65 + `adt_dump_detail` = 66); `adt_dump_detail` yukari akisin `adt_dumps(dump=...)`'inin yanina; `adt_edit_source`/`adt_edit_method` DEV'de de kapali notu; salt-okurda GATED'a `adt_spool_read` ile birlikte `adt_dump_detail` | 2026-11-12 kit senkronu, 3 yollu birlestirme |
| `.../adobe-gen/references/worked-example.md`, `.../sap-adt/references/RAP_CDS_OBJECTS.md`, `.../ts-generator/references/NAMING_STANDARD.md` | Orbit proje anahtari, SID ve transport numarasi yer tutucuya (`PRJK-1958`, `PRJM-3092`, `XXXK901433`/`SID-J`) | Bu depo PUBLIC (2026-11-12 kit senkronu) |
| `.../sap-tcode-tmg-gen/scripts/soap_rfc.py` + `.../sap-badi-impl-gen/scripts/soap_rfc.py` (ayni kopya), `gen_badi_impl.py` (HOOK'ta `source_file`), iki SKILL.md'deki "onayli RFC uretimi" blogu, `.../sap-adt/scripts/ntt_rfc_uret.py` + `adt_gated_server.axet_rfc_uret` + `test_ntt_rfc_uret.py`, `.../sap-tcode-tmg-gen/scripts/test_soap_rfc_gate.py` | **Onay kapisina bagli** (2026-11-12 kullanici karari: "eklensin, guvenli sekilde"). Yukari akista betik `.conn_adt` parolasiyla `/sap/bc/soap/rfc`'ye kendisi gidiyordu. Simdi parola HIC okunmuyor: `soap_rfc.py` `.conn_adt`'den yalniz `ADT_SAP_TIER`'i okur (DEV degilse/yoksa ya da ortamdaki `NTT_STUDIO_SAP_TIER` DEV degilse cikis 2), cagriyi 8787'deki `axet_rfc_uret`'e gonderir. O arac yalniz onayli yazma sunucusunda var (teknik danisman + DEV; salt-okurda 404 = `GR_ROLE`). Sunucu: izinli FM listesi, Z/Y ad alani, paket verilmemisse ya da cagri icinde celisiyorsa ret (tahmin yok), transport'a bagli pakette transport zorunlu, var olan nesnenin TADIR paketi farkliysa ret, HOOK kaynagi dosyadan + ENHO inceleme kaydi; HER_SEFER penceresi (oturum izni kapsamaz, onay tek kullanimlik), uretec FM'i yoksa ayri JENERATOR_KUR penceresiyle `$TMP`'ye kurulum; RFC motorun kurulu oturumuyla (TLS pini, baglanti denetimi). Iki skill yalniz `technical-consultant` profilinde, `writeCapable` | Yazma yalnizca DEV'de, teknik danismanda ve onayla. `py -3 -I test_ntt_rfc_uret.py` + `test_soap_rfc_gate.py` + `tests/sapWriteGateContract.test.ts` |

### Alinmayanlar ve sebepleri

| Alinmayan | Neden |
| --- | --- |
| `project-kb/*` (musteri-k-enerji, musteri-l, musteri-m-tekstil, musteri-n-musteri-o, musteri-p) | Musteriye ait gercek sistem verisi: tablo adlari, sirket kodlari, sure ve kapsam kayitlari. **Bu depo PUBLIC.** Kullanici karari (2026-09-23: *"alma paketleme onlari"*). Yapisi degil, ICERIGI engel -- ayni skill kabugu musterinin kendi ortaminda kurulabilir. |
| `sap-adt-mcp` | MCP istemcisi; aXet.code MCP konusamiyor, yani kurulsa da calismaz. Kullanici karari: *"Simdilik alma"*. |
| `abapgit-adt` | ADT uzerinden abapGit surer. Yazma artik var ama bu skill'in yolu `adt_*` ile SAP'a abapGit repo'su kurmak -- bizim teslim yolumuz `abapgit-workflow` (gelistirici-donguyu-kapatir) ve ikisi ayni isi iki farkli sozlesmeyle yapiyor. Ikisi birden kuruluysa ajan hangisini sececegini bilmiyor. |
| `ntt-skill-setup` | Rakip kurulumcu: projeye skill kuran bir skill. Bu isi uygulamanin kendisi yapiyor (`installSkillsIntoProject`) ve rol kapisi orada. Ajanin elinde kendi skill'lerini kurabilecegi bir arac olmasi, 1. kapiyi anlamsiz kilar. |
| `sap-bw`, `sap-sac` | Skill degil, vendor'lanmis MCP sunuculari. |
| `project-kb/*` (2026-12: `ntt-kutuphane` ve `musteri-q` dahil), `sap-specs/musteri-q-fs`, `sap-specs/musteri-q-entegrasyon` | Tek bir projeye/musteriye ait brifler ve formlar (`projects:` kapsamli). `ntt-kutuphane` NTT'nin kutuphane sisteminin adresini ve ad alani istisnasini (`ADT_EXTRA_NAMESPACES`) tasiyor; NTT Studio o istisnayi vermiyor |
| `atc-solver` | Dongusu `adt_call.py` alt surecine dayaniyor (dagitilmiyor) ve `kit_rfc.py` `.conn_adt` parolasiyla SOAP-RFC'ye kendisi gidiyor: onay kapisi disindan yazar. Yerine `atc-remediation` (dosya) + onayli `adt_push` |
| `hardcode-scan` | DEV'e `$TMP` rapor kurup RFC ile calistiriyor; motorun `SAPClient`'ini sureç icinde kendi oturumuyla aciyor (onay kapisi disi) |
| `hr-config`, `hr-test-data` | HR uyarlamasi / test personeli YAZIYOR (`ZND_FM_CUST_DATA`, `ZND_FM_HR_DATA`, standart tablolar dahil). Yukari akista ayri `hr-consultant` rolu var; NTT Studio'da yok. Modul danismanina yazan skill verilmez, teknik danisman profili kit'te de bunlari disliyor |
| `tr-payroll` | Okuma `ZND_FM_CUST_DATA` RFC'siyle: NTT Studio'da yalniz onayli yazma sunucusundan (teknik danisman + DEV) gecerdi, HR danismaninin isi icin yol yok |
| `sap-bapi-variant-reader`, `sap-proxy-gen`, `sap-translate-gen` | Motorun `SAPClient`'ini sureç icinde acip SOAP-RFC'yi kendi oturumlariyla yapiyorlar (`rfc_link.open_engine_client`): onay penceresi gormez |
| `sap-classic-objects`, `sap-lock-release`, `screen-gen-patch` | `soap_rfc.py`/`release_locks.py`/`patch_screen.py` `.conn_adt` parolasiyla `/sap/bc/soap/rfc`'ye dogrudan gidiyor. Kilit icin motorun `adt_clear_lock` / `adt_leftover_sessions` (HER_SEFER) var |
| `auth-plus` (2026-12-29 tamamen kaldirildi; profillerde ve pakette yok), `kit-maintenance`, `ntt-skill-setup` | Kullanici karari (auth+ icerigine dokunulmuyor); bakim skill'i kit deposunun kendisi icin; rakip kurulumcu |

Bilerek AYRISAN (alindi ama birebir degil): `sap-adt` (`__pycache__` farki + iki referans belgesindeki musteri yer tutuculari),
`sap-adt-router-bridge` (bizde fazladan `adt_rfc_probe.py` var -- yukari akista yok),
`axet-flows` (yalnizca bir `.pyc` disarida), `fs2ts` (HIC alinmiyor: `ts-generator`'in
2026-08-02 oncesi adi; ikisi ayni ifadelerle tetikleniyor).

Karsilastirirken satir sonu tuzagi: bu depoda `core.autocrlf = true`, calisma
kopyasi CRLF, marketplace LF. Normalize etmeden diff/hash alirsan HER dosya
farkli gorunur.
