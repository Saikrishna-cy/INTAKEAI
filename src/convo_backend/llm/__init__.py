"""
Shared LLM package for provider-agnostic text, summarization, translation,
and future model-driven capabilities.

Why this package exists
-----------------------
The backend previously allowed feature folders to call OpenAI directly.
That makes provider migration expensive because model wiring becomes
scattered across multiple runtime features.

This package centralizes:
- model/provider configuration
- provider capability metadata
- provider resolution
- provider implementations

Initial scope
-------------
This first step supports chat text generation only.

Future consumers
----------------
- agent_runtime.chat
- analyze.engines.memory_engine
- analyze.engines.sentiment_engine
- collect.translation.question_translator
- any future backend API route that needs LLM access
"""