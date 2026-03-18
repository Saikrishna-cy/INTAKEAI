from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from convo_backend.storage.supabase.supabase_async import _get_supabase_client

logger = logging.getLogger("convo-highlight-reels-storage")


class HighlightReelsStorage:
    """
    Supabase persistence layer for highlight reels and clips.

    Notes
    -----
    - This layer is intentionally thin.
    - It owns table-level CRUD and simple ordering operations.
    - Business rules such as timestamp derivation or default-reel policy belong
      in services, not here.
    """

    def __init__(self):
        self._client = _get_supabase_client()

    # ------------------------------------------------------------------
    # Reels
    # ------------------------------------------------------------------

    async def get_reel(self, reel_id: str) -> Optional[Dict[str, Any]]:
        """
        Fetch one highlight reel with all clips ordered by order_index.
        """
        reel_resp = (
            self._client
            .table("highlight_reels")
            .select("*")
            .eq("id", reel_id)
            .limit(1)
            .execute()
        )

        if not reel_resp.data:
            return None

        reel = reel_resp.data[0]

        clips_resp = (
            self._client
            .table("highlight_clips")
            .select("*")
            .eq("highlight_reel_id", reel_id)
            .order("order_index", desc=False)
            .execute()
        )

        clips = clips_resp.data or []
        reel["clips"] = clips
        reel["clips_count"] = len(clips)

        total_duration = 0.0
        has_duration = False

        for clip in clips:
            start = clip.get("video_start_time")
            end = clip.get("video_end_time")
            if start is not None and end is not None:
                try:
                    total_duration += max(0.0, float(end) - float(start))
                    has_duration = True
                except (TypeError, ValueError):
                    continue

        reel["total_duration"] = round(total_duration, 4) if has_duration else None
        return reel

    async def list_reels(
        self,
        *,
        account_id: str,
        user_id: Optional[str] = None,
        study_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        List highlight reels filtered by account and optional scope.
        """
        query = (
            self._client
            .table("highlight_reels")
            .select("*")
            .eq("account_id", account_id)
            .order("updated_at", desc=True)
        )

        if user_id:
            query = query.eq("user_id", user_id)

        if study_id:
            query = query.eq("study_id", study_id)

        if conversation_id:
            query = query.eq("conversation_id", conversation_id)

        resp = query.execute()
        reels = resp.data or []

        if not reels:
            return []

        reel_ids = [reel["id"] for reel in reels]
        clip_counts = await self._fetch_clip_counts(reel_ids)

        results: List[Dict[str, Any]] = []
        for reel in reels:
            reel_copy = dict(reel)
            reel_copy["clips_count"] = clip_counts.get(reel["id"], 0)
            reel_copy["clips"] = []
            reel_copy["total_duration"] = None
            results.append(reel_copy)

        return results

    async def create_reel(
        self,
        *,
        account_id: str,
        user_id: str,
        name: str,
        description: Optional[str] = None,
        study_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create a new highlight reel.
        """
        payload = {
            "account_id": account_id,
            "user_id": user_id,
            "name": name,
            "description": description,
            "study_id": study_id,
            "conversation_id": conversation_id,
        }

        resp = (
            self._client
            .table("highlight_reels")
            .insert(payload)
            .execute()
        )

        if not resp.data:
            raise RuntimeError("Failed to create highlight reel")

        reel = resp.data[0]
        reel["clips"] = []
        reel["clips_count"] = 0
        reel["total_duration"] = None
        return reel

    async def update_reel(
        self,
        reel_id: str,
        updates: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        Update mutable reel fields.
        """
        safe_updates = {
            key: value
            for key, value in updates.items()
            if key in {"name", "description", "study_id", "conversation_id"}
        }

        if not safe_updates:
            return await self.get_reel(reel_id)

        resp = (
            self._client
            .table("highlight_reels")
            .update(safe_updates)
            .eq("id", reel_id)
            .execute()
        )

        if not resp.data:
            return None

        return await self.get_reel(reel_id)

    async def delete_reel(self, reel_id: str) -> bool:
        """
        Delete one reel. Assumes DB cascade deletes clips if configured.
        """
        resp = (
            self._client
            .table("highlight_reels")
            .delete()
            .eq("id", reel_id)
            .execute()
        )

        return bool(resp.data)

    # ------------------------------------------------------------------
    # Clips
    # ------------------------------------------------------------------

    async def add_clip(
        self,
        *,
        highlight_reel_id: str,
        account_id: str,
        selected_text: str,
        source_url: Optional[str] = None,
        source_type: Optional[str] = None,
        video_start_time: Optional[float] = None,
        video_end_time: Optional[float] = None,
        context_before: Optional[str] = None,
        context_after: Optional[str] = None,
        source_metadata: Optional[Dict[str, Any]] = None,
        order_index: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Insert a clip into a reel. If order_index is not provided, append to end.
        """
        if order_index is None:
            order_index = await self._get_next_order_index(highlight_reel_id)

        payload = {
            "highlight_reel_id": highlight_reel_id,
            "account_id": account_id,
            "selected_text": selected_text,
            "source_url": source_url,
            "source_type": source_type,
            "video_start_time": video_start_time,
            "video_end_time": video_end_time,
            "context_before": context_before,
            "context_after": context_after,
            "source_metadata": source_metadata or {},
            "order_index": order_index,
        }

        resp = (
            self._client
            .table("highlight_clips")
            .insert(payload)
            .execute()
        )

        if not resp.data:
            raise RuntimeError("Failed to add highlight clip")

        return resp.data[0]

    async def update_clip(
        self,
        clip_id: str,
        updates: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        Update mutable clip fields.
        """
        safe_updates = {
            key: value
            for key, value in updates.items()
            if key in {
                "selected_text",
                "source_url",
                "source_type",
                "video_start_time",
                "video_end_time",
                "context_before",
                "context_after",
                "source_metadata",
                "order_index",
            }
        }

        if not safe_updates:
            return await self.get_clip(clip_id)

        resp = (
            self._client
            .table("highlight_clips")
            .update(safe_updates)
            .eq("id", clip_id)
            .execute()
        )

        if not resp.data:
            return None

        return resp.data[0]

    async def get_clip(self, clip_id: str) -> Optional[Dict[str, Any]]:
        """
        Fetch one clip by id.
        """
        resp = (
            self._client
            .table("highlight_clips")
            .select("*")
            .eq("id", clip_id)
            .limit(1)
            .execute()
        )

        if not resp.data:
            return None

        return resp.data[0]

    async def delete_clip(self, clip_id: str) -> bool:
        """
        Delete a clip and compact remaining order indexes in the reel.
        """
        clip = await self.get_clip(clip_id)
        if not clip:
            return False

        reel_id = clip["highlight_reel_id"]
        deleted_order_index = int(clip.get("order_index", 0))

        resp = (
            self._client
            .table("highlight_clips")
            .delete()
            .eq("id", clip_id)
            .execute()
        )

        deleted = bool(resp.data)
        if not deleted:
            return False

        remaining_resp = (
            self._client
            .table("highlight_clips")
            .select("id, order_index")
            .eq("highlight_reel_id", reel_id)
            .gt("order_index", deleted_order_index)
            .order("order_index", desc=False)
            .execute()
        )

        for row in (remaining_resp.data or []):
            (
                self._client
                .table("highlight_clips")
                .update({"order_index": int(row["order_index"]) - 1})
                .eq("id", row["id"])
                .execute()
            )

        return True

    async def reorder_clips(
        self,
        highlight_reel_id: str,
        clip_orders: List[Dict[str, int]],
    ) -> bool:
        """
        Apply explicit clip ordering for a reel.

        Expected clip_orders shape
        --------------------------
        [
            {"clip_id": "...", "order_index": 0},
            {"clip_id": "...", "order_index": 1},
        ]
        """
        if not clip_orders:
            return True

        for item in clip_orders:
            clip_id = item["clip_id"]
            order_index = int(item["order_index"])

            (
                self._client
                .table("highlight_clips")
                .update({"order_index": order_index})
                .eq("id", clip_id)
                .eq("highlight_reel_id", highlight_reel_id)
                .execute()
            )

        return True

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _get_next_order_index(self, highlight_reel_id: str) -> int:
        """
        Return next append position for a reel.
        """
        resp = (
            self._client
            .table("highlight_clips")
            .select("order_index")
            .eq("highlight_reel_id", highlight_reel_id)
            .order("order_index", desc=True)
            .limit(1)
            .execute()
        )

        if not resp.data:
            return 0

        try:
            return int(resp.data[0]["order_index"]) + 1
        except (KeyError, TypeError, ValueError):
            return 0

    async def _fetch_clip_counts(self, reel_ids: List[str]) -> Dict[str, int]:
        """
        Compute clip counts per reel.
        """
        counts: Dict[str, int] = {reel_id: 0 for reel_id in reel_ids}

        if not reel_ids:
            return counts

        resp = (
            self._client
            .table("highlight_clips")
            .select("id, highlight_reel_id")
            .in_("highlight_reel_id", reel_ids)
            .execute()
        )

        for row in (resp.data or []):
            reel_id = row.get("highlight_reel_id")
            if reel_id in counts:
                counts[reel_id] += 1

        return counts