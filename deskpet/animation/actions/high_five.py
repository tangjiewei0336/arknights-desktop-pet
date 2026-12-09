"""Walk two pets together and bring their raised palms to the same point."""
from PySide6.QtCore import QPointF

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._pair import PairAction, step_grounded
from deskpet.animation.contacts import reach_hand, world_anchor
from deskpet.animation.roster import ROSTER


class HighFive(PairAction):
    """为两名角色安排相对站位，并将两只手掌伸向同一接触点。"""

    action = "high_five"
    windup_time = .42
    contact_start = .56
    contact_end = .73
    end_time = 1.12

    def __init__(self, actor, passenger):
        """根据屏幕空间和双方的手臂长度选定击掌位置与站位。"""
        super().__init__(actor, passenger)
        self.heights = tuple(pet.rig.standing_height for pet in self.pets)
        toward = self.toward
        self.directions = (toward, -toward)
        self.start = tuple(pet.root.x() for pet in self.pets)
        # Each pet faces inward once planted. Use its forward shoulder,
        # including characters which only expose one usable arm.
        self.hands = tuple(max(ROSTER[pet.rig.name].hand_sides,
                               key=lambda side: pet.rig.shoulder(side).x())
                           for pet in self.pets)
        front = sum(pet.rig.shoulder(side).x() for pet, side in zip(self.pets, self.hands))
        gap = max(.18*min(self.heights), front+.14*sum(self.heights))
        left, right = self.heights if toward > 0 else self.heights[::-1]
        lo = self.area.left()+.42*left+gap/2
        hi = self.area.right()-.42*right-gap/2
        self.can_start = lo <= hi
        speeds = tuple(max(1., pet.rig.walk_speed) for pet in self.pets)
        distance = self.start[1]-self.start[0]-toward*gap
        center = self.start[0]+toward*gap/2+distance*speeds[0]/sum(speeds)
        center = max(lo, min(hi, center))
        self.stage = (center-toward*gap/2, center+toward*gap/2)
        travel_times = (abs(end-start)/speed for start, end, speed in zip(self.start, self.stage, speeds))
        self.approach_time = max(.27, *travel_times)
        self.elapsed = 0.

    def approach(self, dt):
        """让两名角色朝共同的击掌站位靠近，抵达后开始手势。"""
        progress = ease(self.elapsed/self.approach_time)
        for pet, start, end, direction in zip(self.pets, self.start, self.stage, self.directions):
            x = start+(end-start)*progress
            moving = abs(end-start) > 1.
            pet.facing = (1 if end > start else -1) if moving else direction
            pet.angle = 0.
            step_grounded(pet, x, dt, moving, self.floor, redraw=False)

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

    def advance(self, dt):
        """推进同步击掌的靠近与接触阶段，完成后释放参与者。"""
        self.elapsed += dt
        elapsed = self.elapsed-self.approach_time
        if elapsed < 0.:
            self.approach(dt)
        else:
            self.gesture(min(dt, elapsed), elapsed)
        for pet in self.pets:
            pet.rig.draw()
            pet.redraw()
        return elapsed < self.end_time
