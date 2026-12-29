/**
 * save_guard.js — a WebGUI or Fiori walkthrough saves nothing unless it says "allowSave": true.
 *
 * sapgui_drive.py and desktop_drive.py have refused a save without it since 2026-12-10; capture.js
 * did not, and a "try without saving" in SM30 wrote wrong rows to a customer DEV (2026-12-26: the
 * client records nothing, so no request popup came to stop it). The key is set only after the
 * person's yes in chat for that very save, never for a rehearsal.
 *
 * Two looks: the steps as written, before the browser opens (saveStep), and what a click by
 * text, position or selector is about to hit, on the page itself (refuseSaveClick).
 *
 * Posting and reversing are saves too (2026-12-26, review of PR 105): "Mal çıkışını kaydet", "Post",
 * "Deftere naklet", "Ters kayıt" wrote a document although no save button was named.
 */

// NTT Studio: kaydetme bu dağıtımda kapalı. "allowSave" yok sayılır; kaydeden, deftere
// nakleden ya da ters kayıt yapan her adım, hangi sistem olursa olsun, reddedilir
// (SAP'a yazan her şey NTT Studio'nun onay penceresinden geçer; bu sürücülerde o yok).
const NTT_STUDIO_SAVE_LOCKED = true;
const allowsSave = (cfg) => !NTT_STUDIO_SAVE_LOCKED && cfg.allowSave === true;

// Lower case, one letter for I / İ / ı / i. Whole words, wherever they stand: Turkish puts the verb last.
const plain = (t) => String(t).replace(/[İIı]/g, 'i').toLowerCase();
const word = (w) => new RegExp(`(?<![\\p{L}\\p{N}])(?:${w})(?![\\p{L}\\p{N}])`, 'u');
const SAVES = word('kaydet|sakla|save|sichern|speichern'                      // not "Kaydetmeden çık", "Saved searches"
  + '|deftere naklet|muhasebeleştir|muhasebeye aktar|post(?! (?:code|office))|release to accounting|buchen|verbuchen'
  + '|ters kaydet|stornola|reverse|stornieren');
// Nouns: a button of their own, but also the start of a field's name ("Ters kayıt nedeni", "Reversal date").
const SAVE_NOUN = /^\s*(?:ters kay[iı]t|deftere nakil|muhasebe kaydi|storno|reversal|posting|buchung)\s*(?:yap|et|oluştur|\(.*\)|\.{3}|…)?\s*$/u;
// Cancelling a document is a posting; cancelling the change, the job or the dialog is not. A bare "İptal" / "Cancel" leaves a screen.
const CANCELS = word('iptal et|cancel (?:the )?(?:(?:billing|material|accounting|sales) )?(?:document|invoice|delivery|order|goods (?:issue|receipt|movement)|posting)');
const NOT_CANCELLING = /(?<!\p{L})(?:değişiklik|işlem|seçim|arama|düzenleme)\p{L}* iptal et/u;
const NOT_SAVING = word("don['’]?t|do not|not|without|nicht|ohne");             // "Don't save", "Nicht sichern"
/** Does a button with this text save, post or reverse? */
function savesText(t) {
  const s = plain(t);
  return (SAVES.test(s) && !NOT_SAVING.test(s)) || SAVE_NOUN.test(s) || (CANCELS.test(s) && !NOT_CANCELLING.test(s));
}
const SAVE_KEY = /^(?:(?:control|ctrl|controlormeta|meta)\+s|f11)$/i;
const SAVE_OKCODE = /^\s*(?:=\s*(?:SAVE|SICH|BUCH|BU|WABU(?:_T)?)|\/11)\s*$/i;              // as typed into the command field
const SELECTOR_TEXT = /(?:title|aria-label|has-text|text|value)[^\])]{0,6}["'(=]\s*([^"'\])]+)/gi;
const savesSelector = (s) => /btn\[11\]/i.test(s) || [...s.matchAll(SELECTOR_TEXT)].some((m) => savesText(m[1]));
const SAVE_CONTROL = /(?:^|[^a-z])(?:btn)?save$|StandardAction::Save/i;    // a UI5 control id
const ROW_SCREENS = /^\s*\/?n?(SM30|SM31|SM34|SE16N?|SE17)\b/i;

/** Why this step saves, or '' when nothing in it says so. */
function saveStep(step) {
  if (!step || typeof step !== 'object') return '';
  if (step.save) return 'the step is marked "save": true';
  const text = (v) => String(v === undefined || v === null ? '' : v);
  const trigger = step.trigger || {};
  for (const key of [step.action === 'press' ? step.key : '', trigger.key]) {
    if (SAVE_KEY.test(text(key).replace(/\s/g, ''))) return `the key ${key} saves`;
  }
  if (step.action === 'type' && SAVE_OKCODE.test(text(step.text))) return `the command ${text(step.text).trim()} saves`;
  if (step.action === 'clickText' && savesText(text(step.text))) return `"${step.text}" saves or posts`;
  if (savesSelector(text(step.selector)) && /^click/.test(text(step.action))) return `${step.selector} is a save button`;
  if (step.control && /^(press|click)Control$/.test(text(step.action))) {
    const p = step.control.properties || {};
    if (savesText(text(p.text)) || savesText(text(p.tooltip)) || SAVE_CONTROL.test(text(step.control.id))) {
      return 'the control is a save button';
    }
  }
  return '';
}

function message(i, why, cfg) {
  const rows = ROW_SCREENS.test(String(cfg.transaction || ''))
    ? ' Table rows are not typed on this screen at all: sap-tcode-tmg-gen\'s table_rows.py writes them, checked, and puts them on the request.'
    : '';
  return `step ${i}: ${why}. Nothing was sent. NTT Studio: saving is switched off in these drivers (allowSave is ignored); leave the step out and let the consultant save it in SAP.${rows}`;
}

/** Before the browser opens: the first step that saves without a yes, as a message, or ''. */
function checkSaves(cfg) {
  if (allowsSave(cfg)) return '';
  for (const [i, step] of (cfg.steps || []).entries()) {
    const why = saveStep(step);
    if (why) return message(i, why, cfg);
  }
  return '';
}

/** Is this what a save button calls itself? Texts and ids of the element and its closest button. */
function saysSave(names) {
  return (names || []).some((n) => savesText(n) || /btn\[11\]/i.test(n) || SAVE_CONTROL.test(n));
}

/** In the page: what an element (and the button around it) is called. Never a field's value. */
function namesOf(el) {
  const out = [];
  const button = el.closest && el.closest('button, a, [role="button"], [id*="btn["], [title], [aria-label]');
  for (const e of new Set([el, button])) {
    if (!e) continue;
    for (const a of ['title', 'aria-label', 'id']) { const v = e.getAttribute && e.getAttribute(a); if (v) out.push(v.trim()); }
    const t = (e.innerText || '').trim();
    if (t && t.length <= 40) out.push(t);
  }
  return out;
}

/** Throws when the coming click would hit a save button. `target`: {locator} or {x, y}. */
async function refuseSaveClick(page, cfg, i, target) {
  if (allowsSave(cfg)) return;
  let handle = null;
  if (target.locator) {
    handle = await target.locator.elementHandle({ timeout: 5000 }).catch(() => null);
  } else {
    // Into the frame under the point: WebGUI draws its screen in an iframe.
    let frame = page.mainFrame(); let { x, y } = target;
    for (let depth = 0; depth < 5; depth++) {
      const h = await frame.evaluateHandle(([px, py]) => document.elementFromPoint(px, py), [x, y]).catch(() => null);
      handle = h && h.asElement();
      const inner = handle && await handle.contentFrame().catch(() => null);
      if (!inner) break;
      const box = await handle.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.x + el.clientLeft, y: r.y + el.clientTop }; });
      x -= box.x; y -= box.y; frame = inner;
    }
  }
  const names = handle ? await handle.evaluate(namesOf).catch(() => []) : [];
  if (saysSave(names)) throw new Error(`[REFUSED] ${message(i, 'the click would hit a button that saves or posts', cfg)}`);
}

module.exports = { checkSaves, saveStep, saysSave, refuseSaveClick };
