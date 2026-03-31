from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from convo_backend.storage.supabase.supabase_async import _get_supabase_client

logger = logging.getLogger("convo-transcript-storage")


class TranscriptStorage:
    """
    Dedicated storage contract for transcript lookup by participant response ID.

    Why this exists
    ---------------
    The clip creation flow already depends on a transcript lookup contract with
    this shape:

        get_transcript_by_response_id(response_id: str) -> Optional[dict]

    Making that contract explicit in its own storage class gives the backend a
    reusable, single-purpose transcript reader that can also be used later by
    Research Assistant retrieval code.

    Scope
    -----
    This class is intentionally narrow:
    - read transcript payloads by response ID
    - optionally validate study scope when a study_id hint is provided
    - do not interpret the transcript
    - do not perform timestamp resolution
    - do not add business logic

    Storage assumptions
    -------------------
    Based on the current backend structure, transcript payloads are stored on
    the `studies_participant_responses` table in the `transcript` column.

    Return behavior
    ---------------
    - returns the transcript payload as a dict when found and well-formed
    - returns None when the response row does not exist or transcript is empty
    - returns None when a study_id hint is provided and the row belongs to a
      different study
    - raises RuntimeError for unexpected DB/client failures
    """

    async def get_transcript_by_response_id(
        self,
        response_id: str,
        study_id: Optional[str] = None,
    ) -> Optional[dict]:
        """
        Fetch transcript payload for a participant response row.

        Parameters
        ----------
        response_id : str
            ID from studies_participant_responses.id.
        study_id : str | None
            Optional study scope hint. The response_id remains the primary lookup
            key. When study_id is provided and does not match the returned row,
            this method returns None rather than guessing across studies.

        Returns
        -------
        dict | None
            Transcript payload when available, otherwise None.

        Raises
        ------
        ValueError
            If response_id is empty.
        RuntimeError
            If the database query fails unexpectedly.
        """
        normalized_response_id = (response_id or "").strip()
        if not normalized_response_id:
            raise ValueError("response_id is required")

        normalized_study_id = (study_id or "").strip() or None

        try:
            supabase = _get_supabase_client()

            response = (
                supabase.table("studies_participant_responses")
                .select("id, study_id, transcript")
                .eq("id", normalized_response_id)
                .limit(1)
                .execute()
            )

            rows = response.data or []
            if not rows:
                logger.info(
                    "[TranscriptStorage] No participant response found for response_id=%s",
                    normalized_response_id,
                )
                return None

            row: Dict[str, Any] = rows[0]

            row_study_id = row.get("study_id")
            if (
                normalized_study_id is not None
                and isinstance(row_study_id, str)
                and row_study_id.strip()
                and row_study_id.strip() != normalized_study_id
            ):
                logger.warning(
                    "[TranscriptStorage] Study mismatch for response_id=%s: expected study_id=%s actual study_id=%s",
                    normalized_response_id,
                    normalized_study_id,
                    row_study_id,
                )
                return None

            transcript = row.get("transcript")

            if transcript is None:
                logger.info(
                    "[TranscriptStorage] Transcript is empty for response_id=%s",
                    normalized_response_id,
                )
                return None

            if not isinstance(transcript, dict):
                logger.warning(
                    "[TranscriptStorage] Transcript for response_id=%s is not a dict (type=%s)",
                    normalized_response_id,
                    type(transcript).__name__,
                )
                return None

            return transcript

        except ValueError:
            raise
        except Exception as exc:
            logger.exception(
                "[TranscriptStorage] Failed transcript lookup for response_id=%s",
                normalized_response_id,
            )
            raise RuntimeError(
                f"Failed to fetch transcript for response_id={normalized_response_id}"
            ) from exc
