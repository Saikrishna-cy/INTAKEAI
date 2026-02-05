# activate/ — Insight Artifacts & Synthesis

## Status

⚠️ This layer is **not implemented yet**.

`activate/` is intentionally introduced early to define
**where insight synthesis will live**, before ad-hoc logic leaks into other layers.

---

## Purpose

The `activate/` phase is responsible for turning **analysis outputs**
into **research artifacts that humans and systems can act on**.

This layer does NOT perform analysis.

Instead, it answers:

> “How do we package what we already know into insights, reports, and products?”

---

## Why This Folder Exists Now

Convo is approaching features that require a dedicated activation layer:

- unified analytics outputs
- research assistant operating across projects
- quantitative summaries
- RAG-ready insight chunks
- stakeholder-facing visualizations

Without `activate/`, these responsibilities would:

- pollute `analyze/`
- or leak into UI-only logic
- or be duplicated across assistants

This folder prevents that.

---

## What Will Eventually Live Here

Expected future contents:

```text
activate/
└── synthesis/
    ├── thematic_reports.py
    ├── quantitative_rollups.py
    ├── project_summaries.py
    ├── account_level_insights.py
    └── rag_artifact_builder.py
```

All of these will:

- consume structured outputs from `analyze/`
- emit structured, deterministic insight artifacts

---

## What Does NOT Belong Here 🚫

❌ Embedding computation
❌ Semantic matching
❌ LLM inference for primary analysis
❌ Interview progress tracking
❌ Live agent logic

If it _decides meaning_, it belongs in `analyze/`.

---

## Roadmap Alignment

### Short-Term

- Unified analytics output consumption
- Example-guided synthesis (format shaping, not re-analysis)
- Quantitative summaries (counts, durations, completion)
- RAG-ready insight preparation
- Account-level aggregation

### Mid-Term

- Multi-agent insight aggregation
- Model-agnostic synthesis
- Non-verbal cue summaries (from upstream analysis)
- Mobile ethnography outputs
- Enterprise reporting & exports

---

## Design Principles

1. Analysis is immutable here
2. Outputs must be schema-first
3. Determinism over creativity
4. UI consumes this layer — it does not define it

---

## Mental Model

If:

- `collect/` captures reality
- `analyze/` understands reality

Then:

- `activate/` makes reality usable
