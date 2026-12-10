"""Maintain a grabbed contact and point a free hand towards the cursor."""
import math

from PySide6.QtCore import QPointF

from deskpet.animation.contacts import reach_hand, world_anchor
from deskpet.animation.rig import HAND
from deskpet.animation.roster import ROSTER


class PinnedPose:
    def __init__(self, anchor):
        self.anchor = QPointF(anchor)
        self.side = None
        self.weight = 0.
        self.target = QPointF()

    def align(self, pet):
        pet.root = self.anchor-pet.held_offset()

    def advance(self, pet, cursor, dt, now):
        """Re-sample the hold, then layer an upper-body reaction and a free-hand IK target."""
        rig = pet.rig
        rig.step(dt, pet.side, 1., pet.angle*pet.facing, air=pet.air,
                 face=pet.face_override or 0, grip=pet.grip, redraw=False)
        pet.apply_tickle(now)
        self.align(pet)

        free = [side for side in ROSTER[rig.name].hand_sides
                if not (pet.grip == HAND and side == pet.side or rig.carrying and side == rig.carry_side)]
        offset = cursor-world_anchor(pet, "chest")
        distance = math.hypot(offset.x(), offset.y())
        radius = max(72., .85*rig.standing_height)
        near = bool(free) and distance < radius and not pet.mouse_passthrough and not pet.menu_open
        blend = 1.-math.exp(-14.*dt)
        if self.side not in free:
            self.side = None
            self.weight = 0.
        if near:
            if self.side is None:
                self.side = min(free, key=lambda side: (world_anchor(pet, "shoulder", side)-cursor).manhattanLength())
                self.target = QPointF(cursor)
            self.target += (cursor-self.target)*blend
        desired = min(1., 3.*(1.-distance/radius)) if near else 0.
        self.weight += (desired-self.weight)*blend
        if self.side is not None and self.weight > .01:
            shoulder = world_anchor(pet, "shoulder", self.side)
            ray = self.target-shoulder
            length = math.hypot(ray.x(), ray.y())
            if length >= 2.:
                goal = shoulder+ray*(.90*rig.arm_span(self.side)/length)
                reach_hand(pet, self.side, goal, self.weight, redraw=False)
        else:
            self.side = None
        self.align(pet)
        rig.draw()
