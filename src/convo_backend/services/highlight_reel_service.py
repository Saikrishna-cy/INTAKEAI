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
    It owns application-level orchestration and keeps route handlers thin.

    Important design note
    ---------------------
    Storage is resolved lazily, not during module import. This prevents
    unrelated test collection from failing just because Supabase environment
    variables are not present.
    """

    def __init__(self, storage: Optional[HighlightReelsStorage] = None) -> None:
        self._storage = storage

    def _get_storage(self) -> HighlightReelsStorage:
        """
        Lazily create storage only when an endpoint actually uses it.
        """
        if self._storage is None:
            self._storage = HighlightReelsStorage()
        return self._storage

    async def get_reel(self, reel_id: str) -> Optional[Dict[str, Any]]:
        return await self._get_storage().get_reel(reel_id)

    async def list_reels(
        self,
        account_id: Optional[str] = None,
        study_id: Optional[str] = None,
        created_by: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        return await self._get_storage().list_reels(
            account_id=account_id,
            study_id=study_id,
            created_by=created_by,
        )

    async def create_reel(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self._get_storage().create_reel(payload)

    async def add_clip(self, reel_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self._get_storage().add_clip(
            reel_id=reel_id,
            payload=payload,
        )

    async def update_clip(
        self,
        reel_id: str,
        clip_id: str,
        payload: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        return await self._get_storage().update_clip(
            reel_id=reel_id,
            clip_id=clip_id,
            payload=payload,
        )

    async def delete_clip(self, reel_id: str, clip_id: str) -> bool:
        return await self._get_storage().delete_clip(
            reel_id=reel_id,
            clip_id=clip_id,
        )

    async def reorder_clips(
        self,
        reel_id: str,
        clip_ids_in_order: List[str],
    ) -> Dict[str, Any]:
        return await self._get_storage().reorder_clips(
            reel_id=reel_id,
            clip_ids_in_order=clip_ids_in_order,
        )