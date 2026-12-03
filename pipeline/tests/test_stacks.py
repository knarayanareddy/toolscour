"""Blueprint integrity tests.

The explorer resolves stack components by looking them up in the *published*
Tier-1 index. A recipe resolved against the raw corpus can point at a repo the
UI cannot find; the old fallback then substituted a random tool, so the same
"verified" blueprint rendered different components on every mount (and the
copy-to-clipboard text silently dropped the layer). These tests pin the
invariant: every component a recipe claims to have found must exist in the
shipped index, and unresolved layers must be labelled, not invented.
"""

import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STACKS = os.path.join(ROOT, "web/public/data/stacks.json")
PACKED = os.path.join(ROOT, "web/public/catalog-packed.json")


@pytest.fixture(scope="module")
def stacks():
    if not os.path.exists(STACKS):
        pytest.skip("stacks.json not generated")
    with open(STACKS, "r", encoding="utf-8") as f:
        return json.load(f)["recipes"]


@pytest.fixture(scope="module")
def published_ids():
    if not os.path.exists(PACKED):
        pytest.skip("catalog-packed.json not generated")
    with open(PACKED, "r", encoding="utf-8") as f:
        packed = json.load(f)
    return {row[0] for row in packed["rows"]}


def test_every_resolved_component_is_published(stacks, published_ids):
    """No blueprint may reference a tool the explorer cannot render."""
    offenders = []
    for recipe in stacks:
        for comp in recipe["components"]:
            if comp.get("found") and comp.get("id") not in published_ids:
                offenders.append(f"{recipe['id']}: {comp.get('owner')}/{comp.get('name')}")
    assert not offenders, "components absent from the published index: " + ", ".join(offenders)


def test_unresolved_roles_carry_a_reference_name(stacks):
    """A missing layer must be named, so the UI can label it instead of guessing."""
    for recipe in stacks:
        for comp in recipe["components"]:
            if not comp.get("found"):
                assert comp.get("prefer"), f"{recipe['id']}/{comp['role']} lost its prefer list"
                assert comp.get("reference"), f"{recipe['id']}/{comp['role']} has no reference name"
                assert comp.get("reason"), f"{recipe['id']}/{comp['role']} has no stated reason"


def test_components_are_unique_within_a_recipe(stacks):
    """One tool must not occupy two layers (it cannot integrate with itself)."""
    for recipe in stacks:
        ids = [c["id"] for c in recipe["components"] if c.get("found")]
        assert len(ids) == len(set(ids)), f"{recipe['id']} repeats a tool across layers"


def test_resolved_counts_match_components(stacks):
    for recipe in stacks:
        found = sum(1 for c in recipe["components"] if c.get("found"))
        assert recipe["resolved"] == f"{found}/{len(recipe['components'])}"


def test_recipes_are_narratively_complete(stacks):
    """A blueprint without rationale/tradeoffs is a list, not an architecture."""
    assert len(stacks) >= 6
    for recipe in stacks:
        assert len(recipe["components"]) >= 3, recipe["id"]
        assert recipe.get("why_it_works"), recipe["id"]
        assert recipe.get("tradeoffs"), recipe["id"]
        assert recipe.get("goal"), recipe["id"]
