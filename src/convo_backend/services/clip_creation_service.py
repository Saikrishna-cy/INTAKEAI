from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Any, Dict, List, Optional, Tuple

from convo_backend.api.schemas.clips import (
    ClipTimestampResolution,
    CreateClipRequest,
    CreateClipResponse,
)
from convo_backend.services.word_timestamp_service import WordTimestampService

logger = logging.getLogger("convo-clip-creation-service")


class ClipCreationService:
    """
    Core service for research-assistant clip derivation and optional persistence.

    Responsibilities
    ----------------
    - inspect request/source metadata
    - fetch transcript/source context when available
    - derive best timestamps
    - choose best timestamp strategy
    - optionally persist the resolved clip into highlight reel storage

    Notes
    -----
    This first version is intentionally conservative:
    - it supports timestamp derivation even if transcript lookup is unavailable
    - it degrades gracefully to selection-ratio or clip-fallback strategies
    - persistence is optional and injected through storage
    """

    def __init__(
        self,
        transcript_storage: Optional[Any] = None,
        highlight_reels_storage: Optional[Any] = None,
        word_timestamp_service: Optional[WordTimestampService] = None,
    ) -> None:
        self.transcript_storage = transcript_storage
        self.highlight_reels_storage = highlight_reels_storage
        self.word_timestamp_service = word_timestamp_service or WordTimestampService()

    async def derive_clip(self, request: CreateClipRequest) -> CreateClipResponse:
        """
        Derive clip timestamps without necessarily persisting a highlight clip.

        Flow
        ----
        1. fetch transcript if response_id is available and transcript storage exists
        2. attempt transcript-based timestamp resolution
        3. fall back to selection-ratio approximation inside provided clip window
        4. fall back to raw clip window
        5. return normalized response
        """
        transcript_payload = await self._fetch_transcript_payload(request)
        resolution = await self._resolve_best_timestamps(
            request=request,
            transcript_payload=transcript_payload,
        )

        response_metadata = self._build_response_metadata(
            request=request,
            transcript_payload=transcript_payload,
            resolution=resolution,
        )

        return CreateClipResponse(
            selected_text=request.selected_text,
            resolved_video_start_time=resolution.resolved_video_start_time,
            resolved_video_end_time=resolution.resolved_video_end_time,
            timestamp_source=resolution.timestamp_source,
            timestamp_precision=resolution.timestamp_precision,
            source_metadata=response_metadata,
            confidence=resolution.confidence,
            created=False,
        )

    async def create_clip(self, request: CreateClipRequest) -> CreateClipResponse:
        """
        Derive clip timestamps and optionally persist a highlight clip.

        Persistence behavior
        --------------------
        - if create_highlight_clip is False, behaves like derive_clip()
        - if create_highlight_clip is True, requires highlight_reels_storage
        """
        derived = await self.derive_clip(request)

        if not request.create_highlight_clip:
            return derived

        if self.highlight_reels_storage is None:
            raise RuntimeError(
                "highlight_reels_storage is required to create persisted clips"
            )

        highlight_reel_id = request.highlight_reel_id
        if not highlight_reel_id:
            highlight_reel = await self._get_or_create_target_reel(request)
            highlight_reel_id = highlight_reel["id"]

        clip_payload = {
            "highlight_reel_id": highlight_reel_id,
            "account_id": request.account_id,
            "selected_text": request.selected_text,
            "source_url": request.source_url,
            "source_type": request.source_type,
            "video_start_time": derived.resolved_video_start_time,
            "video_end_time": derived.resolved_video_end_time,
            "context_before": self._extract_context_before(request),
            "context_after": self._extract_context_after(request),
            "source_metadata": derived.source_metadata,
        }

        created_clip = await self.highlight_reels_storage.add_clip(clip_payload)

        return CreateClipResponse(
            selected_text=derived.selected_text,
            resolved_video_start_time=derived.resolved_video_start_time,
            resolved_video_end_time=derived.resolved_video_end_time,
            timestamp_source=derived.timestamp_source,
            timestamp_precision=derived.timestamp_precision,
            source_metadata=derived.source_metadata,
            highlight_reel_id=highlight_reel_id,
            clip_id=created_clip["id"],
            confidence=derived.confidence,
            created=True,
        )

    async def _resolve_best_timestamps(
        self,
        request: CreateClipRequest,
        transcript_payload: Optional[dict],
    ) -> ClipTimestampResolution:
        """
        Resolve timestamps using the best available strategy.

        Priority
        --------
        1. exact/fuzzy word-level transcript matching
        2. utterance-level transcript matching
        3. selection-ratio approximation inside current clip bounds
        4. provided clip bounds fallback
        """
        if transcript_payload:
            resolution = await self._resolve_timestamps_from_transcript(
                request=request,
                transcript_payload=transcript_payload,
            )
            if self._is_valid_resolution(resolution):
                return resolution

        resolution = self._resolve_timestamps_from_selection_ratio(request)
        if self._is_valid_resolution(resolution):
            return resolution

        return self._resolve_timestamps_from_clip_fallback(request)

    async def _resolve_timestamps_from_transcript(
        self,
        request: CreateClipRequest,
        transcript_payload: dict,
    ) -> ClipTimestampResolution:
        """
        Attempt transcript-based timestamp extraction.

        Strategy
        --------
        1. try word-level timestamp extraction via WordTimestampService
        2. if that fails, fall back to utterance-level matching
        """
        try:
            word_result = self.word_timestamp_service.extract_timestamps(
                selected_text=request.selected_text,
                transcript=transcript_payload,
            )
            if word_result.get("success"):
                return ClipTimestampResolution(
                    resolved_video_start_time=word_result.get("start_time"),
                    resolved_video_end_time=word_result.get("end_time"),
                    timestamp_source="word-level",
                    timestamp_precision="high",
                    confidence=word_result.get("confidence"),
                )
        except Exception as exc:
            logger.warning(f"[ClipCreation] Word-level resolution failed: {exc}")

        return self._resolve_timestamps_from_utterance(
            request=request,
            transcript_payload=transcript_payload,
        )

    def _resolve_timestamps_from_utterance(
        self,
        request: CreateClipRequest,
        transcript_payload: dict,
    ) -> ClipTimestampResolution:
        """
        Fallback transcript strategy using utterance-level text matching.

        Matching rule
        -------------
        - find utterance whose text contains the selected text
        - or where selected text contains most of the utterance
        - return that utterance window
        """
        utterances = self._extract_utterances(transcript_payload)
        if not utterances:
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        selected_text_norm = self._normalize_text(request.selected_text)
        best_match: Optional[Tuple[dict, float]] = None

        for utterance in utterances:
            text = self._normalize_text(str(utterance.get("text") or ""))
            if not text:
                continue

            score = self._score_text_overlap(selected_text_norm, text)
            if best_match is None or score > best_match[1]:
                best_match = (utterance, score)

        if not best_match or best_match[1] < 0.45:
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=best_match[1] if best_match else 0.0,
            )

        utterance, score = best_match
        start_time = self._safe_float(
            utterance.get("start_time", utterance.get("start"))
        )
        end_time = self._safe_float(
            utterance.get("end_time", utterance.get("end"))
        )

        if start_time is None:
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=score,
            )

        if end_time is None or end_time < start_time:
            end_time = start_time + 2.0

        return ClipTimestampResolution(
            resolved_video_start_time=start_time,
            resolved_video_end_time=end_time,
            timestamp_source="utterance-level",
            timestamp_precision="medium",
            confidence=min(max(score, 0.0), 1.0),
        )

    def _resolve_timestamps_from_selection_ratio(
        self,
        request: CreateClipRequest,
    ) -> ClipTimestampResolution:
        """
        Approximate timestamps by mapping text-selection offsets into the provided
        clip window.

        This is only valid when all of the following are present:
        - selection_start
        - selection_end
        - full_text_length
        - video_start_time
        - video_end_time
        """
        if (
            request.selection_start is None
            or request.selection_end is None
            or request.full_text_length is None
            or request.full_text_length <= 0
            or request.video_start_time is None
            or request.video_end_time is None
            or request.video_end_time < request.video_start_time
        ):
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        clip_duration = request.video_end_time - request.video_start_time
        if clip_duration <= 0:
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        start_ratio = min(max(request.selection_start / request.full_text_length, 0.0), 1.0)
        end_ratio = min(max(request.selection_end / request.full_text_length, 0.0), 1.0)

        resolved_start = request.video_start_time + (clip_duration * start_ratio)
        resolved_end = request.video_start_time + (clip_duration * end_ratio)

        buffer_seconds = 1.0
        resolved_start = max(request.video_start_time, resolved_start - buffer_seconds)
        resolved_end = min(request.video_end_time, resolved_end + buffer_seconds)

        if resolved_end - resolved_start < 2.0:
            midpoint = (resolved_start + resolved_end) / 2.0
            resolved_start = max(request.video_start_time, midpoint - 1.0)
            resolved_end = min(request.video_end_time, midpoint + 1.0)

        return ClipTimestampResolution(
            resolved_video_start_time=resolved_start,
            resolved_video_end_time=resolved_end,
            timestamp_source="selection-ratio",
            timestamp_precision="medium",
            confidence=0.55,
        )

    def _resolve_timestamps_from_clip_fallback(
        self,
        request: CreateClipRequest,
    ) -> ClipTimestampResolution:
        """
        Final fallback: use provided clip bounds as-is.
        """
        if request.video_start_time is not None and request.video_end_time is not None:
            return ClipTimestampResolution(
                resolved_video_start_time=request.video_start_time,
                resolved_video_end_time=request.video_end_time,
                timestamp_source="clip-fallback",
                timestamp_precision="low",
                confidence=0.35,
            )

        return ClipTimestampResolution(
            timestamp_source="unknown",
            timestamp_precision="unknown",
            confidence=0.0,
        )

    async def _fetch_transcript_payload(
        self,
        request: CreateClipRequest,
    ) -> Optional[dict]:
        """
        Fetch transcript payload using transcript storage if available.

        Current lookup contract
        -----------------------
        - requires request.response_id
        - requires transcript_storage to implement get_transcript_by_response_id(...)
        """
        if not request.response_id or self.transcript_storage is None:
            return None

        if not hasattr(self.transcript_storage, "get_transcript_by_response_id"):
            logger.warning(
                "[ClipCreation] transcript_storage does not implement get_transcript_by_response_id"
            )
            return None

        try:
            return await self.transcript_storage.get_transcript_by_response_id(
                request.response_id
            )
        except Exception as exc:
            logger.warning(
                f"[ClipCreation] Failed to fetch transcript for response_id={request.response_id}: {exc}"
            )
            return None

    async def _get_or_create_target_reel(self, request: CreateClipRequest) -> Dict[str, Any]:
        """
        Resolve the target highlight reel for persistence.

        Expected storage contract
        -------------------------
        highlight_reels_storage.get_or_create_reel(
            account_id=...,
            study_id=...,
            conversation_id=...,
            reel_name=...,
            reel_description=...,
        )
        """
        if not hasattr(self.highlight_reels_storage, "get_or_create_reel"):
            raise RuntimeError(
                "highlight_reels_storage must implement get_or_create_reel(...)"
            )

        return await self.highlight_reels_storage.get_or_create_reel(
            account_id=request.account_id,
            study_id=request.study_id,
            conversation_id=request.conversation_id,
            reel_name=request.reel_name or "My Highlight Reel",
            reel_description=request.reel_description,
        )

    def _build_response_metadata(
        self,
        request: CreateClipRequest,
        transcript_payload: Optional[dict],
        resolution: ClipTimestampResolution,
    ) -> Dict[str, Any]:
        """
        Build normalized metadata returned with the resolved clip.
        """
        metadata = dict(request.source_metadata.model_dump())
        metadata["response_id"] = request.response_id or metadata.get("response_id")
        metadata["selection_start"] = request.selection_start
        metadata["selection_end"] = request.selection_end
        metadata["full_text_length"] = request.full_text_length
        metadata["timestamp_source"] = resolution.timestamp_source
        metadata["timestamp_precision"] = resolution.timestamp_precision

        if request.video_start_time is not None:
            metadata["original_video_start"] = request.video_start_time
        if request.video_end_time is not None:
            metadata["original_video_end"] = request.video_end_time

        if transcript_payload is not None:
            metadata["transcript_available"] = True
            metadata["transcript_shape"] = self._detect_transcript_shape(transcript_payload)
        else:
            metadata["transcript_available"] = False

        return metadata

    def _extract_context_before(self, request: CreateClipRequest) -> Optional[str]:
        """
        Optional hook for future expansion.

        Current request schema does not carry full text, so this returns any
        precomputed value from metadata if present.
        """
        value = request.source_metadata.model_dump().get("context_before")
        return str(value).strip() if value else None

    def _extract_context_after(self, request: CreateClipRequest) -> Optional[str]:
        value = request.source_metadata.model_dump().get("context_after")
        return str(value).strip() if value else None

    def _extract_utterances(self, transcript_payload: dict) -> List[dict]:
        """
        Normalize multiple transcript shapes into a simple utterance list.
        """
        if not transcript_payload:
            return []

        if isinstance(transcript_payload.get("utterances"), list):
            return transcript_payload["utterances"]

        body = transcript_payload.get("body")
        if isinstance(body, dict):
            payload = body.get("payload")
            if isinstance(payload, dict):
                transcription = payload.get("transcription")
                if isinstance(transcription, dict):
                    utterances = transcription.get("utterances")
                    if isinstance(utterances, list):
                        return utterances

        messages = transcript_payload.get("messages")
        if isinstance(messages, list):
            normalized_messages = []
            for message in messages:
                if not isinstance(message, dict):
                    continue
                normalized_messages.append(
                    {
                        "text": message.get("text") or message.get("content"),
                        "start_time": message.get("timestamp"),
                        "end_time": message.get("timestamp"),
                        "speaker": message.get("speaker"),
                    }
                )
            return normalized_messages

        return []

    def _detect_transcript_shape(self, transcript_payload: dict) -> str:
        if isinstance(transcript_payload.get("utterances"), list):
            return "utterances"
        body = transcript_payload.get("body")
        if isinstance(body, dict):
            payload = body.get("payload")
            if isinstance(payload, dict):
                transcription = payload.get("transcription")
                if isinstance(transcription, dict) and isinstance(
                    transcription.get("utterances"), list
                ):
                    return "gladia-body-payload-transcription"
        if isinstance(transcript_payload.get("messages"), list):
            return "chat-messages"
        return "unknown"

    def _is_valid_resolution(self, resolution: ClipTimestampResolution) -> bool:
        return (
            resolution.resolved_video_start_time is not None
            and resolution.resolved_video_end_time is not None
            and resolution.resolved_video_end_time >= resolution.resolved_video_start_time
        )

    def _normalize_text(self, text: str) -> str:
        return " ".join((text or "").strip().lower().split())

    def _score_text_overlap(self, selected_text: str, candidate_text: str) -> float:
        if not selected_text or not candidate_text:
            return 0.0

        if selected_text in candidate_text:
            return min(1.0, len(selected_text) / max(len(candidate_text), 1))

        if candidate_text in selected_text:
            return min(0.95, len(candidate_text) / max(len(selected_text), 1))

        selected_words = set(selected_text.split())
        candidate_words = set(candidate_text.split())
        if not selected_words or not candidate_words:
            return 0.0

        overlap = len(selected_words & candidate_words)
        union = len(selected_words | candidate_words)
        return overlap / union if union > 0 else 0.0

    def _safe_float(self, value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None