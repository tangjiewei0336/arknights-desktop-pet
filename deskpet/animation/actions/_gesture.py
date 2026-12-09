"""Frame and interruption handling shared by standing gestures."""
from abc import abstractmethod
from functools import partial

from deskpet.animation.actions._base import PolicyAction


def _can_animate(pet):
    return (pet.isVisible() and pet.portal is None and pet.descent is None and pet.window_seat is None
            and not (pet.menu_open or pet.file_drag_over or pet.file_press is not None))


def _target_available(actor, target):
    return target is None or (target is not actor and target.display == actor.display and target.isVisible())


class GestureAction(PolicyAction):
    @classmethod
    def prepare(cls, desktop, node, actor, target):
        if not desktop.gesture_available(actor, cls.action, target):
            return None
        return partial(desktop._begin_gesture, cls, actor, node["duration_s"], node["intensity"], target)

    @classmethod
    def can_start(cls, actor, target=None) -> bool:
        return actor.mode in ("walk", "hover") and _can_animate(actor) and _target_available(actor, target)

    def __init__(self, actor, *, duration: float, intensity: float, target=None):
        self.actor, self.target = actor, target
        self.duration, self.intensity = duration, intensity
        self.rig = actor.rig
        self.screen = actor.display
        self.area = self.screen.availableGeometry()
        self.size = actor.size_percent
        self.mode, self.facing = actor.mode, actor.facing
        self.walk_phase = self.rig.walk_phase()
        self.carrying = self.rig.carrying
        self.carry_side = self.rig.carry_side
        self.clipboard_dropped = self.rig.clipboard_dropped
        self.elapsed = 0.
        if target is not None:
            dx = target.root.x()-actor.root.x()
            if abs(dx) > 1.:
                actor.facing = 1 if dx > 0 else -1
        self.rig.walk(False)

    def still_available(self) -> bool:
        pet = self.actor
        return (pet.mode == "gesture" and _can_animate(pet) and pet.display == self.screen
                and pet.rig is self.rig and pet.size_percent == self.size
                and self.screen.availableGeometry() == self.area
                and self.rig.carrying == self.carrying
                and (not self.carrying or self.rig.carry_side == self.carry_side)
                and self.rig.clipboard_dropped == self.clipboard_dropped
                and _target_available(pet, self.target))

    def _step_base(self, dt):
        pet = self.actor
        impact, face = pet.reaction(dt)
        self.rig.step(dt, pet.side, 0., pet.angle*pet.facing, impact=impact, face=face, redraw=False)
        pet.root.setY(self.screen.availableGeometry().bottom()-6+pet.ground_offset())

    @abstractmethod
    def pose(self):
        """Apply the gesture to the current base pose before drawing."""

    def advance(self, dt: float) -> bool:
        self.elapsed = min(self.duration, self.elapsed+dt)
        self._step_base(dt)
        if self.elapsed < self.duration:
            self.pose()
        self.rig.draw()
        self.actor.redraw()
        return self.elapsed < self.duration

    def release(self, *, interrupted=False, preserve_pose=False):
        pet = self.actor
        if pet.mode != "gesture":
            return
        if not preserve_pose:
            pet.facing = self.facing
            if interrupted and pet.rig is self.rig and pet.display == self.screen and pet.isVisible():
                self._step_base(0.)
                self.rig.draw()
        pet.mode = self.mode
        walking = self.mode == "walk" and not (pet.local_guest and pet.rig.carrying)
        pet.rig.walk(walking)
        if walking and pet.rig is self.rig:
            pet.rig.set_walk_phase(self.walk_phase)
        if not preserve_pose and pet.isVisible():
            pet.redraw()
