"""Words for actions added on site (scripts/new_action.py appends here; docs/BUILD-ON-SITE.md).

The built-in planner reads these first, so a new action works without a model, in the tests and on the fast path's
fallback. With a model on, the model also sees the action, from its `help` in the registry. Each rule is a pattern, the
action it plans and that action's fixed arguments.
"""

import re

RULES: list[tuple[re.Pattern, str, dict]] = []


def match(text: str) -> tuple[str, dict] | None:
    for pattern, action, args in RULES:
        if pattern.search(text):
            return action, dict(args)
    return None
