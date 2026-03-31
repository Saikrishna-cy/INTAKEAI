from __future__ import annotations

from dataclasses import dataclass
import pytest

from convo_backend.api.schemas.research_assistant import ResearchAssistantQueryRequest
from convo_backend.services.research_assistant_service import ResearchAssistantService


@dataclass
class ScopeItem:
    dataset_id: str
    study_id: str
    account_id: str
    project_id: str | None = None
    title: str | None = None
    accessible: bool = True


@dataclass
class ScopeResult:
    requested_dataset_ids: list[str]
    datasets: list[ScopeItem]
    dropped_dataset_ids: list[str]
    warnings: list[str]

    @property
    def selected_dataset_count(self) -> int:
        return len(self.requested_dataset_ids)

    @property
    def resolved_dataset_count(self) -> int:
        return len(self.datasets)


@dataclass
class RetrievedSource:
    source_id: str
    dataset_id: str
    study_id: str
    account_id: str | None
    response_id: str | None
    source_type: str
    quote: str
    full_text: str
    project_id: str | None = None
    source_url: str | None = None
    video_start_time: float | None = None
    video_end_time: float | None = None
    language: str | None = None
    study_title: str | None = None
    score: float = 0.0
    metadata: dict | None = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


@dataclass
class ContextBundle:
    question: str
    selected_dataset_count: int
    resolved_dataset_count: int
    per_dataset_counts: dict
    sources: list[RetrievedSource]
    warnings: list[str]


class FakeDatasetScopeService:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def resolve_scope(self, account_id, dataset_ids, actor_user_id=None):
        self.calls.append(
            {
                "account_id": account_id,
                "dataset_ids": dataset_ids,
                "actor_user_id": actor_user_id,
            }
        )
        return self.result


class FakeRetrievalService:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def retrieve(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


class FakeProvider:
    def __init__(self, answer: str):
        self.answer = answer
        self.calls = []

    async def generate_text(self, messages, model=None):
        self.calls.append({"messages": messages, "model": model})
        return self.answer


@pytest.mark.asyncio
async def test_research_assistant_service_requires_authenticated_actor_context() -> None:
    request = ResearchAssistantQueryRequest(
        account_id="account_001",
        dataset_ids=["study_001"],
        message="What are the patterns?",
    )

    service = ResearchAssistantService(
        dataset_scope_service=FakeDatasetScopeService(
            ScopeResult(
                requested_dataset_ids=["study_001"],
                datasets=[ScopeItem("study_001", "study_001", "account_001")],
                dropped_dataset_ids=[],
                warnings=[],
            )
        ),
        retrieval_service=FakeRetrievalService(
            ContextBundle(
                question="What are the patterns?",
                selected_dataset_count=1,
                resolved_dataset_count=1,
                per_dataset_counts={"study_001": 0},
                sources=[],
                warnings=[],
            )
        ),
        llm_provider=FakeProvider("unused"),
    )

    with pytest.raises(PermissionError, match="actor_user_id is required"):
        await service.query(
            request,
            actor_user_id=None,
            actor_account_id="account_001",
        )


@pytest.mark.asyncio
async def test_research_assistant_service_rejects_authenticated_account_scope_mismatch() -> None:
    request = ResearchAssistantQueryRequest(
        account_id="account_001",
        dataset_ids=["study_001"],
        message="What are the patterns?",
    )

    service = ResearchAssistantService(
        dataset_scope_service=FakeDatasetScopeService(
            ScopeResult(
                requested_dataset_ids=["study_001"],
                datasets=[ScopeItem("study_001", "study_001", "account_001")],
                dropped_dataset_ids=[],
                warnings=[],
            )
        ),
        retrieval_service=FakeRetrievalService(
            ContextBundle(
                question="What are the patterns?",
                selected_dataset_count=1,
                resolved_dataset_count=1,
                per_dataset_counts={"study_001": 0},
                sources=[],
                warnings=[],
            )
        ),
        llm_provider=FakeProvider("unused"),
    )

    with pytest.raises(PermissionError, match="account scope"):
        await service.query(
            request,
            actor_user_id="user_001",
            actor_account_id="account_other",
        )


@pytest.mark.asyncio
async def test_research_assistant_service_end_to_end_orchestration() -> None:
    request = ResearchAssistantQueryRequest(
        account_id="account_001",
        dataset_ids=["study_001", "study_002"],
        message="What are the key patterns?",
        top_k_per_dataset=5,
        max_total_sources=12,
    )

    fake_scope_service = FakeDatasetScopeService(
        ScopeResult(
            requested_dataset_ids=["study_001", "study_002"],
            datasets=[
                ScopeItem("study_001", "study_001", "account_001", "project_001", "Study One"),
                ScopeItem("study_002", "study_002", "account_001", "project_001", "Study Two"),
            ],
            dropped_dataset_ids=[],
            warnings=[],
        )
    )

    fake_retrieval_service = FakeRetrievalService(
        ContextBundle(
            question="What are the key patterns?",
            selected_dataset_count=2,
            resolved_dataset_count=2,
            per_dataset_counts={"study_001": 1, "study_002": 1},
            sources=[
                RetrievedSource(
                    source_id="s1",
                    dataset_id="study_001",
                    study_id="study_001",
                    account_id="account_001",
                    response_id="r1",
                    source_type="transcript",
                    quote="People struggled with setup.",
                    full_text="People struggled with setup and onboarding.",
                    score=0.9,
                ),
                RetrievedSource(
                    source_id="s2",
                    dataset_id="study_002",
                    study_id="study_002",
                    account_id="account_001",
                    response_id="r2",
                    source_type="transcript",
                    quote="Navigation was confusing.",
                    full_text="Navigation was confusing during first use.",
                    score=0.8,
                ),
            ],
            warnings=[],
        )
    )

    provider = FakeProvider("Two themes appeared: setup friction [1] and navigation confusion [2].")

    service = ResearchAssistantService(
        dataset_scope_service=fake_scope_service,
        retrieval_service=fake_retrieval_service,
        llm_provider=provider,
    )

    response = await service.query(
        request,
        actor_user_id="user_001",
        actor_account_id="account_001",
    )

    assert response.answer == "Two themes appeared: setup friction [1] and navigation confusion [2]."
    assert response.selected_dataset_count == 2
    assert response.resolved_dataset_count == 2
    assert len(response.citations) == 2
    assert provider.calls, "LLM provider should have been called"

    assert fake_scope_service.calls[0]["actor_user_id"] == "user_001"
    assert fake_scope_service.calls[0]["account_id"] == "account_001"


@pytest.mark.asyncio
async def test_research_assistant_service_single_study_compatibility() -> None:
    request = ResearchAssistantQueryRequest(
        account_id="account_001",
        dataset_ids=["study_001"],
        message="Summarize the main issue",
    )

    scope_result = ScopeResult(
        requested_dataset_ids=["study_001"],
        datasets=[ScopeItem("study_001", "study_001", "account_001", title="Study One")],
        dropped_dataset_ids=[],
        warnings=[],
    )

    context_bundle = ContextBundle(
        question="Summarize the main issue",
        selected_dataset_count=1,
        resolved_dataset_count=1,
        per_dataset_counts={"study_001": 1},
        sources=[
            RetrievedSource(
                source_id="s1",
                dataset_id="study_001",
                study_id="study_001",
                account_id="account_001",
                response_id="r1",
                source_type="transcript",
                quote="Checkout felt slow.",
                full_text="Checkout felt slow and confusing.",
                source_url="https://example.com/video.mp4",
                video_start_time=11.0,
                video_end_time=14.0,
                score=0.95,
            )
        ],
        warnings=[],
    )

    service = ResearchAssistantService(
        dataset_scope_service=FakeDatasetScopeService(scope_result),
        retrieval_service=FakeRetrievalService(context_bundle),
        llm_provider=FakeProvider("The main issue was checkout friction [1]."),
    )

    response = await service.query(
        request,
        actor_user_id="user_001",
        actor_account_id="account_001",
    )

    assert response.selected_dataset_count == 1
    assert response.resolved_dataset_count == 1
    assert len(response.citations) == 1
    assert response.citations[0].response_id == "r1"
    assert response.citations[0].source_url == "https://example.com/video.mp4"


@pytest.mark.asyncio
async def test_research_assistant_service_multi_study_coherent_merge() -> None:
    request = ResearchAssistantQueryRequest(
        account_id="account_001",
        dataset_ids=["study_001", "study_002"],
        message="Compare findings across studies",
    )

    scope_result = ScopeResult(
        requested_dataset_ids=["study_001", "study_002"],
        datasets=[
            ScopeItem("study_001", "study_001", "account_001"),
            ScopeItem("study_002", "study_002", "account_001"),
        ],
        dropped_dataset_ids=[],
        warnings=[],
    )

    context_bundle = ContextBundle(
        question="Compare findings across studies",
        selected_dataset_count=2,
        resolved_dataset_count=2,
        per_dataset_counts={"study_001": 1, "study_002": 1},
        sources=[
            RetrievedSource(
                source_id="s1",
                dataset_id="study_001",
                study_id="study_001",
                account_id="account_001",
                response_id="r1",
                source_type="transcript",
                quote="Users wanted faster setup.",
                full_text="Users wanted faster setup.",
                score=0.9,
            ),
            RetrievedSource(
                source_id="s2",
                dataset_id="study_002",
                study_id="study_002",
                account_id="account_001",
                response_id="r2",
                source_type="transcript",
                quote="Users wanted clearer navigation.",
                full_text="Users wanted clearer navigation.",
                score=0.85,
            ),
        ],
        warnings=[],
    )

    provider = FakeProvider(
        "Across the two studies, setup speed [1] and navigation clarity [2] were the main themes."
    )

    service = ResearchAssistantService(
        dataset_scope_service=FakeDatasetScopeService(scope_result),
        retrieval_service=FakeRetrievalService(context_bundle),
        llm_provider=provider,
    )

    response = await service.query(
        request,
        actor_user_id="user_001",
        actor_account_id="account_001",
    )

    assert "setup speed" in response.answer
    assert "navigation clarity" in response.answer
    assert len(response.citations) == 2


@pytest.mark.asyncio
async def test_research_assistant_service_empty_retrieval_behavior() -> None:
    request = ResearchAssistantQueryRequest(
        account_id="account_001",
        dataset_ids=["study_001"],
        message="What did people say?",
    )

    scope_result = ScopeResult(
        requested_dataset_ids=["study_001"],
        datasets=[ScopeItem("study_001", "study_001", "account_001")],
        dropped_dataset_ids=[],
        warnings=[],
    )

    context_bundle = ContextBundle(
        question="What did people say?",
        selected_dataset_count=1,
        resolved_dataset_count=1,
        per_dataset_counts={"study_001": 0},
        sources=[],
        warnings=["No usable retrieval candidates found for dataset_id=study_001"],
    )

    service = ResearchAssistantService(
        dataset_scope_service=FakeDatasetScopeService(scope_result),
        retrieval_service=FakeRetrievalService(context_bundle),
        llm_provider=FakeProvider("should not be used"),
    )

    response = await service.query(
        request,
        actor_user_id="user_001",
        actor_account_id="account_001",
    )

    assert "I could not find enough grounded source material" in response.answer
    assert response.citations == []
    assert len(response.warnings) >= 1
