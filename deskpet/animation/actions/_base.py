"""Shared preparation contract and timing for strategy actions."""
from abc import ABC, abstractmethod
from collections.abc import Callable

from deskpet.animation.policy import ActionReceipt


class PolicyAction(ABC):
    @classmethod
    @abstractmethod
    def prepare(cls, desktop, node, actor, target) -> Callable[[], ActionReceipt] | None:
        """准备可立即启动的动作，当前条件不满足时返回 None。"""


def ease(value):
    """将归一化进度限制在零到一，并用平滑曲线缓和动作的起止。"""
    t = max(0., min(value, 1.))
    return t*t*(3.-2.*t)
