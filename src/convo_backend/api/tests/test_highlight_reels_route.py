from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from convo_backend.api.routes.highlight_reels import router


app = FastAPI()
app.include_router(router)
client = TestClient(app)


def test_list_highlight_reels_returns_200(monkeypatch) -> None:
    async def fake_list_reels(
        account_id: str,
        user_id: str | None = None,
        study_id: str | None = None,
        conversation_id: str | None = None,
    ):
        assert account_id == "account_001"
        assert user_id == "user_001"
        assert study_id == "study_001"
        assert conversation_id == "conversation_001"
        return [
            {
                "id": "reel_001",
                "name": "My Reel",
                "clips": [],
                "clips_count": 0,
                "total_duration": None,
            }
        ]

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.list_reels",
        fake_list_reels,
    )

    response = client.get(
        "/highlight-reels",
        params={
            "account_id": "account_001",
            "user_id": "user_001",
            "study_id": "study_001",
            "conversation_id": "conversation_001",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert len(body["reels"]) == 1
    assert body["reels"][0]["id"] == "reel_001"


def test_get_reel_returns_200(monkeypatch) -> None:
    async def fake_get_reel(reel_id: str):
        return {
            "id": reel_id,
            "clips": [],
            "clips_count": 0,
            "total_duration": None,
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.get_reel",
        fake_get_reel,
    )

    response = client.get("/highlight-reels/reel_001")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["reel"]["id"] == "reel_001"
    assert body["reel"]["clips_count"] == 0


def test_get_reel_returns_404_when_missing(monkeypatch) -> None:
    async def fake_get_reel(_reel_id: str):
        return None

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.get_reel",
        fake_get_reel,
    )

    response = client.get("/highlight-reels/missing_reel")

    assert response.status_code == 404
    assert response.json()["detail"] == "Highlight reel not found: missing_reel"


def test_create_reel_returns_200(monkeypatch) -> None:
    async def fake_create_reel(
        account_id: str,
        user_id: str,
        name: str,
        description: str | None = None,
        study_id: str | None = None,
        conversation_id: str | None = None,
    ):
        assert account_id == "account_001"
        assert user_id == "user_001"
        assert name == "My Reel"
        assert description == "desc"
        assert study_id is None
        assert conversation_id is None

        return {
            "id": "reel_001",
            "account_id": account_id,
            "user_id": user_id,
            "name": name,
            "description": description,
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.create_reel",
        fake_create_reel,
    )

    response = client.post(
        "/highlight-reels",
        json={
            "account_id": "account_001",
            "user_id": "user_001",
            "name": "My Reel",
            "description": "desc",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["reel"]["id"] == "reel_001"
    assert body["reel"]["name"] == "My Reel"


def test_add_clip_returns_200(monkeypatch) -> None:
    async def fake_add_clip(
        reel_id: str,
        account_id: str,
        selected_text: str,
        source_url: str | None = None,
        source_type: str | None = None,
        video_start_time: float | None = None,
        video_end_time: float | None = None,
        context_before: str | None = None,
        context_after: str | None = None,
        source_metadata: dict | None = None,
        order_index: int | None = None,
    ):
        assert reel_id == "reel_001"
        assert account_id == "account_001"
        assert selected_text == "hello"

        return {
            "id": "clip_001",
            "highlight_reel_id": reel_id,
            "account_id": account_id,
            "selected_text": selected_text,
            "source_url": source_url,
            "source_type": source_type,
            "video_start_time": video_start_time,
            "video_end_time": video_end_time,
            "context_before": context_before,
            "context_after": context_after,
            "source_metadata": source_metadata or {},
            "order_index": order_index if order_index is not None else 0,
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.add_clip",
        fake_add_clip,
    )

    response = client.post(
        "/highlight-reels/reel_001/clips",
        json={
            "account_id": "account_001",
            "selected_text": "hello",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["clip"]["id"] == "clip_001"
    assert body["clip"]["highlight_reel_id"] == "reel_001"


def test_update_reel_with_clip_orders_returns_200(monkeypatch) -> None:
    async def fake_reorder_clips(reel_id: str, clip_orders: list[dict]):
        assert reel_id == "reel_001"
        assert clip_orders == [
            {"clip_id": "clip_b", "order_index": 0},
            {"clip_id": "clip_a", "order_index": 1},
        ]
        return True

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.reorder_clips",
        fake_reorder_clips,
    )

    response = client.put(
        "/highlight-reels/reel_001",
        json={
            "clip_orders": [
                {"clip_id": "clip_b", "order_index": 0},
                {"clip_id": "clip_a", "order_index": 1},
            ]
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["message"] == "Clips reordered successfully"


def test_update_reel_metadata_returns_200(monkeypatch) -> None:
    async def fake_update_reel(
        reel_id: str,
        name: str | None = None,
        description: str | None = None,
        study_id: str | None = None,
        conversation_id: str | None = None,
    ):
        assert reel_id == "reel_001"
        assert name == "Updated Reel"
        assert description == "updated description"
        return {
            "id": reel_id,
            "name": name,
            "description": description,
            "clips": [],
            "clips_count": 0,
            "total_duration": None,
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.update_reel",
        fake_update_reel,
    )

    response = client.put(
        "/highlight-reels/reel_001",
        json={
            "name": "Updated Reel",
            "description": "updated description",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["reel"]["id"] == "reel_001"
    assert body["reel"]["name"] == "Updated Reel"


def test_delete_clip_returns_200(monkeypatch) -> None:
    async def fake_delete_clip(reel_id: str, clip_id: str):
        assert reel_id == "reel_001"
        assert clip_id == "clip_001"
        return True

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.delete_clip",
        fake_delete_clip,
    )

    response = client.delete("/highlight-reels/reel_001/clips/clip_001")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["message"] == "Highlight clip deleted successfully"


def test_delete_reel_returns_200(monkeypatch) -> None:
    async def fake_delete_reel(reel_id: str):
        assert reel_id == "reel_001"
        return True

    monkeypatch.setattr(
        "convo_backend.api.routes.highlight_reels.highlight_reel_service.delete_reel",
        fake_delete_reel,
    )

    response = client.delete("/highlight-reels/reel_001")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["message"] == "Highlight reel deleted successfully"