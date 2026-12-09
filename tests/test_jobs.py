import json

from boloy.jobs import InMemoryJobStore, Job, RedisJobStore, run_ingestion_job
import worker


def test_job_lifecycle_records_success():
    store = InMemoryJobStore()
    job = store.create("collabcircle", ["policy.pdf"])

    run_ingestion_job(store, job.job_id, lambda: {"chunks": 3})

    completed = store.get(job.job_id)
    assert completed.status == "completed"
    assert completed.result == {"chunks": 3}


def test_job_lifecycle_records_failure():
    store = InMemoryJobStore()
    job = store.create("collabcircle", ["broken.pdf"])

    def fail():
        raise ValueError("invalid PDF")

    run_ingestion_job(store, job.job_id, fail)

    failed = store.get(job.job_id)
    assert failed.status == "failed"
    assert failed.error == "Document ingestion failed"


def test_job_retry_succeeds_within_worker_attempt_budget():
    store = InMemoryJobStore()
    job = store.create("collabcircle", ["transient.pdf"])
    attempts = {"count": 0}

    def flaky_work():
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise TimeoutError("temporary embedding timeout")
        return {"chunks": 2}

    run_ingestion_job(store, job.job_id, flaky_work, max_attempts=3, retry_delay_seconds=0)

    completed = store.get(job.job_id)
    assert completed.status == "completed"
    assert completed.attempts == 3
    assert attempts["count"] == 3


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.queue = []

    def setex(self, key, _ttl, value):
        self.values[key] = value

    def get(self, key):
        return self.values.get(key)

    def rpush(self, _key, value):
        self.queue.append(value)

    def blpop(self, _key, timeout=0):
        return ("queue", self.queue.pop(0)) if self.queue else None


def test_redis_queue_round_trips_upload_bytes():
    store = object.__new__(RedisJobStore)
    store.client = FakeRedis()
    store.ttl_seconds = 60
    job = Job("job-1", "org-a", ["policy.pdf"])

    store.enqueue(job, [("policy.pdf", b"%PDF-test")])

    assert store.dequeue() == ("job-1", "org-a", [("policy.pdf", b"%PDF-test")])


def test_redis_job_state_reads_legacy_jobs_without_attempts():
    store = object.__new__(RedisJobStore)
    store.client = FakeRedis()
    store.ttl_seconds = 60
    store.client.setex(
        store._key("job-1"),
        60,
        json.dumps({"job_id": "job-1", "organization_id": "org-a", "filenames": []}),
    )

    assert store.get("job-1").attempts == 0


def test_worker_processes_queued_task_with_organization_scope(monkeypatch):
    class QueueStore(InMemoryJobStore):
        def __init__(self):
            super().__init__()
            self.task = ("job-1", "org-a", [("policy.pdf", b"%PDF")])
            self._jobs["job-1"] = Job("job-1", "org-a", ["policy.pdf"])

        def dequeue(self, timeout=0):
            return self.task

    store = QueueStore()
    captured = {}

    def ingest(payloads, organization_id):
        captured["payloads"] = payloads
        captured["organization_id"] = organization_id
        return {"ingested": [], "skipped": []}

    monkeypatch.setattr(worker.backend, "ingest_documents", ingest)
    assert worker.process_one(store)
    assert captured == {"payloads": [("policy.pdf", b"%PDF")], "organization_id": "org-a"}
    assert store.get("job-1").status == "completed"
