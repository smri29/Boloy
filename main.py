"""Boloy private AI service API.

The public application backend should authenticate users and call this service.
This service owns retrieval and answer generation only.
"""

import logging
import json
import asyncio
import re
import time
import uuid
from functools import lru_cache
from typing import Optional

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi import Request
from fastapi.responses import StreamingResponse
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

load_dotenv()
import backend
from boloy.config import load_settings
from boloy.ingestion import is_pdf_payload
from boloy.jobs import build_job_store, run_ingestion_job
from boloy.security import InMemoryRateLimiter, build_internal_auth

settings = load_settings()
MAX_DOCUMENT_BYTES = settings.max_document_bytes
MAX_UPLOAD_FILES = settings.max_upload_files
MAX_UPLOAD_BYTES = settings.max_upload_bytes
DEFAULT_ORGANIZATION_ID = settings.default_organization_id
ENVIRONMENT = settings.environment
require_internal_access = build_internal_auth(settings)
job_store = build_job_store(settings)
rate_limiter = InMemoryRateLimiter()

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger("boloy")
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

app = FastAPI(
    title="Boloy AI Service",
    version="0.1.0",
    description="Private bilingual RAG service for CollabCircle.",
)


@app.on_event("startup")
async def validate_startup_configuration() -> None:
    configuration_errors = settings.validate_for_startup()
    if configuration_errors:
        raise RuntimeError("Invalid Boloy configuration: " + "; ".join(configuration_errors))


@app.on_event("shutdown")
async def close_runtime_resources() -> None:
    """Release client pools and cached model/vector-store references on shutdown."""
    clear_store = getattr(get_store, "cache_clear", None)
    if clear_store:
        clear_store()
    clear_embeddings = getattr(backend.get_embedding_function, "cache_clear", None)
    if clear_embeddings:
        clear_embeddings()
    redis_client = getattr(job_store, "client", None)
    close = getattr(redis_client, "close", None)
    if close:
        result = close()
        if asyncio.iscoroutine(result):
            await result


@app.middleware("http")
async def request_context(request: Request, call_next):
    supplied_request_id = request.headers.get("X-Request-ID", "")
    request_id = (
        supplied_request_id
        if REQUEST_ID_PATTERN.fullmatch(supplied_request_id)
        else str(uuid.uuid4())
    )
    request.state.request_id = request_id
    if settings.rate_limit_per_minute and request.url.path in {"/v1/chat", "/v1/chat/stream"}:
        client_key = request.client.host if request.client else "unknown"
        allowed, remaining, reset = rate_limiter.check(client_key, settings.rate_limit_per_minute)
        if not allowed:
            response = JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Rate limit exceeded"},
                headers={"Retry-After": str(reset)},
            )
            response.headers["X-RateLimit-Limit"] = str(settings.rate_limit_per_minute)
            response.headers["X-RateLimit-Remaining"] = "0"
            response.headers["X-RateLimit-Reset"] = str(reset)
            response.headers["X-Request-ID"] = request_id
            return response
    else:
        remaining = None
        reset = None
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    if settings.rate_limit_per_minute:
        response.headers["X-RateLimit-Limit"] = str(settings.rate_limit_per_minute)
        response.headers["X-RateLimit-Remaining"] = str(remaining if remaining is not None else settings.rate_limit_per_minute)
        if reset is not None:
            response.headers["X-RateLimit-Reset"] = str(reset)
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
    organization_id: str = Field(
        default_factory=lambda: DEFAULT_ORGANIZATION_ID,
        min_length=1,
        max_length=128,
    )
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


class JobResponse(BaseModel):
    job_id: str
    organization_id: str
    filenames: list[str]
    status: str
    error: Optional[str] = None
    result: Optional[dict] = None
    created_at: str
    updated_at: str


class DocumentInfo(BaseModel):
    document_id: str
    source: Optional[str] = None
    content_hash: Optional[str] = None
    organization_id: Optional[str] = None


@lru_cache(maxsize=1)
def get_store():
    return backend.get_vector_store()


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "service": "boloy",
        "status": "ok",
        "knowledge_base": "configured",
    }


@app.get("/ready")
def readiness() -> dict[str, str]:
    """Deployment readiness check; unlike /health, this verifies dependencies."""
    missing = []
    missing.extend(settings.validate_for_startup())
    try:
        knowledge_ready = get_store() is not None
    except Exception:  # noqa: BLE001 - report readiness failure without internals
        knowledge_ready = False
    if not knowledge_ready:
        missing.append("knowledge_base")
    try:
        jobs_ready = job_store.healthcheck()
    except Exception:  # noqa: BLE001 - report dependency failure safely
        jobs_ready = False
    if not jobs_ready:
        missing.append("job_backend")
    if missing:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "missing": missing},
        )
    return {"service": "boloy", "status": "ready"}


def serialize_job(job) -> JobResponse:
    return JobResponse(
        job_id=job.job_id,
        organization_id=job.organization_id,
        filenames=job.filenames,
        status=job.status,
        error=job.error,
        result=job.result,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@app.get(
    "/v1/knowledge/documents",
    response_model=list[DocumentInfo],
    dependencies=[Depends(require_internal_access)],
)
def documents(
    organization_id: str = Query(default=DEFAULT_ORGANIZATION_ID, min_length=1, max_length=128),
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
    response_model=JobResponse,
    dependencies=[Depends(require_internal_access)],
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    organization_id: str = Query(default=DEFAULT_ORGANIZATION_ID, min_length=1),
) -> JobResponse:
    if not files:
        raise HTTPException(status_code=400, detail="At least one PDF is required")
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(status_code=413, detail="Too many files in one upload")

    payloads = []
    total_bytes = 0
    for file in files:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail=f"Empty file: {file.filename}")
        if not is_pdf_payload(file.filename, content):
            raise HTTPException(status_code=415, detail=f"Invalid PDF file: {file.filename}")
        if len(content) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail=f"File too large: {file.filename}")
        total_bytes += len(content)
        if total_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Upload exceeds the total size limit")
        payloads.append((file.filename, content))

    job = job_store.create(organization_id, [name for name, _ in payloads])
    background_tasks.add_task(
        run_ingestion_job,
        job_store,
        job.job_id,
        lambda: _ingest_payloads(payloads, organization_id),
        1,
    )
    return serialize_job(job)


def _ingest_payloads(payloads, organization_id: str) -> dict:
    result = backend.ingest_documents(payloads, organization_id=organization_id)
    get_store.cache_clear()
    return {
        "ingested": result["ingested"],
        "skipped": result["skipped"],
    }


@app.get(
    "/v1/knowledge/jobs/{job_id}",
    response_model=JobResponse,
    dependencies=[Depends(require_internal_access)],
)
def ingestion_job(
    job_id: str,
    organization_id: str = Query(default=DEFAULT_ORGANIZATION_ID, min_length=1),
) -> JobResponse:
    job = job_store.get(job_id)
    if not job or job.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return serialize_job(job)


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


def extract_citations(documents) -> list[Citation]:
    citations: list[Citation] = []
    seen: set[tuple[Optional[str], Optional[int]]] = set()
    for document in documents:
        metadata = document.metadata or {}
        source = metadata.get("source")
        page = metadata.get("page")
        key = (source, page)
        if key not in seen:
            seen.add(key)
            citations.append(Citation(source=source, page=page))
    return citations


@app.post(
    "/v1/chat",
    response_model=ChatResponse,
    dependencies=[Depends(require_internal_access)],
)
async def chat(request: ChatRequest) -> ChatResponse:
    vector_store = get_store()
    if vector_store is None:
        raise HTTPException(status_code=503, detail="Boloy knowledge base is unavailable")

    try:
        chain = backend.get_rag_chain(
            vector_store,
            language=request.language,
            organization_id=request.organization_id,
        )
        chain_inputs = {
            "input": request.message,
            "language": request.language,
            "chat_history": [
                (message.role, message.content) for message in request.history
            ],
        }
        if hasattr(chain, "ainvoke"):
            generation = chain.ainvoke(chain_inputs)
        else:
            generation = asyncio.to_thread(chain.invoke, chain_inputs)
        result = await asyncio.wait_for(
            generation,
            timeout=settings.stream_timeout_seconds,
        )
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Boloy generation timed out") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Boloy generation failed") from exc

    citations = extract_citations(result.get("context", []))

    return ChatResponse(
        answer=result["answer"],
        citations=citations,
        conversation_id=request.conversation_id,
        grounded=bool(result.get("context")),
        retrieved_chunks=len(result.get("context", [])),
    )


@app.post(
    "/v1/chat/stream",
    dependencies=[Depends(require_internal_access)],
)
async def chat_stream(request: ChatRequest, http_request: Request):
    """Stream answer tokens as SSE while preserving the non-streaming API."""
    vector_store = get_store()
    if vector_store is None:
        raise HTTPException(status_code=503, detail="Boloy knowledge base unavailable")

    try:
        chain = backend.get_rag_chain(
            vector_store,
            language=request.language,
            organization_id=request.organization_id,
        )
    except Exception as exc:
        logger.exception("Boloy streaming chain creation failed")
        raise HTTPException(status_code=502, detail="Boloy streaming unavailable") from exc
    inputs = {
        "input": request.message,
        "language": request.language,
        "chat_history": [(item.role, item.content) for item in request.history],
    }
    request_id = getattr(http_request.state, "request_id", None) or http_request.headers.get("X-Request-ID")

    async def events():
        answer_phase = not request.history
        retrieved_documents = []
        try:
            async with asyncio.timeout(settings.stream_timeout_seconds):
                async for event in chain.astream_events(inputs, version="v2"):
                    if await http_request.is_disconnected():
                        logger.info("Boloy streaming client disconnected")
                        return
                    event_name = event.get("event")
                    if event_name == "on_retriever_end":
                        output = event.get("data", {}).get("output", [])
                        if isinstance(output, dict):
                            output = output.get("documents", [])
                        if isinstance(output, list):
                            retrieved_documents = output
                        continue
                    if event_name == "on_chat_model_end" and not answer_phase:
                        answer_phase = True
                        continue
                    if event_name != "on_chat_model_stream" or not answer_phase:
                        continue
                    chunk = event.get("data", {}).get("chunk")
                    content = getattr(chunk, "content", "")
                    if isinstance(content, list):
                        content = "".join(
                            item.get("text", "") for item in content if isinstance(item, dict)
                        )
                    if content:
                        yield f"event: token\ndata: {json.dumps({'text': content}, ensure_ascii=False)}\n\n"

            final_data = {
                "citations": [citation.model_dump() for citation in extract_citations(retrieved_documents)],
                "conversation_id": request.conversation_id,
                "request_id": request_id,
            }
            yield f"event: done\ndata: {json.dumps(final_data, ensure_ascii=False)}\n\n"
        except Exception:  # noqa: BLE001 - convert failures to SSE errors
            logger.exception("Boloy streaming failed")
            error_data = {"message": "Boloy streaming failed", "request_id": request_id}
            yield f"event: error\ndata: {json.dumps(error_data)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
