"""
Modular Analysis Engines for Convo Interview Agent.

Architecture: Each engine implements the BaseEngine interface and can be
registered with the InterviewOrchestrator independently. Engines run
asynchronously and communicate through a shared InterviewContext.

Engines:
    - SentimentEngine:      Real-time sentiment analysis per utterance
    - BranchingEngine:      Conditional question flow based on context signals
    - InterviewMemoryEngine: Per-question answer tracking, completeness scoring,
                             and LLM context injection
"""

from convo_backend.analyze.engines.base import BaseEngine, InterviewContext, EngineResult
from convo_backend.analyze.engines.sentiment_engine import SentimentEngine
from convo_backend.analyze.engines.branching_engine import BranchingEngine
from convo_backend.analyze.engines.memory_engine import InterviewMemoryEngine
from convo_backend.analyze.engines.orchestrator import InterviewOrchestrator

__all__ = [
    "BaseEngine",
    "InterviewContext",
    "EngineResult",
    "SentimentEngine",
    "BranchingEngine",
    "InterviewMemoryEngine",
    "InterviewOrchestrator",
]
