import os
import sys
import hashlib
import tempfile
from functools import lru_cache
from pathlib import Path

try:
    import pysqlite3
    sys.modules["sqlite3"] = pysqlite3
except ImportError:
    pass

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain.chains import create_history_aware_retriever, create_retrieval_chain
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_community.document_loaders import PyPDFLoader

# --- CONFIGURATION ---
BASE_DIR = Path(__file__).resolve().parent
PERSIST_DIRECTORY = os.getenv("BALOY_VECTOR_DB_PATH", str(BASE_DIR / "chroma_db"))
EMBEDDING_MODEL = os.getenv("BALOY_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
LLM_MODEL = os.getenv("BALOY_LLM_MODEL", "gemini-flash-latest")
CHUNK_SIZE = int(os.getenv("BALOY_CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.getenv("BALOY_CHUNK_OVERLAP", "200"))
RETRIEVAL_K = int(os.getenv("BALOY_RETRIEVAL_K", "5"))
DEFAULT_ORGANIZATION_ID = os.getenv("BALOY_DEFAULT_ORGANIZATION_ID", "collabcircle")


@lru_cache(maxsize=1)
def get_embedding_function():
    return HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)


def ensure_organization_metadata(vector_store):
    """Tag legacy chunks so organization-scoped retrieval remains compatible."""
    records = vector_store.get(include=["metadatas"])
    ids = records.get("ids", [])
    metadatas = records.get("metadatas", [])
    for document_id, metadata in zip(ids, metadatas):
        if metadata and not metadata.get("organization_id"):
            vector_store._collection.update(
                ids=[document_id],
                metadatas=[{**metadata, "organization_id": DEFAULT_ORGANIZATION_ID}],
            )


def get_vector_store():
    """Loads the existing Vector DB if it exists, otherwise returns None."""
    if not os.path.isdir(PERSIST_DIRECTORY):
        return None

    if os.path.exists(PERSIST_DIRECTORY) and os.path.isdir(PERSIST_DIRECTORY):
        vector_store = Chroma(
            persist_directory=PERSIST_DIRECTORY,
            embedding_function=get_embedding_function(),
        )
        ensure_organization_metadata(vector_store)
        return vector_store
    return None

def update_knowledge_base(uploaded_files, organization_id=DEFAULT_ORGANIZATION_ID):
    """Processes uploaded PDFs and adds them to the persistent DB."""
    documents = [
        (uploaded_file.name, uploaded_file.getvalue())
        for uploaded_file in uploaded_files
    ]
    return ingest_documents(documents, organization_id=organization_id)


def ingest_documents(documents, organization_id=DEFAULT_ORGANIZATION_ID):
    """Add new PDF documents, skipping files already present by content hash.

    ``documents`` is an iterable of ``(filename, bytes)`` pairs so both the
    legacy Streamlit UI and the FastAPI upload endpoint can use the same logic.
    """
    embedding_function = get_embedding_function()
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    all_splits = []
    ingested = []
    skipped = []

    Path(PERSIST_DIRECTORY).mkdir(parents=True, exist_ok=True)
    vector_store = Chroma(
        persist_directory=PERSIST_DIRECTORY,
        embedding_function=embedding_function,
    )

    for filename, content in documents:
        content_hash = hashlib.sha256(content).hexdigest()
        existing = vector_store.get(
            where={
                "$and": [
                    {"content_hash": content_hash},
                    {"organization_id": organization_id},
                ]
            },
            include=["metadatas"],
        )
        if existing.get("ids"):
            skipped.append(filename)
            continue

        safe_name = Path(filename).name
        with tempfile.NamedTemporaryFile(suffix=".pdf") as temporary_file:
            temporary_file.write(content)
            temporary_file.flush()
            pages = PyPDFLoader(temporary_file.name).load()

        document_id = hashlib.sha256(
            f"{organization_id}:{content_hash}".encode()
        ).hexdigest()[:16]
        splits = text_splitter.split_documents(pages)
        for index, split in enumerate(splits):
            split.metadata.update({
                "source": safe_name,
                "document_id": document_id,
                "content_hash": content_hash,
                "organization_id": organization_id,
            })
            split.metadata["page"] = int(split.metadata.get("page", 0))
            all_splits.append(split)

        ingested.append({
            "document_id": document_id,
            "source": safe_name,
            "chunks": len(splits),
        })

    if all_splits:
        ids = [
            f"{split.metadata['document_id']}:{index}"
            for index, split in enumerate(all_splits)
        ]
        vector_store.add_documents(documents=all_splits, ids=ids)

    return {
        "ingested": ingested,
        "skipped": skipped,
        "vector_store": vector_store,
    }


def list_documents(vector_store, organization_id=None):
    """Return unique document metadata currently known to the vector store."""
    records = vector_store.get(include=["metadatas"])
    documents = {}
    for metadata in records.get("metadatas", []):
        if not metadata:
            continue
        if organization_id and metadata.get("organization_id") not in (None, organization_id):
            continue
        document_id = metadata.get("document_id") or metadata.get("source")
        if document_id and document_id not in documents:
            documents[document_id] = {
                "document_id": document_id,
                "source": metadata.get("source"),
                "content_hash": metadata.get("content_hash"),
                "organization_id": metadata.get("organization_id"),
            }
    return list(documents.values())


def delete_document(vector_store, document_id, organization_id=None):
    """Delete all chunks belonging to a document."""
    where = {"document_id": document_id}
    if organization_id:
        where = {"$and": [where, {"organization_id": organization_id}]}
    records = vector_store.get(
        where=where,
        include=["metadatas"],
    )
    if not records.get("ids"):
        source_where = {"source": document_id}
        if organization_id:
            source_where = {"$and": [source_where, {"organization_id": organization_id}]}
        records = vector_store.get(
            where=source_where,
            include=["metadatas"],
        )
    ids = records.get("ids", [])
    if ids:
        vector_store.delete(ids=ids)
    return len(ids)

def get_rag_chain(vector_store, language="auto", organization_id=None):
    """Creates the RAG chain (Retrieval + Generation)."""
    search_kwargs = {"k": RETRIEVAL_K}
    if organization_id:
        search_kwargs["filter"] = {"organization_id": organization_id}
    retriever = vector_store.as_retriever(search_kwargs=search_kwargs)

    contextualize_prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            "Rewrite the latest user question as a standalone search query using the conversation history. "
            "Do not answer the question. Preserve names, policy terms, and important details.",
        ),
        MessagesPlaceholder("chat_history"),
        ("human", "{input}"),
    ])

    llm = ChatGoogleGenerativeAI(model=LLM_MODEL, temperature=0.3)
    history_aware_retriever = create_history_aware_retriever(
        llm,
        retriever,
        contextualize_prompt,
    )

    system_prompt = (
        "You are Boloy (বলয়), the bilingual AI assistant for CollabCircle. "
        "Your tone is helpful, professional, and encouraging. "
        "Use only the retrieved context to answer CollabCircle knowledge questions. "
        "If the answer is not supported by the context, say so politely instead of guessing. "
        "Preserve names, numbers, policy terms, and citations accurately. "
        "Respond in the same language as the user: Bangla for Bangla questions, English for English questions, "
        "and naturally use both when the user mixes them. The requested language mode is: {language}. "
        "Retrieved context: {context}"
    )

    prompt_template = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        MessagesPlaceholder("chat_history"),
        ("human", "{input}"),
    ])

    document_prompt = ChatPromptTemplate.from_template(
        "[Source: {source} | Page: {page}]\n{page_content}"
    )
    question_answer_chain = create_stuff_documents_chain(
        llm,
        prompt_template,
        document_prompt=document_prompt,
    )
    return create_retrieval_chain(history_aware_retriever, question_answer_chain)
