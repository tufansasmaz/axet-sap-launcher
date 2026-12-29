#!/usr/bin/env node
/**
 * review.js — Review copies of screenshots: the only pictures the agent looks at.
 *
 * Usage:
 *   node scripts/review.js work/<task>/shots/
 *
 * The originals stay untouched for the Word document (2x, print quality). Beside them,
 * <shots>/review/<name>.png (or .jpg when that is much smaller), long side at most 1500 px.
 * Why (2026-12-18): an agent viewed a 2880 px original and the session died for good —
 * 400 "image dimensions exceed max allowed size for many-image requests: 3000 pixels",
 * resent with the whole history on every retry.
 *
 * capture.js runs this after every run (a failed one too) and annotate.js after drawing, so
 * a re-capture always refreshes its copy. Every copy is rewritten each time: cheap, and no
 * stale picture survives.
 *
 * A very tall page (a fullPage shot of a long list) is NOT squeezed to 1500 px high — the
 * text would be unreadable. It is fitted to 1500 px wide and cut into parts top to bottom,
 * <name>-p1.png, -p2.png ... (60 px overlap, at most 8 parts; the rest is reported, not
 * written). *.full.png (a debugging page) gets no copy: it is never viewed.
 */

const fs = require('fs');
const path = require('path');

const MAX_SIDE = 1500;
const TALL_RATIO = 1.6;   // taller than this, fitting inside would leave it under ~940 px wide
const OVERLAP = 60;
const MAX_PARTS = 8;

/** The review size of a picture that is fitted, never cut. Same rounding as review_copy.py. */
function fit(w, h, max = MAX_SIDE) {
  const s = Math.min(1, max / Math.max(w, h, 1));
  return { width: Math.max(1, Math.round(w * s)), height: Math.max(1, Math.round(h * s)) };
}

/** Fitted (one picture) or tiled (parts of a tall page): the boxes to cut, in source pixels. */
function plan(w, h) {
  if (h <= MAX_SIDE || h / w <= TALL_RATIO) return { tiles: null, size: fit(w, h) };
  const s = Math.min(1, MAX_SIDE / w);
  const step = Math.floor((MAX_SIDE - OVERLAP) / s);
  const part = Math.floor(MAX_SIDE / s);
  const tiles = [];
  for (let top = 0; top < h && tiles.length < MAX_PARTS; top += step) {
    tiles.push({ left: 0, top, width: w, height: Math.min(part, h - top) });
    if (top + part >= h) break;
  }
  const covered = tiles.length ? tiles[tiles.length - 1].top + tiles[tiles.length - 1].height : 0;
  return { tiles, scale: s, cut: covered < h };
}

async function encode(sharp, input, width, height) {
  // input: a file path or an encoded image buffer
  const img = () => sharp(input).resize(width, height, { fit: 'fill', kernel: 'lanczos3' });
  const png = await img().png({ compressionLevel: 9 }).toBuffer();
  const jpg = await img().flatten({ background: '#ffffff' }).jpeg({ quality: 82 }).toBuffer();
  return jpg.length < png.length * 0.6 ? { data: jpg, ext: 'jpg' } : { data: png, ext: 'png' };
}

function clearOld(reviewDir, base) {
  const stale = new RegExp(`^${base.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(-p\\d+)?\\.(png|jpg)$`);
  for (const f of fs.readdirSync(reviewDir)) if (stale.test(f)) fs.unlinkSync(path.join(reviewDir, f));
}

/** Write review copies for every *.png in dir (not *.full.png). Returns the files written. */
async function makeReviewCopies(dir, sharp = require('./deps').requireDep('sharp')) {
  const reviewDir = path.join(dir, 'review');
  fs.mkdirSync(reviewDir, { recursive: true });
  const written = [];
  const names = fs.readdirSync(dir).filter(f => /\.png$/i.test(f) && !/\.full\.png$/i.test(f)).sort();
  for (const f of names) {
    const src = path.join(dir, f);
    const base = f.replace(/\.png$/i, '');
    clearOld(reviewDir, base);
    const { width: w, height: h } = await sharp(src).metadata();
    const p = plan(w, h);
    if (!p.tiles) {
      const out = await encode(sharp, src, p.size.width, p.size.height);
      const file = path.join(reviewDir, `${base}.${out.ext}`);
      fs.writeFileSync(file, out.data);
      written.push(file);
      continue;
    }
    let i = 0;
    for (const t of p.tiles) {
      i += 1;
      const piece = await sharp(src).extract(t).toBuffer();
      const out = await encode(sharp, piece, Math.max(1, Math.round(t.width * p.scale)),
        Math.max(1, Math.round(t.height * p.scale)));
      const file = path.join(reviewDir, `${base}-p${i}.${out.ext}`);
      fs.writeFileSync(file, out.data);
      written.push(file);
    }
    if (p.cut) {
      console.warn(`[REVIEW] ${f}: ${w}x${h} is longer than ${MAX_PARTS} parts; only the top is in review/. ` +
        'Capture that screen in viewport-sized steps instead of fullPage.');
    }
  }
  return written;
}

// For capture.js. A failure picture is the viewport only (a fullPage one of a long ALV is many
// thousand pixels tall); the whole page goes beside it as <name>.full.png, which gets no copy.
async function failShot(page, outDir, name) {
  await page.screenshot({ path: path.join(outDir, `${name}.png`) }).catch(() => {});
  await page.screenshot({ path: path.join(outDir, `${name}.full.png`), fullPage: true }).catch(() => {});
}

// Review copies of every picture of a run (re-captures included): the only ones viewed.
async function writeReview(outDir) {
  try {
    const written = await makeReviewCopies(outDir);
    console.log(`Review copies: ${written.length} in ${path.join(outDir, 'review')} -- view only these, never the originals`);
  } catch (err) {
    console.warn(`[REVIEW] no review copies (${err.message}). Run node scripts/review.js "${outDir}" before looking at any picture.`);
  }
}

module.exports = { makeReviewCopies, fit, plan, MAX_SIDE, failShot, writeReview };

if (require.main === module) {
  const dir = path.resolve(process.argv[2] || '');
  if (!process.argv[2] || !fs.existsSync(dir)) {
    console.error('Usage: node review.js <shots-dir>');
    process.exit(1);
  }
  makeReviewCopies(dir)
    .then(w => console.log(`Review copies: ${w.length} in ${path.join(dir, 'review')} (long side <= ${MAX_SIDE} px) -- view only these`))
    .catch(err => { console.error(err.message || err); process.exit(1); });
}
