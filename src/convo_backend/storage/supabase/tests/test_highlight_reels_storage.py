from __future__ import annotations

from types import SimpleNamespace

import pytest

from convo_backend.storage.supabase.highlight_reels_storage import HighlightReelsStorage


class FakeQuery:
    def __init__(self, client, table_name: str):
        self.client = client
        self.table_name = table_name
        self.filters = []
        self.order_args = []
        self.limit_value = None
        self.insert_payload = None
        self.update_payload = None
        self.delete_called = False

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, key, value):
        self.filters.append(("eq", key, value))
        return self

    def gt(self, key, value):
        self.filters.append(("gt", key, value))
        return self

    def in_(self, key, values):
        self.filters.append(("in", key, tuple(values)))
        return self

    def order(self, key, desc=False):
        self.order_args.append((key, desc))
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def insert(self, payload):
        self.insert_payload = payload
        self.client.inserts.append((self.table_name, payload))
        return self

    def update(self, payload):
        self.update_payload = payload
        self.client.updates.append((self.table_name, payload, list(self.filters)))
        return self

    def delete(self):
        self.delete_called = True
        self.client.deletes.append((self.table_name, list(self.filters)))
        return self

    def execute(self):
        self.client.executes.append(
            {
                "table": self.table_name,
                "filters": list(self.filters),
                "order_args": list(self.order_args),
                "limit": self.limit_value,
                "insert_payload": self.insert_payload,
                "update_payload": self.update_payload,
                "delete_called": self.delete_called,
            }
        )

        queue = self.client.responses.setdefault(self.table_name, [])
        data = queue.pop(0) if queue else []
        return SimpleNamespace(data=data)


class FakeSupabaseClient:
    def __init__(self, responses: dict[str, list[list[dict]]]):
        self.responses = responses
        self.executes = []
        self.inserts = []
        self.updates = []
        self.deletes = []

    def table(self, table_name: str):
        return FakeQuery(self, table_name)


@pytest.fixture
def fake_client() -> FakeSupabaseClient:
    return FakeSupabaseClient(responses={})


@pytest.fixture
def storage(fake_client: FakeSupabaseClient) -> HighlightReelsStorage:
    instance = HighlightReelsStorage.__new__(HighlightReelsStorage)
    instance._client = fake_client
    return instance


@pytest.mark.asyncio
async def test_create_reel_returns_normalized_reel(storage, fake_client) -> None:
    fake_client.responses["highlight_reels"] = [[
        {
            "id": "reel_001",
            "account_id": "account_001",
            "user_id": "user_001",
            "name": "My Reel",
        }
    ]]

    result = await storage.create_reel(
        account_id="account_001",
        user_id="user_001",
        name="My Reel",
        description="desc",
        study_id="study_001",
        conversation_id="conversation_001",
    )

    assert result["id"] == "reel_001"
    assert result["clips"] == []
    assert result["clips_count"] == 0
    assert result["total_duration"] is None


@pytest.mark.asyncio
async def test_get_reel_returns_reel_with_clips(storage, fake_client) -> None:
    fake_client.responses["highlight_reels"] = [[
        {"id": "reel_001", "name": "My Reel"}
    ]]
    fake_client.responses["highlight_clips"] = [[
        {
            "id": "clip_001",
            "highlight_reel_id": "reel_001",
            "video_start_time": 10.0,
            "video_end_time": 15.0,
            "order_index": 0,
        },
        {
            "id": "clip_002",
            "highlight_reel_id": "reel_001",
            "video_start_time": 20.0,
            "video_end_time": 22.5,
            "order_index": 1,
        },
    ]]

    result = await storage.get_reel("reel_001")

    assert result is not None
    assert result["id"] == "reel_001"
    assert len(result["clips"]) == 2
    assert result["clips_count"] == 2
    assert result["total_duration"] == 7.5


@pytest.mark.asyncio
async def test_list_reels_filters_and_adds_clip_counts(storage, fake_client) -> None:
    fake_client.responses["highlight_reels"] = [[
        {"id": "reel_001", "account_id": "account_001"},
        {"id": "reel_002", "account_id": "account_001"},
    ]]
    fake_client.responses["highlight_clips"] = [[
        {"id": "clip_001", "highlight_reel_id": "reel_001"},
        {"id": "clip_002", "highlight_reel_id": "reel_001"},
        {"id": "clip_003", "highlight_reel_id": "reel_002"},
    ]]

    result = await storage.list_reels(
        account_id="account_001",
        user_id="user_001",
        study_id="study_001",
        conversation_id="conversation_001",
    )

    assert len(result) == 2
    assert result[0]["clips_count"] in {1, 2}
    assert result[1]["clips_count"] in {1, 2}


@pytest.mark.asyncio
async def test_add_clip_appends_order_index_last_plus_one(storage, fake_client) -> None:
    fake_client.responses["highlight_clips"] = [
        [{"order_index": 4}],
        [{"id": "clip_005", "order_index": 5}],
    ]

    result = await storage.add_clip(
        highlight_reel_id="reel_001",
        account_id="account_001",
        selected_text="hello",
        source_metadata={"x": 1},
    )

    assert result["id"] == "clip_005"
    insert_table, payload = fake_client.inserts[0]
    assert insert_table == "highlight_clips"
    assert payload["order_index"] == 5


@pytest.mark.asyncio
async def test_update_clip_returns_updated_clip(storage, fake_client) -> None:
    fake_client.responses["highlight_clips"] = [[
        {"id": "clip_001", "selected_text": "updated"}
    ]]

    result = await storage.update_clip(
        "clip_001",
        {"selected_text": "updated", "ignored_field": "x"},
    )

    assert result == {"id": "clip_001", "selected_text": "updated"}
    assert fake_client.updates[0][1] == {"selected_text": "updated"}


@pytest.mark.asyncio
async def test_delete_clip_compacts_remaining_order_indexes(storage, fake_client) -> None:
    fake_client.responses["highlight_clips"] = [
        [{"id": "clip_002", "highlight_reel_id": "reel_001", "order_index": 1}],
        [{"id": "clip_002"}],
        [
            {"id": "clip_003", "order_index": 2},
            {"id": "clip_004", "order_index": 3},
        ],
        [],
        [],
    ]

    result = await storage.delete_clip("clip_002")

    assert result is True
    update_payloads = [entry[1] for entry in fake_client.updates]
    assert {"order_index": 1} in update_payloads
    assert {"order_index": 2} in update_payloads


@pytest.mark.asyncio
async def test_reorder_clips_uses_two_phase_updates(storage, fake_client) -> None:
    result = await storage.reorder_clips(
        highlight_reel_id="reel_001",
        clip_orders=[
            {"clip_id": "clip_a", "order_index": 0},
            {"clip_id": "clip_b", "order_index": 1},
        ],
    )

    assert result is True

    update_payloads = [entry[1] for entry in fake_client.updates]
    assert {"order_index": 100000} in update_payloads
    assert {"order_index": 100001} in update_payloads
    assert {"order_index": 0} in update_payloads
    assert {"order_index": 1} in update_payloads