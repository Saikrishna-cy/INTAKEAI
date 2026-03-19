from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from convo_backend.api.routes.study_data import router

app = FastAPI()
app.include_router(router)
client = TestClient(app)


def test_get_participant_sentiment_returns_200_with_expected_shape(monkeypatch) -> None:
    """
    Route should return participant sentiment payload and remove internal found flag.
    """
    async def fake_get_participant_sentiment(participant_id: str):
        return {
            "participant_response_id": participant_id,
            "overall_score": 0.25,
            "questions": [
                {
                    "question_index": 1,
                    "question_id": "q1",
                    "avg_score": 0.25,
                    "dominant_label": "positive",
                    "utterance_count": 2,
                    "utterances": [],
                }
            ],
            "found": True,
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.get_participant_sentiment",
        fake_get_participant_sentiment,
    )

    response = client.get("/api/participants/participant_001/sentiment")

    assert response.status_code == 200
    data = response.json()
    assert data["participant_response_id"] == "participant_001"
    assert data["overall_score"] == 0.25
    assert "found" not in data
    assert len(data["questions"]) == 1


def test_get_participant_sentiment_returns_404_when_not_found(monkeypatch) -> None:
    """
    Route should translate found=False into HTTP 404.
    """
    async def fake_get_participant_sentiment(_participant_id: str):
        return {
            "participant_response_id": "missing",
            "overall_score": 0.0,
            "questions": [],
            "found": False,
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.get_participant_sentiment",
        fake_get_participant_sentiment,
    )

    response = client.get("/api/participants/missing/sentiment")

    assert response.status_code == 404
    assert response.json()["detail"] == "No sentiment data found for this participant."


def test_get_participant_sentiment_returns_500_on_service_exception(monkeypatch) -> None:
    """
    Unexpected service errors should become a generic database error response.
    """
    async def fake_get_participant_sentiment(_participant_id: str):
        raise RuntimeError("database blew up")

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.get_participant_sentiment",
        fake_get_participant_sentiment,
    )

    response = client.get("/api/participants/participant_001/sentiment")

    assert response.status_code == 500
    assert response.json()["detail"] == "Database error"


def test_get_study_sentiment_summary_returns_200(monkeypatch) -> None:
    """
    Study summary route should return the service payload as-is.
    """
    async def fake_get_study_sentiment_summary(study_id: str):
        return {
            "study_id": study_id,
            "participant_count": 2,
            "questions": [
                {
                    "question_index": 1,
                    "mean_score": 0.4,
                    "participant_count": 2,
                    "label_distribution": {"positive": 1, "neutral": 1},
                }
            ],
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.get_study_sentiment_summary",
        fake_get_study_sentiment_summary,
    )

    response = client.get("/api/studies/study_001/sentiment/summary")

    assert response.status_code == 200
    data = response.json()
    assert data["study_id"] == "study_001"
    assert data["participant_count"] == 2
    assert len(data["questions"]) == 1


def test_get_question_branching_rules_returns_200(monkeypatch) -> None:
    """
    Branching rules fetch route should return service payload when found.
    """
    async def fake_get_question_branching_rules(study_id: str, question_id: str):
        assert study_id == "study_001"
        assert question_id == "question_001"
        return {
            "question_id": "question_001",
            "branching_rules": [{"rule_id": "rule_001", "skip_questions": [3]}],
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.get_question_branching_rules",
        fake_get_question_branching_rules,
    )

    response = client.get("/api/studies/study_001/questions/question_001/branching-rules")

    assert response.status_code == 200
    assert response.json() == {
        "question_id": "question_001",
        "branching_rules": [{"rule_id": "rule_001", "skip_questions": [3]}],
    }


def test_get_question_branching_rules_returns_404_when_missing(monkeypatch) -> None:
    """
    Missing question should become HTTP 404.
    """
    async def fake_get_question_branching_rules(_study_id: str, _question_id: str):
        return None

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.get_question_branching_rules",
        fake_get_question_branching_rules,
    )

    response = client.get("/api/studies/study_001/questions/missing_question/branching-rules")

    assert response.status_code == 404
    assert response.json()["detail"] == "Question not found."


def test_set_question_branching_rules_returns_200(monkeypatch) -> None:
    """
    Valid branching rules payload should be validated by schema and returned from service.
    """
    async def fake_set_question_branching_rules(
        study_id: str,
        question_id: str,
        rules_payload,
    ):
        assert study_id == "study_001"
        assert question_id == "question_001"
        assert isinstance(rules_payload, list)
        assert rules_payload[0]["rule_id"] == "rule_001"
        return {
            "question_id": question_id,
            "branching_rules": rules_payload,
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.set_question_branching_rules",
        fake_set_question_branching_rules,
    )

    payload = {
        "branching_rules": [
            {
                "rule_id": "rule_001",
                "conditions": [
                    {
                        "type": "sentiment_below",
                        "threshold": -0.2,
                    }
                ],
                "condition_logic": "AND",
                "skip_questions": [4],
                "add_questions": None,
                "goto_question": None,
                "priority": 0,
            }
        ]
    }

    response = client.put(
        "/api/studies/study_001/questions/question_001/branching-rules",
        json=payload,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["question_id"] == "question_001"
    assert data["branching_rules"][0]["rule_id"] == "rule_001"


def test_set_question_branching_rules_returns_404_when_missing(monkeypatch) -> None:
    """
    Service returning None should become HTTP 404.
    """
    async def fake_set_question_branching_rules(
        study_id: str,
        question_id: str,
        rules_payload,
    ):
        assert study_id == "study_001"
        assert question_id == "missing_question"
        assert isinstance(rules_payload, list)
        return None

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.set_question_branching_rules",
        fake_set_question_branching_rules,
    )

    payload = {
        "branching_rules": [
            {
                "rule_id": "rule_001",
                "conditions": [
                    {
                        "type": "sentiment_below",
                        "threshold": -0.2,
                    }
                ],
                "skip_questions": [2],
            }
        ]
    }

    response = client.put(
        "/api/studies/study_001/questions/missing_question/branching-rules",
        json=payload,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Question not found."


def test_set_question_branching_rules_returns_422_for_invalid_payload() -> None:
    """
    Invalid schema payload should fail validation before service call.
    """
    payload = {
        "branching_rules": [
            {
                "rule_id": "rule_001",
                "conditions": [
                    {
                        "type": "keyword_present",
                    }
                ]
            }
        ]
    }

    response = client.put(
        "/api/studies/study_001/questions/question_001/branching-rules",
        json=payload,
    )

    assert response.status_code == 422


def test_get_study_branching_rules_returns_200(monkeypatch) -> None:
    """
    Study branching rules overview route should return normalized service payload.
    """
    async def fake_get_study_branching_rules(study_id: str):
        return {
            "study_id": study_id,
            "questions": [
                {
                    "question_id": "q1",
                    "order": 1,
                    "question": "Question one",
                    "branching_rules": [{"rule_id": "r1"}],
                }
            ],
        }

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.get_study_branching_rules",
        fake_get_study_branching_rules,
    )

    response = client.get("/api/studies/study_001/branching-rules")

    assert response.status_code == 200
    data = response.json()
    assert data["study_id"] == "study_001"
    assert len(data["questions"]) == 1
    assert data["questions"][0]["question_id"] == "q1"


def test_get_study_branching_rules_returns_500_on_service_exception(monkeypatch) -> None:
    """
    Unexpected study branching rules service error should become HTTP 500.
    """
    async def fake_get_study_branching_rules(_study_id: str):
        raise RuntimeError("db failure")

    monkeypatch.setattr(
        "convo_backend.api.routes.study_data.study_data_service.get_study_branching_rules",
        fake_get_study_branching_rules,
    )

    response = client.get("/api/studies/study_001/branching-rules")

    assert response.status_code == 500
    assert response.json()["detail"] == "Database error"