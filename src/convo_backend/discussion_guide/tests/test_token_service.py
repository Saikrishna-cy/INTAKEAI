import pytest

from convo_backend.discussion_guide.review.token_service import ReviewTokenService


@pytest.fixture
def token_service():
    return ReviewTokenService()


def test_generate_token_uniqueness(token_service):
    token1 = token_service.generate_token()
    token2 = token_service.generate_token()

    assert token1 != token2
    assert isinstance(token1, str)
    assert len(token1) > 20


def test_hash_token_is_deterministic(token_service):
    token = "test-token"

    hash1 = token_service.hash_token(token)
    hash2 = token_service.hash_token(token)

    assert hash1 == hash2


def test_hash_token_changes_with_input(token_service):
    token1 = "token-1"
    token2 = "token-2"

    hash1 = token_service.hash_token(token1)
    hash2 = token_service.hash_token(token2)

    assert hash1 != hash2


def test_verify_token_success(token_service):
    token = "secure-token"

    token_hash = token_service.hash_token(token)

    assert token_service.verify_token(token, token_hash) is True


def test_verify_token_failure_wrong_token(token_service):
    token = "correct-token"
    wrong_token = "wrong-token"

    token_hash = token_service.hash_token(token)

    assert token_service.verify_token(wrong_token, token_hash) is False


def test_verify_token_empty_inputs(token_service):
    token_hash = token_service.hash_token("abc")

    assert token_service.verify_token("", token_hash) is False
    assert token_service.verify_token("abc", "") is False


def test_hash_token_rejects_empty(token_service):
    with pytest.raises(ValueError):
        token_service.hash_token("")