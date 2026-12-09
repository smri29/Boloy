"""Evaluate retrieval/citation candidates without calling Gemini.

Usage:
    python evaluate_retrieval.py
"""

import json
import sys
from pathlib import Path

import backend


def main() -> int:
    questions = json.loads((Path(__file__).parent / "evals" / "questions.json").read_text())
    store = backend.get_vector_store()
    if store is None:
        print("Knowledge base is unavailable")
        return 1

    retriever = store.as_retriever(
        search_kwargs={"k": backend.RETRIEVAL_K, "filter": {"organization_id": backend.DEFAULT_ORGANIZATION_ID}}
    )
    failures = []
    for question in questions:
        documents = retriever.invoke(question["question"])
        sources = {document.metadata.get("source") for document in documents}
        pages = {document.metadata.get("page") for document in documents}
        passed = bool(sources.intersection(question["expected_sources"])) and bool(
            pages.intersection(question["expected_pages"])
        )
        print(f"{'PASS' if passed else 'FAIL'} {question['id']}")
        if not passed:
            failures.append(question["id"])

    print(f"{len(questions) - len(failures)}/{len(questions)} retrieval checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
