from __future__ import annotations

import pytest

from convo_backend.services.word_timestamp_service import WordTimestampService


@pytest.fixture
def service() -> WordTimestampService:
    return WordTimestampService()


def test_extract_timestamps_returns_failure_for_empty_selected_text(
    service: WordTimestampService,
) -> None:
    """
    selected_text is required and should fail fast when blank.
    """
    result = service.extract_timestamps("   ", {})

    assert result == {
        "success": False,
        "start_time": None,
        "end_time": None,
        "confidence": 0.0,
        "match_strategy": "none",
        "error": "selected_text is required",
    }


def test_extract_timestamps_returns_failure_for_non_dict_transcript(
    service: WordTimestampService,
) -> None:
    """
    Transcript payload must be a dictionary.
    """
    result = service.extract_timestamps("hello world", ["not", "a", "dict"])

    assert result["success"] is False
    assert result["match_strategy"] == "none"
    assert result["error"] == "transcript must be a dictionary"


def test_extract_timestamps_returns_failure_when_no_utterances_found(
    service: WordTimestampService,
) -> None:
    """
    Unsupported or empty transcript shapes should fail clearly.
    """
    transcript = {"body": {"payload": {"transcription": {"utterances": []}}}}

    result = service.extract_timestamps("hello world", transcript)

    assert result["success"] is False
    assert result["error"] == "No utterances found in transcript"


def test_extract_timestamps_returns_failure_when_no_word_arrays_exist(
    service: WordTimestampService,
) -> None:
    """
    Utterances without words arrays should not be guessed at this layer.
    """
    transcript = {
        "utterances": [
            {"text": "hello world"},
            {"text": "another utterance"},
        ]
    }

    result = service.extract_timestamps("hello world", transcript)

    assert result["success"] is False
    assert result["error"] == "No word-level timestamps found in transcript"


def test_extract_timestamps_returns_failure_when_selected_text_has_no_matchable_tokens(
    service: WordTimestampService,
) -> None:
    """
    Pure punctuation or otherwise unmatchable input should fail explicitly.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "hello", "start": 1.0, "end": 1.3},
                    {"word": "world", "start": 1.3, "end": 1.7},
                ]
            }
        ]
    }

    result = service.extract_timestamps("!!! ???", transcript)

    assert result["success"] is False
    assert result["error"] == "selected_text does not contain matchable tokens"


def test_extract_timestamps_exact_match_on_flat_utterance_list(
    service: WordTimestampService,
) -> None:
    """
    Exact contiguous word match should return exact timestamps with confidence 1.0.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "I", "start": 0.0, "end": 0.1},
                    {"word": "love", "start": 0.1, "end": 0.4},
                    {"word": "this", "start": 0.4, "end": 0.6},
                    {"word": "product", "start": 0.6, "end": 1.0},
                ]
            }
        ]
    }

    result = service.extract_timestamps("love this", transcript)

    assert result == {
        "success": True,
        "start_time": 0.1,
        "end_time": 0.6,
        "confidence": 1.0,
        "match_strategy": "exact",
        "error": None,
    }


def test_extract_timestamps_exact_match_on_gladia_style_payload(
    service: WordTimestampService,
) -> None:
    """
    The service should support the nested Gladia-style transcript shape.
    """
    transcript = {
        "body": {
            "payload": {
                "transcription": {
                    "utterances": [
                        {
                            "words": [
                                {"word": "Booking", "start": 10.0, "end": 10.5},
                                {"word": "was", "start": 10.5, "end": 10.7},
                                {"word": "very", "start": 10.7, "end": 11.0},
                                {"word": "easy", "start": 11.0, "end": 11.4},
                            ]
                        }
                    ]
                }
            }
        }
    }

    result = service.extract_timestamps("very easy", transcript)

    assert result["success"] is True
    assert result["match_strategy"] == "exact"
    assert result["start_time"] == 10.7
    assert result["end_time"] == 11.4
    assert result["confidence"] == 1.0


def test_extract_timestamps_exact_match_uses_start_when_end_missing(
    service: WordTimestampService,
) -> None:
    """
    If the end timestamp is missing on the last matched word, the service should
    fall back to that word's start timestamp.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "good", "start": 2.0, "end": 2.2},
                    {"word": "service", "start": 2.2, "end": None},
                ]
            }
        ]
    }

    result = service.extract_timestamps("good service", transcript)

    assert result["success"] is True
    assert result["start_time"] == 2.0
    assert result["end_time"] == 2.2
    assert result["match_strategy"] == "exact"


def test_extract_timestamps_matches_across_punctuation_and_case(
    service: WordTimestampService,
) -> None:
    """
    Normalization should make punctuation/casing differences still match.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "This,", "start": 1.0, "end": 1.2},
                    {"word": "was", "start": 1.2, "end": 1.4},
                    {"word": "GREAT!", "start": 1.4, "end": 1.8},
                ]
            }
        ]
    }

    result = service.extract_timestamps("this was great", transcript)

    # This may still be exact because normalized words line up perfectly.
    assert result["success"] is True
    assert result["start_time"] == 1.0
    assert result["end_time"] == 1.8
    assert result["match_strategy"] in {"exact", "normalized"}
    assert result["confidence"] >= 0.94


def test_extract_timestamps_fuzzy_match_handles_minor_variation(
    service: WordTimestampService,
) -> None:
    """
    Fuzzy matching should recover close phrase variants when exact/normalized
    matching fails.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "booking", "start": 5.0, "end": 5.3},
                    {"word": "experience", "start": 5.3, "end": 5.8},
                    {"word": "was", "start": 5.8, "end": 6.0},
                    {"word": "frustrating", "start": 6.0, "end": 6.6},
                ]
            }
        ]
    }

    result = service.extract_timestamps("booking experiance was frustrating", transcript)

    assert result["success"] is True
    assert result["match_strategy"] in {"normalized", "fuzzy"}
    assert result["start_time"] == 5.0
    assert result["end_time"] == 6.6
    assert result["confidence"] >= 0.82


def test_extract_timestamps_returns_failure_when_no_match_found(
    service: WordTimestampService,
) -> None:
    """
    Non-matching text should return a clean failure object.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "the", "start": 0.0, "end": 0.1},
                    {"word": "app", "start": 0.1, "end": 0.3},
                    {"word": "worked", "start": 0.3, "end": 0.6},
                    {"word": "fine", "start": 0.6, "end": 0.8},
                ]
            }
        ]
    }

    result = service.extract_timestamps("customer support was terrible", transcript)

    assert result == {
        "success": False,
        "start_time": None,
        "end_time": None,
        "confidence": 0.0,
        "match_strategy": "none",
        "error": "No word-level match found",
    }


def test_extract_timestamps_ignores_invalid_word_entries(
    service: WordTimestampService,
) -> None:
    """
    Invalid word entries should be skipped rather than crashing the service.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    None,
                    {"word": "", "start": 0.0, "end": 0.1},
                    {"word": "hello", "start": "1.0", "end": "1.4"},
                    {"word": "world", "start": 1.4, "end": 1.8},
                ]
            }
        ]
    }

    result = service.extract_timestamps("hello world", transcript)

    assert result["success"] is True
    assert result["start_time"] == 1.0
    assert result["end_time"] == 1.8
    assert result["match_strategy"] == "exact"


def test_extract_timestamps_handles_multiple_utterances_as_one_word_stream(
    service: WordTimestampService,
) -> None:
    """
    Word flattening should allow a match across utterance boundaries if the
    transcript word stream is contiguous in order.
    """
    transcript = {
        "utterances": [
            {
                "words": [
                    {"word": "customer", "start": 3.0, "end": 3.3},
                    {"word": "support", "start": 3.3, "end": 3.7},
                ]
            },
            {
                "words": [
                    {"word": "was", "start": 3.7, "end": 3.9},
                    {"word": "helpful", "start": 3.9, "end": 4.4},
                ]
            },
        ]
    }

    result = service.extract_timestamps("support was helpful", transcript)

    assert result["success"] is True
    assert result["start_time"] == 3.3
    assert result["end_time"] == 4.4
    assert result["match_strategy"] == "exact"