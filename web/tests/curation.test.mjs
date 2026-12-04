/**
 * The curated tier is a label, never an eligibility rule.
 *
 * These tests exist because "soft floor" is the kind of decision that quietly
 * turns into a lower floor six months later: one assertion pins the tier
 * semantics, the other pins the fact that the catalog gate did not move.
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { curationOf, CURATED_TIER_MIN_LISTS } from '../src/lib/curation.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');

test('a tool in two lists is curated; one list is provenance, not a tier', () => {
  assert.equal(curationOf([]), null);
  assert.equal(curationOf(undefined), null);
  assert.equal(curationOf(['awesome-llm']).curated, false);
  assert.equal(curationOf(['awesome-llm']).count, 1);
  assert.equal(curationOf(['awesome-llm', 'awesome-ai-agents']).curated, true);
  assert.equal(curationOf(['a', 'b', 'c']).count, 3);
  assert.equal(CURATED_TIER_MIN_LISTS, 2);
});

test('the same list twice is one list, not a promotion', () => {
  // The provenance index shipped duplicate entries for a handful of repos; a
  // one-list tool must not collect the two-list badge from a data glitch.
  const twice = curationOf(['awesome-machine-learning', 'awesome-machine-learning']);
  assert.equal(twice.count, 1);
  assert.equal(twice.curated, false);
});

test('the tier title names every list that featured the tool', () => {
  const curation = curationOf(['awesome-mcp-servers', 'Awesome-LLM']);
  assert.match(curation.title, /awesome-mcp-servers/);
  assert.match(curation.title, /Awesome-LLM/);
});

test('the catalog floor is still 500 stars — the tier changed nothing', () => {
  const packed = JSON.parse(fs.readFileSync(path.join(ROOT, 'web/public/catalog-packed.json'), 'utf8'));
  const below = packed.rows.filter((r) => r[3] < 500);
  assert.equal(below.length, 0, 'a sub-500★ row reached the published index');

  const harvest = fs.readFileSync(path.join(ROOT, 'pipeline/harvest_ai_tools.py'), 'utf8');
  assert.match(harvest, /^MIN_STARS = 500\b/m, 'the star floor was changed');
});

test('curated-tier membership is real data, not an empty promise', () => {
  const curated = JSON.parse(fs.readFileSync(path.join(ROOT, 'web/public/data/curated-lists.json'), 'utf8'));
  const counts = Object.values(curated.memberships || {}).map((idxs) => idxs.length);
  const tier = counts.filter((n) => n >= CURATED_TIER_MIN_LISTS).length;
  assert.ok(tier > 0, 'no tool is in two curated lists — the badge would never render');
});
