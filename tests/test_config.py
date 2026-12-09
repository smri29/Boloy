from boloy.config import Settings


def test_production_requires_internal_token_and_api_key():
    settings = Settings(
        environment="production",
        google_api_key=None,
        internal_token=None,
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

    assert "GOOGLE_API_KEY" in settings.validate_for_startup()
    assert "BALOY_INTERNAL_TOKEN" in settings.validate_for_startup()


def test_invalid_chunk_configuration_is_rejected():
    settings = Settings(
        environment="development",
        google_api_key="key",
        internal_token=None,
        default_organization_id="collabcircle",
        vector_db_path="./chroma_db",
        vector_backend="chroma",
        llm_model="test",
        embedding_model="test",
        retrieval_k=5,
        chunk_size=100,
        chunk_overlap=100,
        max_document_bytes=100,
        log_level="INFO",
        job_backend="memory",
    )

    assert any("CHUNK_SIZE" in error for error in settings.validate_for_startup())


def test_unknown_environment_is_rejected():
    settings = Settings(
        environment="staging",
        google_api_key="key",
        internal_token=None,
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

    assert any("BALOY_ENV" in error for error in settings.validate_for_startup())


def test_production_requires_durable_job_backend():
    settings = Settings(
        environment="production",
        google_api_key="key",
        internal_token="token",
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
    )

    assert any("BALOY_JOB_BACKEND" in error for error in settings.validate_for_startup())
