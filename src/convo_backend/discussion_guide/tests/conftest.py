# src/convo_backend/discussion_guide/tests/conftest.py

import pytest
from convo_backend.discussion_guide.parser import parse_discussion_guide


@pytest.fixture
def simple_guide():
    raw = """
    ## Section A
    Goal: Understand reactions

    How did you feel?
    Why?
    What else?
    """
    return parse_discussion_guide(raw)


@pytest.fixture
def large_guide():
    raw = """
    ## Big Section
    Goal: Deep dive
    """ + "\n".join([f"Question {i}?" for i in range(25)])

    return parse_discussion_guide(raw)


@pytest.fixture
def smoke_raw_markdown():
    return """
    ## Introduction
    Goal: Understand reactions
    Context: Users recently tried the product

    What was your first impression?
    Why?
    """