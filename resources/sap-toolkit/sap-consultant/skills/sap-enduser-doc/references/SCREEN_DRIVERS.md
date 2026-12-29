# The way to the SAP screen: screen_route.py and its drivers

Read by `sap-enduser-doc` (Phase 4), `process-test` (step 3) and `abap-unit-test` (step 5)
before anything opens a screen, and for a bare "go into screen X" (section 5). Plan: `docs/specs/2026-12-10-screen-drivers/PLAN.md` in the kit.

## 1. Ask the route first

```bash
py <skills>/sap-enduser-doc/scripts/screen_route.py --cwd <project folder>
```

One JSON answer. `driver` is the way to use; `tried` says why the ones before it failed.
`web_url` is `capture.js`'s `baseUrl`, port included: never the host alone.

| `driver` | Then |
|---|---|
| `webgui` | `capture.js`, as the skill describes. Fiori apps go only this way |
| `sapgui-scripting` | `sapgui_drive.py` (section 3) |
| `desktop` | `desktop_drive.py` (section 4) |
| `null` (exit 3) | Stop. List each driver with its `reason` and what opens it (below). Nothing else drives the screen |

When the answer is not the first in `order`, say it in one line before the run:
"WebGUI'ye ulaşılamadı (<reason>); SAP GUI scripting ile devam ediyorum." Never pick a
driver yourself, never skip the route, never use a browser tool the host offers.

What opens a driver, for the stop message:

| Driver | Opens when |
|---|---|
| `webgui` | Node and capture.js's packages are on the machine, and the system's HTTP(S) port answers (Basis opens it, or `.conn_adt` gets `ADT_EXTERNAL_URL`) |
| `sapgui-scripting` | SAP GUI is logged on to the project's system and client; scripting is on (server `sapgui/user_scripting`, and in SAP GUI options); pywin32 is installed |
| `desktop` | The brief lists `desktop`, the system is DEV, SAP GUI and pywin32 are on the machine |

The order is the project's: the brief's `screen_drivers:` (or its `systems` entry), else
`[webgui, sapgui-scripting]`. A consultant who wants another order asks the kit team to
change the brief; it is not changed per run.

## 2. The same output, whichever driver

Both drivers write into the shots folder: `<name>.png` (and `review/<name>.png`, the only copy
you look at: long side ≤ 1500 px), `markers.json`, `verifications.json`
(`readMessage` / `readScreen`), `<name>.txt` for `readScreen`, and `run.json` with the driver.
The document and the test report read these files and do not care which driver ran.

`capture.js` keeps the same rule for saving as the other two since 2026-12-26 (`save_guard.js`): refused
without `"allowSave": true`. Table rows are not typed into SM30 at all: `sap-tcode-tmg-gen`'s `table_rows.py`.

## 3. sapgui_drive.py

```bash
py <skills>/sap-enduser-doc/scripts/sapgui_drive.py run work/<task>/walkthrough-gui.json work/<task>/shots/ --system <SID> --client <client> --host <host>
```

`--system`, `--client` and `--host` are the route's `system`, `client` and `host` (the host is
used only when the system id is not known: the SAP GUI session's server must then carry it). The walkthrough is its own
file (field ids differ from WebGUI's):

```json
{ "transaction": "SA38", "allowSave": false,
  "steps": [
    { "action": "dumpInputs", "name": "inputs-01" },
    { "action": "set", "id": "wnd[0]/usr/ctxtP_VBELN", "text": "4711" },
    { "action": "key", "key": "F8" },
    { "action": "mark", "id": "wnd[0]/usr/ctxtP_VBELN", "label": 1, "shot": "step-01" },
    { "action": "readMessage", "name": "after-run" },
    { "action": "readScreen", "name": "result" },
    { "action": "screenshot", "name": "step-01" } ] }
```

- Field ids come from a `dumpInputs` step (one short run first), never guessed.
- Keys: `Enter`, `F1`..`F12`, `Shift+F1`.., `Ctrl+F1`.., `PageUp`, `PageDown`.
- `press` a button by id; `set` a field; `wait` in ms.
- It opens its own mode and closes it at the end; the person's open screen is not touched.
- It refuses before sending anything when no SAP GUI session is on the project's system
  and client (exit 3, `[REFUSED]`).
- **Saving:** `Ctrl+S`, `F11`, the save button, a save code in the command field (`/11`, `=SAVE`,
  `=SICH`, `=BU`) and a step marked `"save": true` are refused
  unless the walkthrough has `"allowSave": true`. Set it only after the consultant's yes in
  chat for that document, exactly as the skill's rule for saving says.
- Exit 1: a step failed; `review/FAILED-step-<n>.png` shows where. Stop and report, no retry loop.
- **Files** (an Excel upload): `{ "action": "file", "id": "wnd[0]/usr/ctxtP_FILE", "path":
  "work/<task>/upload/po.xlsx" }` puts the full path into the field; then F8, and `GUI_UPLOAD`
  reads it with no dialog. Never press F4 on a file field here: that is the operating system's
  dialog, which scripting cannot reach. A file SAP writes: `"direction": "download"` (it need
  not exist yet). Both must lie under the project's `work/` or `test-data/` (refused before
  SAP GUI is touched, exit 3) and are listed in `run.json` `transfers`.
- The first read or write of a file may bring up SAP GUI's own security popup ("SAP GUI
  Security": allow access to the file). It is not part of the session and scripting cannot
  answer it: the consultant answers it once (Allow, "remember" for that folder), then the run
  goes on. Say so before the run.
- **Scripting off on the server** (`sapgui/user_scripting`, as on the 2026-12-12 system): this
  route is closed; WebGUI's `upload` step is the way (`webgui-capture.md`, "Files"). Opening
  scripting is Basis's call (RZ11 `sapgui/user_scripting = TRUE`, and the user's SAP GUI options).

Numbered callouts: `node scripts/annotate.js <shots>` reads the same `markers.json`. Without
Node the guide goes without callouts and says so in one line.

## 4. desktop_drive.py (mouse and keyboard)

It moves the person's own mouse and types on their keyboard. Three calls, in order:

1. **Ask first**, one sentence: "SAP GUI'de yeni bir pencere açıp yaklaşık N saniye fare ve
   klavyeyi kullanacağım; bu sürede dokunmayın. Başlayayım mı?" N is what `run` prints
   without `--consent` (exit 4). Nothing moves before the yes.
2. `py <skills>/sap-enduser-doc/scripts/desktop_drive.py open --cwd <project> --system <SID> --client <client> --transaction <TCODE> --state work/<task>/desktop-session.json`
   opens a NEW SAP GUI window (SAP's `sapshcut.exe`). SAP GUI first asks to allow the
   connection ("SAP GUI güvenliği"): the person clicks İzin ver, without "Kararımı hatırla".
   If a logon screen follows, the person signs in there; never type or ask for a password.
   Wait for "girdim" before `run`; `run` refuses a window still at the logon screen. Add `--entry "<SAP Logon entry>"`
   when SAP Logon has more than one entry for the system.
3. `py <skills>/sap-enduser-doc/scripts/desktop_drive.py run work/<task>/walkthrough-desk.json work/<task>/shots/ --cwd <project> --state work/<task>/desktop-session.json --consent`

The walkthrough is built in rounds: take a `screenshot`, look at its review copy
(`shots/review/<name>.png`, never the original), then give the next steps with coordinates read
on THAT picture (`"on": "<its name>"`):

```json
{ "allowSave": false, "steps": [
    { "action": "screenshot", "name": "s01" },
    { "action": "click", "x": 230, "y": 250, "on": "s01" },
    { "action": "type", "text": "MARA" },
    { "action": "key", "key": "Enter" },
    { "action": "okcode", "value": "/nSE16" },
    { "action": "mark", "x": 160, "y": 238, "width": 300, "height": 24, "label": 1, "on": "s01" } ] }
```

- Coordinates are pixels of the review copy; the driver converts them to the screen and to the
  original. Never scale them yourself.
- It drives only the window `open` started, and stops the moment another window comes to the
  front ("[STOPPED]", exit 1): say so and ask before running again.
- Saving (`Ctrl+S`, `F11`, an OK-code such as `=SAVE`, a step marked `"save": true`) needs
  `"allowSave": true`, set only after the yes for that document.
- DEV only, whatever the brief says.
- Values are read from the pictures (`run.json` `"values_from": "image"`): the test report and
  the guide say "ekran görüntüsünden okundu" for each one.

## 5. "Go into screen X", with no document and no test

"VA03'e gir", "SM37'yi aç, şu işe bak": the same order as everywhere else, never SAP GUI
scripting first because it is at hand (2026-12-25).

1. Production (`adt_logon` → `tier` `PRD`) is not opened this way. An undeclared tier is settled
   as the skills settle it.
2. Section 1: the route. A Fiori app goes only by `webgui`.
3. A walkthrough with what was asked and nothing more, in `work/ekran/<TCODE>/`:

```json
{ "baseUrl": "<the route's web_url>", "client": "100", "language": "TR", "transaction": "VA03",
  "headed": true, "keepOpenMs": 30000,
  "steps": [ {"action": "wait", "ms": 4000}, {"action": "dumpInputs", "name": "alanlar"},
             {"action": "screenshot", "name": "ekran"}, {"action": "readScreen", "name": "ekran"} ] }
```

   `node <skills>/sap-enduser-doc/scripts/capture.js <walkthrough> work/ekran/<TCODE>/shots`;
   on `sapgui-scripting` the same steps in `walkthrough-gui.json` (section 3).
4. Say what the screen shows, from `readScreen` and the picture in `shots/review/`. Going further (a value,
   F8) is a new run with those steps added; field ids come from `alanlar`.
5. Nothing is saved. A step that would save follows the rule of `process-test`: rehearse, name
   the document in chat, save only after a yes.

No document questions and no report file: the answer is in chat.
