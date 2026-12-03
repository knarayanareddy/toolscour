"""
AI ToolScour — architectural role classification
================================================

A compatibility score can only be *prescriptive* if it knows what a tool is in
a stack: a vector store and an embedder integrate; two vector stores compete;
a SKILL.md collection cannot occupy a runtime layer.

The taxonomy's own `domain`/`subsystem` labels are the first signal but they are
not sufficient (open-webui is filed under "High-Throughput GPU Servers",
lm-evaluation-harness under "General Foundation Models"). So roles are scored
from three evidence sources:

  1. weighted text patterns over name / description / topics / keywords / usecases
  2. explicit subsystem maps (the taxonomy's most specific field)
  3. artifact class and domain as the final fallback

Everything is deterministic — no LLM, no randomness, no file-order dependence.
`ROLE_PATTERNS` is ordered only for tie-breaking.

Accuracy is measured, not assumed: `pipeline/tests/test_compat_roles.py` scores
this classifier against a hand-labelled set of 44 well-known tools and fails if
it drops below 80%.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Pattern, Tuple

ROLE_MODEL = "model"
ROLE_SERVER = "server"
ROLE_STORE = "store"
ROLE_EMBEDDER = "embedder"
ROLE_ORCHESTRATOR = "orchestrator"
ROLE_SANDBOX = "sandbox"
ROLE_ADAPTER = "adapter"
ROLE_UI = "ui"
ROLE_TRAINER = "trainer"
ROLE_TRACER = "tracer"
ROLE_EVAL = "eval"
ROLE_GUARDRAIL = "guardrail"
ROLE_ASR = "asr"
ROLE_TTS = "tts"
ROLE_VISION = "vision"
ROLE_DOCS = "docs"

ROLES = [
    ROLE_MODEL, ROLE_SERVER, ROLE_STORE, ROLE_EMBEDDER, ROLE_ORCHESTRATOR,
    ROLE_SANDBOX, ROLE_ADAPTER, ROLE_UI, ROLE_TRAINER, ROLE_TRACER, ROLE_EVAL,
    ROLE_GUARDRAIL,
    ROLE_ASR, ROLE_TTS, ROLE_VISION, ROLE_DOCS,
]

# Roles that can sit next to each other in a working pipeline (symmetric).
# Absence of an edge does not mean "broken" — it means the pair does not
# integrate directly, which is what the scorer reports as a weak seam.
ADJACENCY = {
    ROLE_MODEL: {ROLE_SERVER, ROLE_TRAINER, ROLE_EMBEDDER, ROLE_VISION, ROLE_ASR, ROLE_TTS},
    ROLE_SERVER: {ROLE_MODEL, ROLE_UI, ROLE_ORCHESTRATOR, ROLE_STORE, ROLE_EMBEDDER,
                  ROLE_TRACER, ROLE_EVAL, ROLE_GUARDRAIL, ROLE_ADAPTER, ROLE_VISION,
                  ROLE_ASR, ROLE_TTS},
    ROLE_STORE: {ROLE_EMBEDDER, ROLE_ORCHESTRATOR, ROLE_SERVER, ROLE_UI},
    ROLE_EMBEDDER: {ROLE_STORE, ROLE_ORCHESTRATOR, ROLE_SERVER, ROLE_MODEL},
    ROLE_ORCHESTRATOR: {ROLE_UI, ROLE_SERVER, ROLE_STORE, ROLE_EMBEDDER, ROLE_SANDBOX,
                        ROLE_ADAPTER, ROLE_TRACER, ROLE_EVAL, ROLE_GUARDRAIL},
    ROLE_SANDBOX: {ROLE_ORCHESTRATOR, ROLE_SERVER},
    ROLE_ADAPTER: {ROLE_ORCHESTRATOR, ROLE_SERVER, ROLE_UI},
    ROLE_UI: {ROLE_SERVER, ROLE_ORCHESTRATOR, ROLE_STORE, ROLE_ADAPTER, ROLE_TTS},
    ROLE_TRAINER: {ROLE_MODEL, ROLE_STORE, ROLE_EVAL},
    ROLE_TRACER: {ROLE_ORCHESTRATOR, ROLE_SERVER},
    ROLE_EVAL: {ROLE_ORCHESTRATOR, ROLE_SERVER, ROLE_TRAINER, ROLE_MODEL},
    ROLE_GUARDRAIL: {ROLE_ORCHESTRATOR, ROLE_SERVER, ROLE_UI},
    ROLE_ASR: {ROLE_SERVER, ROLE_ORCHESTRATOR, ROLE_MODEL, ROLE_TTS},
    ROLE_TTS: {ROLE_SERVER, ROLE_UI, ROLE_ORCHESTRATOR, ROLE_MODEL, ROLE_ASR},
    ROLE_VISION: {ROLE_SERVER, ROLE_MODEL, ROLE_UI, ROLE_ORCHESTRATOR},
    ROLE_DOCS: set(),
}

# Artifact classes that are not runnable components.
NON_RUNTIME_ARTIFACTS = {"Curated List / Docs", "Agent Skill Pack", "Template / Starter"}

# Artifact classes linked into the host process rather than called over a socket.
IN_PROCESS_ARTIFACTS = {"Library / SDK", "Framework"}

# (role, weight, pattern) — evaluated over name ×3, description ×1, tags ×2.
ROLE_PATTERNS: List[Tuple[str, int, Pattern[str]]] = [
    # speech-to-text before generic inference
    (ROLE_ASR, 6, re.compile(r"\bwhisper\b|speech[- ]to[- ]text|\basr\b|transcri(be|ption)|voice activity", re.I)),
    (ROLE_TTS, 6, re.compile(r"\btts\b|text[- ]to[- ]speech|voice clon|speech synthesis|\bvocoder\b|cosyvoice|\bbark\b|piper", re.I)),
    (ROLE_VISION, 4, re.compile(r"object detection|image segmentation|\byolo\b|vision model|image classification|\bdetr\b|segment anything", re.I)),
    # retrieval
    (ROLE_EMBEDDER, 5, re.compile(r"embedding(s)?\b|re-?rank|\bbge\b|sentence-transformers|cross-encoder|vectori[sz]e", re.I)),
    (ROLE_STORE, 5, re.compile(r"vector (database|store|db|search engine|index)|similarity search|ann index|\bhnsw\b|pgvector|vector search|embedding database|search infrastructure", re.I)),
    # serving
    (ROLE_SERVER, 4, re.compile(r"inference (engine|server)|model serving|\bserving\b|serving (framework|engine)|openai[- ]compatible (api|server)|quantiz(ed|ation) runtime|local (llm )?runtime|text-generation-inference|perform inference|inference (efficiently|backend|api)", re.I)),
    # formats and ecosystems are *mentions*, not a serving role: unsloth "supports GGUF"
    (ROLE_SERVER, 2, re.compile(r"\bgguf\b|\bllama\.cpp\b|\bggml\b", re.I)),
    # orchestration / agents
    (ROLE_ORCHESTRATOR, 5, re.compile(r"agent(ic)? (framework|orchestrat)|multi[- ]agent|orchestrat|agent workflow|\blanggraph\b|\bcrewai\b|autogen|function calling|tool[- ]use|coding agent|pair program|agent runtime", re.I)),
    (ROLE_SANDBOX, 6, re.compile(r"sandbox|code execution environment|isolated (vm|container)|ephemeral (vm|sandbox)", re.I)),
    (ROLE_ADAPTER, 5, re.compile(r"\bmcp\b|model context protocol|\bprotocol (server|bridge)\b|tool registry", re.I)),
    # training
    (ROLE_TRAINER, 5, re.compile(r"fine[- ]?tun|\blora\b|\bpeft\b|rlhf|\bdpo\b|pre[- ]?train|distributed train|training (framework|library|loop)|gradient checkpoint|reinforcement learning|train(s|ing)? (llms?|models?|transformers?|and)|\btrain(s|ing)? (a |the )?(transformer|language|model)", re.I)),
    # evaluation / ops
    (ROLE_TRACER, 5, re.compile(r"observability|trace (telemetry|collection)|llm tracing|monitor(ing)? (llm|agent)|telemetry", re.I)),
    (ROLE_EVAL, 5, re.compile(r"evaluat(e|ion|or)|\bbenchmark|\bevals?\b|test harness|rubric", re.I)),
    (ROLE_GUARDRAIL, 6, re.compile(r"\bguardrail|red[- ]team|prompt injection|jailbreak|content (safety|moderation)", re.I)),
    (ROLE_DOCS, 5, re.compile(r"\blessons?\b|\bcourse\b|tutorial (series|for)|step[- ]by[- ]step|\bbook\b|curated list", re.I)),
    # end-user surface
    (ROLE_EVAL, 6, re.compile(r"dataset (curation|management|visuali[sz]ation|tooling)|data curation|annotation tool|(refine|curate|build|manage|visuali[sz]e)[^.]{0,24}datasets?|datasets?[^.]{0,24}(curation|quality|versioning)", re.I)),
    (ROLE_UI, 4, re.compile(r"web ?ui|chat ?(ui|interface|frontend|client)|user interface|ai (interface|client|platform)|desktop (app|client)|front[- ]end for|self-hosted (ai|llm)", re.I)),
    # weights
    (ROLE_MODEL, 3, re.compile(r"pretrained (model|weights)|\bcheckpoint|model weights|foundation model|open weights", re.I)),
]

_SUBSYSTEM_ROLE = {
    "Dedicated Vector Stores": ROLE_STORE,
    "Embedded Vector Engines": ROLE_STORE,
    "Rerankers & Retrieval Models": ROLE_EMBEDDER,
    "Semantic Chunkers & Ingestion": ROLE_EMBEDDER,
    "Orchestration Runners": ROLE_ORCHESTRATOR,
    "General Agentic Frameworks": ROLE_ORCHESTRATOR,
    "Sandboxed Code Execution": ROLE_SANDBOX,
    "MCP Servers & Protocol": ROLE_ADAPTER,
    "Tool & Function Call Registries": ROLE_ADAPTER,
    "Evaluation & Benchmarking": ROLE_EVAL,
    "Guardrails & Red-Teaming": ROLE_GUARDRAIL,
    "LLM Trace Telemetry & Ops": ROLE_TRACER,
    "Parameter-Efficient Fine-Tuning (PEFT)": ROLE_TRAINER,
    "RLHF / DPO / PPO Alignment": ROLE_TRAINER,
    "Distributed Pre-Training": ROLE_TRAINER,
    "General Fine-Tuning": ROLE_TRAINER,
    "Synthetic Data Generators": ROLE_TRAINER,
    "Voice Cloning & TTS Engines": ROLE_TTS,
    "Music & Audio Synthesis": ROLE_TTS,
    "High-Throughput GPU Servers": ROLE_SERVER,
    "Model Serving & Runtimes": ROLE_SERVER,
    "Quantized C++ / CPU Runtimes": ROLE_SERVER,
    "Mobile & On-Device Runtimes": ROLE_SERVER,
    "ONNX & Portable Runtimes": ROLE_SERVER,
    "Apple Silicon Runtimes": ROLE_SERVER,
    "Microcontroller & Embedded AI": ROLE_SERVER,
    "Embedded Vision & Accelerators": ROLE_VISION,
    "In-Browser & WebGPU Engines": ROLE_SERVER,
    "Local Copilot Backends": ROLE_SERVER,
    "Video & Diffusion Models": ROLE_MODEL,
    "Audio & Speech Models": ROLE_MODEL,
    "Dense LLMs": ROLE_MODEL,
    "Vision-Language Models (VLMs)": ROLE_VISION,
    "Mixture-of-Experts (MoE)": ROLE_MODEL,
    "Small Language Models (SLMs)": ROLE_MODEL,
    "General Foundation Models": ROLE_MODEL,
    "AI Applications & End-User Products": ROLE_UI,
    "Diffusion UIs & Node Editors": ROLE_UI,
}

_DOMAIN_FALLBACK = {
    "Foundation Models & Weights": ROLE_MODEL,
    "Local Inference Engines & Model Serving": ROLE_SERVER,
    "Vector Databases & Retrieval (RAG)": ROLE_STORE,
    "Agentic Frameworks & Multi-Agent Swarms": ROLE_ORCHESTRATOR,
    "Fine-Tuning, Pre-Training & Alignment": ROLE_TRAINER,
    "AI Developer Tooling, Observability & Evaluation": ROLE_EVAL,
    "Synthetic Media, Audio & Creative AI": ROLE_TTS,
    "Robotics, Embodied AI & World Models": ROLE_VISION,
    "Autonomous Code Generation & IDE Intelligence": ROLE_ORCHESTRATOR,
    "AI Frameworks, Apps & Product Builders": ROLE_UI,
}


def _text_of(repo: Dict[str, Any]) -> Tuple[str, str, str]:
    name = str(repo.get("name") or "")
    desc = str(repo.get("description") or "")
    tags = " ".join(
        [str(t) for t in (repo.get("topics") or [])]
        + [str(k) for k in (repo.get("keywords") or [])]
        + [str(u) for u in (repo.get("usecases") or [])]
    )
    return name, desc, tags


def role_scores(repo: Dict[str, Any]) -> Dict[str, int]:
    """Per-role evidence as field presence, not repetition.

    Repeating a tag ('agents, ai-agents, ai') used to inflate a role; a chat UI
    that merely lists MCP support scored as a protocol server. Each field
    contributes at most once per pattern: name 5, description 3, tags 1. That
    keeps tag spam from outvoting a project's own description.
    """
    name, desc, tags = _text_of(repo)
    scores: Dict[str, int] = {}
    for role, weight, pattern in ROLE_PATTERNS:
        hits = 0
        if pattern.search(name):
            hits += 5
        if pattern.search(desc):
            hits += 3
        if pattern.search(tags):
            hits += 1
        if hits:
            scores[role] = scores.get(role, 0) + weight * hits
    return scores


def classify(repo: Dict[str, Any]) -> str:
    """Map a corpus record to one architectural role."""
    artifact = repo.get("artifact") or ""
    subsystem = repo.get("subsystem") or ""
    domain = repo.get("domain") or ""

    # 1. Docs-like artefacts are never runtime components.
    if artifact in NON_RUNTIME_ARTIFACTS:
        return ROLE_DOCS
    if (repo.get("language") or "") == "Markdown":
        return ROLE_DOCS
    if subsystem in ("Skill Packs & Agent Primitives", "Skill Packs & Reusable Agent Primitives"):
        return ROLE_DOCS

    # 2. Text evidence, strongest first. A single weak echo (one tag) must not
    #    outvote the taxonomy's subsystem label; the project's own name or
    #    description (>=5) may.
    scores = role_scores(repo)
    if scores:
        best = max(scores.items(), key=lambda kv: (kv[1], -ROLES.index(kv[0])))
        if best[1] >= 5:
            return best[0]

    # 3. Explicit subsystem map.
    if subsystem in _SUBSYSTEM_ROLE:
        return _SUBSYSTEM_ROLE[subsystem]

    # 4. Weaker text evidence.
    if scores:
        return max(scores.items(), key=lambda kv: (kv[1], -ROLES.index(kv[0])))[0]

    # 5. Artifact, then domain.
    if artifact == "UI / Application":
        return ROLE_UI
    if artifact == "Model / Weights":
        return ROLE_MODEL
    if artifact == "Runtime / Serving Engine":
        return ROLE_SERVER
    if artifact in IN_PROCESS_ARTIFACTS:
        return ROLE_ORCHESTRATOR
    return _DOMAIN_FALLBACK.get(domain, ROLE_DOCS)


def is_runtime_role(role: str) -> bool:
    return role != ROLE_DOCS


def are_adjacent(role_a: str, role_b: str) -> bool:
    if role_a == role_b:
        return False
    return role_b in ADJACENCY.get(role_a, set())


def runtime_artifact(repo: Dict[str, Any]) -> str:
    """Coarse transport class: 'in-process' | 'service' | 'weights' | 'docs'."""
    artifact = repo.get("artifact") or ""
    if artifact in NON_RUNTIME_ARTIFACTS:
        return "docs"
    if artifact in IN_PROCESS_ARTIFACTS:
        return "in-process"
    if artifact == "Model / Weights":
        return "weights"
    return "service"
