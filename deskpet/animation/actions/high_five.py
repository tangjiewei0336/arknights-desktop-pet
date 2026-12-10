"""Walk two pets together and bring their raised palms to the same point."""
from PySide6.QtCore import QPointF

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._pair import FaceToFaceAction, step_grounded
from deskpet.animation.contacts import reach_hand, world_anchor
from deskpet.animation.roster import ROSTER


class HighFive(FaceToFaceAction):
    """为两名角色安排相对站位，并将两只手掌伸向同一接触点。"""

    action = "high_five"
    windup_time = .42
    contact_start = .56
    contact_end = .73
    end_time = 1.12

    def __init__(self, actor, passenger):
        """根据屏幕空间和双方的手臂长度选定击掌位置与站位。"""
        super().__init__(actor, passenger)
        # Each pet faces inward once planted. Use its forward shoulder,
        # including characters which only expose one usable arm.
        self.hands = tuple(max(ROSTER[pet.rig.name].hand_sides,
                               key=lambda side: pet.rig.shoulder(side).x())
                           for pet in self.pets)
        front = sum(pet.rig.shoulder(side).x() for pet, side in zip(self.pets, self.hands))
        gap = max(.18*min(self.heights), front+.14*sum(self.heights))
        self.plan_meeting(gap)

    def gesture(self, dt, elapsed):
        """为双方采样伸手、碰掌和收手的进度，并求解掌心位置。"""
        lift = ease(elapsed/self.windup_time)
        release = ease((elapsed-self.contact_end)/(self.end_time-self.contact_end))
        weight = lift*(1.-release)
        strike = ease((elapsed-self.windup_time)/(self.contact_start-self.windup_time))
        strike *= 1.-ease((elapsed-self.contact_end)/.19)
        for pet, direction, x in zip(self.pets, self.directions, self.stage):
            pet.facing = direction
            pet.angle = 0.
            step_grounded(pet, x, dt, False, self.floor, redraw=False)

        shoulder_y = tuple(world_anchor(pet, "shoulder", hand).y() for pet, hand in zip(self.pets, self.hands))
        for pet, y, height in zip(self.pets, shoulder_y, self.heights):
            # A taller pet bends its knees before reaching down to the shorter one.
            dip = min(.24*height, .8*(max(shoulder_y)-y))
            pet.rig.crouch(dip*weight, redraw=False)
            pet.root.setY(self.floor+pet.rig.support()[2])

        shoulders = tuple(world_anchor(pet, "shoulder", hand) for pet, hand in zip(self.pets, self.hands))
        fraction = self.heights[0]/sum(self.heights)
        meeting = shoulders[0]*(1.-fraction)+shoulders[1]*fraction
        rise = .09*min(self.heights)-.05*abs(self.heights[0]-self.heights[1])
        meeting -= QPointF(0., max(0., rise))
        for pet, hand, shoulder, direction, height in zip(
                self.pets, self.hands, shoulders, self.directions, self.heights):
            ready = shoulder+QPointF(-direction*.025*height, -.14*height)
            reach_hand(pet, hand, ready*(1.-strike)+meeting*strike, weight, redraw=False)
