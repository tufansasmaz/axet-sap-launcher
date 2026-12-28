# Connection setup: switching systems, BTP

Moved out of SKILL.md on 2026-11-12 (read when the user switches systems or connects to BTP Public Cloud).

### Build it from SAP Logon instead of asking — `sapgui_landscape.py`

Almost everything `.conn_adt` needs is already on the machine. SAP GUI keeps every
system the consultant can reach in `SAPUILandscape.xml` (`%APPDATA%\SAP\Common\`):
system id, application server, instance number, SAProuter hop, and for WEBGUI/FIORI
entries a real HTTPS URL with the client in the query string. Read it rather than
dictating a URL back to someone reading a screenshot — that is how a client becomes
800 instead of 100.

```bash
py plugins/sap-consultant/skills/sap-adt/scripts/sapgui_landscape.py --list --probe
py plugins/sap-consultant/skills/sap-adt/scripts/sapgui_landscape.py --json   # for you
```

**The flow to run when the user wants to switch systems:**

1. `--list --probe`, and show the table. `--probe` is a bare TCP connect to each
   candidate port — no request, no credentials — and it is what separates a system
   ADT can reach directly from one that needs the RFC bridge. Guessing that from the
   file alone is not possible. The ports are asked all at once (a 73-system list took
   8 s), and `--connect` asks only the chosen system's.
2. **Ask which system.** Offer the numbers from the table; never pick for them.
3. **Ask which tier that system is** — DEV, QA or PRD. This is not optional and not
   inferable: an absent `ADT_SAP_TIER` falls back to the workspace risk in
   `.ntt-profile.yaml` (customer-qa -> QA, customer-production -> PRD) and only then
   reads as **DEV** -- DEV is the only writable tier, so a hand-made folder for a
   production box that inherits a blank tier is writable. `--tier` is
   therefore mandatory whenever the system changes. If the consultant is unsure, PRD.
4. **Ask for a password only if it is a different one.** The script reuses what is in
   `.conn_adt` when the user is unchanged (`--keep-password` forces that). It asks
   for a new one only when `--user` differs or the file has none.
5. Run `--connect <SID> --tier <TIER>`, then `sap_doctor.py`, then **restart the MCP
   server** — it caches one client for its lifetime.

```bash
echo <password> | py .../sapgui_landscape.py --connect ELT --tier DEV --password-stdin
py .../sapgui_landscape.py --connect ELT --tier DEV --keep-password
py .../sapgui_landscape.py --connect ELT --tier DEV --dry-run      # show, write nothing
```

**Never put a password on the command line.** There is deliberately no `--password`
option: an argument lands in the shell history and in the process list of every user
on the machine. `--password-stdin` reads one line from stdin; `ADT_NEW_PASSWORD` is
the non-interactive equivalent. The rule above still holds — you do not ask for a
password in the conversation either; hand the consultant the command to run.

**What it refuses to do, and why each refusal is right:**

| situation | what happens |
|---|---|
| a web entry whose **name** matches a system but whose **host** differs | reported under `[CONFIRM]`, **never selected** — even when its port answers. A chatbot, a portal and an ABAP stack all answer on 443, and a Web Dispatcher that does not route this system answers ADT with `ICMENOSYSTEMFOUND`. Basis confirms it; then pass `--url <origin>` |
| nothing answers on any candidate port | the system is router-only → it writes the **RFC bridge** config (`RFC_ASHOST`, `RFC_SYSNR`, `RFC_SAPROUTER` in `.env`) and points `ADT_SAP_URL` at `http://127.0.0.1:8410`. See [`sap-adt-router-bridge`](../../sap-adt-router-bridge/SKILL.md). The bridge's `selftest` then looks for the system's published web address and switches to it when it proves to be the same system; where none answers the bridge stays and carries SOAP-RFC as well as ADT |
| the entry is a **message server** (port `36NN`) | refused. Group logon is a different connection shape; ask Basis for an application server |
| `.conn_adt` already has `ADT_SAP_TIER`, BTP keys, `NTTH_*` | all preserved. The file is **merged**, not rewritten, and the previous version is kept as `.conn_adt.bak` |

`ADT_CWD` decides which project's `.conn_adt` is written, exactly as it does for the
MCP server. The script writes two local files. For a DEV system reached over HTTP it then
logs on once to read the Fiori Launchpad link (`external_url.py`, one SELECT on
`HTTPURLLOC`) and adds `ADT_FLP_URL` / `ADT_EXTERNAL_URL`; `--no-flp` skips that. A new
connection removes the previous system's address keys.

**The address keys** (`external_url.py --cwd <project>` shows them, `--write` writes them):
`ADT_FLP_URL` is the Fiori Launchpad link, `ADT_EXTERNAL_URL` its origin; `ADT_BRIDGE_URL` is
the router bridge a project left for that address. A skill that needs the launchpad or web
address takes it from these before asking; change `sap-language` in `ADT_FLP_URL` when
another language is needed. The address is the one `HTTPURLLOC` holds -- it matched what
`/n/ui2/flp` opened on two systems, which is not proof that every system reads it.

### BTP Cloud Public Edition (.s4hana.cloud.sap)

Basic Auth is **NOT supported**. Two options:

**A — SAML SSO (Playwright, most compatible):** add
`ADT_SAML_COOKIES_FILE=.saml_cookies.json` to `.conn_adt`, run
`login_saml_sso.py --cwd <PROJECT_DIR>` once (`--headed` for MFA); re-run when the
session expires (~8–12 h).

Two identities (2026-12-10): `ADT_SAP_USER=CB...` is the SAP user ID that ADT calls and
the transport owner check use; `ADT_SAP_SSO_MAIL=name@company.com` is typed into the IdP
form and used nowhere else. Fill both once; `.conn_adt` is never edited before or after a
sign-in. Without `ADT_SAP_SSO_MAIL` the form gets `ADT_SAP_USER` (the old behaviour). The
script prints which value went into the form and warns, before trying, when the two look
swapped (an e-mail in `ADT_SAP_USER`, no `@` in `ADT_SAP_SSO_MAIL`).

**B — OAuth2/IAS (headless, needs the SAP_COM_0901 arrangement):** set
`ADT_IAS_TOKEN_URL`, `ADT_IAS_CLIENT_ID`, `ADT_IAS_CLIENT_SECRET` in `.conn_adt`.

**BTP warnings:**
- `/sap/bc/adt/discovery` returns 200 publicly even without auth — the logon check does
  a second authenticated probe and reports `btp_cloud: true` when SAML is needed.
- `ParseError: not well-formed` = a SAML HTML redirect instead of ADT XML → re-run
  `login_saml_sso.py`.
- Transport creation uses `/sap/bc/adt/cts/transportrequests` with
  `tm:useraction="newrequest"`; **HTTP 406 = SUCCESS**, the number is in the `Location`
  header. The old `/cts/transports` endpoint is not supported there.

---

## Creating `.conn_adt` and the password rule (from SKILL.md)

The file, in the project folder:

```env
ADT_SAP_URL=https://your-sap-server.com:44300
ADT_SAP_USER=YOUR_USERNAME
ADT_SAP_PASSWORD=YOUR_PASSWORD
ADT_SAP_CLIENT=100
ADT_SAP_LANGUAGE=EN
# Optional: ADT_SAP_SSL_VERIFY=false (default for self-signed certs)
# Optional: ADT_TIMEOUT_SHORT=30, ADT_TIMEOUT_DEFAULT=60, ADT_TIMEOUT_LONG=120, ADT_TIMEOUT_ATC=600
# (a request that reached SAP and timed out is never sent again)
```

One `.conn_adt` per project folder supports multi-client setups.

- **Missing/invalid? Write the file — never the credentials.** Ask for URL, client
  and language; none of those is a secret. Then run

  ```bash
  py .../setup_credentials.py --cwd <project> --set ADT_SAP_URL=https://<server>:44300 --set ADT_SAP_CLIENT=100 --set ADT_SAP_LANGUAGE=TR
  ```

  It creates the file with `ADT_SAP_USER=` / `ADT_SAP_PASSWORD=` left **empty**; ask the user
  to fill those two lines in the file and say when they have. Verify with `adt_logon`.
  On aXet.code the file tools refuse `.conn_adt` (it is in `.axetcode-denylist`, since
  2026-12-22): `--set` changes one setting of an existing file, `--show` prints the address,
  user, client, language and tier, never the password. It refuses a password, a changed tier
  and another address; those are the person's, in the launcher's Project Settings.

  **Never ask for a password in the conversation, and never accept one offered
  there.** The transcript is stored; on a customer system that is the consultant's
  real SAP account, and it is out of your hands the moment it is typed. This holds
  however convenient the alternative looks — including
  `setup_credentials.py --json '{"password": …}'`, whose help text says *"for LLM
  agent usage"* and which additionally puts the value in the machine's process
  list. **That mode is for a human at a terminal, not for you**; the interactive
  form (`setup_credentials.py --cwd <dir>`, no flags) is the one to hand them,
  because the password goes into a prompt you never see.
