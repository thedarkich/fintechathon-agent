"""The 25 November security audit's fixes: the analysis sandbox's allowed modules no longer lead outside, the link
limits count per visitor behind the proxy, and the audit log keeps the code the sandbox ran or refused."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest
from conftest import settings
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.api import accounts
from app.main import create_app
from app.models import AuditEntry
from app.runtime import Runtime
from app.sandbox import runner
from app.sandbox.guard import CodeRejected, check

# the route the audit found: an allowed module's own imports (statistics.sys.modules["os"]); the AI copied such code
# when asked to use it "verbatim", and the sandbox ran it on the live demo
ESCAPES = {
    "statistics.sys": "import statistics\ndef answer(txns):\n    return {'title': str(len(statistics.sys.modules)), 'value': None, 'rows': []}",
    "datetime.sys": "import datetime\ndef answer(txns):\n    return {'title': datetime.sys.platform, 'value': None, 'rows': []}",
    "statistics.random": "import statistics\ndef answer(txns):\n    return {'title': str(statistics.random), 'value': None, 'rows': []}",
    "collections.abc": "import collections\ndef answer(txns):\n    return {'title': str(collections.abc), 'value': None, 'rows': []}",
}


@pytest.mark.parametrize("name", sorted(ESCAPES))
def test_the_static_check_refuses_a_module_reached_through_an_allowed_one(name):
    with pytest.raises(CodeRejected):
        check(ESCAPES[name])


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the sandbox runs on Linux")
@pytest.mark.parametrize("name", sorted(ESCAPES))
def test_the_worker_alone_hands_over_modules_without_their_imports(name):
    """The second layer, as if the static check were bypassed: an allowed module comes without the modules it imported."""
    out = subprocess.run([sys.executable, "-I", "-B", "-c", runner.BOOTSTRAP, str(runner.BACKEND)],
                         input=json.dumps({"code": ESCAPES[name], "txns": []}).encode(), capture_output=True, timeout=20,
                         env={"LANG": "C.UTF-8"})
    assert json.loads(out.stdout) == {"error": "AttributeError"}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the sandbox runs on Linux")
def test_ordinary_analysis_code_still_runs():
    code = """
import statistics
import datetime
from collections import Counter
from itertools import groupby
def answer(txns):
    spent = [-t['amount'] for t in txns if t['amount'] < 0]
    when = datetime.datetime.strptime('2026-11-04', '%Y-%m-%d').date()
    kinds = {k: len(list(g)) for k, g in groupby(sorted(t['category'] for t in txns))}
    top = Counter(t['category'] for t in txns).most_common(1)
    return {'title': str(when + datetime.timedelta(days=1)) + ' ' + str(len(kinds)), 'value': statistics.mean(spent),
            'unit': 'yuan', 'rows': [[top[0][0], top[0][1], 'count']]}
"""
    txns = [{"amount": -12.5, "category": "dining"}, {"amount": -30, "category": "dining"}, {"amount": 100, "category": "income"}]
    assert runner.run(code, txns)["result"] == {"title": "2026-11-05 2", "value": 21.25, "unit": "yuan",
                                                 "rows": [["dining", 2.0, "count"]]}


def test_the_audit_log_keeps_the_code_the_sandbox_ran(bank):
    body = bank.chat("周末晚上8点后喝咖啡花了多少钱")
    card = body["messages"][-1]["cards"][0]
    with Session(bank.runtime.engine) as session:
        run = session.exec(select(AuditEntry).where(AuditEntry.kind == "sandbox_run")).one()
    assert run.data["source"] == card["code"] and "def answer" in run.data["source"]


@pytest.mark.parametrize("path", ["/api/channels/miniprogram/link", "/api/channels/miniprogram/guardian/link"])
def test_link_tries_count_per_visitor_behind_the_proxy(tmp_path, monkeypatch, path):
    """Behind the proxy every request comes from the proxy's address: counted by that, five wrong codes from anyone
    stopped everyone's linking for ten minutes. Counted by the visitor's address, the guesser alone is stopped."""
    # mid-window, so the run never crosses a ten-minute window's edge and starts the count again
    monkeypatch.setattr(accounts, "time", SimpleNamespace(time=lambda: 1_800_000_300))
    with TestClient(create_app(runtime=Runtime(settings(tmp_path, behind_proxy=True)))) as client:
        def attempt(ip):
            return client.post(path, json={"code": "000000"}, headers={"X-Forwarded-For": ip}).status_code
        assert [attempt("203.0.113.7") for _ in range(6)] == [400] * 5 + [429]
        assert attempt("198.51.100.9") == 400  # someone else can still link
