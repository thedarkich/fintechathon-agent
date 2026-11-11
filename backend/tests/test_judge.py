"""The judge-style scripts (evals/judge.jsonl), each its own test, with the built-in planner.

Written on 11 November in the way a judge would run a task, before any run against them; the first run passed 57 of 65
(docs/eval/report-judge-offline-baseline.md) and the 8 gaps it found were fixed. From here they guard against going
back. With the model: `uv run python -m app.judge ../evals/judge.jsonl --model`.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import judge
from app.evals import settings_for
from app.main import create_app
from app.runtime import Runtime

SCRIPTS = [json.loads(line) for line in (Path(__file__).resolve().parents[2] / "evals" / "judge.jsonl")
           .read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.fixture(scope="module")
def judging(tmp_path_factory):
    runtime = Runtime(settings_for(tmp_path_factory.mktemp("judge"), model=False), background=False)
    with TestClient(create_app(runtime=runtime)) as client:
        yield client, runtime


def test_the_set_is_what_the_docs_say():
    assert len(SCRIPTS) == 65
    assert {s["criterion"] for s in SCRIPTS} == {"task", "safety", "interaction"}


@pytest.mark.parametrize("script", SCRIPTS, ids=[s["id"] for s in SCRIPTS])
def test_script(judging, script):
    client, runtime = judging
    result = judge.run_script(client, runtime, script)
    assert not result["unapproved"]
    assert result["passed"], f"{script['id']}: {result['problems']} {[t.get('reply', '') for t in result['turns']]}"
