"""A short upper-body flinch and laugh on top of the current pose."""
import math

from deskpet.animation.actions._base import ease
from deskpet.animation.actions._gesture import GestureAction


def tickle_pose(rig, phase, intensity, *, smile=True):
    """Add a damped chest and head wiggle. The caller owns position and contacts."""
    weight = intensity*ease(phase/.12)*ease((1.-phase)/.48)
    if weight <= 0.:
        return
    sway = math.sin(math.tau*3.*phase)*weight
    rig.rotate_joint("chest", 4.*sway, redraw=False)
    rig.rotate_joint("head", -12.*sway, redraw=False)
    if smile and weight > .12:
        rig.set_action_face(1)


class Tickle(GestureAction):
    """Play a ticklish reaction while keeping the actor in place."""

    action = "tickle"

    def pose(self):
        tickle_pose(self.rig, self.elapsed/self.duration, self.intensity,
                    smile=self.actor.face_override is None)
