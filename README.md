# Boloy (বলয়) 🪐
**A RAG-powered internal research assistant for CollabCircle.**

Boloy is a specialized bilingual AI assistant designed to serve as the central knowledge hub for CollabCircle. Powered by Google's Gemini API and LangChain, Boloy ingests internal research papers, policy documents, and meeting minutes to provide accurate, context-aware answers in Bangla and English.

## Features
* **Bilingual:** Responds naturally in Bangla, English, or mixed Bangla-English.
* **Walled Garden:** Answers questions *only* based on the internal CollabCircle documents you upload.
* **Zero-Cost Embeddings:** Uses a local embedding model (HuggingFace) to process documents without hitting API rate limits.
* **Privacy First:** Uses a local vector database (ChromaDB) to store document knowledge securely.
* **Smart Fallback:** Automatically handles deployment environments (Linux/Cloud) vs. local development (Windows).

## Tech Stack
* **AI Service:** FastAPI (private service for the CollabCircle NestJS backend)
* **Legacy/Local UI:** Streamlit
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
    git clone [https://github.com/smri29/Orbit.git](https://github.com/smri29/Orbit.git)
    cd Orbit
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
    ```

### 3. Configuration
Create a `.env` file in the root directory and add your Google API key:
```ini
GOOGLE_API_KEY="AIzaSy....."
BALOY_INTERNAL_TOKEN="replace-with-a-long-random-secret"

```

### 4. Run the App

```bash
streamlit run app.py

```

*Note: The first time you run the app, it will download the embedding model (~90MB). This is normal.*

### 5. Run the private API

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

The NestJS backend should call `POST /v1/chat`. Set `BALOY_INTERNAL_TOKEN` in production and send it as the `X-Boloy-Token` header.

Knowledge management endpoints are also available to the authenticated backend:

```text
GET    /v1/knowledge/documents?organization_id=collabcircle
POST   /v1/knowledge/documents   (multipart PDF upload + organization_id)
DELETE /v1/knowledge/documents/:document_id?organization_id=collabcircle
```

Uploads are identified by SHA-256 content hash, so the same PDF is skipped instead of being indexed twice.

Optional runtime settings:

```ini
BALOY_LLM_MODEL="gemini-flash-latest"
BALOY_EMBEDDING_MODEL="all-MiniLM-L6-v2"
BALOY_RETRIEVAL_K="5"
BALOY_CHUNK_SIZE="1000"
BALOY_CHUNK_OVERLAP="200"
BALOY_MAX_DOCUMENT_BYTES="26214400"
BALOY_ENV="development"
```

The included `Dockerfile` and `render.yaml` configure Boloy as a Render web service. Use `/health` for liveness and `/ready` for dependency readiness. The first deployment downloads the local embedding model.

See [docs/api-contract.md](docs/api-contract.md) for the NestJS integration contract and error behavior.

To run the lightweight deployed-service regression checks:

```bash
BALOY_API_URL=http://localhost:8000 \
BALOY_INTERNAL_TOKEN="your-token" \
python evaluate.py
```

---

6. Reboot the app. Boloy handles the SQLite database requirements automatically via `pysqlite3-binary`.

## License

Internal Tool for CollabCircle.
