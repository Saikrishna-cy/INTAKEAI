from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from convo_backend.api.routes.research_assistant import router


app = FastAPI()
app.include_router(router)
client = TestClient(app)


def _valid_payload(**overrides):
    payload = {
        "account_id": "account_001",
        "dataset_ids": ["study_001", "study_002"],
        "message": "What patterns do we see across these studies?",
        "conversation_id": "conversation_001",
        "top_k_per_dataset": 5,
        "max_total_sources": 12,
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
    Build the trusted upstream auth headers expected by the route dependency.
    """
    return {
        "X-Authenticated-User-Id": user_id,
        "X-Authenticated-Account-Id": account_id,
        "X-Authenticated-Role": role,
    }


def test_query_research_assistant_happy_path(monkeypatch) -> None:
    async def fake_query(request, *, actor_user_id=None, actor_account_id=None):
        assert request.account_id == "account_001"
        assert request.dataset_ids == ["study_001", "study_002"]
        assert request.message == "What patterns do we see across these studies?"
        assert actor_user_id == "user_001"
        assert actor_account_id == "account_001"

        return {
            "answer": "Users consistently reported setup friction [1][2].",
            "citations": [
                {
                    "citation_id": 1,
                    "dataset_id": "study_001",
                    "study_id": "study_001",
                    "project_id": "project_001",
                    "response_id": "response_001",
                    "quote": "The setup took too long.",
                    "source_type": "transcript",
                    "source_url": "https://example.com/video1.mp4",
                    "video_start_time": 10.0,
                    "video_end_time": 15.0,
                    "source_metadata": {"k": "v"},
                },
                {
                    "citation_id": 2,
                    "dataset_id": "study_002",
                    "study_id": "study_002",
                    "project_id": "project_001",
                    "response_id": "response_002",
                    "quote": "I got stuck during onboarding.",
                    "source_type": "transcript",
                    "source_url": "https://example.com/video2.mp4",
                    "video_start_time": 20.0,
                    "video_end_time": 24.0,
                    "source_metadata": {},
                },
            ],
            "selected_dataset_count": 2,
            "resolved_dataset_count": 2,
            "warnings": [],
            "datasets": [
                {
                    "dataset_id": "study_001",
                    "study_id": "study_001",
                    "title": "Study One",
                    "accessible": True,
                },
                {
                    "dataset_id": "study_002",
                    "study_id": "study_002",
                    "title": "Study Two",
                    "accessible": True,
                },
            ],
        }

    class FakeService:
        async def query(self, request, *, actor_user_id=None, actor_account_id=None):
            return await fake_query(
                request,
                actor_user_id=actor_user_id,
                actor_account_id=actor_account_id,
            )

    monkeypatch.setattr(
        "convo_backend.api.routes.research_assistant._get_research_assistant_service",
        lambda: FakeService(),
    )

    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
        headers=_auth_headers(),
    )
    assert response.status_code == 200

    data = response.json()
    assert data["answer"] == "Users consistently reported setup friction [1][2]."
    assert data["selected_dataset_count"] == 2
    assert data["resolved_dataset_count"] == 2
    assert len(data["citations"]) == 2
    assert data["citations"][0]["citation_id"] == 1
    assert data["citations"][1]["study_id"] == "study_002"


def test_query_research_assistant_returns_401_without_auth_headers() -> None:
    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
    )
    assert response.status_code == 401
    assert "authenticated actor context" in response.json()["detail"].lower()


def test_query_research_assistant_returns_403_on_authenticated_account_mismatch() -> None:
    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(account_id="account_other"),
        headers=_auth_headers(account_id="account_001"),
    )
    assert response.status_code == 403
    assert "account scope" in response.json()["detail"].lower()


def test_query_research_assistant_returns_422_when_no_datasets_selected() -> None:
    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(dataset_ids=[]),
        headers=_auth_headers(),
    )
    assert response.status_code == 422


def test_query_research_assistant_maps_permission_failure_to_403(monkeypatch) -> None:
    class FakeService:
        async def query(self, _request, *, actor_user_id=None, actor_account_id=None):
            assert actor_user_id == "user_001"
            assert actor_account_id == "account_001"
            raise PermissionError("No accessible datasets available for the selected scope")

    monkeypatch.setattr(
        "convo_backend.api.routes.research_assistant._get_research_assistant_service",
        lambda: FakeService(),
    )

    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
        headers=_auth_headers(),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "No accessible datasets available for the selected scope"


def test_query_research_assistant_partial_accessible_set(monkeypatch) -> None:
    class FakeService:
        async def query(self, _request, *, actor_user_id=None, actor_account_id=None):
            assert actor_user_id == "user_001"
            assert actor_account_id == "account_001"
            return {
                "answer": "Only one accessible dataset supported this answer [1].",
                "citations": [
                    {
                        "citation_id": 1,
                        "dataset_id": "study_001",
                        "study_id": "study_001",
                        "project_id": None,
                        "response_id": "response_001",
                        "quote": "People struggled to find the entry point.",
                        "source_type": "transcript",
                        "source_url": None,
                        "video_start_time": None,
                        "video_end_time": None,
                        "source_metadata": {},
                    }
                ],
                "selected_dataset_count": 2,
                "resolved_dataset_count": 1,
                "warnings": [
                    "Some selected datasets were removed from scope because they were missing, inaccessible, or invalid."
                ],
                "datasets": [
                    {
                        "dataset_id": "study_001",
                        "study_id": "study_001",
                        "title": "Accessible Study",
                        "accessible": True,
                    }
                ],
            }

    monkeypatch.setattr(
        "convo_backend.api.routes.research_assistant._get_research_assistant_service",
        lambda: FakeService(),
    )

    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
        headers=_auth_headers(),
    )
    assert response.status_code == 200

    data = response.json()
    assert data["selected_dataset_count"] == 2
    assert data["resolved_dataset_count"] == 1
    assert len(data["warnings"]) == 1
    assert len(data["datasets"]) == 1
    assert data["datasets"][0]["dataset_id"] == "study_001"


@pytest.mark.parametrize(
    ("exc", "expected_status", "expected_detail"),
    [
        (ValueError("bad request"), 400, "bad request"),
        (KeyError("scope not found"), 404, "'scope not found'"),
        (RuntimeError("boom"), 500, "Failed to query Research Assistant"),
    ],
)
def test_query_research_assistant_service_exception_mapping(
    monkeypatch,
    exc,
    expected_status: int,
    expected_detail: str,
) -> None:
    class FakeService:
        async def query(self, _request, *, actor_user_id=None, actor_account_id=None):
            assert actor_user_id == "user_001"
            assert actor_account_id == "account_001"
            raise exc

    monkeypatch.setattr(
        "convo_backend.api.routes.research_assistant._get_research_assistant_service",
        lambda: FakeService(),
    )

    response = client.post(
        "/research-assistant/query",
        json=_valid_payload(),
        headers=_auth_headers(),
    )
    assert response.status_code == expected_status
    assert response.json()["detail"] == expected_detail
