"""Importing this package registers every action in app.agent.core.REGISTRY."""

from app.agent.actions import (  # noqa: F401
    analysis,
    budget,
    cards,
    control,
    funds,
    gold,
    knowledge,
    limits,
    payments,
    places,
    queries,
    recommend,
    savings,
    security,
    stocks,
    subscriptions,
    wealth,
)
from app.agent.core import REGISTRY

__all__ = ["REGISTRY"]
