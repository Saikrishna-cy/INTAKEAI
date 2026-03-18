from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


SourceType = Literal["video", "transcript", "analysis", "quote"]


class ClipOrderItem(BaseModel):
    clip_id: str = Field(..., min_length=1)
    order_index: int = Field(..., ge=0)


class CreateHighlightReelRequest(BaseModel):
    account_id: str = Field(..., min_length=1)
    user_id: str = Field(..., min_length=1)
    name: str = Field(default="My Highlight Reel", min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=1000)
    study_id: Optional[str] = Field(default=None, min_length=1)
    conversation_id: Optional[str] = Field(default=None, min_length=1)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("name must be a non-empty string")
        return normalized


class UpdateHighlightReelRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=1000)
    study_id: Optional[str] = Field(default=None, min_length=1)
    conversation_id: Optional[str] = Field(default=None, min_length=1)
    clip_orders: Optional[List[ClipOrderItem]] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        normalized = value.strip()
        if not normalized:
            raise ValueError("name must be a non-empty string")
        return normalized

    @model_validator(mode="after")
    def validate_not_empty(self) -> "UpdateHighlightReelRequest":
        if (
            self.name is None
            and self.description is None
            and self.study_id is None
            and self.conversation_id is None
            and not self.clip_orders
        ):
            raise ValueError(
                "at least one field must be provided: name, description, study_id, conversation_id, or clip_orders"
            )
        return self


class CreateHighlightClipRequest(BaseModel):
    account_id: str = Field(..., min_length=1)
    selected_text: str = Field(..., min_length=1)
    source_url: Optional[str] = Field(default=None, max_length=2000)
    source_type: Optional[SourceType] = None
    video_start_time: Optional[float] = Field(default=None, ge=0)
    video_end_time: Optional[float] = Field(default=None, ge=0)
    context_before: Optional[str] = None
    context_after: Optional[str] = None
    source_metadata: Dict[str, Any] = Field(default_factory=dict)
    order_index: Optional[int] = Field(default=None, ge=0)

    @field_validator("selected_text")
    @classmethod
    def validate_selected_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("selected_text must be a non-empty string")
        return normalized

    @model_validator(mode="after")
    def validate_video_range(self) -> "CreateHighlightClipRequest":
        if (
            self.video_start_time is not None
            and self.video_end_time is not None
            and self.video_end_time < self.video_start_time
        ):
            raise ValueError("video_end_time must be greater than or equal to video_start_time")
        return self


class UpdateHighlightClipRequest(BaseModel):
    selected_text: Optional[str] = Field(default=None, min_length=1)
    source_url: Optional[str] = Field(default=None, max_length=2000)
    source_type: Optional[SourceType] = None
    video_start_time: Optional[float] = Field(default=None, ge=0)
    video_end_time: Optional[float] = Field(default=None, ge=0)
    context_before: Optional[str] = None
    context_after: Optional[str] = None
    source_metadata: Optional[Dict[str, Any]] = None
    order_index: Optional[int] = Field(default=None, ge=0)

    @field_validator("selected_text")
    @classmethod
    def validate_selected_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        normalized = value.strip()
        if not normalized:
            raise ValueError("selected_text must be a non-empty string")
        return normalized

    @model_validator(mode="after")
    def validate_payload(self) -> "UpdateHighlightClipRequest":
        if (
            self.selected_text is None
            and self.source_url is None
            and self.source_type is None
            and self.video_start_time is None
            and self.video_end_time is None
            and self.context_before is None
            and self.context_after is None
            and self.source_metadata is None
            and self.order_index is None
        ):
            raise ValueError("at least one clip field must be provided")

        if (
            self.video_start_time is not None
            and self.video_end_time is not None
            and self.video_end_time < self.video_start_time
        ):
            raise ValueError("video_end_time must be greater than or equal to video_start_time")

        return self


class ReorderClipsRequest(BaseModel):
    clip_orders: List[ClipOrderItem] = Field(..., min_length=1)