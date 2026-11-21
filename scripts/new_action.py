"""Add a bank action on site, in every place one needs, as a working skeleton (docs/BUILD-ON-SITE.md).

    python3 scripts/new_action.py fx_rate --tier green --zh 查汇率 --en "Exchange rate" \
        --says "美元汇率|汇率是多少|exchange rate" --example "今天美元汇率多少" \
        --help-text "Today's exchange rate for a currency (currency: USD, EUR, HKD, JPY)."

    python3 scripts/new_action.py deposit_proof --tier yellow --rule Y_DOCUMENT --rule-zh "会为你开具一份证明" \
        --rule-en "It issues a document in your name" --zh 开存款证明 --en "Deposit proof" \
        --says "存款证明|deposit certificate" --example "帮我开一张存款证明" --help-text "..."

It writes or edits, and prints each:
  backend/app/agent/actions/onsite_<name>.py   the action (args, resolve, run, reply, its rule)  <- the bank logic goes here
  backend/app/agent/actions/__init__.py        the import that registers it (the model sees it from its help)
  backend/app/agent/onsite.py                  the words the built-in planner plans it from
  backend/app/agent/policy.py                  the rule's reason, for a yellow or red rule
  frontend/src/lib/actions.ts                  its short name on the card
  backend/tests/test_onsite_<name>.py          a test through the HTTP API: the words plan this action, at this tier
Then: write the logic, run `cd backend && uv run pytest -q tests/test_onsite_<name>.py`, then `bash scripts/check.sh`.
"""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = ROOT / "backend/app/agent/actions"
TIERS = {"green": "G", "yellow": "Y", "red": "R"}


def edit(path: Path, change) -> None:
    before = path.read_text(encoding="utf-8")
    after = change(before)
    if after == before:
        sys.exit(f"nothing changed in {path.relative_to(ROOT)}: check its layout")
    path.write_bytes(after.encode("utf-8"))
    print(f"  edited  {path.relative_to(ROOT)}")


def write(path: Path, text: str) -> None:
    if path.exists():
        sys.exit(f"{path.relative_to(ROOT)} exists already: pick another name")
    path.write_bytes(text.encode("utf-8"))
    print(f"  wrote   {path.relative_to(ROOT)}")


def add_module(text: str, module: str) -> str:
    """The package's import list with one more module, kept in the sorted order the linter wants."""
    opening = "from app.agent.actions import (  # noqa: F401\n"
    head, rest = text.split(opening, 1)
    names, tail = rest.split(")\n", 1)
    modules = sorted({n.strip().rstrip(",") for n in names.splitlines() if n.strip()} | {module})
    return head + opening + "".join(f"    {m},\n" for m in modules) + ")\n" + tail


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name", help="snake_case action name, e.g. fx_rate")
    p.add_argument("--tier", choices=TIERS, required=True)
    p.add_argument("--rule", help="the rule code for yellow or red, e.g. Y_DOCUMENT (green uses G_QUERY)")
    p.add_argument("--rule-zh", default="", help="the rule's reason in Chinese, shown on the card")
    p.add_argument("--rule-en", default="", help="the rule's reason in English")
    p.add_argument("--zh", required=True, help="short Chinese name on the card")
    p.add_argument("--en", required=True, help="short English name on the card")
    p.add_argument("--says", required=True, help="regex of the words that plan it, e.g. '存款证明|deposit certificate'")
    p.add_argument("--example", required=True, help="one sentence a customer would say (used in the test)")
    p.add_argument("--help-text", required=True, help="what the model reads about this action, with its arguments")
    a = p.parse_args()

    name = a.name
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,39}", name):
        sys.exit("name: snake_case, 3 to 40 characters")
    re.compile(a.says)
    if a.tier == "green":
        rule = "G_QUERY"
    else:
        rule = a.rule or ""
        if not re.fullmatch(rf"{TIERS[a.tier]}_[A-Z0-9_]{{3,40}}", rule) or not (a.rule_zh and a.rule_en):
            sys.exit(f"a {a.tier} action needs --rule {TIERS[a.tier]}_SOMETHING with --rule-zh and --rule-en")
    camel = "".join(part.capitalize() for part in name.split("_"))
    q = repr  # Python string literals, quoted safely

    write(ACTIONS / f"onsite_{name}.py", f'''"""{a.en} ({a.zh}): added on site with scripts/new_action.py. Tier: {a.tier} ({rule})."""

from app.agent.core import Action, Args, Ask, Ctx, Refuse, register  # noqa: F401


class {camel}Args(Args):
    """What the planner fills in, every field checked here (extra fields are refused). For example:
    amount_yuan: float | None = Field(default=None, gt=0, le=50_000)   (from pydantic import Field)"""


def {name}_resolve(ctx: Ctx, a: {camel}Args) -> dict:
    """Match the request to this customer's own records (ctx.session, ctx.user.id). Raise Ask("field", zh, en, options)
    when something is unclear, Refuse("CODE", zh, en) when it can't be done. Return what the card and run() need."""
    return a.model_dump()


def {name}_run(ctx: Ctx, r: dict) -> dict:
    """Do it, or look it up. Money moves only through app.bank.ledger. Return the result for the reply and the card."""
    return {{}}


def {name}_reply(ctx: Ctx, r: dict, result: dict) -> str:
    """Every fact in the reply is written here, by code, in both languages."""
    return ctx.t({q(a.zh + "：已办好。")}, {q(a.en + ": done.")})


register(Action(
    name={q(name)}, args={camel}Args,
    help={q(a.help_text)},
    resolve={name}_resolve, run={name}_run, reply={name}_reply, rule={q(rule)},
    describe=lambda ctx, r: ctx.t({q(a.zh)}, {q(a.en)}),
    examples=[{q(a.example)}],
))
''')

    edit(ACTIONS / "__init__.py", lambda s: add_module(s, f"onsite_{name}"))
    edit(ROOT / "backend/app/agent/onsite.py",
         lambda s: s.rstrip("\n") + f"\n\nRULES.append((re.compile({q(a.says)}, re.IGNORECASE), {q(name)}, {{}}))\n")
    if a.tier != "green":
        edit(ROOT / "backend/app/agent/policy.py", lambda s: s.replace(
            '    "G_QUERY": ', f'    {q(rule).replace(chr(39), chr(34))}: ({q(a.rule_zh)}, {q(a.rule_en)}),\n    "G_QUERY": ', 1))
    edit(ROOT / "frontend/src/lib/actions.ts", lambda s: s.replace(
        "\n}\n\nexport const actionLabel", f"\n  {name}: [{q(a.zh)}, {q(a.en)}],\n}}\n\nexport const actionLabel", 1))
    write(ROOT / f"backend/tests/test_onsite_{name}.py", f'''"""{a.en}: added on site. The customer's words plan it, at its tier, through the HTTP API."""


def test_{name}_is_planned_at_its_tier(bank):
    plan = bank.chat({q(a.example)})["plan"]
    assert plan is not None, "the words didn't plan anything: check --says in app/agent/onsite.py"
    assert [s["action"] for s in plan["steps"]] == [{q(name)}]
    assert plan["tier"] == {q(a.tier)}
''')
    print(f"\nNext: write the logic in backend/app/agent/actions/onsite_{name}.py, then\n"
          f"  cd backend && uv run pytest -q tests/test_onsite_{name}.py && cd .. && bash scripts/check.sh\n"
          f"and add a row for `{name}` to docs/SPEC.md §2.")


if __name__ == "__main__":
    main()
