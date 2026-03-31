from __future__ import annotations

import pytest

from convo_backend.services.dataset_scope_service import DatasetScopeService


class FakeStorage:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    async def list_accessible_datasets(self, account_id, dataset_ids, actor_user_id=None):
        self.calls.append(
            {
                "account_id": account_id,
                "dataset_ids": dataset_ids,
                "actor_user_id": actor_user_id,
            }
        )
        return self.rows


@pytest.mark.asyncio
async def test_resolve_scope_dedupes_ids() -> None:
    storage = FakeStorage(
        rows=[
            {
                "dataset_id": "study_001",
                "study_id": "study_001",
                "project_id": "project_001",
                "account_id": "account_001",
                "title": "Study One",
                "accessible": True,
            }
        ]
    )
    service = DatasetScopeService(storage=storage)

    result = await service.resolve_scope(
        account_id="account_001",
        dataset_ids=["study_001", " study_001 ", "", "   ", None],
        actor_user_id="user_001",
    )

    assert result.requested_dataset_ids == ["study_001"]
    assert result.selected_dataset_count == 1
    assert result.resolved_dataset_count == 1
    assert storage.calls[0]["dataset_ids"] == ["study_001"]


@pytest.mark.asyncio
async def test_resolve_scope_filters_inaccessible_datasets() -> None:
    storage = FakeStorage(
        rows=[
            {
                "dataset_id": "study_001",
                "study_id": "study_001",
                "project_id": "project_001",
                "account_id": "account_001",
                "title": "Accessible Study",
                "accessible": True,
            },
            {
                "dataset_id": "study_002",
                "study_id": "study_002",
                "project_id": "project_001",
                "account_id": "account_001",
                "title": "Blocked Study",
                "accessible": False,
            },
        ]
    )
    service = DatasetScopeService(storage=storage)

    result = await service.resolve_scope(
        account_id="account_001",
        dataset_ids=["study_001", "study_002"],
    )

    assert result.selected_dataset_count == 2
    assert result.resolved_dataset_count == 1
    assert [item.dataset_id for item in result.datasets] == ["study_001"]
    assert result.dropped_dataset_ids == ["study_002"]


@pytest.mark.asyncio
async def test_resolve_scope_raises_when_resolution_empty() -> None:
    storage = FakeStorage(rows=[])
    service = DatasetScopeService(storage=storage)

    with pytest.raises(PermissionError, match="No accessible datasets available"):
        await service.resolve_scope(
            account_id="account_001",
            dataset_ids=["study_001"],
        )


@pytest.mark.asyncio
async def test_resolve_scope_builds_warnings_for_partial_resolution() -> None:
    storage = FakeStorage(
        rows=[
            {
                "dataset_id": "study_001",
                "study_id": "study_001",
                "project_id": None,
                "account_id": "account_001",
                "title": "Study One",
                "accessible": True,
            }
        ]
    )
    service = DatasetScopeService(storage=storage)

    result = await service.resolve_scope(
        account_id="account_001",
        dataset_ids=["study_001", "study_002"],
    )

    assert result.resolved_dataset_count == 1
    assert result.dropped_dataset_ids == ["study_002"]
    assert len(result.warnings) >= 2
    assert "Some selected datasets were removed from scope" in result.warnings[0]
    assert "Resolved 1 of 2 selected datasets." in result.warnings[-1]