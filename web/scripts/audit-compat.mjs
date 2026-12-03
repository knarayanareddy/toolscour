#!/usr/bin/env node
/**
 * Audit the prescriptive compatibility engine against the shipped artifacts.
 *
 *   node web/scripts/audit-compat.mjs            # report
 *   node web/scripts/audit-compat.mjs --strict   # exit 1 when an acceptance case fails
 *
 * Reads web/public/catalog-packed.json and web/public/data/stacks.json, then
 * prints: role coverage, blueprint scores, the acceptance probes, and the
 * distribution of random selections (so a "good" stack can be told apart from
 * a lucky one). Deterministic — no RNG, no network.
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { scoreStack, gradeOf, ROLE, INTENT } from '../src/compatEngine.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const strict = process.argv.includes('--strict');

const packed = JSON.parse(fs.readFileSync(path.join(ROOT, 'web/public/catalog-packed.json'), 'utf8'));
const repos = packed.rows.map((r) => ({
  id: r[0],
  name: r[1],
  owner: r[2],
  stars: r[3],
  language: packed.languages[String(r[5])] || 'Other',
  domain: packed.domains[String(r[6])] || 'Other / General',
  subsystem: packed.subsystems[String(r[7])] || 'General',
  license: r[8],
  accelerators: (r[9] || []).map((i) => packed.accelerators[String(i)]).filter(Boolean),
  primitives: r[11] || [],
  role: (packed.roles || {})[String(r[15])] || ROLE.DOCS,
  licenseTier: (packed.license_tiers || {})[String(r[16])] || 'Unknown / Unspecified',
  compatibility: r[17] || [],
}));
const byId = new Map(repos.map((r) => [r.id, r]));
const byFull = new Map(repos.map((r) => [`${r.owner}/${r.name}`.toLowerCase(), r]));

const failures = [];
const section = (t) => console.log(`\n${'='.repeat(78)}\n${t}\n${'='.repeat(78)}`);
const item = (repo, intent) => ({ repo, intent, role: repo.role, layerLabel: intent || 'auxiliary' });

// --- A. role coverage --------------------------------------------------------
section('A · Architectural role coverage (the engine\'s structural input)');
const roleCount = new Map();
repos.forEach((r) => roleCount.set(r.role, (roleCount.get(r.role) || 0) + 1));
[...roleCount.entries()].sort((a, b) => b[1] - a[1]).forEach(([role, n]) => {
  console.log(`  ${role.padEnd(14)} ${String(n).padStart(6)}  ${((100 * n) / repos.length).toFixed(1)}%`);
});
const docsShare = (roleCount.get(ROLE.DOCS) || 0) / repos.length;
console.log(`\n  docs/skill-pack share: ${(100 * docsShare).toFixed(1)}% — these cannot occupy runtime layers`);
if (docsShare > 0.2) failures.push(`docs share ${(100 * docsShare).toFixed(1)}% looks inflated`);

// --- B. blueprints -----------------------------------------------------------
section('B · Curated blueprints (same engine the sandbox uses)');
const recipes = JSON.parse(fs.readFileSync(path.join(ROOT, 'web/public/data/stacks.json'), 'utf8')).recipes;
const blueprintScores = [];
for (const rec of recipes) {
  const items = rec.components
    .filter((c) => c.found)
    .map((c) => ({ repo: byId.get(c.id), intent: c.intent, role: c.role, layerLabel: c.role }))
    .filter((i) => i.repo);
  const res = scoreStack(items);
  blueprintScores.push(res.score);
  const seams = res.pairs.filter((p) => p.seam).length;
  console.log(`  ${rec.title.padEnd(34)} ${String(res.score).padStart(3)}  ${gradeOf(res.score).grade.padEnd(34)} seams=${seams} misfits=${res.misfits.length}`);
  if (res.score < 65) failures.push(`${rec.title} scored ${res.score} (below Viable)`);
  res.misfits.forEach((m) => console.log(`      misfit: ${m.tool} is ${m.role}, layer wants ${m.accepts.join('|')}`));
}

// --- C. acceptance probes ----------------------------------------------------
section('C · Acceptance probes (the failure modes the old score confused)');
const probe = (label, names, intents, check) => {
  const items = names.map((n, i) => {
    const r = byFull.get(n.toLowerCase());
    if (!r) throw new Error(`missing from catalog: ${n}`);
    return item(r, intents[i]);
  });
  const res = scoreStack(items);
  const verdict = check(res.score) ? 'ok' : 'FAIL';
  if (verdict === 'FAIL') failures.push(`${label} scored ${res.score}`);
  console.log(`  ${label.padEnd(52)} ${String(res.score).padStart(3)}  ${gradeOf(res.score).grade.padEnd(34)} ${verdict}`);
  return res;
};

probe('coherent RAG (store→serving→retrieval→frontend)',
  ['lancedb/lancedb', 'vllm-project/vllm', 'FlagOpen/FlagEmbedding', 'open-webui/open-webui'],
  [INTENT.STORE, INTENT.SERVING, INTENT.RETRIEVAL, INTENT.FRONTEND],
  (s) => s >= 65);

probe('two vector databases (store + undeclared aux)',
  ['lancedb/lancedb', 'qdrant/qdrant'], [INTENT.STORE, null], (s) => s < 50);

probe('three mutually exclusive serving engines',
  ['vllm-project/vllm', 'huggingface/text-generation-inference', 'NVIDIA/TensorRT-LLM'],
  [null, null, null], (s) => s < 50);

probe('two markdown collections in runtime layers',
  ['microsoft/generative-ai-for-beginners', 'rasbt/LLMs-from-scratch'],
  [INTENT.STORE, INTENT.SERVING], (s) => s < 25);

const core = ['lancedb/lancedb', 'vllm-project/vllm', 'FlagOpen/FlagEmbedding'];
const before = scoreStack(core.map((n, i) => item(byFull.get(n.toLowerCase()), [INTENT.STORE, INTENT.SERVING, INTENT.RETRIEVAL][i]))).score;
const after = scoreStack([...core, 'open-webui/open-webui'].map((n, i) => item(byFull.get(n.toLowerCase()),
  [INTENT.STORE, INTENT.SERVING, INTENT.RETRIEVAL, INTENT.FRONTEND][i]))).score;
console.log(`  ${'adding the Svelte frontend'.padEnd(52)} ${String(after).padStart(3)}  (was ${before}) ${after >= before ? 'ok' : 'FAIL'}`);
if (after < before) failures.push(`frontend lowered the score ${before} -> ${after}`);

// --- D. distribution ---------------------------------------------------------
section('D · Can a good stack be told apart from a random one?');
const sample = [];
for (let i = 0; i < 500; i += 1) {
  const start = (i * 97) % (repos.length - 4);
  const four = repos.slice(start, start + 4);
  sample.push(scoreStack(four.map((r) => item(r, null))).score);
}
sample.sort((a, b) => a - b);
const mean = sample.reduce((s, v) => s + v, 0) / sample.length;
const pct = (p) => sample[Math.floor(p * sample.length)];
console.log(`  random 4-tool selections : mean ${mean.toFixed(1)}  p10 ${pct(0.1)}  p50 ${pct(0.5)}  p90 ${pct(0.9)}  max ${sample[sample.length - 1]}`);
const bpMean = blueprintScores.reduce((s, v) => s + v, 0) / blueprintScores.length;
console.log(`  curated blueprints       : mean ${bpMean.toFixed(1)}  (min ${Math.min(...blueprintScores)}, max ${Math.max(...blueprintScores)})`);
if (bpMean < mean + 15) failures.push(`blueprints (${bpMean.toFixed(1)}) barely separate from random (${mean.toFixed(1)})`);

// --- summary -----------------------------------------------------------------
section('Verdict');
console.log(`  published tools          : ${repos.length}`);
console.log(`  blueprints in Viable band: ${blueprintScores.filter((s) => s >= 65).length}/${blueprintScores.length}`);
console.log(`  acceptance failures      : ${failures.length}`);
failures.forEach((f, i) => console.log(`    ${i + 1}. ${f}`));
process.exit(strict && failures.length ? 1 : 0);
