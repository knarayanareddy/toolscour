/**
 * Sector colours — data, never decoration (docs/DESIGN.md). The ten sectors are
 * locked, so this table is the single place their hues are defined.
 */
export const DOMAIN_COLORS = {
  'Foundation Models & Weights': '#3b5bdb',
  'Local Inference Engines & Model Serving': '#0ca678',
  'Agentic Frameworks & Multi-Agent Swarms': '#e03131',
  'Vector Databases & Retrieval (RAG)': '#1098ad',
  'Fine-Tuning, Pre-Training & Alignment': '#c2255c',
  'AI Developer Tooling, Observability & Evaluation': '#66a80f',
  'Autonomous Code Generation & IDE Intelligence': '#2b8a3e',
  'Synthetic Media, Audio & Creative AI': '#e64980',
  'Robotics, Embodied AI & World Models': '#e8590c',
  'AI Frameworks, Apps & Product Builders': '#7f5539',
};

export const domainHue = (domain) => DOMAIN_COLORS[domain] || '#94a3b8';
