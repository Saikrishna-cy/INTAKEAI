from __future__ import annotations

import pytest

from convo_backend.services.highlight_reel_service import HighlightReelService


class FakeStorage:
    def __init__(self):
        self.calls = []

    async def get_reel(self, reel_id):
        self.calls.append(("get_reel", reel_id))
        return {"id": reel_id}

    async def list_reels(self, **kwargs):
        self.calls.append(("list_reels", kwargs))
        return [{"id": "reel_001"}]

    async def create_reel(self, **kwargs):
        self.calls.append(("create_reel", kwargs))
        return {"id": "reel_created", **kwargs}

    async def update_reel(self, reel_id, updates):
        self.calls.append(("update_reel", reel_id, updates))
        return {"id": reel_id, **updates}

    async def delete_reel(self, reel_id):
        self.calls.append(("delete_reel", reel_id))
        return True

    async def add_clip(self, **kwargs):
        self.calls.append(("add_clip", kwargs))
        return {"id": "clip_001", **kwargs}

    async def update_clip(self, clip_id, updates):
        self.calls.append(("update_clip", clip_id, updates))
        return {"id": clip_id, **updates}

    async def delete_clip(self, clip_id):
        self.calls.append(("delete_clip", clip_id))
        return True

    async def reorder_clips(self, highlight_reel_id, clip_orders):
        self.calls.append(("reorder_clips", highlight_reel_id, clip_orders))
        return True


@pytest.fixture
def storage() -> FakeStorage:
    return FakeStorage()


@pytest.fixture
def service(storage: FakeStorage) -> HighlightReelService:
    return HighlightReelService(storage=storage)


@pytest.mark.asyncio
async def test_get_or_create_reel_returns_existing_when_found(service, storage) -> None:
    result = await service.get_or_create_reel(
        account_id="account_001",
        user_id="user_001",
        study_id="study_001",
        conversation_id="conversation_001",
    )

    assert result["id"] == "reel_001"
    assert storage.calls[0][0] == "list_reels"


@pytest.mark.asyncio
async def test_create_reel_maps_payload_to_storage_kwargs(service, storage) -> None:
    payload = {
        "account_id": "account_001",
        "user_id": "user_001",
        "name": "My Reel",
        "description": "desc",
        "study_id": "study_001",
        "conversation_id": "conversation_001",
    }

    result = await service.create_reel(payload)

    assert result["id"] == "reel_created"
    assert storage.calls[0][0] == "create_reel"
    kwargs = storage.calls[0][1]
    assert kwargs["account_id"] == "account_001"
    assert kwargs["user_id"] == "user_001"
    assert kwargs["name"] == "My Reel"


@pytest.mark.asyncio
async def test_add_clip_maps_service_payload_to_storage_contract(service, storage) -> None:
    payload = {
        "account_id": "account_001",
        "selected_text": "hello world",
        "source_url": "https://example.com",
        "source_type": "video",
        "video_start_time": 1.0,
        "video_end_time": 3.0,
        "context_before": "before",
        "context_after": "after",
        "source_metadata": {"k": "v"},
    }

    result = await service.add_clip("reel_001", payload)

    assert result["id"] == "clip_001"
    call = storage.calls[0]
    assert call[0] == "add_clip"
    kwargs = call[1]
    assert kwargs["highlight_reel_id"] == "reel_001"
    assert kwargs["account_id"] == "account_001"
    assert kwargs["selected_text"] == "hello world"


@pytest.mark.asyncio
async def test_reorder_clips_converts_simple_id_list_to_explicit_orders(service, storage) -> None:
    result = await service.reorder_clips(
        "reel_001",
        ["clip_b", "clip_a", "clip_c"],
    )

    assert result is True
    call = storage.calls[0]
    assert call[0] == "reorder_clips"
    assert call[1] == "reel_001"
    assert call[2] == [
        {"clip_id": "clip_b", "order_index": 0},
        {"clip_id": "clip_a", "order_index": 1},
        {"clip_id": "clip_c", "order_index": 2},
    ]