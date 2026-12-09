"""Shared preparation contract and timing for strategy actions."""
from abc import ABC, abstractmethod
from collections.abc import Callable

from deskpet.animation.policy import ActionReceipt


class PolicyAction(ABC):
    @classmethod
    @abstractmethod
    def prepare(cls, desktop, node, actor, target) -> Callable[[], ActionReceipt] | None:
        """Return a ready-to-start operation, or None if the action is unavailable."""


def ease(value):
    t = max(0., min(value, 1.))
    return t*t*(3.-2.*t)
