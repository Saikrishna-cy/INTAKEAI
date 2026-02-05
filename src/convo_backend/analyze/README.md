# Analyze

The `analyze/` module contains **all analytics, interpretation, and semantic understanding logic** used by Convo.

This is where raw interview data (text, audio-derived transcripts, metadata) is transformed into:

- detected question boundaries,
- semantic signals,
- themes,
- scores,
- embeddings,
- and research-grade analytical artifacts.

This folder is the **primary innovation surface** of the backend.

---

## Responsibilities

`analyze/` is responsible for:

- Semantic question matching
- Embedding generation and reuse
- Thematic and qualitative analysis
- Quantitative metrics derived from interviews
- RAG (Retrieval-Augmented Generation) pipelines
- Analytics used by:
  - instant analysis
  - the research assistant
  - downstream synthesis

⚠️ **This module must never control interview flow.**  
It _observes_ interviews; it does not _run_ them.

---

## Submodules

```

analyze/
├── analysis_engine/        # Core analytics orchestration (future unified engine)
├── embeddings/             # Embedding generation + providers
│   └── providers/
├── semantic_matching/      # Question detection & matching logic
└── README.md

```

---

## Submodule Details

### `analysis_engine/`

**What it is**  
The nucleus of Convo’s analytics logic.

Today, this contains early versions of:

- thematic extraction
- analysis pipelines
- structured interpretation logic

**What role it plays**  
This will become the **single unified analytics engine** used by:

- instant analysis
- research assistant
- batch analysis
- account-level insights

**⚠️ DO NOT TOUCH CASUALLY**

- Core interfaces and data contracts
- Anything currently used in production analysis paths

**Safe development directions**

- Unifying instant analysis + research assistant logic
- Allowing example-guided thematic analysis
- Adding quantitative analysis outputs
- Defining a stable `AnalysisInput → AnalysisResult` contract
- Preparing for per-question analytics (mid-term goal)

---

### `semantic_matching/`

**What it is**  
All logic responsible for detecting _which question_ the agent is asking or responding to, based on semantics rather than exact text.

Includes:

- embedding-based matchers
- enhanced and universal matchers
- singleton wrappers for performance and caching

**What role it plays**  
This is a **control-adjacent analytics module**:

- feeds interview progress tracking
- enables question-level analysis
- anchors all downstream analytics to a deterministic question index

**⚠️ HIGH RISK ZONE**
Changes here can silently break:

- progress tracking
- interview completion detection
- analytics alignment

**Safe development directions**

- Improving multilingual robustness
- Improving confidence scoring
- Instrumentation and observability
- Performance optimizations
- Supporting “agent-per-question” architecture (mid-term)

---

### `embeddings/`

**What it is**  
Embedding generation logic and provider abstractions.

Includes:

- OpenAI or local embedding providers
- shared embedding utilities
- model-specific configuration

**What role it plays**  
Embeddings are the **shared substrate** for:

- semantic matching
- RAG
- thematic clustering
- similarity-based analytics

**⚠️ DO NOT TOUCH**

- Provider initialization logic
- Model selection defaults (without coordination)

**Safe development directions**

- Supporting self-hosted / small models
- Swapping providers behind stable interfaces
- Better caching and reuse
- Cost / latency instrumentation

---

## Design Principles

- Analytics must be **deterministic and reproducible**
- Prefer **post-hoc analysis** over real-time coupling
- All outputs should be **structured and inspectable**
- Every analysis step should emit metrics or traces

---

## Roadmap Alignment

### Short Term

- Single analytics engine used everywhere
- Example-guided thematic analysis
- Quantitative metrics (completion, duration, drop-off)
- Improved RAG relevance
- Better hooks for visualization

### Mid Term

- One analytics agent per question
- Improved instant analysis latency
- Fine-tuned and self-hosted models
- Non-verbal cue integration
- Mobile ethnography analytics

---

## Notes for Contributors

- If you want to **experiment**, do it here
- If you want to **optimize**, do it here
- If you want to **ship fast**, do _not_ bypass contracts
- Always assume analytics will be reused across products

This folder defines **how Convo understands research**.
