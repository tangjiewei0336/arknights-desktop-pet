"""Drag a partner along the floor by one ankle."""
import math

from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QTransform

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._pair import TransportAction
from deskpet.animation.contacts import reach_hand, world_anchor
from deskpet.animation.rig import CHEST, LEG
from deskpet.animation.roster import ROSTER


class Drag(TransportAction):
    action = "drag"
    passenger_tilt = math.radians(88.)
    release_spacing = .28
    drag_crouch_limit = .09
    drag_floor_give = .12

    def __init__(self, actor, passenger):
        super().__init__(actor, passenger)
        self.leg = 0
        self.drag_lean = abs(self.angle)

    def prepare_passenger(self):
        passenger = self.passenger
        passenger.facing = -self.toward
        # With the face up, the rear leg starts closer to the floor.
        self.leg = min((0, 1), key=lambda side: passenger.rig.grip_point(LEG, side).x())

    def passenger_anchor(self):
        return world_anchor(self.passenger, "leg", self.leg)

    def hand_driver(self):
        return world_anchor(self.actor, "hand", self.hand)

    def pose_passenger(self, dt, weight):
        passenger = self.passenger
        passenger.rig.step(dt, self.leg, 0., passenger.angle*passenger.facing,
                           face=passenger.face_override or 2, grip=LEG, redraw=False)
        # Keep the held leg extended and lift just that ankle. The free
        # knee folds toward the chest with a little slack in the boot.
        sway = 4.*math.sin(8.*self.elapsed)
        passenger.rig.rotate_leg(self.leg, -22., -29., -10., weight, redraw=False)
        passenger.rig.rotate_leg(1-self.leg, -60.+sway, 33.+sway, 13., weight, redraw=False)
        passenger.rig.rotate_joint("head", 5.+2.*math.sin(5.*self.elapsed), weight, redraw=False)
        passenger.rig.rotate_joint("tail", ROSTER[passenger.rig.name].drag_tail_turn, weight, redraw=False)
        passenger.rig.draw()

    def drag_trunk(self, region):
        passenger = self.passenger
        collar, hip = passenger.rig.grip_point(CHEST, 0), passenger.rig.hip()
        half_width = .14*passenger.rig.standing_height
        left = math.floor(min(collar.x(), hip.x())-half_width)
        right = math.ceil(max(collar.x(), hip.x())+half_width)
        top = math.floor(collar.y())
        return region.intersected(QRect(left, top, right-left, math.ceil(hip.y())-top+1))

    def drag_support(self, basis, region, trunk, give):
        silhouette = basis.map(region).boundingRect().bottom()
        if trunk.isEmpty():
            return silhouette
        # Cloth and loose limbs may dip, but never lower the torso through the floor.
        torso = basis.map(trunk).boundingRect().bottom()
        return max(torso, silhouette-give)

    def settle_drag_body(self, dt, weight, region, trunk, give):
        """Seek support under the trunk while keeping the face up."""
        passenger = self.passenger
        blend = ease((weight-.63)/.37)
        if blend <= 0. or trunk.isEmpty():
            return

        def torso_clearance(angle):
            basis = QTransform().rotateRadians(self.toward*angle).scale(passenger.facing, 1.)
            silhouette = basis.map(region).boundingRect().bottom()
            trunk_bottom = basis.map(trunk).boundingRect().bottom()
            return max(0., silhouette-trunk_bottom-give)+.14*abs(math.degrees(angle)-88.)

        preferred = min(map(math.radians, (78., 83., 88., 93., 98.)), key=torso_clearance)
        self.drag_lean += (preferred-self.drag_lean)*(1.-math.exp(-9.*dt))
        passenger.angle += (self.toward*self.drag_lean-passenger.angle)*blend

    def adjust_drag_ankle(self, basis, offset, raise_by, weight):
        """Let the held leg give at the hip before bending the carrier's knees."""
        if abs(raise_by) <= .5 or weight <= .35:
            return False
        passenger = self.passenger
        radial = offset-basis.map(passenger.rig.leg_pivot(self.leg))
        along = -self.toward*radial.x()
        length = math.hypot(along, radial.y())
        if along <= .25*length:
            return False
        old_angle = math.atan2(radial.y(), along)
        desired = math.asin(max(-1., min(1., (radial.y()-raise_by)/length)))
        blend = ease((weight-.35)/.65)
        turn = max(-46.*blend, min(25.*blend, math.degrees(desired-old_angle)))
        if abs(turn) < .35:
            return False
        passenger.rig.rotate_leg(self.leg, turn, turn, turn, redraw=False)
        passenger.rig.draw()
        return True

    def apply_contact(self, dt, weight, base):
        actor, passenger = self.actor, self.passenger
        region = passenger.silhouette()
        trunk = self.drag_trunk(region)
        give = self.drag_floor_give*passenger.rig.standing_height*ease((weight-.36)/.64)
        self.settle_drag_body(dt, weight, region, trunk, give)
        basis = passenger.basis()
        ground_y = self.floor-self.drag_support(basis, region, trunk, give)
        grip_offset = basis.map(passenger.rig.grip_point(LEG, self.leg))
        shoulder = world_anchor(actor, "shoulder", self.hand)
        span = .97*actor.rig.arm_span(self.hand)
        reach_x = min(.22*self.height, .43*span)
        # Leave a slight bend in the elbow instead of spending its whole reach.
        reach_y = math.sqrt(max(0., span**2-reach_x**2))
        ankle_y = ground_y+grip_offset.y()
        shoulder_drop = ankle_y-shoulder.y()
        raise_by = shoulder_drop-max(-reach_y, min(reach_y, shoulder_drop))
        if self.adjust_drag_ankle(basis, grip_offset, raise_by, weight):
            region = passenger.silhouette()
            ground_y = self.floor-self.drag_support(basis, region, self.drag_trunk(region), give)
            grip_offset = basis.map(passenger.rig.grip_point(LEG, self.leg))
        reach = ease(weight/.65)
        ankle_y = ground_y+grip_offset.y()
        bend = min(self.drag_crouch_limit*self.height, max(0., ankle_y-shoulder.y()-reach_y))
        actor.rig.crouch(bend*reach, redraw=False)
        actor.root.setY(self.floor+actor.rig.support()[2])
        shoulder = world_anchor(actor, "shoulder", self.hand)
        elbow_room = math.sqrt(max(0., span**2-(ankle_y-shoulder.y())**2))
        goal = QPointF(shoulder.x()+self.toward*min(reach_x, max(.20*reach_x, elbow_room)), ankle_y)
        reach_hand(actor, self.hand, goal, reach, redraw=False)
        coupled_x = self.hand_driver().x()-grip_offset.x()
        passenger.root = QPointF(base.x()+(coupled_x-base.x())*weight, ground_y)
