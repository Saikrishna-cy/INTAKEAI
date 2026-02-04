# Convo Backend

Convo is an AI-powered research platform for conducting, analyzing, and synthesizing qualitative interviews at scale.

This repository contains the **backend systems** that power:

- live AI-moderated interviews (voice + text),
- structured interview progress tracking,
- multilingual question handling,
- semantic matching and embeddings,
- real-time monitoring and telemetry,
- and the foundation for unified qualitative + quantitative analytics.

The backend is designed to support **research-grade rigor**, **enterprise scalability**, and **rapid experimentation** without destabilizing live interviews.

---

## High-Level Architecture

The backend is organized around **research phases**, not technical layers.

```

Interview Lifecycle

Collect  →  Analyze  →  Activate
↑           ↑          ↑
Live Agent   Analytics   Insights

```

Each phase is isolated to allow:

- safe iteration,
- independent scaling,
- and clear ownership as the team grows.

---

## Repository Structure

All backend code lives under `src/`.

```

src/
├── collect/        # Input capture: audio, transcription, translation
├── analyze/        # Semantic matching, embeddings, analytics engines
├── activate/       # Insight synthesis and downstream artifacts
├── platform/       # Agent runtime, orchestration, monitoring
├── storage/        # Supabase access, caching, persistence
├── monitoring/     # Telemetry, performance, health signals
├── security/       # Security & compliance utilities
├── config/         # Configuration and environment handling
├── logging/        # Logging setup and conventions
├── errors/         # Typed errors and failure semantics
└── convo_backend/  # Python package root

```

> ⚠️ The **agent runtime is production-critical**.  
> Most innovation should happen in `analyze/` and `activate/`, not inside the live agent loop.

---

## Core Concepts

### 1. Live Interview Agent

The AI interviewer runs as a **LiveKit agent** that:

- joins a room,
- moderates the interview in real time,
- tracks interview progress deterministically,
- and emits structured events for analytics and UI.

This logic is intentionally **defensive and conservative** to protect interview integrity.

---

### 2. Interview Control vs Analytics

A strict separation is enforced:

| Layer               | Responsibility                                        |
| ------------------- | ----------------------------------------------------- |
| **Control Layer**   | Question detection, progress tracking, flow stability |
| **Analytics Layer** | Thematic analysis, scoring, RAG, synthesis            |

Analytics must **never** break interview flow.

---

### 3. Multilingual by Design

Questions are:

- translated before matching,
- embedded as semantic anchors,
- matched language-aware.

This ensures cross-language research consistency.

---

## Development Philosophy

- **Do not break live interviews**
- Prefer **additive hooks** over invasive changes
- Optimize for **observability before intelligence**
- Treat analytics as a **separate engine**, not agent logic

---

## Running Locally (Windows)

### Requirements

- Python ≥ 3.10
- LiveKit account
- OpenAI API key (or compatible provider)

### Setup

Create and activate a virtual environment:

```bash
python -m venv venv
source venv/Scripts/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
pip install -e .
```

> Installing in editable mode ensures all internal imports (`src/`) resolve correctly and avoids `PYTHONPATH` issues during development.

### Environment Variables

Create a local environment file:

```bash
copy .env.example .env.local
```

Fill in at minimum:

- `LIVEKIT_URL`
- `LIVEKIT_API_KEY`
- `LIVEKIT_API_SECRET`
- `OPENAI_API_KEY`

---

### Run the Agent

```bash
python agent.py dev
```

This starts a LiveKit agent worker that waits for interview jobs.

---

## Roadmap Alignment

### Short Term (Current Focus)

- Unified analytics engine for instant analysis + research assistant
- Example-guided thematic analysis
- Quantitative metrics (completion, duration, drop-off)
- Improved RAG pipelines
- Interview progress tracking & branching
- Account-level research assistant
- UI/UX improvements driven by structured backend signals

### Mid Term

- One agent per question (micro-agents)
- Improved instant analysis latency
- Self-hosted / fine-tuned small models
- Cloud consolidation (GCP)
- Non-verbal cue analysis
- Mobile ethnography support
- Recruitment panel integrations

---

## Important Notes for Contributors

- **`platform/agent/` is high-risk** — changes require deep understanding
- **`analyze/` is the primary innovation surface**
- Prefer writing new modules over extending legacy fallbacks
- Every new feature should emit structured, analyzable events

---

## Status

This backend is **production-active** and under active architectural evolution.
Expect refactoring in service of clarity, not churn.

For architecture changes or major feature work, align with the core maintainers before implementation.

---
