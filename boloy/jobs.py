"""Ingestion job lifecycle with a replaceable queue backend."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Callable, Protocol
import uuid
import json
import base64
import logging
import time

logger = logging.getLogger("boloy.jobs")


@dataclass
class Job:
    job_id: str
    organization_id: str
    filenames: list[str]
    status: str = "queued"
    error: str | None = None
    result: dict | None = None
    attempts: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class JobStore(Protocol):
    def create(self, organization_id: str, filenames: list[str]) -> Job: ...
    def get(self, job_id: str) -> Job | None: ...
    def update(self, job_id: str, **changes) -> Job | None: ...


class IngestionQueue(Protocol):
    """Queue boundary used by an optional independent ingestion worker."""

    def enqueue(self, job: Job, payloads: list[tuple[str, bytes]]) -> None: ...
    def dequeue(self, timeout: int = 0): ...


class InMemoryJobStore:
    """Local development backend; use Redis/another durable queue in production."""

    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._lock = Lock()

    def create(self, organization_id: str, filenames: list[str]) -> Job:
        job = Job(str(uuid.uuid4()), organization_id, filenames)
        with self._lock:
            self._jobs[job.job_id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def update(self, job_id: str, **changes) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            for key, value in changes.items():
                setattr(job, key, value)
            job.updated_at = datetime.now(timezone.utc).isoformat()
            return job

    def healthcheck(self) -> bool:
        return True


class RedisJobStore:
    """Durable job state backend; queue workers can consume the same job IDs."""

    def __init__(self, redis_url: str, ttl_seconds: int = 86400):
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError("redis package is required for BALOY_JOB_BACKEND=redis") from exc
        self.client = redis.Redis.from_url(redis_url, decode_responses=True)
        self.ttl_seconds = ttl_seconds

    def _key(self, job_id: str) -> str:
        return f"boloy:ingestion-job:{job_id}"

    @property
    def queue_key(self) -> str:
        return "boloy:ingestion-queue"

    def create(self, organization_id: str, filenames: list[str]) -> Job:
        job = Job(str(uuid.uuid4()), organization_id, filenames)
        self.client.setex(self._key(job.job_id), self.ttl_seconds, json.dumps(job.__dict__))
        return job

    def get(self, job_id: str) -> Job | None:
        payload = self.client.get(self._key(job_id))
        if not payload:
            return None
        values = json.loads(payload)
        values.setdefault("attempts", 0)
        return Job(**values)

    def update(self, job_id: str, **changes) -> Job | None:
        job = self.get(job_id)
        if not job:
            return None
        for key, value in changes.items():
            setattr(job, key, value)
        job.updated_at = datetime.now(timezone.utc).isoformat()
        self.client.setex(self._key(job_id), self.ttl_seconds, json.dumps(job.__dict__))
        return job

    def healthcheck(self) -> bool:
        return bool(self.client.ping())

    def enqueue(self, job: Job, payloads: list[tuple[str, bytes]]) -> None:
        """Persist upload bytes before publishing a task for a separate worker."""
        task = {
            "job_id": job.job_id,
            "organization_id": job.organization_id,
            "payloads": [
                {"filename": filename, "content": base64.b64encode(content).decode("ascii")}
                for filename, content in payloads
            ],
        }
        self.client.rpush(self.queue_key, json.dumps(task))

    def dequeue(self, timeout: int = 0):
        item = self.client.blpop(self.queue_key, timeout=timeout)
        if not item:
            return None
        task = json.loads(item[1])
        payloads = [
            (item["filename"], base64.b64decode(item["content"]))
            for item in task["payloads"]
        ]
        return task["job_id"], task["organization_id"], payloads


def build_job_store(settings):
    if settings.job_backend == "redis":
        if not settings.redis_url:
            raise RuntimeError("REDIS_URL is required when BALOY_JOB_BACKEND=redis")
        return RedisJobStore(settings.redis_url)
    return InMemoryJobStore()


def run_ingestion_job(
    store: JobStore,
    job_id: str,
    work: Callable[[], dict],
    max_attempts: int = 1,
    retry_delay_seconds: float = 1.0,
) -> None:
    """Run an idempotent ingestion task with bounded retries.

    Content-hash deduplication makes retries safe. The web process uses one
    attempt; an independent worker may opt into bounded retries for transient
    embedding or storage failures.
    """
    max_attempts = max(1, max_attempts)
    for attempt in range(1, max_attempts + 1):
        store.update(job_id, status="processing", attempts=attempt)
        try:
            result = work()
            store.update(job_id, status="completed", result=result)
            return
        except Exception:  # noqa: BLE001 - job state must record all failures
            if attempt < max_attempts:
                logger.warning(
                    "Ingestion job attempt failed; retrying",
                    extra={"job_id": job_id, "attempt": attempt},
                    exc_info=True,
                )
                if retry_delay_seconds > 0:
                    time.sleep(min(retry_delay_seconds * (2 ** (attempt - 1)), 5.0))
                continue
            logger.exception("Ingestion job failed", extra={"job_id": job_id})
            store.update(job_id, status="failed", error="Document ingestion failed")
