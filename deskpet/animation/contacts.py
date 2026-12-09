"""Resolve contact targets in Qt's logical desktop coordinates."""
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPointF

from deskpet.animation.rig import CHEST, LEG


def world_anchor(pet, kind, side=0):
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
    """Aim one arm at a desktop point, then report its remaining error."""
    inverse, _ = pet.basis().inverted()
    pet.rig.aim_hand(side, inverse.map(target-pet.root), weight, redraw=redraw)
    return (world_anchor(pet, "hand", side)-target).manhattanLength()


@dataclass(frozen=True)
class Attachment:
    driver: Callable[[], QPointF]
    follower_anchor: Callable[[], QPointF]
    translate: Callable[[QPointF], None]

    def solve(self, weight=1.):
        delta = (self.driver()-self.follower_anchor())*weight
        self.translate(delta)
        return delta
