"""Pure upload validation helpers shared by API and worker paths."""

from pathlib import Path


def safe_filename(filename: str) -> str:
    return Path(filename).name


def is_pdf_payload(filename: str | None, content: bytes) -> bool:
    return bool(filename and filename.lower().endswith(".pdf") and content.startswith(b"%PDF"))
