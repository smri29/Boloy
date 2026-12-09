# Boloy operations and scaling

## Current storage

The current backend uses a local Chroma persistence directory behind the `ChromaStorage` adapter. It is suitable for development and a single Render instance with durable storage attached. It is not safe to treat an ephemeral Render filesystem as a backup, and it is not a horizontally scalable shared vector store.

The supplied `render.yaml` attaches a 10 GB persistent disk at `/app/chroma_db`
and uses a paid single-instance plan. If the service remains on an ephemeral/free
filesystem, the knowledge base can disappear on redeploy. The disk is persistence,
not a backup.

Before running multiple Boloy instances, migrate the storage adapter to PostgreSQL/pgvector, Qdrant, or a managed Chroma deployment. The organization and document metadata fields are already part of the storage contract.

## Backups

Back up both:

- The Chroma persistence directory
- The original PDF files and their document metadata

Test restoration regularly in an isolated environment. A vector index without the original source files is not a complete backup.

## Ingestion jobs

The API returns a job ID and processes ingestion in a background task. The default `memory` job store is intentionally simple for development and single-instance operation. Jobs disappear on restart and are not shared across instances. Render production must set `BALOY_JOB_BACKEND=redis` and provide `REDIS_URL`.

The current Redis implementation provides durable job state, while the web process still executes the ingestion work. This is suitable for a single web instance but is not yet a horizontally scalable worker pool. Before adding multiple web instances or large uploads, introduce the documented worker queue: a worker should consume jobs independently, update durable status, and retry transient PDF/embedding failures with bounded backoff.

The queue boundary and worker entrypoint are available in `boloy.jobs.RedisJobStore`
and `worker.py`. The current API intentionally keeps web-process background execution
as the default until a shared/managed vector store is enabled; otherwise a separate
worker would write to a different local filesystem. After that migration, run
`python worker.py` as a separate Render worker service.

Recommended production topology:

```text
NestJS → Boloy API → Redis queue → Boloy worker → managed vector store
                                     ↘ object storage for source PDFs
```

## Health checks

- `/health` verifies liveness.
- `/ready` verifies required configuration and knowledge-base availability.

Render should use `/ready` for deployment health checks. Alert on repeated readiness failures and ingestion jobs entering `failed` state.

## Security operations

- Keep `GOOGLE_API_KEY` and `BALOY_INTERNAL_TOKEN` in Render secrets.
- Rotate the internal token periodically and update NestJS at the same time.
- Never expose Boloy directly to browser clients.
- Keep organization authorization in NestJS and repeat organization filtering in Boloy.
- Avoid logging message bodies, retrieved document text, or secrets.
- Keep Chroma telemetry disabled (`ANONYMIZED_TELEMETRY=FALSE`) unless the company explicitly approves the telemetry behavior.
- `BALOY_RATE_LIMIT_PER_MINUTE` enables a local chat limiter for single-instance deployments. For multiple instances, enforce the distributed limit in NestJS or replace this store with Redis.
