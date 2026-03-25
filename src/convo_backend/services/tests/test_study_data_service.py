from __future__ import annotations

from types import SimpleNamespace

import pytest

from convo_backend.services.study_data_service import StudyDataService


class FakeQuery:
    """
    Minimal Supabase query-chain double.

    Supports:
    - select(...)
    - eq(...)
    - order(...)
    - update(...)
    - execute()

    Important behavior
    ------------------
    Query execution order is tracked per table by FakeSupabase so repeated
    calls like supabase.table("studies_questions") ... execute() can return
    different responses across multiple service operations.
    """

    def __init__(self, supabase: "FakeSupabase", table_name: str):
        self._supabase = supabase
        self._table_name = table_name
        self._updated_payload = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def update(self, payload):
        self._updated_payload = payload
        return self

    def execute(self):
        data = self._supabase.next_response(self._table_name)
        return SimpleNamespace(data=data)


class FakeSupabase:
    """
    Minimal Supabase client double keyed by table name.

    responses_by_table format
    -------------------------
    {
        "table_name": [
            [<response for first execute on this table>],
            [<response for second execute on this table>],
        ]
    }
    """

    def __init__(self, responses_by_table: dict[str, list[list[dict]]]):
        self._responses_by_table = responses_by_table
        self._step_index_by_table: dict[str, int] = {}

    def table(self, table_name: str):
        return FakeQuery(self, table_name)

    def next_response(self, table_name: str):
        table_responses = self._responses_by_table.get(table_name, [])
        step_index = self._step_index_by_table.get(table_name, 0)

        if step_index >= len(table_responses):
            data = []
        else:
            data = table_responses[step_index]

        self._step_index_by_table[table_name] = step_index + 1
        return data


@pytest.mark.asyncio
async def test_get_participant_sentiment_returns_found_payload() -> None:
    """
    Participant sentiment fetch should:
    - combine aggregate and utterance rows
    - compute overall_score
    - mark found=True
    """
    service = StudyDataService()
    service._supabase = FakeSupabase(
        {
            "question_sentiment_aggregates": [[
                {
                    "question_index": 1,
                    "question_id": "q1",
                    "avg_score": 0.6,
                    "dominant_label": "positive",
                    "utterance_count": 2,
                },
                {
                    "question_index": 2,
                    "question_id": "q2",
                    "avg_score": -0.2,
                    "dominant_label": "negative",
                    "utterance_count": 1,
                },
            ]],
            "interview_sentiment_results": [[
                {
                    "question_index": 1,
                    "sentiment_label": "positive",
                    "sentiment_score": 0.8,
                    "confidence": 0.9,
                    "spoken_at": "2026-03-19T10:00:00Z",
                },
                {
                    "question_index": 1,
                    "sentiment_label": "neutral",
                    "sentiment_score": 0.4,
                    "confidence": 0.7,
                    "spoken_at": "2026-03-19T10:01:00Z",
                },
                {
                    "question_index": 2,
                    "sentiment_label": "negative",
                    "sentiment_score": -0.2,
                    "confidence": 0.8,
                    "spoken_at": "2026-03-19T10:02:00Z",
                },
            ]],
        }
    )

    result = await service.get_participant_sentiment("participant_001")

    assert result["participant_response_id"] == "participant_001"
    assert result["found"] is True
    assert result["overall_score"] == 0.2
    assert len(result["questions"]) == 2

    q1 = result["questions"][0]
    assert q1["question_index"] == 1
    assert q1["question_id"] == "q1"
    assert q1["avg_score"] == 0.6
    assert q1["dominant_label"] == "positive"
    assert q1["utterance_count"] == 2
    assert len(q1["utterances"]) == 2

    q2 = result["questions"][1]
    assert q2["question_index"] == 2
    assert len(q2["utterances"]) == 1


@pytest.mark.asyncio
async def test_get_participant_sentiment_returns_not_found_shape_when_empty() -> None:
    """
    If no aggregate rows exist, the service should return found=False
    with an empty questions list.
    """
    service = StudyDataService()
    service._supabase = FakeSupabase(
        {
            "question_sentiment_aggregates": [[]],
            "interview_sentiment_results": [[]],
        }
    )

    result = await service.get_participant_sentiment("participant_404")

    assert result == {
        "participant_response_id": "participant_404",
        "overall_score": 0.0,
        "questions": [],
        "found": False,
    }


@pytest.mark.asyncio
async def test_get_study_sentiment_summary_aggregates_by_question() -> None:
    """
    Study sentiment summary should aggregate:
    - mean_score per question
    - participant_count per question
    - label distribution
    - overall unique participant_count
    """
    service = StudyDataService()
    service._supabase = FakeSupabase(
        {
            "question_sentiment_aggregates": [[
                {
                    "question_index": 1,
                    "avg_score": 0.6,
                    "dominant_label": "positive",
                    "participant_response_id": "p1",
                },
                {
                    "question_index": 1,
                    "avg_score": 0.2,
                    "dominant_label": "neutral",
                    "participant_response_id": "p2",
                },
                {
                    "question_index": 2,
                    "avg_score": -0.5,
                    "dominant_label": "negative",
                    "participant_response_id": "p1",
                },
            ]]
        }
    )

    result = await service.get_study_sentiment_summary("study_001")

    assert result["study_id"] == "study_001"
    assert result["participant_count"] == 2
    assert len(result["questions"]) == 2

    q1 = result["questions"][0]
    assert q1["question_index"] == 1
    assert q1["mean_score"] == 0.4
    assert q1["participant_count"] == 2
    assert q1["label_distribution"] == {"positive": 1, "neutral": 1}

    q2 = result["questions"][1]
    assert q2["question_index"] == 2
    assert q2["mean_score"] == -0.5
    assert q2["participant_count"] == 1
    assert q2["label_distribution"] == {"negative": 1}


@pytest.mark.asyncio
async def test_get_study_sentiment_summary_returns_empty_shape_when_no_rows() -> None:
    """
    Empty study summary should return zero participant_count and empty questions.
    """
    service = StudyDataService()
    service._supabase = FakeSupabase(
        {"question_sentiment_aggregates": [[]]}
    )

    result = await service.get_study_sentiment_summary("study_empty")

    assert result == {
        "study_id": "study_empty",
        "participant_count": 0,
        "questions": [],
    }


@pytest.mark.asyncio
async def test_get_question_branching_rules_returns_rules_when_found() -> None:
    """
    Question branching rules fetch should return normalized payload when the
    question exists.
    """
    service = StudyDataService()
    service._supabase = FakeSupabase(
        {
            "studies_questions": [[
                {
                    "id": "question_001",
                    "branching_rules": [{"rule_id": "r1", "skip_questions": [3]}],
                }
            ]]
        }
    )

    result = await service.get_question_branching_rules("study_001", "question_001")

    assert result == {
        "question_id": "question_001",
        "branching_rules": [{"rule_id": "r1", "skip_questions": [3]}],
    }


@pytest.mark.asyncio
async def test_get_question_branching_rules_returns_none_when_missing() -> None:
    """
    Missing question should return None from service layer.
    """
    service = StudyDataService()
    service._supabase = FakeSupabase(
        {"studies_questions": [[]]}
    )

    result = await service.get_question_branching_rules("study_001", "missing_question")

    assert result is None


@pytest.mark.asyncio
async def test_set_question_branching_rules_updates_and_returns_payload() -> None:
    """
    Branching rule update should:
    - verify question exists
    - write updated rules
    - return updated payload
    """
    rules_payload = [
        {
            "rule_id": "rule_001",
            "conditions": [{"type": "sentiment_below", "threshold": -0.2}],
            "skip_questions": [4],
            "condition_logic": "AND",
            "add_questions": None,
            "goto_question": None,
            "priority": 0,
        }
    ]

    service = StudyDataService()
    service._supabase = FakeSupabase(
        {
            "studies_questions": [
                [{"id": "question_001"}],
                [{"id": "question_001", "branching_rules": rules_payload}],
            ]
        }
    )

    result = await service.set_question_branching_rules(
        study_id="study_001",
        question_id="question_001",
        rules_payload=rules_payload,
    )

    assert result == {
        "question_id": "question_001",
        "branching_rules": rules_payload,
    }


@pytest.mark.asyncio
async def test_set_question_branching_rules_returns_none_when_question_missing() -> None:
    """
    Update should return None when the question does not exist in the study.
    """
    service = StudyDataService()
    service._supabase = FakeSupabase(
        {"studies_questions": [[]]}
    )

    result = await service.set_question_branching_rules(
        study_id="study_001",
        question_id="missing_question",
        rules_payload=[{"rule_id": "rule_001"}],
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_study_branching_rules_returns_overview() -> None:
    """
    Study branching rules overview should return ordered question rows with
    normalized branching_rules defaults.
    """
    service = StudyDataService()
    service._supabase = FakeSupabase(
        {
            "studies_questions": [[
                {
                    "id": "q1",
                    "order": 1,
                    "question": "Question one",
                    "branching_rules": [{"rule_id": "r1"}],
                },
                {
                    "id": "q2",
                    "order": 2,
                    "question": "Question two",
                    "branching_rules": None,
                },
            ]]
        }
    )

    result = await service.get_study_branching_rules("study_001")

    assert result == {
        "study_id": "study_001",
        "questions": [
            {
                "question_id": "q1",
                "order": 1,
                "question": "Question one",
                "branching_rules": [{"rule_id": "r1"}],
            },
            {
                "question_id": "q2",
                "order": 2,
                "question": "Question two",
                "branching_rules": [],
            },
        ],
    }