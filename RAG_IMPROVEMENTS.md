# RAG Improvements — Integration Guide

## What Was Changed

| File | Status | Description |
|------|--------|-------------|
| `src/.../engines/memory_engine.py` | **NEW** | Per-question memory, completeness scoring, context injection |
| `src/.../semantic_matching/embedding_semantic_matcher.py` | **ENHANCED** | BM25 hybrid retrieval + adaptive gap thresholds |
| `src/.../agent/prompts.py` | **ENHANCED** | Targeted follow-up strategies per question type |
| `src/.../engines/base.py` | **MODIFIED** | Added 3 memory fields to `InterviewContext` |
| `src/.../engines/__init__.py` | **MODIFIED** | Exports `InterviewMemoryEngine` |

---

## What Each Change Fixes

### 1. InterviewMemoryEngine (`memory_engine.py`)
**Problem:** Convo had no memory of what the participant said earlier. Every follow-up was generic because the LLM only had the static interview script and the live conversation window.

**What it does:**
- Accumulates participant answers per question
- Scores answer depth (0 = silent, 1 = thorough) using word count + reasoning signals
- Extracts key topics (TF-based, no extra deps)
- Summarizes each answer via `gpt-4o-mini` (or extractive fallback) when a question transitions
- Builds a `## Live Interview Memory` block that can be injected into the LLM session instructions mid-interview so Convo never repeats itself and probes at the right depth

### 2. BM25 Hybrid Matcher (`embedding_semantic_matcher.py`)
**Problem:** Pure cosine similarity misses exact keyword matches (e.g. "price" in participant speech doesn't match "What's your budget?" because embeddings encode semantics, not lexical overlap).

**What it does:**
- Adds a BM25 sparse index alongside the existing dense vector index
- Final score = `alpha * vector + (1-alpha) * BM25` (default `alpha=0.75`)
- Pre-computes an inter-question confusion matrix — question pairs with high mutual similarity get a raised gap requirement, preventing false positives
- `detect_answered_questions()` now uses hybrid scores for more accurate Smart Skip

**Tune via env vars:**
```
QUESTION_MATCHER_HYBRID_ALPHA=0.75   # 0.0 = pure BM25, 1.0 = pure vector
QUESTION_MATCHER_THRESHOLD=0.65
QUESTION_MATCHER_GAP_DELTA=0.07
```

### 3. Enhanced Prompts (`prompts.py`)
**Problem:** The interview prompt had one-line follow-up notes per question type. The LLM had no guidance on HOW to probe, what to avoid, or what a "good" follow-up looks like.

**What it does:**
- Per question type (SHORT_ANSWER, IN_DEPTH_ANSWER, MULTIPLE_CHOICE, STACK_RANKING): specific follow-up strategies with example phrases
- Anti-repetition rules (never repeat a follow-up, never rephrase the primary question)
- Mirror-language rule (use the participant's own words)
- Depth check threshold (< 15 words → probe with example or "why")
- Added `get_dynamic_context_suffix()` and `build_question_probe_hint()` helpers

---

## How to Wire It Into agent.py

Add the following **6 changes** to `agent.py`:

### Change 1 — Import
```python
# At top of file, with other engine imports:
from convo_backend.analyze.engines.memory_engine import InterviewMemoryEngine
from convo_backend.agent_runtime.agent.prompts import get_dynamic_context_suffix
```

### Change 2 — Register the engine
```python
# Where SentimentEngine and BranchingEngine are registered:
orchestrator.register_engine(SentimentEngine())
orchestrator.register_engine(BranchingEngine())
orchestrator.register_engine(InterviewMemoryEngine())   # ← ADD THIS
```

### Change 3 — Store the base prompt for later updates
```python
# After: prompt = create_interview_guide(...)
base_prompt = prompt   # ← ADD THIS LINE (used for context injection later)
```

### Change 4 — Store a reference to the memory engine
```python
# After orchestrator is fully set up:
memory_engine = orchestrator._engines.get("memory")   # ← ADD THIS
```

### Change 5 — Inject memory context on question transition
In `on_agent_speech_committed`, find where the previous question is marked
as completed (when `prev_question != detected_question`). Add:

```python
# After marking previous question completed:
if prev_question and memory_engine:
    async def _finalize_memory(prev_q=prev_question):
        q_text = ""
        if prev_q <= len(questions):
            q_text = questions[prev_q - 1].get("question", "")
        ctx_obj = orchestrator.get_context()
        if ctx_obj:
            await memory_engine.finalize_question_summary(prev_q, q_text, ctx_obj)
            ctx_str = memory_engine.build_context_injection_string(ctx_obj)
            if ctx_str:
                updated_instructions = base_prompt + get_dynamic_context_suffix(ctx_str)
                try:
                    current_session = realtime_model.sessions[0]
                    if hasattr(current_session, "session") and hasattr(current_session.session, "update"):
                        await current_session.session.update(instructions=updated_instructions)
                    elif hasattr(current_session, "_session"):
                        await current_session._session.update(instructions=updated_instructions)
                except Exception as e:
                    logger.debug(f"[Memory] Session instructions update skipped: {e}")

    asyncio.create_task(_finalize_memory())
```

### Change 6 — Include memory in post-interview report (optional)
```python
# Where sentiment_report is logged/stored at interview end:
if memory_engine:
    ctx_obj = orchestrator.get_context()
    if ctx_obj:
        memory_report = memory_engine.get_full_report(ctx_obj)
        logger.info(f"[Memory] Report: {memory_report}")
```

---

## New Environment Variables

```bash
# Hybrid BM25 weight (0.0 = pure BM25, 1.0 = pure vector, default 0.75)
QUESTION_MATCHER_HYBRID_ALPHA=0.75

# Memory engine: disable LLM summarization to save API cost (uses extractive fallback)
MEMORY_ENGINE_USE_LLM=true
```

---

## Long-Term Roadmap (Startup Perspective)

| Priority | Feature | Effort | Impact |
|----------|---------|--------|--------|
| 🔥 High | **Study Knowledge Base** — upload background research docs per study; Convo retrieves relevant context during the interview to ask informed questions | Medium | High |
| 🔥 High | **Cross-interview learning** — embed past answers per study and surface themes for the researcher post-interview | Medium | High |
| ⚡ Medium | **Fine-tune MiniLM** on your own question→answer pairs for better matching accuracy specific to your domain | High | High |
| ⚡ Medium | **Answer completeness model** — replace heuristic scoring with a lightweight classifier trained on labeled answers | Medium | Medium |
| 💡 Low | **Real-time topic clustering** — group participant answers by theme across multiple interviews | High | Medium |
| 💡 Low | **Multilingual BM25** — swap plain tokenizer for language-aware tokenizer (spacy/Stanza) for non-English studies | Low | Medium |
