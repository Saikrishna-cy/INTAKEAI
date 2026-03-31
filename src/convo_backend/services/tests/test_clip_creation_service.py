from __future__ import annotations

import pytest

from convo_backend.api.schemas.clips import CreateClipRequest
from convo_backend.services.clip_creation_service import ClipCreationService


class FakeTranscriptStorage:
    """
    Minimal transcript storage test double.

    Notes
    -----
    This fake supports the current preferred contract:
        get_transcript_by_response_id(response_id)

    It also records calls so tests can verify that transcript lookup remains
    response_id-driven even when richer multi-dataset citation metadata is
    present in the clip request.
    """

    def __init__(self, payload=None, should_raise: bool = False):
        self.payload = payload
        self.should_raise = should_raise
        self.calls = []

    async def get_transcript_by_response_id(self, response_id: str):
        self.calls.append(response_id)
        if self.should_raise:
            raise RuntimeError("transcript fetch failed")
        return self.payload


class FakeHighlightReelsStorage:
    """
    Minimal highlight reel storage test double.

    The fake records all persistence calls so tests can verify:
    - reel resolution behavior
    - add_clip payload contents
    - preservation of richer citation/source metadata
    """

    def __init__(self):
        self.get_or_create_calls = []
        self.list_reels_calls = []
        self.create_reel_calls = []
        self.add_clip_calls = []

    async def get_or_create_reel(self, **kwargs):
        self.get_or_create_calls.append(kwargs)
        return {"id": "reel_001"}

    async def list_reels(self, **kwargs):
        self.list_reels_calls.append(kwargs)
        return []

    async def create_reel(self, payload):
        self.create_reel_calls.append(payload)
        return {"id": "reel_created"}

    async def add_clip(self, *args, **kwargs):
        self.add_clip_calls.append({"args": args, "kwargs": kwargs})
        return {"id": "clip_001"}


def _make_request(**overrides) -> CreateClipRequest:
    """
    Build a representative clip request.

    Important
    ---------
    source_metadata must be a plain dict (or actual ClipSourceMetadata model),
    not a dummy helper object, because CreateClipRequest validates it through
    Pydantic before the service is called.

    The base payload now includes optional Research Assistant-compatible fields
    only when a test explicitly supplies them through overrides, so legacy and
    new paths can both be exercised cleanly.
    """
    base = {
        "account_id": "account_001",
        "study_id": "study_001",
        "conversation_id": "conversation_001",
        "selected_text": "love this product",
        "source_url": "https://example.com/video.mp4",
        "source_type": "video",
        "response_id": "response_001",
        "selection_start": 10,
        "selection_end": 27,
        "full_text_length": 100,
        "video_start_time": 20.0,
        "video_end_time": 60.0,
        "source_metadata": {
            "context_before": "before text",
            "context_after": "after text",
            "user_id": "user_001",
            "full_video_start_time": 0.0,
            "full_video_end_time": 120.0,
        },
        "highlight_reel_id": None,
        "create_highlight_clip": False,
        "reel_name": None,
        "reel_description": None,
    }
    base.update(overrides)
    return CreateClipRequest(**base)


@pytest.mark.asyncio
async def test_derive_clip_prefers_transcript_word_timings() -> None:
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "I", "start": 10.0, "end": 10.1},
                    {"word": "love", "start": 10.1, "end": 10.4},
                    {"word": "this", "start": 10.4, "end": 10.6},
                    {"word": "product", "start": 10.6, "end": 11.0},
                ]
            }
        ]
    }

    service = ClipCreationService(
        transcript_storage=FakeTranscriptStorage(payload=transcript),
    )

    request = _make_request(selected_text="love this product")

    result = await service.derive_clip(request)

    assert result.timestamp_source == "word-level"
    assert result.timestamp_precision == "high"
    assert result.resolved_video_start_time == 10.1
    assert result.resolved_video_end_time == 11.0
    assert result.created is False
    assert result.confidence >= 0.8


@pytest.mark.asyncio
async def test_derive_clip_falls_back_to_utterance_level_when_word_match_fails() -> None:
    transcript = {
        "utterances": [
            {
                "text": "the booking experience was frustrating",
                "start_time": 30.0,
                "end_time": 35.0,
            }
        ]
    }

    service = ClipCreationService(
        transcript_storage=FakeTranscriptStorage(payload=transcript),
    )

    request = _make_request(selected_text="booking experience was frustrating")

    result = await service.derive_clip(request)

    assert result.timestamp_source == "utterance-level"
    assert result.timestamp_precision == "medium"
    assert result.resolved_video_start_time == 30.0
    assert result.resolved_video_end_time == 35.0


@pytest.mark.asyncio
async def test_derive_clip_uses_explicit_clip_bounds_ratio_mapping_with_buffer() -> None:
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(
        response_id=None,
        selection_start=25,
        selection_end=50,
        full_text_length=100,
        video_start_time=20.0,
        video_end_time=60.0,
    )

    result = await service.derive_clip(request)

    assert result.timestamp_source == "selection-ratio"
    assert result.timestamp_precision == "medium"
    assert result.resolved_video_start_time == 29.0
    assert result.resolved_video_end_time == 41.0


@pytest.mark.asyncio
async def test_derive_clip_uses_full_text_ratio_fallback_when_no_explicit_clip_bounds() -> None:
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(
        response_id=None,
        video_start_time=None,
        video_end_time=None,
        selection_start=10,
        selection_end=20,
        full_text_length=100,
        source_metadata={
            "full_video_start_time": 0.0,
            "full_video_end_time": 200.0,
            "context_before": "before text",
            "context_after": "after text",
        },
    )

    result = await service.derive_clip(request)

    assert result.timestamp_source == "selection-ratio"
    assert result.timestamp_precision == "low"
    assert result.resolved_video_start_time == 20.0
    assert result.resolved_video_end_time == 40.0


@pytest.mark.asyncio
async def test_derive_clip_uses_playback_context_fallback_when_playing() -> None:
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(
        response_id=None,
        video_start_time=None,
        video_end_time=None,
        selection_start=None,
        selection_end=None,
        full_text_length=None,
        source_metadata={
            "current_playback_time": 50.0,
            "is_playing": True,
            "full_video_start_time": 0.0,
            "full_video_end_time": 120.0,
        },
    )

    result = await service.derive_clip(request)

    assert result.timestamp_source == "video-context"
    assert result.timestamp_precision == "low"
    assert result.resolved_video_start_time == 47.0
    assert result.resolved_video_end_time == 53.0


@pytest.mark.asyncio
async def test_derive_clip_uses_playback_context_fallback_when_idle() -> None:
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(
        response_id=None,
        video_start_time=None,
        video_end_time=None,
        selection_start=None,
        selection_end=None,
        full_text_length=None,
        source_metadata={
            "current_playback_time": 50.0,
            "is_playing": False,
            "full_video_start_time": 0.0,
            "full_video_end_time": 120.0,
        },
    )

    result = await service.derive_clip(request)

    assert result.timestamp_source == "video-context"
    assert result.timestamp_precision == "low"
    assert result.resolved_video_start_time == 45.0
    assert result.resolved_video_end_time == 55.0


@pytest.mark.asyncio
async def test_derive_clip_enforces_min_duration_on_explicit_bounds_mapping() -> None:
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(
        response_id=None,
        selection_start=10,
        selection_end=10,
        full_text_length=100,
        video_start_time=20.0,
        video_end_time=60.0,
    )

    result = await service.derive_clip(request)

    assert result.timestamp_source == "selection-ratio"
    assert result.timestamp_precision == "medium"
    assert (result.resolved_video_end_time - result.resolved_video_start_time) >= 2.0


@pytest.mark.asyncio
async def test_create_clip_without_persistence_returns_derived_only() -> None:
    service = ClipCreationService(
        transcript_storage=FakeTranscriptStorage(payload=None),
        highlight_reels_storage=FakeHighlightReelsStorage(),
    )

    request = _make_request(create_highlight_clip=False)

    result = await service.create_clip(request)

    assert result.created is False
    assert result.clip_id is None
    assert result.highlight_reel_id is None


@pytest.mark.asyncio
async def test_create_clip_with_persistence_reuses_or_creates_reel_and_adds_clip() -> None:
    storage = FakeHighlightReelsStorage()
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "love", "start": 5.0, "end": 5.3},
                    {"word": "this", "start": 5.3, "end": 5.5},
                    {"word": "product", "start": 5.5, "end": 5.9},
                ]
            }
        ]
    }

    service = ClipCreationService(
        transcript_storage=FakeTranscriptStorage(payload=transcript),
        highlight_reels_storage=storage,
    )

    request = _make_request(
        create_highlight_clip=True,
        highlight_reel_id=None,
        selected_text="love this product",
    )

    result = await service.create_clip(request)

    assert result.created is True
    assert result.highlight_reel_id == "reel_001"
    assert result.clip_id == "clip_001"
    assert len(storage.get_or_create_calls) == 1
    assert len(storage.add_clip_calls) == 1

    add_call = storage.add_clip_calls[0]
    clip_payload = add_call["kwargs"]["payload"]
    assert clip_payload["selected_text"] == "love this product"
    assert clip_payload["context_before"] == "before text"
    assert clip_payload["context_after"] == "after text"
    assert clip_payload["selection_start"] == 10
    assert clip_payload["selection_end"] == 27
    assert clip_payload["response_id"] == "response_001"


@pytest.mark.asyncio
async def test_create_clip_with_existing_highlight_reel_skips_get_or_create() -> None:
    storage = FakeHighlightReelsStorage()
    service = ClipCreationService(
        transcript_storage=FakeTranscriptStorage(payload=None),
        highlight_reels_storage=storage,
    )

    request = _make_request(
        create_highlight_clip=True,
        highlight_reel_id="existing_reel_123",
        response_id=None,
        selection_start=None,
        selection_end=None,
        full_text_length=None,
        source_metadata={
            "current_playback_time": 10.0,
            "is_playing": False,
        },
    )

    result = await service.create_clip(request)

    assert result.created is True
    assert result.highlight_reel_id == "existing_reel_123"
    assert len(storage.get_or_create_calls) == 0
    assert len(storage.add_clip_calls) == 1


@pytest.mark.asyncio
async def test_create_clip_raises_when_persistence_requested_without_storage() -> None:
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(create_highlight_clip=True)

    with pytest.raises(RuntimeError, match="highlight_reels_storage is required"):
        await service.create_clip(request)


@pytest.mark.asyncio
async def test_derive_clip_returns_unknown_when_no_transcript_and_no_valid_fallback() -> None:
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(
        response_id=None,
        video_start_time=None,
        video_end_time=None,
        selection_start=None,
        selection_end=None,
        full_text_length=None,
        source_metadata={},
    )

    result = await service.derive_clip(request)

    assert result.timestamp_source == "unknown"
    assert result.timestamp_precision == "unknown"
    assert result.resolved_video_start_time is None
    assert result.resolved_video_end_time is None


@pytest.mark.asyncio
async def test_derive_clip_response_metadata_contains_persistence_fields() -> None:
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(
        response_id=None,
        video_start_time=None,
        video_end_time=None,
        selection_start=None,
        selection_end=None,
        full_text_length=None,
        source_metadata={
            "current_playback_time": 12.0,
            "is_playing": False,
            "context_before": "left context",
            "context_after": "right context",
        },
    )

    result = await service.derive_clip(request)

    metadata = result.source_metadata
    assert metadata["selected_text"] == request.selected_text
    assert metadata["context_before"] == "left context"
    assert metadata["context_after"] == "right context"
    assert "timestamp_source" in metadata
    assert "timestamp_precision" in metadata


@pytest.mark.asyncio
async def test_derive_clip_preserves_multi_dataset_metadata_in_output_metadata() -> None:
    """
    Richer Research Assistant citation metadata should survive normalization in
    derive_clip() so downstream /clips and playback consumers do not lose
    provenance across datasets/projects.
    """
    service = ClipCreationService(transcript_storage=FakeTranscriptStorage(payload=None))

    request = _make_request(
        response_id=None,
        video_start_time=None,
        video_end_time=None,
        selection_start=None,
        selection_end=None,
        full_text_length=None,
        source_metadata={
            "current_playback_time": 25.0,
            "is_playing": False,
            "context_before": "left context",
            "context_after": "right context",
            "dataset_id": "dataset_001",
            "project_id": "project_001",
            "dataset_title": "Checkout Interviews",
            "source_label": "Study: Checkout Interviews",
            "source_rank": 3,
            "retrieval_score": 0.91,
            "citation_id": 17,
        },
    )

    result = await service.derive_clip(request)

    metadata = result.source_metadata
    assert metadata["dataset_id"] == "dataset_001"
    assert metadata["project_id"] == "project_001"
    assert metadata["dataset_title"] == "Checkout Interviews"
    assert metadata["source_label"] == "Study: Checkout Interviews"
    assert metadata["source_rank"] == 3
    assert metadata["retrieval_score"] == 0.91
    assert metadata["citation_id"] == 17
    # Backward-compatible alignment for older consumers.
    assert metadata["study_title"] == "Checkout Interviews"


@pytest.mark.asyncio
async def test_create_clip_persistence_payload_includes_dataset_and_project_metadata() -> None:
    """
    When a clip is persisted, the richer multi-dataset source metadata should be
    carried into the persisted source_metadata payload unchanged.
    """
    storage = FakeHighlightReelsStorage()
    service = ClipCreationService(
        transcript_storage=FakeTranscriptStorage(payload=None),
        highlight_reels_storage=storage,
    )

    request = _make_request(
        create_highlight_clip=True,
        response_id=None,
        video_start_time=None,
        video_end_time=None,
        selection_start=None,
        selection_end=None,
        full_text_length=None,
        source_metadata={
            "current_playback_time": 40.0,
            "is_playing": True,
            "full_video_start_time": 0.0,
            "full_video_end_time": 120.0,
            "dataset_id": "dataset_777",
            "project_id": "project_888",
            "dataset_title": "Cross-Study Synthesis",
            "source_label": "Dataset 777",
            "source_rank": 1,
            "retrieval_score": 0.98,
            "citation_id": 4,
            "context_before": "before text",
            "context_after": "after text",
        },
    )

    result = await service.create_clip(request)

    assert result.created is True
    assert len(storage.add_clip_calls) == 1

    add_call = storage.add_clip_calls[0]
    clip_payload = add_call["kwargs"]["payload"]
    persisted_metadata = clip_payload["source_metadata"]

    assert persisted_metadata["dataset_id"] == "dataset_777"
    assert persisted_metadata["project_id"] == "project_888"
    assert persisted_metadata["dataset_title"] == "Cross-Study Synthesis"
    assert persisted_metadata["source_label"] == "Dataset 777"
    assert persisted_metadata["source_rank"] == 1
    assert persisted_metadata["retrieval_score"] == 0.98
    assert persisted_metadata["citation_id"] == 4


@pytest.mark.asyncio
async def test_fetch_transcript_still_works_with_multi_study_citation_origin() -> None:
    """
    Transcript lookup should remain response_id-driven even when the citation
    metadata contains dataset/project provenance from a multi-dataset assistant
    answer.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "love", "start": 2.0, "end": 2.2},
                    {"word": "this", "start": 2.2, "end": 2.4},
                    {"word": "product", "start": 2.4, "end": 2.8},
                ]
            }
        ]
    }
    transcript_storage = FakeTranscriptStorage(payload=transcript)
    service = ClipCreationService(transcript_storage=transcript_storage)

    request = _make_request(
        response_id="response_multi_001",
        source_metadata={
            "dataset_id": "dataset_multi_001",
            "project_id": "project_multi_001",
            "dataset_title": "Merged Studies",
            "source_label": "Merged Studies / Response",
            "citation_id": 22,
        },
    )

    result = await service.derive_clip(request)

    assert transcript_storage.calls == ["response_multi_001"]
    assert result.timestamp_source == "word-level"
    assert result.resolved_video_start_time == 2.0
    assert result.resolved_video_end_time == 2.8