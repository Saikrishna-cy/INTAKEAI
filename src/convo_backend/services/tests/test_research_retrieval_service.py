from __future__ import annotations

from dataclasses import dataclass
import pytest

from convo_backend.services.research_retrieval_service import (
    ResearchRetrievalService,
)


@dataclass
class ScopeItem:
    dataset_id: str
    study_id: str
    account_id: str
    project_id: str | None = None
    title: str | None = None


class FakeStorage:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    async def get_candidate_responses_for_studies(self, study_ids, limit_per_study):
        self.calls.append(
            {
                "study_ids": study_ids,
                "limit_per_study": limit_per_study,
            }
        )
        return self.rows


@pytest.mark.asyncio
async def test_retrieve_multi_dataset_fan_out() -> None:
    storage = FakeStorage(
        rows=[
            {
                "response_id": "r1",
                "study_id": "study_001",
                "language": "en",
                "transcript": {"utterances": [{"text": "users struggled with setup"}]},
                "source_type": "transcript",
            },
            {
                "response_id": "r2",
                "study_id": "study_002",
                "language": "en",
                "transcript": {"utterances": [{"text": "setup confusion happened again"}]},
                "source_type": "transcript",
            },
        ]
    )
    service = ResearchRetrievalService(storage=storage)

    scope_items = [
        ScopeItem("study_001", "study_001", "account_001", "project_001", "Study One"),
        ScopeItem("study_002", "study_002", "account_001", "project_001", "Study Two"),
    ]

    result = await service.retrieve(
        question="What setup issues did users have?",
        scope_items=scope_items,
        top_k_per_dataset=2,
        max_total_sources=5,
    )

    assert result.selected_dataset_count == 2
    assert result.resolved_dataset_count == 2
    assert len(result.sources) == 2
    assert storage.calls[0]["study_ids"] == ["study_001", "study_002"]


@pytest.mark.asyncio
async def test_retrieve_ranking_and_merge() -> None:
    storage = FakeStorage(
        rows=[
            {
                "response_id": "r1",
                "study_id": "study_001",
                "language": "en",
                "transcript": {
                    "utterances": [{"text": "users struggled with setup and onboarding"}]
                },
                "source_type": "transcript",
            },
            {
                "response_id": "r2",
                "study_id": "study_001",
                "language": "en",
                "transcript": {
                    "utterances": [{"text": "participants liked the color palette"}]
                },
                "source_type": "transcript",
            },
        ]
    )
    service = ResearchRetrievalService(storage=storage)

    result = await service.retrieve(
        question="What onboarding setup issues appeared?",
        scope_items=[ScopeItem("study_001", "study_001", "account_001")],
        top_k_per_dataset=2,
        max_total_sources=5,
    )

    assert len(result.sources) == 2
    assert result.sources[0].response_id == "r1"
    assert result.sources[0].score >= result.sources[1].score


@pytest.mark.asyncio
async def test_retrieve_source_trimming() -> None:
    rows = []
    for idx in range(10):
        rows.append(
            {
                "response_id": f"r{idx}",
                "study_id": "study_001",
                "language": "en",
                "transcript": {
                    "utterances": [{"text": f"setup issue repeated several times {idx}"}]
                },
                "source_type": "transcript",
            }
        )

    storage = FakeStorage(rows=rows)
    service = ResearchRetrievalService(storage=storage)

    result = await service.retrieve(
        question="What setup issue repeated?",
        scope_items=[ScopeItem("study_001", "study_001", "account_001")],
        top_k_per_dataset=10,
        max_total_sources=3,
    )

    assert len(result.sources) == 3


@pytest.mark.asyncio
async def test_retrieve_large_dataset_selection_bounded() -> None:
    rows = []
    scope_items = []
    for idx in range(8):
        study_id = f"study_{idx:03d}"
        scope_items.append(ScopeItem(study_id, study_id, "account_001"))
        rows.append(
            {
                "response_id": f"r{idx}",
                "study_id": study_id,
                "language": "en",
                "transcript": {"utterances": [{"text": f"setup friction in {study_id}"}]},
                "source_type": "transcript",
            }
        )

    storage = FakeStorage(rows=rows)
    service = ResearchRetrievalService(storage=storage)

    result = await service.retrieve(
        question="Summarize setup friction",
        scope_items=scope_items,
        top_k_per_dataset=2,
        max_total_sources=4,
    )

    assert len(result.sources) <= 4
    assert result.selected_dataset_count == 8
    assert result.resolved_dataset_count == 8