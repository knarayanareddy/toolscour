"""
Regression tests for the AI relevance gate and domain fallback.

Run:  python3 -m unittest discover -s pipeline/tests -v
CI:   .github/workflows/deploy.yml -> "Run Pipeline Tests"

These lock down the fix for the taxonomy fallback bug: before the gate,
every repo with a zero taxonomy score was bucketed into
"Foundation Models & Weights" — including `linux`, `react` and
`public-apis` — which put 6,335 of 15,009 records (42%) in Foundation.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from taxonomy_ai import (  # noqa: E402
    OTHER_DOMAIN,
    OTHER_SUBSYSTEM,
    classify_domain_and_subsystem,
    enrich_repository_record,
    score_ai_relevance,
)


class TestAiRelevanceGate(unittest.TestCase):
    NON_AI = [
        ("build-your-own-x", "Master programming by recreating your favorite technologies from scratch.", []),
        ("awesome", "Awesome lists about all kinds of interesting topics", ["awesome", "awesome-list"]),
        ("public-apis", "A collective list of free APIs", ["api", "list"]),
        ("freeCodeCamp", "Open source codebase and curriculum. Learn to code for free.", ["education"]),
        ("linux", "Linux kernel source tree", ["kernel", "linux"]),
        ("react", "The library for web and native user interfaces.", ["react", "javascript"]),
        ("vue", "This is the repo for Vue 2.", ["vue", "javascript"]),
        ("free-programming-books", "Freely available programming books", ["books", "education"]),
        ("system-design-primer", "Learn how to design large-scale systems.", ["system-design"]),
        ("jsonlint", "A JSON parser and validator with a CLI.", ["json"]),
        ("sprites", "Repository containing many Pokemon sprites", ["sprites", "pokemon"]),
    ]

    AI = [
        ("tensorflow", "An Open Source Machine Learning Framework for Everyone", ["tensorflow", "machine-learning"]),
        ("vllm", "A high-throughput and memory-efficient inference engine for LLMs", ["llm", "inference"]),
        ("ollama", "Get up and running with large language models locally.", ["llm"]),
        ("langchain", "Build context-aware reasoning applications", ["llm", "agents"]),
        ("ComfyUI-Crystools", "A powerful set of tools for ComfyUI", []),
        ("mlx", "MLX: An array framework for Apple silicon", ["mlx"]),
        ("whisper", "Robust Speech Recognition via Large-Scale Weak Supervision", ["speech"]),
        ("skills", "Skills for Real Engineers. Straight from my .agents directory.", []),
        ("anthropic-skills", "Agent Skills for Claude", ["agent-skills"]),
        ("eSearch", "Screenshot offline OCR, search and translate", []),
    ]

    def test_non_ai_repos_are_rejected(self):
        for name, desc, topics in self.NON_AI:
            with self.subTest(repo=name):
                self.assertFalse(score_ai_relevance(name, desc, topics)["ai_relevant"])

    def test_ai_repos_are_accepted(self):
        for name, desc, topics in self.AI:
            with self.subTest(repo=name):
                self.assertTrue(score_ai_relevance(name, desc, topics)["ai_relevant"])

    def test_agent_topic_alone_is_not_decisive(self):
        """Monitoring/telemetry agents use the bare "agent" topic too."""
        result = score_ai_relevance(
            "node-exporter", "Prometheus exporter for hardware and OS metrics",
            ["prometheus", "monitoring", "agent"])
        self.assertFalse(result["ai_relevant"])


class TestFallbackBucket(unittest.TestCase):
    def test_non_ai_never_lands_in_foundation(self):
        for name, desc, topics in TestAiRelevanceGate.NON_AI:
            with self.subTest(repo=name):
                domain, subsystem = classify_domain_and_subsystem(name, desc, topics, "Go")
                self.assertEqual(domain, OTHER_DOMAIN)
                self.assertEqual(subsystem, OTHER_SUBSYSTEM)

    def test_unspecified_ai_routes_by_artifact(self):
        """With no domain vocabulary, the artifact class decides the sector."""
        # a model artifact belongs in Foundation ...
        self.assertEqual(
            classify_domain_and_subsystem("bert", "A model", [], "Python",
                                          ai_relevant=True, artifact="Model / Weights")[0],
            "Foundation Models & Weights")
        # ... but an app/service artifact is an app, not "weights"
        self.assertEqual(
            classify_domain_and_subsystem("n8n", "Workflow automation with AI", ["ai"],
                                          "TypeScript", ai_relevant=True,
                                          artifact="Application / Service")[0],
            "AI Frameworks, Apps & Product Builders")
        # ... a serving runtime is inference infrastructure
        self.assertEqual(
            classify_domain_and_subsystem("x", "An engine", [], "Go", ai_relevant=True,
                                          artifact="Runtime / Serving Engine")[0],
            "Local Inference Engines & Model Serving")

    def test_foundation_is_no_longer_a_catch_all(self):
        for artifact in ("Application / Service", "Framework", "Library / SDK",
                         "UI / Application", "Template / Starter"):
            with self.subTest(artifact=artifact):
                domain, _ = classify_domain_and_subsystem(
                    "thing", "no vocabulary here", [], "Python",
                    ai_relevant=True, artifact=artifact)
                self.assertNotEqual(domain, "Foundation Models & Weights")

    def test_specific_domain_beats_foundation_on_tie(self):
        """langchain: llm (+Foundation) and agents (+Agentic) must not fall back."""
        domain, _ = classify_domain_and_subsystem(
            "langchain", "Build LLM applications", ["llm", "agents"], "Python")
        self.assertEqual(domain, "Agentic Frameworks & Multi-Agent Swarms")


class TestMatchingPrecision(unittest.TestCase):
    def test_short_slug_does_not_match_inside_words(self):
        """"rag" must not match "storage"; "ml" must not match "html"."""
        result = score_ai_relevance(
            "storage-tool", "A storage manager for html pages", ["storage", "html"])
        self.assertEqual(result["signals"], [])
        self.assertFalse(result["ai_relevant"])

    def test_hyphenated_slug_matches_plain_phrase(self):
        result = score_ai_relevance(
            "x", "An open source machine learning compiler", ["compiler"])
        self.assertTrue(result["ai_relevant"])

    def test_guide_is_not_an_ide(self):
        """The old substring matcher saw "ide" inside "guide"."""
        domain, _ = classify_domain_and_subsystem(
            "style-guide", "A guide for team style conventions", ["guide", "docs"], "Markdown")
        self.assertNotEqual(domain, "Autonomous Code Generation & IDE Intelligence")


class TestEnrichmentContract(unittest.TestCase):
    def test_enrichment_is_deterministic(self):
        raw = {
            "id": 42, "name": "vllm", "owner": "vllm-project",
            "description": "High-throughput LLM inference engine",
            "topics": ["llm", "inference"], "language": "Python",
            "stars": 50000, "forks": 4000, "pushed_at": "2026-11-01T00:00:00Z",
        }
        a = enrich_repository_record(dict(raw))
        b = enrich_repository_record(dict(raw))
        self.assertEqual(a["domain"], b["domain"])
        self.assertEqual(a["beginner_intel"], b["beginner_intel"])

    def test_record_carries_relevance_fields(self):
        raw = {
            "id": 1, "name": "linux", "owner": "torvalds",
            "description": "Linux kernel source tree", "topics": ["kernel"],
            "language": "C", "stars": 200000, "forks": 50000,
            "pushed_at": "2026-10-01T00:00:00Z",
        }
        rec = enrich_repository_record(raw)
        self.assertIs(rec["ai_relevant"], False)
        self.assertEqual(rec["domain"], OTHER_DOMAIN)
        self.assertIsInstance(rec["ai_signals"], list)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestSectorRebalance(unittest.TestCase):
    def test_edge_sector_folded_into_local_inference(self):
        from taxonomy_ai import TAXONOMY_RULES
        self.assertNotIn("Edge AI, Mobile & Embedded Runtimes", TAXONOMY_RULES)
        domain, subsystem = classify_domain_and_subsystem(
            "tinyml-tool", "Run neural nets on microcontrollers", ["tinyml"], "C")
        self.assertEqual(domain, "Local Inference Engines & Model Serving")
        self.assertEqual(subsystem, "Microcontroller & Embedded AI")

    def test_ten_sectors_preserved(self):
        """The design locks 10 data hues; the rebalance must keep exactly 10."""
        from taxonomy_ai import TAXONOMY_RULES
        self.assertEqual(len(TAXONOMY_RULES), 10)
        self.assertIn("AI Frameworks, Apps & Product Builders", TAXONOMY_RULES)

    def test_ambiguous_brand_names_are_not_decisive(self):
        """"gpt" is a partition table, "gemini" is an exchange."""
        for name, desc, topics in [
            ("Limine", "Modern secure portable bootloader", ["bootloader", "uefi", "gpt", "mbr"]),
            ("gemini-crypto", "Gemini exchange API client", ["gemini", "crypto"]),
            ("mistral-weather", "Mistral wind forecasting", ["mistral", "weather"]),
        ]:
            with self.subTest(repo=name):
                self.assertFalse(score_ai_relevance(name, desc, topics)["ai_relevant"])


class TestStaleEviction(unittest.TestCase):
    def _rec(self, days, stars, name="tool", owner="acme"):
        return {"pushed_day": days, "stars": stars, "name": name, "owner": owner}

    def test_stale_tail_is_evicted(self):
        from shard_builder import stale_eviction_reason
        self.assertIsNotNone(stale_eviction_reason(self._rec(800, 600)))
        self.assertIsNotNone(stale_eviction_reason(self._rec(1200, 3000)))

    def test_active_and_landmark_repos_survive(self):
        from shard_builder import stale_eviction_reason
        self.assertIsNone(stale_eviction_reason(self._rec(30, 600)))        # active
        self.assertIsNone(stale_eviction_reason(self._rec(900, 60000)))     # landmark stars
        self.assertIsNone(stale_eviction_reason(self._rec(-1, 600)))        # unknown push date (HF)
        self.assertIsNone(stale_eviction_reason(self._rec(2000, 400, name="whisper", owner="openai")))
