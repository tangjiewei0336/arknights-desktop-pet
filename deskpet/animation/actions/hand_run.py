"""Two standing operators meet palms, then run in the same direction."""
import math

from PySide6.QtCore import QPointF

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._pair import PairAction, step_grounded
from deskpet.animation.actions._running import pose_running
from deskpet.animation.contacts import reach_hand, world_anchor
from deskpet.animation.roster import ROSTER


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
        self.approach_time = max(.45, max(abs(x-(self.stage-self.direction*self.gap*i))
                                        for i, x in enumerate(self.start))/max(55., speed))
        self.hands = tuple((min if i == 0 else max)(ROSTER[pet.rig.name].hand_sides,
                           key=lambda side: pet.rig.shoulder(side).x()) for i, pet in enumerate(self.pets))
        self.stride = .59*min(pet.rig.standing_height for pet in self.pets)
        self.sole_centers = None
        self.elapsed = 0.

    def advance(self, dt):
        self.elapsed += dt
        run_at = self.elapsed-self.approach_time-.27
        progress = ease(run_at/self.duration)
        meet = ease(self.elapsed/self.approach_time)
        grasp = ease((run_at+.27)/.27)*(1.-ease((run_at-self.duration)/.30))
        transition = min(.29, .24*self.duration)
        run_weight = ease(min(run_at, self.duration-run_at)/transition)
        phase = self.distance*progress/self.stride
        for i, pet in enumerate(self.pets):
            target = self.stage+self.direction*(self.distance*progress-self.gap*i)
            x = self.start[i]+(target-self.start[i])*meet
            moving = abs(x-pet.root.x()) > .05
            pet.facing = (1 if x > pet.root.x() else -1) if meet < 1. and moving else self.direction
            step_grounded(pet, x, dt, moving and run_weight < .8, self.floor, redraw=False)
            pet.angle = 0.
            if run_weight > 0.:
                if self.sole_centers is None:
                    self.sole_centers = [sum(p.rig.sole_point(side).x() for side in (0, 1))*.5 for p in self.pets]
                local_phase = phase+.11*i
                pose_running(pet, local_phase, self.stride, self.sole_centers[i], self.floor, run_weight)
                hand = 1-self.hands[i]
                if hand in ROSTER[pet.rig.name].hand_sides:
                    shoulder = pet.rig.shoulder(hand)
                    span = pet.rig.arm_span(hand)
                    swing = math.cos(math.tau*(local_phase+.5*hand))
                    pet.rig.aim_hand(hand, shoulder+QPointF(.45*swing*span, (.69-.12*swing)*span),
                                     run_weight, redraw=False)
            if pet.face_override is None and grasp > .6:
                pet.rig.set_action_face(1)
        a, b = (world_anchor(pet, "shoulder", hand) for pet, hand in zip(self.pets, self.hands))
        reach_a, reach_b = (pet.rig.arm_span(hand) for pet, hand in zip(self.pets, self.hands))
        goal = a+(b-a)*(reach_a/max(1., reach_a+reach_b))+QPointF(0., .12*min(reach_a, reach_b))
        for pet, hand in zip(self.pets, self.hands):
            reach_hand(pet, hand, goal, grasp, redraw=False)
            pet.rig.draw()
            pet.redraw()
        return run_at < self.duration+.31
