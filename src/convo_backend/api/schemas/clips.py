from __future__ import annotations

from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


ClipSourceType = Literal["video", "transcript", "analysis", "quote", "text"]

TimestampSourceType = Literal[
    "word-level",
    "utterance-level",
    "selection-ratio",
    "explicit-clip-bounds",
    "full-text-ratio",
    "video-context",
    "playback-context",
    "clip-fallback",
    "unknown",
]

TimestampPrecisionType = Literal["high", "medium", "low", "unknown"]


class ClipSourceMetadata(BaseModel):
    """
    Flexible source metadata attached to a clip creation request/response.

    Why this model is intentionally broad
    -------------------------------------
    Frontend citation/source payloads can evolve over time, and the backend
    should preserve grounded source facts rather than reject them unnecessarily.

    This model already carried the strongest existing clip/playback-compatible
    fields used by the current backend flow. It is now extended additively to
    support multi-dataset Research Assistant citations without breaking older
    frontend payloads.

    Key compatibility goals
    -----------------------
    Preserve or accept metadata useful for:
    - citation rendering
    - click-to-video / click-to-source flows
    - /clips request construction
    - cross-dataset provenance
    - future debugging / traceability

    Important constraint
    --------------------
    This model should remain additive-only where possible. Existing fields and
    behaviors are preserved to avoid regressions.
    """

    # -------------------------------------------------------------------------
    # General / legacy source metadata
    # -------------------------------------------------------------------------
    participant_name: Optional[str] = None
    study_title: Optional[str] = None
    message_id: Optional[str] = None
    citation_id: Optional[int] = None
    extraction_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    extraction_method: Optional[str] = None
    relevance_score: Optional[float] = None

    # -------------------------------------------------------------------------
    # New additive Research Assistant multi-dataset provenance fields
    # -------------------------------------------------------------------------
    dataset_id: Optional[str] = None
    project_id: Optional[str] = None
    dataset_title: Optional[str] = None
    retrieval_score: Optional[float] = None
    source_label: Optional[str] = None
    source_rank: Optional[int] = Field(default=None, ge=1)

    # -------------------------------------------------------------------------
    # Clip / retrieval / selection metadata
    # -------------------------------------------------------------------------
    clip_type: Optional[str] = None
    query: Optional[str] = None
    utterance_index: Optional[int] = Field(default=None, ge=0)

    selection_start: Optional[int] = Field(default=None, ge=0)
    selection_end: Optional[int] = Field(default=None, ge=0)
    full_text_length: Optional[int] = Field(default=None, ge=0)

    response_id: Optional[str] = None
    has_word_timestamps: Optional[bool] = None
    timestamp_source: Optional[str] = None
    timestamp_precision: Optional[str] = None
    video_context_used: Optional[bool] = None

    current_video_time: Optional[float] = Field(default=None, ge=0.0)
    was_playing: Optional[bool] = None
    original_video_start: Optional[float] = Field(default=None, ge=0.0)
    original_video_end: Optional[float] = Field(default=None, ge=0.0)

    # -------------------------------------------------------------------------
    # Fields already used by the backend clip service/tests
    # -------------------------------------------------------------------------
    context_before: Optional[str] = None
    context_after: Optional[str] = None
    user_id: Optional[str] = None

    current_playback_time: Optional[float] = Field(default=None, ge=0.0)
    playback_position: Optional[float] = Field(default=None, ge=0.0)
    is_playing: Optional[bool] = None

    full_video_start_time: Optional[float] = Field(default=None, ge=0.0)
    full_video_end_time: Optional[float] = Field(default=None, ge=0.0)

    video_start_time: Optional[float] = Field(default=None, ge=0.0)
    video_end_time: Optional[float] = Field(default=None, ge=0.0)

    # Preserve unknown additive metadata from callers so the backend does not
    # silently strip useful source facts.
    model_config = {
        "extra": "allow",
    }


class ClipTimestampResolution(BaseModel):
    """
    Normalized timestamp resolution result.
    """

    resolved_video_start_time: Optional[float] = Field(default=None, ge=0.0)
    resolved_video_end_time: Optional[float] = Field(default=None, ge=0.0)
    timestamp_source: TimestampSourceType = "unknown"
    timestamp_precision: TimestampPrecisionType = "unknown"
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_time_order(self) -> "ClipTimestampResolution":
        if (
            self.resolved_video_start_time is not None
            and self.resolved_video_end_time is not None
            and self.resolved_video_end_time < self.resolved_video_start_time
        ):
            raise ValueError(
                "resolved_video_end_time must be greater than or equal to resolved_video_start_time"
            )
        return self


class CreateClipRequest(BaseModel):
    """
    Request contract from the web/API layer into backend clip derivation.

    Notes
    -----
    This request is intentionally compatible with both:
    - existing study-scoped clip creation
    - newer account-level / multi-dataset Research Assistant citation flows

    The core scope fields remain unchanged:
    - account_id
    - study_id
    - conversation_id

    Cross-dataset provenance should primarily travel through `source_metadata`
    so older clients are not broken by request-level shape changes.
    """

    account_id: str = Field(..., min_length=1)
    study_id: Optional[str] = None
    conversation_id: Optional[str] = None

    selected_text: str = Field(..., min_length=1, max_length=10000)
    source_url: Optional[str] = None
    source_type: Optional[ClipSourceType] = None
    response_id: Optional[str] = None

    selection_start: Optional[int] = Field(default=None, ge=0)
    selection_end: Optional[int] = Field(default=None, ge=0)
    full_text_length: Optional[int] = Field(default=None, ge=0)

    video_start_time: Optional[float] = Field(default=None, ge=0.0)
    video_end_time: Optional[float] = Field(default=None, ge=0.0)

    source_metadata: ClipSourceMetadata = Field(default_factory=ClipSourceMetadata)

    highlight_reel_id: Optional[str] = None
    create_highlight_clip: bool = False
    reel_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    reel_description: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("selected_text")
    @classmethod
    def validate_selected_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("selected_text cannot be empty")
        return cleaned

    @field_validator("source_url")
    @classmethod
    def normalize_source_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_selection_range(self) -> "CreateClipRequest":
        if self.selection_start is not None and self.selection_end is not None:
            if self.selection_end < self.selection_start:
                raise ValueError("selection_end must be greater than or equal to selection_start")

        if (
            self.full_text_length is not None
            and self.selection_end is not None
            and self.selection_end > self.full_text_length
        ):
            raise ValueError("selection_end cannot exceed full_text_length")

        return self

    @model_validator(mode="after")
    def validate_video_range(self) -> "CreateClipRequest":
        if self.video_start_time is not None and self.video_end_time is not None:
            if self.video_end_time < self.video_start_time:
                raise ValueError("video_end_time must be greater than or equal to video_start_time")
        return self


class CreateClipResponse(BaseModel):
    """
    Response contract returned by clip derivation/creation endpoint.
    """

    selected_text: str
    resolved_video_start_time: Optional[float] = Field(default=None, ge=0.0)
    resolved_video_end_time: Optional[float] = Field(default=None, ge=0.0)
    timestamp_source: TimestampSourceType = "unknown"
    timestamp_precision: TimestampPrecisionType = "unknown"
    source_metadata: Dict[str, Any] = Field(default_factory=dict)

    highlight_reel_id: Optional[str] = None
    clip_id: Optional[str] = None

    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    created: bool = False

    @model_validator(mode="after")
    def validate_time_order(self) -> "CreateClipResponse":
        if (
            self.resolved_video_start_time is not None
            and self.resolved_video_end_time is not None
            and self.resolved_video_end_time < self.resolved_video_start_time
        ):
            raise ValueError(
                "resolved_video_end_time must be greater than or equal to resolved_video_start_time"
            )
        return self