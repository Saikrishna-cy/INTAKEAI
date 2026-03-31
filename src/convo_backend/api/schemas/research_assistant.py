from __future__ import annotations

"""
Schemas for the account-level Research Assistant API.

This module defines the request/response contracts for multi-dataset querying.
The design is intentionally additive and permissive enough to support:
- single-dataset parity with the current study-level experience
- multi-dataset synthesis across studies/projects
- citation payloads that remain compatible with existing playback / clip flows

Important MVP contract note
---------------------------
In the current backend implementation, `dataset_ids` are still study-backed
selectors. That means callers should currently pass IDs that resolve against
`studies.id`.

The API intentionally keeps the name `dataset_ids` because:
- it matches the product/UI direction,
- it avoids hard-coding study-only semantics into higher layers,
- and it allows a future dataset abstraction without breaking the external
  transport shape.

Until a separate dataset entity or mapping layer exists, `dataset_id` and
`study_id` will usually be the same in backend-normalized payloads.
"""

from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


_MIN_TOP_K_PER_DATASET = 1
_MAX_TOP_K_PER_DATASET = 25

_MIN_MAX_TOTAL_SOURCES = 1
_MAX_MAX_TOTAL_SOURCES = 100


class ResearchAssistantQueryRequest(BaseModel):
    """
    Request contract for querying the account-level Research Assistant.

    Fields
    ------
    account_id:
        Account/workspace owner of the query scope. The service layer must still
        validate that the caller is allowed to access this account.
    dataset_ids:
        One or more selected datasets to include in the query scope.

        Current MVP behavior:
        these selectors are resolved against studies.id.

        Future behavior:
        these may become true dataset IDs once a dedicated dataset abstraction
        exists in storage.
    message:
        The user question to answer from the selected datasets.
    conversation_id:
        Optional conversation/thread identifier.
    top_k_per_dataset:
        Retrieval fan-out budget per selected dataset.
    max_total_sources:
        Global cap on merged sources included downstream after retrieval/merge.
    """

    account_id: str = Field(..., min_length=1)
    dataset_ids: list[str] = Field(
        ...,
        min_length=1,
        description=(
            "Explicit list of dataset selectors for this query scope. "
            "Current MVP behavior resolves these against studies.id."
        ),
    )
    message: str = Field(..., min_length=1)
    conversation_id: Optional[str] = Field(
        default=None,
        min_length=1,
        description="Optional frontend conversation/thread identifier.",
    )
    top_k_per_dataset: int = Field(
        default=5,
        ge=_MIN_TOP_K_PER_DATASET,
        le=_MAX_TOP_K_PER_DATASET,
    )
    max_total_sources: int = Field(
        default=12,
        ge=_MIN_MAX_TOTAL_SOURCES,
        le=_MAX_MAX_TOTAL_SOURCES,
    )

    @field_validator("account_id", "conversation_id", mode="before")
    @classmethod
    def _strip_optional_strings(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            trimmed = value.strip()
            return trimmed or None
        return value

    @field_validator("message", mode="before")
    @classmethod
    def _normalize_message(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise TypeError("message must be a string")
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("message must not be empty")
        return trimmed

    @field_validator("dataset_ids", mode="before")
    @classmethod
    def _normalize_dataset_ids(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            raise TypeError("dataset_ids must be a list of strings")

        normalized: list[str] = []
        seen: set[str] = set()

        for item in value:
            if item is None:
                continue
            if not isinstance(item, str):
                raise TypeError("dataset_ids must contain only strings")

            dataset_id = item.strip()
            if not dataset_id:
                continue

            if dataset_id not in seen:
                normalized.append(dataset_id)
                seen.add(dataset_id)

        if not normalized:
            raise ValueError("at least one non-empty dataset_id is required")

        return normalized

    @model_validator(mode="after")
    def _validate_limits(self) -> "ResearchAssistantQueryRequest":
        if self.max_total_sources < 1:
            raise ValueError("max_total_sources must be at least 1")

        if self.top_k_per_dataset < 1:
            raise ValueError("top_k_per_dataset must be at least 1")

        return self


class ResearchAssistantCitation(BaseModel):
    """
    Citation returned alongside a synthesized Research Assistant answer.

    This schema is intentionally compatible with the broader playback / clip
    flow. Even if the frontend renders citations differently, the backend should
    preserve enough source facts to support later actions such as:
    - opening the correct source
    - loading a video
    - deriving a clip from selected text
    - tracing provenance across datasets/studies/projects

    Current MVP note
    ----------------
    dataset_id is currently usually study-backed, but remains a separate field
    so the citation contract stays stable when a true dataset abstraction is
    introduced later.
    """

    citation_id: int = Field(..., ge=0)
    dataset_id: str = Field(..., min_length=1)
    study_id: str = Field(..., min_length=1)
    project_id: Optional[str] = Field(default=None, min_length=1)
    response_id: Optional[str] = Field(default=None, min_length=1)

    quote: str = Field(..., min_length=1)
    source_type: str = Field(..., min_length=1)
    source_url: Optional[str] = Field(default=None, max_length=2000)

    video_start_time: Optional[float] = Field(default=None, ge=0.0)
    video_end_time: Optional[float] = Field(default=None, ge=0.0)

    source_metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Flexible source facts preserved for playback/citation workflows.",
    )

    @field_validator(
        "dataset_id",
        "study_id",
        "project_id",
        "response_id",
        "quote",
        "source_type",
        "source_url",
        mode="before",
    )
    @classmethod
    def _trim_strings(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            trimmed = value.strip()
            return trimmed or None
        return value

    @field_validator("quote")
    @classmethod
    def _quote_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("quote must not be empty")
        return value

    @field_validator("source_metadata", mode="before")
    @classmethod
    def _normalize_source_metadata(cls, value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise TypeError("source_metadata must be a dictionary")
        return value

    @model_validator(mode="after")
    def _validate_video_range(self) -> "ResearchAssistantCitation":
        if (
            self.video_start_time is not None
            and self.video_end_time is not None
            and self.video_end_time < self.video_start_time
        ):
            raise ValueError(
                "video_end_time must be greater than or equal to video_start_time"
            )
        return self


class ResearchAssistantDatasetSummary(BaseModel):
    """
    Summary of one dataset in the resolved assistant scope.

    Current MVP note
    ----------------
    dataset_id is currently usually equal to study_id because selectors are
    still resolved against studies.id.
    """

    dataset_id: str = Field(..., min_length=1)
    study_id: str = Field(..., min_length=1)
    title: Optional[str] = Field(default=None, min_length=1)
    accessible: bool = True

    @field_validator("dataset_id", "study_id", "title", mode="before")
    @classmethod
    def _trim_summary_strings(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            trimmed = value.strip()
            return trimmed or None
        return value


class ResearchAssistantQueryResponse(BaseModel):
    """
    Response contract returned by the account-level Research Assistant.

    Fields
    ------
    answer:
        The final synthesized answer text.
    citations:
        Grounded source references for the answer.
    selected_dataset_count:
        Number of datasets originally requested by the client.
    resolved_dataset_count:
        Number of datasets actually used after normalization/permission checks.
    warnings:
        Non-fatal warnings, e.g. inaccessible datasets removed from scope.
    datasets:
        Dataset summaries describing the resolved scope.
    """

    answer: str = Field(..., min_length=1)
    citations: list[ResearchAssistantCitation] = Field(default_factory=list)
    selected_dataset_count: int = Field(..., ge=0)
    resolved_dataset_count: int = Field(..., ge=0)
    warnings: list[str] = Field(default_factory=list)
    datasets: list[ResearchAssistantDatasetSummary] = Field(default_factory=list)

    @field_validator("answer", mode="before")
    @classmethod
    def _normalize_answer(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise TypeError("answer must be a string")
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("answer must not be empty")
        return trimmed

    @field_validator("warnings", mode="before")
    @classmethod
    def _normalize_warnings(cls, value: Any) -> list[str]:
        if value is None:
            return []

        if not isinstance(value, list):
            raise TypeError("warnings must be a list of strings")

        normalized: list[str] = []
        for item in value:
            if item is None:
                continue
            if not isinstance(item, str):
                raise TypeError("warnings must contain only strings")
            text = item.strip()
            if text:
                normalized.append(text)

        return normalized

    @model_validator(mode="after")
    def _validate_counts(self) -> "ResearchAssistantQueryResponse":
        if self.resolved_dataset_count > self.selected_dataset_count:
            raise ValueError(
                "resolved_dataset_count cannot exceed selected_dataset_count"
            )
        return self
