"""Explicit practice access in the simulated bank. Never changes the assessed risk profile."""


def practice(user) -> bool:
    return bool(getattr(user, "practice_investing", False))
