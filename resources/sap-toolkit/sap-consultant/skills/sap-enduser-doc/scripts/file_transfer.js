/**
 * file_transfer.js — the `upload` and `download` steps of capture.js (2026-12-12).
 *
 * A Z "PO Excel upload" program worked in SAP GUI by hand and failed when the agent drove
 * it in WebGUI: a browser cannot read a path typed into a field, the WebGUI upload asks
 * for the file through the browser's own file input, and capture.js had no step for it.
 * So the run stopped at the upload and nobody was told a file was needed.
 *
 * Both steps run WITHOUT an operating-system dialog: Playwright intercepts the file
 * chooser (a page that has a 'filechooser' listener never shows the native one) and a
 * download is taken from the 'download' event. The person is asked for nothing.
 *
 * The rules are in code, checked before the browser opens:
 *  - An uploaded file must be a regular file inside <project>/work/ or <project>/test-data/
 *    (after resolving links and '..'). No other file on the machine is ever sent to SAP.
 *  - A download lands in <shots>/downloads/ under a cleaned name, never anywhere else.
 *  - Both are recorded (name, size, sha256) for the document and run.json.
 *
 * Kept apart from capture.js so the path rules can be tested without Playwright.
 */

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const ALLOWED_DIRS = ['work', 'test-data'];
const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;
const DEFAULT_TIMEOUT_MS = 30000;
// No button is clicked after the file is given unless the step names it ("confirm"): on NS4
// the popup's Tamam comes BEFORE the chooser (it is part of the trigger), and a guessed
// "Tamam" after it could press something else on the screen.
// Exit code of a file step the page offers no way to fill: the person picks the file.
const EXIT_FILE_BY_HAND = 5;

class TransferRefused extends Error {}

/** The project folder a walkthrough belongs to: the parent of the nearest `work` folder
 *  above it (work/<task>/walkthrough.json), else the current folder. */
function projectRoot(walkthroughPath, cwd = process.cwd()) {
  let dir = path.dirname(realOrResolved(walkthroughPath));
  for (let i = 0; i < 12; i++) {
    if (path.basename(dir).toLowerCase() === 'work') return path.dirname(dir);
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return path.resolve(cwd);
}

function isInside(child, parent) {
  const rel = path.relative(parent, child);
  return !!rel && rel !== '..' && !rel.startsWith('..' + path.sep) && !path.isAbsolute(rel);
}

function realOrResolved(p) {
  try { return fs.realpathSync(p); } catch (_) { return path.resolve(p); }
}

/** The absolute path of a file the walkthrough wants uploaded, or a TransferRefused
 *  saying why not. A relative path is read from the project folder. */
function uploadPath(file, root) {
  if (!file || typeof file !== 'string') throw new TransferRefused('an upload step needs "file"');
  const abs = path.resolve(root, file);
  if (!fs.existsSync(abs)) throw new TransferRefused(`the file to upload does not exist: ${file}`);
  const real = realOrResolved(abs);
  const realRoot = realOrResolved(root);
  const allowed = ALLOWED_DIRS.map(d => path.join(realRoot, d));
  if (!allowed.some(d => isInside(real, d))) {
    throw new TransferRefused(`only files under ${ALLOWED_DIRS.map(d => d + '/').join(' or ')} of the project ` +
      `are uploaded; ${file} is outside them. Put a test file there (no real customer or personal data).`);
  }
  const st = fs.statSync(real);
  if (!st.isFile()) throw new TransferRefused(`not a file: ${file}`);
  if (st.size > MAX_UPLOAD_BYTES) throw new TransferRefused(`${file} is larger than ${MAX_UPLOAD_BYTES} bytes`);
  return real;
}

/** A download's file name, cleaned of folders and characters Windows refuses. */
function safeFileName(name, fallback = 'download') {
  // Both separators, whatever the OS: a name from Windows SAP may carry backslashes on Linux too.
  let base = String(name || '').split(/[\\/]/).pop().replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').replace(/^[. ]+|[. ]+$/g, '');
  base = base || fallback;
  if (/^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$/i.test(base)) base = `_${base}`; // Windows device names
  if (base.length > 120) {
    const ext = path.extname(base).slice(0, 16);
    base = base.slice(0, 120 - ext.length) + ext;
  }
  return base;
}

/** <dir>/<name>, or <name>-2, -3 ... when a file of that name is already there. */
function freeName(dir, name) {
  const ext = path.extname(name);
  const stem = name.slice(0, name.length - ext.length);
  let target = path.join(dir, name);
  for (let n = 2; fs.existsSync(target); n++) target = path.join(dir, `${stem}-${n}${ext}`);
  return target;
}

function downloadsDir(outDir) {
  return path.join(outDir, 'downloads');
}

/** Every upload step resolved and checked before the browser opens, so a refused file
 *  costs no logon. Returns a map step index -> absolute path. */
function checkTransfers(steps, root) {
  const files = {};
  (steps || []).forEach((st, i) => {
    if (st && st.action === 'upload') files[i] = uploadPath(st.file, root);
  });
  return files;
}

function describeFile(abs, root) {
  const buf = fs.readFileSync(abs);
  return {
    file: path.relative(root, abs).split(path.sep).join('/'),
    bytes: buf.length,
    sha256: crypto.createHash('sha256').update(buf).digest('hex'),
  };
}

// --- the steps (need a Playwright page) --------------------------------------------

/** Runs the step's trigger: the key, click or text that opens the upload/download, or a
 *  list of them in order (NS4's WebGUI: F4 opens "Dosya yukarı yükleme", its Tamam opens the
 *  file chooser). No trigger is fine when an earlier step already opened it. */
async function runTrigger(page, frame, trigger) {
  if (!trigger) return;
  if (Array.isArray(trigger)) {
    for (const t of trigger) {
      await runTrigger(page, frame, t);
      await page.waitForTimeout(t.settleMs || 800);
    }
    return;
  }
  if (trigger.key) await page.keyboard.press(trigger.key);
  else if (trigger.selector) await frame.locator(trigger.selector).first().click({ force: true });
  else if (trigger.text) await frame.getByText(trigger.text, { exact: trigger.exact !== false }).first().click({ force: true });
  else if (Number.isFinite(trigger.x) && Number.isFinite(trigger.y)) {
    await page.mouse.click(trigger.x, trigger.y, { clickCount: trigger.double ? 2 : 1, delay: 60 });
  } else throw new Error(`a trigger needs key, selector, text or x/y: ${JSON.stringify(trigger)}`);
}

/** The first VISIBLE <input type=file> in any frame of the page. A hidden one is what a
 *  page clicks to open its chooser (NS4's Tamam); that path goes through the chooser. */
async function findFileInput(page) {
  for (const fr of page.frames()) {
    const loc = fr.locator('input[type="file"]:visible');
    if (await loc.count().catch(() => 0)) return { frame: fr, input: loc.first() };
  }
  return null;
}

async function clickConfirm(frame, texts) {
  for (const t of texts) {
    const loc = frame.getByRole('button', { name: t, exact: true })
      .or(frame.locator(`input[type="button"][value="${t}"], input[type="submit"][value="${t}"]`))
      .or(frame.getByText(t, { exact: true }));
    const el = loc.first();
    if (await el.isVisible({ timeout: 300 }).catch(() => false)) {
      await el.click({ force: true });
      return t;
    }
  }
  return null;
}

/** The named button in the given frame first, then in every frame of the page. */
async function clickConfirmAnywhere(page, first, texts) {
  for (const fr of [first, ...page.frames()].filter(Boolean)) {
    const clicked = await clickConfirm(fr, texts);
    if (clicked) return clicked;
  }
  return null;
}

/** Every file chooser of every page in the context, the popups a run opens included, goes
 *  through here. With a listener on a page Playwright opens no OS dialog for it. A chooser
 *  that comes while an upload step waits answers that step; any other sets `stray`, and
 *  capture.js stops the run there (the screen wants a file the walkthrough does not give). */
function chooserHub(context) {
  const hub = { stray: false, waiter: null };
  const onChooser = (c) => {
    if (hub.waiter) {
      const w = hub.waiter;
      hub.waiter = null;
      w(c);
    } else hub.stray = true;
  };
  const hook = (p) => p.on('filechooser', onChooser);
  context.pages().forEach(hook);
  context.on('page', hook);
  /** Resolves with the next chooser, or null when cancelled or after `timeout` ms. */
  hub.next = (timeout) => new Promise((resolve) => {
    const timer = setTimeout(() => { hub.waiter = null; resolve(null); }, timeout);
    hub.waiter = (c) => { clearTimeout(timer); resolve(c); };
    hub.cancel = () => { clearTimeout(timer); hub.waiter = null; resolve(null); };
  });
  hub.cancel = () => {};
  return hub;
}

// A chooser normally comes at once; a visible input is filled only after this long without one.
const CHOOSER_FIRST_MS = 1500;

/** Gives the page the file, through the file chooser it opens (at any time before the
 *  timeout) or a visible file input it shows. Returns a record for verifications/run.json,
 *  or throws a TransferRefused with `byHand` set when the page offers neither. */
async function upload(page, step, abs, root, frame, hub) {
  const timeout = step.timeoutMs || DEFAULT_TIMEOUT_MS;
  let chooser = null;
  const pending = hub.next(timeout).then(c => { chooser = c; });
  const started = Date.now();
  let how = null;
  let where = null;
  try {
    await runTrigger(page, frame, step.trigger);
    while (!how && Date.now() - started < timeout) {
      if (chooser) {
        await chooser.setFiles(abs);
        how = 'filechooser';
        where = await chooser.element().ownerFrame().catch(() => null);
        break;
      }
      const found = Date.now() - started >= CHOOSER_FIRST_MS ? await findFileInput(page) : null;
      if (found) {
        await found.input.setInputFiles(abs);
        how = 'file-input';
        where = found.frame;
        break;
      }
      await Promise.race([pending, page.waitForTimeout(250)]);
    }
  } finally {
    hub.cancel();
  }
  if (!how) {
    const err = new TransferRefused(`the screen offered no file chooser or file input within ${timeout} ms`);
    err.byHand = true;
    throw err;
  }
  await page.waitForTimeout(step.settleMs || 800);
  const clicked = step.confirm ? await clickConfirmAnywhere(page, where || frame, [].concat(step.confirm)) : null;
  if (step.confirm && !clicked) throw new Error(`the upload popup has no button named ${JSON.stringify(step.confirm)}`);
  await page.waitForTimeout(step.afterMs || 1500);
  return { kind: 'upload', how, confirmed: clicked, ...describeFile(abs, root) };
}

/** Waits for a download on any page of the context (WebGUI may open it in a new window). */
function nextDownload(context, timeout) {
  return new Promise((resolve, reject) => {
    const pages = new Set();
    const done = (fn, v) => {
      clearTimeout(timer);
      context.off('page', hook);
      for (const p of pages) p.off('download', onDl);
      fn(v);
    };
    const onDl = d => done(resolve, d);
    const hook = p => { pages.add(p); p.on('download', onDl); };
    const timer = setTimeout(() => done(reject, new Error(`no download started within ${timeout} ms`)), timeout);
    context.pages().forEach(hook);
    context.on('page', hook);
  });
}

/** Runs the trigger, saves the file SAP sends into <outDir>/downloads/, returns its record. */
async function download(page, step, outDir, root, frame) {
  const timeout = step.timeoutMs || DEFAULT_TIMEOUT_MS;
  const pending = nextDownload(page.context(), timeout);
  pending.catch(() => {}); // a trigger that throws must not leave an unhandled rejection behind
  await runTrigger(page, frame, step.trigger);
  if (step.confirm) {
    await page.waitForTimeout(step.settleMs || 800);
    const clicked = await clickConfirmAnywhere(page, frame, [].concat(step.confirm));
    if (!clicked) throw new Error(`no button named ${JSON.stringify(step.confirm)} to start the download`);
  }
  const dl = await pending;
  const dir = downloadsDir(outDir);
  fs.mkdirSync(dir, { recursive: true });
  const target = freeName(dir, safeFileName(step.saveAs || dl.suggestedFilename()));
  if (!isInside(path.resolve(target), path.resolve(dir))) throw new TransferRefused(`refused download name ${target}`);
  await dl.saveAs(target);
  const failure = await dl.failure();
  if (failure) throw new Error(`the download failed: ${failure}`);
  return { kind: 'download', suggested: dl.suggestedFilename(), ...describeFile(target, root) };
}

/** run.json for a WebGUI/Fiori run: the driver, its exit and the files that went in and out. */
function writeRun(outDir, fiori, transfers, exit, extra = {}) {
  fs.writeFileSync(path.join(outDir, 'run.json'), JSON.stringify(
    { driver: 'webgui', ui: fiori ? 'fiori' : 'webgui', exit, transfers, ...extra }, null, 2));
}

/** A file step the page offers no way to fill: recorded in run.json, and the one line the
 *  agent passes on -- which file to pick, at which step. Never a silent stop. */
function fileByHand(outDir, fiori, transfers, i, step, err) {
  writeRun(outDir, fiori, transfers, EXIT_FILE_BY_HAND,
    { fileByHand: { step: i, action: step.action, file: step.file || null, reason: err.message } });
  return `[FILE-BY-HAND] step ${i}: ${err.message}. The person picks ` +
    `${step.file ? `"${step.file}"` : 'the file'} at this step (FILE-step-${i}.png shows where).`;
}

module.exports = {
  writeRun, fileByHand,
  ALLOWED_DIRS, EXIT_FILE_BY_HAND, MAX_UPLOAD_BYTES, TransferRefused,
  projectRoot, uploadPath, safeFileName, freeName, downloadsDir, checkTransfers, describeFile,
  chooserHub, upload, download,
};
