from __future__ import annotations

"""
API route for the account-level Research Assistant.

This route exposes a single MVP endpoint for querying across one or more
selected datasets. The route is intentionally thin:

- validate the transport contract via Pydantic
- require authenticated caller context
- enforce authenticated account scope at the HTTP boundary
- delegate orchestration to ResearchAssistantService
- translate domain/service errors into HTTP responses

Important
---------
This file does not implement retrieval, permissions, or LLM behavior directly.
Those concerns belong in the service layer.

Security note
-------------
This route no longer trusts caller-supplied account scope by itself.
It requires an authenticated actor from the auth dependency and rejects any
request whose account_id does not match the authenticated account context.

This is the current minimum safe boundary until actor-aware dataset permission
filtering is implemented in storage.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status

from convo_backend.api.dependencies.auth import (
    AuthenticatedActor,
    get_authenticated_actor,
)
from convo_backend.api.schemas.research_assistant import (
    ResearchAssistantQueryRequest,
    ResearchAssistantQueryResponse,
)
from convo_backend.services.research_assistant_service import (
    ResearchAssistantService,
)

logger = logging.getLogger("convo-research-assistant-routes")

router = APIRouter(tags=["research-assistant"])

# Lazily initialized singleton-style service instance for this module.
_research_assistant_service: Optional[ResearchAssistantService] = None


class ResearchAssistantPermissionError(PermissionError):
    """
    Route-local permission error fallback.

    If you later introduce a shared domain-specific permission exception, import
    and use that instead of keeping this route-local subclass.
    """


def _get_research_assistant_service() -> ResearchAssistantService:
    """
    Lazily construct the ResearchAssistantService.

    Returns
    -------
    ResearchAssistantService
        Shared service instance for this process.
    """
    global _research_assistant_service

    if _research_assistant_service is None:
        _research_assistant_service = ResearchAssistantService()

    return _research_assistant_service


@router.post(
    "/research-assistant/query",
    response_model=ResearchAssistantQueryResponse,
    status_code=status.HTTP_200_OK,
)
async def query_research_assistant(
    request: ResearchAssistantQueryRequest,
    actor: AuthenticatedActor = Depends(get_authenticated_actor),
) -> ResearchAssistantQueryResponse:
    """
    Query the account-level Research Assistant across one or more datasets.

    Security behavior
    -----------------
    - requires authenticated actor context from upstream auth
    - rejects account scope mismatch at the route boundary
    - passes actor identity into the service for downstream permission-aware flow

    Error Mapping
    -------------
    - ValueError       -> 400 Bad Request
    - PermissionError  -> 403 Forbidden
    - KeyError         -> 404 Not Found
    - other errors     -> 500 Internal Server Error
    """
    if actor.account_id != request.account_id:
        logger.warning(
            "[ResearchAssistantRoute] Account scope mismatch actor_account_id=%s request_account_id=%s actor_user_id=%s",
            actor.account_id,
            request.account_id,
            actor.user_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated account scope does not match requested account_id.",
        )

    try:
        service = _get_research_assistant_service()
        return await service.query(
            request,
            actor_user_id=actor.user_id,
            actor_account_id=actor.account_id,
        )

    except ValueError as exc:
        logger.warning(
            "[ResearchAssistantRoute] Bad request account_id=%s actor_user_id=%s: %s",
            request.account_id,
            actor.user_id,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except (ResearchAssistantPermissionError, PermissionError) as exc:
        logger.warning(
            "[ResearchAssistantRoute] Permission denied account_id=%s dataset_ids=%s actor_user_id=%s: %s",
            request.account_id,
            request.dataset_ids,
            actor.user_id,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc) or "You do not have access to one or more selected datasets.",
        ) from exc

    except KeyError as exc:
        logger.warning(
            "[ResearchAssistantRoute] Scope/data not found account_id=%s dataset_ids=%s actor_user_id=%s: %s",
            request.account_id,
            request.dataset_ids,
            actor.user_id,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            "[ResearchAssistantRoute] Failed query account_id=%s dataset_ids=%s actor_user_id=%s",
            request.account_id,
            request.dataset_ids,
            actor.user_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to query Research Assistant",
        ) from exc
