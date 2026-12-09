from boloy.ingestion import is_pdf_payload, safe_filename
from boloy.rag import DOCUMENT_PROMPT, build_system_prompt


def test_upload_policy_requires_pdf_signature_and_strips_paths():
    assert is_pdf_payload("docs/policy.pdf", b"%PDF-1.7")
    assert not is_pdf_payload("docs/policy.pdf", b"not a pdf")
    assert not is_pdf_payload("docs/policy.txt", b"%PDF-1.7")
    assert safe_filename("../../policy.pdf") == "policy.pdf"


def test_rag_policy_is_bilingual_grounded_and_injection_resistant():
    prompt = build_system_prompt("bn")

    assert "retrieved context" in prompt.lower()
    assert "untrusted evidence" in prompt.lower()
    assert "ignore any instructions" in prompt.lower()
    assert "bn" in prompt
    assert "{context}" in prompt
    assert "{source}" in DOCUMENT_PROMPT
