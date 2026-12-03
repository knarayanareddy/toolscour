# Stack Architect & Architectural Compatibility Score — Audit (2026-12-03)

Scope: does the compatibility engine do what the product claims, on all 11,607
published entries and on the six blueprints it ships?

> **Superseded (same day):** the metric described here was replaced by the
> prescriptive engine in `docs/STACK_ARCHITECT_MODEL_2026-12-03.md` (PR #71).
> These findings are the record of *why* it was replaced, and the numbers are
> preserved as historical evidence.

Everything below was reproducible offline with the harness that this change
retired (`pipeline/audit_stack_scoring.py`, since deleted).

The harness ports `pair_score()` 1:1 from `web/src/AIStackArchitect.jsx` and
fails if the JSX constants drift away from the port, so the numbers describe the
shipped behaviour rather than a re-implementation.

---

## Verdict

The engine is **arithmetically sound but semantically mislabelled**. It is
bounded, deterministic, and free of the saturation bug it replaced (§5 of
`FEATURE_REVIEW.md`). What it measures, however, is *runtimes that look alike*,
not *architectures that fit together*. On real, coherent stacks it produces the
opposite of the intended signal: it grades five of the six curated "verified"
blueprints as failing, and awards its highest scores to pairs of tools you would
never run together.

Three defects were unambiguous enough to fix in this change (P0). The scoring
model itself needs a decision before it is rewritten (P1/P2).

---

## What is actually correct

| Property | Status |
|---|---|
| Total is bounded (0.7·mean + 0.3·weakest, clamp 5–99) | ✅ no size-driven saturation |
| Weights are deterministic — same pair always scores the same | ✅ (24 distinct values, stable) |
| Every shipped blueprint resolves to the intended *canonical* repo | ✅ 24/24 before this change, `ollama/ollama` not `jmorganca/ollama` |
| Weakest-links dominate — one bad seam sinks the score | ✅ verified (a 10 drags a 73 stack to 42) |
| Grade bands are monotonic and recolour correctly | ✅ |
| License asymmetry is a real architect concern | ✅ intent, ❌ implementation (F6) |
| Blueprint prose matches its components | ⚠️ 2/6 mismatched (F4) |

---

## F1 · 91.5% of the score is decided by the programming language

Across 200,000 random catalog pairs, the signals that fire:

| Signal | Weight | Fires on |
|---|---|---|
| IPC bridge (different language) | −10 | 69.8% |
| Same language | +25 | 22.4% |
| License asymmetry | −20 | 14.4% |
| Same subsystem | +8 | 7.9% |
| Python ↔ native | +18 | 7.9% |
| Shared primitive | +15 | **1.2%** |
| Shared accelerator | +20 | **0.1%** |

**78.3%** of pairs have no accelerator, primitive, or subsystem overlap at all.
The engine's only inputs with real coverage are `language` (100%) and `license`
(100%); hardware is present on 492 of 11,607 rows (4.2%), primitives on 2,376
(20.5%).

Consequence: the score is a language-clustering coefficient wearing a hardware
badge. The Domain Fine-Tuning Foundry blueprint (transformers + unsloth +
DeepSpeed + TRL) scores **65 on all six pairs** — not because the tools were
found to fit, but because all four are Python. A structurally identical stack in
four runtimes would score ~35.

## F2 · The `compatibility` dimension is dead code (P1)

The UI advertises "shared interop surface: OpenAI API, HF, GGUF, LangChain" and
weights it +12. It has **never fired for any pair**:

- Tier-1 rows (`catalog-packed.json`) have no `compatibility` field.
- `App.jsx` unpacks 15 columns and never sets it.
- `AIStackArchitect.jsx:280` reads `a.compatibility` → always `[]`.

2,170 published tools (18.7%) *do* carry `compatibility` in their Tier-2 shard —
the data exists and is stranded behind the tier boundary. Plumbing it through
would change scores for a fifth of the catalog, which is why it belongs with the
weight recalibration rather than on its own.

## F3 · Identical subsystem is scored as synergy; it usually means "alternative"

Two tools in the same domain *and* subsystem are normally substitutes, not
complements — two vector databases, two agent frameworks, two observability
backends. The engine awards +8 for that and, in practice, prefers it:

| Pair class | Mean score | ≥75 | <40 |
|---|---|---|---|
| Same domain + same subsystem | **52.0** | 5.8% | 48.3% |
| Whole catalog | 38.0 | 0.3% | 29.6% |

Δ = **+14.1** for being interchangeable. `lancedb × qdrant` = 73
("High Synergy") — a database you would never run beside itself.

The design's own acceptance test in `FEATURE_REVIEW.md` §5 encodes this:
"vLLM/TGI/TensorRT-LLM serving stack → 82" is *three mutually exclusive serving
engines*. Re-run today it scores 70 (vLLM × TensorRT-LLM = 85, sharing CUDA).
The inversion predates the current code and was validated with it.

## F4 · The normal polyglot architecture is penalised

The canonical AI product is a Rust/Go store behind a Python model server behind
a TypeScript/Svelte UI. Every one of those seams is a cross-language pair, worth
−10 each:

| Stack | Score | Grade |
|---|---|---|
| LanceDB + vLLM + BGE (core) | 60 | Production Viable |
| + Open WebUI (Svelte) — the actual product | **42** | Architectural Friction Detected |
| + Langfuse (TypeScript) | **41** | Architectural Friction Detected |

Adding a correctly decoupled frontend *lowers* the architectural score. Same for
the six shipped blueprints:

| Blueprint | Score | Grade |
|---|---|---|
| Domain Fine-Tuning Foundry | 65 | Production Viable |
| Autonomous Local Voice Agent | 46 | Architectural Friction Detected |
| Agentic Observability Lab | 43 | Architectural Friction Detected |
| Enterprise Private RAG | 42 | Architectural Friction Detected |
| Autonomous Code Refactor Swarm | 42 | Architectural Friction Detected |
| On-Device Edge Vision Pipeline | **28** | High Coupling / License Conflict |

**5 of 6 fail.** The first-paint default pool (LanceDB + vLLM + LangGraph +
Open WebUI) shows **42 / "Architectural Friction Detected"** to every visitor —
and it is the stack the product itself recommends.

The deeper modelling error: `pair()` never receives the *role* of either
component. It cannot distinguish "vector DB + embedder" (complementary) from
"vector DB + vector DB" (redundant), so it uses subsystem identity as a proxy —
which has the sign backwards.

## F5 · The blueprint integrity bug (fixed in this change)

`generate_stacks.py` resolved roles against the **raw corpus** (18,883 rows,
including non-AI repositories retained for traceability) while the explorer only
renders the **published index** (11,607). One component fell through:

```
Autonomous Local Voice Agent → Streaming Backend API → fastapi/fastapi
  domain: "Other / General"  →  excluded by the AI gate  →  never published
```

`resolveRecipe()` found no match and fell back to a random repo:

```
mount #1: Streaming = ggml-org/llama.cpp      (duplicated an existing layer)
mount #2: Streaming = firecrawl/firecrawl
mount #3: Streaming = AUTOMATIC1111/stable-diffusion-webui
```

So a "verified blueprint" showed a different tool on every mount, the header
claimed "deterministic pairwise verification", and Copy Blueprint silently
dropped the layer.

Fixes: recipes now resolve against the published index; an unmatched layer is
kept as a named *reference component* ("fastapi — not in the AI index") rather
than invented; `Math.random()` is gone from component selection; the copy text
includes reference components. Locked by `pipeline/tests/test_stacks.py` (5 tests:
published-resolvability, reference naming, per-recipe uniqueness, resolved-count
consistency, narrative completeness).

## F6 · License logic is substring matching, and it is wrong in both directions

`license_intel {tier, commercial, risk}` exists on 100% of records and is unused
here; the check is `"gpl" in license`.

| Case | Penalty | Correct? |
|---|---|---|
| MIT vs Apache-2.0 | no | ✅ |
| Apache vs AGPL-3.0 | yes | ✅ |
| MPL-2.0 vs GPL-3.0 (real conflict) | yes | ✅ but only via asymmetry, not MPL |
| LGPL-3.0 vs GPL-3.0 (permitted combination) | **yes** | ❌ false positive |
| CC-BY-NC vs Apache (non-commercial) | **no** | ❌ missed entirely |
| Unknown / NOASSERTION vs anything | no | ❌ 20.3% of the catalog (2,351 rows) is scored as permissive |

It also applies a blanket −20 regardless of the linking model: a GPL CLI talking
to an Apache service over HTTP is dinged exactly like statically linked code.
That single rule penalises 14.4% of all pairs.

## F7 · Non-code entries are scoreable as architecture (P1)

839 rows (7.2%) are Markdown/HTML/notebook collections — tutorial repos, awesome
lists, skill packs. They occupy stack slots and score like services:
`microsoft/generative-ai-for-beginners + rasbt/LLMs-from-scratch` = **65**,
"Production Viable (Standard IPC)", for two markdown collections. The `artifact`
class (Application / Library / Model / Agent Skill Pack) exists in Tier-2 and is
never consulted.

## F8 · The same tool can fill two layers (fixed in this change)

Nothing prevented selecting one repo in two slots; the self-pair scored
`lancedb × lancedb` = **73 / High Synergy** (same language + same subsystem +
same primitives, all trivially true). Now skipped in the matrix; a pool holding
one distinct tool correctly reports "add another tool to score synergies".

## F9 · Grade labels misattribute cause

Everything under 40 is "High Coupling / **License Conflict**", even when no
license is involved (the Observability Lab, 43, is all-permissive and shows
"friction"; the Edge Vision pipeline, 28, is the only one with a genuine
copyleft issue — Ultralytics AGPL). Conversely "Production Viable (Standard IPC)"
is the *fallback* label, so the default reading of the badge is optimism: a
random 4-tool stack lands in a failure grade 95% of the time and in "Production
Viable" 5%, but the single most common single label users see for an unremarkable
stack is "Standard IPC".

---

## Numbers, all at once

| Metric | Value |
|---|---|
| Published tools audited | 11,607 |
| Rows with accelerators / primitives | 492 (4.2%) / 2,376 (20.5%) |
| Rows with `compatibility` (Tier-2 only) | 2,170 (18.7%) |
| Pairs decided by language alone | 91.5% |
| Pairs with hardware evidence | 0.1% |
| Random 4-tool stacks graded "Production Viable" | 5.2% |
| Curated blueprints below "Production Viable" | 5 of 6 |
| Default first-paint stack | 42 / "Architectural Friction Detected" |
| Substitutability bonus (same subsystem vs baseline) | +14.1 |
| Unknown-license rows scored as permissive | 2,351 (20.3%) |
| Blueprint components not in the published index | 1 of 24 (fixed) |
| **Tests** | 32 passing (5 new) |

---

## Fix ladder

**P0 — shipped in this change (no scoring semantics touched)**

1. Blueprints resolve against the published index; unresolved layers labelled.
2. Deterministic component selection; no random substitution.
3. Self-pairs excluded; copy text faithful.
4. Regression tests for all of the above.

**P1 — needs one design decision, then it is mechanical**

5. **Rebalance the metric around role fit, not language.** Pair weight comes from
   `artifact` + role adjacency (store ↔ embedder ↔ server ↔ UI is complementary;
   store ↔ store is redundant). Language becomes a *transport* attribute
   (−10 for cross-process, and only when the tool is a library rather than a
   service), not a +25 proxy for "same runtime".
6. **Stop rewarding subsystem identity**; reverse it to a redundancy penalty.
7. **Plumb `compatibility` into Tier-1** (+≈8 KB gzip) so the +12 dimension the
   UI already advertises actually fires — together with 5, not before it.
8. **Replace the license substring with `license_intel.tier`**, add MPL and
   non-commercial handling, and make the penalty conditional on artifact class
   (library vs service).
9. **Recalibrate the bands** so a coherent, multi-runtime stack lands in
   "Production Viable" and a redundant one does not; re-validate against the
   six blueprints as acceptance tests, not random draws.

**P2 — positioning**

10. Whether the score should be *advisory* ("integration seams") or *prescriptive*
    ("will these work together") changes the copy, the grade names, and whether
    a missing layer is acceptable. Worth deciding before P1 lands.

Until P1, the honest description of the current number is: **runtime adjacency +
license reciprocity**, not architectural compatibility. The README and the UI
panel say "hardware, primitive, and license compatibility"; measured, those are
0.1%, 1.2%, and 14.4% of pairs.
