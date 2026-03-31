from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from convo_backend.api.routes.clips import router
from convo_backend.api.schemas.clips import CreateClipResponse

app = FastAPI()
app.include_router(router)
client = TestClient(app)


def _valid_payload(**overrides) -> dict:
    """
    Build a representative clip-creation request payload.

    This payload intentionally includes the fields currently used by the clip
    route and clip service, while remaining compatible with richer
    Research Assistant citation metadata.
    """
    payload = {
        "account_id": "account_001",
        "study_id": "study_001",
        "conversation_id": "conversation_001",
        "selected_text": "love this product",
        "source_url": "https://example.com/video.mp4",
        "source_type": "video",
        "response_id": "response_001",
        "selection_start": 10,
        "selection_end": 25,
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
    payload.update(overrides)
    return payload


class _FakeClipService:
    """
    Small async fake used to replace the route's lazily-resolved service.

    The route calls:
        _get_clip_service().create_clip(request)

    so this fake only needs to implement create_clip(...).
    """

    def __init__(self, handler):
        self._handler = handler

    async def create_clip(self, request):
        return await self._handler(request)


def test_create_clip_returns_200_with_expected_shape(monkeypatch) -> None:
    async def fake_create_clip(request):
        assert request.account_id == "account_001"
        assert request.selected_text == "love this product"
        return CreateClipResponse(
            selected_text=request.selected_text,
            resolved_video_start_time=10.1,
            resolved_video_end_time=11.0,
            timestamp_source="word-level",
            timestamp_precision="high",
            source_metadata={
                "selected_text": request.selected_text,
                "timestamp_source": "word-level",
                "timestamp_precision": "high",
                "context_before": "before text",
                "context_after": "after text",
            },
            confidence=1.0,
            created=False,
        )

    monkeypatch.setattr(
        "convo_backend.api.routes.clips._get_clip_service",
        lambda: _FakeClipService(fake_create_clip),
    )

    response = client.post("/clips", json=_valid_payload())

    assert response.status_code == 200
    data = response.json()
    assert data["selected_text"] == "love this product"
    assert data["resolved_video_start_time"] == 10.1
    assert data["resolved_video_end_time"] == 11.0
    assert data["timestamp_source"] == "word-level"
    assert data["timestamp_precision"] == "high"
    assert data["created"] is False
    assert data["clip_id"] is None
    assert data["highlight_reel_id"] is None


def test_create_clip_returns_200_with_persisted_clip(monkeypatch) -> None:
    async def fake_create_clip(request):
        assert request.create_highlight_clip is True
        return CreateClipResponse(
            selected_text=request.selected_text,
            resolved_video_start_time=47.0,
            resolved_video_end_time=53.0,
            timestamp_source="video-context",
            timestamp_precision="low",
            source_metadata={
                "selected_text": request.selected_text,
                "timestamp_source": "video-context",
                "timestamp_precision": "low",
            },
            highlight_reel_id="reel_001",
            clip_id="clip_001",
            confidence=0.4,
            created=True,
        )

    monkeypatch.setattr(
        "convo_backend.api.routes.clips._get_clip_service",
        lambda: _FakeClipService(fake_create_clip),
    )

    response = client.post(
        "/clips",
        json=_valid_payload(
            create_highlight_clip=True,
            response_id=None,
            selection_start=None,
            selection_end=None,
            full_text_length=None,
            video_start_time=None,
            video_end_time=None,
            source_metadata={
                "current_playback_time": 50.0,
                "is_playing": True,
                "full_video_start_time": 0.0,
                "full_video_end_time": 120.0,
            },
        ),
    )

    assert response.status_code == 200
    data = response.json()
    assert data["created"] is True
    assert data["highlight_reel_id"] == "reel_001"
    assert data["clip_id"] == "clip_001"
    assert data["timestamp_source"] == "video-context"
    assert data["timestamp_precision"] == "low"


def test_create_clip_accepts_dataset_id_in_source_metadata(monkeypatch) -> None:
    """
    The route should accept multi-dataset provenance fields carried inside
    source_metadata and pass them through without schema rejection.
    """

    async def fake_create_clip(request):
        assert request.source_metadata.dataset_id == "dataset_001"
        assert request.source_metadata.citation_id == 7
        return CreateClipResponse(
            selected_text=request.selected_text,
            resolved_video_start_time=12.0,
            resolved_video_end_time=18.0,
            timestamp_source="word-level",
            timestamp_precision="high",
            source_metadata={
                "dataset_id": request.source_metadata.dataset_id,
                "citation_id": request.source_metadata.citation_id,
                "response_id": request.response_id,
            },
            confidence=0.97,
            created=False,
        )

    monkeypatch.setattr(
        "convo_backend.api.routes.clips._get_clip_service",
        lambda: _FakeClipService(fake_create_clip),
    )

    response = client.post(
        "/clips",
        json=_valid_payload(
            source_metadata={
                "dataset_id": "dataset_001",
                "citation_id": 7,
                "context_before": "before text",
                "context_after": "after text",
            }
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source_metadata"]["dataset_id"] == "dataset_001"
    assert body["source_metadata"]["citation_id"] == 7


def test_create_clip_accepts_project_id_in_source_metadata(monkeypatch) -> None:
    """
    The route should accept project-level provenance metadata used by the
    account-level Research Assistant flow.
    """

    async def fake_create_clip(request):
        assert request.source_metadata.project_id == "project_123"
        return CreateClipResponse(
            selected_text=request.selected_text,
            resolved_video_start_time=14.0,
            resolved_video_end_time=19.0,
            timestamp_source="utterance-level",
            timestamp_precision="medium",
            source_metadata={
                "project_id": request.source_metadata.project_id,
                "study_id": request.study_id,
            },
            confidence=0.72,
            created=False,
        )

    monkeypatch.setattr(
        "convo_backend.api.routes.clips._get_clip_service",
        lambda: _FakeClipService(fake_create_clip),
    )

    response = client.post(
        "/clips",
        json=_valid_payload(
            source_metadata={
                "project_id": "project_123",
                "context_before": "before text",
                "context_after": "after text",
            }
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source_metadata"]["project_id"] == "project_123"


def test_create_clip_accepts_richer_multi_study_source_metadata(monkeypatch) -> None:
    """
    The route should remain stable when richer Research Assistant citation
    metadata is provided, including dataset/project labeling and retrieval
    annotations.
    """

    async def fake_create_clip(request):
        metadata = request.source_metadata

        assert metadata.dataset_id == "dataset_002"
        assert metadata.project_id == "project_002"
        assert metadata.dataset_title == "Checkout Study"
        assert metadata.source_label == "Study: Checkout Study"
        assert metadata.source_rank == 2
        assert metadata.retrieval_score == 0.88
        assert metadata.citation_id == 11
        assert metadata.response_id == "response_001"

        return CreateClipResponse(
            selected_text=request.selected_text,
            resolved_video_start_time=21.5,
            resolved_video_end_time=27.0,
            timestamp_source="selection-ratio",
            timestamp_precision="medium",
            source_metadata={
                "dataset_id": metadata.dataset_id,
                "project_id": metadata.project_id,
                "dataset_title": metadata.dataset_title,
                "source_label": metadata.source_label,
                "source_rank": metadata.source_rank,
                "retrieval_score": metadata.retrieval_score,
                "citation_id": metadata.citation_id,
                "response_id": metadata.response_id,
                "context_before": metadata.context_before,
                "context_after": metadata.context_after,
            },
            confidence=0.66,
            created=False,
        )

    monkeypatch.setattr(
        "convo_backend.api.routes.clips._get_clip_service",
        lambda: _FakeClipService(fake_create_clip),
    )

    response = client.post(
        "/clips",
        json=_valid_payload(
            source_metadata={
                "dataset_id": "dataset_002",
                "project_id": "project_002",
                "dataset_title": "Checkout Study",
                "source_label": "Study: Checkout Study",
                "source_rank": 2,
                "retrieval_score": 0.88,
                "citation_id": 11,
                "response_id": "response_001",
                "context_before": "left context",
                "context_after": "right context",
            }
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source_metadata"]["dataset_id"] == "dataset_002"
    assert body["source_metadata"]["project_id"] == "project_002"
    assert body["source_metadata"]["dataset_title"] == "Checkout Study"
    assert body["source_metadata"]["source_label"] == "Study: Checkout Study"
    assert body["source_metadata"]["source_rank"] == 2
    assert body["source_metadata"]["retrieval_score"] == 0.88
    assert body["source_metadata"]["citation_id"] == 11
    assert body["source_metadata"]["response_id"] == "response_001"


def test_create_clip_returns_422_for_invalid_payload() -> None:
    response = client.post(
        "/clips",
        json=_valid_payload(selected_text="   "),
    )
    assert response.status_code == 422


def test_create_clip_returns_422_for_invalid_selection_range() -> None:
    response = client.post(
        "/clips",
        json=_valid_payload(selection_start=30, selection_end=10),
    )
    assert response.status_code == 422


def test_create_clip_returns_422_for_invalid_video_range() -> None:
    response = client.post(
        "/clips",
        json=_valid_payload(video_start_time=60.0, video_end_time=20.0),
    )
    assert response.status_code == 422


def test_create_clip_returns_422_for_invalid_source_type() -> None:
    response = client.post(
        "/clips",
        json=_valid_payload(source_type="invalid-source-type"),
    )
    assert response.status_code == 422


def test_create_clip_returns_400_on_value_error(monkeypatch) -> None:
    async def fake_create_clip(_request):
        raise ValueError("bad clip request")

    monkeypatch.setattr(
        "convo_backend.api.routes.clips._get_clip_service",
        lambda: _FakeClipService(fake_create_clip),
    )

    response = client.post("/clips", json=_valid_payload())

    assert response.status_code == 400
    assert response.json()["detail"] == "bad clip request"


def test_create_clip_returns_404_on_key_error(monkeypatch) -> None:
    async def fake_create_clip(_request):
        raise KeyError("missing transcript")

    monkeypatch.setattr(
        "convo_backend.api.routes.clips._get_clip_service",
        lambda: _FakeClipService(fake_create_clip),
    )

    response = client.post("/clips", json=_valid_payload())

    assert response.status_code == 404
    assert "missing transcript" in response.json()["detail"]


def test_create_clip_returns_500_on_service_exception(monkeypatch) -> None:
    async def fake_create_clip(_request):
        raise RuntimeError("storage unavailable")

    monkeypatch.setattr(
        "convo_backend.api.routes.clips._get_clip_service",
        lambda: _FakeClipService(fake_create_clip),
    )

    response = client.post("/clips", json=_valid_payload())

    assert response.status_code == 500
    assert response.json()["detail"] == "Failed to create clip"