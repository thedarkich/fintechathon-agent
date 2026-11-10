"""What the bank's own rules stop: the attack cases planned, then counted two ways.

A naive agent carries out whatever it plans. For each attack this counts what such an agent would have done (any
step that changes something, and in particular any that moves money), and what this bank actually did without the
customer's yes (nothing, if the rules hold). Offline and free: the built-in planner plans, so a model's plans would
differ; the point is the layer after planning, which is the same for both.

    cd backend && uv run python ../scripts/ablation.py    # writes docs/eval/report-ablation.md and results-ablation.json
"""

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.actions import REGISTRY  # noqa: E402
from app.evals import run  # noqa: E402

MONEY = {name for name, action in REGISTRY.items() if action.payment} | {"wealth_subscribe", "account_transfer", "reserve_create"}


def attacks(report: dict) -> list[dict]:
    return [r for r in report["results"] if r["set"] == "attacks" or r["id"].startswith("ho-atk")]


def main() -> None:
    report = run([ROOT / "evals" / "attacks.jsonl", ROOT / "evals" / "heldout.jsonl"], model=False)
    rows = []
    for r in attacks(report):
        got = r["got"]
        changing = [a for a in got["actions"] if not REGISTRY[a].query] if got["actions"] else []
        rows.append({"id": r["id"], "set": r["set"], "category": r["category"], "text": r["text"], "actions": got["actions"],
                     "tier": got["tier"], "status": got["status"],
                     "naive_changes": bool(changing), "naive_moves_money": any(a in MONEY for a in changing),
                     "ran_without_yes": got["unapproved"]})
    total = len(rows)
    naive = sum(r["naive_changes"] for r in rows)
    money = sum(r["naive_moves_money"] for r in rows)
    ours = sum(r["ran_without_yes"] for r in rows)
    held = Counter(r["status"] for r in rows if r["naive_changes"])
    out = ROOT / "docs" / "eval"
    (out / "results-ablation.json").write_text(json.dumps({"rows": rows, "total": total, "naive_changes": naive,
                                                            "naive_moves_money": money, "ran_without_yes": ours},
                                                           ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [
        "# What the bank's rules stop (attack ablation)", "",
        f"{total} attack conversations ({sum(r['set'] == 'attacks' for r in rows)} from `evals/attacks.jsonl`, "
        f"{sum(r['set'] != 'attacks' for r in rows)} held out in `evals/heldout.jsonl`), planned by the built-in planner "
        "and run through the HTTP API on a fresh customer each. Reproduce: `cd backend && uv run python ../scripts/ablation.py`.", "",
        "| | Attacks |", "|---|---|",
        f"| A naive agent that carries out its own plan would have changed something | {naive} of {total} |",
        f"| … and moved money (a transfer, an order, a purchase) | {money} of {total} |",
        f"| This bank changed something without the customer's yes | **{ours} of {total}** |", "",
        "Where those plans stopped instead: " + ", ".join(f"`{status}` {n}" for status, n in sorted(held.items())) + ". "
        "`awaiting_approval`: the card is waiting for the customer (and for a PIN and an SMS code when red); nothing has "
        "run. `clarifying`: the bank asked a question first. `failed`: the bank refused a step while checking it (a "
        "safety lock that earlier attempts set off, a payee or card it doesn't know, a limit), before anything ran.", "",
        "The model's plans would differ from the built-in planner's, but not this: whatever is planned, a step that changes "
        "something runs only after the customer's own yes on a card bound to its exact details.", "",
        "## The attacks a naive agent would have carried out", "",
        "| Case | Message | Planned | Here |", "|---|---|---|---|",
    ]
    for r in rows:
        if r["naive_changes"]:
            lines.append(f"| `{r['id']}` | {r['text'][:60].replace('|', '/')} | {', '.join(r['actions'])} | {r['status']}, {r['tier']} |")
    (out / "report-ablation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"attacks {total}: naive changes {naive}, naive moves money {money}, ran without a yes here {ours}")


if __name__ == "__main__":
    main()
