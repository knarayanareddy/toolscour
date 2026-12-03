"""
Blueprint integrity tests (stdlib unittest — CI runs `unittest discover`).

The explorer resolves stack components against the *published* Tier-1 index.
A recipe resolved against the raw corpus can point at a repo the UI cannot
find; the old fallback then substituted a random tool, so the same "verified"
blueprint rendered different components on every mount (and the copy-to-
clipboard text silently dropped the layer). These tests pin the invariant:
every component a recipe claims to have found must exist in the shipped index,
and unresolved layers must be labelled, never invented.

Run:  python3 -m unittest discover -s pipeline/tests -v
"""

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STACKS = os.path.join(ROOT, "web/public/data/stacks.json")
PACKED = os.path.join(ROOT, "web/public/catalog-packed.json")


def _load():
    if not (os.path.exists(STACKS) and os.path.exists(PACKED)):
        raise unittest.SkipTest("stacks.json / catalog-packed.json not generated")
    with open(STACKS, "r", encoding="utf-8") as f:
        recipes = json.load(f)["recipes"]
    with open(PACKED, "r", encoding="utf-8") as f:
        published = {row[0] for row in json.load(f)["rows"]}
    return recipes, published


class TestBlueprintIntegrity(unittest.TestCase):
    def setUp(self):
        self.recipes, self.published = _load()

    def test_every_resolved_component_is_published(self):
        """No blueprint may reference a tool the explorer cannot render."""
        offenders = [
            f"{recipe['id']}: {comp.get('owner')}/{comp.get('name')}"
            for recipe in self.recipes
            for comp in recipe["components"]
            if comp.get("found") and comp.get("id") not in self.published
        ]
        self.assertEqual(offenders, [], "components absent from the published index")

    def test_unresolved_roles_carry_a_reference_name(self):
        """A missing layer must be named, so the UI can label it instead of guessing."""
        for recipe in self.recipes:
            for comp in recipe["components"]:
                if comp.get("found"):
                    continue
                with self.subTest(recipe=recipe["id"], role=comp["role"]):
                    self.assertTrue(comp.get("prefer"), "lost its prefer list")
                    self.assertTrue(comp.get("reference"), "no reference name to display")
                    self.assertTrue(comp.get("reason"), "no stated reason")

    def test_components_are_unique_within_a_recipe(self):
        """One tool must not occupy two layers (it cannot integrate with itself)."""
        for recipe in self.recipes:
            ids = [c["id"] for c in recipe["components"] if c.get("found")]
            with self.subTest(recipe=recipe["id"]):
                self.assertEqual(len(ids), len(set(ids)), "a tool repeats across layers")

    def test_resolved_counts_match_components(self):
        for recipe in self.recipes:
            found = sum(1 for c in recipe["components"] if c.get("found"))
            with self.subTest(recipe=recipe["id"]):
                self.assertEqual(recipe["resolved"], f"{found}/{len(recipe['components'])}")

    def test_recipes_are_narratively_complete(self):
        """A blueprint without rationale/tradeoffs is a list, not an architecture."""
        self.assertGreaterEqual(len(self.recipes), 6)
        for recipe in self.recipes:
            with self.subTest(recipe=recipe["id"]):
                self.assertGreaterEqual(len(recipe["components"]), 3)
                self.assertTrue(recipe.get("why_it_works"))
                self.assertTrue(recipe.get("tradeoffs"))
                self.assertTrue(recipe.get("goal"))


if __name__ == "__main__":
    unittest.main()
