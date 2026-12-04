"""
Tests for curated-list integration (discovery + provenance).

Run:  python3 -m unittest discover -s pipeline/tests -v

These are network-free: only the pure parsing/shaping helpers are covered, so
the suite stays fast and CI-safe.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from curated_lists import (  # noqa: E402
    CURATED_LISTS,
    extract_repo_links,
    membership_ids,
    node_to_raw,
)


class TestMembershipCounting(unittest.TestCase):
    def test_same_repo_matched_twice_from_one_readme_counts_once(self):
        # An alias and the canonical name both resolve to the same record; the
        # list must still contribute one membership, not two.
        matched = [{"id": 7}, {"id": 7}, {"id": 9}]
        self.assertEqual(membership_ids(matched), ["7", "9"])

    def test_unpublished_and_idless_records_are_skipped(self):
        matched = [{"id": 1}, {"name": "no-id"}, {"id": 2}]
        self.assertEqual(membership_ids(matched, published={"2"}), ["2"])

    def test_order_is_preserved(self):
        self.assertEqual(membership_ids([{"id": 3}, {"id": 1}, {"id": 2}]), ["3", "1", "2"])


class TestLinkExtraction(unittest.TestCase):
    def test_extracts_owner_and_repo(self):
        md = "- [vLLM](https://github.com/vllm-project/vllm) — serving engine"
        self.assertEqual(extract_repo_links(md), {("vllm-project", "vllm")})

    def test_strips_git_suffix_and_trailing_punctuation(self):
        md = "see https://github.com/ggml-org/llama.cpp.git. and https://github.com/a/b)."
        self.assertEqual(extract_repo_links(md), {("ggml-org", "llama.cpp"), ("a", "b")})

    def test_drops_navigation_urls(self):
        md = (
            "https://github.com/topics/llm "
            "https://github.com/orgs/foo/people "
            "https://github.com/sponsors/bar "
            "https://github.com/features/copilot "
            "https://github.com/realowner/realrepo"
        )
        self.assertEqual(extract_repo_links(md), {("realowner", "realrepo")})

    def test_subpaths_still_resolve_to_their_repo(self):
        """.../owner/repo/issues is a real repo reference and is kept."""
        md = "https://github.com/owner/repo/issues/12"
        self.assertEqual(extract_repo_links(md), {("owner", "repo")})

    def test_deduplicates_and_lowercases(self):
        md = ("https://github.com/Comfy-Org/ComfyUI "
              "https://github.com/comfy-org/comfyui")
        self.assertEqual(extract_repo_links(md), {("comfy-org", "comfyui")})

    def test_handles_empty_and_missing_readme(self):
        self.assertEqual(extract_repo_links(""), set())
        self.assertEqual(extract_repo_links(None), set())


class TestCanonicalNaming(unittest.TestCase):
    """Curated lists routinely link renamed repos (jmorganca/ollama)."""

    def test_prefers_name_with_owner_over_the_link(self):
        node = {
            "databaseId": 123,
            "name": "ollama",
            "nameWithOwner": "ollama/ollama",
            "stargazerCount": 188000,
            "forkCount": 100,
            "primaryLanguage": {"name": "Go"},
            "licenseInfo": {"spdxId": "MIT"},
            "repositoryTopics": {"nodes": [{"topic": {"name": "llm"}}]},
            "pushedAt": "2026-11-30T00:00:00Z",
            "description": "Get up and running with LLMs",
        }
        raw = node_to_raw("jmorganca", "ollama", node)
        self.assertEqual(raw["owner"], "ollama")
        self.assertEqual(raw["name"], "ollama")
        self.assertEqual(raw["topics"], ["llm"])
        self.assertEqual(raw["source"], "curated-list")

    def test_falls_back_to_link_when_api_omits_name_with_owner(self):
        node = {"databaseId": 1, "name": "x", "stargazerCount": 500}
        raw = node_to_raw("OldOwner", "x", node)
        self.assertEqual(raw["owner"], "OldOwner")


class TestAllowlist(unittest.TestCase):
    def test_allowlist_is_ai_specific_and_excludes_the_master_list(self):
        """The general master index must never be a discovery source."""
        self.assertNotIn("sindresorhus/awesome", CURATED_LISTS)
        for slug in CURATED_LISTS:
            with self.subTest(slug=slug):
                self.assertIn("/", slug)
                self.assertGreater(len(slug.split("/")), 1)

    def test_allowlist_has_no_duplicates(self):
        self.assertEqual(len(CURATED_LISTS), len(set(CURATED_LISTS)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
