from __future__ import annotations

import pytest

from convo_backend.storage.supabase.research_assistant_storage import (
    ResearchAssistantStorage,
)


class FakeQuery:
    def __init__(self, client, table_name: str):
        self.client = client
        self.table_name = table_name

    def select(self, _fields):
        return self

    def eq(self, key, value):
        self.client.ops.append(("eq", self.table_name, key, value))
        return self

    def in_(self, key, value):
        self.client.ops.append(("in", self.table_name, key, value))
        return self

    def order(self, key, desc=False):
        self.client.ops.append(("order", self.table_name, key, desc))
        return self

    def limit(self, value):
        self.client.ops.append(("limit", self.table_name, value))
        return self

    def execute(self):
        class Response:
            def __init__(self, data):
                self.data = data

        data = self.client.responses.get(self.table_name, [])
        return Response(data)


class FakeSupabase:
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.ops = []

    def table(self, table_name: str):
        self.ops.append(("table", table_name))
        return FakeQuery(self, table_name)


@pytest.mark.asyncio
async def test_get_datasets_by_ids_returns_normalized_rows() -> None:
    supabase = FakeSupabase(
        responses={
            "studies": [
                {
                    "id": "study_001",
                    "account_id": "account_001",
                    "project_id": "project_001",
                    "title": "Study One",
                }
            ]
        }
    )
    storage = ResearchAssistantStorage(supabase=supabase)

    result = await storage.get_datasets_by_ids(
        account_id="account_001",
        dataset_ids=["study_001"],
        actor_user_id="user_001",
    )

    assert len(result) == 1
    assert result[0]["dataset_id"] == "study_001"
    assert result[0]["study_id"] == "study_001"
    assert result[0]["account_id"] == "account_001"
    assert result[0]["project_id"] == "project_001"
    assert result[0]["title"] == "Study One"
    assert result[0]["selector_mode"] == "study_id"


@pytest.mark.asyncio
async def test_get_transcript_by_response_id_returns_transcript_dict() -> None:
    supabase = FakeSupabase(
        responses={
            "studies_participant_responses": [
                {
                    "study_id": "study_001",
                    "transcript": {
                        "utterances": [{"text": "hello world"}]
                    },
                }
            ]
        }
    )
    storage = ResearchAssistantStorage(supabase=supabase)

    result = await storage.get_transcript_by_response_id("response_001")

    assert result == {"utterances": [{"text": "hello world"}]}


@pytest.mark.asyncio
async def test_get_transcript_by_response_id_returns_none_on_study_mismatch() -> None:
    supabase = FakeSupabase(
        responses={
            "studies_participant_responses": [
                {
                    "study_id": "study_001",
                    "transcript": {
                        "utterances": [{"text": "hello world"}]
                    },
                }
            ]
        }
    )
    storage = ResearchAssistantStorage(supabase=supabase)

    result = await storage.get_transcript_by_response_id(
        "response_001",
        study_id="study_other",
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_candidate_responses_for_studies_returns_normalized_records() -> None:
    supabase = FakeSupabase(
        responses={
            "studies": [
                {
                    "id": "study_001",
                    "account_id": "account_001",
                    "project_id": "project_001",
                    "title": "Study One",
                }
            ],
            "studies_participant_responses": [
                {
                    "id": "response_001",
                    "study_id": "study_001",
                    "language": "en",
                    "transcript": {"utterances": [{"text": "setup was confusing"}]},
                    "created_at": "2026-03-27T10:00:00Z",
                }
            ],
        }
    )
    storage = ResearchAssistantStorage(supabase=supabase)

    result = await storage.get_candidate_responses_for_studies(
        study_ids=["study_001"],
        limit_per_study=5,
    )

    assert len(result) == 1
    row = result[0]
    assert row["response_id"] == "response_001"
    assert row["study_id"] == "study_001"
    assert row["dataset_id"] == "study_001"
    assert row["account_id"] == "account_001"
    assert row["project_id"] == "project_001"
    assert row["study_title"] == "Study One"
    assert row["source_type"] == "transcript"
    assert row["selector_mode"] == "study_id"
    assert row["transcript"] == {"utterances": [{"text": "setup was confusing"}]}
