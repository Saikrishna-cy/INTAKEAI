from __future__ import annotations

import inspect
import logging
from typing import Any, Dict, List, Optional, Tuple

from convo_backend.api.schemas.clips import (
    ClipTimestampResolution,
    CreateClipRequest,
    CreateClipResponse,
)
from convo_backend.services.word_timestamp_service import WordTimestampService

logger = logging.getLogger("convo-clip-creation-service")

_MIN_CLIP_DURATION_SECONDS = 2.0
_EXPLICIT_BOUNDS_BUFFER_SECONDS = 1.0
_PLAYBACK_FALLBACK_WINDOW_IDLE_SECONDS = 5.0
_PLAYBACK_FALLBACK_WINDOW_PLAYING_SECONDS = 3.0


class ClipCreationService:
    """
    Core service for research-assistant clip derivation and optional persistence.

    Responsibilities
    ----------------
    - inspect request/source metadata
    - fetch transcript/source context when available
    - derive best timestamps
    - preserve frontend parity fallback order
    - optionally persist the resolved clip into highlight reel storage

    Required fallback order
    -----------------------
    1. word timings
    2. explicit clip bounds ratio mapping
    3. full-text ratio approximation
    4. playback-context fallback

    Notes
    -----
    - transcript lookup is optional and injected
    - persistence is optional and injected
    - service is intentionally testable without real storage dependencies

    Multi-dataset compatibility
    ---------------------------
    This service now preserves richer Research Assistant citation metadata
    additively, including fields such as:
    - dataset_id
    - project_id
    - dataset_title
    - source_label
    - source_rank
    - retrieval_score

    The timestamp resolution flow is intentionally unchanged.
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

        Notes
        -----
        The persistence flow intentionally does not redesign existing behavior.
        It now preserves richer source metadata from Research Assistant citations
        so multi-dataset provenance is not lost when a clip is persisted.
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
            "study_id": request.study_id,
            "conversation_id": request.conversation_id,
            "selected_text": request.selected_text,
            "source_url": request.source_url,
            "source_type": request.source_type,
            "response_id": request.response_id,
            "video_start_time": derived.resolved_video_start_time,
            "video_end_time": derived.resolved_video_end_time,
            "context_before": self._extract_context_before(request),
            "context_after": self._extract_context_after(request),
            "selection_start": request.selection_start,
            "selection_end": request.selection_end,
            "full_text_length": request.full_text_length,
            # Preserve the richer normalized metadata exactly as returned by
            # derive_clip() so downstream replay / UI / audit flows receive the
            # same grounded source facts.
            "source_metadata": derived.source_metadata,
        }

        created_clip = await self._add_clip_to_reel(
            reel_id=highlight_reel_id,
            clip_payload=clip_payload,
        )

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
        Resolve timestamps using the required parity order.

        Order
        -----
        1. transcript word timings / transcript utterance fallback
        2. explicit clip bounds ratio mapping
        3. full-text ratio approximation
        4. playback-context fallback
        """
        if transcript_payload:
            transcript_resolution = await self._resolve_timestamps_from_transcript(
                request=request,
                transcript_payload=transcript_payload,
            )
            if self._is_valid_resolution(transcript_resolution):
                return transcript_resolution

        explicit_bounds_resolution = self._resolve_timestamps_from_explicit_clip_bounds(
            request
        )
        if self._is_valid_resolution(explicit_bounds_resolution):
            return explicit_bounds_resolution

        full_text_ratio_resolution = self._resolve_timestamps_from_full_text_ratio(
            request
        )
        if self._is_valid_resolution(full_text_ratio_resolution):
            return full_text_ratio_resolution

        return self._resolve_timestamps_from_playback_context(request)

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
                start_time = self._safe_float(word_result.get("start_time"))
                end_time = self._safe_float(word_result.get("end_time"))

                # Preserve exact word timing behavior.
                # Do NOT widen to min duration here.
                return ClipTimestampResolution(
                    resolved_video_start_time=start_time,
                    resolved_video_end_time=end_time,
                    timestamp_source="word-level",
                    timestamp_precision="high",
                    confidence=word_result.get("confidence", 1.0),
                )
        except Exception as exc:
            logger.warning("[ClipCreation] Word-level resolution failed: %s", exc)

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
        - find best overlapping utterance
        - use utterance start/end when available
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
            end_time = start_time + _MIN_CLIP_DURATION_SECONDS

        start_time, end_time = self._ensure_min_duration(
            start_time=start_time,
            end_time=end_time,
        )

        return ClipTimestampResolution(
            resolved_video_start_time=start_time,
            resolved_video_end_time=end_time,
            timestamp_source="utterance-level",
            timestamp_precision="medium",
            confidence=min(max(score, 0.0), 1.0),
        )

    def _resolve_timestamps_from_explicit_clip_bounds(
        self,
        request: CreateClipRequest,
    ) -> ClipTimestampResolution:
        """
        Map the text selection into explicit clip bounds and add 1s buffer.

        This path preserves the current explicit-bounds behavior:
        - selection offsets mapped into provided clip window
        - +1s buffer both sides
        - min duration 2s
        """
        if not self._has_ratio_inputs(request):
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        if request.video_start_time is None or request.video_end_time is None:
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        if request.video_end_time <= request.video_start_time:
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        clip_duration = request.video_end_time - request.video_start_time
        start_ratio, end_ratio = self._compute_selection_ratios(request)

        resolved_start = request.video_start_time + (clip_duration * start_ratio)
        resolved_end = request.video_start_time + (clip_duration * end_ratio)

        resolved_start -= _EXPLICIT_BOUNDS_BUFFER_SECONDS
        resolved_end += _EXPLICIT_BOUNDS_BUFFER_SECONDS

        resolved_start = max(request.video_start_time, resolved_start)
        resolved_end = min(request.video_end_time, resolved_end)

        resolved_start, resolved_end = self._ensure_min_duration(
            start_time=resolved_start,
            end_time=resolved_end,
            min_duration=_MIN_CLIP_DURATION_SECONDS,
            lower_bound=request.video_start_time,
            upper_bound=request.video_end_time,
        )

        return ClipTimestampResolution(
            resolved_video_start_time=resolved_start,
            resolved_video_end_time=resolved_end,
            timestamp_source="selection-ratio",
            timestamp_precision="medium",
            confidence=0.6,
        )

    def _resolve_timestamps_from_full_text_ratio(
        self,
        request: CreateClipRequest,
    ) -> ClipTimestampResolution:
        """
        Approximate timestamps by mapping selection offsets across the full text.

        This is intentionally distinct from explicit clip-bounds mapping.
        It applies when the request supplies full-text ratio information and
        source metadata supplies a broader video window.
        """
        if not self._has_ratio_inputs(request):
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        metadata = request.source_metadata.model_dump()

        full_video_start = self._safe_float(
            metadata.get("full_video_start_time", metadata.get("video_start_time"))
        )
        full_video_end = self._safe_float(
            metadata.get("full_video_end_time", metadata.get("video_end_time"))
        )

        if (
            full_video_start is None
            or full_video_end is None
            or full_video_end <= full_video_start
        ):
            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        duration = full_video_end - full_video_start
        start_ratio, end_ratio = self._compute_selection_ratios(request)

        resolved_start = full_video_start + (duration * start_ratio)
        resolved_end = full_video_start + (duration * end_ratio)

        resolved_start, resolved_end = self._ensure_min_duration(
            start_time=resolved_start,
            end_time=resolved_end,
            min_duration=_MIN_CLIP_DURATION_SECONDS,
            lower_bound=full_video_start,
            upper_bound=full_video_end,
        )

        return ClipTimestampResolution(
            resolved_video_start_time=resolved_start,
            resolved_video_end_time=resolved_end,
            timestamp_source="selection-ratio",
            timestamp_precision="low",
            confidence=0.5,
        )

    def _resolve_timestamps_from_playback_context(
        self,
        request: CreateClipRequest,
    ) -> ClipTimestampResolution:
        """
        Final fallback based on current playback context.

        Rules
        -----
        - if actively playing: +/- 3s
        - otherwise: +/- 5s
        - min duration 2s
        """
        metadata = request.source_metadata.model_dump()

        playback_position = self._safe_float(
            metadata.get("current_playback_time", metadata.get("playback_position"))
        )
        is_playing = bool(metadata.get("is_playing", False))

        if playback_position is None:
            if request.video_start_time is not None and request.video_end_time is not None:
                start_time, end_time = self._ensure_min_duration(
                    start_time=request.video_start_time,
                    end_time=request.video_end_time,
                    min_duration=_MIN_CLIP_DURATION_SECONDS,
                )
                return ClipTimestampResolution(
                    resolved_video_start_time=start_time,
                    resolved_video_end_time=end_time,
                    timestamp_source="clip-fallback",
                    timestamp_precision="low",
                    confidence=0.35,
                )

            return ClipTimestampResolution(
                timestamp_source="unknown",
                timestamp_precision="unknown",
                confidence=0.0,
            )

        window = (
            _PLAYBACK_FALLBACK_WINDOW_PLAYING_SECONDS
            if is_playing
            else _PLAYBACK_FALLBACK_WINDOW_IDLE_SECONDS
        )

        lower_bound = self._safe_float(metadata.get("full_video_start_time"))
        upper_bound = self._safe_float(metadata.get("full_video_end_time"))

        start_time = playback_position - window
        end_time = playback_position + window

        if lower_bound is not None:
            start_time = max(lower_bound, start_time)
        if upper_bound is not None:
            end_time = min(upper_bound, end_time)

        start_time, end_time = self._ensure_min_duration(
            start_time=start_time,
            end_time=end_time,
            min_duration=_MIN_CLIP_DURATION_SECONDS,
            lower_bound=lower_bound,
            upper_bound=upper_bound,
        )

        return ClipTimestampResolution(
            resolved_video_start_time=start_time,
            resolved_video_end_time=end_time,
            timestamp_source="video-context",
            timestamp_precision="low",
            confidence=0.4,
        )

    async def _fetch_transcript_payload(
        self,
        request: CreateClipRequest,
    ) -> Optional[dict]:
        """
        Fetch transcript payload using transcript storage if available.

        Multi-dataset note
        ------------------
        Research Assistant citations may come from many datasets/studies, but
        transcript resolution here should continue to work as long as a valid
        response_id is supplied. This method remains response-centric by design.

        Supported lookup contracts
        --------------------------
        Preferred:
            get_transcript_by_response_id(response_id)

        Optional compatible contract:
            get_transcript_by_response_id(response_id, study_id=...)

        Important safety behavior
        -------------------------
        We do NOT use a broad try/except TypeError fallback here anymore,
        because that could hide real bugs raised inside the storage method.

        Instead, we inspect the callable signature first and only pass study_id
        when the storage adapter explicitly appears to support it.
        """
        if not request.response_id or self.transcript_storage is None:
            return None

        if not hasattr(self.transcript_storage, "get_transcript_by_response_id"):
            logger.warning(
                "[ClipCreation] transcript_storage does not implement get_transcript_by_response_id"
            )
            return None

        try:
            getter = self.transcript_storage.get_transcript_by_response_id

            if self._transcript_lookup_supports_study_id(getter):
                return await getter(request.response_id, study_id=request.study_id)

            return await getter(request.response_id)
        except Exception as exc:
            logger.warning(
                "[ClipCreation] Failed to fetch transcript for response_id=%s: %s",
                request.response_id,
                exc,
            )
            return None

    async def _get_or_create_target_reel(self, request: CreateClipRequest) -> Dict[str, Any]:
        """
        Resolve the target highlight reel for persistence.

        Supported storage contracts
        ---------------------------
        Preferred:
            get_or_create_reel(...)

        Backward-compatible fallback:
            list_reels(...)
            create_reel(...)

        Notes
        -----
        This flow preserves current behavior. It also remains tolerant of richer
        multi-dataset metadata carried in request.source_metadata, but the reel
        scope itself is still defined by the existing request-level fields.
        """
        storage = self.highlight_reels_storage
        if storage is None:
            raise RuntimeError("highlight_reels_storage is required")

        actor_user_id = self._extract_actor_user_id(request)

        if hasattr(storage, "get_or_create_reel"):
            return await storage.get_or_create_reel(
                account_id=request.account_id,
                study_id=request.study_id,
                conversation_id=request.conversation_id,
                user_id=actor_user_id,
                reel_name=request.reel_name or "My Highlight Reel",
                reel_description=request.reel_description,
            )

        if hasattr(storage, "list_reels") and hasattr(storage, "create_reel"):
            existing = await storage.list_reels(
                account_id=request.account_id,
                study_id=request.study_id,
                created_by=actor_user_id,
            )
            if existing:
                return existing[0]

            payload = {
                "account_id": request.account_id,
                "study_id": request.study_id,
                "conversation_id": request.conversation_id,
                "user_id": actor_user_id,
                "name": request.reel_name or "My Highlight Reel",
                "description": request.reel_description,
            }
            return await storage.create_reel(payload)

        raise RuntimeError(
            "highlight_reels_storage must implement either get_or_create_reel(...) "
            "or list_reels(...) + create_reel(...)"
        )

    async def _add_clip_to_reel(
        self,
        reel_id: str,
        clip_payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Add a clip using either modern or legacy storage signatures.
        """
        storage = self.highlight_reels_storage
        if storage is None:
            raise RuntimeError("highlight_reels_storage is required")

        if hasattr(storage, "add_clip"):
            try:
                return await storage.add_clip(reel_id=reel_id, payload=clip_payload)
            except TypeError:
                return await storage.add_clip(clip_payload)

        raise RuntimeError("highlight_reels_storage must implement add_clip(...)")

    def _build_response_metadata(
        self,
        request: CreateClipRequest,
        transcript_payload: Optional[dict],
        resolution: ClipTimestampResolution,
    ) -> Dict[str, Any]:
        """
        Build normalized metadata returned with the resolved clip.

        Multi-dataset compatibility
        ---------------------------
        This method preserves richer Research Assistant source metadata additively.
        Any incoming fields already present in request.source_metadata are kept,
        and key normalized fields are stamped explicitly so downstream clip /
        playback / persistence consumers have stable access to them.
        """
        metadata = dict(request.source_metadata.model_dump())

        # Core existing normalized fields.
        metadata["response_id"] = request.response_id or metadata.get("response_id")
        metadata["selection_start"] = request.selection_start
        metadata["selection_end"] = request.selection_end
        metadata["full_text_length"] = request.full_text_length
        metadata["timestamp_source"] = resolution.timestamp_source
        metadata["timestamp_precision"] = resolution.timestamp_precision
        metadata["selected_text"] = request.selected_text
        metadata["context_before"] = self._extract_context_before(request)
        metadata["context_after"] = self._extract_context_after(request)

        if request.video_start_time is not None:
            metadata["original_video_start"] = request.video_start_time
        if request.video_end_time is not None:
            metadata["original_video_end"] = request.video_end_time

        # Preserve/normalize richer multi-dataset citation fields.
        metadata["dataset_id"] = metadata.get("dataset_id")
        metadata["project_id"] = metadata.get("project_id")
        metadata["dataset_title"] = metadata.get(
            "dataset_title",
            metadata.get("study_title"),
        )
        metadata["source_label"] = metadata.get("source_label")
        metadata["source_rank"] = metadata.get("source_rank")
        metadata["retrieval_score"] = metadata.get(
            "retrieval_score",
            metadata.get("relevance_score"),
        )

        # Keep study_title aligned for older consumers while allowing the newer
        # dataset_title field to coexist.
        if metadata.get("study_title") is None and metadata.get("dataset_title") is not None:
            metadata["study_title"] = metadata.get("dataset_title")

        if transcript_payload is not None:
            metadata["transcript_available"] = True
            metadata["transcript_shape"] = self._detect_transcript_shape(transcript_payload)
        else:
            metadata["transcript_available"] = False

        return metadata

    def _extract_context_before(self, request: CreateClipRequest) -> Optional[str]:
        value = request.source_metadata.model_dump().get("context_before")
        return str(value).strip() if value else None

    def _extract_context_after(self, request: CreateClipRequest) -> Optional[str]:
        value = request.source_metadata.model_dump().get("context_after")
        return str(value).strip() if value else None

    def _extract_actor_user_id(self, request: CreateClipRequest) -> Optional[str]:
        metadata = request.source_metadata.model_dump()
        for key in ("user_id", "created_by", "owner_id", "actor_user_id"):
            value = metadata.get(key)
            if value:
                return str(value)
        return None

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

    def _has_ratio_inputs(self, request: CreateClipRequest) -> bool:
        return (
            request.selection_start is not None
            and request.selection_end is not None
            and request.full_text_length is not None
            and request.full_text_length > 0
        )

    def _compute_selection_ratios(
        self,
        request: CreateClipRequest,
    ) -> Tuple[float, float]:
        assert request.selection_start is not None
        assert request.selection_end is not None
        assert request.full_text_length is not None
        assert request.full_text_length > 0

        start_ratio = min(max(request.selection_start / request.full_text_length, 0.0), 1.0)
        end_ratio = min(max(request.selection_end / request.full_text_length, 0.0), 1.0)

        if end_ratio < start_ratio:
            start_ratio, end_ratio = end_ratio, start_ratio

        return start_ratio, end_ratio

    def _ensure_min_duration(
        self,
        start_time: float,
        end_time: float,
        min_duration: float = _MIN_CLIP_DURATION_SECONDS,
        lower_bound: Optional[float] = None,
        upper_bound: Optional[float] = None,
    ) -> Tuple[float, float]:
        """
        Enforce minimum clip duration while respecting optional bounds.
        """
        if end_time < start_time:
            end_time = start_time

        duration = end_time - start_time
        if duration >= min_duration:
            return start_time, end_time

        midpoint = (start_time + end_time) / 2.0
        half = min_duration / 2.0
        adjusted_start = midpoint - half
        adjusted_end = midpoint + half

        if lower_bound is not None and adjusted_start < lower_bound:
            shift = lower_bound - adjusted_start
            adjusted_start += shift
            adjusted_end += shift

        if upper_bound is not None and adjusted_end > upper_bound:
            shift = adjusted_end - upper_bound
            adjusted_start -= shift
            adjusted_end -= shift

        if lower_bound is not None:
            adjusted_start = max(lower_bound, adjusted_start)
        if upper_bound is not None:
            adjusted_end = min(upper_bound, adjusted_end)

        if adjusted_end - adjusted_start < min_duration:
            if lower_bound is not None and upper_bound is not None:
                available = upper_bound - lower_bound
                if available <= 0:
                    return start_time, end_time
                if available < min_duration:
                    return lower_bound, upper_bound

            if adjusted_end <= adjusted_start:
                adjusted_end = adjusted_start + min_duration

        return adjusted_start, adjusted_end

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

    def _transcript_lookup_supports_study_id(self, getter: Any) -> bool:
        """
        Return True if the transcript lookup callable appears to accept a
        `study_id` keyword argument.

        This avoids using a broad TypeError fallback, which could incorrectly
        treat a real bug inside the lookup implementation as a harmless
        signature mismatch.
        """
        try:
            signature = inspect.signature(getter)
        except (TypeError, ValueError):
            return False

        for parameter in signature.parameters.values():
            if parameter.kind == inspect.Parameter.VAR_KEYWORD:
                return True
            if parameter.name == "study_id":
                return True

        return False
