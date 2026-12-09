import asyncio
import time
from types import SimpleNamespace

import pytest

TestClient = pytest.importorskip("fastapi.testclient").TestClient
main = pytest.importorskip("main")


class FakeStore:
    def __init__(self):
        self.deleted = []


def test_chat_request_validation_rejects_empty_message():
    client = TestClient(main.app)

    response = client.post("/v1/chat", json={"message": ""})

    assert response.status_code == 422


def test_document_listing_passes_organization_scope(monkeypatch):
    fake_store = FakeStore()
    captured = {}

    def list_documents(_store, organization_id):
        captured["organization_id"] = organization_id
        return [{
            "document_id": "doc-1",
            "source": "policy.pdf",
            "content_hash": "hash",
            "organization_id": organization_id,
        }]

    monkeypatch.setattr(main, "get_store", lambda: fake_store)
    monkeypatch.setattr(main.backend, "list_documents", list_documents)
    client = TestClient(main.app)

    response = client.get(
        "/v1/knowledge/documents",
        params={"organization_id": "org-a"},
    )

    assert response.status_code == 200
    assert captured["organization_id"] == "org-a"
    assert response.json()[0]["organization_id"] == "org-a"


def test_document_upload_rejects_non_pdf_signature():
    client = TestClient(main.app)

    response = client.post(
        "/v1/knowledge/documents",
        files={"files": ("policy.pdf", b"not a PDF", "application/pdf")},
    )

    assert response.status_code == 415


def test_document_upload_enforces_file_count_limit(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_FILES", 1)
    client = TestClient(main.app)

    response = client.post(
        "/v1/knowledge/documents",
        files=[
            ("files", ("one.pdf", b"%PDF-one", "application/pdf")),
            ("files", ("two.pdf", b"%PDF-two", "application/pdf")),
        ],
    )

    assert response.status_code == 413


def test_citations_are_deduplicated():
    class Document:
        def __init__(self, source, page):
            self.metadata = {"source": source, "page": page}

    citations = main.extract_citations([
        Document("policy.pdf", 1),
        Document("policy.pdf", 1),
        Document("policy.pdf", 2),
    ])

    assert [citation.model_dump() for citation in citations] == [
        {"source": "policy.pdf", "page": 1},
        {"source": "policy.pdf", "page": 2},
    ]


def test_chat_response_contains_grounding_and_citations(monkeypatch):
    class Document:
        metadata = {"source": "policy.pdf", "page": 3}

    class FakeChain:
        def invoke(self, _inputs):
            return {"answer": "উত্তর", "context": [Document()]}

    monkeypatch.setattr(main, "get_store", lambda: object())
    monkeypatch.setattr(main.backend, "get_rag_chain", lambda *_args, **_kwargs: FakeChain())
    client = TestClient(main.app)

    response = client.post(
        "/v1/chat",
        json={"message": "প্রশ্ন", "language": "bn", "organization_id": "org-a"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "answer": "উত্তর",
        "citations": [{"source": "policy.pdf", "page": 3}],
        "conversation_id": None,
        "grounded": True,
        "retrieved_chunks": 1,
    }


@pytest.mark.parametrize("language", ["en", "bn", "auto"])
def test_chat_forwards_supported_language_modes(monkeypatch, language):
    captured = {}

    class FakeChain:
        async def ainvoke(self, inputs):
            captured["language"] = inputs["language"]
            return {"answer": "answer", "context": []}

    monkeypatch.setattr(main, "get_store", lambda: object())
    monkeypatch.setattr(main.backend, "get_rag_chain", lambda _store, **kwargs: (captured.update(kwargs) or FakeChain()))
    client = TestClient(main.app)

    response = client.post(
        "/v1/chat",
        json={"message": "question", "language": language, "organization_id": "org-a"},
    )

    assert response.status_code == 200
    assert captured["language"] == language


def test_stream_contract_emits_token_and_done_events(monkeypatch):
    class Chunk:
        content = "হ্যালো"

    class Document:
        metadata = {"source": "policy.pdf", "page": 2}

    class Store:
        def as_retriever(self, **_kwargs):
            return Retriever()

    class Chain:
        async def astream_events(self, _inputs, version):
            assert version == "v2"
            yield {"event": "on_retriever_end", "data": {"output": [Document()]}}
            yield {"event": "on_chat_model_stream", "data": {"chunk": Chunk()}}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def exercise():
        monkeypatch.setattr(main, "get_store", lambda: Store())
        monkeypatch.setattr(main.backend, "get_rag_chain", lambda *_args, **_kwargs: Chain())
        request = main.ChatRequest(message="হাই", language="bn", organization_id="org-a")
        http_request = main.Request(
            {"type": "http", "method": "POST", "path": "/v1/chat/stream", "headers": []},
            receive,
        )
        response = await main.chat_stream(request, http_request)
        return [chunk async for chunk in response.body_iterator]

    chunks = asyncio.run(exercise())
    body = "".join(chunks)
    assert "event: token" in body
    assert "হ্যালো" in body
    assert "event: done" in body
    assert '"source": "policy.pdf"' in body


def test_chat_timeout_returns_gateway_timeout(monkeypatch):
    class SlowChain:
        def invoke(self, _inputs):
            time.sleep(0.05)
            return {"answer": "late", "context": []}

    monkeypatch.setattr(main, "settings", SimpleNamespace(
        stream_timeout_seconds=0.001,
        rate_limit_per_minute=0,
    ))
    monkeypatch.setattr(main, "get_store", lambda: object())
    monkeypatch.setattr(main.backend, "get_rag_chain", lambda *_args, **_kwargs: SlowChain())
    client = TestClient(main.app)

    response = client.post("/v1/chat", json={"message": "timeout"})

    assert response.status_code == 504


def test_readiness_reports_job_backend_failure(monkeypatch):
    class UnhealthyJobs:
        def healthcheck(self):
            return False

    monkeypatch.setattr(main, "settings", SimpleNamespace(validate_for_startup=lambda: []))
    monkeypatch.setattr(main, "job_store", UnhealthyJobs())
    monkeypatch.setattr(main, "get_store", lambda: object())

    with pytest.raises(main.HTTPException) as error:
        main.readiness()

    assert error.value.status_code == 503
    assert "job_backend" in error.value.detail["missing"]
