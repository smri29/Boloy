"""Boloy private AI service API.

The public application backend should authenticate users and call this service.
This service owns retrieval and answer generation only.
"""

import hashlib
import hmac
import os
from functools import lru_cache
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

import backend

load_dotenv()

app = FastAPI(
    title="Boloy AI Service",
    version="0.1.0",
    description="Private bilingual RAG service for CollabCircle.",
)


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
    return {"service": "boloy", "status": "ok"}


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
        chain = backend.get_rag_chain(vector_store, language=request.language)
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
    )
