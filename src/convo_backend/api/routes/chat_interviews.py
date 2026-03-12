"""
HTTP route layer for Chat Interview Mode.

Best location
-------------
    src/convo_backend/api/routes/chat_interviews.py

Why this file exists
--------------------
The frontend needs HTTP endpoints it can call for:
- starting a chat interview
- sending participant messages
- reloading session state/history
- explicitly closing a session

This file should stay thin:
- validate/parse HTTP requests
- delegate to ChatInterviewService
- shape JSON responses for the frontend

It should NOT contain:
- interview orchestration logic
- matcher logic
- prompt-building logic
- branching logic
- memory logic
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from convo_backend.agent_runtime.chat.service import ChatInterviewService

logger = logging.getLogger("convo-chat-routes")

router = APIRouter(prefix="/chat-interviews", tags=["chat-interviews"])

# In-memory singleton service for MVP/demo scope.
# Later this can be injected through app state / dependency wiring if needed.
chat_service = ChatInterviewService()


# ------------------------------------------------------------------
# Request schemas
# ------------------------------------------------------------------

class StartChatInterviewRequest(BaseModel):
    """
    Request body for starting a chat interview.

    Example
    -------
    {
      "participant_id": "abc123",
      "language": "en"
    }
    """
    participant_id: str = Field(..., min_length=1)
    language: Optional[str] = None


class SendChatMessageRequest(BaseModel):
    """
    Request body for sending a participant message.

    Example
    -------
    {
      "text": "I used it last week when booking a flight..."
    }
    """
    text: str = Field(..., min_length=1)


# ------------------------------------------------------------------
# Response helpers
# ------------------------------------------------------------------

def _serialize_turn_response(turn_response) -> Dict[str, Any]:
    """
    Convert ChatTurnResponse into the exact JSON shape the frontend expects.

    We include session_id at the top level for convenience even though it is
    also present inside state.session_id.
    """
    payload = turn_response.to_dict()
    payload["session_id"] = turn_response.state.session_id
    return payload


def _serialize_session_payload(session_id: str, messages, state) -> Dict[str, Any]:
    """
    Build the GET /chat-interviews/{session_id} response shape.
    """
    return {
        "session_id": session_id,
        "messages": [message.to_dict() for message in messages],
        "state": state.to_dict(),
    }


# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------

@router.post("/start")
async def start_chat_interview(request: StartChatInterviewRequest) -> Dict[str, Any]:
    """
    Start a new chat interview session.

    Request
    -------
    {
      "participant_id": "...",
      "language": "en"
    }

    Response
    --------
    {
      "session_id": "chat_xxx",
      "assistant_message": {...},
      "state": {...},
      "interview_completed": false,
      "typing_hint_ms": 900
    }
    """
    try:
        result = await chat_service.start_session(
            participant_id=request.participant_id,
            language=request.language,
        )
        return _serialize_turn_response(result)

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception("[ChatRoutes] Failed to start chat interview")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to start chat interview session",
        ) from exc


@router.post("/{session_id}/messages")
async def send_chat_message(
    session_id: str,
    request: SendChatMessageRequest,
) -> Dict[str, Any]:
    """
    Send one participant message to an active chat interview session.

    Request
    -------
    {
      "text": "I used it last week when booking a flight..."
    }

    Response
    --------
    {
      "session_id": "chat_xxx",
      "assistant_message": {...},
      "state": {...},
      "interview_completed": false,
      "typing_hint_ms": 900
    }
    """
    try:
        result = await chat_service.submit_message(
            session_id=session_id,
            text=request.text,
        )
        return _serialize_turn_response(result)

    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Chat interview session not found: {session_id}",
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception(f"[ChatRoutes] Failed to process chat message for session_id={session_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process chat message",
        ) from exc


@router.get("/{session_id}")
async def get_chat_interview(session_id: str) -> Dict[str, Any]:
    """
    Get current chat interview state and full message history.

    Response
    --------
    {
      "session_id": "chat_xxx",
      "messages": [...],
      "state": {...}
    }
    """
    try:
        state = await chat_service.get_session_state(session_id)
        messages = await chat_service.get_session_messages(session_id)
        return _serialize_session_payload(session_id, messages, state)

    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Chat interview session not found: {session_id}",
        ) from exc

    except Exception as exc:
        logger.exception(f"[ChatRoutes] Failed to fetch chat interview session_id={session_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch chat interview session",
        ) from exc


@router.post("/{session_id}/close")
async def close_chat_interview(session_id: str) -> Dict[str, Any]:
    """
    Explicitly close a chat interview session.

    This is optional for the frontend, but useful for:
    - manual cleanup
    - participant leaving early
    - demo reset flows
    """
    try:
        await chat_service.close_session(session_id)
        return {
            "session_id": session_id,
            "closed": True,
        }

    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Chat interview session not found: {session_id}",
        ) from exc

    except Exception as exc:
        logger.exception(f"[ChatRoutes] Failed to close session_id={session_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to close chat interview session",
        ) from exc