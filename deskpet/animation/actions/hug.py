"""Two standing operators step in, embrace at torso height, then step apart."""
from PySide6.QtCore import QPointF

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._pair import FaceToFaceAction, step_grounded
from deskpet.animation.blink import blink_phase
from deskpet.animation.contacts import free_hands, reach_hand, world_anchor
from deskpet.animation.rig import CHEST
from deskpet.desktop.contact_overlay import ContactOverlay


class Hug(FaceToFaceAction):
    """双手分别落在对方的上身和腰侧；只有一只空手时改为单臂拥抱。"""

    action = "hug"
    contact_start = .52
    contact_end = 1.40
    end_time = 1.98

    def __init__(self, actor, passenger):
        super().__init__(actor, passenger)
        self.overlay = None
        self.front_index = 0 if self.heights[0] < self.heights[1] else 1
        self.hands = tuple(sorted(free_hands(p.rig), key=lambda s: p.rig.shoulder(s).x(),
                                  reverse=True) for p in self.pets)
        self.can_start = all(self.hands)
        if not self.can_start:
            return

        # Leave elbow room for the shorter-reaching lead arm at full contact.
        spans = []
        for pet, other, hands in zip(self.pets, reversed(self.pets), self.hands):
            side = hands[0]
            near_chest = other.rig.grip_point(CHEST, 0).x()+.025*other.rig.standing_height
            spans.append(pet.rig.shoulder(side).x()+.75*pet.rig.arm_span(side)+near_chest)
        gap = max(.13*min(self.heights), min(spans))
        self.step_in = .075*min(self.heights)
        self.plan_meeting(gap+2.*self.step_in)

    def gesture(self, dt, elapsed):
        close = ease(elapsed/self.contact_start)
        open_arms = ease((elapsed-self.contact_end)/(self.end_time-self.contact_end))
        weight = close*(1.-open_arms)
        for pet, direction, x in zip(self.pets, self.directions, self.stage):
            pet.facing = direction
            pet.angle = 0.
            x += direction*self.step_in*weight
            step_grounded(pet, x, dt, abs(x-pet.root.x()) > .02, self.floor, redraw=False)

        chests = tuple(world_anchor(pet, "chest").y() for pet in self.pets)
        for i, pet in enumerate(self.pets):
            # Bend the taller partner toward the shorter one's shoulder.
            dip = min(.22*self.heights[i], .86*(max(chests)-chests[i]))
            pet.rig.crouch(dip*weight, redraw=False)
            pet.rig.rotate_joint("chest", 8., weight, redraw=False)
            pet.rig.rotate_joint("head", -14. if i else -8., weight, redraw=False)
            pet.root.setY(self.floor+pet.rig.support()[2])
            # The initiator smiles first, the partner responds as the arms close.
            if pet.face_override is None and (.12 if i == 0 else .30) < elapsed < self.end_time-.16:
                pet.rig.set_action_face(1)
                phase = blink_phase(elapsed-self.contact_start-.06*i)
                if phase is not None:
                    pet.rig.set_blink(phase)

        for pet, other, hands in zip(self.pets, reversed(self.pets), self.hands):
            chest, hip = world_anchor(other, "chest"), world_anchor(other, "hip")
            for level, side in enumerate(hands):
                shoulder = world_anchor(pet, "shoulder", side)
                # Land on the near side of the partner's upper body. The
                # second arm wraps lower so the wrists never aim at one point.
                along = (.04 if pet is self.actor else .23) if level == 0 else .60
                target = chest+(hip-chest)*along
                target += QPointF(other.facing*(.025 if level == 0 else .10)*other.rig.standing_height, 0.)
                ready = shoulder+QPointF(-pet.facing*.16*pet.rig.arm_span(side), -.08*pet.rig.standing_height)
                wrap = ease((elapsed-.14)/(self.contact_start-.14))
                reach_hand(pet, side, ready*(1.-wrap)+target*wrap, weight, redraw=False)

    def advance(self, dt):
        running = super().advance(dt)
        elapsed = self.elapsed-self.approach_time
        # Keep the smaller face visible, even when that operator initiated
        # the hug. Only the other operator's wrapping arm comes forward.
        if .25 <= elapsed <= self.end_time-.18:
            front, back = self.pets[self.front_index], self.pets[1-self.front_index]
            if self.overlay is None:
                front.raise_()
                self.overlay = ContactOverlay()
            self.overlay.refresh(back, front, self.hands[1-self.front_index][0])
        elif self.overlay is not None:
            self.overlay.hide()
        return running

    def release(self, interruptor=None, *, interrupted=False):
        if self.overlay is not None:
            self.overlay.close()
            self.overlay.deleteLater()
            self.overlay = None
        if not interrupted:
            for pet in self.pets:
                pet.facing = -pet.facing
        super().release(interruptor, interrupted=interrupted)
