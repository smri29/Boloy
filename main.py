"""Boloy private AI service API.

The public application backend should authenticate users and call this service.
This service owns retrieval and answer generation only.
"""

import hashlib
import hmac
import logging
import os
import time
import uuid
from functools import lru_cache
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile, status
from fastapi import Request
from pydantic import BaseModel, Field

import backend

load_dotenv()
MAX_DOCUMENT_BYTES = int(os.getenv("BALOY_MAX_DOCUMENT_BYTES", str(25 * 1024 * 1024)))
DEFAULT_ORGANIZATION_ID = os.getenv("BALOY_DEFAULT_ORGANIZATION_ID", "collabcircle")
ENVIRONMENT = os.getenv("BALOY_ENV", "development").lower()

logging.basicConfig(level=os.getenv("BALOY_LOG_LEVEL", "INFO"))
logger = logging.getLogger("boloy")

app = FastAPI(
    title="Boloy AI Service",
    version="0.1.0",
    description="Private bilingual RAG service for CollabCircle.",
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "%s %s %s %.1fms request_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
        request_id,
    )
    return response


class HistoryMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    language: str = Field(default="auto", pattern="^(auto|bn|en)$")
    conversation_id: Optional[str] = None
    user_id: Optional[str] = None
    organization_id: Optional[str] = None
    history: list[HistoryMessage] = Field(default_factory=list, max_length=20)


class Citation(BaseModel):
    source: Optional[str] = None
    page: Optional[int] = None


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    conversation_id: Optional[str] = None
    grounded: bool = True
    retrieved_chunks: int = 0


class IngestedDocument(BaseModel):
    document_id: str
    source: str
    chunks: int


class IngestResponse(BaseModel):
    ingested: list[IngestedDocument]
    skipped: list[str]


class DocumentInfo(BaseModel):
    document_id: str
    source: Optional[str] = None
    content_hash: Optional[str] = None
    organization_id: Optional[str] = None


def require_internal_access(x_boloy_token: Optional[str] = Header(default=None)) -> None:
    """Protect service-to-service calls when BALOY_INTERNAL_TOKEN is configured."""
    expected = os.getenv("BALOY_INTERNAL_TOKEN")
    if not expected:
        return
    if not x_boloy_token or not hmac.compare_digest(
        hashlib.sha256(x_boloy_token.encode()).digest(),
        hashlib.sha256(expected.encode()).digest(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Boloy service token",
        )


@lru_cache(maxsize=1)
def get_store():
    return backend.get_vector_store()


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "service": "boloy",
        "status": "ok",
        "knowledge_base": "ready" if get_store() is not None else "empty",
    }


@app.get("/ready")
def readiness() -> dict[str, str]:
    """Deployment readiness check; unlike /health, this verifies dependencies."""
    missing = []
    if not os.getenv("GOOGLE_API_KEY"):
        missing.append("GOOGLE_API_KEY")
    if ENVIRONMENT == "production" and not os.getenv("BALOY_INTERNAL_TOKEN"):
        missing.append("BALOY_INTERNAL_TOKEN")
    if get_store() is None:
        missing.append("knowledge_base")
    if missing:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "missing": missing},
        )
    return {"service": "boloy", "status": "ready"}


@app.get(
    "/v1/knowledge/documents",
    response_model=list[DocumentInfo],
    dependencies=[Depends(require_internal_access)],
)
def documents(
    organization_id: str = Query(default="collabcircle", min_length=1),
) -> list[DocumentInfo]:
    vector_store = get_store()
    if vector_store is None:
        return []
    return [
        DocumentInfo(**document)
        for document in backend.list_documents(
            vector_store,
            organization_id=organization_id,
        )
    ]


@app.post(
    "/v1/knowledge/documents",
    response_model=IngestResponse,
    dependencies=[Depends(require_internal_access)],
)
async def ingest(
    files: list[UploadFile] = File(...),
    organization_id: str = Query(default=DEFAULT_ORGANIZATION_ID, min_length=1),
) -> IngestResponse:
    if not files:
        raise HTTPException(status_code=400, detail="At least one PDF is required")

    payloads = []
    for file in files:
        if not file.filename or not file.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=415, detail="Only PDF files are supported")
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail=f"Empty file: {file.filename}")
        if len(content) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail=f"File too large: {file.filename}")
        payloads.append((file.filename, content))

    try:
        result = backend.ingest_documents(
            payloads,
            organization_id=organization_id,
        )
        get_store.cache_clear()
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Document ingestion failed") from exc

    return IngestResponse(
        ingested=[IngestedDocument(**item) for item in result["ingested"]],
        skipped=result["skipped"],
    )


@app.delete(
    "/v1/knowledge/documents/{document_id}",
    dependencies=[Depends(require_internal_access)],
)
def remove_document(
    document_id: str,
    organization_id: str = Query(default=DEFAULT_ORGANIZATION_ID, min_length=1),
) -> dict[str, int | str]:
    vector_store = get_store()
    if vector_store is None:
        raise HTTPException(status_code=404, detail="Knowledge base is empty")
    deleted = backend.delete_document(
        vector_store,
        document_id,
        organization_id=organization_id,
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")
    get_store.cache_clear()
    return {"document_id": document_id, "deleted_chunks": deleted}


@app.post(
    "/v1/chat",
    response_model=ChatResponse,
    dependencies=[Depends(require_internal_access)],
)
def chat(request: ChatRequest) -> ChatResponse:
    vector_store = get_store()
    if vector_store is None:
        raise HTTPException(status_code=503, detail="Boloy knowledge base is unavailable")

    try:
        chain = backend.get_rag_chain(
            vector_store,
            language=request.language,
            organization_id=request.organization_id,
        )
        result = chain.invoke({
            "input": request.message,
            "language": request.language,
            "chat_history": [
                (message.role, message.content) for message in request.history
            ],
        })
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Boloy generation failed") from exc

    citations: list[Citation] = []
    seen: set[tuple[Optional[str], Optional[int]]] = set()
    for document in result.get("context", []):
        metadata = document.metadata or {}
        source = metadata.get("source")
        page = metadata.get("page")
        key = (source, page)
        if key not in seen:
            seen.add(key)
            citations.append(Citation(source=source, page=page))

    return ChatResponse(
        answer=result["answer"],
        citations=citations,
        conversation_id=request.conversation_id,
        grounded=bool(result.get("context")),
        retrieved_chunks=len(result.get("context", [])),
    )
