"""
test_discussion_guide_api
=========================

FastAPI integration tests for Discussion Guide API.

Covers:
1. Create → returns ID
2. Update in DRAFT → 200
3. Update after APPROVED → 400
4. Approve empty → 400
5. Approve valid → 200
6. Apply before approve → 400
7. Apply after approve → 200
8. Apply twice → 400
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from convo_backend.discussion_guide.api import (
    register_discussion_guide_routes,
)
from convo_backend.core.dependencies import get_supabase_client


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeTable:
    def __init__(self, storage: list[dict]):
        self.storage = storage
        self._filters: list[tuple[str, str, object]] = []
        self._order_key: str | None = None
        self._order_desc: bool = False
        self._update_payload: dict | None = None
        self._insert_payload: dict | list[dict] | None = None
        self._is_delete: bool = False

    def insert(self, data):
        self._insert_payload = data
        return self

    def select(self, *_fields):
        return self

    def update(self, data):
        self._update_payload = data
        return self

    def delete(self):
        self._is_delete = True
        return self

    def eq(self, key, value):
        self._filters.append(("eq", key, value))
        return self

    def in_(self, key, values):
        self._filters.append(("in", key, list(values)))
        return self

    def order(self, key, desc=False):
        self._order_key = key
        self._order_desc = desc
        return self

    def _matches(self, row: dict) -> bool:
        for op, key, value in self._filters:
            if op == "eq":
                if row.get(key) != value:
                    return False
            elif op == "in":
                if row.get(key) not in value:
                    return False
        return True

    def _reset(self) -> None:
        self._filters = []
        self._order_key = None
        self._order_desc = False
        self._update_payload = None
        self._insert_payload = None
        self._is_delete = False

    def execute(self):
        if self._insert_payload is not None:
            if isinstance(self._insert_payload, list):
                self.storage.extend(self._insert_payload)
                result = self._insert_payload
            else:
                self.storage.append(self._insert_payload)
                result = [self._insert_payload]

            self._reset()
            return FakeResponse(result)

        matched_rows = [row for row in self.storage if self._matches(row)]

        if self._update_payload is not None:
            for row in matched_rows:
                row.update(self._update_payload)

            result = matched_rows
            self._reset()
            return FakeResponse(result)

        if self._is_delete:
            self.storage[:] = [row for row in self.storage if not self._matches(row)]
            self._reset()
            return FakeResponse([])

        result = list(matched_rows)

        if self._order_key is not None:
            result.sort(
                key=lambda row: row.get(self._order_key, 0) if row.get(self._order_key) is not None else 0,
                reverse=self._order_desc,
            )

        self._reset()
        return FakeResponse(result)


class FakeSupabase:
    def __init__(self):
        self.db = {
            "discussion_guides": [],
            "discussion_guide_sections": [],
            "discussion_guide_questions": [],
            "discussion_guide_versions": [],
            "discussion_guide_comments": [],
            "discussion_guide_lines": [],
            "discussion_guide_review_invitations": [],
            "discussion_guide_external_reviewers": [],
            "discussion_guide_review_sessions": [],
            "discussion_guide_line_comments": [],
            "studies": [],
        }

    def table(self, name: str):
        if name not in self.db:
            raise KeyError(name)
        return FakeTable(self.db[name])


@pytest.fixture
def fake_db():
    return FakeSupabase()


@pytest.fixture
def client(fake_db):
    app = FastAPI()
    register_discussion_guide_routes(app)
    app.dependency_overrides[get_supabase_client] = lambda: fake_db
    return TestClient(app)


def add_valid_question_structure(fake_db: FakeSupabase, guide_id: str) -> None:
    fake_db.db["discussion_guide_sections"].append(
        {
            "id": "s1",
            "guide_id": guide_id,
            "title": "Section",
            "goal": "Goal",
            "context": "Context",
            "order": 0,
        }
    )

    fake_db.db["discussion_guide_questions"].append(
        {
            "id": "q1",
            "section_id": "s1",
            "text": "Question?",
            "is_follow_up": False,
            "estimated_seconds": 60,
            "order": 0,
        }
    )


def add_study(fake_db: FakeSupabase, study_id: str = "study1") -> None:
    fake_db.db["studies"].append(
        {
            "id": study_id,
            "discussion_guide_id": None,
            "applied_at": None,
        }
    )


def test_create_returns_id(client):
    response = client.post(
        "/discussion-guides",
        json={"title": "My Guide"},
    )

    assert response.status_code == 200
    body = response.json()
    assert "id" in body
    assert isinstance(body["id"], str)
    assert body["id"]


def test_update_in_draft_ok(client):
    create = client.post(
        "/discussion-guides",
        json={"title": "Draft Guide"},
    )
    guide_id = create.json()["id"]

    update = client.put(
        f"/discussion-guides/{guide_id}",
        json={"title": "Updated Title"},
    )

    assert update.status_code == 200
    assert update.json()["status"] == "updated"


def test_update_after_approved_returns_400(client, fake_db):
    create = client.post(
        "/discussion-guides",
        json={"title": "Guide"},
    )
    guide_id = create.json()["id"]

    add_valid_question_structure(fake_db, guide_id)

    approve = client.post(
        f"/discussion-guides/{guide_id}/approve",
        json={"approved_by": "admin"},
    )
    assert approve.status_code == 200

    update = client.put(
        f"/discussion-guides/{guide_id}",
        json={"title": "Should Fail"},
    )

    assert update.status_code == 400


def test_approve_empty_returns_400(client):
    create = client.post(
        "/discussion-guides",
        json={"title": "Empty Guide"},
    )
    guide_id = create.json()["id"]

    response = client.post(
        f"/discussion-guides/{guide_id}/approve",
        json={"approved_by": "admin"},
    )

    assert response.status_code == 400


def test_approve_valid_returns_200(client, fake_db):
    create = client.post(
        "/discussion-guides",
        json={"title": "Guide"},
    )
    guide_id = create.json()["id"]

    add_valid_question_structure(fake_db, guide_id)

    response = client.post(
        f"/discussion-guides/{guide_id}/approve",
        json={"approved_by": "admin"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"


def test_apply_before_approve_returns_400(client):
    create = client.post(
        "/discussion-guides",
        json={"title": "Guide"},
    )
    guide_id = create.json()["id"]

    response = client.post(
        f"/discussion-guides/{guide_id}/apply",
        json={"study_id": "study1"},
    )

    assert response.status_code == 400


def test_apply_after_approve_returns_200(client, fake_db):
    create = client.post(
        "/discussion-guides",
        json={"title": "Guide"},
    )
    guide_id = create.json()["id"]

    add_valid_question_structure(fake_db, guide_id)
    add_study(fake_db, "study1")

    approve = client.post(
        f"/discussion-guides/{guide_id}/approve",
        json={"approved_by": "admin"},
    )
    assert approve.status_code == 200

    response = client.post(
        f"/discussion-guides/{guide_id}/apply",
        json={"study_id": "study1"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "applied"

    study_row = fake_db.db["studies"][0]
    assert study_row["discussion_guide_id"] == guide_id
    assert study_row["applied_at"] is not None


def test_apply_twice_returns_400(client, fake_db):
    create = client.post(
        "/discussion-guides",
        json={"title": "Guide"},
    )
    guide_id = create.json()["id"]

    add_valid_question_structure(fake_db, guide_id)
    add_study(fake_db, "study1")

    approve = client.post(
        f"/discussion-guides/{guide_id}/approve",
        json={"approved_by": "admin"},
    )
    assert approve.status_code == 200

    first_apply = client.post(
        f"/discussion-guides/{guide_id}/apply",
        json={"study_id": "study1"},
    )
    assert first_apply.status_code == 200

    second = client.post(
        f"/discussion-guides/{guide_id}/apply",
        json={"study_id": "study1"},
    )

    assert second.status_code == 400
