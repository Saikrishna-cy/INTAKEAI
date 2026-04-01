"""
tests.test_repository_guide_lines
=================================

Tests for guide line persistence in repository.py.

Goals:
- Validate save_guide_lines persists rows
- Validate get_guide_lines returns ordered GuideLine objects
- Validate get_line_by_id returns one GuideLine
"""

from types import SimpleNamespace

import pytest

from convo_backend.discussion_guide.models import (
    GuideLine,
    LineType,
)
from convo_backend.discussion_guide.repository import (
    save_guide_lines,
    get_guide_lines,
    get_line_by_id,
)


class MockQuery:
    def __init__(self, table_name: str, db):
        self.table_name = table_name
        self.db = db
        self._selected = None
        self._filters = {}
        self._order_by = None
        self._delete_mode = False
        self._insert_payload = None

    def select(self, fields):
        self._selected = fields
        return self

    def eq(self, key, value):
        self._filters[key] = value
        return self

    def order(self, field, desc=False):
        self._order_by = (field, desc)
        return self

    def delete(self):
        self._delete_mode = True
        return self

    def insert(self, payload):
        self._insert_payload = payload
        return self

    def execute(self):
        table = self.db.setdefault(self.table_name, [])

        if self._delete_mode:
            filtered = []
            for row in table:
                matches = all(row.get(k) == v for k, v in self._filters.items())
                if not matches:
                    filtered.append(row)
            self.db[self.table_name] = filtered
            return SimpleNamespace(data=[])

        if self._insert_payload is not None:
            if isinstance(self._insert_payload, list):
                table.extend(self._insert_payload)
            else:
                table.append(self._insert_payload)
            self.db[self.table_name] = table
            return SimpleNamespace(data=self._insert_payload)

        data = table
        for key, value in self._filters.items():
            data = [row for row in data if row.get(key) == value]

        if self._order_by:
            field, desc = self._order_by
            data = sorted(
                data,
                key=lambda row: row.get(field, 0) if row.get(field) is not None else 0,
                reverse=desc,
            )

        return SimpleNamespace(data=data)


class MockSupabase:
    def __init__(self):
        self.db = {}

    def table(self, name: str):
        return MockQuery(name, self.db)


def make_line(
    guide_id: str,
    section_id: str,
    line_number: int,
    text: str,
    line_type: LineType,
    anchor_key: str,
    line_id: str,
    guide_version_number: int = 1,
) -> GuideLine:
    return GuideLine(
        id=line_id,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
        section_id=section_id,
        line_number=line_number,
        text=text,
        line_type=line_type,
        anchor_key=anchor_key,
    )


@pytest.mark.asyncio
async def test_save_guide_lines_persists_rows():
    supabase = MockSupabase()

    guide_id = "guide-1"
    section_id = "section-1"
    guide_version_number = 1

    lines = [
        make_line(
            guide_id=guide_id,
            section_id=section_id,
            line_number=1,
            text="Introduction",
            line_type=LineType.SECTION_TITLE,
            anchor_key="section_title_abc",
            line_id="line-1",
            guide_version_number=guide_version_number,
        ),
        make_line(
            guide_id=guide_id,
            section_id=section_id,
            line_number=2,
            text="Understand background",
            line_type=LineType.GOAL,
            anchor_key="goal_def",
            line_id="line-2",
            guide_version_number=guide_version_number,
        ),
    ]

    await save_guide_lines(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
        lines=lines,
    )

    stored = supabase.db["discussion_guide_lines"]

    assert len(stored) == 2
    assert stored[0]["guide_id"] == guide_id
    assert stored[0]["guide_version_number"] == 1
    assert stored[0]["line_number"] == 1
    assert stored[1]["line_type"] == LineType.GOAL.value


@pytest.mark.asyncio
async def test_get_guide_lines_returns_ordered_domain_objects():
    supabase = MockSupabase()

    supabase.db["discussion_guide_lines"] = [
        {
            "id": "line-2",
            "guide_id": "guide-1",
            "guide_version_number": 1,
            "section_id": "section-1",
            "line_number": 2,
            "text": "Goal line",
            "line_type": "GOAL",
            "anchor_key": "goal_bbb",
        },
        {
            "id": "line-1",
            "guide_id": "guide-1",
            "guide_version_number": 1,
            "section_id": "section-1",
            "line_number": 1,
            "text": "Section title",
            "line_type": "SECTION_TITLE",
            "anchor_key": "section_aaa",
        },
    ]

    lines = await get_guide_lines(
        supabase=supabase,
        guide_id="guide-1",
        guide_version_number=1,
    )

    assert len(lines) == 2
    assert lines[0].line_number == 1
    assert lines[0].text == "Section title"
    assert lines[0].line_type == LineType.SECTION_TITLE
    assert lines[0].guide_version_number == 1
    assert lines[1].line_number == 2
    assert lines[1].line_type == LineType.GOAL


@pytest.mark.asyncio
async def test_get_line_by_id_returns_single_line():
    supabase = MockSupabase()

    supabase.db["discussion_guide_lines"] = [
        {
            "id": "line-1",
            "guide_id": "guide-1",
            "guide_version_number": 1,
            "section_id": "section-1",
            "line_number": 1,
            "text": "Section title",
            "line_type": "SECTION_TITLE",
            "anchor_key": "section_aaa",
        }
    ]

    line = await get_line_by_id(
        supabase=supabase,
        line_id="line-1",
    )

    assert line is not None
    assert line.id == "line-1"
    assert line.line_number == 1
    assert line.guide_version_number == 1
    assert line.line_type == LineType.SECTION_TITLE


@pytest.mark.asyncio
async def test_get_line_by_id_returns_none_when_missing():
    supabase = MockSupabase()
    supabase.db["discussion_guide_lines"] = []

    line = await get_line_by_id(
        supabase=supabase,
        line_id="missing-line",
    )

    assert line is None
