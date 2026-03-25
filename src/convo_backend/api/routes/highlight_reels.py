from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, status

from convo_backend.api.schemas.highlight_reels import (
    CreateHighlightClipRequest,
    CreateHighlightReelRequest,
    ReorderClipsRequest,
    UpdateHighlightClipRequest,
    UpdateHighlightReelRequest,
)
from convo_backend.services.highlight_reel_service import HighlightReelService

logger = logging.getLogger("convo-highlight-reels-routes")

router = APIRouter(prefix="/highlight-reels", tags=["highlight-reels"])
highlight_reel_service = HighlightReelService()


@router.get("")
async def list_highlight_reels(
    account_id: str = Query(..., min_length=1),
    user_id: Optional[str] = Query(default=None),
    study_id: Optional[str] = Query(default=None),
    conversation_id: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    """
    List highlight reels for an account, optionally narrowed by user/study/conversation.
    """
    try:
        reels = await highlight_reel_service.list_reels(
            account_id=account_id,
            user_id=user_id,
            study_id=study_id,
            conversation_id=conversation_id,
        )
        return {
            "success": True,
            "reels": reels,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception("[HighlightReelsRoutes] Failed to list highlight reels")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list highlight reels",
        ) from exc


@router.post("")
async def create_highlight_reel(
    request: CreateHighlightReelRequest,
) -> Dict[str, Any]:
    """
    Create a new highlight reel.
    """
    try:
        reel = await highlight_reel_service.create_reel(
            account_id=request.account_id,
            user_id=request.user_id,
            name=request.name,
            description=request.description,
            study_id=request.study_id,
            conversation_id=request.conversation_id,
        )
        return {
            "success": True,
            "reel": reel,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception("[HighlightReelsRoutes] Failed to create highlight reel")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create highlight reel",
        ) from exc


@router.get("/{reel_id}")
async def get_highlight_reel(reel_id: str) -> Dict[str, Any]:
    """
    Fetch one highlight reel with its clips.
    """
    try:
        reel = await highlight_reel_service.get_reel(reel_id)
        if reel is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Highlight reel not found: {reel_id}",
            )

        return {
            "success": True,
            "reel": reel,
        }

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(f"[HighlightReelsRoutes] Failed to fetch reel_id={reel_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch highlight reel",
        ) from exc


@router.put("/{reel_id}")
async def update_highlight_reel(
    reel_id: str,
    request: UpdateHighlightReelRequest,
) -> Dict[str, Any]:
    """
    Update reel metadata or reorder clips, depending on request body.
    """
    try:
        if request.clip_orders:
            reordered = await highlight_reel_service.reorder_clips(
                reel_id=reel_id,
                clip_orders=[
                    {
                        "clip_id": item.clip_id,
                        "order_index": item.order_index,
                    }
                    for item in request.clip_orders
                ],
            )

            if not reordered:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to reorder clips",
                )

            return {
                "success": True,
                "message": "Clips reordered successfully",
            }

        reel = await highlight_reel_service.update_reel(
            reel_id=reel_id,
            name=request.name,
            description=request.description,
            study_id=request.study_id,
            conversation_id=request.conversation_id,
        )

        if reel is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Highlight reel not found: {reel_id}",
            )

        return {
            "success": True,
            "reel": reel,
        }

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception(f"[HighlightReelsRoutes] Failed to update reel_id={reel_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update highlight reel",
        ) from exc


@router.delete("/{reel_id}")
async def delete_highlight_reel(reel_id: str) -> Dict[str, Any]:
    """
    Delete one highlight reel.
    """
    try:
        deleted = await highlight_reel_service.delete_reel(reel_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Highlight reel not found: {reel_id}",
            )

        return {
            "success": True,
            "message": "Highlight reel deleted successfully",
        }

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(f"[HighlightReelsRoutes] Failed to delete reel_id={reel_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete highlight reel",
        ) from exc


@router.post("/{reel_id}/clips")
async def add_clip_to_highlight_reel(
    reel_id: str,
    request: CreateHighlightClipRequest,
) -> Dict[str, Any]:
    """
    Add one clip to an existing reel.
    """
    try:
        clip = await highlight_reel_service.add_clip(
            reel_id=reel_id,
            account_id=request.account_id,
            selected_text=request.selected_text,
            source_url=request.source_url,
            source_type=request.source_type,
            video_start_time=request.video_start_time,
            video_end_time=request.video_end_time,
            context_before=request.context_before,
            context_after=request.context_after,
            source_metadata=request.source_metadata,
            order_index=request.order_index,
        )

        return {
            "success": True,
            "clip": clip,
        }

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
        logger.exception(f"[HighlightReelsRoutes] Failed to add clip to reel_id={reel_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to add clip to highlight reel",
        ) from exc


@router.put("/{reel_id}/clips/{clip_id}")
async def update_highlight_clip(
    reel_id: str,
    clip_id: str,
    request: UpdateHighlightClipRequest,
) -> Dict[str, Any]:
    """
    Update one clip in a reel.
    """
    try:
        clip = await highlight_reel_service.update_clip(
            reel_id=reel_id,
            clip_id=clip_id,
            selected_text=request.selected_text,
            source_url=request.source_url,
            source_type=request.source_type,
            video_start_time=request.video_start_time,
            video_end_time=request.video_end_time,
            context_before=request.context_before,
            context_after=request.context_after,
            source_metadata=request.source_metadata,
            order_index=request.order_index,
        )

        if clip is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Highlight clip not found: {clip_id}",
            )

        return {
            "success": True,
            "clip": clip,
        }

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception(
            f"[HighlightReelsRoutes] Failed to update clip_id={clip_id} in reel_id={reel_id}"
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update highlight clip",
        ) from exc


@router.delete("/{reel_id}/clips/{clip_id}")
async def delete_highlight_clip(
    reel_id: str,
    clip_id: str,
) -> Dict[str, Any]:
    """
    Delete one clip from a reel.
    """
    try:
        deleted = await highlight_reel_service.delete_clip(
            reel_id=reel_id,
            clip_id=clip_id,
        )

        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Highlight clip not found: {clip_id}",
            )

        return {
            "success": True,
            "message": "Highlight clip deleted successfully",
        }

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            f"[HighlightReelsRoutes] Failed to delete clip_id={clip_id} from reel_id={reel_id}"
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete highlight clip",
        ) from exc