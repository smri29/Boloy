import json
from pathlib import Path


def test_evaluation_set_contains_bilingual_grounded_cases():
    questions = json.loads((Path(__file__).parents[1] / "evals" / "questions.json").read_text())

    assert {item["language"] for item in questions} >= {"en", "bn", "auto"}
    for item in questions:
        assert item["expected_sources"]
        assert item["expected_pages"]
        assert item["grounded_expected"] is True
        assert item["organization_id"]
