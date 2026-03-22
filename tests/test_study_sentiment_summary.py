"""
Tests for GET /api/studies/{study_id}/sentiment/summary in api_study_data.py.
Covers: empty-data schema consistency, label casing, weighted score, unique participant count.
"""

import sys
import os
import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import api_study_data
from api_study_data import app, score_to_label

client = TestClient(app)

STUDY_ID = "study-uuid-001"


def _mock_supabase(rows):
    """Return a supabase mock whose .execute() returns the given rows."""
    execute = MagicMock(return_value=MagicMock(data=rows))
    chain = MagicMock()
    chain.select.return_value = chain
    chain.eq.return_value = chain
    chain.execute = execute
    sb = MagicMock()
    sb.table.return_value = chain
    return sb


# ---------------------------------------------------------------------------
# Empty-data branch
# ---------------------------------------------------------------------------

def test_empty_study_returns_full_schema():
    """When no rows exist, all four top-level fields must be present."""
    with patch.object(api_study_data, "_get_supabase", return_value=_mock_supabase([])):
        resp = client.get(f"/api/studies/{STUDY_ID}/sentiment/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert "study_id" in body
    assert "participant_count" in body
    assert "overall_score" in body
    assert "overall_label" in body
    assert "questions" in body
    assert body["participant_count"] == 0
    assert body["questions"] == []


def test_empty_study_overall_label_matches_score_to_label():
    """Empty-data overall_label must equal score_to_label(0.0) — title case, not 'neutral'."""
    with patch.object(api_study_data, "_get_supabase", return_value=_mock_supabase([])):
        resp = client.get(f"/api/studies/{STUDY_ID}/sentiment/summary")
    body = resp.json()
    expected = score_to_label(0.0)
    assert body["overall_label"] == expected
    assert body["overall_label"] != "neutral", "should be title-case, not lowercase"


# ---------------------------------------------------------------------------
# Populated branch
# ---------------------------------------------------------------------------

def _make_rows(q_idx, participant_ids_and_scores, dominant_label="positive"):
    return [
        {
            "question_index": q_idx,
            "avg_score": score,
            "dominant_label": dominant_label,
            "participant_response_id": pid,
        }
        for pid, score in participant_ids_and_scores
    ]


def test_populated_study_weighted_score():
    """
    overall_score must be a flat mean over all participant-question data points,
    NOT the mean of per-question means.

    Q1: 3 participants @ +0.8 each
    Q2: 1 participant  @ -0.8
    Flat mean = (0.8*3 + (-0.8)*1) / 4 = 1.6/4 = 0.4
    Mean of means = (0.8 + (-0.8)) / 2 = 0.0  ← wrong
    """
    rows = (
        _make_rows(1, [("p1", 0.8), ("p2", 0.8), ("p3", 0.8)]) +
        _make_rows(2, [("p4", -0.8)])
    )
    with patch.object(api_study_data, "_get_supabase", return_value=_mock_supabase(rows)):
        resp = client.get(f"/api/studies/{STUDY_ID}/sentiment/summary")
    body = resp.json()
    assert resp.status_code == 200
    assert body["overall_score"] == pytest.approx(0.4, abs=1e-3)
    assert body["overall_score"] != pytest.approx(0.0, abs=1e-3), (
        "overall_score must not be the mean of per-question means"
    )


def test_label_distribution_per_question():
    """label_distribution must count occurrences of dominant_label across rows for a question."""
    rows = [
        {"question_index": 1, "avg_score": 0.5, "dominant_label": "positive", "participant_response_id": "p1"},
        {"question_index": 1, "avg_score": 0.3, "dominant_label": "positive", "participant_response_id": "p2"},
        {"question_index": 1, "avg_score": -0.2, "dominant_label": "negative", "participant_response_id": "p3"},
    ]
    with patch.object(api_study_data, "_get_supabase", return_value=_mock_supabase(rows)):
        resp = client.get(f"/api/studies/{STUDY_ID}/sentiment/summary")
    body = resp.json()
    q1 = body["questions"][0]
    assert q1["label_distribution"]["positive"] == 2
    assert q1["label_distribution"]["negative"] == 1


def test_participant_count_is_unique():
    """Same participant_response_id in multiple questions must be counted only once."""
    rows = [
        {"question_index": 1, "avg_score": 0.5, "dominant_label": "positive", "participant_response_id": "p1"},
        {"question_index": 2, "avg_score": 0.3, "dominant_label": "positive", "participant_response_id": "p1"},
        {"question_index": 2, "avg_score": 0.1, "dominant_label": "positive", "participant_response_id": "p2"},
    ]
    with patch.object(api_study_data, "_get_supabase", return_value=_mock_supabase(rows)):
        resp = client.get(f"/api/studies/{STUDY_ID}/sentiment/summary")
    body = resp.json()
    # p1 appears twice but is one unique participant
    assert body["participant_count"] == 2


def test_populated_label_is_title_case():
    """overall_label from populated path must match score_to_label() — title case."""
    rows = [
        {"question_index": 1, "avg_score": 0.0, "dominant_label": "neutral", "participant_response_id": "p1"},
    ]
    with patch.object(api_study_data, "_get_supabase", return_value=_mock_supabase(rows)):
        resp = client.get(f"/api/studies/{STUDY_ID}/sentiment/summary")
    body = resp.json()
    assert body["overall_label"] == score_to_label(body["overall_score"])
