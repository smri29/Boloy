"""List Gemini models available to the configured API key.

This diagnostic uses the official REST endpoint so it does not pull the
deprecated ``google-generativeai`` compatibility SDK into Boloy.
"""

import json
import os
import sys
import urllib.error
import urllib.request

from dotenv import load_dotenv


def main() -> int:
    load_dotenv()
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        print("GOOGLE_API_KEY is not configured", file=sys.stderr)
        return 1

    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
    except (urllib.error.URLError, json.JSONDecodeError) as error:
        print(f"Gemini model lookup failed: {error}", file=sys.stderr)
        return 1

    print("Models supporting generateContent:")
    for model in payload.get("models", []):
        if "generateContent" in model.get("supportedGenerationMethods", []):
            print(model.get("name", "unknown"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
