# Stack Architect — prescriptive compatibility model (2026-12-03)

Replaces the runtime-adjacency score audited in
`docs/STACK_ARCHITECT_AUDIT_2026-12-03.md`. That audit measured what the old
number actually did: **91.5% of it was the programming language**, it graded 5 of
6 curated blueprints as failing, and it paid +25 for two Python *services* that
speak HTTP.

This model answers a different question — *will these components actually work
together?* — and it is allowed to say no.

```bash
node web/scripts/audit-compat.mjs            # acceptance report
node --test "web/tests/*.test.mjs"           # 17 behaviour + acceptance tests
```

---

## The split: architecture is declared, evidence is measured

The old engine inferred everything from the tools, so it had to guess what
"compatible" meant. This one separates the two halves:

**1. Architecture is declared.** A blueprint layer or a sandbox slot states its
intent — `store`, `serving`, `retrieval`, `frontend`, `orchestration`,
`training`, `tracing`, `evaluation`, `guardrails`, `sandbox`, `protocol`,
`media`, `base-model`. Adjacency between intents is authored knowledge:

```
store ↔ {serving, retrieval, orchestration, frontend}
serving ↔ {orchestration, frontend, tracing, guardrails, media, sandbox, base-model}
training ↔ {base-model, evaluation, store, media}
tracing / evaluation / guardrails  → cross-cutting: they attach to anything that runs
```

Two layers with no edge are **not scored as a seam** — an observability sidecar
and a vector store do not integrate, and the stack should not be punished for it.
Transitive pairs are excluded from the mean; only real seams count.

**2. Evidence comes from the tool.** Per component the engine reads:

| Signal | Source | Why it predicts integration |
|---|---|---|
| Interop protocols | `compatibility[]` (OpenAI API, GGUF, gRPC, OpenTelemetry, Docker/OCI, PostgreSQL…) | If both sides implement the same protocol, there is no adapter to write |
| Transport class | `artifact` (Library/SDK, Framework vs Application/Service) | A library is bound in-process; a service is called over the network. This is the **only** case where language matters |
| Licence tier | `license_intel.tier` (Permissive / Copyleft / Unknown / Non-Commercial) | Non-commercial blocks production; NOASSERTION is a detection gap, not a licence |
| Architectural role | `pipeline/compat_roles.py` → `role` | Detects redundancy, layer misfits, and docs masquerading as runtime |
| Deployment cohesion | `accelerators[]`, `primitives[]` | One driver stack, one ops surface |

### Weights

| Rule | Points |
|---|---|
| Base for a declared adjacent seam | 55 |
| Declared adjacent layers | +15 |
| Same declared intent (parallel stage) | +10 |
| Unrelated declared layers | −12 (and excluded from seams) |
| Shared interop surface | +10 |
| …of which protocol-grade (OpenAI API, gRPC, OTel, GGUF…) | +6 |
| Shared accelerator class | +4 |
| Shared engineering primitive | +5 |
| In-process library, same language | +4 |
| In-process library, different language | −15 |
| Two services, same language | **0** (HTTP is HTTP) |
| Non-commercial licence, per component | −30 |
| Documentation / skill pack as a component | −35 |
| Redundant role (same role, undeclared layer) | −18 |
| Tool whose role the layer does not accept | −8 |
| Layer declared out of order (inverted pipeline) | −5, capped at −15 |
| Orphan layer (no flow edge to or from it) | −8 |
| Terminal layer (frontend) with no upstream feed | −8 |
| Producer (store / retrieval) nothing consumes | −5 |
| Stack split into disconnected groups | −5 per extra group, topology total capped at −25 |

Stack total = `0.7 × mean(seams) + 0.3 × weakest seam`, then stack-level
penalties. Bands: **≥80** production-ready · **65–79** viable, standard
integration work · **50–64** material work required · **<50** not a coherent
stack.

### Order is validated against the intent DAG

Adjacency says two layers *can* integrate; flow says which one feeds the other.
`INTENT_FLOW` is a directed acyclic graph (asserted in the tests) and
`INTENT_RANK` is the layer order a correct pipeline follows:

```
0 base-model → 1 training → 2 retrieval / store / media
            → 3 serving → 4 orchestration / protocol → 5 sandbox / frontend
```

Every flow edge must satisfy `rank[from] <= rank[to]` — so the table and the
edges cannot drift apart without a test failing. A declared stack is checked for
monotonic ranks in declaration order; each step backwards is an **inverted
pipeline** and costs 5 points (cap 15), with the offending pair named:

> *Inverted layer order* — `open-webui → vllm`: "frontend (rank 5) is declared
> upstream of serving (rank 3); downstream data would flow backwards."

Same four tools, two declarations: canonical **70**, reversed **60** with two
inversions. That is the difference between "the seams are weak" and "you drew
the pipeline upside down".

**Exempt by design.** Traces, evaluations and guardrails are cross-cutting —
they attach to any stage and are skipped by the check. Media is exempt too but
*not* unranked: ASR runs before the model and TTS after it, so a single position
would be wrong either way. Both exemptions are explicit, not accidents.

Three curated blueprints failed this check when it was introduced and were
re-authored in canonical order rather than exempted: RAG now declares
retrieval → store → serving → frontend, the code swarm declares model server →
agent → sandbox → review, and edge vision quantises before it serves.

The voice blueprint gained a fourth declared layer while this was being written:
its streaming backend is an `api` (rank 4), not a second serving engine. The
index holds no tool for that slot, so it is printed as a reference component and
left out of the score — labelled, never silently swapped for something else.

### Topology: the stack is a graph, not a list

Order catches a pipeline drawn upside down. It cannot catch a stack that is
locally monotonic and globally broken — `trainer`, then a vector store, is in
perfect rank order and still two systems that will never exchange a byte. So the
declared intents are also assembled into a directed graph, and the graph is what
gets scored:

- **edges** — `u → v` when `v` is reachable from `u` in `INTENT_FLOW` (so a
  store feeds a frontend transitively, through the serving layer in between);
- **orphans** — a layer with no edge in either direction;
- **unfed terminal** — a `frontend` nothing can feed;
- **unconsumed producer** — a `store`/`retrieval` that feeds nothing;
- **disconnected groups** — weakly connected components, union-find over the
  undirected projection.

One defect is billed once: a layer that is fully isolated is an orphan, and only
non-isolated terminals/producers get the unfed/dangling labels; a one-layer
stack is never called an orphan because it has nothing to connect *to*.

```
trainer(training) + db(store)   ranks 1 → 2, zero inversions, seams rate 70
                                → 2 groups: orphan trainer −8, unconsumed
                                  producer −5 → 57 / 100
db + srv + ui                   → 3 layers, 3 feed paths, 1 group → 70 / 100
```

That closes the last structural gap from the audit. `store, serving, store` is
caught from both sides: the seams are fine (70/65/70) but the duplicate slot is
redundant (−18) and the second store inverts the order (−5), so it lands at 44 —
while the topology reports one connected graph, which is the honest reading: the
stack is wired, it is just wired twice. The case nothing else could see — two
layers in perfect rank order that can never feed each other — is now the
topology's own: 0 inversions, 2 groups, named frictions, 57.

---

## What it does with the same inputs the audit used

| Case | Old score | New score | Old grade | New grade |
|---|---|---|---|---|
| Enterprise Private RAG (blueprint) | 42 | **70** | Friction Detected | Viable |
| Autonomous Code Refactor Swarm | 42 | **70** | Friction Detected | Viable |
| On-Device Edge Vision Pipeline | 28 | **70** | High Coupling / Licence Conflict | Viable |
| Autonomous Local Voice Agent | 46 | **67** | Friction Detected | Viable |
| Domain Fine-Tuning Foundry | 65 | **67** | Production Viable | Viable |
| Agentic Observability Lab | 43 | **70** | Friction Detected | Viable |
| RAG core + Svelte frontend | 42 (was 60 without the UI) | **70** | Friction Detected | Viable |
| Two vector databases | 73 ("High Synergy") | **37** | High Synergy | Not a coherent stack |
| vLLM + TGI + TensorRT-LLM | 70 | **48** | Production Viable | Not a coherent stack |
| Two markdown collections | 65 | **5** | Production Viable | Not a coherent stack |
| Same RAG, declared backwards | 42 (order ignored) | **60** (2 inversions) | Friction Detected | Not a coherent stack |
| Trainer + vector store (monotonic, disconnected) | n/a (order-only check) | **57** (2 groups) | — | Friction Detected |
| Random 4-tool selection | ~38 mean, 95% in failure grades | **28.1 mean, max 57** | — | — |

The last row is the one that matters: a curated stack (mean **69.0**) now stands
clear of anything you could throw together (mean 28.1, best of 500 draws 57).

## Data contract changes

`catalog-packed.json` rows go from 15 to **18 columns**:

```
[15] role_id      → `roles` dictionary   (16 architectural roles)
[16] lic_tier_id  → `license_tiers` dictionary
[17] compatibility[]                     (raw protocol strings, mostly empty)
```

Cost: **800.3 → 827.9 KB gzip** (44.5% → 46.0% of the 1.8 MB budget). The
`compatibility` column is what makes the +16 interop signal real; the audit
found the old +12 dimension had never fired once because the field never left
the Tier-2 shards.

The CI validator now asserts 18 columns and the presence of both dictionaries,
so a future repack cannot silently drop the engine's inputs.

---

## Where this model can still be wrong (read before trusting a number)

1. **Role classification is ~95%, not 100%.** Measured against 40 hand-labelled
   tools (`pipeline/tests/test_compat_roles.py`, fails below 88%). A misfiled
   tool produces a wrong layer-fit warning or a missed redundancy. The tests
   ship the labelled set so drift is visible.
2. **Intent adjacency is authored.** "Store integrates with serving" is a design
   statement, not a measurement. It is deliberately coarse.
3. **`artifact` is noisy** in the taxonomy (vLLM is filed as "Model / Weights").
   Transport class only *subtracts* when a library is genuinely in-process, so
   the failure mode is a missed bonus rather than a false penalty.
4. **NOASSERTION ≠ no licence.** Unknown licences are reported, not scored.
   Only Non-Commercial is treated as a hard blocker.
5. **No version compatibility, no API contract, no cost model.** The engine
   cannot know that library X needs vLLM ≥ 0.6.
6. **Topology is derived, not observed.** Edges come from the declared intents
   by transitive closure of `INTENT_FLOW`, so the graph is only as good as the
   declaration — a stack whose layers are declared correctly but wired through a
   component the index has never seen will look connected. Conversely, two
   layers with no *declarable* relationship are called disconnected even if a
   human would glue them with a script. It also cannot see partial wiring: a
   producer that feeds one consumer counts as consumed, however many it should
   feed.

## Files

| Path | Role |
|---|---|
| `pipeline/compat_roles.py` | 16-role classifier (weighted text signals + subsystem map) |
| `pipeline/tests/test_compat_roles.py` | labelled-set accuracy guard (≥88%) |
| `web/src/compatEngine.js` | scoring model (pure, no React) |
| `web/tests/compatEngine.test.mjs` | 17 behaviour + acceptance tests |
| `web/scripts/audit-compat.mjs` | the report behind every number above |
| `pipeline/shard_builder.py` | emits role / licence tier / compatibility into Tier-1 |
| `pipeline/generate_stacks.py` | declares layer intents, validates against the published index |
