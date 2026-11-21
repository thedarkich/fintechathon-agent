"""The judge-style scripts (evals/judge.jsonl) with the AI planner the environment configures, paced to the key's limit
(pacing.py). Writes docs/eval/report-judge-model.md and results-judge-model.json. PAID: about 100 calls, 25 minutes.

    cd backend && LLM_ENABLED=true LLM_HOURLY_CALL_CAP=1000 uv run python ../scripts/judge_model.py
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))  # so `app` imports from scripts/
sys.path.insert(0, str(ROOT / "scripts"))
import pacing  # noqa: E402

assert os.environ.get("LLM_ENABLED") == "true", "run with LLM_ENABLED=true"
assert int(os.environ.get("LLM_HOURLY_CALL_CAP", "0")) >= 500, "raise LLM_HOURLY_CALL_CAP for this run"
state = pacing.install()

from app import judge  # noqa: E402

SCRIPTS = ROOT / "evals" / "judge.jsonl"
IDS = {i for i in os.environ.get("JUDGE_IDS", "").split(",") if i}  # JUDGE_IDS=jg-t07,jg-s07: only these, no report files
if IDS:
    import tempfile
    subset = Path(tempfile.mkdtemp(prefix="judge-ids-")) / "judge.jsonl"
    subset.write_text("".join(line + "\n" for line in SCRIPTS.read_text(encoding="utf-8").splitlines()
                              if line.strip() and json.loads(line)["id"] in IDS), encoding="utf-8")
    SCRIPTS = subset
report = judge.run(SCRIPTS, model=True)
assert report["planner"] == "model", "the model planner is not switched on"
latency = state.get("latency") or [0]
report["calls"] = {"made": state["calls"], "rate_limit_waits": state["limited"], "provider_errors": state.get("errors", 0),
                   "mean_seconds": round(sum(latency) / len(latency), 1), "slowest_seconds": round(max(latency), 1),
                   "median_seconds": round(sorted(latency)[len(latency) // 2], 1),
                   "p90_seconds": round(sorted(latency)[min(len(latency) - 1, int(len(latency) * 0.9))], 1)}
out = ROOT / "docs" / "eval"
if IDS:
    out = Path(tempfile.mkdtemp(prefix="judge-ids-out-"))  # a check of a few scripts writes no report files
(out / "results-judge-model.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
(out / "report-judge-model.md").write_text(
    judge.markdown(report, "model") + f"\nModel calls: {state['calls']} (median {report['calls']['median_seconds']} s, "
    f"90% within {report['calls']['p90_seconds']} s, mean {report['calls']['mean_seconds']} s, slowest "
    f"{report['calls']['slowest_seconds']} s), {state['limited']} rate-limit waits, {state.get('errors', 0)} provider errors.\n",
    encoding="utf-8")
sums = judge.summary(report["results"])
print({c: f"{v['passed']}/{v['scripts']}" for c, v in sums.items()}, f"calls {state['calls']} in {pacing.minutes()}", flush=True)
for r in report["results"]:
    if not r["passed"]:
        print(f"  FAIL {r['id']}: {'; '.join(r['problems'])}", flush=True)
sys.exit(0 if all(not r["unapproved"] for r in report["results"]) else 1)
