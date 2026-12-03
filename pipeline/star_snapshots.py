#!/usr/bin/env python3
"""
Daily star snapshots — the history a sparkline needs, recorded before it is used.

The catalog is re-harvested every night, so yesterday's star counts only exist if
something wrote them down. This records one compact entry per UTC day and keeps
a rolling window, so the file stays bounded (~40 KB for 180 days) instead of
growing forever in Git.

What is stored:

  days      one ISO date per recorded run, oldest first
  totals    total stars and published tool count, aligned with `days`
  domains   stars per sector (the ten locked sectors), aligned with `days`
  top       star counts for the top-N repos by current stars, aligned with `days`

Alignment is the contract: every array has exactly ``len(days)`` entries, index 0
is the oldest day. Rows reused from a previous snapshot are carried forward so a
repo that leaves the top-N keeps its history for as long as it stays in the file.

Usage:
  python3 pipeline/star_snapshots.py                 # record today
  python3 pipeline/star_snapshots.py --date 2026-12-03
  python3 pipeline/star_snapshots.py --dry-run
"""

import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PACKED = os.path.join(ROOT, "web/public/catalog-packed.json")
DEFAULT_OUT = os.path.join(ROOT, "web/public/data/star-history.json")

WINDOW_DAYS = 180
TOP_N = 120

# Tier-1 column order (pipeline/shard_builder.py)
COL_ID = 0
COL_STARS = 3
COL_DOMAIN = 6


def load_published(path: str = DEFAULT_PACKED) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def empty_history() -> Dict[str, Any]:
    return {
        "schema": 1,
        "window_days": WINDOW_DAYS,
        "generated_at": None,
        "days": [],
        "totals": {"stars": [], "tools": []},
        "domains": {},
        "top": {},
        "top_ids": [],
    }


def _slice_tail(series: List[Any], window: int) -> List[Any]:
    return series[-window:] if window > 0 else []


def record(
    history: Dict[str, Any],
    packed: Dict[str, Any],
    day: str,
    *,
    window: int = WINDOW_DAYS,
    top_n: int = TOP_N,
) -> Dict[str, Any]:
    """Record (or overwrite) one day. Pure: returns a new history dict."""
    history = json.loads(json.dumps(history)) if history else empty_history()
    domains_idx = packed.get("domains") or {}
    rows = packed.get("rows") or []

    ranked = sorted(rows, key=lambda r: -(r[COL_STARS] or 0))
    top_ids = [str(r[COL_ID]) for r in ranked[:top_n]]

    stars_by_id = {str(r[COL_ID]): r[COL_STARS] or 0 for r in ranked}
    domain_totals: Dict[str, int] = {name: 0 for name in domains_idx.values()}
    for r in rows:
        name = domains_idx.get(str(r[COL_DOMAIN]))
        if name is not None:
            domain_totals[name] = domain_totals.get(name, 0) + (r[COL_STARS] or 0)

    days: List[str] = history.get("days", [])
    if day in days:
        # Re-recording the same day replaces it: a re-run or a manual snapshot
        # must never append a duplicate column.
        idx = days.index(day)
        days = days[:idx] + [day] + days[idx + 1:]
        keep = idx  # overwrite in place, then re-window below
    else:
        days = days + [day]
        keep = len(days) - 1

    def place(series: List[Any], value: Any) -> List[Any]:
        series = list(series)
        while len(series) < len(days):
            series.append(None)
        series[keep] = value
        return series

    totals = history.get("totals") or {}
    total_stars = place(totals.get("stars", []), sum(r[COL_STARS] or 0 for r in rows))
    total_tools = place(totals.get("tools", []), len(rows))

    domain_series = history.get("domains") or {}
    new_domains = {}
    for name in sorted(set(domain_series) | set(domain_totals)):
        new_domains[name] = place(domain_series.get(name, []), domain_totals.get(name, 0))

    top_series = history.get("top") or {}
    new_top = {}
    for rid in top_ids:
        new_top[rid] = place(top_series.get(rid, []), stars_by_id.get(rid, 0))

    # Carry forward series for repos that dropped out of the top-N but are still
    # in the window: their history is already recorded, so keep the tail.
    previous_top_ids = history.get("top_ids") or []
    for rid, series in top_series.items():
        if rid in new_top:
            continue
        carried = place(series, None)
        if any(v is not None for v in carried[-window:]):
            new_top[rid] = carried

    # Trim to the rolling window — every array is sliced by the same amount so
    # alignment survives.
    order = sorted(range(len(days)), key=lambda i: days[i])
    days = [days[i] for i in order]
    if window > 0 and len(days) > window:
        drop = len(days) - window
        days = days[drop:]
        total_stars = total_stars[drop:]
        total_tools = total_tools[drop:]
        new_domains = {k: v[drop:] for k, v in new_domains.items()}
        new_top = {k: v[drop:] for k, v in new_top.items()}

    history.update({
        "schema": 1,
        "window_days": window,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "days": days,
        "totals": {"stars": total_stars, "tools": total_tools},
        "domains": new_domains,
        "top": new_top,
        "top_ids": top_ids,
    })
    return history


def is_unchanged(old: Dict[str, Any], new: Dict[str, Any]) -> bool:
    """True when a re-record would write the same data.

    `generated_at` is excluded on purpose: it moves on every run, so comparing
    it would make the daily commit step fire on every push to main even when
    the numbers did not budge.
    """
    ignore = {"generated_at"}
    return (
        {k: v for k, v in old.items() if k not in ignore}
        == {k: v for k, v in new.items() if k not in ignore}
    )


def coverage(history: Dict[str, Any]) -> str:
    days = history.get("days") or []
    if not days:
        return "no days recorded"
    return f"{len(days)} day(s): {days[0]} → {days[-1]}"


def main() -> None:
    ap = argparse.ArgumentParser(description="Record a daily star snapshot")
    ap.add_argument("--packed", default=DEFAULT_PACKED)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--window", type=int, default=WINDOW_DAYS)
    ap.add_argument("--top", type=int, default=TOP_N)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    try:
        parsed = datetime.strptime(args.date, "%Y-%m-%d").date()
    except ValueError:
        raise SystemExit(f"invalid --date {args.date!r}, expected YYYY-MM-DD")

    packed = load_published(args.packed)
    history = empty_history()
    if os.path.exists(args.out):
        with open(args.out, "r", encoding="utf-8") as f:
            history = json.load(f)

    previous = json.loads(json.dumps(history)) if history else empty_history()
    history = record(history, packed, parsed.isoformat(), window=args.window, top_n=args.top)
    before = len(previous.get("days") or [])
    after = len(history["days"])

    print(f"⭐ Star snapshot {parsed.isoformat()}: {len(packed['rows'])} tools, "
          f"{history['totals']['stars'][-1]:,} stars")
    print(f"   history: {before} → {after} day(s) · {coverage(history)}")

    if before and is_unchanged(previous, history):
        print("   unchanged since the last run — nothing written")
        return

    if args.dry_run:
        print("   (dry run — nothing written)")
        return

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(history, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    size_kb = os.path.getsize(args.out) / 1024
    print(f"   wrote {os.path.relpath(args.out, ROOT)} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
