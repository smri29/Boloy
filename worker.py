"""Optional independent ingestion worker for a Redis-backed deployment.

Use this only after the vector store is shared or managed. A worker must not
write to a local Chroma directory that belongs to a different web instance.
"""

import logging
import os
import time

from dotenv import load_dotenv

load_dotenv()

import backend
from boloy.config import load_settings
from boloy.jobs import RedisJobStore, run_ingestion_job

logging.basicConfig(level=os.getenv("BALOY_LOG_LEVEL", "INFO"))
logger = logging.getLogger("boloy.worker")


def process_one(store: RedisJobStore) -> bool:
    task = store.dequeue(timeout=5)
    if not task:
        return False
    job_id, organization_id, payloads = task

    def work():
        result = backend.ingest_documents(payloads, organization_id=organization_id)
        return {"ingested": result["ingested"], "skipped": result["skipped"]}

    run_ingestion_job(store, job_id, work, max_attempts=3)
    return True


def main() -> None:
    settings = load_settings()
    errors = settings.validate_for_startup()
    if errors:
        raise RuntimeError("Invalid Boloy worker configuration: " + "; ".join(errors))
    if settings.job_backend != "redis" or not settings.redis_url:
        raise RuntimeError("The ingestion worker requires BALOY_JOB_BACKEND=redis and REDIS_URL")

    store = RedisJobStore(settings.redis_url)
    logger.info("Boloy ingestion worker started")
    while True:
        process_one(store)
        time.sleep(0.1)


if __name__ == "__main__":
    main()
