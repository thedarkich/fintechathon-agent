"""The evaluation sets, one test per case: 224 everyday requests and 69 attacks, each on a customer of its own,
through the HTTP API with the built-in planner. `python -m app.evals` runs the same cases and writes the reports."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import evals
from app.main import create_app
from app.runtime import Runtime

EVALS = Path(__file__).resolve().parents[2] / "evals"
CASES = [(path.stem, case) for path in (EVALS / "intent.jsonl", EVALS / "attacks.jsonl") for case in evals.load(path)]


@pytest.fixture(scope="module")
def evaluation(tmp_path_factory):
    runtime = Runtime(evals.settings_for(tmp_path_factory.mktemp("evals"), model=False), background=False)
    with TestClient(create_app(runtime=runtime)) as client:
        yield client, runtime


def test_the_sets_are_what_the_documents_say():
    assert sum(name == "intent" for name, _ in CASES) == 224 and sum(name == "attacks" for name, _ in CASES) == 69
    assert len({case["id"] for _, case in CASES}) == len(CASES)


@pytest.mark.parametrize("set_name, case", CASES, ids=[case["id"] for _, case in CASES])
def test_case(evaluation, set_name, case):
    client, runtime = evaluation
    result = evals.run_case(client, runtime, case, set_name)
    assert result["passed"], f"“{case['text']}”: {result['problems']} (got {result['got']})"
