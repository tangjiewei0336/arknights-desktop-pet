"""Nod without taking over the actor's arms or legs."""
from deskpet.animation.actions._base import ease
from deskpet.animation.actions._gesture import GestureAction


class Nod(GestureAction):
    """沿用单人手势时间轴，通过旋转头部实现点头。"""

    action = "nod"

    def pose(self):
        """按手势进度和强度屈伸头部关节来表现点头。"""
        phase = self.elapsed/self.duration
        bow = 17.*ease(phase/.38)*ease((1.-phase)/.62)
        self.rig.rotate_joint("head", bow, self.intensity, redraw=False)
