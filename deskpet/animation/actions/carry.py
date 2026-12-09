"""Carry a partner on the actor's shoulder and lower them to the floor."""
import math

from PySide6.QtCore import QPointF
from PySide6.QtGui import QTransform

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._pair import TransportAction
from deskpet.animation.contacts import Attachment, reach_hand, world_anchor
from deskpet.animation.rig import CHEST


class Carry(TransportAction):
    action = "carry"
    passenger_tilt = 1.33
    release_spacing = .55

    def __init__(self, actor, passenger):
        super().__init__(actor, passenger)
        self.overlay = None
        self.support_constraint = Attachment(self.shoulder_driver, self.passenger_anchor, self.translate_passenger)

    def passenger_anchor(self):
        return world_anchor(self.passenger, "hip")

    def shoulder_driver(self):
        return world_anchor(self.actor, "shoulder", self.hand) + QPointF(self.toward*3., -5.)

    def translate_passenger(self, offset):
        self.passenger.root += offset

    def clear_floor_about_grip(self, driver, local_grip, weight):
        """Adjust the follower's lean while its grasp stays at the same point."""
        blend = ease((weight-.72)/.28)
        if blend <= 0.:
            return
        pet = self.passenger
        region = pet.silhouette()

        def gap(angle):
            transform = QTransform().rotateRadians(angle).scale(pet.facing, 1.)
            sole = transform.map(region).boundingRect().bottom()
            return self.floor-driver.y()-sole+transform.map(local_grip).y()

        # Tilting about the shoulder rest clears the floor without shifting the load.
        start = pet.angle
        error = gap(start)
        if error >= -.8:
            return
        nearest = start
        nearest_error = abs(error)
        for direction in (-1., 1.):
            lo, hi = start, start+direction*.55
            end_error = gap(hi)
            if error * end_error < 0.:
                for _ in range(7):
                    mid = (lo+hi)*.5
                    if error*gap(mid) > 0.:
                        lo = mid
                    else:
                        hi = mid
                if nearest_error > .8 or abs(hi-start) < abs(nearest-start):
                    nearest, nearest_error = hi, 0.
            elif abs(end_error) < nearest_error:
                nearest, nearest_error = hi, abs(end_error)
        pet.angle += (nearest-start)*blend

    def pose_passenger(self, dt, weight):
        passenger = self.passenger
        lag = .10*math.sin(11.*self.elapsed)*weight
        passenger.rig.step(dt, 0, 0., passenger.angle*passenger.facing,
                           air=.23*weight, lag=lag, face=passenger.face_override or 0, grip=CHEST)

    def apply_contact(self, dt, weight, base):
        actor, passenger = self.actor, self.passenger
        actor.rig.crouch(.12*self.height*4.*weight*(1.-weight), redraw=False)
        actor.root.setY(self.floor+actor.rig.support()[2])
        self.clear_floor_about_grip(self.shoulder_driver(), passenger.rig.hip(), weight)
        passenger.root = QPointF(base.x(), min(base.y(), self.ground_passenger(passenger.angle)))
        self.support_constraint.solve(weight)
        if weight <= 0.:
            return
        support = self.passenger_anchor()+QPointF(-self.toward*.09*passenger.rig.standing_height,
                                                  .07*passenger.rig.standing_height)
        reach_hand(actor, self.hand, support, weight, redraw=False)

    def after_draw(self, weight):
        if weight > .60:
            if self.overlay is None:
                from deskpet.desktop.contact_overlay import ContactOverlay
                self.passenger.raise_()
                self.overlay = ContactOverlay()
            self.overlay.refresh(self.actor, self.passenger, self.hand)
        elif self.overlay is not None:
            self.overlay.hide()

    def release(self, interruptor=None, *, interrupted=False):
        if self.overlay is not None:
            self.overlay.close()
            self.overlay.deleteLater()
        super().release(interruptor, interrupted=interrupted)
