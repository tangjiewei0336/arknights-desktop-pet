"""Wave with a spare arm, leaving any held prop in place."""
import math

from PySide6.QtCore import QPointF

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._gesture import GestureAction
from deskpet.animation.contacts import reach_hand
from deskpet.animation.roster import ROSTER


def _free_hands(rig):
    """找出当前可用于挥手的手，排除不存在或正在占用的手。"""
    sides = ROSTER[rig.name].hand_sides
    if rig.carrying:
        occupied = rig.carry_side
    elif not rig.clipboard_dropped and not rig.clipboard_image.isNull():
        # The authored clipboard is attached to the forward arm.
        occupied = max(sides, key=lambda side: rig.shoulder(side).x())
    else:
        return sides
    return tuple(side for side in sides if side != occupied)


class Wave(GestureAction):
    """沿用单人手势时间轴，只控制一侧可用手臂。"""

    action = "wave"

    @classmethod
    def can_start(cls, actor, target=None) -> bool:
        """检查角色能否发起手势，且至少有一只可用于挥手的手。"""
        return super().can_start(actor, target) and bool(_free_hands(actor.rig))

    def __init__(self, actor, *, duration: float, intensity: float, target=None):
        """初始化挥手手势，并选定参与动作的一侧手臂。"""
        super().__init__(actor, duration=duration, intensity=intensity, target=target)
        self.hand = max(_free_hands(self.rig), key=lambda side: self.rig.shoulder(side).x())
        sides = ROSTER[self.rig.name].hand_sides
        center = self.rig.shoulder(1-self.hand) if len(sides) == 2 else self.rig.hip()
        self.outward = 1. if self.rig.shoulder(self.hand).x() >= center.x() else -1.

    def pose(self):
        """逐帧调整选中手臂的朝向和摆动幅度，生成挥手姿势。"""
        ramp_time = min(.23, .25*self.duration)
        hold_time = self.duration-2.*ramp_time
        hold = max(0., min(1., (self.elapsed-ramp_time)/hold_time))
        sweep = math.sin(2.*math.tau*hold)
        angle = .52+.25*sweep
        radius = .21*self.rig.standing_height
        offset = QPointF(self.outward*radius*math.cos(angle), -radius*math.sin(angle))
        pet = self.actor
        goal = pet.root+pet.basis().map(self.rig.shoulder(self.hand)+offset)
        weight = self.intensity*ease(self.elapsed/ramp_time)*ease((self.duration-self.elapsed)/ramp_time)
        reach_hand(pet, self.hand, goal, weight, redraw=False)
