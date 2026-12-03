"""
Architectural role classifier — accuracy is measured, not assumed.

The compatibility engine uses roles for three things: layer-fit checks,
redundancy detection, and deciding whether a docs artefact is masquerading as a
runtime component. A classifier that quietly degrades would make the score lie,
so this test scores it against a hand-labelled set of well-known tools and fails
below 88%.

Run:  python3 -m unittest discover -s pipeline/tests -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from compat_roles import classify, role_scores, ROLES  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORPUS = os.path.join(ROOT, "web/public/repos.json")

# Hand-labelled expectations. `owner/name` is used so duplicate repo names
# ("chroma" exists as a Hugging Face model too) cannot resolve to the wrong row.
LABELS = {
    "chroma-core/chroma": "store",
    "qdrant/qdrant": "store",
    "lancedb/lancedb": "store",
    "weaviate/weaviate": "store",
    "milvus-io/milvus": "store",
    "pgvector/pgvector": "store",
    "flagopen/flagembedding": "embedder",
    "baai/bge-m3": "embedder",
    "qdrant/fastembed": "embedder",
    "vllm-project/vllm": "server",
    "ggml-org/llama.cpp": "server",
    "ollama/ollama": "server",
    "sgl-project/sglang": "server",
    "tencent/ncnn": "server",
    "alibaba/mnn": "server",
    "pytorch/executorch": "server",
    "ggml-org/whisper.cpp": "asr",
    "systran/faster-whisper": "asr",
    "openai/whisper": "asr",
    "2noise/chattts": "tts",
    "suno/bark": "tts",
    "rhasspy/piper": "tts",
    "langchain-ai/langgraph": "orchestrator",
    "crewaiinc/crewai": "orchestrator",
    "microsoft/autogen": "orchestrator",
    "e2b-dev/e2b": "sandbox",
    "langfuse/langfuse": "tracer",
    "arize-ai/phoenix": "tracer",
    "eleutherai/lm-evaluation-harness": "eval",
    "guardrails-ai/guardrails": "guardrail",
    "promptfoo/promptfoo": ("eval", "guardrail"),
    "voxel51/fiftyone": "eval",
    "unslothai/unsloth": "trainer",
    "huggingface/peft": "trainer",
    "deepspeedai/deepspeed": "trainer",
    "huggingface/trl": "trainer",
    "open-webui/open-webui": "ui",
    "chatboxai/chatbox": "ui",
    "ultralytics/ultralytics": "vision",
    "huggingface/transformers": ("model", "orchestrator"),
}


class TestRoleClassifier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(CORPUS):
            raise unittest.SkipTest("corpus not harvested")
        with open(CORPUS, "r", encoding="utf-8") as f:
            corpus = json.load(f)
        cls.by_full = {f"{r['owner']}/{r['name']}".lower(): r for r in corpus}

    def test_accuracy_on_labelled_set(self):
        checked = correct = 0
        misses = []
        for full, expected in LABELS.items():
            repo = self.by_full.get(full)
            if repo is None:
                continue  # not harvested yet; other tests cover publication
            checked += 1
            got = classify(repo)
            allowed = expected if isinstance(expected, tuple) else (expected,)
            if got in allowed:
                correct += 1
            else:
                misses.append(f"{full}: expected {allowed}, got {got}")
        self.assertGreater(checked, 30, "labelled sample too small")
        accuracy = correct / checked
        self.assertGreaterEqual(
            accuracy, 0.88,
            f"role accuracy {accuracy:.0%} ({correct}/{checked}) — misses: " + "; ".join(misses),
        )

    def test_roles_are_from_the_vocabulary(self):
        for full in list(LABELS)[:12]:
            repo = self.by_full.get(full)
            if repo:
                self.assertIn(classify(repo), ROLES, full)

    def test_markdown_and_skill_packs_are_docs(self):
        repo = {"name": "some-skills", "owner": "x", "language": "Markdown",
                "artifact": "Agent Skill Pack", "subsystem": "General Agentic Frameworks",
                "domain": "Agentic Frameworks & Multi-Agent Swarms", "description": ""}
        self.assertEqual(classify(repo), "docs")

    def test_tag_spam_does_not_outvote_the_description(self):
        """A chat UI listing MCP support is still a chat UI."""
        chat_ui = {
            "name": "chatbox", "owner": "chatboxai", "language": "TypeScript",
            "artifact": "UI / Application", "subsystem": "AI Applications & End-User Products",
            "domain": "AI Frameworks, Apps & Product Builders",
            "description": "Powerful AI client for desktop",
            "topics": ["mcp", "gguf", "agents", "openai", "function-calling", "tool-use"],
        }
        self.assertEqual(classify(chat_ui), "ui")


if __name__ == "__main__":
    unittest.main()
