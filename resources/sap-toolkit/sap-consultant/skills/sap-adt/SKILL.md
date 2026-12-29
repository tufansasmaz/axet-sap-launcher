---
name: sap-adt
description: >
  SAP ABAP development AND read-only analysis via SAP ADT REST API. Use when
  working with ABAP classes, interfaces, programs, CDS views, DDIC objects
  (domains, data elements, structures, tables), transports, packages, or any SAP
  development task — and equally for ANALYSIS questions: reading/summarizing
  existing code, profiling a table, previewing data, where-used / impact analysis,
  understanding an as-is process from code (e.g. before writing an FS). Handles
  connection checks (logon), .conn_adt configuration, SQL queries, ATC checks and
  object activation. Triggers: ABAP, SAP, ADT, transport, CDS, DDIC, .conn_adt,
  S/4HANA, clean core, RAP, Fiori, "tabloyu incele", "veriyi göster", "kodu oku",
  "bu program ne yapıyor", "nerede kullanılıyor", "as-is analiz", "hangi BAdI", "nereye yazarız", "SAP'ye bağlan".
  In NTT Studio (aXet.code) the adt_* tools are NOT MCP tools: they are called over
  HTTP at http://127.0.0.1:8787/tool/<name>, which NTT Studio starts on connect. An
  empty adt_* tool list does NOT mean SAP is unreachable.
allowed-tools: Bash(python:*), Bash(py:*), Bash(cd:*), Read, Write, Edit, Grep, Glob
---

# SAP ADT Skill

> **NTT Studio uyarlaması — MCP değil, HTTP.** Bu dağıtımda MCP yok; aXet.code MCP
> konuşamıyor. Bu yüzden araç listende `adt_*` diye bir araç **görmeyeceksin** — bu
> "SAP'a bağlı değilim" demek DEĞİL. NTT Studio sisteme bağlanırken ADT sunucusunu
> kendisi başlatıyor: `http://127.0.0.1:8787`. Aşağıda `adt_xxx` MCP aracı denen her
> yerde `POST http://127.0.0.1:8787/tool/adt_xxx` oku (JSON gövde = aracın argümanları).
>
> - **Çoklu sistem:** NTT Studio aynı anda birden fazla sisteme bağlı olabilir; her
>   sistemin sunucusu kendi portunda ve kendi jetonuyla. Bu süreçte doğru adres
>   `$ABAP_HTTP_URL` (ortamda; yoksa `http://127.0.0.1:8787`), jeton `$ABAP_HTTP_TOKEN` —
>   ikisi de çalışma klasörünün sistemine ait. Aşağıda 8787 yazan her yerde bu adresi
>   kullan; `sap-context.md` bu sistemin gerçek portunu yazar. Başka sistemin portunu
>   deneme: jetonun onu açmaz (401).
> - Her istekte `Authorization: Bearer $ABAP_HTTP_TOKEN` gerekiyor, `/health` dahil.
>   Token ortamda duruyor; değerini ekrana basma, hiçbir dosyaya yazma.
> - İlk iş `GET /health`: `tools` listesi o an hangi yüzeyin ayakta olduğunu söylüyor.
>   DEV'de yazma araç seti (`adt_push`/`adt_activate` ve onay araçları dahil); diğer sistemlerde salt okunur araç seti, yazanlar
>   `404 unknown_tool` döner. Hangisinin açık olduğunu varsayma, sor.
> - `adt_edit_source` ve `adt_edit_method` NTT Studio'da **hiç açılmıyor** (DEV'de de
>   `404 unknown_tool`): kaynağı motorun geçici dosyasında düzenleyip push ediyorlar,
>   inceleme kaydı o dosyayı göremez. Yol: `adt_get_source` → dosyada düzenle →
>   `abap-code-review` → `adt_push(source_file=...)`. Sınıfın yerel include'u
>   (`adt_write_class_include`) açık ve onaylı; inceleme kaydına include dosyasını da koy.
> - **`adt_call.py` bu dağıtımda YOK.** Yukarı akış metninde ve başka skill'lerde
>   `py <SCRIPTS_DIR>/adt_call.py <araç> '<json>'` geçen her yer burada
>   `POST $ABAP_HTTP_URL/tool/<araç>` (aynı JSON gövde, aynı Bearer jeton) demek.
>   `--restart`, `--ensure-server` yok: yukarı akıştaki dosya cevap veren sunucu bulamayınca
>   onay katmanı OLMAYAN motoru kendisi başlatıyordu; sunucuyu yalnızca NTT Studio yönetir.
> - Sunucuyu kendin başlatma, `adt_mcp_server.py`'yi doğrudan çalıştırma: ikinci süreç
>   ikinci SAP oturumu demek. Durum için proje klasöründeki `sap-context.md`'ye bak;
>   `/health` cevap vermiyorsa kullanıcıdan NTT Studio'da sisteme yeniden bağlanmasını iste.
> - Aşağıdaki "8787 writes, 8790 is read-only" notu burada geçerli değil: NTT Studio iki
>   yüzeyden hangisini açtıysa 8787'de o var. `.mcp.json`, `ABAP_PYTHON`,
>   `/reload-plugins` ve "MCP server'ı yeniden başlat" anlatan bölümler Claude Code
>   içindir, burada uygulanmaz.
>
> ```bash
> python -c "import os, requests; h={'Authorization': 'Bearer ' + os.environ['ABAP_HTTP_TOKEN']}; print(requests.get(os.environ.get('ABAP_HTTP_URL', 'http://127.0.0.1:8787') + '/health', headers=h).json())"
> python -c "import os, requests; h={'Authorization': 'Bearer ' + os.environ['ABAP_HTTP_TOKEN']}; print(requests.post(os.environ.get('ABAP_HTTP_URL', 'http://127.0.0.1:8787') + '/tool/adt_logon', json={}, headers=h).json())"
> ```

> **NTT Studio uyarlaması — SAP DEV yazma onayı.** DEV'de 8787'deki sunucu motorun
> kendisi değil, onu saran onay katmanı (`adt_gated_server.py`). Okuyan araçlar olduğu
> gibi çalışır; SAP'a yazan her çağrı NTT Studio'da kullanıcının önüne bir onay
> penceresi açar. Aşağıdaki "confirm the transport with the user" kuralları geçerli,
> pencere onların yerine geçmiyor — üstüne ekleniyor.
>
> - **Çalışma modunu kullanıcı seçer** (oturum başına): doğrudan DEV'e yazmak ya da
>   önce yerelde çalışıp sonra teslim etmek. Seçilmemişse yazma `mod_secilmedi` döner;
>   kullanıcıdan NTT Studio'da seçmesini iste, modu sen seçme.
> - `approval_pending` → kullanıcıya NTT Studio'daki onay penceresini söyle; onayladıktan
>   sonra **aynı çağrıyı aynı argümanlarla** tekrar gönder. Argümanı değiştirirsen bu yeni
>   bir yazmadır ve yeni pencere açar.
> - `approval_denied` → dur. Aynı işi başka araçla, kabuktan ya da SAP GUI'den dolanarak
>   yapmaya kalkma; kullanıcıya ne istediğini sor. `approval_unavailable` → NTT Studio'ya
>   ulaşılamıyor: onay yoksa yazma yok, kullanıcıya NTT Studio'nun açık olduğunu sor.
> - `yerel_mod` → bu oturum yerelde çalışıyor. `src/` altında geliştir; iş bitince
>   `axet_teslim` ile tek pencerede teslim onayı iste (`nesneler`, `paket`, `transport`;
>   abapGit için `yontem="abapgit"` ve `zip_dosyasi`), ardından aynı nesneleri aynı kaynak
>   dosyalarıyla ve aynı transport'la yaz — o çağrılar pencere açmadan geçer.
> - **Kaynak her zaman dosyadan:** `adt_push` ve kardeşlerine kaynağı satır içi `source`
>   olarak verme, dosyaya yaz ve `source_file` ile ver (`kaynak_dosyasi_gerekli`). Kalite
>   kapısı dosyanın hash'ini inceleme kaydıyla eşliyor.
> - **Kod yazan her işte önce `%abap-code-review`**, sonra `axet_inceleme_kaydet`.
>   `inceleme_yok` / `inceleme_eski` → incelemeyi bu kaynakla yeniden çalıştır.
>   `kritik_bulgu` **kesin engel**: aşma yolu yok; kodu düzelt, yeniden incele, yeniden kaydet.
> - `transport_belirsiz` → transport'u kullanıcıya sor (`adt_list_transports`). Paket adını
>   asla tahmin etme.
> - Başarılı bir yazmanın cevabında `axet_atc` (ATC özeti) ve `axet_uyari` olabilir;
>   kullanıcıya ilet.
> - Sunucuyu elle başlatma: onay ucunun adresi yalnızca NTT Studio'nun başlattığı sunucuda;
>   elle açılan sunucu her yazmayı reddeder.
> - **SAP'a tek yazma yolu 8787'deki bu sunucu.** `references/` ve `DDIC_OBJECTS.md` içindeki
>   `POST/PUT /sap/bc/adt/...` satırları motorun iç işleyişini anlatıyor, elle izlenecek
>   tarif değil. Proje klasöründeki `adt-tool.ps1` salt okunur (yalnızca GET/HEAD);
>   `.conn_adt`'deki parolayla kendi HTTP isteğini kurma. Kademeyi NTT Studio veriyor;
>   `.conn_adt`'deki `ADT_SAP_TIER` onu yalnızca daha kısıtlayıcı yöne çekebilir.

SAP ABAP development and analysis through the ADT REST API. **Every SAP operation goes
through the MCP tools (`adt_*`)** — one long-lived server, one persistent authenticated
session. There is no CLI path; anything that says `python push_object.py …` is a stale
doc ("No CLI fallback", end of the tool palette).

## The server

ONE long-lived process keeps ONE `SAPClient` for the whole session (HTTP session,
`sap-contextid` cookie, CSRF token, lock handles) and returns typed `{ok, ...}` results.
A class push is **atomic** within one tool call (lock → PUT → activate → unlock). All
tools honor the same guardrails (`guardrails.py`: Z/Y namespace, `ADT_READONLY`).
Everything about transports is in **Critical Rule 2**, the single source.

**Restarting it.** The server holds the credentials and code it started with: an edited
`.conn_adt` or new code needs a restart, then **verify with `ping`** (`version`,
`install_path`, `stale_process` / `update_hint`).

- **aXet.code:** `adt_call.py` starts the server when none answers, launcher or not; the
  session does not have to be closed. A restart of a server that still answers is
  `py <SCRIPTS_DIR>/adt_call.py --restart`, only after the consultant agrees (another
  session of this project may be mid-write); the launcher's "Restart SAP server" does the
  same. Never start or stop `adt_mcp_server.py` any other way.
- **Claude Code:** read [references/CLAUDE_CODE_HOST.md](references/CLAUDE_CODE_HOST.md)
  **before restarting the server there, and when the plugin shows 0 `adt_*` tools**
  (wrong interpreter, `ABAP_PYTHON`; `/reload-plugins` alone does not restart it).

### Read-only surface, HTTP transport

`sap-adt-readonly` is a second entrypoint onto **this same engine** that never registers
the write tools ([its SKILL.md](../sap-adt-readonly/SKILL.md)); a tool added to
`adt_mcp_server.py` must be classified in its allowlist too, or that server refuses to
start. aXet.code reaches the engine over a local HTTP server on the same process
(**8787 writes, 8790 read-only**; the launcher starts it and records `port` and `token`
in `.axet-code/adt-http.json`). **Probe `/health` before starting one** -- a second
server is a second SAP session. Endpoints and security rules:
[references/HTTP_TRANSPORT.md](references/HTTP_TRANSPORT.md).

---

## Not everything is ADT — routing to sibling skills

- **Classic Dynpro screens / GUI statuses / titlebars** (SE51/SE41 artifacts): ADT has
  NO endpoint for these — a 404 here does NOT mean "impossible". Use `adt_generate_screen`
  (generator FMs over SOAP-RFC on this engine's session; a missing generator is installed
  into `$TMP` by the call itself). Leave `language` out (the program's master language,
  where ATC looks); act on a `language_warning` in the answer.
  **Read the `screen-gen` skill before the first screen of a session**: modes, screen
  types, the field and layout line formats and what each mode answers. Triggers: CALL SCREEN,
  PF-STATUS, SET TITLEBAR, ALV container, splitter, screen painter.

- **Adobe Forms / Adobe Interfaces (`SFPF`/`SFPI`)**: not through ADT (read, write and
  create all fail there). Use `adt_generate_adobe`, and **read the `adobe-gen` skill
  before the first form of a session**. **Never believe a bare success message on these
  objects** — verify with `--mode STATUS` after any write. Designing the layout stays
  human work in LiveCycle. Triggers: Adobe Form, PDF form, print/output form, çıktı
  formu, fatura çıktısı.

- **Message classes (`MSAG`)** — this skill's own `adt_message_class`: one call,
  `action="create"` with `messages=[...]`, creates the class and writes the texts;
  `action="write"` adds or changes texts later (read → merge → PUT → read back). Pass
  `language=` on create; a later write uses the class's master language.
  **Check that the returned `language` is the one you meant:** a blank or different one
  means the texts do not resolve at runtime for that logon, while SE91 looks normal.

## When a connection/write FAILS — interpret it correctly

A failed tool answers `error`, `message`, usually a `hint` (over the local HTTP
transport: HTTP 200 with `ok: false` in the body — the body is the channel). The cause
is usually tooling state, not SAP. **Read
[references/FAILURES.md](references/FAILURES.md) before concluding "SAP/Basis blocks
this", and whenever one of these four does not clear at once:**

- **`adt_*` tools missing / "MCP not loaded"** → the server failed to start; fix the
  server. **Never drive SAP from a script of your own** — a fresh process per call
  produces false `NO_LOCK_SUPPORT`/403 that look like a system lockdown.
- **`401` / "Authentication failed" that won't go away** → the server still holds the
  OLD credentials: restart it ("The server" above), then `ping`. **Do NOT retry logon to
  "see if it works"** — each failure counts toward SAP's `login/fails_to_user_lock`
  (often 5) and the circuit breaker latches after the first. Once the user says
  `.conn_adt` is corrected, `adt_logon` makes ONE recovery attempt (the user can also run
  `run_check_logon.py --cwd <project>`). Never test a password with a request of your
  own (curl or otherwise).
- **`NO_LOCK_SUPPORT` / silent PUT / `403` on activate** → a **catch-all**, not a system
  verdict. CONFIRM with one **`adt_push`** on a user-confirmed transport before
  recommending SE24/SE80 or sapgui-scriptter.
- **`[500] ExceptionResourceSaveFailure` / "locked in request" naming a `LIMU`
  sub-object** (older systems) → NOT a Basis lockdown. `adt_push` retries the
  old-system path itself; if it still fails: SE03 → Unlock Objects, then SE09 → Include
  Objects as `R3TR CLAS`, then one `adt_push` (steps in FAILURES.md).

**Three identical failures on the same object: stop.** Report the error text and what was
tried. A fourth attempt with the same input changes nothing and can leave a lock or a
transport entry behind.
An error message you do not recognise: read
[`references/KNOWN_ERRORS.md`](references/KNOWN_ERRORS.md) before acting on it (412, 423,
EU 510, "activated but not", false "not found").

## Project brief first (CRITICAL)

If the project root has a **`CLAUDE.md` project brief** (auto-loaded on NTT-managed
projects), it is the single source of truth for project facts:

- **Package & namespace:** the development package (e.g. `ZSD001`) and the `Z`/`Y`
  prefix come from the brief's namespace/package field — never from memory or from
  legacy examples in this document.
- **Landscape guard — verify BEFORE working:** the brief lists the system landscape
  (`DEV=<SID> · QA=<SID> · PRD=<SID>`). After logon, compare the connected system
  (URL/SID in the `adt_logon` output) against it:
  - Connected system ≠ the brief's DEV → **STOP and ask**, naming both sides:
    *"Reçete DEV=ABC diyor; bağlı olduğun sistem XYZ (QA görünüyor). Devam edeyim mi?"*
  - QA/PRD match → say so, and continue **read-only** — "Production systems" below is
    the single source for what that means.
  - Brief landscape empty or `[BİLİNMİYOR]` → one neutral note ("reçetede peyzaj
    tanımsız — lider doldurursa bu kontrol otomatikleşir"), then proceed.
- **Read-only pin is design, not failure:** on module-consultant installs the
  ntt-setup preamble pins `ADT_READONLY=true` — mutation tools refuse server-side.
  Never unset it, never retry around it; tell the user this project is read-only
  towards SAP and route changes to a technical consultant / the abapGit path.
- **What the brief does NOT govern:** transports (always listed live and confirmed
  with the user) and credentials (`.conn_adt` only).

## QA and production systems — read-only, always

> On a QA or production system the kit never writes. The write gate refuses every write
> tool there, and a yes in chat does not open it.

The gate goes by the workspace's tier (`ADT_SAP_TIER`, else the risk chosen at setup). A
workspace that states neither counts as DEV, so **knowing which system you are on is
still your job**. Full text:
[references/PRODUCTION_CONDUCT.md](references/PRODUCTION_CONDUCT.md).

| what you have | what to do |
|---|---|
| a `CLAUDE.md` brief with a landscape | compare the connected SID/URL from `adt_logon` against it (see "Project brief first" above) |
| no brief, or an empty landscape | ask ONE question and believe the answer: *"Bağlandığın sistem üretim mi (PRD), yoksa geliştirme/test mi?"* |
| no answer | treat it as production |

- **Do not infer production from the SID or the hostname** (`PRD`, `PS4`, `P01` are
  conventions, not guarantees).
- Read-only costs the answer nothing: read the code and data, find the cause, **say what
  the fix is**, and deliver it as a proposal that goes through DEV and the transport path.
- The user asks for a write there: say that the kit writes only on DEV, and route the
  change through DEV and the transport path. Never change the tier, the risk or a
  read-only pin to get past the gate, and never write through another tool.
- The system is QA or production but a write was not refused, or the tier says DEV: stop
  writing and tell the user the workspace's tier is wrong and has to be corrected.
- **When SAP itself refuses** (`system not modifiable`, `client is locked`, a request
  type the system won't create): the customer's policy, not a bug. Report it in one line
  and route the change to DEV. No bypass, no retry, no other transport type. The tell
  that it is a real lockdown: reads keep working perfectly throughout.

## Reading and analysis

A read never needs a transport: do not ask for one. Which tool answers which read
question (package, where-used, F3, data, revisions, transport diff, dumps, jobs, spool,
ATC), the read conduct and the four analysis recipes (table profile, as-is process,
impact, Z inventory): read [references/READ_TOOLS.md](references/READ_TOOLS.md) before
an analysis task. Data you SELECT is business data: quote the minimum, prefer counts.

**NTT Studio — dump okuma** (READ_TOOLS.md'deki dump satırının önüne geçer):

| Need | Tool |
|---|---|
| Inside one dump (NTT Studio default): error analysis, source extract, include + line | `adt_dump_detail` (pass the `uri` from `adt_dumps`). Use `adt_dumps(dump=...)` only for a chapter `adt_dump_detail` leaves out (`sections`, `available`): it has no structured include + line, and on QA/PRD any chapter outside its default ones ("Chosen variables", "Contents of system fields", ...) needs the same `GR_PII` approval (enforced in code) -- otherwise `GR_PII` or `withheld` |

## CRITICAL RULES

### 1. NEVER hallucinate connection details

**Verify the connection with `adt_logon` BEFORE any SAP operation, and use ONLY what it
returns** — `url`, `client`, `user`, `tier`. Never invent or reuse a system, client,
user, URL or transport number from memory, examples or previous sessions. (Real
incident: a fabricated system "FID", client "100" and transport number sent work to the
wrong system.) You do not need to open `.conn_adt` for this, and should not: the file
holds the password, and the server has already read it. When in doubt, call
`adt_logon` again.

### 2. Transport discipline — the single source for everything CTS

A "ghost" (*"Generated Request for Change Recording"*) appears when you **change an
object whose transport was already RELEASED**; raw ADT cannot reassign such an object.
The only prevention is workflow: **one open transport, never change released-owned
objects.** Read [references/TRANSPORTS.md](references/TRANSPORTS.md) **before diagnosing
a ghost or a lock conflict, before cleaning up requests, and when a message says "object
already in XXXK9…"** — it has the proof, the S-task check and the cleanup order.

0. **An object that already sits in an open request needs no question** (2026-12-25). The
   source writers (`adt_push`, `adt_edit_source`, `adt_edit_method`, `adt_write_class_include`,
   `adt_write_function_module`) find that request themselves, yours or a colleague's, write in
   your task there and open one if you have none. **Leave `transport` out**; in your plan name
   the request and task per object (`ZCL_X -> DEVK900100 / DEVK900105`) and say that the user can
   name another one. If they do, pass it: it wins. The answers, all with nothing written:
   - `ask_transport`: the object is in no open request, in several, or it could not be read
     (`reason`). Ask **once**: `choices` plus a free entry. Use the same answer for the other
     objects of that package in this job. Never pick, never create one.
   - `locked_in_request`: SAP holds the object in another request than the one named. Say so
     plainly; moving it is the user's (SE03).
   - `ghost_request`: the object sits in a request SAP opened by itself (or its title cannot be
     read). Say so; the user moves it in SE09 and names the request. Never write there yourself.
   - `needs_task`: a colleague's request that only you named, for an object in none. Only if the
     user gave that number, repeat with `add_task=True`.
   - `task_refused`: SAP will not open the task. Report its text; the owner adds the user in SE09.
   - `other_transport_wanted`: the user chose "another request" in AXET Studio. Ask which.
   **A new object** (`adt_create*`, 2026-12-26) goes into the request the user named or pinned. Is
   that a colleague's and you have no task there, the create opens one itself after the yes
   (`needs_task` and `add_task=True` as above; a pinned request needs neither): do not send the
   user to SE09 first, only after `task_refused`. `task_added` in the answer names the task.
   The rules below hold for everything else: new objects, and tools that write no source.
1. **ONE open transport per workstream**, provided/confirmed by the user. **Pin it once
   per session with `adt_set_transport`** — every later `adt_push`/`adt_delete_object`
   defaults to it; a new session re-confirms. With no transport resolvable the push
   REFUSES (`error_type=NoTransportResolved`) with the eligible list — it never
   auto-creates or guesses. `adt_transport_status` shows the pin, its task and objects.
   Push, delete and class-include writes treat an object in a package that takes no request (below) as
   local: no transport, and the pin is not applied to it.
   **The creating tools follow the same chain** (`adt_create`, `adt_create_domain`,
   `adt_create_data_element`, `adt_create_table_type`, `adt_create_cds_view`, ... and
   `adt_message_class` with `action=create`): given `transport` > the pin > in a package SAP
   records changes in, **refused before anything is sent** (`error_type=NoTransportResolved`,
   `gate=transport`). Left to SAP they would open a ghost request of their own. A package that
   takes no request (`$TMP`, any `$...`, or no change recording, `TDEVC-KORRFLAG` blank) is not
   touched; one that records changes takes a request whatever its software component, and one
   without a transport layer takes a local request. When the package cannot be looked up the
   create goes on and its answer carries `transport_check`: check where the object landed.
   So: **pin first (`adt_set_transport`, number confirmed), then create**; pass `transport=`
   on a create whenever you know it, and read E071 right after to see the object landed in it.
   **Writes into an existing object choose the same way** before anything is sent
   (`adt_write_function_module`, `adt_message_class` `action=write`, the rewrite of an existing
   data element or table type, `adt_generate_screen`'s writing modes, `adt_generate_adobe`'s
   other writing modes): local objects take none; else `transport` > the request that already
   holds the object > the pin > refused. A function module, function group, type group or
   service definition in a package that takes no request needs no transport.
2. **When a request has to be chosen: `adt_list_transports` first**, present the **modifiable
   `[D]`** ones, and **ASK which to use** — never pick one yourself. `[R]` = released — NEVER push there.
3. **NEVER auto-create a transport.** `adt_create_transport` runs ONLY after the user
   explicitly approves name/description. *(AI yaratmaz.)*
4. **NEVER reuse a transport from memory or prior context** — re-list and re-confirm. A
   number **CTS reports live for this object right now** is not memory — see rule 5.
5. **On a 409 / lock conflict → diagnose, do not retry** (each blind retry spawns a
   fresh ghost). Run **`adt_transport_check`**, then ONE deliberate call:
   - **held by one of your own requests** → use that one (`transport=<that>`); the pin
     is your intent, the binding is SAP's fact, and the fact wins;
   - **your own TASK under that request** is the same request — accepted; a push never
     adds an object held elsewhere to a second request (`transport_diverged` says where
     it went);
   - **held by someone else** → the source writers write there in a task of yours (rule 0);
     another tool stops, and the user talks to its owner;
   - **a stale ENQUEUE lock** → `adt_clear_lock`, own locks only (foreign: SM12). A CTS
     binding is not cleared by SM12; moving an object between requests is SE03.
6. **Do NOT change released-owned objects.** A change that must go to a new transport is
   reassigned by the user in SE09 (or via the ZIP bridge / SAP-side abapGit).

> **🟢 AUTOMATIC GUARD — `GhostTransportPrevented`.** `adt_push` refuses to upload when
> the lock returns **no CORRNR**, releases the lock and returns before the source PUT.
> To proceed: assign the object in **SE09 → Include Objects** and retry, deliver via the
> ZIP bridge, or — only on systems that never echo CORRNR — `ABAP_ALLOW_NO_CORRNR=true`.

- **Pre-write:** `adt_transport_check` (read-only) when ownership is unclear.
- **S-type child tasks** under your K-type request after a push are NORMAL.
- **`IS_LINK_UP='X'`** in a lock response = a FOREIGN transport; the engine raises
  `SAPLockError`.
- **A released request** stays refused, a colleague's too: no task is opened there.
- **Scatter & cleanup:** `adt_check_scatter` before pushing a fragmented class;
  `adt_remove_from_transport` removes an R3TR entry; `adt_delete_transport` only your
  own, **empty**, double-confirmed request — move/remove the objects first.

### 3. ABAP pitfalls — read before generating code

**Before generating or uploading any ABAP code, read `rules/abap-pitfalls.md` in the
plugin root.** Highlights that cause real failures: class names > 30 chars (SAP hard-
truncates), `;` instead of `.`, `OBLIGATORY` on class methods (selection screens only),
data types that don't exist on the target, `CONDENSE` needing `string`. The file is
updated from real-world failures — always read it fresh.

### 4. ASCII-only in Python `print()` — and NOWHERE else

**Console = ASCII · payload = the user's language.** `print()` output is ASCII-only
(`[OK]`, `[FAIL]`, `[WARNING]`). What you write INTO SAP — descriptions, text elements,
titlebars, message texts, ABAP comments — goes in the **login language with its own
characters** (`İhtiyaç Karşılama Takip Raporu`, never `Ihtiyac Karsilama Takip Raporu`).
Object *names* stay ASCII. The write gate enforces it: with a Turkish login language a
write carrying `Sozlesme`, `Musteri`, `Odeme`… is refused (`turkish_letters_missing`,
the correct spelling in `findings`); a non-Unicode system sets `ADT_TR_LETTERS=off`. Read
[references/WINDOWS_ENCODING.md](references/WINDOWS_ENCODING.md) before writing a script
that prints, or when a text arrives in SAP with broken letters.

### 5. Windows paths

In Python code, always raw strings for Windows paths: `r'C:\Workspace\project'`.

## Zero-shot execution checklist

Before any SAP operation:

1. **`.conn_adt` exists in the project folder** (never in plugin cache) — then
   `adt_logon` to verify. BTP Cloud: `btp_cloud: true` + `success: false`, or a
   `ParseError`/HTML response on any call → SAML cookies needed/expired → run
   `login_saml_sso.py --cwd <PROJECT_DIR>` (see Configuration).
2. **Landscape guard** — compare the connected system against the project brief's
   landscape (see "Project brief first"). Wrong or unknown system → stop and ask.
3. **Writing code?** Read `rules/abap-pitfalls.md` first (Critical Rule 3).
4. **Scope** — work ONLY in the project's development package (from the brief, or ask).
5. **Transport** — an object in an open request: its own, no question. Else
   `adt_list_transports` → ask the user → pin with `adt_set_transport` (Critical Rule 2).
   Reads never need one.
6. **Naming** — every object name from the corporate naming standard (next section);
   from a TS, use its 2.1 Object List names verbatim.
7. **"Already exists"** is success only for this development's own object: the package
   matches and it was made by this work (this session, its transport or its TS). Otherwise
   it is a name collision: write nothing to it, show its package and author
   (`SELECT devclass, author FROM tadir WHERE obj_name = '<NAME>'`), ask. Never delete
   without approval.
8. **No temp files in the user's project directory**; scratch work goes elsewhere.

## Tool palette (write / transport / generators)

Read tools: [references/READ_TOOLS.md](references/READ_TOOLS.md). The rest:

| Purpose | Tool |
|---|---|
| Create class/program/interface/include | `adt_create` |
| Create DDIC types | `adt_create_domain`, `adt_create_data_element`, `adt_create_table_type`, `adt_create_type_group`, `adt_create_lock_object`; a table is `adt_create_ddic_shell` then `adt_push` its source; a function group `adt_create_function_group` |
| Check source BEFORE pushing it (nothing written) | `adt_syntax_check(name, object_type, source_file=…)` — fix what it reports, then push; the object must exist |
| **Change part of a source** (prefer this for any edit of an existing object) | `adt_edit_source(name, object_type, old_string, new_string, transport)` — unique match required, syntax-checked before the write, then pushed and activated; `include=` for a class's test/local include |
| **Rewrite one method / FORM / MODULE** | `adt_edit_method(name, method, body, transport)` — body only (or the whole block); `class_name=` when local classes repeat the name; same check and push as `adt_edit_source` |
| Upload + activate source (atomic) | `adt_push(name, object_type, source_file, transport)` — new objects and full rewrites |
| Class **test classes / local types / RAP behaviour-pool handler** | `adt_write_class_include(name, include, source_file, transport)` — `include` = `testclasses` \| `implementations` \| `definitions` \| `macros`; creates the include if the class has none; class stays inactive until `adt_activate` |
| CDS view / metadata extension / access control / **service definition** | `adt_create_cds_view`, `adt_create_metadata_extension`, `adt_create_access_control`, `adt_create_service_definition` |
| Behaviour definition / service binding | `adt_create_behavior_definition`, `adt_create_service_binding` + `adt_publish_service_binding` |
| Call a Gateway OData service (GET only: `$metadata`, an entity set with `$top`/`$filter`) | `adt_odata(path)` -- path starts `/sap/opu/odata/`; a Fiori RFC/DPC_EXT is checked by abap-code-checker's `odata_contract.py` |
| Activate | `adt_activate` |
| Delete object | `adt_delete_object` (double-confirmed; asks SAP's deletion check first — `adt_deletion_check` on its own changes nothing) |
| Create package | `adt_create_package` |
| List / pre-check / pin / status of transports | `adt_list_transports`, `adt_transport_check`, `adt_set_transport`, `adt_transport_status` |
| Create / delete / detach from transports | `adt_create_transport`, `adt_delete_transport`, `adt_remove_from_transport` (all rule-2-gated) |
| Open a task under an existing request (SE09 "Add User") | `adt_add_transport_task` — "bu request altına bana task aç"; SAP decides if you may |
| Scatter check / stale lock | `adt_check_scatter`, `adt_clear_lock`; a killed engine's session: `adt_leftover_sessions` |
| Dynpro screens / Adobe Forms / message classes | `adt_generate_screen`, `adt_generate_adobe`, `adt_message_class` |
| Text elements (TEXT-001, selection texts, list headings) | `adt_text_elements` (read), `adt_write_text_elements` (merge by key, activates the pool) |
| An object's short description (program title, include, class, FM, DDIC ...) | `adt_set_description` (skips an unchanged text, activates) |

### A class is not one source file

`source/main` is the global class only. Local classes, macros and test classes are
separate includes: read them with `adt_get_source(include="implementations" |
"testclasses" | "definitions" | "macros" | "all")` (a plain read says when main is an
empty shell, as in every RAP behaviour pool `ZBP_*`), write them with
`adt_write_class_include`, then `adt_activate` the class. Never build an include URL.

- **RAP behaviour pool:** `adt_create_behavior_definition` -> `adt_create` + `adt_push`
  the `ZBP_...` shell (`... FOR BEHAVIOR OF <root>`) -> `adt_write_class_include(include=
  "implementations")` with the `LHC_*` handlers -> `adt_activate` the class, then the BDEF.
- **Service:** CDS views -> `adt_create_service_definition` -> `adt_activate(object_type=
  "srvd")` -> `adt_create_service_binding` -> `adt_publish_service_binding`.

Why each of these holds (measured): [references/CLASS_INCLUDES.md](references/CLASS_INCLUDES.md).

**Object types** for `adt_get_source` / `adt_create` / `adt_push`: `class`,
`interface`, `program`, **`include`** (lives at `programs/includes` — passing `program`
for an include 404s), `table`, `structure`, `dataelement`, `domain`, `cds`,
`functiongroup`, … (full map in `object_types.py` and
[references/OBJECT_TYPES.md](references/OBJECT_TYPES.md)). One word, no underscore:
`data_element` and `function_group` are both rejected by `normalize_object_type`.

**Function modules are the exception, and the trap.** An FM has no URI of its own —
ADT addresses it only under its group.

- **Read:** `adt_get_source(name="ZFM", object_type="function", function_group="ZFG")`.
- **Write:** `adt_write_function_module(name=…, function_group=…, source_file=…)`.
  `adt_push` cannot write one and refuses by name. `processing_type="rfc"|"update"` sets what SE37
  calls the processing type (SAP then generates an update module's `Vnn` include).
- **Group includes** (`L<FG>TOP`, `F01`...): `adt_write_function_group_include`; then
  `adt_activate(objects=[group, includes, modules])` with `function_group` on each.
- **Find the group:** `adt_sql("SELECT pname FROM tfdir WHERE funcname = 'ZFM'")` —
  the group is `PNAME` without its leading `SAPL`.
- **Never** target the group's generated include (`L<group>U01`, `L<group>U02`, …).
  Those are SAP's compile-time artefacts. The engine's Z/Y namespace guard rejects
  them before the request leaves the machine, so the refusal looks like SAP's and
  is not — which is what makes it cost an hour.

**Version check:** `ping` returns `version`, `install_path`, `newest_installed` and
flags `stale_process` — if stale, restart the server; never hand-glob the plugin cache.

**No CLI fallback.** The `adt_*` tools — over MCP, or through `adt_call.py` where the
installer's block at the top of this file says so — are the only path to SAP. When the
server is down, fix the server; do not write a script that talks to SAP in its place.
An old doc names a script (`push_object.py`, `run_sql_query.py`, …): read
[references/SCRIPTS_REFERENCE.md](references/SCRIPTS_REFERENCE.md) for the tool that
replaced it. Run directly when needed (not tools): `run_check_logon.py`,
`sap_doctor.py`, `login_saml_sso.py`, `setup_credentials.py`, `sapgui_landscape.py`.

## Configuration (.conn_adt)

`.conn_adt` sits in the **project folder** (`ADT_SAP_URL`, `_USER`, `_PASSWORD`,
`_CLIENT`, `_LANGUAGE`; never committed). On aXet.code the launcher writes it, the
password typed into its window. The full template, switching systems (SAP Logon,
`sapgui_landscape.py`) and BTP Public Cloud: read
[references/CONNECTION_SETUP.md](references/CONNECTION_SETUP.md) before setting up or
changing a connection.

- **Missing/invalid? Write the file — never the credentials.** Ask for URL, client and
  language and run `setup_credentials.py --cwd <project> --set ADT_SAP_URL=... --set
  ADT_SAP_CLIENT=...`: it leaves `ADT_SAP_USER=` / `ADT_SAP_PASSWORD=` **empty**. Ask the
  user to fill those two lines and say when they have, then `adt_logon`. aXet's file tools
  refuse this file; `--set` also changes one setting of it, `--show` prints it without the
  password.
- **Never ask for a password in the conversation, and never accept one offered there**
  (the transcript is stored). Never run `setup_credentials.py --json` with a password;
  the form to hand the user is `setup_credentials.py --cwd <dir>`.
- **Another system:** ask which, and **its tier (DEV/QA/PRD; unsure = PRD)**.
- **`.s4hana.cloud.sap`:** SAML (`login_saml_sso.py`), not Basic Auth; HTTP 406 on a
  transport create there is success. Two identities, filled once at project start:
  `ADT_SAP_USER` is the SAP user ID (`CB...`, never an e-mail), `ADT_SAP_SSO_MAIL` the
  e-mail typed into the sign-in form (never `CB...`). A failed sign-in is not fixed by
  editing `.conn_adt`: check that both are filled, and do not retry blindly (account lock).
- **`adt_logon` answers `saml_expired`:** the SAML cookies are no longer valid. Ask the
  consultant to sign in again (`login_saml_sso.py --cwd <project>`); the running server
  reads the new cookies at its next call. A restart alone does not help.
- **After any edit to `.conn_adt`, the server must be restarted** ("The server" above).

## Database operations & ABAP SQL (`adt_sql`)

Use SQL as a **last resort** — prefer the object-level tools. Results are business
(possibly personal) data: minimum quotes, no bulk dumps.
ABAP SQL is not standard SQL: `ORDER BY col DESCENDING`, `table~column` (tilde), no
`LIMIT` (the `max_rows` parameter, or `UP TO n ROWS`), `'X'`/`' '` for booleans, no `;`.
Example: `adt_sql(query="SELECT COUNT(*) FROM ZSD001_T_LOG", max_rows=1)`. Read
[references/ABAP_SQL_REFERENCE.md](references/ABAP_SQL_REFERENCE.md) before a join, an
aggregate, a subquery or a `CASE`.

Object types the engine handles (classes to RAP service bindings) and their endpoints:
read [references/OBJECT_TYPES.md](references/OBJECT_TYPES.md) when a type is refused or
unknown; [references/RAP_CDS_OBJECTS.md](references/RAP_CDS_OBJECTS.md) before creating
RAP/CDS objects; [references/DDIC_OBJECTS.md](references/DDIC_OBJECTS.md) before
creating DDIC objects.

## Naming conventions — the corporate standard is the ONLY source

Object names are NOT invented here. **Every Z/Y name comes from the NTT DATA/TR naming
standard**, the document `ts-generator` uses: `${CLAUDE_PLUGIN_ROOT}/skills/ts-generator/references/NAMING_STANDARD.md`
(an installed copy: `PLUGIN_ROOT` in the block at the top; a project may replace the `ts-generator`
skill beside this one, and that copy does not carry the file).

- **Parameters come from the project brief** (`CLAUDE.md`): `<Prefix1>` (Z/Y) and
  `<PkgNo>`; the module code comes from the work item. On conflict the brief wins.
- **Working from a TS?** Use the names in its 2.1 Object List verbatim. Never "improve"
  them.
- **If the standard is unreachable:** do NOT improvise — ask the user, or mark the name
  `[teyit gerekli]` and say which formula you could not verify.
- **Two languages, one rule each:** the technical **name** is always **English**
  UPPER_SNAKE, derived from what the object does — never a Turkish or transliterated
  stem, the WRICEF id or the object type. The **description** and every user-visible
  text go in the **login language** (`ADT_SAP_LANGUAGE` in `.conn_adt`; not set and the
  brief does not say: ask), with its
  real letters (`Seçim ekranı`), never ASCII-folded.
- One type prefix per object (`_T_` is ONLY for tables); respect per-type MaxLen (tables
  16, message class 20, …). Legacy `ZAI_*` names in older references are NOT naming
  guidance.

### Before writing anything from a TS: resolve `<ZPKG>` (three questions)

A TS writes `<ZPKG>_P_REQ_SOURCE`: the package is the next free number in the
development system when work starts. **Resolve it once, in this order, before creating
any object:**

| # | Question | How to answer it well |
|---|---|---|
| 1 | **Which module?** | Usually already in the TS / the WRICEF id (`MM019` → `MM`). State what you read and ask only for confirmation. |
| 2 | **Which package?** | **Do not just ask — look.** Read the existing packages for that module (`adt_sql`: `SELECT DEVCLASS FROM TDEVC WHERE DEVCLASS LIKE 'Z<MOD>%'`), then propose the next free number: *"ZMM000-012 var, sıradaki ZMM013 — bunu kullanayım mı?"* Never invent a number without looking, and never reuse the WRICEF number as the package number. |
| 3 | **Which transport request?** | List the user's modifiable requests (`adt_list_transports`) and let them choose. **Never fabricate one** (Critical Rule 2). A new package must be created first, and that needs a request too. |

Then substitute `<ZPKG>` **everywhere** and repeat the resolved value back in one line
before the first write. A TS that carries a concrete package name instead of the
placeholder is suspect: check the number is free before using it. Why the placeholder
exists and the full text of these rules: read
[references/NAMING_AND_ZPKG.md](references/NAMING_AND_ZPKG.md) when a name or a package
is disputed.

## Architectural guidelines

When creating a program (report), **always create a class first** and consume it in
the program: business logic, DB access and calculations in the class; selection
screen, WRITE/output and event handlers in the program.

## Operation notes

**Guardrails (code-enforced).** `guardrails.py` runs BEFORE any HTTP request; violations
return `[BLOCKED]` (`error_type=GuardrailViolation`) without touching SAP:
- **Customer namespace only** — create/push/delete refused for non-`Z`/`Y` objects
  (`/NSP/`-wrapped customer namespaces allowed).
- **`ADT_READONLY=true`** refuses all mutations at call time; for unwriteable *by
  construction* use the `sap-adt-readonly` entrypoint.
- **Naming standard WARNS, does not block.** Every CREATE returns `naming`:
  `{conforms, expected, rule}`; `conforms` is `true` fine, `false` in breach, `null` not
  checked. The object IS created; **`ADT_NAMING=block`** in `.conn_adt` refuses instead.
- **Auth-failure circuit breaker:** after the FIRST authentication failure every SAP
  call latches off (`error_type=AuthLockdown`). `ping`/`adt_doctor` stay usable; fix
  `.conn_adt`, then `adt_logon` (one recovery attempt) or restart the server.
- **Structured errors carry a `hint`** with the concrete recovery recipe — follow it.
- **Work in the project's transported `Z`/`Y` package.** `$TMP` only for a throwaway
  test or when the user asks. A generator skill's bootstrap FM installed once per dev
  system is the deliberate exception: install, continue, name the FM in the report.

**Activation.** `adt_push` auto-activates. Same-user stale locks are auto-cleared;
foreign locks are SM12. DDIC objects: no lock needed — create → activate immediately.
**A lock under your OWN user that will not clear** is a second live session of the same
user: a SAP GUI window in SE38/SE80/SE24/SE11 in *change* mode, or the session of an
engine process that was killed. `adt_clear_lock` cannot release it. Run
`adt_leftover_sessions` once; for a GUI window, the user closes it first. Only then
SM12, filtered by **USER**, never by object name; without SAP GUI, `sap-lock-release`
does that step for your OWN locks.
**Runtime buffer:** activated changes that do not take effect → re-activate via
Eclipse/SE24 or `/$ABAP_BUFFER_RESET`, per app server.

**Push failed?** Do not blind-retry — each retry acquires a new lock and can spawn a new
auto-generated S-task (Critical Rule 2 item 5). What you do next depends on the error:

- **A content error in an object you created in THIS session** (syntax error, a long line
  the engine could not wrap, a type/name mistake, an activation message naming your own code): fix
  the source and push again, at most **twice**, and only if `lock_released` was true and
  `ghost_prevented` was false. Run `adt_syntax_check` between attempts. Never leave an
  object INACTIVE and call the job done: either it is active or the report says exactly
  which message blocks it.
- **Anything else** — lock, transport, ghost, auth, drift, an object you did not create,
  or the third failure: STOP and report; do not retry without explicit confirmation.

**Build what you can, then name the gap.** If one part of a task has no tool, still create
and activate every part that does and end with a list of exactly what is missing and why.
Never refuse the whole task because one piece is unsupported.

**Deletion.** Classes/interfaces/programs need the lock cycle — `adt_delete_object`
handles it. DDIC objects delete without a lock. Tables: use SE11.

| Exception | Meaning / move |
|-----------|----------|
| `SAPConnectionError` | URL/VPN/timeouts — check `.conn_adt`, `adt_doctor` |
| `SAPAuthenticationError` | Bad credentials → the AuthLockdown latch is now on; fix `.conn_adt`, restart or `adt_logon` |
| `SAPLockError` | Transport conflict or user lock — Critical Rule 2 items 4–5; NEVER take the transport number from the error message |
| `SAPTransportError` | `adt_list_transports` + ask |
| `SAPActivationError` | Run `adt_syntax_check` first |

Read [references/OPERATION_NOTES.md](references/OPERATION_NOTES.md) **when a guardrail
verdict, a lock that will not clear or the naming check needs explaining**, and before
reporting a defect in this skill (it has the issue command).

## References

Each section above says when to read its reference. Not named there:
[CLASS_INCLUDES.md](references/CLASS_INCLUDES.md) (before writing a class include, a RAP
pool or a service), [HTTP_TRANSPORT.md](references/HTTP_TRANSPORT.md) (starting the HTTP
server by hand), [WORKFLOWS.md](references/WORKFLOWS.md) and
[SAPCLIENT_API.md](references/SAPCLIENT_API.md) (only when working on the engine itself).
SAP's own ADT documentation: https://api.sap.com/package/SAPDevelopmentToolsForEclipse
