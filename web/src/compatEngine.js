/**
 * AI ToolScour — prescriptive stack compatibility engine
 * =====================================================
 *
 * Answers the question the old score only pretended to answer: *will these
 * components actually work together?*
 *
 * The old metric scored every pair on language proximity, so two Python
 * services were "in-process compatible" (false) and adding a TypeScript
 * frontend lowered the score (backwards). This engine splits the problem:
 *
 *   1. ARCHITECTURE comes from the declared layers. A blueprint layer or a
 *      sandbox slot states its intent ("vector store", "serving engine",
 *      "chat UI"). Adjacency between intents is authored knowledge, not
 *      inferred from noisy taxonomy labels.
 *
 *   2. EVIDENCE comes from the tools. Shared interop protocols (OpenAI API,
 *      GGUF, OpenTelemetry, gRPC…), transport class (library vs service),
 *      license tier, shared accelerators and primitives.
 *
 * Consequences that the old model got wrong:
 *   - same language across a network boundary is worth nothing (services talk
 *     HTTP regardless), and only costs when a *library* must be bound in-process;
 *   - two components with the same role are alternatives, not partners;
 *   - a docs/skill-pack artefact cannot be a runtime layer;
 *   - a non-commercial licence is a hard production blocker;
 *   - an undeclared layer (an "auxiliary" slot) that duplicates a declared
 *     role is redundancy, and is penalised as such.
 *
 * Pure functions, no React, no DOM — tested directly by `web/tests/`.
 */

// ---------------------------------------------------------------------------
// Vocabulary
// ---------------------------------------------------------------------------

export const ROLE = {
  MODEL: 'model',
  SERVER: 'server',
  STORE: 'store',
  EMBEDDER: 'embedder',
  ORCHESTRATOR: 'orchestrator',
  SANDBOX: 'sandbox',
  ADAPTER: 'adapter',
  UI: 'ui',
  TRAINER: 'trainer',
  TRACER: 'tracer',
  EVAL: 'eval',
  GUARDRAIL: 'guardrail',
  ASR: 'asr',
  TTS: 'tts',
  VISION: 'vision',
  DOCS: 'docs',
};

/** Layer intents a stack can declare. `null` = auxiliary / undeclared. */
export const INTENT = {
  STORE: 'store',
  SERVING: 'serving',
  RETRIEVAL: 'retrieval',
  ORCHESTRATION: 'orchestration',
  FRONTEND: 'frontend',
  TRAINING: 'training',
  EVALUATION: 'evaluation',
  TRACING: 'tracing',
  GUARDRAILS: 'guardrails',
  SANDBOX: 'sandbox',
  PROTOCOL: 'protocol',
  MEDIA: 'media',
  BASE_MODEL: 'base-model',
};

/** Tool roles that honour each layer intent. */
export const ACCEPTS = {
  [INTENT.STORE]: [ROLE.STORE],
  [INTENT.SERVING]: [ROLE.SERVER, ROLE.MODEL],
  [INTENT.RETRIEVAL]: [ROLE.EMBEDDER, ROLE.STORE],
  [INTENT.ORCHESTRATION]: [ROLE.ORCHESTRATOR],
  [INTENT.FRONTEND]: [ROLE.UI],
  [INTENT.TRAINING]: [ROLE.TRAINER, ROLE.SERVER],
  [INTENT.EVALUATION]: [ROLE.EVAL, ROLE.TRAINER, ROLE.TRACER],
  [INTENT.TRACING]: [ROLE.TRACER, ROLE.EVAL],
  [INTENT.GUARDRAILS]: [ROLE.GUARDRAIL, ROLE.EVAL, ROLE.ORCHESTRATOR],
  [INTENT.SANDBOX]: [ROLE.SANDBOX],
  [INTENT.PROTOCOL]: [ROLE.ADAPTER, ROLE.ORCHESTRATOR],
  [INTENT.MEDIA]: [ROLE.ASR, ROLE.TTS, ROLE.VISION, ROLE.MODEL],
  [INTENT.BASE_MODEL]: [ROLE.MODEL, ROLE.TRAINER],
};

/** Intents that integrate directly with each other. Symmetric. */
const ADJACENT_INTENTS = [
  [INTENT.STORE, INTENT.SERVING],
  [INTENT.STORE, INTENT.RETRIEVAL],
  [INTENT.STORE, INTENT.ORCHESTRATION],
  [INTENT.STORE, INTENT.FRONTEND],
  [INTENT.RETRIEVAL, INTENT.SERVING],
  [INTENT.RETRIEVAL, INTENT.ORCHESTRATION],
  [INTENT.SERVING, INTENT.ORCHESTRATION],
  [INTENT.SERVING, INTENT.FRONTEND],
  [INTENT.SERVING, INTENT.TRACING],
  [INTENT.SERVING, INTENT.GUARDRAILS],
  [INTENT.SERVING, INTENT.MEDIA],
  [INTENT.SERVING, INTENT.SANDBOX],
  [INTENT.SERVING, INTENT.BASE_MODEL],
  [INTENT.ORCHESTRATION, INTENT.FRONTEND],
  [INTENT.ORCHESTRATION, INTENT.SANDBOX],
  [INTENT.ORCHESTRATION, INTENT.PROTOCOL],
  [INTENT.ORCHESTRATION, INTENT.TRACING],
  [INTENT.ORCHESTRATION, INTENT.EVALUATION],
  [INTENT.ORCHESTRATION, INTENT.GUARDRAILS],
  [INTENT.FRONTEND, INTENT.PROTOCOL],
  [INTENT.FRONTEND, INTENT.MEDIA],
  [INTENT.TRAINING, INTENT.BASE_MODEL],
  [INTENT.TRAINING, INTENT.EVALUATION],
  [INTENT.TRAINING, INTENT.STORE],
  [INTENT.MEDIA, INTENT.BASE_MODEL],
  [INTENT.MEDIA, INTENT.TRAINING],
  [INTENT.SERVING, INTENT.EVALUATION],
  [INTENT.SERVING, INTENT.TRAINING],
  [INTENT.TRAINING, INTENT.GUARDRAILS],
];

/** Observability layers attach to whatever runs: they are cross-cutting seams. */
const CROSS_CUTTING = new Set([INTENT.EVALUATION, INTENT.TRACING, INTENT.GUARDRAILS]);

const ADJACENCY = new Set(
  ADJACENT_INTENTS.flatMap(([a, b]) => [`${a}|${b}`, `${b}|${a}`])
);

/**
 * Directed data flow. Adjacency says two layers *can* integrate; the flow says
 * which one feeds the other. Ranks are the layer order a correct pipeline
 * follows, and a declared stack whose ranks go backwards is an inverted
 * pipeline — the UI calling the vector store before anything reads it.
 */
export const INTENT_FLOW = [
  [INTENT.BASE_MODEL, INTENT.TRAINING],
  [INTENT.BASE_MODEL, INTENT.SERVING],
  [INTENT.BASE_MODEL, INTENT.MEDIA],
  [INTENT.TRAINING, INTENT.SERVING],
  [INTENT.RETRIEVAL, INTENT.STORE], // embeddings are indexed into the store
  [INTENT.STORE, INTENT.SERVING],
  [INTENT.STORE, INTENT.ORCHESTRATION],
  [INTENT.RETRIEVAL, INTENT.ORCHESTRATION],
  [INTENT.SERVING, INTENT.ORCHESTRATION],
  [INTENT.SERVING, INTENT.FRONTEND],
  [INTENT.MEDIA, INTENT.FRONTEND],
  [INTENT.ORCHESTRATION, INTENT.FRONTEND],
  [INTENT.ORCHESTRATION, INTENT.SANDBOX],
];

/**
 * Canonical layer ranks. A stack should read upstream → downstream:
 *
 *   0 base-model → 1 training → 2 retrieval/store → 3 serving
 *   → 4 orchestration/protocol → 5 sandbox/frontend
 *
 * Every INTENT_FLOW edge must satisfy rank[from] <= rank[to] (asserted in
 * web/tests). Observability layers attach anywhere; media engines sit on both
 * ends of a pipeline (ASR before the LLM, TTS after it), so neither is ranked.
 */
export const INTENT_RANK = {
  [INTENT.BASE_MODEL]: 0,
  [INTENT.TRAINING]: 1,
  [INTENT.RETRIEVAL]: 2,
  [INTENT.STORE]: 2,
  [INTENT.MEDIA]: 2, // sits at the input or output end; see ORDER_EXEMPT
  [INTENT.SERVING]: 3,
  [INTENT.ORCHESTRATION]: 4,
  [INTENT.PROTOCOL]: 4,
  [INTENT.SANDBOX]: 5,
  [INTENT.FRONTEND]: 5,
};

/** Cross-cutting and bidirectional layers carry no fixed position. */
const ORDER_EXEMPT = new Set([INTENT.TRACING, INTENT.EVALUATION, INTENT.GUARDRAILS, INTENT.MEDIA]);

export const rankOf = (intent) => (intent && !ORDER_EXEMPT.has(intent) ? INTENT_RANK[intent] ?? null : null);

const areIntentsAdjacent = (a, b) => {
  if (!a || !b) return false;
  if (a === b) return true;
  if (CROSS_CUTTING.has(a) || CROSS_CUTTING.has(b)) return true;
  return ADJACENCY.has(`${a}|${b}`);
};

/** Should this pair be read as an integration seam at all? */
const isSeam = (a, b) => {
  if (!a || !b) return true; // undeclared structure: assume a seam, judge it softly
  return areIntentsAdjacent(a, b);
};

/**
 * Protocol-grade interop tags: implementing one of these means the other side
 * can talk to it without a bespoke adapter.
 */
const PROTOCOL_TAGS = new Set([
  'OpenAI API Compatible',
  'GGUF Ecosystem',
  'gRPC / Protobuf',
  'OpenTelemetry Native',
  'Docker / OCI Compliant',
  'Kubernetes Native',
  'LangChain Native',
  'LlamaIndex Native',
  'PostgreSQL Compatible',
]);

// ---------------------------------------------------------------------------
// Weights — every one is justified in docs/STACK_ARCHITECT_MODEL_2026-12-03.md
// ---------------------------------------------------------------------------

export const W = {
  BASE: 55,
  ADJACENT_INTENT: 15,
  UNRELATED_INTENT: -12,
  SAME_INTENT: 10,
  SHARED_INTEROP: 10,
  PROTOCOL_INTEROP: 6, // in addition to SHARED_INTEROP
  SHARED_ACCELERATOR: 4,
  SHARED_PRIMITIVE: 5,
  IN_PROCESS_SAME_LANG: 4,
  IN_PROCESS_OTHER_LANG: -15,
  LICENSE_NONCOMMERCIAL: -30,
  LICENSE_UNKNOWN: 0, // reported, not punished (NOASSERTION ≠ no licence)
  LICENSE_COPYLEFT_MIX: 0, // reported, not punished (depends on linking model)
  DOCS_COMPONENT: -35,
  REDUNDANT_ROLE: -18,
  LAYER_MISFIT: -8,
  ORDER_INVERSION: -5,
  ORDER_INVERSION_CAP: -15,
  MEAN: 0.7,
  WEAKEST: 0.3,
};

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

// ---------------------------------------------------------------------------
// Single seam
// ---------------------------------------------------------------------------

/**
 * @param {{role:string, artifact?:string, language?:string, licenseTier?:string,
 *          license?:string, compatibility?:string[], accelerators?:string[],
 *          primitives?:string[], id?:number}} a
 * @param {object} b
 * @param {{intentA?:string|null, intentB?:string|null}} [ctx]
 */
export function scorePair(a, b, ctx = {}) {
  const intentA = ctx.intentA ?? null;
  const intentB = ctx.intentB ?? null;
  const notes = [];
  const frictions = [];
  let score = W.BASE;

  // --- structural relationship -------------------------------------------------
  if (intentA && intentB && intentA === intentB) {
    score += W.SAME_INTENT;
    notes.push(`Same stage family (${intentA}) — distinct declared layers, so treated as parallel stages.`);
  } else if (intentA && intentB && areIntentsAdjacent(intentA, intentB)) {
    score += W.ADJACENT_INTENT;
    notes.push(`Declared adjacent layers (${intentA} ↔ ${intentB}): these integrate directly.`);
  } else if (intentA && intentB) {
    score += W.UNRELATED_INTENT;
    frictions.push({
      type: 'Unrelated layers',
      desc: `${intentA} and ${intentB} do not normally exchange data; confirm the path is real.`,
    });
  } else if (intentA || intentB) {
    // exactly one side declared: neutral structure, handled by stack-level checks
    notes.push('One side is an undeclared layer — structure is judged stack-wide.');
  }

  // --- interop evidence --------------------------------------------------------
  const compatA = new Set(a.compatibility || []);
  const compatB = new Set(b.compatibility || []);
  const shared = [...compatA].filter((t) => compatB.has(t));
  const protocols = shared.filter((t) => PROTOCOL_TAGS.has(t));
  if (shared.length) {
    score += W.SHARED_INTEROP;
    const bonus = protocols.length ? W.PROTOCOL_INTEROP : 0;
    score += bonus;
    notes.push(
      `Shared interop surface: ${shared.join(', ')}${protocols.length ? ' (protocol-grade)' : ''}.`
    );
  }

  // --- transport ---------------------------------------------------------------
  const inProcess = (c) => c.artifact === 'Library / SDK' || c.artifact === 'Framework';
  if (inProcess(a) || inProcess(b)) {
    const sameLang =
      (a.language || '').toLowerCase() === (b.language || '').toLowerCase() &&
      (a.language || '').toLowerCase() !== 'other';
    if (sameLang) {
      score += W.IN_PROCESS_SAME_LANG;
      notes.push(`In-process ${a.language} integration: no bridge needed.`);
    } else {
      score += W.IN_PROCESS_OTHER_LANG;
      frictions.push({
        type: 'In-process language boundary',
        desc: `${a.language || '?'} library inside a ${b.language || '?'} host needs bindings (FFI/PyO3/wasm) or a sidecar.`,
      });
    }
  }
  // Two services are NOT rewarded for sharing a language: they speak HTTP either way.

  // --- deployment cohesion -----------------------------------------------------
  const accA = new Set(a.accelerators || []);
  if ((b.accelerators || []).some((x) => accA.has(x))) {
    score += W.SHARED_ACCELERATOR;
    notes.push(`Both target the same accelerator class — one driver stack, one ops surface.`);
  }
  const primA = new Set(a.primitives || []);
  if ((b.primitives || []).some((x) => primA.has(x))) {
    score += W.SHARED_PRIMITIVE;
    notes.push(`Aligned engineering primitive(s): ${(b.primitives || []).filter((x) => primA.has(x)).join(', ')}.`);
  }

  return {
    score: clamp(Math.round(score), 5, 100),
    notes,
    frictions,
  };
}

// ---------------------------------------------------------------------------
// Whole stack
// ---------------------------------------------------------------------------

/**
 * @param {Array<{repo:object, intent?:string|null, role?:string, layerLabel?:string}>} items
 */
export function scoreStack(items) {
  const present = items.filter((it) => it && it.repo);
  const empty = {
    score: 0,
    grade: 'Empty',
    gradeKey: 'empty',
    pairs: [],
    notes: [],
    frictions: [],
    redundancy: [],
    misfits: [],
    orderViolations: [],
    coverage: { distinctRoles: 0, declaredIntents: 0, components: 0 },
  };
  if (present.length === 0) return empty;

  const roleOf = (it) => it.role || it.repo.role || null;
  const pairs = [];
  const frictions = [];

  for (let i = 0; i < present.length; i += 1) {
    for (let j = i + 1; j < present.length; j += 1) {
      const a = present[i];
      const b = present[j];
      if (a.repo.id != null && a.repo.id === b.repo.id) continue; // one tool, one layer
      const res = scorePair(
        { ...a.repo, role: roleOf(a) },
        { ...b.repo, role: roleOf(b) },
        { intentA: a.intent ?? null, intentB: b.intent ?? null }
      );
      // A stack is a set of seams, not a clique: two observability sidecars do
      // not integrate with each other, so that pair must not drag the score.
      const seam = isSeam(a.intent ?? null, b.intent ?? null);
      pairs.push({ a, b, seam, ...res });
      frictions.push(...res.frictions.map((f) => ({ ...f, pair: `${a.repo.name} ↔ ${b.repo.name}` })));
    }
  }

  const seamScores = pairs.filter((p) => p.seam).map((p) => p.score);
  let total;
  if (pairs.length === 0) {
    total = 50; // one tool, nothing to integrate with yet
  } else if (seamScores.length === 0) {
    // Nothing in this selection integrates with anything else.
    total = 40;
  } else {
    const mean = seamScores.reduce((s, v) => s + v, 0) / seamScores.length;
    const weakest = Math.min(...seamScores);
    total = W.MEAN * mean + W.WEAKEST * weakest;
  }

  // Redundancy: same tool role, and at least one of them sits in an undeclared
  // layer. Three declared training stages are fine; two vector stores with one
  // parked in "Auxiliary Layer" are not.
  const byRole = new Map();
  present.forEach((it) => {
    const r = roleOf(it);
    if (!r || r === ROLE.DOCS) return;
    if (!byRole.has(r)) byRole.set(r, []);
    byRole.get(r).push(it);
  });
  const redundancy = [];
  byRole.forEach((group, role) => {
    if (group.length > 1 && group.some((it) => !it.intent)) {
      redundancy.push({ role, members: group.map((it) => it.repo.name) });
    }
  });
  total += redundancy.length * W.REDUNDANT_ROLE;

  // --- licence, counted once per component (not once per pair) -----------------
  // Only an outright non-commercial licence is a hard blocker. "Unknown" is a
  // GitHub detection gap (NOASSERTION), not a missing licence, and copyleft
  // obligations depend on the linking model — both are reported, not punished.
  const nonCommercial = present.filter((it) => (it.repo.licenseTier || '') === 'Non-Commercial');
  const unknownLicense = present.filter((it) => (it.repo.licenseTier || '') === 'Unknown / Unspecified');
  const copyleft = present.filter((it) => (it.repo.licenseTier || '') === 'Copyleft');
  const docsComponents = present.filter((it) => roleOf(it) === ROLE.DOCS);

  total += nonCommercial.length * W.LICENSE_NONCOMMERCIAL;
  total += docsComponents.length * W.DOCS_COMPONENT;
  nonCommercial.forEach((it) => frictions.push({
    type: 'Non-commercial licence',
    pair: it.repo.name,
    desc: 'Licensed for non-commercial use only — blocks production deployment.',
  }));
  unknownLicense.forEach((it) => frictions.push({
    type: 'Unverified licence',
    pair: it.repo.name,
    desc: 'GitHub reports NOASSERTION/Unknown; confirm the SPDX terms before distribution.',
  }));
  copyleft.forEach((it) => frictions.push({
    type: 'Copyleft obligation',
    pair: it.repo.name,
    desc: 'Copyleft: distributing the surrounding service may trigger source obligations.',
  }));
  docsComponents.forEach((it) => frictions.push({
    type: 'Not a runtime component',
    pair: it.repo.name,
    desc: 'A docs / skill-pack artefact has no runtime surface to integrate with.',
  }));

  // Layer fit: a tool whose role the layer does not accept.
  const misfits = present
    .filter((it) => it.intent && roleOf(it) && !(ACCEPTS[it.intent] || []).includes(roleOf(it)))
    .map((it) => ({
      layer: it.layerLabel || it.intent,
      tool: it.repo.name,
      role: roleOf(it),
      accepts: ACCEPTS[it.intent] || [],
    }));
  total += misfits.length * W.LAYER_MISFIT;

  // --- declared order vs the intent DAG ---------------------------------------
  const orderViolations = [];
  const ranked = present
    .map((it) => ({ it, rank: rankOf(it.intent ?? null) }))
    .filter((x) => x.rank != null);
  for (let i = 0; i < ranked.length - 1; i += 1) {
    const from = ranked[i];
    const to = ranked[i + 1];
    if (from.rank > to.rank) {
      orderViolations.push({
        from: from.it.layerLabel || from.it.intent,
        to: to.it.layerLabel || to.it.intent,
        fromRank: from.rank,
        toRank: to.rank,
        tools: [from.it.repo.name, to.it.repo.name],
      });
    }
  }
  total += Math.max(W.ORDER_INVERSION_CAP, orderViolations.length * W.ORDER_INVERSION);
  orderViolations.forEach((v) =>
    frictions.push({
      type: 'Inverted layer order',
      pair: `${v.tools[0]} → ${v.tools[1]}`,
      desc: `${v.from} (rank ${v.fromRank}) is declared upstream of ${v.to} (rank ${v.toRank}); downstream data would flow backwards.`,
    })
  );

  const distinctRoles = new Set(present.map(roleOf).filter(Boolean)).size;
  const declaredIntents = present.filter((it) => it.intent).length;

  const final = clamp(Math.round(total), 5, 99);
  const graded = pairs.length === 0
    ? { grade: 'Add another component to score integration', gradeKey: 'single' }
    : gradeOf(final);
  return {
    score: final,
    ...graded,
    pairs,
    notes: [],
    frictions,
    redundancy,
    misfits,
    orderViolations,
    coverage: { distinctRoles, declaredIntents, components: present.length },
  };
}

export function gradeOf(total) {
  if (total >= 80) return { grade: 'Production-ready integration', gradeKey: 'ready' };
  if (total >= 65) return { grade: 'Viable — standard integration work', gradeKey: 'viable' };
  if (total >= 50) return { grade: 'Material integration work required', gradeKey: 'work' };
  return { grade: 'Not a coherent stack', gradeKey: 'incoherent' };
}

/** Slot intent for the interactive pool's fixed layers. */
export const SLOT_INTENTS = {
  'Vector / Knowledge Store': INTENT.STORE,
  'Inference / Serving Engine': INTENT.SERVING,
  'Agent Orchestration Runner': INTENT.ORCHESTRATION,
  'Chat UI / Frontend': INTENT.FRONTEND,
};

export function intentForSlot(roleLabel) {
  return SLOT_INTENTS[roleLabel] ?? null;
}
