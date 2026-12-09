import pytest
from fastapi import HTTPException

from boloy.config import Settings
from boloy.security import InMemoryRateLimiter, build_internal_auth
import main


def settings(environment="production", token="secret"):
    return Settings(
        environment=environment,
        google_api_key="key",
        internal_token=token,
        default_organization_id="collabcircle",
        vector_db_path="./chroma_db",
        vector_backend="chroma",
        llm_model="test",
        embedding_model="test",
        retrieval_k=5,
        chunk_size=1000,
        chunk_overlap=200,
        max_document_bytes=100,
        log_level="INFO",
        job_backend="memory",
        redis_url=None,
    )


def test_valid_internal_token_is_accepted():
    build_internal_auth(settings())("secret")


def test_invalid_internal_token_is_rejected():
    with pytest.raises(HTTPException) as error:
        build_internal_auth(settings())("wrong")
    assert error.value.status_code == 401


def test_missing_production_token_is_rejected():
    with pytest.raises(HTTPException) as error:
        build_internal_auth(settings(token=None))(None)
    assert error.value.status_code == 503


def test_rate_limiter_blocks_after_configured_limit():
    limiter = InMemoryRateLimiter()

    assert limiter.check("client-a", 2)[0]
    assert limiter.check("client-a", 2)[0]
    allowed, remaining, reset = limiter.check("client-a", 2)

    assert not allowed
    assert remaining == 0
    assert reset > 0


def test_request_id_pattern_rejects_log_injection_and_oversized_values():
    assert main.REQUEST_ID_PATTERN.fullmatch("safe-id_123:abc")
    assert main.REQUEST_ID_PATTERN.fullmatch("bad\nvalue") is None
    assert main.REQUEST_ID_PATTERN.fullmatch("x" * 129) is None
