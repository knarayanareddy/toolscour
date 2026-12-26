"""
Tests for harvest query assembly (pipeline/harvest_ai_tools.py) and the
scale-pass query builder (pipeline/scale_10k.py).

Regression lock for the stars-floor override bug found 2026-12-26:
appending ``stars:>=500`` after an explicit star range
(``stars:500..509 (llm OR ...) stars:>=500``) makes GitHub discard the
range and return the top-starred matches instead (33 results became
7,812 live). Every scale_10k micro-slice silently degenerated into the
same top-300 query, so the 500-2,000 star tail was never harvested.

Network-free: only the pure query builders are covered.
Run:  python3 -m unittest discover -s pipeline/tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from harvest_ai_tools import build_harvest_queries  # noqa: E402
from scale_10k import build_scale_queries  # noqa: E402


class TestStarsFloorAppend(unittest.TestCase):
    def test_floor_appended_only_when_no_stars_qualifier_present(self):
        queries = build_harvest_queries(
            queries=[
                "stars:500..509 (llm OR rag)",
                "topic:mcp stars:>=500 sort:stars-desc",
                "topic:llm",
            ]
        )
        self.assertEqual(queries[0], "stars:500..509 (llm OR rag)")
        self.assertEqual(queries[1], "topic:mcp stars:>=500 sort:stars-desc")
        self.assertEqual(queries[2], "topic:llm stars:>=500")

    def test_default_topic_queries_all_carry_the_floor(self):
        queries = build_harvest_queries(include_windows=False)
        self.assertTrue(queries)
        for q in queries:
            self.assertEqual(q.count("stars:"), 1, q)


class TestScaleQueries(unittest.TestCase):
    def test_no_scale_query_has_a_duplicate_stars_qualifier(self):
        for q in build_scale_queries(step=10):
            self.assertEqual(q.count("stars:"), 1, q)

    def test_tier_a_micro_slices_cover_the_tail(self):
        queries = build_scale_queries(step=10)
        self.assertIn("stars:500..509 (llm OR gpt OR chatgpt OR agentic OR embeddings OR rag)", queries)
        self.assertIn("stars:1990..1999 (llm OR gpt OR chatgpt OR agentic OR embeddings OR rag)", queries)

    def test_tier_b_slices_flagship_topics_including_mcp(self):
        queries = build_scale_queries(step=10)
        self.assertIn("topic:mcp stars:500..599", queries)
        self.assertIn("topic:llm stars:500..599", queries)
        self.assertIn("topic:generative-ai stars:500..599", queries)

    def test_alternate_keyword_groups_cover_other_vocabularies(self):
        queries = build_scale_queries(step=10)
        self.assertIn(
            "stars:500..509 (diffusion OR multimodal OR inference OR transformers OR neural OR autonomous)",
            queries,
        )
        self.assertIn(
            "stars:500..509 (speech OR vision OR robotics OR tensorflow OR pytorch OR classifier)",
            queries,
        )
        self.assertIn(
            "stars:2000..2099 (speech OR vision OR robotics OR tensorflow OR pytorch OR classifier)",
            queries,
        )

    def test_tier_d_slices_the_mid_band(self):
        queries = build_scale_queries(step=10)
        self.assertIn("stars:2000..2099 (llm OR gpt OR chatgpt OR agentic OR embeddings OR rag)", queries)
        self.assertIn("stars:11900..11999 (llm OR gpt OR chatgpt OR agentic OR embeddings OR rag)", queries)


if __name__ == "__main__":
    unittest.main()
