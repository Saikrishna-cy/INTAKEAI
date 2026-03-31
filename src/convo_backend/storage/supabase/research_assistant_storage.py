from __future__ import annotations

"""
Supabase storage adapter for the Research Assistant domain.

Why this file exists
--------------------
The account-level / multi-dataset Research Assistant needs a dedicated storage
surface for:

- resolving dataset selections
- loading study metadata
- fetching candidate responses across studies
- retrieving transcript payloads by response ID

This logic should not be scattered across services and should not overstuff
generic helpers such as supabase_async.py.

Design notes
------------
- This adapter is intentionally conservative and additive.
- It uses the existing shared Supabase client helper.
- Returned payloads are normalized enough for the service layer, but the
  service layer still owns business logic, ranking, permissions policy, and
  answer generation.

Important MVP contract note
---------------------------
The current backend evidence shows `studies` as the authoritative selectable
entity. There is not yet a separate proven dataset table or dataset-to-study
mapping table in this backend slice.

Therefore, for the current MVP:

- request.dataset_ids are treated as study-backed selectors
- storage resolves them against `studies.id`
- returned `dataset_id` values are currently study-backed as well

Security note
-------------
This storage adapter still does NOT implement actor-aware authorization today.
`actor_user_id` is accepted as a forward-compatible parameter, but current
filtering is effectively account-scoped only.

That means the current enforced security boundary is:
- authenticated actor account must match request.account_id
- dataset rows must resolve inside that account

True per-user account membership / dataset authorization still requires a
real backend authz schema and corresponding joins/policies.
"""

import logging
from typing import Any, Optional

from convo_backend.storage.supabase.supabase_async import _get_supabase_client

logger = logging.getLogger("convo-research-assistant-storage")


class ResearchAssistantStorage:
    """
    Supabase storage adapter for Research Assistant scope resolution and source access.

    Responsibilities
    ----------------
    - dataset/study resolution by selected IDs
    - accessible dataset listing for a given account
    - study metadata lookup
    - candidate response lookup across studies
    - transcript payload lookup by response ID

    Non-responsibilities
    --------------------
    - full actor-aware permission enforcement
    - retrieval ranking
    - source merging
    - citation generation
    - assistant response generation
    """

    def __init__(self, supabase: Optional[Any] = None) -> None:
        self._supabase = supabase

    def _get_supabase(self) -> Any:
        if self._supabase is None:
            self._supabase = _get_supabase_client()
        return self._supabase

    async def get_datasets_by_ids(
        self,
        account_id: str,
        dataset_ids: list[str],
        actor_user_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """
        Fetch dataset/study records by selected dataset IDs within one account.

        Current MVP behavior
        --------------------
        The current backend resolves selected dataset IDs against `studies.id`.
        That means dataset selectors are currently study-backed.

        Security note
        -------------
        actor_user_id is currently reserved and not applied in the DB query,
        because the repo evidence does not yet expose a stable membership/ACL
        contract for user-aware authorization.
        """
        if not account_id or not isinstance(account_id, str):
            raise ValueError("account_id must be a non-empty string")
        if not isinstance(dataset_ids, list) or not dataset_ids:
            return []

        _ = actor_user_id

        supabase = self._get_supabase()

        normalized_ids = self._normalize_string_list(dataset_ids)
        if not normalized_ids:
            return []

        try:
            response = (
                supabase.table("studies")
                .select("id, account_id, project_id, title")
                .eq("account_id", account_id)
                .in_("id", normalized_ids)
                .execute()
            )
        except Exception as exc:
            logger.exception(
                "[ResearchAssistantStorage] Failed to fetch studies for account_id=%s dataset_ids=%s",
                account_id,
                normalized_ids,
            )
            raise RuntimeError("Failed to fetch datasets by IDs") from exc

        rows = response.data or []

        normalized: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue

            study_id = self._safe_str(row.get("id"))
            if not study_id:
                continue

            normalized.append(
                {
                    "dataset_id": study_id,
                    "study_id": study_id,
                    "project_id": self._safe_str(row.get("project_id")),
                    "account_id": self._safe_str(row.get("account_id")),
                    "title": self._safe_str(row.get("title")),
                    "accessible": True,
                    "selector_mode": "study_id",
                    "raw": row,
                }
            )

        return normalized

    async def list_accessible_datasets(
        self,
        account_id: str,
        dataset_ids: list[str],
        actor_user_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """
        Return datasets accessible within the requested account scope.

        Current MVP behavior
        --------------------
        This method delegates to get_datasets_by_ids(...) because the repository
        evidence does not yet expose a stable memberships/ACL table contract in
        backend code.

        Important
        ---------
        Accessibility is currently account-scoped, not actor-scoped.
        """
        return await self.get_datasets_by_ids(
            account_id=account_id,
            dataset_ids=dataset_ids,
            actor_user_id=actor_user_id,
        )

    async def get_candidate_responses_for_studies(
        self,
        study_ids: list[str],
        limit_per_study: int,
    ) -> list[dict[str, Any]]:
        if not isinstance(study_ids, list) or not study_ids:
            return []

        if not isinstance(limit_per_study, int) or limit_per_study <= 0:
            raise ValueError("limit_per_study must be a positive integer")

        supabase = self._get_supabase()
        normalized_study_ids = self._normalize_string_list(study_ids)
        if not normalized_study_ids:
            return []

        study_metadata_rows = await self.get_study_metadata(normalized_study_ids)
        study_metadata_by_id = {
            row["study_id"]: row for row in study_metadata_rows if row.get("study_id")
        }

        results: list[dict[str, Any]] = []

        for study_id in normalized_study_ids:
            try:
                response = (
                    supabase.table("studies_participant_responses")
                    .select("id, study_id, language, transcript, created_at")
                    .eq("study_id", study_id)
                    .order("created_at", desc=True)
                    .limit(limit_per_study)
                    .execute()
                )
            except Exception as exc:
                logger.exception(
                    "[ResearchAssistantStorage] Failed to fetch candidate responses for study_id=%s",
                    study_id,
                )
                raise RuntimeError(
                    f"Failed to fetch candidate responses for study_id={study_id}"
                ) from exc

            study_meta = study_metadata_by_id.get(study_id, {})
            rows = response.data or []

            for row in rows:
                if not isinstance(row, dict):
                    continue

                response_id = self._safe_str(row.get("id"))
                if not response_id:
                    continue

                transcript = row.get("transcript")
                results.append(
                    {
                        "response_id": response_id,
                        "study_id": self._safe_str(row.get("study_id")) or study_id,
                        "dataset_id": study_id,
                        "account_id": study_meta.get("account_id"),
                        "project_id": study_meta.get("project_id"),
                        "study_title": study_meta.get("title"),
                        "language": self._safe_str(row.get("language")),
                        "transcript": transcript if isinstance(transcript, dict) else transcript,
                        "created_at": row.get("created_at"),
                        "source_type": "transcript",
                        "selector_mode": "study_id",
                        "raw": row,
                    }
                )

        return results

    async def get_transcript_by_response_id(
        self,
        response_id: str,
        study_id: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        normalized_response_id = self._safe_str(response_id)
        if not normalized_response_id:
            raise ValueError("response_id must be a non-empty string")

        normalized_study_id = self._safe_str(study_id) if study_id is not None else None

        supabase = self._get_supabase()

        try:
            response = (
                supabase.table("studies_participant_responses")
                .select("study_id, transcript")
                .eq("id", normalized_response_id)
                .limit(1)
                .execute()
            )
        except Exception as exc:
            logger.exception(
                "[ResearchAssistantStorage] Failed to fetch transcript for response_id=%s",
                normalized_response_id,
            )
            raise RuntimeError(
                f"Failed to fetch transcript for response_id={normalized_response_id}"
            ) from exc

        rows = response.data or []
        if not rows:
            return None

        row = rows[0]
        if not isinstance(row, dict):
            return None

        row_study_id = self._safe_str(row.get("study_id"))
        if normalized_study_id is not None and row_study_id != normalized_study_id:
            logger.warning(
                "[ResearchAssistantStorage] Study mismatch for response_id=%s: expected study_id=%s actual study_id=%s",
                normalized_response_id,
                normalized_study_id,
                row_study_id,
            )
            return None

        transcript = row.get("transcript")
        if isinstance(transcript, dict):
            return transcript

        return None

    async def get_study_metadata(
        self,
        study_ids: list[str],
    ) -> list[dict[str, Any]]:
        if not isinstance(study_ids, list) or not study_ids:
            return []

        supabase = self._get_supabase()
        normalized_study_ids = self._normalize_string_list(study_ids)
        if not normalized_study_ids:
            return []

        try:
            response = (
                supabase.table("studies")
                .select("id, account_id, project_id, title")
                .in_("id", normalized_study_ids)
                .execute()
            )
        except Exception as exc:
            logger.exception(
                "[ResearchAssistantStorage] Failed to fetch study metadata for study_ids=%s",
                normalized_study_ids,
            )
            raise RuntimeError("Failed to fetch study metadata") from exc

        rows = response.data or []
        normalized: list[dict[str, Any]] = []

        for row in rows:
            if not isinstance(row, dict):
                continue

            study_id = self._safe_str(row.get("id"))
            if not study_id:
                continue

            normalized.append(
                {
                    "study_id": study_id,
                    "dataset_id": study_id,
                    "account_id": self._safe_str(row.get("account_id")),
                    "project_id": self._safe_str(row.get("project_id")),
                    "title": self._safe_str(row.get("title")),
                    "selector_mode": "study_id",
                    "raw": row,
                }
            )

        return normalized

    @staticmethod
    def _normalize_string_list(values: list[Any]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()

        for value in values:
            item = ResearchAssistantStorage._safe_str(value)
            if not item:
                continue
            if item not in seen:
                normalized.append(item)
                seen.add(item)

        return normalized

    @staticmethod
    def _safe_str(value: Any) -> Optional[str]:
        if not isinstance(value, str):
            return None
        trimmed = value.strip()
        return trimmed or None
