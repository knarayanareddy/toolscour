/**
 * Rendered by `web/tests/render.test.mjs` under a minimal DOM shim.
 *
 * The page shell used to be one 1,348-line component; the pieces were split
 * into components/ and could silently lose a prop in the move. Server-rendering
 * them (no effects run, no network) proves each one wires up: a missing prop
 * shows up as "undefined" inside the markup or as a throw.
 */
const noop = () => {};
const store = {};

globalThis.window = {
  location: { search: '', pathname: '/', hash: '' },
  history: { replaceState: noop, pushState: noop },
  addEventListener: noop,
  removeEventListener: noop,
  matchMedia: () => ({ matches: false, addEventListener: noop, removeEventListener: noop }),
  localStorage: {
    getItem: (k) => store[k] ?? null,
    setItem: (k, v) => { store[k] = String(v); },
    removeItem: (k) => { delete store[k]; },
  },
  setTimeout,
  clearTimeout,
};
globalThis.localStorage = globalThis.window.localStorage;
globalThis.document = {
  activeElement: null,
  addEventListener: noop,
  removeEventListener: noop,
  documentElement: {},
  body: {},
  querySelector: () => null,
  querySelectorAll: () => [],
};
globalThis.navigator = { clipboard: { writeText: async () => {} }, userAgent: 'node' };
globalThis.HTMLElement = class {};
globalThis.requestAnimationFrame = (cb) => setTimeout(cb, 0);

import React from 'react';
import { renderToString } from 'react-dom/server';

import App from '../../src/App.jsx';
import RepoCard from '../../src/components/RepoCard.jsx';
import RepoInspector from '../../src/components/RepoInspector.jsx';
import ErrorBoundary from '../../src/components/ErrorBoundary.jsx';

const repo = {
  id: 1,
  owner: 'acme',
  name: 'tool',
  domain: 'Foundation Models & Weights',
  subsystem: 'Serving',
  stars: 1200,
  forks: 40,
  language: 'Python',
  license: 'Apache-2.0',
  pushedDay: 3,
  hook: 'A hook',
  description: 'desc',
  accelerators: ['CUDA'],
  quantization: ['GGUF'],
  isSkill: false,
  url: 'https://github.com/acme/tool',
};

const details = {
  ...repo,
  beginner_intel: { what_it_does: 'x', mental_model: 'y', when_to_use: 'z' },
  license_intel: { tier: 'Permissive', notes: 'ok' },
  quickstart_code: 'pip install x',
};

const cases = {
  card: <RepoCard repo={repo} onOpen={() => {}} />,
  // The curated badge only renders when two lists agree, so it needs its own
  // case: a missing prop there would silently drop the label from every card.
  curatedCard: (
    <RepoCard repo={repo} onOpen={() => {}} curatedLists={['awesome-llm', 'awesome-ai-agents']} />
  ),
  inspector: (
    <RepoInspector
      details={details}
      tab="overview"
      onTabChange={() => {}}
      similarTools={[repo]}
      curatedFor={() => ['awesome-llm', 'awesome-ai-agents']}
      loadingShard={false}
      copiedText={null}
      onCopyClipboard={() => {}}
      onCopyEntryMarkdown={() => {}}
      onOpenTool={() => {}}
      onClose={() => {}}
    />
  ),
  boundary: (
    <ErrorBoundary label="smoke">
      <span>fine</span>
    </ErrorBoundary>
  ),
  app: <App />,
};

// Markup that must actually be present — a badge that silently stops rendering
// is exactly the kind of regression this file exists to catch.
const expected = {
  curatedCard: /CURATED/,
  inspector: /Curated ×2/,
};

let failed = 0;
for (const [name, element] of Object.entries(cases)) {
  try {
    const html = renderToString(element);
    const missing = expected[name] && !expected[name].test(html);
    const bad = /undefined/.test(html) || missing;
    if (bad) failed += 1;
    console.log(`${name}: ${bad ? `FAIL ${missing ? 'expected markup missing' : 'undefined in markup'}` : 'ok'} ${html.length}`);
  } catch (err) {
    failed += 1;
    console.log(`${name}: FAIL ${err.message}`);
  }
}
process.exit(failed === 0 ? 0 : 1);
