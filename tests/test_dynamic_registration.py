"""
Regression tests for the dynamic question dedup/retry registration invariant.

Key invariant: _registered_dq_indices is updated ONLY after add_dynamic_question()
succeeds. A transient exception must NOT permanently blacklist the question — the
next callback fire must retry it and succeed.

The helper _run_registration() is an inline replica of the loop logic from both
_on_branch_update and the post-init catch-up, so the invariant is tested in
isolation without spinning up the full agent.
"""

import sys
import os
import pytest
from unittest.mock import MagicMock, call

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _run_registration(dq_list: list, registered_set: set, add_fn) -> None:
    """
    Inline replica of the registration loop from agent.py.
    Mirrors both _on_branch_update and the post-init catch-up site.
    """
    for dq in dq_list:
        dq_idx = dq.get("_dynamic_index")
        dq_text = dq.get("question", "").strip()
        if dq_idx and dq_text and dq_idx not in registered_set:
            try:
                add_fn(dq_text, dq_idx)
                registered_set.add(dq_idx)  # only on success
            except Exception:
                pass  # not added — will retry on next call


def _make_dq(idx: int, text: str = "") -> dict:
    return {"_dynamic_index": idx, "question": text or f"Question {idx}?"}


# ---------------------------------------------------------------------------
# Success path
# ---------------------------------------------------------------------------

def test_success_registers_question():
    """Successful call → dq_idx in registered_set, add_fn called once."""
    add_fn = MagicMock()
    registered = set()
    _run_registration([_make_dq(1)], registered, add_fn)

    assert 1 in registered
    add_fn.assert_called_once_with("Question 1?", 1)


# ---------------------------------------------------------------------------
# Retry-after-failure
# ---------------------------------------------------------------------------

def test_failure_does_not_blacklist_question():
    """
    First call raises → dq_idx NOT added to registered_set.
    Second call (re-fire) succeeds → dq_idx now in registered_set.
    add_fn is called twice total.
    """
    add_fn = MagicMock(side_effect=[RuntimeError("transient"), None])
    registered = set()
    dq_list = [_make_dq(1)]

    # First fire — fails
    _run_registration(dq_list, registered, add_fn)
    assert 1 not in registered, "Failed registration must not blacklist the question"

    # Second fire — succeeds
    _run_registration(dq_list, registered, add_fn)
    assert 1 in registered
    assert add_fn.call_count == 2


# ---------------------------------------------------------------------------
# Dedup: duplicate callback calls
# ---------------------------------------------------------------------------

def test_duplicate_callback_no_double_registration():
    """
    _on_branch_update fires twice with the same dq list.
    add_fn must be called exactly once per unique dq_idx.
    """
    add_fn = MagicMock()
    registered = set()
    dq_list = [_make_dq(1), _make_dq(2)]

    _run_registration(dq_list, registered, add_fn)
    _run_registration(dq_list, registered, add_fn)  # second fire — already registered

    assert registered == {1, 2}
    assert add_fn.call_count == 2  # not 4


# ---------------------------------------------------------------------------
# Partial failure isolation
# ---------------------------------------------------------------------------

def test_partial_failure_does_not_block_other_questions():
    """
    Q1 succeeds, Q2 raises, Q3 succeeds.
    Q1 and Q3 in registered_set; Q2 NOT in set (can retry).
    add_fn called 3 times (1 per question, partial failure does not abort loop).
    """
    add_fn = MagicMock(side_effect=[None, RuntimeError("Q2 fail"), None])
    registered = set()
    dq_list = [_make_dq(1), _make_dq(2), _make_dq(3)]

    _run_registration(dq_list, registered, add_fn)

    assert 1 in registered
    assert 2 not in registered, "Q2 failed — must remain retryable"
    assert 3 in registered
    assert add_fn.call_count == 3


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

def test_empty_question_text_skipped():
    """dq with empty question text → add_fn never called, registered_set unchanged."""
    add_fn = MagicMock()
    registered = set()
    _run_registration([{"_dynamic_index": 1, "question": "   "}], registered, add_fn)

    assert len(registered) == 0
    add_fn.assert_not_called()


def test_missing_dynamic_index_skipped():
    """dq with no _dynamic_index → add_fn never called."""
    add_fn = MagicMock()
    registered = set()
    _run_registration([{"question": "Some question?"}], registered, add_fn)

    assert len(registered) == 0
    add_fn.assert_not_called()
