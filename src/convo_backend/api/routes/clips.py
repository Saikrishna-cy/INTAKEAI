from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from convo_backend.api.schemas.clips import CreateClipRequest, CreateClipResponse
from convo_backend.services.clip_creation_service import ClipCreationService
from convo_backend.storage.supabase.highlight_reels_storage import HighlightReelsStorage

logger = logging.getLogger("convo-clips-routes")

router = APIRouter(prefix="/clips", tags=["clips"])
_clip_service: ClipCreationService | None = None


def _get_clip_service() -> ClipCreationService:
    global _clip_service
    if _clip_service is None:
        _clip_service = ClipCreationService(
            highlight_reels_storage=HighlightReelsStorage(),
        )
    return _clip_service


@router.post("", response_model=CreateClipResponse)
async def create_clip(request: CreateClipRequest) -> CreateClipResponse:
    """
    Derive clip timestamps and optionally persist the clip.

    First-phase contract:
    - validate request
    - delegate to service
    - return normalized response
    """
    try:
        result = await _get_clip_service().create_clip(request)
        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception("[ClipsRoute] Failed to create clip")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create clip",
        ) from exc
