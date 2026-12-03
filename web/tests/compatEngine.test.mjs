/**
 * Prescriptive compatibility engine — behaviour + acceptance tests.
 *
 * Run:  node --test web/tests/
 *
 * Two layers:
 *   1. unit tests pin the model's rules (transport, interop, licence, redundancy)
 *   2. acceptance tests pin the outcomes on the shipped catalog and the six
 *      curated blueprints, re-read from disk on every run
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  scorePair,
  scoreStack,
  gradeOf,
  intentForSlot,
  rankOf,
  buildTopology,
  INTENT_FLOW,
  INTENT_RANK,
  BANDS,
  ROLE,
  INTENT,
  W,
} from '../src/compatEngine.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');

// ---------------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------------

const repo = (over = {}) => ({
  id: over.id ?? Math.random(),
  name: over.name ?? 'tool',
  owner: 'acme',
  stars: 1000,
  language: 'Python',
  artifact: over.artifact ?? 'Application / Service',
  role: over.role ?? ROLE.SERVER,
  licenseTier: over.licenseTier ?? 'Permissive',
  compatibility: over.compatibility ?? [],
  accelerators: over.accelerators ?? [],
  primitives: over.primitives ?? [],
  ...over,
});

const item = (r, intent = null, role = r.role) => ({ repo: r, intent, role, layerLabel: intent || 'Auxiliary' });

function loadCatalog() {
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
    role: (packed.roles || {})[String(r[15])] || 'docs',
    licenseTier: (packed.license_tiers || {})[String(r[16])] || 'Unknown / Unspecified',
    compatibility: r[17] || [],
  }));
  const byFull = new Map(repos.map((r) => [`${r.owner}/${r.name}`.toLowerCase(), r]));
  const byId = new Map(repos.map((r) => [r.id, r]));
  return { repos, byFull, byId };
}

const catalog = loadCatalog();

// ---------------------------------------------------------------------------
// 1. model rules
// ---------------------------------------------------------------------------

test('declared adjacent layers form a workable seam; unrelated layers are called out', () => {
  const a = repo({ role: ROLE.STORE });
  const b = repo({ role: ROLE.SERVER });
  const adjacent = scorePair(a, b, { intentA: INTENT.STORE, intentB: INTENT.SERVING });
  const unrelated = scorePair(a, b, { intentA: INTENT.TRAINING, intentB: INTENT.FRONTEND });

  assert.equal(adjacent.score, W.BASE + W.ADJACENT_INTENT);
  assert.equal(unrelated.score, W.BASE + W.UNRELATED_INTENT);
  assert.ok(adjacent.score > unrelated.score);
  assert.match(unrelated.frictions[0].type, /Unrelated layers/);
});

test('same language across a network boundary earns nothing (the old inversion)', () => {
  const a = repo({ role: ROLE.STORE, language: 'Python', artifact: 'Application / Service' });
  const b = repo({ role: ROLE.SERVER, language: 'Python', artifact: 'Application / Service' });
  const c = repo({ role: ROLE.SERVER, language: 'Rust', artifact: 'Application / Service' });

  const sameLang = scorePair(a, b, { intentA: INTENT.STORE, intentB: INTENT.SERVING });
  const crossLang = scorePair(a, c, { intentA: INTENT.STORE, intentB: INTENT.SERVING });
  assert.equal(sameLang.score, crossLang.score, 'two services speak HTTP regardless of language');
});

test('a library bound in-process pays for a language mismatch', () => {
  const host = repo({ role: ROLE.SERVER, language: 'Python', artifact: 'Application / Service' });
  const sameLib = repo({ role: ROLE.EMBEDDER, language: 'Python', artifact: 'Library / SDK' });
  const otherLib = repo({ role: ROLE.EMBEDDER, language: 'Rust', artifact: 'Library / SDK' });

  const same = scorePair(host, sameLib, { intentA: INTENT.SERVING, intentB: INTENT.RETRIEVAL });
  const other = scorePair(host, otherLib, { intentA: INTENT.SERVING, intentB: INTENT.RETRIEVAL });

  assert.ok(same.score > other.score);
  assert.match(other.frictions[0].type, /In-process/);
});

test('shared interop protocols are the strongest positive evidence', () => {
  const a = repo({ compatibility: ['OpenAI API Compatible'], role: ROLE.SERVER });
  const b = repo({ compatibility: ['OpenAI API Compatible'], role: ROLE.UI });
  const plain = repo({ role: ROLE.UI });

  const withInterop = scorePair(a, b, { intentA: INTENT.SERVING, intentB: INTENT.FRONTEND });
  const without = scorePair(a, plain, { intentA: INTENT.SERVING, intentB: INTENT.FRONTEND });

  assert.equal(withInterop.score - without.score, W.SHARED_INTEROP + W.PROTOCOL_INTEROP);
});

test('a non-commercial licence blocks the stack; an unknown one is reported but not punished', () => {
  const ok = scoreStack([
    item(repo({ id: 1, name: 'a', role: ROLE.STORE }), INTENT.STORE),
    item(repo({ id: 2, name: 'b', role: ROLE.SERVER }), INTENT.SERVING),
  ]);
  const unknown = scoreStack([
    item(repo({ id: 1, name: 'a', role: ROLE.STORE, licenseTier: 'Unknown / Unspecified' }), INTENT.STORE),
    item(repo({ id: 2, name: 'b', role: ROLE.SERVER }), INTENT.SERVING),
  ]);
  const nc = scoreStack([
    item(repo({ id: 1, name: 'a', role: ROLE.STORE, licenseTier: 'Non-Commercial' }), INTENT.STORE),
    item(repo({ id: 2, name: 'b', role: ROLE.SERVER }), INTENT.SERVING),
  ]);

  assert.equal(unknown.score, ok.score, 'NOASSERTION is a detection gap, not a licence problem');
  assert.ok(unknown.frictions.some((f) => /Unverified licence/.test(f.type)));
  assert.ok(nc.score <= ok.score + W.LICENSE_NONCOMMERCIAL);
  assert.ok(nc.frictions.some((f) => /Non-commercial/.test(f.type)));
});

test('docs and skill packs cannot occupy a runtime layer', () => {
  const docs = repo({ name: 'some-skills', role: ROLE.DOCS });
  const server = repo({ name: 'vllm', role: ROLE.SERVER });
  const res = scoreStack([item(docs, INTENT.SERVING), item(server, INTENT.SERVING)]);
  assert.ok(res.score < 30, `docs stack scored ${res.score}`);
  assert.ok(res.frictions.some((f) => /Not a runtime component/.test(f.type)));
});

test('two components in the same role are redundancy when one layer is undeclared', () => {
  const db1 = repo({ id: 1, name: 'lancedb', role: ROLE.STORE });
  const db2 = repo({ id: 2, name: 'qdrant', role: ROLE.STORE });

  const redundant = scoreStack([item(db1, INTENT.STORE), item(db2, null)]);
  const declared = scoreStack([item(db1, INTENT.STORE), item(db2, INTENT.RETRIEVAL)]); // different declared layers

  assert.equal(redundant.redundancy.length, 1);
  assert.equal(declared.redundancy.length, 0);
  assert.ok(redundant.score < declared.score);
});

test('a tool in the wrong layer is reported as a layer mismatch', () => {
  const trainer = repo({ name: 'unsloth', role: ROLE.TRAINER });
  const res = scoreStack([item(trainer, INTENT.FRONTEND)]);
  assert.equal(res.misfits.length, 1);
  assert.match(res.misfits[0].layer, /frontend/);
});

test('the same tool cannot fill two layers', () => {
  const one = repo({ id: 7, name: 'lancedb', role: ROLE.STORE });
  const res = scoreStack([item(one, INTENT.STORE), item({ ...one }, INTENT.RETRIEVAL)]);
  assert.equal(res.pairs.length, 0);
  assert.equal(res.score, 50);
});

test('grading bands are monotonic and named honestly', () => {
  const names = [90, 70, 55, 20].map((s) => gradeOf(s).gradeKey);
  assert.deepEqual(names, ['ready', 'viable', 'work', 'incoherent']);
  assert.ok(gradeOf(80).gradeKey === 'ready');
  assert.ok(gradeOf(65).gradeKey === 'viable');
});

test('slot labels map to declared intents', () => {
  assert.equal(intentForSlot('Vector / Knowledge Store'), INTENT.STORE);
  assert.equal(intentForSlot('Inference / Serving Engine'), INTENT.SERVING);
  assert.equal(intentForSlot('Auxiliary Layer 5'), null);
});

test('scoring is deterministic', () => {
  const items = [
    item(catalog.byFull.get('lancedb/lancedb'), INTENT.STORE),
    item(catalog.byFull.get('vllm-project/vllm'), INTENT.SERVING),
  ];
  assert.equal(scoreStack(items).score, scoreStack(items).score);
});

// ---------------------------------------------------------------------------
// 1b. declared order vs the intent DAG
// ---------------------------------------------------------------------------

test('the intent flow is a DAG and every edge respects the layer ranks', () => {
  const nodes = new Set(INTENT_FLOW.flat());
  const indeg = new Map([...nodes].map((n) => [n, 0]));
  INTENT_FLOW.forEach(([, to]) => indeg.set(to, indeg.get(to) + 1));
  const queue = [...indeg.entries()].filter(([, d]) => d === 0).map(([n]) => n);
  const seen = [];
  while (queue.length) {
    const n = queue.shift();
    seen.push(n);
    INTENT_FLOW.filter(([from]) => from === n).forEach(([, to]) => {
      indeg.set(to, indeg.get(to) - 1);
      if (indeg.get(to) === 0) queue.push(to);
    });
  }
  assert.equal(seen.length, nodes.size, 'INTENT_FLOW contains a cycle');

  for (const [from, to] of INTENT_FLOW) {
    const rf = INTENT_RANK[from];
    const rt = INTENT_RANK[to];
    assert.notEqual(rf, undefined, `${from} has no rank`);
    assert.notEqual(rt, undefined, `${to} has no rank`);
    assert.ok(rf <= rt, `edge ${from}(${rf}) → ${to}(${rt}) runs backwards in the rank table`);
  }
});

test('an inverted pipeline is detected and penalised', () => {
  const ui = repo({ id: 1, name: 'ui', role: ROLE.UI });
  const srv = repo({ id: 2, name: 'srv', role: ROLE.SERVER });
  const db = repo({ id: 3, name: 'db', role: ROLE.STORE });

  const canonical = scoreStack([item(db, INTENT.STORE), item(srv, INTENT.SERVING), item(ui, INTENT.FRONTEND)]);
  const inverted = scoreStack([item(ui, INTENT.FRONTEND), item(srv, INTENT.SERVING), item(db, INTENT.STORE)]);

  assert.equal(canonical.orderViolations.length, 0);
  assert.equal(inverted.orderViolations.length, 2);
  assert.deepEqual(inverted.orderViolations[0].tools, ['ui', 'srv']);
  assert.equal(inverted.score, canonical.score - 2 * Math.abs(W.ORDER_INVERSION));
  assert.ok(inverted.frictions.some((f) => /Inverted layer order/.test(f.type)));
});

test('the inversion penalty is capped', () => {
  const items = [
    item(repo({ id: 1, name: 'ui', role: ROLE.UI }), INTENT.FRONTEND),
    item(repo({ id: 2, name: 'c', role: ROLE.SANDBOX }), INTENT.SANDBOX),
    item(repo({ id: 3, name: 'b', role: ROLE.ORCHESTRATOR }), INTENT.ORCHESTRATION),
    item(repo({ id: 4, name: 'a', role: ROLE.SERVING === undefined ? ROLE.SERVER : ROLE.SERVER }), INTENT.SERVING),
    item(repo({ id: 5, name: 'd', role: ROLE.STORE }), INTENT.STORE),
    item(repo({ id: 6, name: 'e', role: ROLE.TRAINER }), INTENT.TRAINING),
  ];
  const res = scoreStack(items);
  assert.ok(res.orderViolations.length >= 4);
  assert.ok(res.score >= 5);
});

test('cross-cutting and bidirectional layers carry no rank', () => {
  assert.equal(rankOf(INTENT.TRACING), null);
  assert.equal(rankOf(INTENT.EVALUATION), null);
  assert.equal(rankOf(INTENT.GUARDRAILS), null);
  // media engines sit on both ends (ASR before the model, TTS after it)
  assert.equal(rankOf(INTENT.MEDIA), null);
  assert.equal(rankOf(INTENT.STORE), 2);
  assert.equal(rankOf(null), null);
});

test('a cross-cutting layer anywhere in the stack is not an inversion', () => {
  const items = [
    item(repo({ id: 1, name: 't', role: ROLE.TRACER }), INTENT.TRACING),
    item(repo({ id: 2, name: 'db', role: ROLE.STORE }), INTENT.STORE),
    item(repo({ id: 3, name: 'g', role: ROLE.GUARDRAIL }), INTENT.GUARDRAILS),
    item(repo({ id: 4, name: 'srv', role: ROLE.SERVER }), INTENT.SERVING),
  ];
  assert.equal(scoreStack(items).orderViolations.length, 0);
});

test('undeclared layers are skipped when checking order', () => {
  const items = [
    item(repo({ id: 1, name: 'srv', role: ROLE.SERVER }), INTENT.SERVING),
    item(repo({ id: 2, name: 'aux', role: ROLE.STORE }), null),
    item(repo({ id: 3, name: 'ui', role: ROLE.UI }), INTENT.FRONTEND),
  ];
  assert.equal(scoreStack(items).orderViolations.length, 0);
});

test('every curated blueprint declares a non-inverted pipeline', () => {
  const recipes = JSON.parse(fs.readFileSync(path.join(ROOT, 'web/public/data/stacks.json'), 'utf8')).recipes;
  for (const rec of recipes) {
    const items = rec.components
      .filter((c) => c.found)
      .map((c) => ({ repo: catalog.byId.get(c.id), intent: c.intent, role: c.role, layerLabel: c.role }));
    const res = scoreStack(items);
    assert.equal(
      res.orderViolations.length,
      0,
      `${rec.title}: ${res.orderViolations.map((v) => `${v.from} before ${v.to}`).join(', ')}`
    );
  }
});

// ---------------------------------------------------------------------------
// 1c. topology: the stack as a graph
// ---------------------------------------------------------------------------

test('edges come from reachability in the flow DAG, not from array order', () => {
  const db = repo({ id: 1, name: 'db', role: ROLE.STORE });
  const srv = repo({ id: 2, name: 'srv', role: ROLE.SERVER });
  const ui = repo({ id: 3, name: 'ui', role: ROLE.UI });

  const topo = buildTopology([item(db, INTENT.STORE), item(srv, INTENT.SERVING), item(ui, INTENT.FRONTEND)]);
  const pairs = topo.edges.map(([a, b]) => `${a.name}->${b.name}`).sort();
  assert.deepEqual(pairs, ['db->srv', 'db->ui', 'srv->ui']);
  assert.equal(topo.orphans.length, 0);
  assert.equal(topo.unfed.length, 0);
});

test('a locally monotonic but globally wrong stack is caught by topology', () => {
  // Training ranks 1 and a vector store ranks 2, so the order check is silent —
  // yet no training run can ever feed a store: the two are separate graphs.
  const res = scoreStack([
    item(repo({ id: 1, name: 'trainer', role: ROLE.TRAINER }), INTENT.TRAINING),
    item(repo({ id: 2, name: 'db', role: ROLE.STORE }), INTENT.STORE),
  ]);
  assert.equal(res.orderViolations.length, 0, 'order alone cannot see this');
  assert.equal(res.topology.components, 2);
  assert.equal(res.topology.nodes.length, 2);
  assert.equal(res.topology.edges.length, 0);
  assert.ok(res.frictions.some((f) => /Disconnected stack/.test(f.type)));
  assert.ok(res.score < 60, `expected a topology penalty, got ${res.score}`);
  assert.ok(res.frictions.filter((f) => /Orphan|Unconsumed|Disconnected/.test(f.type)).length >= 2);
});

test('a frontend with nothing behind it is an unfed terminal layer', () => {
  // A code sandbox ranks above a UI but never feeds one, so the pair is
  // monotonic in order and still leaves the terminal layer with no input.
  const res = scoreStack([
    item(repo({ id: 1, name: 'ui', role: ROLE.UI }), INTENT.FRONTEND),
    item(repo({ id: 2, name: 'e2b', role: ROLE.SANDBOX }), INTENT.SANDBOX),
  ]);
  assert.equal(res.orderViolations.length, 0);
  assert.equal(res.topology.unfed.length, 1);
  assert.ok(res.frictions.some((f) => /Unfed terminal layer/.test(f.type)));
});

test('a store that nothing reads is reported as an unconsumed producer', () => {
  const res = scoreStack([
    item(repo({ id: 1, name: 'db', role: ROLE.STORE }), INTENT.STORE),
    item(repo({ id: 2, name: 'db2', role: ROLE.STORE }), INTENT.RETRIEVAL),
  ]);
  assert.ok(res.topology.dangling.length >= 1 || res.topology.orphans.length >= 1);
});

test('disconnected layers are reported once per stack, not once per node', () => {
  const res = scoreStack([
    item(repo({ id: 1, name: 'db', role: ROLE.STORE }), INTENT.STORE),
    item(repo({ id: 2, name: 'aider', role: ROLE.TRAINER }), INTENT.TRAINING),
    item(repo({ id: 3, name: 'trl', role: ROLE.TRAINER }), INTENT.TRAINING),
  ]);
  assert.equal(res.topology.components, 3);
  assert.equal(res.topology.orphans.length, 2);
  const disconnected = res.frictions.filter((f) => /Disconnected stack/.test(f.type));
  assert.equal(disconnected.length, 1);
  assert.match(disconnected[0].desc, /3 separate groups/);
});

test('disconnection costs the orphan/producer rates, not the whole cap', () => {
  const res = scoreStack([
    item(repo({ id: 1, name: 'trainer', role: ROLE.TRAINER }), INTENT.TRAINING),
    item(repo({ id: 2, name: 'db', role: ROLE.STORE }), INTENT.STORE),
  ]);
  // seams are fine (70); the graph costs one orphan (−8) and one producer (−5)
  assert.equal(res.score, 57);
});

test('topology penalties stop at the cap', () => {
  // Six terminal layers, none of them fed: the raw bill is 6 × −8 = −48,
  // the cap is −25, and the duplicate-slot rule adds one −18 on top of it.
  const items = [1, 2, 3, 4, 5, 6].map((i) =>
    item(repo({ id: i, name: `ui${i}`, role: ROLE.UI }), INTENT.FRONTEND),
  );
  const res = scoreStack(items);
  assert.equal(res.topology.unfed.length, 6);
  assert.equal(res.redundancy.length, 1);
  // seams 65 (55 base + 10 same intent) − 18 duplicate slot − 25 capped topology
  assert.equal(res.score, 22, 'the sixth unfed layer costs nothing extra once capped');
});

test('one ranked layer is not an orphan; topology needs two', () => {
  const single = scoreStack([item(repo({ id: 1, name: 'db', role: ROLE.STORE }), INTENT.STORE)]);
  assert.equal(single.topology.orphans.length, 0);
  assert.equal(single.score, 50);
});

test('two components in the same role and slot are redundancy, even when both are declared', () => {
  const res = scoreStack([
    item(repo({ id: 1, name: 'lancedb', role: ROLE.STORE }), INTENT.STORE),
    item(repo({ id: 2, name: 'qdrant', role: ROLE.STORE }), INTENT.STORE),
  ]);
  assert.equal(res.redundancy.length, 1);
});

test('multi-stage roles and same-role-different-layer tools are not redundancy', () => {
  const threeTrainers = scoreStack([
    item(repo({ id: 1, name: 'peft', role: ROLE.TRAINER }), INTENT.TRAINING),
    item(repo({ id: 2, name: 'deepspeed', role: ROLE.TRAINER }), INTENT.TRAINING),
    item(repo({ id: 3, name: 'trl', role: ROLE.TRAINER }), INTENT.TRAINING),
  ]);
  assert.equal(threeTrainers.redundancy.length, 0, 'training stages are allowed to repeat');

  const twoAgents = scoreStack([
    item(repo({ id: 1, name: 'aider', role: ROLE.ORCHESTRATOR }), INTENT.ORCHESTRATION),
    item(repo({ id: 2, name: 'pr-agent', role: ROLE.ORCHESTRATOR }), INTENT.GUARDRAILS),
  ]);
  assert.equal(twoAgents.redundancy.length, 0, 'different layers may share a role');
});

test('every curated blueprint is a connected pipeline', () => {
  const recipes = JSON.parse(fs.readFileSync(path.join(ROOT, 'web/public/data/stacks.json'), 'utf8')).recipes;
  for (const rec of recipes) {
    const items = rec.components
      .filter((c) => c.found)
      .map((c) => ({ repo: catalog.byId.get(c.id), intent: c.intent, role: c.role, layerLabel: c.role }));
    const res = scoreStack(items);
    assert.equal(res.topology.orphans.length, 0, `${rec.title}: orphan layers`);
    assert.equal(res.topology.unfed.length, 0, `${rec.title}: unfed layers`);
    assert.equal(res.topology.dangling.length, 0, `${rec.title}: unconsumed producers`);
    assert.ok(res.topology.islands.length <= 1, `${rec.title}: disconnected`);
  }
});

test('the UI bands and gradeOf cannot drift apart', () => {
  // Every score in 0..100 grades into exactly the band the UI colours use.
  for (let score = 0; score <= 100; score += 1) {
    const { gradeKey } = gradeOf(score);
    const expected =
      score >= BANDS.ready
        ? 'ready'
        : score >= BANDS.viable
        ? 'viable'
        : score >= BANDS.work
        ? 'work'
        : 'incoherent';
    assert.equal(gradeKey, expected, `score ${score}`);
  }
});

// ---------------------------------------------------------------------------
// 2. acceptance on the shipped artifacts
// ---------------------------------------------------------------------------

test('every curated blueprint lands in a viable band', () => {
  const recipes = JSON.parse(fs.readFileSync(path.join(ROOT, 'web/public/data/stacks.json'), 'utf8')).recipes;
  for (const rec of recipes) {
    const items = rec.components
      .filter((c) => c.found)
      .map((c) => ({ repo: catalog.byId.get(c.id), intent: c.intent, role: c.role, layerLabel: c.role }))
      .filter((i) => i.repo);
    const res = scoreStack(items);
    assert.ok(res.score >= 65, `${rec.title} scored ${res.score} (${gradeOf(res.score).grade})`);
    assert.equal(res.misfits.length, 0, `${rec.title}: ${JSON.stringify(res.misfits)}`);
  }
});

test('the architecture-specific failure modes are separated', () => {
  const pick = (names, intents) =>
    names.map((n, i) => item(catalog.byFull.get(n.toLowerCase()), intents[i]));

  const coherent = scoreStack(pick(
    ['FlagOpen/FlagEmbedding', 'lancedb/lancedb', 'vllm-project/vllm', 'open-webui/open-webui'],
    [INTENT.RETRIEVAL, INTENT.STORE, INTENT.SERVING, INTENT.FRONTEND]
  ));
  const redundant = scoreStack(pick(['lancedb/lancedb', 'qdrant/qdrant'], [INTENT.STORE, null]));
  const substitutes = scoreStack(pick(
    ['vllm-project/vllm', 'huggingface/text-generation-inference', 'NVIDIA/TensorRT-LLM'],
    [null, null, null]
  ));
  const docs = scoreStack(pick(
    ['microsoft/generative-ai-for-beginners', 'rasbt/LLMs-from-scratch'],
    [INTENT.STORE, INTENT.SERVING]
  ));

  assert.ok(coherent.score >= 65, `coherent stack scored ${coherent.score}`);
  assert.ok(redundant.score < 50, `redundant stack scored ${redundant.score}`);
  assert.ok(substitutes.score < 50, `substitute stack scored ${substitutes.score}`);
  assert.ok(docs.score < 25, `docs stack scored ${docs.score}`);
  assert.ok(coherent.score > redundant.score && coherent.score > substitutes.score);
});

test('adding the frontend does not lower a coherent stack (polyglot tax is gone)', () => {
  const core = [
    item(catalog.byFull.get('flagopen/flagembedding'), INTENT.RETRIEVAL),
    item(catalog.byFull.get('lancedb/lancedb'), INTENT.STORE),
    item(catalog.byFull.get('vllm-project/vllm'), INTENT.SERVING),
  ];
  const withUi = [...core, item(catalog.byFull.get('open-webui/open-webui'), INTENT.FRONTEND)];

  const before = scoreStack(core).score;
  const after = scoreStack(withUi).score;
  assert.ok(after >= before, `adding a Svelte UI dropped the score ${before} -> ${after}`);
});

test('a curated blueprint beats random selections of the same size', () => {
  const recipes = JSON.parse(fs.readFileSync(path.join(ROOT, 'web/public/data/stacks.json'), 'utf8')).recipes;
  const blueprintScores = recipes.map((rec) => {
    const items = rec.components
      .filter((c) => c.found)
      .map((c) => ({ repo: catalog.byId.get(c.id), intent: c.intent, role: c.role }));
    return scoreStack(items).score;
  });

  // deterministic pseudo-random sample: every 97th row keeps this stable
  const sample = [];
  for (let i = 0; i < 400; i += 1) {
    const start = (i * 97) % (catalog.repos.length - 4);
    const four = catalog.repos.slice(start, start + 4);
    sample.push(scoreStack(four.map((r) => item(r, null))).score);
  }
  const randomMean = sample.reduce((s, v) => s + v, 0) / sample.length;
  const blueprintMean = blueprintScores.reduce((s, v) => s + v, 0) / blueprintScores.length;

  assert.ok(blueprintMean > randomMean + 15,
    `blueprints ${blueprintMean.toFixed(1)} vs random ${randomMean.toFixed(1)}`);
});

test('every published tool carries the inputs the engine needs', () => {
  const missingRole = catalog.repos.filter((r) => !r.role).length;
  const missingTier = catalog.repos.filter((r) => !r.licenseTier).length;
  assert.equal(missingRole, 0, `${missingRole} rows have no architectural role`);
  assert.equal(missingTier, 0, `${missingTier} rows have no licence tier`);
});
