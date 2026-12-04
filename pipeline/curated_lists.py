"""
AI ToolScour — Curated List Integration (Agent 1 extension)
===========================================================
Two jobs, one source of truth: AI "awesome" lists.

  B) DISCOVERY — AI lists are human curation that catches tools topic-tag
     search misses (MCP servers, niche agent frameworks). Repos linked from
     an approved AI list are fetched, enriched and merged into the corpus,
     but they still have to clear the normal gates: >= 500 stars AND the
     AI-relevance gate. Lists are a *recall* aid, never a quality bypass.

  A) PROVENANCE — for tools already in the catalog, record which curated
     lists feature them. "Featured in 3 lists" is a trust signal that is
     independent of stars, and it costs no extra rows in Tier 1.

Outputs:
    web/public/repos.json                 (discovery: merged candidates)
    web/public/data/curated-lists.json    (provenance: lists + memberships)

Usage:
    python3 pipeline/curated_lists.py --mode both
    python3 pipeline/curated_lists.py --mode index        # provenance only
    python3 pipeline/curated_lists.py --mode discovery    # add tools only

Why an allowlist instead of `topic:awesome`?  The master list
(sindresorhus/awesome) links 673 repos of which we measured 0 AI ones at the
head — ingesting it re-creates the non-AI pollution this pipeline spent two
PRs removing. We only read lists whose own identity is AI.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from harvest_ai_tools import MIN_STARS, get_token, merge_with_existing  # noqa: E402
from taxonomy_ai import enrich_repository_record  # noqa: E402

DEFAULT_CORPUS = "web/public/repos.json"
DEFAULT_INDEX = "web/public/data/curated-lists.json"

# ---------------------------------------------------------------------------
# APPROVED AI LISTS (identity of the list itself must be AI)
# ---------------------------------------------------------------------------
# Seeded from the AI-relevant sections of sindresorhus/awesome plus the lists
# sampled during the scope review. Each slug is verified at runtime — a list
# that 404s or is renamed is skipped with a warning, never silently empty.
CURATED_LISTS: List[str] = [
    "Hannibal046/Awesome-LLM",
    "e2b-dev/awesome-ai-agents",
    "punkpeye/awesome-mcp-servers",
    "punkpeye/awesome-mcp-clients",
    "modelcontextprotocol/servers",
    "steven2358/awesome-generative-ai",
    "kyrolabs/awesome-langchain",
    "Shubhamsaboo/awesome-llm-apps",
    "josephmisiti/awesome-machine-learning",
    "ChristosChristofidis/awesome-deep-learning",
    "visenger/awesome-mlops",
    "keon/awesome-nlp",
    "jbhuang0604/awesome-computer-vision",
    "krzjoa/awesome-python-data-science",
    "kelvins/awesome-mlops",
    "tensorchord/Awesome-LLMOps",
    "eon01/awesome-chatgpt",
]

# Links that look like repos but never are (nav chrome, topics, profiles).
NON_REPO_OWNERS = {
    "topics", "trending", "collections", "sponsors", "features", "pricing",
    "about", "site", "apps", "marketplace", "security", "enterprise",
    "readme", "login", "join", "explore", "settings", "orgs", "users",
    "sponsors", "codespaces", "github", "features", "contact",
}
NON_REPO_NAMES = {"issues", "pulls", "pulse", "graphs", "network", "stargazers", "forks", "releases", "wiki", "actions", "projects", "security"}

_REPO_LINK = re.compile(r"https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")

_README_CACHE: Dict[str, Optional[str]] = {}


# ---------------------------------------------------------------------------
# GitHub helpers
# ---------------------------------------------------------------------------
def _api_get(url: str, token: str, accept: str = "application/vnd.github+json") -> Optional[bytes]:
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": accept,
        "User-Agent": "AIToolScour/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            time.sleep(5)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return resp.read()
            except Exception:
                return None
        return None
    except Exception:
        return None


def fetch_readme(slug: str, token: str) -> Optional[str]:
    """Fetches a list's README as raw markdown (cached per run)."""
    if slug in _README_CACHE:
        return _README_CACHE[slug]
    body = _api_get(f"https://api.github.com/repos/{slug}/readme", token,
                    accept="application/vnd.github.raw")
    md = body.decode("utf-8", "ignore") if body else None
    _README_CACHE[slug] = md
    return md


def extract_repo_links(markdown: str) -> Set[Tuple[str, str]]:
    """Pulls canonical (owner, repo) pairs out of a list's markdown."""
    found: Set[Tuple[str, str]] = set()
    if not markdown:
        return found
    for owner, repo in _REPO_LINK.findall(markdown):
        # Order matters: ".../llama.cpp.git." must lose the trailing dot
        # BEFORE the .git suffix check, or the suffix check misses it.
        repo = repo.rstrip(".,);:")
        repo = repo[:-4] if repo.endswith(".git") else repo
        if not owner or not repo:
            continue
        if owner.lower() in NON_REPO_OWNERS or repo.lower() in NON_REPO_NAMES:
            continue
        if owner.startswith("-") or repo.startswith("-"):
            continue
        found.add((owner.lower(), repo.lower()))
    return found


def fetch_metadata(pairs: Iterable[Tuple[str, str]], token: str,
                   batch: int = 40) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """
    Batched GraphQL lookup (aliased repository nodes) — ~40 repos per request
    keeps a few hundred candidates to ~10 calls instead of hundreds of REST
    hits.
    """
    pairs = list(pairs)
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for start in range(0, len(pairs), batch):
        chunk = pairs[start:start + batch]
        aliases = []
        for i, (owner, repo) in enumerate(chunk):
            aliases.append(
                f'a{i}: repository(owner: {json.dumps(owner)}, name: {json.dumps(repo)}) {{'
                ' databaseId name nameWithOwner stargazerCount forkCount '
                'primaryLanguage { name } pushedAt isArchived isFork '
                'description repositoryTopics(first: 20) { nodes { topic { name } } } '
                'licenseInfo { spdxId } }'
            )
        query = "query { " + " ".join(aliases) + " }"
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": query}).encode(),
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json",
                     "User-Agent": "AIToolScour/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                data = json.loads(resp.read().decode()).get("data", {}) or {}
        except Exception as exc:
            print(f"  ⚠️ metadata batch failed ({start}-{start+len(chunk)}): {exc}")
            data = {}
        for i, key in enumerate(chunk):
            node = data.get(f"a{i}")
            if node:
                out[key] = node
        time.sleep(0.4)
    return out


def node_to_raw(owner: str, repo: str, node: Dict[str, Any]) -> Dict[str, Any]:
    """Shapes a GraphQL node like the harvester's raw records.

    Uses `nameWithOwner` — the *canonical* identity after renames/transfers —
    because curated lists routinely link the old path (jmorganca/ollama,
    hwchase17/langchain, opendevin/OpenHands). Trusting the link would rewrite
    a canonical record with a stale owner name.
    """
    topics = [t["topic"]["name"] for t in (node.get("repositoryTopics") or {}).get("nodes", []) if t.get("topic")]
    lang = (node.get("primaryLanguage") or {}).get("name") or "Other"
    lic = (node.get("licenseInfo") or {}).get("spdxId") or "Unknown"
    canonical = node.get("nameWithOwner") or f"{owner}/{repo}"
    c_owner, _, c_name = canonical.partition("/")
    return {
        "id": node.get("databaseId"),
        "name": c_name or node.get("name") or repo,
        "owner": c_owner or owner,
        "description": node.get("description") or "",
        "stars": int(node.get("stargazerCount") or 0),
        "forks": int(node.get("forkCount") or 0),
        "language": lang,
        "license": lic,
        "topics": topics,
        "pushed_at": node.get("pushedAt"),
        "url": f"https://github.com/{owner}/{repo}",
        "source": "curated-list",
    }


# ---------------------------------------------------------------------------
# B) DISCOVERY
# ---------------------------------------------------------------------------
def discover(lists: List[str], token: str, corpus_path: str = DEFAULT_CORPUS,
             dry_run: bool = False) -> Dict[str, Any]:
    corpus = []
    if os.path.exists(corpus_path):
        try:
            corpus = json.load(open(corpus_path, encoding="utf-8"))
        except Exception:
            corpus = []
    have = {(r.get("owner", "").lower(), r.get("name", "").lower()) for r in corpus}

    candidates: Dict[Tuple[str, str], Set[str]] = {}
    used_lists: List[str] = []
    for slug in lists:
        md = fetch_readme(slug, token)
        if not md:
            print(f"  ⚠️ skipping {slug} (README unavailable)")
            continue
        used_lists.append(slug)
        links = extract_repo_links(md)
        new = links - have
        for key in new:
            candidates.setdefault(key, set()).add(slug)
        print(f"  📚 {slug:<45} links={len(links):>4} new={len(new):>4}")

    print(f"\n🔎 {len(candidates)} candidate repos not already in the corpus")
    meta = fetch_metadata(sorted(candidates), token)

    qualified: List[Dict[str, Any]] = []
    aliases: Dict[str, str] = {}
    rejected_stars = rejected_gate = rejected_archived = 0
    for key, node in meta.items():
        canonical = (node.get("nameWithOwner") or f"{key[0]}/{key[1]}").lower()
        if canonical != f"{key[0]}/{key[1]}":
            aliases[f"{key[0]}/{key[1]}"] = canonical
        if node.get("isArchived") or node.get("isFork"):
            rejected_archived += 1
            continue
        raw = node_to_raw(key[0], key[1], node)
        if raw["stars"] < MIN_STARS:
            rejected_stars += 1
            continue
        record = enrich_repository_record(raw)
        if not record.get("ai_relevant"):
            rejected_gate += 1
            continue
        record["curated_lists"] = sorted(candidates[key])
        record["source"] = "curated-list"
        qualified.append(record)

    print(f"   ✅ qualified: {len(qualified)}"
          f"  (dropped: {rejected_stars} sub-{MIN_STARS}★, "
          f"{rejected_gate} failed AI gate, {rejected_archived} archived/fork)")

    # Persist the old->canonical map so `--mode index` can match stale list
    # links to the canonical catalog rows without re-resolving every URL.
    alias_path = os.path.join(os.path.dirname(DEFAULT_INDEX), "curated-aliases.json")
    if aliases and not dry_run:
        os.makedirs(os.path.dirname(alias_path), exist_ok=True)
        with open(alias_path, "w", encoding="utf-8") as f:
            json.dump(aliases, f, separators=(",", ":"), sort_keys=True)
        print(f"   🔁 {len(aliases)} renamed/transferred links mapped to canonical paths")

    if dry_run:
        print("   dry run — corpus untouched")
    elif qualified:
        merged = merge_with_existing(qualified, corpus_path)
        with open(corpus_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, separators=(",", ":"))
        print(f"   💾 corpus: {len(corpus)} -> {len(merged)} records")

    return {"lists_used": used_lists, "candidates": len(candidates),
            "qualified": len(qualified), "aliases": aliases,
            "added": 0 if dry_run else len(qualified)}


# ---------------------------------------------------------------------------
# A) PROVENANCE INDEX
# ---------------------------------------------------------------------------
def _published_ids(catalog_path: str = "web/public/catalog-packed.json") -> Optional[Set[str]]:
    """Ids actually published in Tier 1, or None when the pack is absent."""
    if not os.path.exists(catalog_path):
        return None
    try:
        packed = json.load(open(catalog_path, encoding="utf-8"))
        return {str(row[0]) for row in packed.get("rows", [])}
    except Exception:
        return None


def membership_ids(matched: List[Dict[str, Any]], published: Optional[Set[str]] = None) -> List[str]:
    """Ids a single list contributes, in order, without repeats.

    Two link keys can resolve to the same catalog record (an alias plus the
    canonical name), so the same repo can be "matched" twice from one README.
    Counting it twice would make a tool look like it belongs to two lists and
    hand it the curated badge on the strength of one list.
    """
    out: List[str] = []
    seen: Set[str] = set()
    for rec in matched:
        rid = rec.get("id")
        if rid is None:
            continue
        key_id = str(rid)
        if key_id in seen:
            continue
        if published is not None and key_id not in published:
            continue
        seen.add(key_id)
        out.append(key_id)
    return out


def build_index(lists: List[str], token: str, corpus_path: str = DEFAULT_CORPUS,
                index_path: str = DEFAULT_INDEX) -> Dict[str, Any]:
    corpus = json.load(open(corpus_path, encoding="utf-8"))
    # Only tag tools that actually ship. The corpus also holds non-AI and
    # stale-pruned rows; a badge for a tool nobody can see is dead weight.
    published = _published_ids(os.path.join(os.path.dirname(os.path.dirname(index_path)),
                                            "catalog-packed.json"))
    by_key = {(r.get("owner", "").lower(), r.get("name", "").lower()): r for r in corpus}
    alias_path = os.path.join(os.path.dirname(index_path), "curated-aliases.json")
    aliases: Dict[str, str] = {}
    if os.path.exists(alias_path):
        try:
            aliases = json.load(open(alias_path, encoding="utf-8"))
        except Exception:
            aliases = {}

    def resolve(key: Tuple[str, str]) -> Tuple[str, str]:
        canon = aliases.get(f"{key[0]}/{key[1]}")
        if canon and "/" in canon:
            o, _, n = canon.partition("/")
            return (o, n)
        return key

    list_rows: List[Dict[str, Any]] = []
    memberships: Dict[str, List[int]] = {}
    for slug in lists:
        md = fetch_readme(slug, token)
        if not md:
            print(f"  ⚠️ skipping {slug} (README unavailable)")
            continue
        links = extract_repo_links(md)
        matched = []
        for k in links:
            rec = by_key.get(k) or by_key.get(resolve(k))
            if rec is not None and rec.get("id") is not None:
                matched.append(rec)
        idx = len(list_rows)
        list_rows.append({
            "slug": slug,
            "name": slug.split("/")[-1],
            "owner": slug.split("/")[0],
            "url": f"https://github.com/{slug}",
            "entries": len(links),
            "in_catalog": len({rec["id"] for rec in matched if rec.get("id") is not None}),
        })
        for key_id in membership_ids(matched, published):
            memberships.setdefault(key_id, []).append(idx)
        print(f"  🏷️  {slug:<45} links={len(links):>4} in-catalog={len(matched):>4}")

    # A repo can only be in a given list once.
    memberships = {k: sorted(set(v)) for k, v in memberships.items()}

    doc = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lists": list_rows,
        "memberships": memberships,
    }
    os.makedirs(os.path.dirname(index_path), exist_ok=True)
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    multi = sum(1 for v in memberships.values() if len(v) > 1)
    print(f"\n✅ Provenance index -> {index_path}: {len(list_rows)} lists, "
          f"{len(memberships)} catalog tools tagged ({multi} in 2+ lists)")
    return doc


def main():
    parser = argparse.ArgumentParser(description="AI ToolScour curated-list integration")
    parser.add_argument("--mode", choices=["both", "discovery", "index"], default="both")
    parser.add_argument("--lists", default="", help="comma-separated override of list slugs")
    parser.add_argument("--corpus", default=DEFAULT_CORPUS)
    parser.add_argument("--index-out", default=DEFAULT_INDEX)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    token = get_token()
    if not token:
        raise SystemExit("GITHUB_TOKEN / GH_TOKEN required for curated-list integration.")
    lists = [s.strip() for s in args.lists.split(",") if s.strip()] or CURATED_LISTS

    print(f"📚 Curated-list integration ({args.mode}) — {len(lists)} approved AI lists")
    if args.mode in ("both", "discovery"):
        discover(lists, token, args.corpus, dry_run=args.dry_run)
    if args.mode in ("both", "index"):
        build_index(lists, token, args.corpus, args.index_out)


if __name__ == "__main__":
    main()
