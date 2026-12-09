"""Shared preparation contract and timing for strategy actions."""
from abc import ABC, abstractmethod
from collections.abc import Callable

from deskpet.animation.policy import ActionReceipt


class PolicyAction(ABC):
    """定义脚本动作的启动检查与执行入口，由具体动作子类提供准备方法。"""

    @classmethod
    @abstractmethod
    def prepare(cls, desktop, node, actor, target) -> Callable[[], ActionReceipt] | None:
        """校验当前状态，返回零参数启动函数或 None。

        desktop 提供桌面状态，node 是补齐参数的动作节点。
        actor 为执行角色，target 为已解析的目标角色或 None。
        启动函数在被调用时开始动作并返回 ActionReceipt。
        """


def ease(value):
    """将归一化进度限制在零到一，并用平滑曲线缓和动作的起止。"""
    t = max(0., min(value, 1.))
    return t*t*(3.-2.*t)
