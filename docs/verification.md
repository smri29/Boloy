# Verification status

## Verified in the repository environment

- FastAPI application and optional worker import successfully.
- `34` automated tests pass with the pinned dependency set.
- `pip check` reports no broken requirements.
- Python compilation, evaluation JSON validation, Render YAML parsing, and whitespace checks pass.
- Production startup rejects missing internal authentication and non-durable job configuration.
- Invalid service tokens return `401`; valid production tokens reach the API.
- Request IDs are returned and preserved in the health smoke test.
- Untrusted request IDs are bounded to a safe character set before logging or response propagation.
- A real Uvicorn process served `/health` with `200`, propagated `X-Request-ID`, and returned `503` from `/ready` when the knowledge base was intentionally unavailable.
- PDF signature validation, path-safe filenames, duplicate detection, legacy metadata migration, and organization-scoped deletion/listing are covered.
- Non-streaming chat response schema, grounding/citations, SSE token/done events, disconnect polling, and timeout boundary are covered.
- Async chat generation uses LangChain cancellation-aware invocation when available, with a sync fallback for compatibility.
- Worker retries are bounded and exponential-backoff based; content hashes make repeated ingestion safe.
- FastAPI shutdown cleanup releases cached vector/embedding resources and closes a Redis client when configured.
- The preserved Chroma database opened successfully with the pinned stack: `123` chunks and `2` documents were observed.
- The local retrieval evaluator passed all `4/4` bilingual and mixed-language questions with expected source/page evidence, without calling Gemini.
- No legacy UI/deployment runtime or hardcoded service-token references remain in source/docs.

## Requires deployment credentials or infrastructure

- A real Gemini request and the complete RAG evaluation set require `GOOGLE_API_KEY`.
- `evaluate.py` must be run against the deployed Render URL with the production token.
- Redis job execution requires a reachable `REDIS_URL`; the independent worker should be enabled after a shared/managed vector store is available.
- Docker image build and Render health checks require Docker/Render infrastructure; Docker is not installed in this workspace.
- Horizontal scaling requires replacing local Chroma with a managed vector-storage adapter. This repository intentionally documents and enforces that gate rather than pretending local Chroma is multi-instance safe.
- The pinned LangChain 0.3 stack currently uses Google's deprecated compatibility SDK; migrate to the modern `google-genai`-based LangChain integration as a separately tested dependency upgrade before changing the pinned production stack.
