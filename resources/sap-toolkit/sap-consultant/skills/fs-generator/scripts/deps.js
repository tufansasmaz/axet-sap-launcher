#!/usr/bin/env node
/**
 * deps.js -- where extract_pdf.js finds its npm package (pdfjs-dist), and the one
 * command that puts it there.
 *
 * `cd <scripts> && npm install` used to install into the skill folder. On a consultant
 * machine that folder is the catalog cache, whose path carries the catalog version, so
 * every catalog release undid the install (the same defect sap-enduser-doc had until
 * 2026-09-25). The package now lives OUTSIDE the catalog:
 *
 *     %LOCALAPPDATA%\ntt-node\spec-pdf\<hash of the dependencies>\node_modules
 *
 * fs-generator and ts-generator carry this same file and the same dependencies, so they
 * share one folder. A `node_modules` next to the script (a repo checkout, an older
 * machine) still wins.
 *
 *   node deps.js --where     print the folder and whether the package is there
 *   node deps.js --install   npm install into that folder (once per machine; the
 *                            agent runs it after the person says yes)
 */

const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { createRequire } = require('module');

const HERE = __dirname;
const LOCAL_MODULES = path.join(HERE, 'node_modules');
const FOLDER = 'spec-pdf';

function dependencies() {
  const pkg = JSON.parse(fs.readFileSync(path.join(HERE, 'package.json'), 'utf8'));
  return pkg.dependencies || {};
}

function depsHash() {
  const deps = dependencies();
  const text = Object.keys(deps).sort().map((k) => `${k}@${deps[k]}`).join('\n');
  return crypto.createHash('sha256').update(text).digest('hex').slice(0, 12);
}

function depsDir() {
  if (process.env.NTT_SPEC_PDF_DEPS) return path.resolve(process.env.NTT_SPEC_PDF_DEPS);
  const base = process.env.LOCALAPPDATA || path.join(os.homedir(), '.cache');
  return path.join(base, 'ntt-node', FOLDER, depsHash());
}

function modulesDir() {
  return fs.existsSync(LOCAL_MODULES) ? LOCAL_MODULES : path.join(depsDir(), 'node_modules');
}

/** require() for a package of this skill; throws like require when it is absent. */
function requireDep(name) {
  return createRequire(path.join(path.dirname(modulesDir()), 'package.json'))(name);
}

function installed() {
  return Object.keys(dependencies()).every((d) => fs.existsSync(path.join(modulesDir(), d)));
}

function install() {
  const dir = depsDir();
  if (installed()) {
    console.log(`Packages already installed in ${path.dirname(modulesDir())}`);
    return;
  }
  fs.mkdirSync(dir, { recursive: true });
  const pkg = { name: 'ntt-spec-pdf', private: true, dependencies: dependencies() };
  fs.writeFileSync(path.join(dir, 'package.json'), JSON.stringify(pkg, null, 2) + '\n');
  console.log(`Installing packages into ${dir}`);
  const { spawnSync } = require('child_process');
  // One command string: npm is npm.cmd on Windows and needs the shell.
  const r = spawnSync('npm install --no-audit --no-fund', { cwd: dir, stdio: 'inherit', shell: true });
  if (r.status !== 0) {
    console.error(`npm install failed (exit ${r.status}). Nothing else was run.`);
    process.exit(r.status || 1);
  }
  console.log('Done.');
}

module.exports = { depsDir, modulesDir, requireDep, depsHash, installed };

if (require.main === module) {
  const arg = process.argv[2];
  if (arg === '--install') {
    install();
  } else if (arg === '--where') {
    console.log(depsDir());
    console.log(installed() ? 'installed' : 'NOT installed (node deps.js --install)');
    process.exit(installed() ? 0 : 1);
  } else {
    console.error('Usage: node deps.js --where | --install');
    process.exit(2);
  }
}
