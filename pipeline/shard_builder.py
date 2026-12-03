"""
AI ToolScour — Data Engineering & Compact Sharder (Agent 3)
===========================================================
Adapted from GitScour's tiered sharding pipeline (`pack_tiered_shards.py` /
`shard_manager.py` in knarayanareddy/gitscour).

Compresses the harvested corpus so static hosting never slows down:

  Tier 1 — catalog-packed.json
    Integer lookup tables (domains, subsystems, languages, accelerators,
    quantization) + flat packed rows for sub-5ms in-browser search and the
    3D galaxy renderer. Target < 1.8 MB gzipped.

    Row format:
      [id, name, owner, stars, forks, lang_id, dom_id, sub_id,
       license, acc_ids[], quant_ids[], primitives[], hook_summary,
       pushed_day, is_skill, role_id, lic_tier_id, compat[]]

    `role_id` is the architectural role (pipeline/compat_roles.py) and
    `compat[]` the interop surfaces — the two inputs the stack compatibility
    engine needs and previously could not see.

  Tier 2 — data/details/{domain-slug}.json
    10 deep-intelligence domain shards, lazy-loaded only when a tool is
    clicked (ELI5 beginner intel, license intel, quickstart code, ...).

Usage:
    python3 pipeline/shard_builder.py [--input web/public/repos.json]
"""

import argparse
import gzip
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from taxonomy_ai import score_ai_relevance, OTHER_DOMAIN, LANDMARK_INTEL
from compat_roles import classify


def slugify(text: str) -> str:
    text = (text or "other-general").lower().replace("&", "and")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


class DictEncoder:
    """Maps repeated strings to compact integer ids."""

    def __init__(self):
        self.map: Dict[str, int] = {}

    def id(self, value: str) -> int:
        value = value or "Other"
        if value not in self.map:
            self.map[value] = len(self.map)
        return self.map[value]

    def inverted(self) -> Dict[str, str]:
        return {str(v): k for k, v in self.map.items()}


def _is_ai_relevant(record: Dict[str, Any]) -> bool:
    """Trust the enrichment flag; fall back to recomputing for legacy records."""
    flag = record.get("ai_relevant")
    if isinstance(flag, bool):
        return flag
    return score_ai_relevance(
        record.get("name", ""),
        record.get("description") or "",
        record.get("topics") or [],
        record.get("language"),
    )["ai_relevant"]


# Stale-eviction policy (2026-12). Merges are additive, so dead projects
# accumulate forever. We evict the stale tail but protect landmarks:
#   stale > 2y  and < 2,000 stars  -> evicted
#   stale > 3y  and < 5,000 stars  -> evicted
#   >= 5,000 stars                 -> kept (archived but still canonical)
#   hand-curated landmark entries  -> always kept
#   unknown push date (HF artifacts) -> kept
STALE_SOFT_DAYS = 730
STALE_HARD_DAYS = 1095
STALE_SOFT_STARS = 2000
STALE_HARD_STARS = 5000


def stale_eviction_reason(record: Dict[str, Any]) -> Optional[str]:
    """Returns why a record should be evicted as stale, or None to keep it."""
    days = record.get("pushed_day")
    if not isinstance(days, int) or days < 0:
        return None
    stars = int(record.get("stars") or 0)
    key = f"{(record.get('owner') or '').lower()}/{(record.get('name') or '').lower()}"
    if key in {k.lower() for k in LANDMARK_INTEL}:
        return None
    if days > STALE_HARD_DAYS and stars < STALE_HARD_STARS:
        return f">{STALE_HARD_DAYS}d & <{STALE_HARD_STARS}*"
    if days > STALE_SOFT_DAYS and stars < STALE_SOFT_STARS:
        return f">{STALE_SOFT_DAYS}d & <{STALE_SOFT_STARS}*"
    return None


def build_tiered_dataset(input_file: str, base_dir: str = "web/public",
                         include_non_ai: bool = False, prune_stale: bool = True):
    if not os.path.exists(input_file):
        raise SystemExit(f"Corpus not found: {input_file}. Run pipeline/harvest_ai_tools.py first.")

    with open(input_file, "r", encoding="utf-8") as f:
        corpus: List[Dict[str, Any]] = json.load(f)

    # AI relevance gate: the catalog is an *AI tools* index. Repos that carry
    # no AI signal (linux, react, awesome-lists, tutorials) used to fall into
    # the Foundation fallback bucket; they are now excluded from the published
    # index instead of being mislabelled. The raw corpus keeps them so the
    # exclusion stays auditable and re-harvests stay idempotent.
    excluded = [] if include_non_ai else [r for r in corpus if not _is_ai_relevant(r)]
    excluded_ids = {id(r) for r in excluded}
    repos = [r for r in corpus if id(r) not in excluded_ids]
    if excluded:
        print(f"🚫 Excluding {len(excluded)} non-AI repos "
              f"({len(excluded) / len(corpus):.1%} of corpus) from the catalog")
        for r in sorted(excluded, key=lambda x: -x.get("stars", 0))[:5]:
            print(f"     - {r.get('owner')}/{r.get('name')} ({r.get('stars')}★)")

    # Stale eviction (after the AI gate, before freshness math is recomputed)
    if prune_stale:
        evicted, kept = [], []
        for r in repos:
            p = r.get("pushed_at") or ""
            try:
                from datetime import datetime as _dt, timezone as _tz
                d = (_dt.now(_tz.utc).date() - _dt.strptime(p[:10], "%Y-%m-%d").date()).days
            except (ValueError, TypeError):
                d = -1
            r["pushed_day"] = d
            reason = stale_eviction_reason(r)
            if reason:
                evicted.append((r, reason))
            else:
                kept.append(r)
        repos = kept
        if evicted:
            print(f"🧹 Pruning {len(evicted)} stale repos "
                  f"({len(evicted) / (len(kept) + len(evicted)):.1%} of AI catalog)")
            for r, reason in sorted(evicted, key=lambda x: -x[0].get("stars", 0))[:5]:
                print(f"     - {r.get('owner')}/{r.get('name')} "
                      f"({r.get('stars')}★, {reason}, last push {str(r.get('pushed_at'))[:10]})")

    print(f"📦 Packing {len(repos)} AI tools into two-tier sharded index...")

    lang_enc = DictEncoder()
    role_enc = DictEncoder()
    tier_enc = DictEncoder()
    dom_enc = DictEncoder()
    sub_enc = DictEncoder()
    acc_enc = DictEncoder()
    quant_enc = DictEncoder()

    compact_rows = []
    shards: Dict[str, Dict[str, Any]] = {}

    # Reference day for freshness math (so pushed_day stays small & comparable)
    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date()

    for r in repos:
        # Freshness: days since last push, as a compact integer
        p = r.get("pushed_at") or ""
        try:
            pushed_day = (today - datetime.strptime(p[:10], "%Y-%m-%d").date()).days
        except (ValueError, TypeError):
            pushed_day = -1
        r["pushed_day"] = pushed_day
        # Skill-pack flag: ships SKILL.md / agent-skills (taxonomy: Agent Skill Pack)
        r["is_skill"] = 1 if r.get("artifact") == "Agent Skill Pack" else 0
        lang_id = lang_enc.id(r.get("language"))
        dom_id = dom_enc.id(r.get("domain"))
        sub_id = sub_enc.id(r.get("subsystem"))
        acc_ids = [acc_enc.id(a) for a in (r.get("accelerators") or [])]
        quant_ids = [quant_enc.id(q) for q in (r.get("quantization") or [])]
        role_id = role_enc.id(classify(r))
        lic_tier = (r.get("license_intel") or {}).get("tier") or "Unknown / Unspecified"
        tier_id = tier_enc.id(lic_tier)

        hook = (r.get("beginner_intel") or {}).get("what_it_does") or r.get("description") or ""
        hook = hook[:88]

        compact_rows.append([
            r["id"],
            r["name"],
            r.get("owner", ""),
            r.get("stars", 0),
            r.get("forks", 0),
            lang_id,
            dom_id,
            sub_id,
            r.get("license") or "Unknown",
            acc_ids,
            quant_ids,
            r.get("primitives") or [],
            hook,
            r.get("pushed_day", -1),
            r.get("is_skill", 0),
            role_id,
            tier_id,
            r.get("compatibility") or [],
        ])

        # ---- Tier 2 deep record ----
        domain_slug = slugify(r.get("domain"))
        shards.setdefault(domain_slug, {})[str(r["id"])] = {
            "id": r["id"],
            "name": r["name"],
            "owner": r.get("owner", ""),
            "description": r.get("description") or "",
            "stars": r.get("stars", 0),
            "forks": r.get("forks", 0),
            "language": r.get("language") or "Other",
            "license": r.get("license") or "Unknown",
            "artifact": r.get("artifact") or "Application / Service",
            "domain": r.get("domain") or "Foundation Models & Weights",
            "subsystem": r.get("subsystem") or "General",
            "accelerators": r.get("accelerators") or [],
            "quantization": r.get("quantization") or [],
            "weights_available": bool(r.get("weights_available", False)),
            "primitives": r.get("primitives") or [],
            "compatibility": r.get("compatibility") or [],
            "usecases": r.get("usecases") or [],
            "keywords": r.get("keywords") or [],
            "beginner_intel": r.get("beginner_intel") or {
                "what_it_does": hook,
                "why_it_matters": "A notable open-source AI project with significant community adoption.",
                "when_to_use": f"Use when building systems that require high performance in {r.get('subsystem', 'its domain')}.",
                "alternatives": ["Comparable open-source engines", "Managed cloud APIs"],
                "key_superpowers": ["High performance", "Active community", "Open architecture"],
            },
            "license_intel": r.get("license_intel") or {
                "tier": "Permissive", "commercial": "Commercially Permissive",
                "risk": "Low", "desc": "Permissive open source terms.",
            },
            "maturity": r.get("maturity") or {"rating": "Community Popular (>=500★)", "level": "tier-4"},
            "quickstart_code": r.get("quickstart_code") or f"git clone https://github.com/{r.get('owner', '')}/{r['name']}.git",
            "url": r.get("url") or f"https://github.com/{r.get('owner', '')}/{r['name']}",
            "pushed_at": r.get("pushed_at") or "",
        }

    # ---- Tier 1 packed payload ----
    packed = {
        "domains": dom_enc.inverted(),
        "subsystems": sub_enc.inverted(),
        "languages": lang_enc.inverted(),
        "accelerators": acc_enc.inverted(),
        "quantization": quant_enc.inverted(),
        "roles": role_enc.inverted(),
        "license_tiers": tier_enc.inverted(),
        "rows": compact_rows,
    }

    os.makedirs(f"{base_dir}/data/details", exist_ok=True)

    packed_path = f"{base_dir}/catalog-packed.json"
    raw_bytes = json.dumps(packed, separators=(",", ":")).encode("utf-8")
    with open(packed_path, "wb") as f:
        f.write(raw_bytes)
    gz_bytes = gzip.compress(raw_bytes, compresslevel=9)
    gzip_kb = len(gz_bytes) / 1024
    print(f"✅ Tier 1 Packed Index: {packed_path} "
          f"({len(raw_bytes) / 1024:.1f} KB raw, {gzip_kb:.1f} KB gzip)")
    # Blueprint §1.2: Tier-1 must stay < 1.8 MB gzipped (sub-5ms search budget).
    if gzip_kb > 1800:
        print(f"⚠️  WARNING: Tier-1 gzip {gzip_kb:.1f} KB exceeds 1800 KB budget — "
              f"corpus growth is outpacing compression. Consider pruning stale records.")
    else:
        print(f"   Budget check: {gzip_kb:.1f} KB / 1800 KB "
              f"({100 * gzip_kb / 1800:.1f}% used)")

    # ---- Tier 2 domain shards ----
    for slug, records in sorted(shards.items()):
        shard_path = f"{base_dir}/data/details/{slug}.json"
        with open(shard_path, "w", encoding="utf-8") as f:
            json.dump(records, f, separators=(",", ":"))
        print(f"  📁 Shard [{slug}]: {len(records)} deep records "
              f"({os.path.getsize(shard_path) / 1024:.1f} KB)")

    # Prune stale shards (slugs no longer produced by the taxonomy) so the
    # frontend never lazy-loads orphaned domain files.
    details_dir = f"{base_dir}/data/details"
    for fname in os.listdir(details_dir):
        if not fname.endswith(".json"):
            continue
        slug = fname[:-5]
        if slug not in shards:
            stale_path = os.path.join(details_dir, fname)
            print(f"  🧹 Pruning stale shard: {fname} ({os.path.getsize(stale_path) / 1024:.1f} KB)")
            os.remove(stale_path)

    # ---- stats summary for the frontend badge ----
    stats = {
        "total": len(compact_rows),
        "domains": len(dom_enc.map),
        "subsystems": len(sub_enc.map),
        "min_stars": 500,
        "gzip_kb": round(len(gz_bytes) / 1024, 1),
    }
    with open(f"{base_dir}/catalog-stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, separators=(",", ":"))
    print(f"📊 Stats: {stats}")

    # ---- integrity validation (fail loudly, never ship a broken index) ----
    assert len(compact_rows) == len(repos), "Tier-1 row count != published corpus size"
    assert all(len(r) == 18 for r in compact_rows), "Tier-1 rows must be 18 columns"
    assert all(r[3] >= 500 for r in compact_rows), "Tier-1 contains sub-500★ records"
    total_sharded = sum(len(v) for v in shards.values())
    assert total_sharded == len(repos), f"Tier-2 shards hold {total_sharded} != {len(repos)}"
    # No non-AI record may reach the published index.
    other_id = dom_enc.map.get(OTHER_DOMAIN)
    assert other_id is None or sum(1 for r in compact_rows if r[6] == other_id) == 0, \
        "non-AI 'Other / General' domain leaked into the catalog"
    # No stale tail may survive the eviction policy.
    assert all(stale_eviction_reason(r) is None for r in repos), \
        "stale repo survived pruning"
    print(f"✅ Integrity check passed: {len(compact_rows)} rows, "
          f"{total_sharded} deep records, all >=500★, 18-col schema, "
          f"0 non-AI rows (excluded {len(excluded)})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AI ToolScour two-tier shard builder")
    parser.add_argument("--input", default="web/public/repos.json")
    parser.add_argument("--out", default="web/public")
    parser.add_argument("--keep-stale", action="store_true",
                        help="keep stale repos (disables the 2y/3y eviction policy)")
    parser.add_argument("--keep-non-ai", action="store_true",
                        help="publish non-AI repos under 'Other / General' instead of excluding them")
    args = parser.parse_args()
    build_tiered_dataset(args.input, args.out, include_non_ai=args.keep_non_ai,
                         prune_stale=not args.keep_stale)
