"""
AI ToolScour — Multi-Source AI Knowledge Harvester (Agent 1)
============================================================
Discovers and pulls metadata for open-source AI tools with >= 500 stars from:

  1. GitHub GraphQL Search API — topic-tagged micro-star slices
     (llm, diffusion, rag, agentic, inference, gguf, embeddings, ...)
  2. GitHub GraphQL star-band windows (stars:500..* sorted by stars)
  3. Hugging Face Hub API — top trending spaces/models surfaced as tools
     (optional, best-effort; skipped cleanly when unavailable)

Every record passes through the Normalization & Deduplication Worker:
  - canonical URL matching (lowercase `owner/repo`)
  - strict minimum-stars threshold (>= 500)

Then through taxonomy_ai.enrich_repository_record() for cognitive enrichment.

Output: web/public/repos.json (canonical enriched corpus) which is then
consumed by shard_builder.py for two-tier packing.

Usage:
    python3 pipeline/harvest_ai_tools.py [--pages N] [--topics t1,t2] [--no-hf]

Requires GITHUB_TOKEN / GH_TOKEN env var (or `gh` CLI auth) for GraphQL.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from typing import Any, Dict, List, Optional

sys.path.append(os.path.dirname(__file__))
from taxonomy_ai import enrich_repository_record

MIN_STARS = 500  # Blueprint §3: strict minimum stars threshold

# Topic-tagged discovery slices (Blueprint Agent 1 responsibilities)
# 2025-2026 additions: agent-skills ecosystem (agentskills.io standard),
# A2A protocol, vibe-coding / coding-agent wave, computer-use agents.
AI_TOPIC_QUERIES = [
    "topic:llm",
    "topic:large-language-models",
    "topic:generative-ai",
    "topic:artificial-intelligence",
    "topic:diffusion",
    "topic:stable-diffusion",
    "topic:rag",
    "topic:retrieval-augmented-generation",
    "topic:vector-database",
    "topic:embeddings",
    "topic:agents",
    "topic:agentic",
    "topic:ai-agents",
    "topic:inference",
    "topic:llm-inference",
    "topic:model-serving",
    "topic:gguf",
    "topic:quantization",
    "topic:fine-tuning",
    "topic:lora",
    "topic:rlhf",
    "topic:mlops",
    "topic:llmops",
    "topic:text-to-speech",
    "topic:speech-recognition",
    "topic:computer-vision",
    "topic:transformers",
    "topic:pytorch",
    "topic:mcp",
    "topic:model-context-protocol",
    "topic:chatgpt",
    "topic:copilot",
    "topic:robotics",
    "topic:reinforcement-learning",
    "topic:deep-learning",
    "topic:machine-learning",
    "topic:onnx",
    "topic:cuda",
    # --- 2025-2026 wave ---
    "topic:agent-skills",
    "topic:claude-skills",
    "topic:codex-skills",
    "topic:anthropic-skills",
    "topic:gemini-skills",
    "topic:agentskills",
    "topic:a2a",
    "topic:agent-to-agent",
    "topic:vibe-coding",
    "topic:coding-agent",
    "topic:coding-agents",
    "topic:computer-use",
    "topic:browser-agent",
    "topic:voice-agent",
    "topic:voice-agents",
    "topic:opencode",
    "topic:openclaw",
    "topic:deepseek",
    "topic:qwen",
    "topic:gemini-cli",
    "topic:claude-code",
    "topic:cursor",
    "topic:windsurf",
    "topic:goose",
    "topic:aider",
    "topic:swe-agent",
    "topic:llama",
    "topic:whisper",
    "topic:ollama",
    "topic:langchain",
    "topic:langgraph",
    "topic:crewai",
    "topic:autogen",
    "topic:nlp",
    "topic:multimodal",
    "topic:vision-language",
    "topic:text-to-image",
    "topic:text-to-video",
    "topic:world-model",
    "topic:embodied-ai",
    "topic:slam",
    "topic:tinyml",
    "topic:edge-ai",
    "topic:webgpu",
    "topic:wasm",
    # --- breadth pass (2026-12): modality, ops, safety, ecosystem ---
    "topic:llm-security", "topic:ai-safety", "topic:jailbreak",
    "topic:red-teaming", "topic:ai-evaluation", "topic:prompt-engineering",
    "topic:context-engineering", "topic:ai-gateway", "topic:llm-router",
    "topic:semantic-kernel", "topic:llamaindex", "topic:haystack",
    "topic:ai-search", "topic:hybrid-search", "topic:reranker",
    "topic:knowledge-graph", "topic:memory", "topic:ai-memory",
    "topic:speech-to-text", "topic:image-generation", "topic:video-generation",
    "topic:3d-generation", "topic:voice-assistant", "topic:realtime-ai",
    "topic:realtime-voice", "topic:multimodal-llm", "topic:vision-language-model",
    "topic:mixture-of-experts", "topic:small-language-models", "topic:slm",
    "topic:reasoning", "topic:chain-of-thought", "topic:test-time-compute",
    "topic:knowledge-distillation", "topic:model-optimization", "topic:gpu-cluster",
    "topic:distributed-inference", "topic:serving", "topic:inference-server",
    "topic:ai-infrastructure", "topic:feature-store", "topic:experiment-tracking",
    "topic:data-labeling", "topic:annotation", "topic:dataset",
    "topic:embedding-model", "topic:vector-embeddings", "topic:ai-workflow",
    "topic:ai-automation", "topic:llm-app", "topic:rag-pipeline",
    "topic:document-ai", "topic:pdf-parsing", "topic:ocr",
    "topic:ai-writer", "topic:ai-agent-framework", "topic:autonomous-agents",
    "topic:agent-memory", "topic:tool-calling", "topic:workflow-orchestration",
    "topic:dspy", "topic:pydantic-ai", "topic:smolagents", "topic:agno",
    "topic:openai-api", "topic:mistral", "topic:phi", "topic:gemma",
    "topic:stable-diffusion-xl", "topic:flux", "topic:kohya",
    "topic:ai-coding-assistant", "topic:code-review-ai", "topic:swe-bench",
]

# Micro-star slice windows (Blueprint §3 acquisition agents)
# NOTE: bare star windows (no AI qualifier) pull generic mega-repos
# (linux, react, vue...) into the corpus. They are kept for methodology
# continuity but the AI-gated windows below are the primary bulk path.
STAR_WINDOWS = [
    "stars:>30000",
    "stars:15000..30000",
    "stars:8000..15000",
    "stars:4000..8000",
    "stars:2000..4000",
    "stars:1000..2000",
    "stars:500..1000",
]

# High-precision AI qualifier (same OR-group as scale_10k.py Tier A) so
# star-band slices stay AI-pure instead of admitting generic repos.
# GitHub GraphQL search constraints (verified empirically 2026-12-03):
#   - full query must stay under 256 chars
#   - parenthesized OR groups cap at 6 terms (7+ silently returns 0)
#   - quoted phrases inside OR groups break the query (returns 0)
# So: exactly 6 single-word terms. Remaining signals (mcp, rlhf, ...)
# are covered by the topic slices above.
AI_QUALIFIER = '(llm OR gpt OR chatgpt OR agentic OR embeddings OR rag)'

# AI-gated star windows: dense 500..5000 tail where new tools cross 500★.
AI_GATED_WINDOWS = [
    f"stars:500..800 {AI_QUALIFIER} sort:stars-desc",
    f"stars:800..1200 {AI_QUALIFIER} sort:stars-desc",
    f"stars:1200..2000 {AI_QUALIFIER} sort:stars-desc",
    f"stars:2000..3500 {AI_QUALIFIER} sort:stars-desc",
    f"stars:3500..6000 {AI_QUALIFIER} sort:stars-desc",
    f"stars:6000..12000 {AI_QUALIFIER} sort:stars-desc",
]

# Freshness slices: catch the latest wave (pushed in the last ~12 months).
# These are the "latest tools" bulk path — new repos crossing 500★ now.
FRESHNESS_WINDOWS = [
    "pushed:>=2026-01-01 stars:>=500 sort:stars-desc",
    "pushed:>=2025-06-01 stars:>=500 sort:stars-desc",
    "pushed:>=2026-01-01 topic:agent-skills stars:>=500",
    "pushed:>=2026-01-01 topic:claude-skills stars:>=500",
    "pushed:>=2026-01-01 topic:mcp stars:>=500",
    "pushed:>=2026-01-01 topic:ai-agents stars:>=500",
    "pushed:>=2026-01-01 topic:llm stars:>=500",
    "pushed:>=2026-01-01 topic:generative-ai stars:>=500",
    "pushed:>=2026-01-01 topic:coding-agent stars:>=500",
    "pushed:>=2026-01-01 topic:vibe-coding stars:>=500",
]

GRAPHQL_QUERY = """
query($queryString: String!, $cursor: String) {
  rateLimit { remaining resetAt }
  search(query: $queryString, type: REPOSITORY, first: 50, after: $cursor) {
    repositoryCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on Repository {
        databaseId
        name
        owner { login }
        description
        stargazerCount
        forkCount
        primaryLanguage { name }
        licenseInfo { spdxId name }
        repositoryTopics(first: 8) { nodes { topic { name } } }
        pushedAt
      }
    }
  }
}
"""


def get_token() -> Optional[str]:
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def graphql_request(query: str, variables: Dict[str, Any], token: str) -> Dict[str, Any]:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "AIToolScour/1.0",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_node(node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not node or not node.get("databaseId"):
        return None
    topics = [t["topic"]["name"] for t in node.get("repositoryTopics", {}).get("nodes", []) if t.get("topic")]
    lic = node.get("licenseInfo") or {}
    raw = {
        "id": node["databaseId"],
        "name": node.get("name"),
        "owner": node.get("owner", {}).get("login", ""),
        "description": node.get("description") or "",
        "stars": node.get("stargazerCount", 0),
        "forks": node.get("forkCount", 0),
        "language": (node.get("primaryLanguage") or {}).get("name") or "Other",
        "license": lic.get("spdxId") or lic.get("name") or "Unknown",
        "topics": topics,
        "pushed_at": node.get("pushedAt"),
    }
    return enrich_repository_record(raw)


def _harvest_one_query(token: str, q: str, pages_per_query: int) -> Dict[int, Dict]:
    """Runs a single search query through its pages. Thread-safe: returns
    a local dict; the caller merges (avoids shared-state races).
    Retries transient 403/429 (secondary rate limits) with backoff."""
    harvested: Dict[int, Dict] = {}
    cursor = None
    for page in range(pages_per_query):
        data = None
        for attempt in range(4):
            try:
                data = graphql_request(GRAPHQL_QUERY, {"queryString": q, "cursor": cursor}, token)
                break
            except Exception as exc:
                msg = str(exc)
                if ("403" in msg or "429" in msg) and attempt < 3:
                    wait = 2 * (2 ** attempt)
                    print(f"  rate-limit on {q[:50]} page {page + 1}, retry in {wait}s")
                    time.sleep(wait)
                    continue
                print(f"  warning on {q[:60]} page {page + 1}: {exc}")
                break
        if data is None:
            break
        if "errors" in data:
            print(f"  GraphQL errors on {q[:60]}: {str(data['errors'])[:200]}")
            break
        search = data.get("data", {}).get("search", {})
        nodes = search.get("nodes", [])
        for n in nodes:
            rec = parse_node(n)
            if rec and rec["stars"] >= MIN_STARS:
                harvested[rec["id"]] = rec
        page_info = search.get("pageInfo", {})
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")
        time.sleep(0.35)
    return harvested


def build_harvest_queries(queries: Optional[List[str]] = None,
                          include_windows: bool = True) -> List[str]:
    """Assembles the full GraphQL search query list (pure, network-free).

    The server-side stars floor is appended only to queries that carry no
    stars qualifier of their own. Appending ``stars:>=500`` after an
    explicit range (``stars:500..509 ... stars:>=500``) silently
    *overrides* the range on GitHub — verified live 2026-12-26: the same
    25-star slice reports 33 results bare vs 7,812 with the appended
    floor, all top-starred. That bug made every scale_10k micro-slice
    re-fetch the same top-300 keyword repos and never reach the tail.
    """
    def with_floor(q: str) -> str:
        return q if "stars:" in q else f"{q} stars:>=500"

    topic_queries = [with_floor(q) for q in (queries or AI_TOPIC_QUERIES)]
    if queries:
        return topic_queries
    if include_windows:
        windows = [f"{w} sort:stars-desc" for w in STAR_WINDOWS]
        return topic_queries + windows + AI_GATED_WINDOWS + FRESHNESS_WINDOWS
    return topic_queries + AI_GATED_WINDOWS + FRESHNESS_WINDOWS


def harvest_graphql(token: str, pages_per_query: int = 3, queries: Optional[List[str]] = None,
                    parallel: int = 1, include_windows: bool = True) -> Dict[int, Dict]:
    """Runs topic slices + star windows through GitHub GraphQL search.

    parallel > 1 fans queries out across a thread pool (bulk mode).
    include_windows=False skips the legacy bare star windows (pollution
    source) and uses only AI-gated + freshness windows.
    """
    harvested: Dict[int, Dict] = {}
    # Server-side stars floor keeps pages dense with qualifying repos
    all_queries = build_harvest_queries(queries, include_windows)

    print(f"   {len(all_queries)} queries x {pages_per_query} pages "
          f"(parallel={parallel}, windows={'custom queries' if queries else ('legacy+ai-gated+freshness' if include_windows else 'ai-gated+freshness')})")

    if parallel and parallel > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=parallel) as pool:
            futures = {pool.submit(_harvest_one_query, token, q, pages_per_query): q
                       for q in all_queries}
            done = 0
            for fut in as_completed(futures):
                done += 1
                q = futures[fut]
                try:
                    part = fut.result()
                    harvested.update(part)
                    print(f"[{done}/{len(all_queries)}] {q[:70]} -> {len(part)} repos")
                except Exception as exc:
                    print(f"[{done}/{len(all_queries)}] {q[:70]} FAILED: {exc}")
    else:
        for i, q in enumerate(all_queries, 1):
            print(f"[{i}/{len(all_queries)}] Query: {q}")
            harvested.update(_harvest_one_query(token, q, pages_per_query))
    return harvested


def harvest_huggingface(limit: int = 300) -> List[Dict[str, Any]]:
    """
    Best-effort Hugging Face Hub harvest: surfaces Hub-native tooling repos
    (spaces/tools with GitHub mirrors) that meet the stars threshold.
    Every record is passed through enrich_repository_record() so HF entries
    carry the same domain/artifact/beginner_intel/license_intel schema as
    GitHub records (previously they bypassed enrichment and landed in the
    "Other" pseudo-domain with default Tier-2 intel).
    Returns enriched records; empty list when unreachable.
    """
    results = []
    try:
        url = f"https://huggingface.co/api/models?sort=likes&direction=-1&limit={limit}"
        req = urllib.request.Request(url, headers={"User-Agent": "AIToolScour/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            models = json.loads(resp.read().decode("utf-8"))
        for m in models:
            model_id = m.get("modelId") or m.get("id") or ""
            likes = int(m.get("likes", 0))
            if likes < MIN_STARS or "/" not in model_id:
                continue
            pipeline_tag = m.get("pipeline_tag") or ""
            tags = m.get("tags") or []
            raw = {
                "id": f"hf-{model_id.replace('/', '--')}",
                "name": model_id.split("/")[-1],
                "owner": model_id.split("/")[0],
                "description": f"Hugging Face {pipeline_tag} model: {model_id}",
                "stars": likes,
                "forks": int(m.get("downloads", 0) // 1000),
                "language": "Python",
                "license": next((t.replace("license:", "") for t in tags if t.startswith("license:")), "Unknown"),
                "topics": ["huggingface", "model-weights", pipeline_tag] + [t for t in tags if not t.startswith("license:")][:4],
                "pushed_at": m.get("lastModified"),
                "source": "huggingface",
                "url": f"https://huggingface.co/{model_id}",
            }
            results.append(enrich_repository_record(raw))
        print(f"🤗 Hugging Face Hub: {len(results)} qualifying model artifacts (enriched)")
    except Exception as exc:
        print(f"🤗 Hugging Face Hub unavailable, skipping: {exc}")
    return results


def normalize_and_dedupe(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    NORMALIZATION & DEDUPLICATION WORKER (Blueprint §3):
      - canonical URL matching (lowercase clean owner/repo)
      - minimum stars threshold filter (>= 500)
    """
    canonical: Dict[str, Dict[str, Any]] = {}
    for r in records:
        if not r.get("stars") or r["stars"] < MIN_STARS:
            continue
        key = f"{(r.get('owner') or '').lower()}/{(r.get('name') or '').lower()}"
        existing = canonical.get(key)
        if existing is None or r["stars"] > existing["stars"]:
            canonical[key] = r
    return sorted(canonical.values(), key=lambda x: x["stars"], reverse=True)


def merge_with_existing(fresh: List[Dict[str, Any]], index_file: str) -> List[Dict[str, Any]]:
    """Merges a fresh harvest with the previously persisted corpus."""
    existing = []
    if os.path.exists(index_file):
        try:
            with open(index_file, "r", encoding="utf-8") as f:
                existing = json.load(f)
            print(f"Loaded {len(existing)} previously harvested records")
        except Exception:
            existing = []
    merged = {r["id"]: r for r in existing}
    for r in fresh:
        merged[r["id"]] = r

    # Canonical collapse: the same repo can arrive under two ids (transfer,
    # rename, or a curated-list link resolved after a re-harvest). Keep one row
    # per owner/name — the richest record wins, so the catalog never shows a
    # tool twice.
    canonical: Dict[str, Dict[str, Any]] = {}
    for r in merged.values():
        key = f"{(r.get('owner') or '').lower()}/{(r.get('name') or '').lower()}"
        current = canonical.get(key)
        if current is None or (r.get("stars", 0), len(r.get("topics") or [])) > (
                current.get("stars", 0), len(current.get("topics") or [])):
            canonical[key] = r
    return sorted(canonical.values(), key=lambda x: x.get("stars", 0), reverse=True)


def main():
    parser = argparse.ArgumentParser(description="AI ToolScour multi-source harvester")
    parser.add_argument("--pages", type=int, default=3, help="pages per GraphQL query")
    parser.add_argument("--topics", type=str, default="", help="comma-separated override of topic queries")
    parser.add_argument("--no-hf", action="store_true", help="skip Hugging Face Hub harvest")
    parser.add_argument("--parallel", type=int, default=1, help="worker threads for bulk parallel harvest (default 1 = sequential)")
    parser.add_argument("--no-legacy-windows", action="store_true",
                        help="skip bare star windows; use AI-gated + freshness windows only")
    parser.add_argument("--output", type=str, default="web/public/repos.json")
    args = parser.parse_args()

    token = get_token()
    topics = [t.strip() for t in args.topics.split(",") if t.strip()] or None

    print("🚀 AI ToolScour — Multi-Source Harvest (GitHub GraphQL + HF Hub)")
    print(f"   Minimum stars threshold: {MIN_STARS}")

    records: List[Dict[str, Any]] = []
    if token:
        gh_records = harvest_graphql(token, pages_per_query=args.pages, queries=topics,
                                     parallel=args.parallel,
                                     include_windows=not args.no_legacy_windows)
        records.extend(gh_records.values())
        print(f"🐙 GitHub GraphQL: {len(gh_records)} repos >= {MIN_STARS} stars")
    else:
        print("⚠️  No GITHUB_TOKEN/GH_TOKEN found — skipping GitHub GraphQL harvest.")

    if not args.no_hf:
        records.extend(harvest_huggingface())

    deduped = normalize_and_dedupe(records)
    merged = merge_with_existing(deduped, args.output)

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(merged, f, separators=(",", ":"))

    print(f"\n✅ Harvest complete: {len(merged)} unique AI tools -> {args.output}")
    print("   Next: python3 pipeline/shard_builder.py")


if __name__ == "__main__":
    main()
