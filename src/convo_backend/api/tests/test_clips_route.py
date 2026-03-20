from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from convo_backend.api.routes.clips import router
from convo_backend.api.schemas.clips import CreateClipResponse

app = FastAPI()
app.include_router(router)
client = TestClient(app)


def _valid_payload(**overrides) -> dict:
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
        "convo_backend.api.routes.clips.clip_service.create_clip",
        fake_create_clip,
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
        "convo_backend.api.routes.clips.clip_service.create_clip",
        fake_create_clip,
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
        "convo_backend.api.routes.clips.clip_service.create_clip",
        fake_create_clip,
    )

    response = client.post("/clips", json=_valid_payload())

    assert response.status_code == 400
    assert response.json()["detail"] == "bad clip request"


def test_create_clip_returns_404_on_key_error(monkeypatch) -> None:
    async def fake_create_clip(_request):
        raise KeyError("missing transcript")

    monkeypatch.setattr(
        "convo_backend.api.routes.clips.clip_service.create_clip",
        fake_create_clip,
    )

    response = client.post("/clips", json=_valid_payload())

    assert response.status_code == 404
    assert "missing transcript" in response.json()["detail"]


def test_create_clip_returns_500_on_service_exception(monkeypatch) -> None:
    async def fake_create_clip(_request):
        raise RuntimeError("storage unavailable")

    monkeypatch.setattr(
        "convo_backend.api.routes.clips.clip_service.create_clip",
        fake_create_clip,
    )

    response = client.post("/clips", json=_valid_payload())

    assert response.status_code == 500
    assert response.json()["detail"] == "Failed to create clip"