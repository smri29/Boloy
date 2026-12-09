# Boloy architecture

Boloy is a private backend service. Browser clients never call it directly.

```text
Next.js browser
      │
      ▼
CollabCircle NestJS (public auth, user/org authorization, proxy)
      │  X-Boloy-Token + organization_id
      ▼
Boloy FastAPI
  ├── api contract and request middleware
  ├── security and centralized settings
  ├── RAG policy (conversation-aware retrieval + Gemini)
  ├── ingestion jobs and optional Redis worker queue
  └── storage protocol → local Chroma today → managed vector DB later
```

## Package boundaries

- `main.py`: FastAPI routes, request/response schemas, SSE transport, and dependency wiring.
- `boloy/config.py`: typed environment settings and startup validation.
- `boloy/security.py`: service-token authentication.
- `boloy/rag/`: grounded bilingual prompting policy.
- `boloy/ingestion/`: upload validation shared by API and worker paths.
- `boloy/jobs.py`: job lifecycle, Redis state, and queue boundary.
- `boloy/storage/`: vector-storage protocol and Chroma adapter.
- `backend.py`: compatibility facade for the current LangChain/Chroma implementation.

The storage and queue boundaries deliberately make the future migration to a managed
vector database and independent worker safe. Local Chroma and in-process background
jobs remain single-instance modes.
