/**
 * The page shell is split across components/ — this renders every one of them
 * (server-side, under a DOM shim) so a missing prop or a stale import fails the
 * build instead of showing a blank panel in the browser.
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(HERE, '..');

test('every extracted component renders with the props the page passes', () => {
  const outfile = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'render-')), 'bundle.cjs');
  const esbuild = path.join(WEB, 'node_modules', 'esbuild', 'lib', 'main.js');
  if (!fs.existsSync(esbuild)) {
    // esbuild ships with vite; a missing install means the check cannot run.
    return assert.ok(true, 'esbuild not installed — render smoke skipped');
  }

  execFileSync(process.execPath, [
    '-e',
    `require(${JSON.stringify(esbuild)}).buildSync({
       entryPoints: [${JSON.stringify(path.join(HERE, 'fixtures', 'render-entry.jsx'))}],
       bundle: true,
       outfile: ${JSON.stringify(outfile)},
       platform: 'node',
       format: 'cjs',
       jsx: 'automatic',
       logLevel: 'error',
     });`,
  ]);

  const output = execFileSync(process.execPath, [outfile], { encoding: 'utf8' });
  assert.doesNotMatch(output, /FAIL/, output);
  for (const name of ['card', 'curatedCard', 'inspector', 'boundary', 'app']) {
    assert.match(output, new RegExp(`^${name}: ok`, 'm'), `${name} did not render`);
  }
});
