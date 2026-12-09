import os
import sys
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


@lru_cache(maxsize=1)
def get_embedding_function():
    return HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)


def get_vector_store():
    """Loads the existing Vector DB if it exists, otherwise returns None."""
    if not os.path.isdir(PERSIST_DIRECTORY):
        return None

    if os.path.exists(PERSIST_DIRECTORY) and os.path.isdir(PERSIST_DIRECTORY):
        return Chroma(
            persist_directory=PERSIST_DIRECTORY,
            embedding_function=get_embedding_function(),
        )
    return None

def update_knowledge_base(uploaded_files):
    """Processes uploaded PDFs and adds them to the persistent DB."""
    embedding_function = get_embedding_function()
    all_splits = []
    
    for uploaded_file in uploaded_files:
        # Save temp file
        with open(uploaded_file.name, "wb") as f:
            f.write(uploaded_file.getbuffer())
        
        loader = PyPDFLoader(uploaded_file.name)
        docs = loader.load()
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
        )
        splits = text_splitter.split_documents(docs)
        all_splits.extend(splits)
        
        # Cleanup
        os.remove(uploaded_file.name)

    # Save to Chroma
    vector_store = Chroma.from_documents(
        documents=all_splits,
        embedding=embedding_function,
        persist_directory=PERSIST_DIRECTORY
    )
    return vector_store

def get_rag_chain(vector_store, language="auto"):
    """Creates the RAG chain (Retrieval + Generation)."""
    retriever = vector_store.as_retriever(
        search_kwargs={"k": RETRIEVAL_K},
    )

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

    question_answer_chain = create_stuff_documents_chain(llm, prompt_template)
    return create_retrieval_chain(history_aware_retriever, question_answer_chain)
