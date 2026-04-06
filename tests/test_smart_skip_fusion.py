from src.convo_backend.agent_runtime.agent.smart_skip import (
    adaptive_smart_skip_threshold,
    estimate_signal_strength,
    filter_embedding_skip_candidates,
    fuse_smart_skip_signals,
)


def test_adaptive_threshold_is_stricter_for_very_short_answers():
    short_threshold = adaptive_smart_skip_threshold(0.45, "yes maybe")
    long_threshold = adaptive_smart_skip_threshold(
        0.45,
        "I would rate it eight out of ten because it is accurate and helpful for my thesis work.",
    )

    assert short_threshold > 0.45
    assert long_threshold <= 0.45


def test_fusion_rejects_llm_only_skip_on_weak_signal():
    result = fuse_smart_skip_signals(
        user_text="maybe yes",
        rule_answered=set(),
        llm_answered={4},
        embedding_answered=set(),
        base_threshold=0.45,
    )

    assert result.accepted == set()
    assert result.llm_only_rejected == {4}


def test_fusion_accepts_llm_only_skip_on_strong_signal():
    result = fuse_smart_skip_signals(
        user_text="I would rate it eight out of ten because the chatbot is accurate and helpful, but not perfect.",
        rule_answered=set(),
        llm_answered={4},
        embedding_answered=set(),
        base_threshold=0.45,
    )

    assert result.accepted == {4}
    assert result.llm_only_rejected == set()


def test_fusion_accepts_embedding_and_rule_matches():
    result = fuse_smart_skip_signals(
        user_text="I already answered that rating question earlier.",
        rule_answered={4},
        llm_answered=set(),
        embedding_answered={5},
        base_threshold=0.45,
    )

    assert result.accepted == {4, 5}


def test_signal_strength_tracks_answer_richness():
    weak = estimate_signal_strength("okay")
    strong = estimate_signal_strength(
        "I like the chatbot because it is accurate, helpful, and saves me time when I write."
    )

    assert strong > weak


def test_embedding_skip_filter_rejects_most_useful_false_positive():
    accepted, rejected = filter_embedding_skip_candidates(
        user_text=(
            "I like the research assistant and chatbot features a lot, and I'd rate the experience "
            "around eight out of ten."
        ),
        embedding_answered={2, 4},
        question_lookup={
            2: "Which feature do you find the most useful, and why?",
            4: "On a scale of 1 to 10, how would you rate Convo v3?",
        },
    )

    assert accepted == {4}
    assert rejected == {2}
