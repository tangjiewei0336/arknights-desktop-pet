"""Resolve contact targets in Qt's logical desktop coordinates."""
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPointF

from deskpet.animation.rig import CHEST, LEG


def world_anchor(pet, kind, side=0):
    """将手、肩、髋、胸口或腿部锚点转换成桌面坐标。"""
    rig = pet.rig
    if kind == "hand":
        local = rig.palm(side)
    elif kind == "shoulder":
        local = rig.shoulder(side)
    elif kind == "hip":
        local = rig.hip()
    elif kind in ("chest", "leg"):
        local = rig.grip_point(CHEST if kind == "chest" else LEG, side)
    else:
        raise ValueError(f"Unknown contact anchor: {kind}")
    return pet.root + pet.basis().map(local)


def reach_hand(pet, side, target, weight=1., *, redraw=True):
    """将指定手臂伸向桌面上的目标，返回掌心剩余误差的曼哈顿距离。"""
    inverse, _ = pet.basis().inverted()
    pet.rig.aim_hand(side, inverse.map(target-pet.root), weight, redraw=redraw)
    return (world_anchor(pet, "hand", side)-target).manhattanLength()


@dataclass(frozen=True)
class Attachment:
    driver: Callable[[], QPointF]
    follower_anchor: Callable[[], QPointF]
    translate: Callable[[QPointF], None]

    def solve(self, weight=1.):
        """按权重将跟随者平移到驱动锚点，并返回所用的位移。"""
        delta = (self.driver()-self.follower_anchor())*weight
        self.translate(delta)
        return delta
