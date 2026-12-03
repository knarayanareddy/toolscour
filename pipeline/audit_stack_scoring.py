#!/usr/bin/env python3
"""
AI ToolScour — Stack Architect scoring audit
============================================

A stdlib-only, offline harness that re-derives every number in
`docs/STACK_ARCHITECT_AUDIT_2026-12-03.md` from the artifacts that actually
ship (`web/public/catalog-packed.json`, `web/public/data/details/*.json`,
`web/public/data/stacks.json`).

Why a separate harness instead of a unit test: the compatibility score lives in
`web/src/AIStackArchitect.jsx` (browser code). `pair_score()` below is a literal
port of that function, so this script measures the shipped behaviour without a
JS test runner — and `check_engine_fingerprint()` fails loudly if the JSX
constants drift away from the port.

Usage:
    python3 pipeline/audit_stack_scoring.py            # report, exit 0
    python3 pipeline/audit_stack_scoring.py --strict   # exit 1 on violations

No network. Deterministic (fixed RNG seed).
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import random
import re
import statistics
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKED = os.path.join(ROOT, "web/public/catalog-packed.json")
DETAILS = os.path.join(ROOT, "web/public/data/details")
STACKS = os.path.join(ROOT, "web/public/data/stacks.json")
ARCHITECT = os.path.join(ROOT, "web/src/AIStackArchitect.jsx")

SEED = 20261203

# ---------------------------------------------------------------------------
# The engine, ported 1:1 from AIStackArchitect.jsx (customPoolAnalysis)
# ---------------------------------------------------------------------------

BASE = 40
W_SAME_LANG = 25
W_PY_NATIVE = 18
W_IPC = -10
W_ACCEL = 20
W_PRIMITIVE = 15
W_COMPAT = 12
W_SUBSYSTEM = 8
W_LICENSE = -20
MEAN_WEIGHT = 0.7
WEAKEST_WEIGHT = 0.3
PAIR_MIN, PAIR_MAX = 5, 100
STACK_MIN, STACK_MAX = 5, 99
HIGH_SYNERGY, FRICTION = 75, 50
GRADE_HIGH, GRADE_LOW, GRADE_FRICTION = 80, 40, 60


def pair_score(a: Dict[str, Any], b: Dict[str, Any]) -> Tuple[int, List[str]]:
    """Exact port of the pairwise block; returns (score, fired-signal tags)."""
    score = BASE
    fired: List[str] = []

    la = (a.get("language") or "Other").lower()
    lb = (b.get("language") or "Other").lower()
    native = ("rust", "c++", "c", "cuda")

    if la == lb and la != "other":
        score += W_SAME_LANG
        fired.append("lang-same")
    elif (la == "python" and lb in native) or (lb == "python" and la in native):
        score += W_PY_NATIVE
        fired.append("py-native")
    else:
        score += W_IPC
        fired.append("ipc")

    if set(a.get("accelerators") or []) & set(b.get("accelerators") or []):
        score += W_ACCEL
        fired.append("accelerator")

    if set(a.get("primitives") or []) & set(b.get("primitives") or []):
        score += W_PRIMITIVE
        fired.append("primitive")

    # The +12 interop signal. In the shipped app this can never fire: the Tier-1
    # rows carry no `compatibility` field (see finding F3).
    if set(a.get("compatibility") or []) & set(b.get("compatibility") or []):
        score += W_COMPAT
        fired.append("compatibility")

    if a.get("subsystem") and a.get("subsystem") == b.get("subsystem") and a.get("subsystem") != "General":
        score += W_SUBSYSTEM
        fired.append("subsystem")

    lic_a = (a.get("license") or "").lower()
    lic_b = (b.get("license") or "").lower()
    copyleft_a = "gpl" in lic_a and "lgpl" not in lic_a
    copyleft_b = "gpl" in lic_b and "lgpl" not in lic_b
    if copyleft_a != copyleft_b and (copyleft_a or copyleft_b):
        score += W_LICENSE
        fired.append("license")

    return max(PAIR_MIN, min(PAIR_MAX, score)), fired


def stack_score(pairs: List[int]) -> int:
    if not pairs:
        return 50  # single tool: JSX returns 50 with the "add another" grade
    mean = sum(pairs) / len(pairs)
    weakest = min(pairs)
    return round(max(STACK_MIN, min(STACK_MAX, MEAN_WEIGHT * mean + WEAKEST_WEIGHT * weakest)))


def grade(total: int) -> str:
    if total >= GRADE_HIGH:
        return "High Architectural Synergy"
    if total < GRADE_LOW:
        return "High Coupling / License Conflict"
    if total < GRADE_FRICTION:
        return "Architectural Friction Detected"
    return "Production Viable (Standard IPC)"


# ---------------------------------------------------------------------------
# Loaders — mirror exactly what App.jsx hands to the architect
# ---------------------------------------------------------------------------

def load_published() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    with open(PACKED, "r", encoding="utf-8") as f:
        packed = json.load(f)
    dom, sub, lang = packed["domains"], packed["subsystems"], packed["languages"]
    acc, quant = packed.get("accelerators", {}), packed.get("quantization", {})
    repos = []
    for r in packed["rows"]:
        repos.append({
            "id": r[0],
            "name": r[1],
            "owner": r[2],
            "stars": r[3],
            "language": lang.get(str(r[5]), "Other"),
            "domain": dom.get(str(r[6]), "Other / General"),
            "subsystem": sub.get(str(r[7]), "General"),
            "license": r[8],
            "accelerators": [acc[str(i)] for i in (r[9] or []) if str(i) in acc],
            "quantization": [quant[str(i)] for i in (r[10] or []) if str(i) in quant],
            "primitives": r[11] or [],
            # App.jsx deliberately does NOT set `compatibility` on Tier-1 rows.
        })
    return repos, packed


def load_deep() -> Dict[str, Dict[str, Any]]:
    deep: Dict[str, Dict[str, Any]] = {}
    for path in glob.glob(os.path.join(DETAILS, "*.json")):
        with open(path, "r", encoding="utf-8") as f:
            deep.update(json.load(f))
    return deep


def load_stacks() -> List[Dict[str, Any]]:
    if not os.path.exists(STACKS):
        return []
    with open(STACKS, "r", encoding="utf-8") as f:
        return json.load(f).get("recipes", [])


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_engine_fingerprint() -> List[str]:
    """Guard against the JSX drifting away from the Python port."""
    if not os.path.exists(ARCHITECT):
        return ["AIStackArchitect.jsx not found — skipping fingerprint check"]
    src = open(ARCHITECT, "r", encoding="utf-8").read()
    problems = []
    probes = [
        (r"let pairScore = (\d+)", str(BASE), "pair base"),
        (r"pairScore \+= (\d+);\n\s+\w+\.push\(`Native", str(W_SAME_LANG), "same-language weight"),
        (r"\(langA === 'python' \|\| langB === 'python'\)|langA === 'python'", None, "python/native branch"),
        (r"0\.7 \* mean \+ 0\.3 \* weakest", None, "weakest-link blend"),
        (r"Math\.max\(5, Math\.min\(99,", None, "stack clamp"),
    ]
    for pattern, expected, label in probes:
        m = re.search(pattern, src)
        if not m:
            problems.append(f"fingerprint: '{label}' not found in AIStackArchitect.jsx")
        elif expected is not None and m.group(1) != expected:
            problems.append(f"fingerprint: '{label}' is {m.group(1)} in JSX but {expected} in this port")
    return problems


def section(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def audit(strict: bool = False) -> int:
    violations: List[str] = []
    repos, packed = load_published()
    deep = load_deep()
    stacks = load_stacks()
    by_id = {r["id"]: r for r in repos}
    by_full = {f"{r['owner']}/{r['name']}".lower(): r for r in repos}
    n = len(repos)

    violations += check_engine_fingerprint()

    # ---- A. Is there evidence to score with? ----
    section("A · Signal coverage across the whole published catalog")
    cov = {}
    for field in ("accelerators", "primitives"):
        cov[field] = sum(1 for r in repos if r.get(field))
    cov["compatibility (deep)"] = sum(1 for k, v in deep.items() if v.get("compatibility"))
    cov["compatibility (tier-1)"] = sum(1 for r in repos if r.get("compatibility"))
    cov["subsystem"] = sum(1 for r in repos if r.get("subsystem") not in (None, "General", "Unclassified"))
    print(f"{'field':30} {'rows':>7} {'share':>8}")
    for k, v in cov.items():
        print(f"{k:30} {v:7,} {100 * v / n:7.1f}%")

    if cov["compatibility (tier-1)"] == 0 and cov["compatibility (deep)"] > 0:
        violations.append(
            f"dead signal: {cov['compatibility (deep)']:,} tools carry `compatibility` in the Tier-2 "
            "shards, but 0 reach the Tier-1 rows the scorer reads (+12 can never fire)"
        )

    rows = packed["rows"]
    doms = packed["domains"]
    per = collections.defaultdict(lambda: dict(n=0, acc=0, prim=0, comp=0))
    for r in rows:
        d = per[doms[str(r[6])]]
        d["n"] += 1
        d["acc"] += bool(r[9])
        d["prim"] += bool(r[11])
        d["comp"] += bool((deep.get(str(r[0])) or {}).get("compatibility"))
    print(f"\n{'sector':44} {'n':>5} {'accel':>7} {'prim':>7} {'compat*':>8}")
    for k in sorted(per, key=lambda k: -per[k]["n"]):
        d = per[k]
        print(f"{k[:43]:44} {d['n']:5} {100 * d['acc'] / d['n']:6.1f}% "
              f"{100 * d['prim'] / d['n']:6.1f}% {100 * d['comp'] / d['n']:7.1f}%")

    # ---- B. What actually decides a pair score? ----
    section("B · Which signal decides a pair (200k random pairs)")
    rng = random.Random(SEED)
    signal_hits = collections.Counter()
    no_evidence = 0
    only_lang = 0
    for _ in range(200_000):
        a, b = rng.sample(repos, 2)
        _, fired = pair_score(a, b)
        for f in fired:
            signal_hits[f] += 1
        if not set(fired) - {"lang-same", "py-native", "ipc"}:
            no_evidence += 1
        if not set(fired) - {"lang-same", "py-native", "ipc", "license"}:
            only_lang += 1
    for k, v in signal_hits.most_common():
        print(f"  {k:16} {100 * v / 200_000:6.1f}% of pairs")
    print(f"\n  no accelerator/primitive/subsystem overlap : {100 * no_evidence / 200_000:5.1f}%")
    print(f"  decided purely by language (+license)       : {100 * only_lang / 200_000:5.1f}%")

    # ---- C. Score distribution ----
    section("C · Score distribution and reachable bands")
    pairs = [pair_score(*rng.sample(repos, 2))[0] for _ in range(100_000)]
    print(f"  pair scores : mean {statistics.mean(pairs):.1f}  median {statistics.median(pairs)}  "
          f"min {min(pairs)}  max {max(pairs)}  distinct {len(set(pairs))}")
    grades = collections.Counter()
    for _ in range(20_000):
        sample = rng.sample(repos, 4)
        scs = [pair_score(sample[i], sample[j])[0] for i in range(4) for j in range(i + 1, 4)]
        grades[grade(stack_score(scs))] += 1
    print("  4-tool stacks drawn at random:")
    for k, v in grades.most_common():
        print(f"    {k:34} {100 * v / 20_000:5.1f}%")

    # ---- D. Blueprints the product actually ships ----
    section("D · Shipped blueprints, scored as the UI scores them")
    missing_components = 0
    blueprint_scores = []
    for rec in stacks:
        resolved, missing = [], []
        for c in rec.get("components", []):
            if not c.get("found"):
                missing.append(f"{c.get('prefer')} (unresolved)")
                continue
            repo = by_id.get(c.get("id")) or by_full.get(f"{c['owner']}/{c['name']}".lower())
            if repo:
                resolved.append(repo)
            else:
                missing.append(f"{c['owner']}/{c['name']}")
                missing_components += 1
        scs = [pair_score(resolved[i], resolved[j])[0]
               for i in range(len(resolved)) for j in range(i + 1, len(resolved))]
        total = stack_score(scs)
        blueprint_scores.append((rec["title"], total, grade(total), len(resolved)))
        flag = f"  ✗ not renderable: {', '.join(missing)}" if missing else ""
        print(f"  {rec['title'][:32]:32} {total:3}/100  {grade(total):32} "
              f"{len(resolved)}/{len(rec.get('components', []))} roles{flag}")
    failing = [b for b in blueprint_scores if b[1] < GRADE_FRICTION]
    print(f"\n  {len(failing)}/{len(blueprint_scores)} curated blueprints grade below "
          f"'Production Viable' ({GRADE_FRICTION})")
    if missing_components:
        violations.append(
            f"{missing_components} blueprint component(s) resolve against the raw corpus but are "
            "absent from the published index — the UI substitutes a random tool at render time"
        )

    # ---- E. The polyglot tax ----
    section("E · Does adding the normal UI layer help or hurt?")
    core_names = ["lancedb/lancedb", "vllm-project/vllm", "FlagOpen/FlagEmbedding"]
    core = [by_full[x.lower()] for x in core_names]

    def score_of(rs: List[Dict[str, Any]]) -> int:
        return stack_score([pair_score(rs[i], rs[j])[0]
                            for i in range(len(rs)) for j in range(i + 1, len(rs))])

    base = score_of(core)
    print(f"  RAG core (Rust store + Python server + Python embedder) : {base:3}  {grade(base)}")
    for extra in ("open-webui/open-webui", "langfuse/langfuse"):
        rs = core + [by_full[extra.lower()]]
        s = score_of(rs)
        print(f"  + {extra:28}                       : {s:3}  {grade(s)}"
              f"  ({'DOWN' if s < base else 'UP'} by {abs(s - base)})")

    # ---- F. Redundancy is rewarded ----
    section("F · Are interchangeable tools rewarded? (same domain + same subsystem)")
    buckets = collections.defaultdict(list)
    for r in repos:
        buckets[(r["domain"], r["subsystem"])].append(r)
    same = []
    for members in buckets.values():
        if len(members) < 2:
            continue
        for _ in range(min(60, len(members) * (len(members) - 1) // 2)):
            same.append(pair_score(*rng.sample(members, 2))[0])
    catalog = [pair_score(*rng.sample(repos, 2))[0] for _ in range(60_000)]
    share = lambda xs, th: 100 * sum(1 for s in xs if s >= th) / len(xs)
    print(f"  same subsystem : mean {statistics.mean(same):5.1f}  ≥{HIGH_SYNERGY}: {share(same, HIGH_SYNERGY):4.1f}%  "
          f"<{GRADE_LOW}: {share(same, GRADE_LOW):4.1f}%  (n={len(same)})")
    print(f"  whole catalog  : mean {statistics.mean(catalog):5.1f}  ≥{HIGH_SYNERGY}: {share(catalog, HIGH_SYNERGY):4.1f}%  "
          f"<{GRADE_LOW}: {share(catalog, GRADE_LOW):4.1f}%  (n={len(catalog)})")
    print(f"  Δ mean = {statistics.mean(same) - statistics.mean(catalog):+.1f} → identical subsystem is scored as a bonus")

    # ---- G. License logic ----
    section("G · License reciprocity probes")
    def rec(name: str, lic: str) -> Dict[str, Any]:
        return {"name": name, "license": lic, "language": "Python", "accelerators": [],
                "primitives": [], "subsystem": "High-Throughput GPU Server", "stars": 1000}

    probes = [
        ("MIT vs Apache-2.0", "MIT", "Apache-2.0", False),
        ("Apache-2.0 vs AGPL-3.0 (network copyleft)", "Apache-2.0", "AGPL-3.0", True),
        ("LGPL-3.0 vs GPL-3.0 (permitted combination)", "LGPL-3.0", "GPL-3.0", False),
        ("MPL-2.0 vs GPL-3.0 (real conflict)", "MPL-2.0", "GPL-3.0", True),
        ("Unknown vs GPL-3.0 (unknown treated as safe)", "Unknown", "GPL-3.0", None),
        ("NOASSERTION vs MIT (unknown treated as safe)", "NOASSERTION", "MIT", None),
        ("CC-BY-NC-4.0 vs Apache-2.0 (non-commercial!)", "CC-BY-NC-4.0", "Apache-2.0", True),
    ]
    for label, la, lb, expected in probes:
        s, fired = pair_score(rec("a", la), rec("b", lb))
        hit = "license" in fired
        verdict = "" if expected is None else ("ok" if hit == expected else "MISMATCH")
        print(f"  {label:46} penalty={'YES' if hit else 'no ':3} {verdict}")
        if expected is not None and hit != expected:
            violations.append(f"license probe mismatch: {label} (penalty={hit}, expected={expected})")

    unknown = sum(1 for r in repos if r["license"] in ("Unknown", "NOASSERTION"))
    print(f"\n  {unknown:,} of {n:,} published rows ({100 * unknown / n:.1f}%) have Unknown/NOASSERTION "
          "license and are scored as permissive")

    # ---- H. Gerunds: docs are scoreable as architecture ----
    section("H · Non-code 'components'")
    docs = [r for r in repos if r["language"] in ("Markdown", "HTML", "TeX", "Jupyter Notebook")]
    a, b = docs[0], docs[1]
    print(f"  {len(docs):,} rows ({100 * len(docs) / n:.1f}%) are docs/notebooks yet occupy stack slots")
    print(f"  e.g. {a['owner']}/{a['name']} + {b['owner']}/{b['name']} → {pair_score(a, b)[0]}/100 "
          "(two markdown collections scored as a stack)")

    # ---- I. Self-pair ----
    section("I · Same tool in two layers")
    sample = by_full["lancedb/lancedb"]
    s, fired = pair_score(sample, sample)
    print(f"  lancedb × lancedb → {s}/100 ({', '.join(fired)}) — the UI allows selecting one tool twice")
    if s >= HIGH_SYNERGY:
        violations.append(f"self-pair scores {s} (High Synergy): identical tool can be counted as a stack")

    # ---- summary ----
    section("Verdict")
    print(f"  published tools                     : {n:,}")
    print(f"  blueprints below 'Production Viable': {len(failing)}/{len(blueprint_scores)}")
    print(f"  violations found by this harness    : {len(violations)}")
    for i, v in enumerate(violations, 1):
        print(f"    {i}. {v}")
    if strict and violations:
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit the Stack Architect compatibility score")
    parser.add_argument("--strict", action="store_true", help="exit 1 when a violation is found")
    args = parser.parse_args()
    return audit(strict=args.strict)


if __name__ == "__main__":
    sys.exit(main())
