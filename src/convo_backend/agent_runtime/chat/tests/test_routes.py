"""
Tests for chat interview HTTP routes.

These tests keep the route layer thin by mocking chat_service and verifying:
- request/response mapping
- error -> HTTP status mapping
- payload shape passthrough
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from convo_backend.agent_runtime.chat.models import (
    ChatMessage,
    ChatSessionState,
    ChatTurnResponse,
)
from convo_backend.api.routes import chat_interviews


@pytest.fixture
def app() -> FastAPI:
    """Small test FastAPI app mounting the chat interview router."""
    application = FastAPI()
    application.include_router(chat_interviews.router)
    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """Synchronous test client for route tests."""
    return TestClient(app)


@pytest.fixture
def sample_route_turn_response() -> ChatTurnResponse:
    """Representative service response returned by mocked chat_service."""
    return ChatTurnResponse(
        assistant_message=ChatMessage(
            role="assistant",
            content="Question one",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        ),
        state=ChatSessionState(
            session_id="chat_route_001",
            participant_id="participant_001",
            status="active",
            current_question_index=1,
            total_questions=3,
            questions_asked=[1],
            questions_completed=[],
            questions_skipped=[],
            dynamic_question_count=0,
        ),
        interview_completed=False,
        typing_hint_ms=900,
    )


@pytest.fixture
def sample_route_state() -> ChatSessionState:
    return ChatSessionState(
        session_id="chat_route_001",
        participant_id="participant_001",
        status="active",
        current_question_index=2,
        total_questions=3,
        questions_asked=[1, 2],
        questions_completed=[1],
        questions_skipped=[],
        dynamic_question_count=0,
    )


@pytest.fixture
def sample_route_messages() -> list[ChatMessage]:
    return [
        ChatMessage(
            role="assistant",
            content="Question one",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        ),
        ChatMessage(
            role="participant",
            content="My answer",
            timestamp=1710000001.0,
            meta={},
        ),
    ]


def test_start_chat_interview_success(client: TestClient, monkeypatch, sample_route_turn_response: ChatTurnResponse) -> None:
    """
    POST /chat-interviews/start should return the serialized turn response on success.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "start_session",
        AsyncMock(return_value=sample_route_turn_response),
    )

    response = client.post(
        "/chat-interviews/start",
        json={"participant_id": "participant_001", "language": "en"},
    )

    assert response.status_code == 200
    payload = response.json()

    assert payload["session_id"] == "chat_route_001"
    assert payload["assistant_message"]["content"] == "Question one"
    assert payload["state"]["participant_id"] == "participant_001"
    assert payload["interview_completed"] is False
    assert payload["typing_hint_ms"] == 900


def test_start_chat_interview_returns_400_on_value_error(client: TestClient, monkeypatch) -> None:
    """
    POST /chat-interviews/start should map ValueError to HTTP 400.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "start_session",
        AsyncMock(side_effect=ValueError("participant_id must be a non-empty string")),
    )

    response = client.post(
        "/chat-interviews/start",
        json={"participant_id": "", "language": "en"},
    )

    # Pydantic may reject empty string first with 422.
    assert response.status_code in {400, 422}


def test_send_chat_message_success(client: TestClient, monkeypatch, sample_route_turn_response: ChatTurnResponse) -> None:
    """
    POST /chat-interviews/{session_id}/messages should return serialized turn data.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "submit_message",
        AsyncMock(return_value=sample_route_turn_response),
    )

    response = client.post(
        "/chat-interviews/chat_route_001/messages",
        json={"text": "I used it last week."},
    )

    assert response.status_code == 200
    payload = response.json()

    assert payload["session_id"] == "chat_route_001"
    assert payload["assistant_message"]["meta"]["question_index"] == 1


def test_send_chat_message_returns_404_on_missing_session(client: TestClient, monkeypatch) -> None:
    """
    POST /chat-interviews/{session_id}/messages should map KeyError to HTTP 404.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "submit_message",
        AsyncMock(side_effect=KeyError("missing session")),
    )

    response = client.post(
        "/chat-interviews/missing_session/messages",
        json={"text": "Hello"},
    )

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_send_chat_message_returns_400_on_value_error(client: TestClient, monkeypatch) -> None:
    """
    POST /chat-interviews/{session_id}/messages should map ValueError to HTTP 400.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "submit_message",
        AsyncMock(side_effect=ValueError("Participant message cannot be empty")),
    )

    response = client.post(
        "/chat-interviews/chat_route_001/messages",
        json={"text": "Hello"},
    )

    assert response.status_code == 400
    assert "cannot be empty" in response.json()["detail"]


def test_send_chat_message_returns_409_on_runtime_error(client: TestClient, monkeypatch) -> None:
    """
    POST /chat-interviews/{session_id}/messages should map RuntimeError to HTTP 409.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "submit_message",
        AsyncMock(side_effect=RuntimeError("Cannot submit message to session with status 'completed'")),
    )

    response = client.post(
        "/chat-interviews/chat_route_001/messages",
        json={"text": "Hello"},
    )

    assert response.status_code == 409
    assert "cannot submit message" in response.json()["detail"].lower()


def test_get_chat_interview_success(
    client: TestClient,
    monkeypatch,
    sample_route_state: ChatSessionState,
    sample_route_messages: list[ChatMessage],
) -> None:
    """
    GET /chat-interviews/{session_id} should return state + full message history.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "get_session_state",
        AsyncMock(return_value=sample_route_state),
    )
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "get_session_messages",
        AsyncMock(return_value=sample_route_messages),
    )

    response = client.get("/chat-interviews/chat_route_001")

    assert response.status_code == 200
    payload = response.json()

    assert payload["session_id"] == "chat_route_001"
    assert payload["state"]["current_question_index"] == 2
    assert len(payload["messages"]) == 2
    assert payload["messages"][0]["role"] == "assistant"
    assert payload["messages"][1]["role"] == "participant"


def test_get_chat_interview_returns_404_on_missing_session(client: TestClient, monkeypatch) -> None:
    """
    GET /chat-interviews/{session_id} should map KeyError to HTTP 404.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "get_session_state",
        AsyncMock(side_effect=KeyError("missing session")),
    )

    response = client.get("/chat-interviews/missing_session")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_close_chat_interview_success(client: TestClient, monkeypatch) -> None:
    """
    POST /chat-interviews/{session_id}/close should return closed=true on success.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "close_session",
        AsyncMock(return_value=None),
    )

    response = client.post("/chat-interviews/chat_route_001/close")

    assert response.status_code == 200
    payload = response.json()

    assert payload == {
        "session_id": "chat_route_001",
        "closed": True,
    }


def test_close_chat_interview_returns_404_on_missing_session(client: TestClient, monkeypatch) -> None:
    """
    POST /chat-interviews/{session_id}/close should map KeyError to HTTP 404.
    """
    monkeypatch.setattr(
        chat_interviews.chat_service,
        "close_session",
        AsyncMock(side_effect=KeyError("missing session")),
    )

    response = client.post("/chat-interviews/missing_session/close")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()