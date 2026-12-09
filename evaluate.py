"""Small smoke evaluator for the deployed Boloy API.

Usage:
    BALOY_API_URL=http://localhost:8000 BALOY_INTERNAL_TOKEN=... python evaluate.py
"""

import json
import os
import sys
import urllib.request
from pathlib import Path


def call_api(base_url, token, question):
    payload = json.dumps({
        "message": question["question"],
        "language": question["language"],
        "organization_id": question["organization_id"],
    }).encode()
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "X-Boloy-Token": token,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read())


def main():
    base_url = os.getenv("BALOY_API_URL", "http://localhost:8000")
    token = os.getenv("BALOY_INTERNAL_TOKEN", "")
    questions_path = Path(__file__).parent / "evals" / "questions.json"
    questions = json.loads(questions_path.read_text(encoding="utf-8"))
    failures = []

    for question in questions:
        try:
            result = call_api(base_url, token, question)
            passed = bool(result.get("answer")) and bool(result.get("citations"))
            print(f"{'PASS' if passed else 'FAIL'} {question['id']}")
            if not passed:
                failures.append(question["id"])
        except Exception as error:
            print(f"FAIL {question['id']}: {error}")
            failures.append(question["id"])

    print(f"{len(questions) - len(failures)}/{len(questions)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
