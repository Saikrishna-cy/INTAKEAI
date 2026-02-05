# Agent Runtime · Live Interview Control

This directory contains the **production-critical runtime logic** that governs how Convo conducts **live interviews in real time**.

Everything in this folder executes **inside an active LiveKit interview session** and directly affects:

- interview flow and pacing,
- question progression and completion tracking,
- UI progress indicators,
- downstream analytics correctness,
- and participant experience.

⚠️ **Changes here can break live interviews.**

---

## Responsibilities (What This Layer Owns)

This layer is responsible for **interview control**, not research intelligence.

Specifically, it:

- detects when questions are asked (semantically, not via brittle rules),
- tracks question state (pending → in progress → completed),
- emits structured, real-time progress events for UI and analytics,
- constructs the interview prompt that governs agent behavior,
- and exposes monitoring signals for observability and debugging.

This layer **must remain deterministic and conservative**.

> **Analytics, thematic analysis, RAG, and scoring must live elsewhere.**  
> This layer only emits _signals_ — it does not interpret them.

---

## Folder Structure

```

src/agent_runtime/agent/
├── optimized_question_tracker.py   # Core interview control & question state machine
├── agent_monitor.py                # Semantic monitoring via transcription events
├── prompts.py                      # Interview prompt construction
└── README.md

```

---

## File-by-File Breakdown

### `optimized_question_tracker.py`

**What it is**  
The **core interview control loop** and authoritative source of truth for:

- which question is active,
- which questions are completed,
- and how progress events are emitted.

It implements:

- a deterministic question state machine,
- optimized semantic matching,
- batched progress event emission,
- and timeout-safe completion logic.

**Why it exists**

- UI progress bars
- interview branching
- analytics alignment
- and account-level research views  
  all depend on **accurate, real-time question state**.

**🚫 DO NOT TOUCH CASUALLY**

- Question state transitions
- Event payload formats
- Timing thresholds without validation
- Semantic thresholds without offline testing
- Tracker lifecycle assumptions

Breaking this file will:

- desynchronize UI and analytics,
- corrupt progress metrics,
- and invalidate quantitative analysis.

**Safe development directions**

- Add _new event types_ (additive only)
- Emit richer metadata per question
- Introduce branching signals (read-only)
- Prepare hooks for “one-agent-per-question” architecture
- Instrument metrics for unified analytics (no logic changes)

**Directly supports roadmap goals**

- Interview progress tracking
- Interview branching
- Quantitative analysis
- Unified analytics engine
- Account-level research assistant
- Future micro-agent architecture (mid-term)

---

### `agent_monitor.py`

**What it is**  
A **semantic observer** that listens to transcription events and infers:

- when the agent starts asking a question,
- when a participant meaningfully responds,
- and when a question should be marked complete.

It operates **indirectly**, via transcription events, and never drives the interview itself.

**Why it exists**

- Provides redundancy and observability
- Enables semantic tracking independent of prompt structure
- Serves as a bridge between live interviews and analytics

**🚫 DO NOT TOUCH CASUALLY**

- Event subscriptions
- Semantic matcher integration
- Completion heuristics
- Tracker method calls

This file must **never**:

- block the agent,
- interrupt speech,
- or introduce latency.

**Safe development directions**

- Add passive analytics hooks
- Emit richer semantic signals (themes, confidence)
- Feed unified analytics engine
- Support example-guided thematic alignment (read-only)
- Improve non-verbal / timing signals (future)

**Directly supports roadmap goals**

- Unified analytics engine
- Example-guided thematic analysis
- Improving RAG inputs
- Non-verbal cue analysis (mid-term)
- Research assistant parity with instant analysis

---

### `prompts.py`

**What it is**  
The **single source of truth** for how the AI interviewer is instructed.

It generates:

- interview structure,
- behavioral constraints,
- follow-up rules,
- multilingual handling,
- and question-specific instructions.

**Why it exists**

- Keeps agent behavior predictable
- Enables structured interviews without rigid scripts
- Ensures question tracking logic remains compatible with speech

**🚫 DO NOT TOUCH CASUALLY**

- Structural instructions
- Explicit question numbering language
- Transition phrasing
- Completion cues relied upon by tracking

Poor changes here can silently:

- break semantic detection,
- degrade progress tracking,
- or reduce data quality.

**Safe development directions**

- Add explicit markers for branching
- Add metadata hints for analytics
- Support example-guided analysis cues
- Prepare prompts for self-hosted models
- Improve UX tone without altering structure

**Directly supports roadmap goals**

- Interview branching
- Better UI/UX
- Improved RAG grounding
- Fine-tuned model alignment
- Multi-project / account-level research assistant

---

## Development Rules (Non-Negotiable)

- **Do not break live interviews**
- Prefer additive signals over logic changes
- Never mix analytics logic into control flow
- Optimize for observability before intelligence
- Assume every emitted event will be consumed by multiple systems

---

## Architectural Alignment

This folder is part of the **Control Plane**.

It feeds signals into:

- instant analysis,
- research assistant,
- analytics dashboards,
- and UI progress indicators.

As the platform evolves:

- analytics will unify,
- models will change,
- clouds will consolidate (GCP),
- but **this control layer must remain stable**.

---

## Status

✅ Production-active  
⚠️ High-risk for changes  
🧠 Feeds the future unified analytics engine

Changes here require:

- architectural awareness,
- testing against real interviews,
- and alignment with long-term research goals.
