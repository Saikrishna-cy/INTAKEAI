from __future__ import annotations

from fastapi.testclient import TestClient

from convo_backend.api.app import app
from convo_backend.api.schemas.research_assistant import (
    ResearchAssistantCitation,
    ResearchAssistantDatasetSummary,
    ResearchAssistantQueryResponse,
)

client = TestClient(app)


def _valid_payload(**overrides) -> dict:
    """
    Build a representative multi-dataset Research Assistant request payload.
    """
    payload = {
        "account_id": "account_001",
        "dataset_ids": ["dataset_001", "dataset_002"],
        "message": "What common themes appear across the selected datasets?",
        "conversation_id": "conversation_001",
        "top_k_per_dataset": 5,
        "max_total_sources": 10,
    }
    payload.update(overrides)
    return payload


def _auth_headers(
    *,
    user_id: str = "user_001",
    account_id: str = "account_001",
    role: str = "member",
) -> dict[str, str]:
    """
    Build trusted upstream auth headers expected by the auth dependency.
    """
    return {
        "X-Authenticated-User-Id": user_id,
        "X-Authenticated-Account-Id": account_id,
        "X-Authenticated-Role": role,
    }


def test_research_assistant_smoke_happy_path(monkeypatch) -> None:
    """
    Smoke test the full API path for a successful multi-dataset query.
    """

    async def fake_query(self, request, *, actor_user_id=None, actor_account_id=None):
        assert request.account_id == "account_001"
        assert request.dataset_ids == ["dataset_001", "dataset_002"]
        assert request.message == "What common themes appear across the selected datasets?"
        assert actor_user_id == "user_001"
        assert actor_account_id == "account_001"

        return ResearchAssistantQueryResponse(
            answer=(
                "Across the selected datasets, participants consistently preferred "
                "natural materials, warm lighting, and layouts that preserve visual flow."
            ),
            citations=[
                ResearchAssistantCitation(
                    citation_id=1,
                    dataset_id="dataset_001",
                    study_id="study_001",
                    project_id="project_001",
                    response_id="response_001",
                    quote="The lighting felt too harsh near the metallic shelving.",
                    source_type="video",
                    source_url="https://example.com/video-001.mp4",
                    video_start_time=42.0,
                    video_end_time=48.0,
                    source_metadata={
                        "dataset_title": "Convo Interviews",
                        "source_label": "Participant interview",
                        "retrieval_score": 0.93,
                        "source_rank": 1,
                    },
                ),
                ResearchAssistantCitation(
                    citation_id=2,
                    dataset_id="dataset_002",
                    study_id="study_002",
                    project_id="project_001",
                    response_id="response_002",
                    quote="Warm earth tones made the room feel calmer and more premium.",
                    source_type="quote",
                    source_url=None,
                    video_start_time=None,
                    video_end_time=None,
                    source_metadata={
                        "dataset_title": "Kalil's Notes",
                        "source_label": "Research notes",
                        "retrieval_score": 0.88,
                        "source_rank": 2,
                    },
                ),
            ],
            selected_dataset_count=2,
            resolved_dataset_count=2,
            warnings=[],
            datasets=[
                ResearchAssistantDatasetSummary(
                    dataset_id="dataset_001",
                    study_id="study_001",
                    title="Convo Interviews",
                    accessible=True,
                ),
                ResearchAssistantDatasetSummary(
                    dataset_id="dataset_002",
                    study_id="study_002",
                    title="Kalil's Notes",
                    accessible=True,
                ),
            ],
        )

    monkeypatch.setattr(
        "convo_backend.services.research_assistant_service.ResearchAssistantService.query",
        fake_query,
    )

    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
        headers=_auth_headers(),
    )

    assert response.status_code == 200
    body = response.json()

    assert "answer" in body
    assert body["selected_dataset_count"] == 2
    assert body["resolved_dataset_count"] == 2
    assert body["warnings"] == []
    assert len(body["citations"]) == 2
    assert len(body["datasets"]) == 2

    first_citation = body["citations"][0]
    assert first_citation["citation_id"] == 1
    assert first_citation["dataset_id"] == "dataset_001"
    assert first_citation["study_id"] == "study_001"
    assert first_citation["response_id"] == "response_001"
    assert first_citation["source_type"] == "video"
    assert first_citation["video_start_time"] == 42.0
    assert first_citation["video_end_time"] == 48.0
    assert first_citation["source_metadata"]["dataset_title"] == "Convo Interviews"


def test_research_assistant_smoke_partial_accessible_scope(monkeypatch) -> None:
    """
    Smoke test a partial-resolution response.
    """

    async def fake_query(self, request, *, actor_user_id=None, actor_account_id=None):
        assert actor_user_id == "user_001"
        assert actor_account_id == "account_001"

        return ResearchAssistantQueryResponse(
            answer="I found usable evidence from one dataset. Another selected dataset was excluded.",
            citations=[
                ResearchAssistantCitation(
                    citation_id=1,
                    dataset_id="dataset_001",
                    study_id="study_001",
                    project_id="project_001",
                    response_id="response_001",
                    quote="Natural textures consistently softened the overall perception of the room.",
                    source_type="quote",
                    source_url=None,
                    video_start_time=None,
                    video_end_time=None,
                    source_metadata={
                        "dataset_title": "Convo Interviews",
                        "source_label": "Interview excerpt",
                        "retrieval_score": 0.91,
                        "source_rank": 1,
                    },
                ),
            ],
            selected_dataset_count=2,
            resolved_dataset_count=1,
            warnings=[
                "1 selected dataset was excluded because it was not accessible."
            ],
            datasets=[
                ResearchAssistantDatasetSummary(
                    dataset_id="dataset_001",
                    study_id="study_001",
                    title="Convo Interviews",
                    accessible=True,
                ),
                ResearchAssistantDatasetSummary(
                    dataset_id="dataset_002",
                    study_id="study_002",
                    title="Kalil's Notes",
                    accessible=False,
                ),
            ],
        )

    monkeypatch.setattr(
        "convo_backend.services.research_assistant_service.ResearchAssistantService.query",
        fake_query,
    )

    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
        headers=_auth_headers(),
    )

    assert response.status_code == 200
    body = response.json()

    assert body["selected_dataset_count"] == 2
    assert body["resolved_dataset_count"] == 1
    assert len(body["warnings"]) == 1
    assert len(body["citations"]) == 1
    assert len(body["datasets"]) == 2
    assert body["datasets"][1]["accessible"] is False


def test_research_assistant_smoke_rejects_missing_auth_context() -> None:
    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
    )

    assert response.status_code == 401


def test_research_assistant_smoke_rejects_account_scope_mismatch() -> None:
    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(account_id="account_other"),
        headers=_auth_headers(account_id="account_001"),
    )

    assert response.status_code == 403
    assert "account scope" in response.json()["detail"].lower()


def test_research_assistant_smoke_rejects_empty_dataset_selection() -> None:
    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(dataset_ids=[]),
        headers=_auth_headers(),
    )

    assert response.status_code == 422


def test_research_assistant_smoke_maps_permission_error(monkeypatch) -> None:
    async def fake_query(self, request, *, actor_user_id=None, actor_account_id=None):
        raise PermissionError("You do not have access to the selected datasets.")

    monkeypatch.setattr(
        "convo_backend.services.research_assistant_service.ResearchAssistantService.query",
        fake_query,
    )

    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
        headers=_auth_headers(),
    )

    assert response.status_code == 403
    assert "access" in response.json()["detail"].lower()


def test_research_assistant_smoke_maps_unexpected_error(monkeypatch) -> None:
    async def fake_query(self, request, *, actor_user_id=None, actor_account_id=None):
        raise RuntimeError("unexpected failure")

    monkeypatch.setattr(
        "convo_backend.services.research_assistant_service.ResearchAssistantService.query",
        fake_query,
    )

    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
        headers=_auth_headers(),
    )

    assert response.status_code == 500