# Boloy (বলয়) 🪐
**A private bilingual RAG service for CollabCircle.**

Boloy is a private FastAPI service consumed by the CollabCircle NestJS backend. The user-facing chat interface belongs in the CollabCircle monorepo; this repository owns retrieval, document ingestion, citations, and Gemini generation.

## Features
* **Bilingual:** Responds naturally in Bangla, English, or mixed Bangla-English.
* **Walled Garden:** Answers questions *only* based on the internal CollabCircle documents you upload.
* **Zero-Cost Embeddings:** Uses a local embedding model (HuggingFace) to process documents without hitting API rate limits.
* **Privacy First:** Uses a local vector database (ChromaDB) to store document knowledge securely.
* **Service boundary:** Authentication and public user access remain in NestJS.

## Tech Stack
* **AI Service:** FastAPI (private service for the CollabCircle NestJS backend)
* **API:** FastAPI
* **LLM:** Google Gemini Flash (via `gemini-flash-latest` for stability)
* **Embeddings:** HuggingFace (`all-MiniLM-L6-v2` running locally)
* **Vector Store:** ChromaDB
* **Orchestration:** LangChain

## Setup (Local Development)

### 1. Prerequisites
* Python 3.10+
* A Google Cloud API Key (for Gemini)

### 2. Installation
1.  Clone the repository:
    ```bash
    git clone https://github.com/smri29/Boloy.git
    cd Boloy
    ```
2.  Create a virtual environment:
    ```bash
    python -m venv .venv
    # Windows:
    .venv\Scripts\activate
    # Mac/Linux:
    source .venv/bin/activate
    ```
3.  Install dependencies:
    ```bash
    pip install -r requirements.txt
    pip install -r requirements-dev.txt  # development and tests
    ```

### 3. Configuration
Create a `.env` file in the root directory and add your Google API key:
```ini
GOOGLE_API_KEY="your-gemini-api-key"
BALOY_INTERNAL_TOKEN="replace-with-a-long-random-secret"

```

### 4. Run the private API

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

The NestJS backend should call `POST /v1/chat` or proxy `POST /v1/chat/stream` for live responses. Set `BALOY_INTERNAL_TOKEN` in production and send it as the `X-Boloy-Token` header.

Knowledge management endpoints are also available to the authenticated backend:

```text
GET    /v1/knowledge/documents?organization_id=collabcircle
POST   /v1/knowledge/documents   (multipart PDF upload + organization_id)
DELETE /v1/knowledge/documents/:document_id?organization_id=collabcircle
GET    /v1/knowledge/jobs/:job_id
```

Document uploads return `202` with a job ID. Poll the job endpoint for `queued`, `processing`, `completed`, or `failed`. Uploads are identified by SHA-256 content hash, so the same PDF is skipped instead of being indexed twice.

Optional runtime settings:

```ini
BALOY_LLM_MODEL="gemini-flash-latest"
BALOY_EMBEDDING_MODEL="all-MiniLM-L6-v2"
BALOY_RETRIEVAL_K="5"
BALOY_CHUNK_SIZE="1000"
BALOY_CHUNK_OVERLAP="200"
BALOY_MAX_DOCUMENT_BYTES="26214400"
BALOY_MAX_UPLOAD_FILES="10"
BALOY_MAX_UPLOAD_BYTES="104857600"
BALOY_STREAM_TIMEOUT_SECONDS="120"
BALOY_RATE_LIMIT_PER_MINUTE="0" # 0 disables the local single-instance limiter
BALOY_ENV="development"
BALOY_VECTOR_BACKEND="chroma"
BALOY_JOB_BACKEND="memory" # production: redis (required for multi-instance deployments)
REDIS_URL=""
```

Production startup requires `BALOY_ENV=production`, `GOOGLE_API_KEY`,
`BALOY_INTERNAL_TOKEN`, and a durable `BALOY_JOB_BACKEND=redis` with `REDIS_URL`.
Local Chroma remains single-instance storage until migrated to a managed vector database.

The included `Dockerfile` and `render.yaml` configure Boloy as a Render web service. Use `/health` for liveness and `/ready` for dependency readiness. The first deployment downloads the local embedding model.

See [docs/api-contract.md](docs/api-contract.md) for the NestJS integration contract and error behavior.
See [docs/operations.md](docs/operations.md) for storage, queue, backup, security, and scaling guidance.
See [docs/architecture.md](docs/architecture.md) for service boundaries and scaling decisions.
See [docs/deployment-checklist.md](docs/deployment-checklist.md) before deploying.
See [docs/verification.md](docs/verification.md) for evidence and remaining external verification gates.

Run the automated unit tests with:

```bash
pytest -q
```

GitHub Actions runs the same compilation, evaluation-data validation, and test suite on pushes and pull requests.

To run the lightweight deployed-service regression checks:

```bash
BALOY_API_URL=http://localhost:8000 \
BALOY_INTERNAL_TOKEN="your-token" \
python evaluate.py
```

To evaluate local retrieval and citation candidates without calling Gemini:

```bash
python evaluate_retrieval.py
```

---

The first local run downloads the embedding model. `pysqlite3-binary` provides the Chroma SQLite compatibility layer.

## License

Internal Tool for CollabCircle.
