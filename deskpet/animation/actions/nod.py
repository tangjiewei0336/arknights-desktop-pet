"""Nod without taking over the actor's arms or legs."""
from deskpet.animation.actions._base import ease
from deskpet.animation.actions._gesture import GestureAction


class Nod(GestureAction):
    action = "nod"

    def pose(self):
        phase = self.elapsed/self.duration
        bow = 17.*ease(phase/.38)*ease((1.-phase)/.62)
        self.rig.rotate_joint("head", bow, self.intensity, redraw=False)
