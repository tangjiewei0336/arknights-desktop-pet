"""Angelina's authored broom carries a seated partner for a short flight."""
import math

from PySide6.QtCore import QPointF

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._pair import PairAction, step_grounded


ANGELINA = "予愿安洁莉娜"


class BroomRide(PairAction):
    action = "broom_ride"

    def __init__(self, actor, passenger):
        super().__init__(actor, passenger)
        self.pilot, self.rider = (actor, passenger) if actor.rig.name == ANGELINA else (passenger, actor)
        height = self.pilot.rig.standing_height
        self.spacing = max(.42*height, .28*self.rider.rig.standing_height+.15*height)
        self.extension = max(0., 1.5*(self.spacing/height-.42))
        self.lift = min(.54*height, self.area.height()*.20)
        self.direction = 1 if self.rider.root.x() <= self.pilot.root.x() else -1
        margin = .72*max(height, self.rider.rig.standing_height)
        left = self.area.left()+margin+(self.spacing if self.direction > 0 else 0.)
        right = self.area.right()-margin-(self.spacing if self.direction < 0 else 0.)
        self.start = tuple(pet.root.x() for pet in (self.pilot, self.rider))
        self.stage = max(left, min(right, self.start[0]))
        self.distance = min(self.area.width()*.31, (right-self.stage) if self.direction > 0 else (self.stage-left))
        self.can_start = (self.pilot.rig.name == ANGELINA and self.distance >= .38*height
                          and self.area.height() >= 1.6*max(height, self.rider.rig.standing_height))
        self.approach_time = max(.48, abs(self.start[1]-(self.stage-self.direction*self.spacing))/95.)
        self.flight_time = max(2.2, self.distance/130.)
        self.elapsed = 0.

    def advance(self, dt):
        self.elapsed += dt
        time = self.elapsed-self.approach_time
        if time < 0.:
            phase = ease(self.elapsed/self.approach_time)
            for i, pet in enumerate((self.pilot, self.rider)):
                target = self.stage-self.direction*i*self.spacing
                x = self.start[i]+(target-self.start[i])*phase
                moving = abs(x-pet.root.x()) > .03
                pet.facing = (1 if x > pet.root.x() else -1) if moving else self.direction
                step_grounded(pet, x, dt, moving, self.floor)
                pet.redraw()
            return True

        takeoff, landing = .62, .72
        progress = ease((time-takeoff)/self.flight_time)
        weight = ease(time/takeoff)*(1.-ease((time-takeoff-self.flight_time)/landing))
        height = self.pilot.rig.standing_height
        x = self.stage+self.direction*self.distance*progress
        pilot, rider = self.pilot, self.rider
        for pet in (pilot, rider):
            pet.facing = self.direction
            pet.angle = .075*self.direction*math.sin(2.*math.pi*progress)*weight
        pilot.rig.set_broom(weight, self.extension*weight)
        pilot.rig.walk(weight > .02)
        pilot.rig.step(dt, 0, 0., 0., face=pilot.face_override if pilot.face_override is not None else 1,
                       redraw=False)
        grip = pilot.rig.broom_grip()
        shaft_rise = 0.
        if grip is not None:
            hand, point, shaft_rise = grip
            pilot.rig.aim_hand(hand, point, weight, redraw=False)
        pilot.rig.draw()
        bob = .036*height*math.sin(6.*time)
        pilot.root.setX(x)
        pilot.root.setY(self.floor+pilot.rig.support()[2]-(self.lift+bob)*weight)

        if weight > .05:
            rider.rig.sit()
        else:
            rider.rig.walk(False)
        rider.rig.step(dt, 0, 0., 0., face=rider.face_override if rider.face_override is not None else 1,
                       seat_swing=.22*weight*math.sin(7.*time))
        seat = pilot.root+pilot.basis().map(pilot.rig.hip()-QPointF(0., shaft_rise))
        seat += QPointF(-self.direction*self.spacing, .08*height)
        hips = seat-rider.basis().map(rider.rig.hip())
        standing_y = self.floor+rider.rig.support()[2]
        rider.root.setX(x-self.direction*self.spacing)
        rider.root.setY(standing_y+(hips.y()-standing_y)*weight)
        pilot.redraw()
        rider.redraw()
        return time < takeoff+self.flight_time+landing+.16

    def release(self, interruptor=None, *, interrupted=False):
        self.pilot.rig.set_broom(0.)
        self.pilot.rig.draw()
        for pet in self.pets:
            if pet is not interruptor and interrupted and pet.root.y() < self.floor-.15*pet.rig.standing_height:
                pet.leave_window()
        super().release(interruptor, interrupted=interrupted)
