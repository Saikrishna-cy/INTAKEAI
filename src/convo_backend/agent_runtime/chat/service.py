"""
Application-facing service layer for Chat Interview Mode.

Purpose
-------
The API route layer should not manage ChatInterviewSession objects directly.
This service provides a clean registry and a small public interface for:

- starting sessions
- sending participant messages
- fetching state
- fetching message history
- closing sessions

This keeps route handlers thin and makes the chat runtime easier to test.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Dict, List, Optional

from convo_backend.agent_runtime.chat.models import (
    ChatMessage,
    ChatSessionState,
    ChatTurnResponse,
)
from convo_backend.agent_runtime.chat.session import ChatInterviewSession

logger = logging.getLogger("convo-chat-service")


class ChatInterviewService:
    """
    In-memory session registry and application-facing API for chat interviews.

    Internal state
    --------------
    _sessions : dict[str, ChatInterviewSession]
        Active runtime chat sessions keyed by session_id.

    _participant_sessions : dict[str, str]
        Active session_id keyed by participant_id so only one active session
        exists per participant response row.

    _lock : asyncio.Lock
        Protects session registry mutations.

    Notes
    -----
    This is an in-memory MVP implementation, which is appropriate for the
    short-term demo/release scope. If persistence or multi-instance support
    is needed later, this service can be adapted to use Redis or a database.
    """

    def __init__(self):
        self._sessions: Dict[str, ChatInterviewSession] = {}
        self._participant_sessions: Dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def start_session(
        self,
        participant_id: str,
        language: Optional[str] = None,
    ) -> ChatTurnResponse:
        """
        Start a new chat interview session.

        Flow
        ----
        1. generate a new session ID
        2. create ChatInterviewSession
        3. initialize/start it
        4. store it in registry
        5. return the first assistant response payload

        Parameters
        ----------
        participant_id : str
            Participant response row ID.

        language : str | None
            Optional participant-selected language to persist before session load.

        Returns
        -------
        ChatTurnResponse
            Initial assistant message and session state payload.

        Raises
        ------
        ValueError
            If participant_id is empty.
        RuntimeError
            If session initialization or startup fails.
        """
        if not participant_id or not str(participant_id).strip():
            raise ValueError("participant_id must be a non-empty string")

        async with self._lock:
            existing_session_id = self._participant_sessions.get(participant_id)
            existing_session = (
                self._sessions.pop(existing_session_id, None)
                if existing_session_id
                else None
            )

            if existing_session_id:
                self._participant_sessions.pop(participant_id, None)

            if existing_session is not None:
                try:
                    await existing_session.close()
                except Exception as exc:
                    logger.warning(
                        "[ChatService] Failed to close existing session_id=%s for participant_id=%s: %s",
                        existing_session_id,
                        participant_id,
                        exc,
                    )

            session_id = self._generate_session_id()
            session = ChatInterviewSession(
                session_id=session_id,
                participant_id=participant_id,
                participant_language=language,
            )

            self._sessions[session_id] = session
            self._participant_sessions[participant_id] = session_id

            try:
                # start() will initialize() internally if needed
                initial_response = await session.start()
            except Exception:
                self._sessions.pop(session_id, None)
                if self._participant_sessions.get(participant_id) == session_id:
                    self._participant_sessions.pop(participant_id, None)

                # Best effort cleanup if initialization partially succeeded
                try:
                    await session.close()
                except Exception:
                    pass
                raise

        logger.info(
            f"[ChatService] Started session_id={session_id} for participant_id={participant_id}"
        )

        return initial_response

    async def submit_message(
        self,
        session_id: str,
        text: str,
    ) -> ChatTurnResponse:
        """
        Submit a participant message to an existing chat session.

        Parameters
        ----------
        session_id : str
            Active chat runtime session ID.

        text : str
            Participant message text.

        Returns
        -------
        ChatTurnResponse
            Assistant reply and updated session state.

        Raises
        ------
        KeyError
            If the session does not exist.
        """
        session = await self._get_session(session_id)
        response = await session.submit_user_message(text)

        logger.info(f"[ChatService] Message processed for session_id={session_id}")
        return response

    async def get_session_state(self, session_id: str) -> ChatSessionState:
        """
        Return frontend-safe state snapshot for a session.

        Useful for:
        - page refresh
        - recovery flows
        - frontend polling, if needed

        Parameters
        ----------
        session_id : str
            Active chat runtime session ID.

        Returns
        -------
        ChatSessionState
            Current session state snapshot.

        Raises
        ------
        KeyError
            If the session does not exist.
        """
        session = await self._get_session(session_id)
        return session._serialize_state()

    async def get_session_messages(self, session_id: str) -> List[ChatMessage]:
        """
        Return full chat message history for a session.

        Useful for:
        - reloading the conversation after page refresh
        - displaying full history in the frontend

        Parameters
        ----------
        session_id : str
            Active chat runtime session ID.

        Returns
        -------
        list[ChatMessage]
            Full chat history in transport format.

        Raises
        ------
        KeyError
            If the session does not exist.
        """
        session = await self._get_session(session_id)
        return list(session.messages)

    async def close_session(self, session_id: str) -> None:
        """
        Close and remove a chat session from the registry.

        Parameters
        ----------
        session_id : str
            Active chat runtime session ID.

        Returns
        -------
        None

        Raises
        ------
        KeyError
            If the session does not exist.
        """
        async with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise KeyError(f"Chat interview session not found: {session_id}")

            # Remove first so future lookups fail immediately even if close takes time
            del self._sessions[session_id]
            participant_id = getattr(session, "participant_id", None)
            if participant_id and self._participant_sessions.get(participant_id) == session_id:
                del self._participant_sessions[participant_id]

        try:
            await session.close()
        finally:
            logger.info(f"[ChatService] Closed session_id={session_id}")

    async def get_session(self, session_id: str) -> ChatInterviewSession:
        """
        Return the underlying runtime session object.

        This is mainly intended for internal application use, debugging,
        or thin route-layer integration where needed.

        Parameters
        ----------
        session_id : str
            Active chat runtime session ID.

        Returns
        -------
        ChatInterviewSession
            Runtime chat session object.

        Raises
        ------
        KeyError
            If the session does not exist.
        """
        return await self._get_session(session_id)

    async def has_session(self, session_id: str) -> bool:
        """
        Check whether a session exists in the registry.

        Parameters
        ----------
        session_id : str
            Chat runtime session ID.

        Returns
        -------
        bool
            True if session exists, otherwise False.
        """
        async with self._lock:
            return session_id in self._sessions

    async def list_session_ids(self) -> List[str]:
        """
        Return all currently registered session IDs.

        Useful for debugging or admin inspection.

        Returns
        -------
        list[str]
            Active session IDs.
        """
        async with self._lock:
            return list(self._sessions.keys())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _get_session(self, session_id: str) -> ChatInterviewSession:
        """
        Internal lookup helper with consistent error behavior.

        Parameters
        ----------
        session_id : str
            Active chat runtime session ID.

        Returns
        -------
        ChatInterviewSession
            Runtime session object.

        Raises
        ------
        KeyError
            If the session does not exist.
        """
        async with self._lock:
            session = self._sessions.get(session_id)

        if session is None:
            raise KeyError(f"Chat interview session not found: {session_id}")

        return session

    def _generate_session_id(self) -> str:
        """
        Generate a runtime-unique session ID.

        Returns
        -------
        str
            Session ID suitable for API usage and in-memory lookup.
        """
        return f"chat_{uuid.uuid4().hex}"
