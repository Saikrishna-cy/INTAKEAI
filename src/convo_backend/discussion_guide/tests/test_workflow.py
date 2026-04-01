# test_workflow.py

import pytest
from convo_backend.discussion_guide.lifecycle import (
    move_to_review,
    approve_guide,
    apply_guide,
    ensure_editable,
)


def test_valid_transition(simple_guide):
    move_to_review(simple_guide)
    approve_guide(simple_guide)
    apply_guide(simple_guide)

    assert simple_guide.workflow_state.value == "APPLIED"


def test_invalid_edit_after_approval(simple_guide):
    move_to_review(simple_guide)
    approve_guide(simple_guide)

    with pytest.raises(Exception):
        ensure_editable(simple_guide)