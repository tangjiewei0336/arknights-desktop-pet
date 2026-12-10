"""Two standing operators meet palms, then run in the same direction."""
import math

from PySide6.QtCore import QPointF

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._pair import PairAction, step_grounded
from deskpet.animation.actions._running import pose_running
from deskpet.animation.contacts import reach_hand, world_anchor
from deskpet.animation.roster import ROSTER


def run_progress(time, duration, ramp):
    """Integrate a smooth acceleration ramp, steady speed and a mirrored stop."""
    if time <= 0.:
        return 0.
    if time >= duration:
        return 1.
    if time > duration-ramp:
        return 1.-run_progress(duration-time, duration, ramp)
    if time < ramp:
        phase = time/ramp
        return ramp*phase**3*(1.-.5*phase)/(duration-ramp)
    return (time-.5*ramp)/(duration-ramp)


class HandRun(PairAction):
    action = "hand_run"

    def __init__(self, actor, passenger):
        super().__init__(actor, passenger)
        self.direction = -self.toward
        height = max(pet.rig.standing_height for pet in self.pets)
        self.gap = .36*min(pet.rig.standing_height for pet in self.pets)
        self.start = tuple(pet.root.x() for pet in self.pets)
        left = self.area.left()+.37*height+(self.gap if self.direction < 0 else 0.)
        right = self.area.right()-.37*height-(self.gap if self.direction > 0 else 0.)
        self.stage = min(right, max(left, (self.start[0]+self.start[1]+self.direction*self.gap)*.5))
        self.distance = min(self.area.width()*.30, (self.stage-left) if self.direction < 0 else (right-self.stage))
        self.can_start = self.distance >= .35*height
        speed = min(pet.rig.walk_speed for pet in self.pets)
        self.duration = max(1., self.distance/max(95., 2.15*speed))
        self.ramp = min(.29, .24*self.duration)
        self.approach_time = max(.45, max(abs(x-(self.stage-self.direction*self.gap*i))
                                        for i, x in enumerate(self.start))/max(55., speed))
        self.hands = tuple((min if i == 0 else max)(ROSTER[pet.rig.name].hand_sides,
                           key=lambda side: pet.rig.shoulder(side).x()) for i, pet in enumerate(self.pets))
        self.stride = .59*min(pet.rig.standing_height for pet in self.pets)
        self.run_bases = None
        self.wrist_offset = None
        self.elapsed = 0.

    def advance(self, dt):
        self.elapsed += dt
        run_at = self.elapsed-self.approach_time-.27
        meet = ease(self.elapsed/self.approach_time)
        grasp = ease((run_at+.27)/.27)*(1.-ease((run_at-self.duration)/.30))
        run_weight = ease(min(run_at, self.duration-run_at)/self.ramp)
        traveled = self.distance*run_progress(run_at, self.duration, self.ramp)
        phase = traveled/self.stride
        for i, (pet, start) in enumerate(zip(self.pets, self.start)):
            station = self.stage-self.direction*self.gap*i
            moving = meet < 1. and abs(station-start) > .5
            pet.facing = (1 if station > start else -1) if moving else self.direction
            pet.angle = 0.
            step_grounded(pet, start+(station-start)*meet+self.direction*traveled,
                          dt, moving, self.floor, redraw=False)
        if run_at >= 0. and self.run_bases is None:
            self.run_bases = tuple(((pet.rig.sole_point(0).x()+pet.rig.sole_point(1).x())*.5,
                                    pet.root.y()) for pet in self.pets)
        for i, pet in enumerate(self.pets):
            if run_weight > 0.:
                center, standing_y = self.run_bases[i]
                pet.root.setY(pet.root.y()+(standing_y-pet.root.y())*run_weight)
                local_phase = phase+.11*i
                pose_running(pet, local_phase, self.stride, center, self.floor, run_weight)
                hand = 1-self.hands[i]
                if hand in ROSTER[pet.rig.name].hand_sides:
                    shoulder = pet.rig.shoulder(hand)
                    span = pet.rig.arm_span(hand)
                    swing = math.cos(math.tau*(local_phase+.5*hand))
                    pet.rig.aim_hand(hand, shoulder+QPointF(.45*swing*span, (.69-.12*swing)*span),
                                     run_weight, redraw=False)
            if pet.face_override is None and grasp > .6:
                pet.rig.set_action_face(1)
        if grasp > 0.:
            a, b = (world_anchor(pet, "shoulder", hand) for pet, hand in zip(self.pets, self.hands))
            reach_a, reach_b = (pet.rig.arm_span(hand) for pet, hand in zip(self.pets, self.hands))
            goal = a+(b-a)*(reach_a/max(1., reach_a+reach_b))+QPointF(0., .12*min(reach_a, reach_b))
            # Smooth the joined hands in the moving pair's frame of reference.
            pivot = QPointF((self.actor.root.x()+self.passenger.root.x())*.5, self.floor)
            offset = goal-pivot
            if self.wrist_offset is None:
                self.wrist_offset = offset
            else:
                self.wrist_offset += (offset-self.wrist_offset)*-math.expm1(-28.*dt)
            for pet, hand in zip(self.pets, self.hands):
                reach_hand(pet, hand, pivot+self.wrist_offset, grasp, redraw=False)
        for pet in self.pets:
            pet.rig.draw()
            pet.redraw()
        return run_at < self.duration+.31
