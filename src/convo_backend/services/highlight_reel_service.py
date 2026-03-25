from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from convo_backend.storage.supabase.highlight_reels_storage import HighlightReelsStorage

logger = logging.getLogger("highlight-reel-service")


class HighlightReelService:
    """
    Service layer for highlight reels and clips.

    Purpose
    -------
    This service sits between API routes and the storage layer.
    It keeps route handlers thin and ensures storage contracts are called
    consistently.

    Design
    ------
    - storage is resolved lazily to avoid import-time Supabase failures
    - service methods expose stable, route-friendly contracts
    - storage remains the owner of persistence and ordering mechanics
    """

    def __init__(self, storage: Optional[HighlightReelsStorage] = None) -> None:
        self._storage = storage

    def _get_storage(self) -> HighlightReelsStorage:
        """
        Lazily create storage only when it is actually needed.
        """
        if self._storage is None:
            self._storage = HighlightReelsStorage()
        return self._storage

    # ------------------------------------------------------------------
    # Reels
    # ------------------------------------------------------------------

    async def get_reel(self, reel_id: str) -> Optional[Dict[str, Any]]:
        return await self._get_storage().get_reel(reel_id)

    async def list_reels(
        self,
        *,
        account_id: str,
        user_id: Optional[str] = None,
        study_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        return await self._get_storage().list_reels(
            account_id=account_id,
            user_id=user_id,
            study_id=study_id,
            conversation_id=conversation_id,
        )

    async def create_reel(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self._get_storage().create_reel(
            account_id=payload["account_id"],
            user_id=payload["user_id"],
            name=payload["name"],
            description=payload.get("description"),
            study_id=payload.get("study_id"),
            conversation_id=payload.get("conversation_id"),
        )

    async def update_reel(
        self,
        reel_id: str,
        payload: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        return await self._get_storage().update_reel(
            reel_id=reel_id,
            updates=payload,
        )

    async def delete_reel(self, reel_id: str) -> bool:
        return await self._get_storage().delete_reel(reel_id)

    async def get_or_create_reel(
        self,
        *,
        account_id: str,
        user_id: str,
        study_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
        reel_name: str = "My Highlight Reel",
        reel_description: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Resolve a default reel for the given scope or create it if absent.
        """
        storage = self._get_storage()

        existing = await storage.list_reels(
            account_id=account_id,
            user_id=user_id,
            study_id=study_id,
            conversation_id=conversation_id,
        )
        if existing:
            return existing[0]

        return await storage.create_reel(
            account_id=account_id,
            user_id=user_id,
            name=reel_name,
            description=reel_description,
            study_id=study_id,
            conversation_id=conversation_id,
        )

    # ------------------------------------------------------------------
    # Clips
    # ------------------------------------------------------------------

    async def add_clip(self, reel_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self._get_storage().add_clip(
            highlight_reel_id=reel_id,
            account_id=payload["account_id"],
            selected_text=payload["selected_text"],
            source_url=payload.get("source_url"),
            source_type=payload.get("source_type"),
            video_start_time=payload.get("video_start_time"),
            video_end_time=payload.get("video_end_time"),
            context_before=payload.get("context_before"),
            context_after=payload.get("context_after"),
            source_metadata=payload.get("source_metadata"),
            order_index=payload.get("order_index"),
        )

    async def update_clip(
        self,
        reel_id: str,
        clip_id: str,
        payload: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        reel_id is accepted for route-level consistency even though the storage
        update itself keys by clip id.
        """
        _ = reel_id
        return await self._get_storage().update_clip(
            clip_id=clip_id,
            updates=payload,
        )

    async def delete_clip(self, reel_id: str, clip_id: str) -> bool:
        """
        reel_id is accepted for route-level consistency even though the storage
        delete itself keys by clip id.
        """
        _ = reel_id
        return await self._get_storage().delete_clip(clip_id)

    async def reorder_clips(
        self,
        reel_id: str,
        clip_ids_in_order: List[str],
    ) -> bool:
        """
        Convert a simple ordered clip-id list into the explicit storage format.
        """
        clip_orders = [
            {"clip_id": clip_id, "order_index": index}
            for index, clip_id in enumerate(clip_ids_in_order)
        ]
        return await self._get_storage().reorder_clips(
            highlight_reel_id=reel_id,
            clip_orders=clip_orders,
        )