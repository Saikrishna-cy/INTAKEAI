"""
Tests for persist_to_analysis_tables() in sentiment_storage.py.
Covers: correct upsert fields, question_id_map filtering, and failure handling.
"""

import sys
import os
import pytest
from unittest.mock import AsyncMock, MagicMock, call

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convo_backend.storage.supabase.sentiment_storage import persist_to_analysis_tables

PARTICIPANT_ID = "part-uuid-001"
Q_UUID_1 = "q-uuid-001"
Q_UUID_2 = "q-uuid-002"

REPORT = {
    "overall_score": 0.65,
    "per_question": {
        1: {"avg_score": 0.70, "dominant_label": "positive"},
        2: {"avg_score": -0.30, "dominant_label": "negative"},
    },
}

QUESTION_ID_MAP = {1: Q_UUID_1, 2: Q_UUID_2}


def _make_supabase():
    """Build a minimal async Supabase mock that chains .table().upsert().execute()."""
    execute = AsyncMock(return_value=MagicMock())
    upsert = MagicMock(return_value=MagicMock(execute=execute))
    table = MagicMock(return_value=MagicMock(upsert=upsert))
    sb = MagicMock()
    sb.table = table
    return sb, table, upsert, execute


@pytest.mark.asyncio
async def test_writes_correct_participant_row():
    sb, table, upsert, execute = _make_supabase()
    await persist_to_analysis_tables(sb, PARTICIPANT_ID, REPORT, QUESTION_ID_MAP)

    # First call: Analysis_Participant
    first_upsert_call = upsert.call_args_list[0]
    payload = first_upsert_call[0][0]
    assert payload["Participant_id"] == PARTICIPANT_ID
    assert payload["sentiment"] == pytest.approx(0.65)


@pytest.mark.asyncio
async def test_writes_correct_question_rows():
    sb, table, upsert, execute = _make_supabase()
    await persist_to_analysis_tables(sb, PARTICIPANT_ID, REPORT, QUESTION_ID_MAP)

    # Second call: Analysis_questions
    second_upsert_call = upsert.call_args_list[1]
    q_rows = second_upsert_call[0][0]
    assert len(q_rows) == 2

    by_qid = {r["question_id"]: r for r in q_rows}
    assert by_qid[Q_UUID_1]["Participant_id"] == PARTICIPANT_ID
    assert by_qid[Q_UUID_1]["Sentiment"] == pytest.approx(0.70)
    assert by_qid[Q_UUID_2]["Participant_id"] == PARTICIPANT_ID
    assert by_qid[Q_UUID_2]["Sentiment"] == pytest.approx(-0.30)


@pytest.mark.asyncio
async def test_skips_questions_not_in_id_map():
    """Questions whose index is absent from question_id_map must not appear in q_rows."""
    sb, table, upsert, execute = _make_supabase()
    partial_map = {1: Q_UUID_1}  # q_idx=2 has no UUID
    await persist_to_analysis_tables(sb, PARTICIPANT_ID, REPORT, partial_map)

    second_upsert_call = upsert.call_args_list[1]
    q_rows = second_upsert_call[0][0]
    assert len(q_rows) == 1
    assert q_rows[0]["question_id"] == Q_UUID_1


@pytest.mark.asyncio
async def test_propagates_participant_insert_failure():
    """Exception from Analysis_Participant upsert must propagate out of the function."""
    execute_fail = AsyncMock(side_effect=RuntimeError("DB down"))
    upsert_fail = MagicMock(return_value=MagicMock(execute=execute_fail))
    sb = MagicMock()
    sb.table = MagicMock(return_value=MagicMock(upsert=upsert_fail))

    with pytest.raises(RuntimeError, match="DB down"):
        await persist_to_analysis_tables(sb, PARTICIPANT_ID, REPORT, QUESTION_ID_MAP)


@pytest.mark.asyncio
async def test_logs_question_insert_failure_without_raising(caplog):
    """Analysis_questions write failures should be logged but not propagated."""
    ok_execute = AsyncMock(return_value=MagicMock())
    fail_execute = AsyncMock(side_effect=RuntimeError("constraint violation"))

    call_count = 0

    def upsert_side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return MagicMock(execute=ok_execute)     # Analysis_Participant OK
        return MagicMock(execute=fail_execute)       # Analysis_questions fails

    sb = MagicMock()
    sb.table = MagicMock(return_value=MagicMock(upsert=MagicMock(side_effect=upsert_side_effect)))

    await persist_to_analysis_tables(sb, PARTICIPANT_ID, REPORT, QUESTION_ID_MAP)
    assert "Failed to write Analysis_questions" in caplog.text
    assert "constraint violation" in caplog.text


@pytest.mark.asyncio
async def test_no_op_on_empty_report():
    """Empty report must not trigger any DB calls."""
    sb, table, upsert, execute = _make_supabase()
    await persist_to_analysis_tables(sb, PARTICIPANT_ID, {}, QUESTION_ID_MAP)
    table.assert_not_called()
