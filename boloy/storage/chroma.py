"""Chroma adapter used by the current Boloy storage implementation."""

from pathlib import Path

from langchain_chroma import Chroma


class ChromaStorage:
    """Small adapter boundary for replacing Chroma with a managed backend later."""

    def __init__(self, persist_directory: str, embedding_function):
        self.persist_directory = persist_directory
        self.embedding_function = embedding_function
        self._store = None

    def open(self) -> Chroma:
        Path(self.persist_directory).mkdir(parents=True, exist_ok=True)
        self._store = Chroma(
            persist_directory=self.persist_directory,
            embedding_function=self.embedding_function,
        )
        return self._store

    @property
    def store(self) -> Chroma:
        return self._store or self.open()

    def search(self, query: str, organization_id: str | None = None, k: int = 5):
        search_kwargs = {"k": k}
        if organization_id:
            search_kwargs["filter"] = {"organization_id": organization_id}
        return self.store.as_retriever(search_kwargs=search_kwargs).invoke(query)

    def add_documents(self, documents, organization_id: str, ids: list[str] | None = None):
        for document in documents:
            document.metadata.setdefault("organization_id", organization_id)
        return self.store.add_documents(documents=documents, ids=ids)

    def list_documents(self, organization_id: str):
        records = self.store.get(include=["metadatas"])
        documents = {}
        for metadata in records.get("metadatas", []):
            if not metadata or metadata.get("organization_id") != organization_id:
                continue
            document_id = metadata.get("document_id") or metadata.get("source")
            if document_id and document_id not in documents:
                documents[document_id] = {
                    "document_id": document_id,
                    "source": metadata.get("source"),
                    "content_hash": metadata.get("content_hash"),
                    "organization_id": organization_id,
                }
        return list(documents.values())

    def delete_document(self, document_id: str, organization_id: str):
        records = self.store.get(
            where={"$and": [
                {"document_id": document_id},
                {"organization_id": organization_id},
            ]},
            include=["metadatas"],
        )
        ids = records.get("ids", [])
        if ids:
            self.store.delete(ids=ids)
        return len(ids)
