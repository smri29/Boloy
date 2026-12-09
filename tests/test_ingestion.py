from langchain_core.documents import Document

import backend


class FakeStore:
    def __init__(self):
        self.added = []
        self.updates = []
        self._collection = self

    def get(self, where=None, include=None):
        if where and "content_hash" in str(where):
            return {"ids": [], "metadatas": []}
        return {
            "ids": ["legacy-1"],
            "metadatas": [{"source": "legacy.pdf"}],
        }

    def add_documents(self, documents, ids):
        self.added.extend(zip(documents, ids))

    def update(self, ids, metadatas):
        self.updates.append((ids, metadatas))


def test_ingestion_skips_duplicate_content_in_one_batch(monkeypatch, tmp_path):
    store = FakeStore()

    class Adapter:
        def __init__(self, *_args):
            pass

        def open(self):
            return store

    class Loader:
        def __init__(self, _path):
            pass

        def load(self):
            return [Document(page_content="CollabCircle policy", metadata={"page": 0})]

    monkeypatch.setattr(backend, "PERSIST_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(backend, "ChromaStorage", Adapter)
    monkeypatch.setattr(backend, "PyPDFLoader", Loader)

    result = backend.ingest_documents([
        ("policy.pdf", b"%PDF-same"),
        ("renamed-policy.pdf", b"%PDF-same"),
    ], organization_id="org-a")

    assert len(result["ingested"]) == 1
    assert result["skipped"] == ["renamed-policy.pdf"]
    assert len(store.added) == 1


def test_legacy_metadata_migration_adds_default_organization():
    store = FakeStore()

    backend.ensure_organization_metadata(store)

    assert store.updates == [
        (["legacy-1"], [{"source": "legacy.pdf", "organization_id": backend.DEFAULT_ORGANIZATION_ID}])
    ]
