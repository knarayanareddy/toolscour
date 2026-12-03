# AI ToolScour — End-to-End Review (2026-12-03)

*Scope: full repository structure, data methodology, pipeline health, frontend,
CI status, and the bulk "latest tools" ingestion performed this session.*

---

## 1. Repository structure

```
toolscour/
├── .github/workflows/deploy.yml      # Pages deploy + daily cron harvest (02:00 UTC)
├── docs/
│   ├── AI_TOOLS_METHODOLOGY_BLUEPRINT.md  # System spec (5-agent architecture)
│   ├── DESIGN.md                          # Locked "Paper Atlas" design tokens
│   ├── FEATURE_REVIEW.md                  # Feature scorecard + bug triage log
│   ├── UI_EXPERT_REVIEW.md                # 3-round expert UI audit (slop removal)
│   └── END_TO_END_REVIEW_2026-12-03.md    # This document
├── pipeline/
│   ├── taxonomy_ai.py          # Agent 2: cognitive taxonomy + ELI5 engine (881 lines)
│   ├── harvest_ai_tools.py     # Agent 1: multi-source harvester (GraphQL + HF)
│   ├── scale_10k.py            # Agent 1 scale mode: micro-star slices vs 1k cap
│   ├── shard_builder.py        # Agent 3: two-tier compact sharder
│   └── generate_stacks.py      # Agent 5: stack blueprint generator (6 recipes)
├── web/
│   ├── public/
│   │   ├── catalog-packed.json     # Tier 1: dict-encoded 15-col rows (search + galaxy)
│   │   ├── catalog-stats.json      # Badge stats (total, domains, gzip budget)
│   │   ├── repos.json              # Canonical enriched corpus (source of truth)
│   │   └── data/details/*.json     # Tier 2: 11 lazy-loaded domain shards
│   └── src/
│       ├── App.jsx                 # Catalog explorer + Model Inspector (1,311 lines)
│       ├── Graph3DExplorer.jsx     # 3D galaxy canvas, 60 FPS, no Three.js (914 lines)
│       ├── AIStackArchitect.jsx    # Stack sandbox + compatibility engine (834 lines)
│       ├── Stack3DVisualizer.jsx   # Stack constellation renderer (354 lines)
│       └── main.jsx / index.css
└── README.md
```

**Stack:** React 18 + Vite 6 + Tailwind 3, zero backend, $0 static hosting
(GitHub Pages). JS bundle 258 KB (74 KB gzip). Tier-1 index 997 KB gzip
(55% of the 1.8 MB budget). No test suite exists — validation is via
pipeline assertions + build smoke checks (added this session).

---

## 2. Methodology (as previously established)

The repo follows the GitScour-derived **two-tier sharded methodology** with a
five-agent persona split (Blueprint §4):

| Agent | Role | Implementation |
|---|---|---|
| 1 · Harvester | Discover ≥500★ AI repos | `harvest_ai_tools.py` (GraphQL topic slices + star windows + HF Hub), `scale_10k.py` (micro-star slices to beat the 1,000-result search cap) |
| 2 · Taxonomy | Classify + enrich | `taxonomy_ai.py`: weighted topic scoring (topic hit = 3×, text hit = 1×), regex lexicons for accelerators/quantization/primitives, license risk tiers, deterministic hash-seeded ELI5, hand-curated landmark overrides |
| 3 · Sharder | Compress for static hosting | `shard_builder.py`: Tier-1 dictionary-encoded rows + Tier-2 per-domain shards |
| 4 · 3D Galaxy | Spatial exploration | `Graph3DExplorer.jsx`: custom Canvas projection, domain clusters, fly-to camera |
| 5 · Stack Architect | Pair tools into blueprints | `generate_stacks.py`: 6 recipes resolved by name against the live corpus |

**Ingestion loop:** harvest → normalize/dedupe (canonical `owner/repo`,
≥500★ floor) → `merge_with_existing` (idempotent, never deletes) →
enrich → shard → stacks → commit. A daily external bot
(`repo_maintainer.py --mode curate`) runs the same harvester and opens
`chore/daily-curation-YYYY-MM-DD` PRs (~+30 tools/day, Jev quality gate).
The Pages workflow re-harvests ephemerally on every push + daily cron.

---

## 3. Findings

### 🔴 Critical — fixed this session

1. **AI-gated star windows silently returned 0 results.**
   `scale_10k.py` Tier A and the new `AI_GATED_WINDOWS` used a long
   parenthesized OR-group with quoted phrases. Empirically verified
   (2026-12-03) against GitHub GraphQL search:
   - full query must stay under **256 chars** (was 341),
   - parenthesized OR groups cap at **6 terms** (7+ → silent 0),
   - **quoted phrases inside OR groups break the query** (→ 0).
   The 6-term single-word qualifier `(llm OR gpt OR chatgpt OR agentic OR
   embeddings OR rag)` restores the bands (150 repos/band). This bug meant
   the scale pipeline's Tier A had likely never contributed — Tier B/C
   carried all growth.
2. **Hugging Face records bypassed enrichment.** `harvest_huggingface()`
   appended raw dicts without `enrich_repository_record()`, so 352 HF
   entries had no domain/artifact/beginner_intel/license_intel in
   `repos.json` and landed in the "Other" pseudo-domain (Tier-1) while
   Tier-2 defaulted them to Foundation — inconsistent. Now enriched.
3. **CI deploy flake — two distinct failure modes, both fixed.**
   - *Attempt 1* (run 46994433098): `deploy-pages` failed with
     *"No artifacts named github-pages were found"* — transient GitHub
     infra. Fixed by splitting `build` → `deploy` → `deploy-retry` so a
     transient failure retries against the persisted artifact.
   - *Attempt 2* (re-run of the same run): re-running re-uploads the Pages
     artifact, so the run ends up with **two** artifacts named
     `github-pages` and `deploy-pages` fails with *"Multiple artifacts
     named github-pages were unexpectedly found (count 2)"*. Fixed by
     purging stale `github-pages` artifacts for the run before uploading
     (`actions: write` + a `gh api` sweep with `continue-on-error`).
   Also added index validation, build-output verification, and a 45-min
   timeout.

### 🟡 Significant — mitigated / documented

4. **Non-AI pollution at the top of the corpus.** Bare star windows
   (`stars:>30000` with no AI qualifier) admit generic mega-repos
   (`linux`, `react`, `vue`, `build-your-own-x` 566k★) which the taxonomy
   fallback then files under Foundation Models (58% of corpus). New bulk
   runs use `--no-legacy-windows` (AI-gated + freshness windows only);
   legacy windows remain available for continuity. A full fix requires a
   taxonomy fallback change (zero-signal → Other/General) + corpus
   re-classification — recommended as a follow-up, not done silently here.
5. **Missing 2025–2026 discovery topics.** The harvester predated the
   agent-skills / A2A / vibe-coding wave. Added 40 topics
   (`agent-skills`, `claude-skills`, `codex-skills`, `a2a`, `vibe-coding`,
   `opencode`, `openclaw`, `deepseek`, `qwen`, `gemini-cli`, `claude-code`,
   `cursor`, `windsurf`, `goose`, `computer-use`, `browser-agent`, …)
   plus `pushed:>=2026-01-01` freshness slices — the "latest tools" path.
6. **No parallel bulk mode.** Harvest was strictly sequential
   (~10 min CI runs). Added `--parallel N` (thread pool, per-query local
   dicts merged in the main thread) + 403/429 retry with exponential
   backoff. CI now runs `--parallel 4`.
7. **No integrity/budget enforcement.** `shard_builder` now asserts
   15-column schema, ≥500★ floor, Tier-1/Tier-2 count parity, warns over
   the 1.8 MB gzip budget, and prunes stale domain shards. CI validates
   the packed index before building.

### 🟢 Strengths (keep)

- Two-tier design is sound: 15k tools searchable in-browser, Tier-1 at
  55% of gzip budget, Tier-2 lazy-loaded per domain.
- Deterministic, LLM-free enrichment (hash-seeded ELI5) — $0, reproducible,
  no API churn between re-harvests.
- Idempotent merge + canonical dedupe makes bulk re-runs safe.
- Paper Atlas design system is genuinely locked (tokens in Tailwind config,
  spectrum v4 with zero violet) — rare discipline for an AI-generated repo.
- Stack blueprints resolve 6/6 roles against the live corpus every run.

### ⚪ Known issues (not changed this session)

- **Stale tail:** 3,259 repos last pushed >2y ago remain (merge never
  prunes). Recommend a `--prune-stale` mode (e.g. drop >3y inactive
  <1k★) behind a flag.
- **HF star semantics:** HF `stars` = likes, `forks` = downloads//1000 —
  not comparable to GitHub counts. Documented in README Data-as-API.
- **DESIGN.md drift:** §3 still names Bricolage Grotesque; v3 ships
  Fraunces (fixed this session).
- **Monolith components:** `App.jsx` (1,311 lines) and
  `Graph3DExplorer.jsx` (914) are the maintenance hotspots; no code
  splitting, no error boundary. Bundle is still lean (74 KB gzip).
- **No tests:** pipeline has no unit tests. The new shard assertions +
  CI validation are the safety net until tests exist.

---

## 4. Bulk ingestion performed (2026-12-03)

Same methodology as the daily curation bot (harvester → merge → shard →
stacks), run in parallel bulk mode with the expanded 2025–2026 topic set,
AI-gated star bands, and freshness slices:

| Metric | Before | After | Δ |
|---|---|---|---|
| Corpus (`repos.json`) | 13,652 | **15,009** | **+1,357 (+9.9%)** |
| Unenriched records | 352 | **0** | HF backfill |
| Domains (incl. "Other") | 11 | **10** | pseudo-domain eliminated |
| Tier-1 gzip | 902 KB | 998 KB | 55% of budget |
| New skill packs | 685 | 789 | +104 |
| Stacks resolved | 6/6 | 6/6 | — |

New-tool composition: Agentic 540 (39%), Foundation 515, Robotics 129,
CodeGen 76, Inference 36, Fine-Tuning 24, Edge 20, RAG 17, Creative 16,
DevTools 9. **72% (994/1,382 gross-new) were pushed within 180 days** —
genuinely the latest wave. Top new entries: `warpdotdev/warp` (66k★),
`hindsightai/hindsight` (64k★), `emilkowalski/skills` (62k★).

HF Hub harvest was unavailable from the sandbox (network allowlist) —
existing HF records were preserved via merge. The 352 legacy HF records
already in the corpus were retroactively re-enriched in place, which
emptied the "Other" pseudo-domain (11 → 10 domains) and let
`shard_builder` prune the orphaned `other-general.json` shard.

Post-ingest verification:
- Tier-1 ↔ Tier-2 referential integrity: **15,009/15,009 rows resolve**
  to a deep record in their domain shard.
- All domain/language/subsystem dictionary indices resolve; every row ≥500★.
- `catalog-stats.json`: `{"total":15009,"domains":10,"subsystems":51,
  "min_stars":500,"gzip_kb":997.8}`.
- Production build green (1,564 modules, JS 258.66 kB / 74.14 kB gzip).
- `vite preview` smoke test: `/`, `/catalog-packed.json`,
  `/catalog-stats.json`, `/data/details/*.json`, `/data/stacks.json`
  all return 200; 10 shards only (no orphan).

---

## 5. CI status

- **Before:** 9/10 recent runs green; latest scheduled run failed at the
  deploy step (transient artifact-fetch flake, build itself passed).
- **After:** workflow restructured (build → deploy → deploy-retry),
  parallel harvest, index validation, build verification. Local
  `npm run build` passes; pipeline assertions pass.
- **Environment policy (found via run 47093290484):** the `github-pages`
  environment enforces a custom branch policy (**main only**). The
  workflow's `arena/*` push trigger therefore could never publish — the
  deploy job was rejected by GitHub before any step ran
  (*"Branch ... is not allowed to deploy to github-pages due to
  environment protection rules"*). Deploy jobs are now gated with
  `if: github.ref == 'refs/heads/main'`; feature branches run the full
  harvest + validate + build gate and stay green, and only `main`
  publishes. This also keeps unreleased work off the production site.
- **Verification:** build job green on this branch (harvest, index
  validation, npm build, output verification all success). Merging to
  `main` will run the deploy path.

---

## 6. Recommended follow-ups

1. Taxonomy fallback re-classification (zero-signal → Other/General) +
   corpus re-shard — removes the Foundation-dominance distortion.
2. `--prune-stale` mode for >3y-inactive low-star records.
3. Pipeline unit tests (`taxonomy_ai` scoring, shard schema, dedupe).
4. Split `App.jsx` (inspector modal, filters, cards) and add an error
   boundary around the 3D canvases.
5. Trend snapshots (daily star counts) to power sparklines — the cron
   already runs daily; record snapshots now, visualize later.

---

## 7. Follow-up shipped: taxonomy fallback fix (PR #66)

Section 3 finding #4 (non-AI pollution) is now fixed rather than deferred.

**Root cause.** `classify_domain_and_subsystem()` initialised
`best_domain = "Foundation Models & Weights"` and only replaced it when a
domain scored **> 0**. Every repo with a zero score — `linux`, `react`,
`public-apis`, `free-programming-books`, tutorial lists — was therefore
*labelled* Foundation Models. 42% of the corpus (6,335 / 15,009) sat in that
bucket. The vocabulary also assumed hyphenated topic slugs, so the
description "An Open Source Machine Learning Framework" matched nothing and
even `tensorflow/tensorflow` scored zero.

**Fix.**
1. **AI relevance gate** (`score_ai_relevance`): word-boundary matching over a
   normalised token stream, with strong signals (decisive AI vocabulary),
   AI topic slugs (curated, decisive), and weak signals that need a second
   support (so a shell *prompt* or a monitoring *agent* is not "AI").
2. **Explicit fallback:** non-AI repos return `("Other / General",
   "Unclassified")` — never the Foundation bucket — and
   `shard_builder.py` excludes them from the published index
   (`--keep-non-ai` restores the old behaviour). The raw corpus keeps them,
   so the exclusion is auditable and re-harvests stay idempotent.
3. **Matching precision:** keywords now match whole phrases, so `rag` no
   longer matches "sto**rag**e", `ml` no longer matches "ht**ml**", and
   `ide` no longer matches "gu**ide**" — that last one alone had mislabelled
   ~586 non-IDE repos as IDE Intelligence.
4. **Specificity tie-break:** on equal scores a specific domain beats the
   Foundation catch-all (`langchain` with llm+agents is Agentic, not weights).

**Result.**

| Metric | Before | After |
|---|---|---|
| Published catalog | 15,009 | **11,408** |
| Non-AI in Foundation | 6,335 | **0** |
| Foundation share | 58.5% | **38.8%** of harvested / 51.1% of published |
| Correctly excluded non-AI | — | 3,601 (24.0%) |
| Tier-1 gzip | 997.8 KB | **770.6 KB** (42.8% of budget) |
| IDE-Intelligence domain | 866 | **280** (586 were "gu-**ide**" false positives) |
| Pipeline tests | 0 | **11** (`pipeline/tests/`, run in CI) |

Spot-checks: `linux`, `react`, `vue`, `build-your-own-x`, `public-apis`,
`freeCodeCamp`, `awesome` → excluded. `tensorflow`, `vllm`, `ollama`,
`langchain`, `autogpt`, `mlx`, `whisper`, `comfyui`, `claude-code`,
`mcp servers`, `browser-use` → retained under their correct domains.

**Deliberately preserved:** the bare star windows still exist for
methodology continuity (CI uses `--no-legacy-windows`), and Foundation
remains the catch-all for *AI* repos with no domain-specific signal — that
is 5,827 records, still the largest bucket. Splitting it (e.g. "AI
frameworks & libraries") would change the locked 10-domain design and is
left as a product decision, not a silent data edit.

---

## 8. Follow-up shipped: Foundation catch-all + stale tail (PR #67)

Both items left open in §7 and §3 are now closed.

### 8.1 Foundation Models & Weights was still a catch-all (51% of the catalog)

The AI-relevance gate removed *non-AI* repos from Foundation, but every
*AI* repo without domain-specific vocabulary still fell through to it —
2,554 applications, 284 frameworks, 292 libraries, 326 runtimes. The
taxonomy simply had no sector for "AI apps and frameworks".

**The product call.** An 11th sector was not viable: `docs/DESIGN.md`
locks a **10-hue data spectrum** with violet banned, and the 10 existing
hues already cover the wheel — an 11th would collide or reintroduce
violet. So the sector list was **rebalanced inside the 10-hue budget**:

- **Retired:** *Edge AI, Mobile & Embedded Runtimes* (only 97 records,
  0.9%). Its keywords and subsystems were folded into *Local Inference
  Engines & Model Serving* — on-device inference *is* local inference —
  adding three subsystems: Mobile & On-Device Runtimes, Microcontroller &
  Embedded AI, Embedded Vision & Accelerators.
- **Promoted:** **AI Frameworks, Apps & Product Builders** into the freed
  slot (brown `#7f5539`, reused so no new hue is introduced), with five
  subsystems: Full-Stack AI Frameworks, AI Applications & End-User
  Products, Libraries & SDKs, Low-Code & No-Code Builders, Templates &
  Starters.
- **Artifact routing:** when an AI repo has *zero* domain vocabulary, its
  artifact class now decides — apps/frameworks/libraries/CLIs/templates →
  the new sector; serving runtimes → Inference; skill packs → Agentic;
  models/weights/curated model lists → Foundation.

| Sector | Before | After |
|---|---|---|
| Foundation Models & Weights | 5,827 (51.1%) | **1,714 (18.8%)** |
| AI Frameworks, Apps & Product Builders | — | **2,323 (25.5%)** |
| Agentic Frameworks | 2,808 | 2,702 (29.6%) |
| Local Inference (+ Edge AI) | 621 + 97 | 754 (8.3%) |
| Edge AI | 97 | *retired — folded into Inference* |

Foundation now contains what its name says: models, weights, checkpoints
and curated model lists.

**Precision bug found while validating:** the strong signal `gpt` was
matching the **GPT partition table**, which let bootloaders into the
catalog (`Limine-Bootloader/Limine`). `gemini` (a crypto exchange),
`mistral` (a wind) and `grok` ("understand") are ambiguous the same way.
All four were demoted from decisive signals/topic slugs to weak signals.

### 8.2 Stale tail never pruned (3,259 repos last pushed >2y ago)

Merges are additive by design, so dead projects accumulated forever.
Added a tiered eviction policy to `shard_builder.py`:

| Condition | Action |
|---|---|
| stale > 2y **and** < 2,000★ | evicted |
| stale > 3y **and** < 5,000★ | evicted |
| ≥ 5,000★ | kept (archived but still canonical) |
| hand-curated `LANDMARK_INTEL` entry | always kept |
| unknown push date (HF artifacts) | kept |

Result: **2,283 evicted** (median 879★, mostly 2019–2023), 100 landmark
repos ≥5k★ retained. Invariants are asserted at shard time and verified:
0 records with `>3y & <5k★`, 0 with `>2y & <2k★`. `--keep-stale` disables
the policy.

### 8.3 Final state

| Metric | Start of session | Now |
|---|---|---|
| Harvested corpus | 13,652 | 15,009 |
| Published catalog | 13,652 (polluted) | **9,125 (curated)** |
| Non-AI in catalog | 6,335 in Foundation | **0** |
| Foundation share | 58.5% | **18.8%** |
| Stale >2y in catalog | 3,259 | **100** (all ≥5k★ landmarks) |
| Tier-1 gzip | 902 KB | **624 KB (34.7% of budget)** |
| Pipeline tests | 0 | **17, green** |
| Domain shards | 11 (incl. Other) | **10** |

Published = 15,009 harvested − 3,601 non-AI − 2,283 stale. Both filters
are explicit, reversible (`--keep-non-ai`, `--keep-stale`) and asserted in
CI, and the raw corpus keeps every excluded row for auditability.

---

## 9. Bulk expansion, quality-held (PR #68)

Corpus grown with the same parallel methodology, through the quality gates.

**What ran:** 157 topic slices (up from 99 — added modality, ops, safety and
ecosystem topics: `llm-security`, `ai-evaluation`, `prompt-engineering`,
`llm-router`, `reranker`, `realtime-voice`, `multimodal-llm`, `slm`,
`knowledge-distillation`, `agent-memory`, `tool-calling`, `dspy`,
`pydantic-ai`, `smolagents`, `swe-bench`, `flux`, …) at **10 pages/query with
6 worker threads**, plus a scale pass (`--parallel 4 --step 50`) over the
dense 500–2,000★ micro-slices. Both paths remain AI-gated and deduped.

| Metric | Before | After |
|---|---|---|
| Harvested corpus | 15,009 | **18,613** |
| Published catalog | 9,125 | **11,417 (+2,292, +25%)** |
| Non-AI excluded | 3,601 | 4,387 (23.6% — same rate) |
| Stale evicted | 2,283 | 2,809 (19.7%) |
| Tier-1 gzip | 624 KB | **790 KB (43.9% of budget)** |
| Skill packs | — | **866** |
| Published bundle | 63 MB | **25 MB** |

**Quality checks on the new batch (3,645 repos):**
- 79% pass the AI-relevance gate — the same rate as the incumbent corpus, so
  the gates are not being loosened by volume.
- 68% of the catalog was pushed within 180 days; median 1,648★; 21.6% have
  ≥5k★.
- 0 stale-tail violations (`>2y & <2k★`), 0 duplicate `full_name`s
  (9 collision pairs from re-harvest merged, richest record kept).
- 10 shards, 11,417/11,417 Tier-1 rows resolve, 6/6 stacks, 17 tests green.
- Manual sample of 25 new entries and 10 rejects: rejects were correct
  (`code-server`, `cypress`, `QOwnNotes`, `libmem`); one borderline false
  negative noted (`appdotbuild-agent`, "agent" alone is deliberately weak).

**Known limitation, deliberately not "fixed":** ~5 promotional API-relay
directories ("中转站排行榜", "求 Star") remain. A regex filter for them also
caught legitimate tools (`crawl4ai`, `netbird`, `DeepAudit`), so precision
loss outweighed removing 5 records — documented rather than silently applied.

**Bundle hygiene:** `web/public/repos.json` (39.7 MB) is the pipeline's
source of truth but the frontend never fetches it. A Vite `closeBundle` hook
now strips it from `dist`, cutting the Pages artifact from 63 MB to 25 MB
per deploy.

---

## 10. Curated-list integration — prototype of options B + A (PR #69)

Scope review measured the awesome-list ecosystem before building anything:

| Measurement | Result |
|---|---|
| `topic:awesome` repos ≥500★ | 1,517 |
| sindresorhus/awesome → links / AI ones | 673 / ~0 at the head |
| 8 AI lists → new candidates | 1,677 |
| …clearing the ≥500★ floor | **11%** (median 8★) |
| Catalog tools already featured in 6 lists | 397 (58 in ≥2) |

Conclusion: the general master list is a directory of directories (mostly
non-AI) and was rejected as a source; **AI-specific lists** are the valuable
subset, and their best use is partly recall, partly provenance.

### B) Discovery

`pipeline/curated_lists.py` reads a 17-slug allowlist of AI lists, extracts
`github.com/{owner}/{repo}` links, batches metadata lookups (40 repos per
GraphQL call), then applies **the normal gates**: ≥500★, AI-relevance, not
archived/fork. Lists are a recall aid, never a quality bypass.

- 3,146 candidates → **425 qualified** (2,250 sub-500★ dropped, 217 failed the
  AI gate, 196 archived/fork).
- **270 genuinely new tools**, including projects the topic-tag harvest had
  never surfaced: `CompVis/stable-diffusion` (73k★),
  `facebookresearch/segment-anything` (55k★), `microsoft/BitNet` (43k★),
  `lm-sys/FastChat` (40k★), `suno-ai/bark`, `stanfordnlp/dspy`, `jax-ml/jax`,
  `facebookresearch/detectron2`, `pjreddie/darknet`, `QwenLM/Qwen3`.

**Bug found and fixed during the prototype:** curated lists link *renamed*
repos (`jmorganca/ollama`, `hwchase17/langchain`, `opendevin/OpenHands`).
Trusting the link rewrote canonical records with stale owner names. Records
are now keyed on GraphQL `nameWithOwner` (the canonical identity), and the
406 old→canonical pairs are persisted to `data/curated-aliases.json` so the
provenance pass can match stale links without re-resolving them.

### A) Provenance

`data/curated-lists.json` (21 KB) holds the 17 lists plus a
`{repo_id: [list_idx]}` map, filtered to *published* rows only. The inspector
renders a **"Featured in N lists"** chip with the full list in its tooltip.

- **1,074 catalog tools tagged, 288 in 2+ lists.**
- Zero cost in Tier 1 (no schema change, no extra rows).
- Examples: `Significant-Gravitas/AutoGPT` (3 lists),
  `FlowiseAI/Flowise` (3), `pycaret/pycaret` (3).

### Cost and cadence

| Pass | Runtime | Where |
|---|---|---|
| `--mode index` (provenance) | ~12 s (17 READMEs) | every CI run |
| `--mode discovery` | ~7 min (~80 batched lookups) | periodic, manual |

Bulk discovery is deliberately off the daily path: it is a curation event,
not a refresh.

### Verified

- 27 tests green (9 new: link parsing, canonical naming, allowlist hygiene).
- Published catalog 11,417 → **11,607**; corpus 18,613 → 18,883.
- Tier-1 800.3 KB gzip (44.5% of budget) — unchanged schema.
- Index ids resolve only to published rows (1,074/1,074).

---

## 8. Follow-up status

The five follow-ups in §6 and the deferred items from the later reviews are now
closed or explicitly resolved. Nothing below lowers a quality gate: the AI
relevance gate, the 500★ floor and the staleness policy are unchanged.

| Item | Status | Where |
|---|---|---|
| Taxonomy fallback re-classification | Shipped | PR #66 |
| `--prune-stale` policy | Shipped | stale policy in `shard_builder` |
| Pipeline unit tests | Shipped | 42 tests in `pipeline/tests` |
| Split `App.jsx` + error boundaries | Shipped | PR #76 — 1,348 → 869 lines, `components/` |
| Daily star snapshots | Shipped | PR #77 — `pipeline/star_snapshots.py`, rolling 180 days |
| Option D (soft star floor) | Resolved as a **labelled tier** | PR #77 — badge only, floor untouched |

### Star history (§6 item 5)

`pipeline/star_snapshots.py` records one entry per UTC day and keeps a rolling
180-day window, so the file stays bounded (~160 KB at steady state) instead of
growing forever in Git. Every array is aligned to `days`, so a sparkline can
read index *i* as "the same day" across totals, sectors and per-repo series.

It runs in the deploy workflow after the harvest (main only), commits itself
back with `[skip ci]` so it cannot loop, and ships in the same deploy — the data
is in `dist/` the moment it is written. Re-recording a day replaces it, so a
re-run or a manual `--date` never appends a duplicate column.

Nothing consumes it yet: the point is that the history exists when a sparkline
is finally built, rather than starting from zero that day.

### Option D — resolved as a labelled tier

The proposal was a *soft floor*: admit a tool at ≥50★ if two or more curated
lists link to it. That is a recall idea dressed as a quality rule — a list link
is a maintainer's opinion, and two opinions do not make a project maintained.
It also contradicted the standing constraint that the star floor is not lowered.

So the useful half was kept and the risky half dropped (shipped with the star
snapshot work in PR #77):

- **The label is real.** Two or more independent lists now earn a `CURATED·N`
  badge on the catalog card and `Curated ×N` in the inspector, with the list
  names in the tooltip. The threshold lives in `web/src/lib/curation.js` so
  every surface agrees.
- **The floor did not move.** 500★, the AI-relevance gate and the staleness
  policy still decide entry, and a test asserts it: no sub-500★ row in the
  published index, `MIN_STARS = 500` unchanged.
- **No new data path.** The badge is computed from the provenance file the
  catalog already ships (`curated-lists.json`), so there is nothing to
  regenerate nightly and nothing that can drift out of sync.

A tool below the floor that appears in three lists is still not published — it
is simply not invisible either: it shows up in the discovery report, where a
human decides whether the floor is the right instrument for that case.
