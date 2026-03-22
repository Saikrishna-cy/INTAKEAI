# Root conftest.py — excludes manual integration test scripts from the standard
# pytest run. These files import internal modules via bare names (analyze, collect,
# storage) that are not on sys.path in the unit-test environment, and they require
# live external services. They remain on disk for manual execution.

collect_ignore = [
    # Legacy integration/evaluation scripts — import 'analyze' bare module
    "tests/test_actual_logs.py",
    "tests/test_cross_language_fix.py",
    "tests/test_cross_language_matching.py",
    "tests/test_debug_matching.py",
    "tests/test_debug_q4.py",
    "tests/test_embedding_matcher.py",
    "tests/test_enhanced_matcher_validation.py",
    "tests/test_false_positives.py",
    "tests/test_french_english_fix.py",
    "tests/test_french_fix.py",
    "tests/test_french_not_matching.py",
    "tests/test_generic_matcher.py",
    "tests/test_intro_speech.py",
    "tests/test_language_bug.py",
    "tests/test_matcher_performance.py",
    "tests/test_production_speech.py",
    "tests/test_question_transitions.py",
    "tests/test_semantic_matcher.py",
    # Imports 'collect' bare module + requires live Supabase + colorama
    "tests/test_local_translation.py",
]
