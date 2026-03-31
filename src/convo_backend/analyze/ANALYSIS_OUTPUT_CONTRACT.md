# Analysis Output Contract

This document defines the **formal contract** for all outputs produced by
`convo_backend.analyze`.

It establishes a **hard boundary** between:

- analysis (understanding & interpretation),
- activation (presentation & synthesis),
- and runtime control (agent execution).

This contract must remain stable across refactors, model changes, and agent redesigns.

---

## Purpose

The analysis layer is responsible for **deriving meaning** from interviews.
It produces **structured, model-agnostic artifacts** that downstream systems
(UI, synthesis, assistants, reporting) can safely consume.

Analysis outputs are:

- deterministic given inputs,
- versionable,
- auditable,
- and independent of presentation concerns.

---

## What Analysis Produces

Analysis emits **Analysis Artifacts**.

An artifact is:

- immutable once emitted,
- scoped to a known entity (question, interview, project, or account),
- timestamped,
- and explicitly typed.

Artifacts are **data**, not UI objects.

---

## Artifact Scope Levels

Analysis outputs may be emitted at the following scopes:

---

### 1. Question-Level Artifacts

Derived from a single interview question.

Examples:

- detected themes
- sentiment or polarity
- answer completeness
- confidence / ambiguity scores
- semantic similarity to expected intent

These are the **foundation** of all higher-level insights.

---

### 2. Interview-Level Artifacts

Aggregations across all questions in one interview.

Examples:

- interview summary vectors
- completion metrics
- topic coverage
- internal consistency checks
- qualitative → quantitative transforms

Interview-level artifacts MUST reference their underlying question artifacts.

---

### 3. Project-Level Artifacts

Aggregations across multiple interviews within a project/study.

Examples:

- theme clustering across participants
- distribution of sentiment per question
- drop-off patterns across sessions
- aggregated behavioral metrics

Project-level artifacts:

- MUST preserve linkage to underlying interview/question artifacts
- MUST NOT collapse contradictory signals without preserving variance
- SHOULD enable cohort-level analysis without losing traceability

---

### 4. Account-Level Artifacts

Aggregations across multiple projects/studies within an account.

Examples:

- cross-study theme recurrence
- global behavioral trends
- reusable insight patterns
- research assistant retrieval indexes

This scope is **critical for the account-level Research Assistant**.

Account-level artifacts:

- MUST preserve dataset boundaries (no silent merging)
- MUST retain provenance of all contributing sources
- MUST support cross-project comparison without data leakage
- MUST respect account-level isolation guarantees

---

### 5. Cross-Interview Artifacts (Future)

Aggregations across multiple interviews (potentially cross-project).

Examples:

- theme frequency distributions
- cohort comparisons
- trend detection
- longitudinal shifts

These are explicitly **out of scope for v1**, but the contract must allow them.

---

## Artifact Shape (Required Fields)

All analysis artifacts MUST include:

```json
{
  "artifact_id": "string (stable, unique)",
  "artifact_type": "string (namespaced)",
  "scope": "question | interview | project | account",
  "source_ids": {
    "question_id": "optional",
    "interview_id": "optional",
    "project_id": "optional",
    "account_id": "optional"
  },
  "payload": {},
  "confidence": "float (0.0–1.0)",
  "language": "BCP-47 or ISO-639-1",
  "created_at": "ISO-8601 UTC timestamp",
  "analysis_version": "string"
}
```

### Notes

- `payload` is analysis-specific but MUST be JSON-serializable.
- `confidence` expresses **model certainty**, not truth.
- `analysis_version` tracks schema + model evolution.

---

## Source Grounding & Traceability (New)

All analysis artifacts MUST preserve **traceability to original sources**.

This is especially critical for:

- Research Assistant responses
- multi-dataset retrieval
- cross-study synthesis

### Requirements

Artifacts MUST:

- reference original `response_id`, `study_id`, and dataset identifiers where applicable
- preserve **quote-level grounding** when derived from transcripts
- avoid lossy aggregation that removes traceability

Artifacts SHOULD:

- include lightweight references usable for citation reconstruction
- enable reconstruction of supporting evidence for any derived insight

Artifacts MUST NOT:

- fabricate or infer sources not present in storage
- merge sources in a way that prevents downstream citation mapping

---

## Relationship to Research Assistant

The Research Assistant operates **on top of analysis artifacts and raw storage**.

Key distinction:

| Layer              | Responsibility                                   |
| ------------------ | ------------------------------------------------ |
| analyze            | produces structured meaning artifacts            |
| research assistant | synthesizes answers from artifacts + raw sources |

### Important Rules

- Research Assistant outputs are **NOT analysis artifacts**
- Assistant responses are **activation-layer outputs**
- However, assistant responses MUST remain **grounded in analysis + storage data**

This contract ensures:

- assistant answers can be traced back to artifacts and raw data
- multi-dataset synthesis remains explainable
- citation systems can reconstruct evidence paths

---

## What Analysis Must NOT Do

The analysis layer MUST NOT:

- decide UI representation
- generate prose for end users
- control interview flow
- trigger side effects
- depend on frontend assumptions
- store presentation-specific formatting

Analysis outputs should be usable by:

- dashboards,
- research assistants,
- exports,
- or offline analytics — without modification.

---

## What Activation May Assume

Downstream consumers MAY assume:

- artifacts are stable once emitted
- artifacts are self-describing
- artifacts can be re-aggregated safely
- artifacts can be replayed or re-indexed

Downstream consumers MUST NOT assume:

- how artifacts were generated
- which model produced them
- that artifact meaning changes with UI context

---

## Language & Multilingual Guarantees

All artifacts MUST:

- specify the language of their source
- preserve original-language meaning
- avoid lossy translations inside `payload`

If translation is required, it MUST be emitted as a **separate artifact**.

---

## Versioning Rules

Any breaking change requires:

- a new `analysis_version`
- parallel artifact emission during migration
- explicit deprecation notes

No silent breaking changes are allowed.

---

## Ownership Boundary

| Layer           | Responsibility               |
| --------------- | ---------------------------- |
| `agent_runtime` | timing, flow, event emission |
| `analyze`       | meaning, interpretation      |
| `activate`      | synthesis, storytelling      |
| UI / Assistants | presentation, interaction    |

Crossing boundaries requires an explicit RFC.

---

## Initial v1 Commitments

For v1, analysis guarantees:

- question-level artifacts
- interview-level aggregates
- deterministic schemas
- stable IDs
- explicit confidence values

Project-level and account-level scopes are:

- **supported structurally**
- **used by Research Assistant**
- but **limited in analytical depth for v1**

---

## Future Alignment

This contract is the foundation for:

- the Unified Analytics Engine
- example-guided thematic analysis
- quantitative + qualitative fusion
- account-level research assistants
- cross-project insights

All future analytics systems MUST conform to this contract.

```

---

### Summary of what changed (for verification)

- Added **Project-Level Artifacts section**
- Added **Account-Level Artifacts section**
- Added **Source Grounding & Traceability section**
- Added **Research Assistant relationship clarification**
- Updated scope references consistently across the document
- Preserved all existing constraints and philosophy (no breaking change)
```
