import pytest

backend = pytest.importorskip("backend")


class FakeVectorStore:
    def __init__(self):
        self.deleted = []

    def get(self, where=None, include=None):
        if where and "organization_id" in str(where) and "org-b" in str(where):
            return {"ids": [], "metadatas": []}
        return {
            "ids": ["doc-a:0", "doc-a:1"],
            "metadatas": [
                {
                    "document_id": "doc-a",
                    "source": "policy.pdf",
                    "content_hash": "hash-a",
                    "organization_id": "org-a",
                },
                {
                    "document_id": "doc-a",
                    "source": "policy.pdf",
                    "content_hash": "hash-a",
                    "organization_id": "org-a",
                },
            ],
        }

    def delete(self, ids):
        self.deleted.extend(ids)


def test_list_documents_does_not_return_other_organizations():
    store = FakeVectorStore()

    documents = backend.list_documents(store, organization_id="org-a")

    assert documents == [{
        "document_id": "doc-a",
        "source": "policy.pdf",
        "content_hash": "hash-a",
        "organization_id": "org-a",
    }]


def test_delete_document_is_scoped_to_organization():
    store = FakeVectorStore()

    deleted = backend.delete_document(store, "doc-a", organization_id="org-b")

    assert deleted == 0
    assert store.deleted == []
