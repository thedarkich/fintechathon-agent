"""The hook for actions added on site (app/agent/onsite.py, scripts/new_action.py): its words are read before the
general rules, and with no rule added it changes nothing."""

import re
from datetime import date

from app.agent import offline, onsite


def test_with_no_onsite_rules_the_planner_is_unchanged():
    assert onsite.RULES == [] or all(isinstance(r[0], re.Pattern) for r in onsite.RULES)
    assert [s.action for s in offline.plan("给妈妈转200", date(2026, 11, 21)).steps] == ["transfer"]


def test_an_onsite_rule_is_read_before_the_general_rules(monkeypatch):
    monkeypatch.setattr(onsite, "RULES", [(re.compile("存款证明"), "balance", {})])
    # 证明 alone means nothing to the general rules; the on-site rule plans it
    assert [s.action for s in offline.plan("帮我开一张存款证明", date(2026, 11, 21)).steps] == ["balance"]
