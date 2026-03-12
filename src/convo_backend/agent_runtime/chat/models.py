"""
Transport-level chat models for Chat Interview Mode.

These models are intentionally separate from InterviewContext.

Why this separation exists
--------------------------
- InterviewContext is the internal engine/orchestration state used by:
  - SentimentEngine
  - BranchingEngine
  - InterviewMemoryEngine
  - InterviewOrchestrator

- The chat API/frontend needs a cleaner, transport-facing response shape
  that is stable and easy to serialize.

This module defines that transport layer.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ChatMessage:
    """
    Single chat message shown in the participant chat UI.

    Fields
    ------
    role : str
        Message role, typically:
        - "assistant"
        - "participant"
        - "system" (optional/internal use)

    content : str
        Text shown in the chat bubble.

    timestamp : float
        Unix timestamp in seconds. Defaults to current time.

    meta : dict
        Optional structured metadata for frontend rendering or backend logic.
        Examples:
        - {"type": "main_question"}
        - {"type": "follow_up"}
        - {"type": "closing"}
    """
    role: str
    content: str
    timestamp: float = field(default_factory=time.time)
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the dataclass to a plain JSON-serializable dictionary.
        """
        return asdict(self)


@dataclass
class ChatSessionState:
    """
    Frontend-facing snapshot of the chat interview session state.

    This is deliberately simpler than InterviewContext. It gives the frontend
    only the progress/state it needs to render the chat UI cleanly.

    Fields
    ------
    session_id : str
        Unique runtime session ID for this chat interview session.

    participant_id : str
        Participant response ID used to identify the interview participant.

    status : str
        Session lifecycle state, typically:
        - "active"
        - "completed"
        - "failed"

    current_question_index : Optional[int]
        The current active primary question index, if any.

    total_questions : int
        Number of primary questions loaded at session start.

    questions_asked : list[int]
        Sorted list of question indices that have been asked.

    questions_completed : list[int]
        Sorted list of question indices that have been completed.

    questions_skipped : list[int]
        Sorted list of question indices skipped either by:
        - smart skip (already answered by participant)
        - branching rules

    dynamic_question_count : int
        Number of dynamic questions inserted by branching during the interview.
        This is useful for debugging and optional frontend display.
    """
    session_id: str
    participant_id: str
    status: str
    current_question_index: Optional[int]
    total_questions: int
    questions_asked: List[int] = field(default_factory=list)
    questions_completed: List[int] = field(default_factory=list)
    questions_skipped: List[int] = field(default_factory=list)
    dynamic_question_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the dataclass to a plain JSON-serializable dictionary.
        """
        return asdict(self)


@dataclass
class ChatTurnResponse:
    """
    Standard response payload returned by the chat message endpoint.

    This shape is intended to be sent directly to the frontend after:
    - session start
    - participant message submission

    Fields
    ------
    assistant_message : ChatMessage
        The assistant's next message to render in the chat.

    state : ChatSessionState
        Updated session/progress snapshot after the assistant response.

    interview_completed : bool
        Whether the interview has completed after this turn.

    typing_hint_ms : Optional[int]
        Optional frontend hint for how long to display a typing indicator
        before rendering the assistant message. This is a UX hint only,
        not a backend timing guarantee.
    """
    assistant_message: ChatMessage
    state: ChatSessionState
    interview_completed: bool = False
    typing_hint_ms: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the nested dataclasses into a plain JSON-serializable dictionary.

        Returned shape example:
        {
          "assistant_message": {
            "role": "assistant",
            "content": "Thanks. Let's move on...",
            "timestamp": 1710000000.0,
            "meta": {"type": "main_question"}
          },
          "state": {
            "session_id": "...",
            "participant_id": "...",
            "status": "active",
            "current_question_index": 2,
            "total_questions": 8,
            "questions_asked": [1, 2],
            "questions_completed": [1],
            "questions_skipped": [4],
            "dynamic_question_count": 0
          },
          "interview_completed": false,
          "typing_hint_ms": 900
        }
        """
        return {
            "assistant_message": self.assistant_message.to_dict(),
            "state": self.state.to_dict(),
            "interview_completed": self.interview_completed,
            "typing_hint_ms": self.typing_hint_ms,
        }