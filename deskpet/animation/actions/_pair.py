"""Shared actor preparation, standing poses and movement for pair actions."""
from abc import abstractmethod
from functools import partial
import math

from PySide6.QtCore import QPointF

from deskpet.animation.actions._base import PolicyAction, ease
from deskpet.animation.contacts import world_anchor
from deskpet.animation.roster import ROSTER


def step_grounded(pet, x, dt, moving, floor, *, redraw=True):
    """移动角色并采样步态，通过支撑脚位置让双脚保持在地面上。"""
    travel = abs(x-pet.root.x())
    pet.root.setX(x)
    pet.rig.walk(moving)
    pet.rig.step(travel/max(1., pet.rig.walk_speed) if moving else dt, 0, 0., 0.,
                 face=pet.face_override or 0, redraw=redraw)
    pet.root.setY(floor+pet.rig.support()[2])


class PairAction(PolicyAction):
    @classmethod
    def prepare(cls, desktop, node, actor, target):
        """准备双人接触动作并返回启动回调，无法编排时返回 None。"""
        pair = desktop._prepare_pair_contact(actor, cls.action, target)
        return partial(desktop._begin_pair_contact, pair) if pair is not None else None

    def __init__(self, actor, passenger):
        """记录两名参与者、初始朝向和所在屏幕的可用范围。"""
        self.actor, self.passenger = actor, passenger
        self.pets = (actor, passenger)
        self.screen = actor.display
        self.area = self.screen.availableGeometry()
        self.sizes = (actor.size_percent, passenger.size_percent)
        self.toward = 1 if passenger.root.x() >= actor.root.x() else -1
        self.floor = self.area.bottom()-6

    def still_available(self):
        """检查两名角色是否仍处于同屏、可见且可继续合作的状态。"""
        return (all(pet.mode == "pair" and pet.display == self.screen and pet.isVisible()
                    and not pet.rig.carrying and not pet.menu_open and not pet.file_drag_over
                    for pet in self.pets)
                and self.screen.availableGeometry() == self.area
                and tuple(pet.size_percent for pet in self.pets) == self.sizes)

    def _release_pet(self, pet, interruptor, interrupted):
        """让一名角色恢复走路，为触发中断的角色保留交互姿态。"""
        pet.mode = "walk"
        pet.rig.walk(True)
        if pet is not interruptor:
            pet.angle = 0.
            pet.skip_hover = True
            pet.redraw()

    def release(self, interruptor=None, *, interrupted=False):
        """释放双人动作仍控制的角色，将中断原因交给各角色处理。"""
        for pet in self.pets:
            if pet.mode == "pair":
                self._release_pet(pet, interruptor, interrupted)


class TransportAction(PairAction):
    lift_time = .68
    lower_time = .70

    def __init__(self, actor, passenger):
        """根据角色高度与屏幕边界计算搬运动作的起步点、行程和时长。"""
        super().__init__(actor, passenger)
        self.angle = self.toward*self.passenger_tilt
        self.height = actor.rig.standing_height
        self.staging_x = passenger.root.x()-self.toward*.32*self.height
        margin = .48*self.height
        passenger_room = max(margin, .36*self.height + .78*passenger.rig.standing_height)
        lo = self.area.left()+(margin if self.toward > 0 else passenger_room)
        hi = self.area.right()-(passenger_room if self.toward > 0 else margin)
        self.staging_x = max(lo, min(hi, self.staging_x))
        edge = lo if self.toward > 0 else hi
        self.distance = min(abs(edge-self.staging_x), .64*self.height) if hi > lo else 0.
        self.travel_time = max(.62, self.distance/max(1., actor.rig.walk_speed*.75))
        self.can_start = self.distance >= .20*self.height
        self.elapsed = None
        self.hand = 0
        self.passenger_start = QPointF(passenger.root)

    def ground_passenger(self, angle):
        """根据倾斜姿态的最低可见部位计算乘员贴地时的根节点高度。"""
        pet = self.passenger
        # The lowest part becomes hair, torso or a boot as the body tilts.
        sole = -pet.rig.support(angle*pet.facing)[2]
        lower = pet.basis().map(pet.silhouette()).boundingRect().bottom() if abs(angle) > .04 else sole
        return self.floor - max(sole, lower)

    def approach(self, dt):
        """让发起者走到预备站位，抵达后确定乘员的姿态和主力手。"""
        actor = self.actor
        dx = self.staging_x-actor.root.x()
        stride = actor.rig.walk_speed*dt
        if abs(dx) > .01:
            actor.facing = 1 if dx > 0 else -1
        step_grounded(actor, actor.root.x()+math.copysign(min(abs(dx), stride), dx), dt, abs(dx) > stride, self.floor)
        actor.redraw()
        passenger = self.passenger
        passenger.rig.step(dt, 0, 0., 0., face=passenger.face_override or 0)
        passenger.root.setY(self.floor+passenger.rig.support()[2])
        passenger.redraw()
        if abs(dx) <= stride:
            self.elapsed = 0.
            actor.facing = -self.toward
            self.prepare_passenger()
            self.hand = max(ROSTER[actor.rig.name].hand_sides,
                            key=lambda side: self.toward*world_anchor(actor, "hand", side).x())
            self.passenger_start = QPointF(passenger.root)
        return True

    def prepare_passenger(self):
        """在靠近结束时选择乘员的姿态和接触锚点。"""

    @abstractmethod
    def pose_passenger(self, dt, weight):
        """推进乘员的骨骼采样并应用接触求解前的姿态。"""

    @abstractmethod
    def apply_contact(self, dt, weight, base):
        """放置乘员并根据当前权重求解双方的接触姿态。"""

    def after_draw(self, weight):
        """在两名角色绘制完成后更新依赖最新姿态的覆盖层。"""

    def advance(self, dt):
        """从同一桌面帧推进靠近、搬运和放下，并同步更新两名角色。"""
        if self.elapsed is None:
            return self.approach(dt)
        self.elapsed += dt
        travel_end = self.lift_time+self.travel_time
        lift = ease(self.elapsed/self.lift_time)
        lower = ease((self.elapsed-travel_end)/self.lower_time)
        weight = lift*(1.-lower)
        travel = ease((self.elapsed-self.lift_time)/self.travel_time)
        actor, passenger = self.actor, self.passenger
        x = self.staging_x-self.toward*self.distance*travel
        step_grounded(actor, x, dt, 0. < travel < 1., self.floor, redraw=False)
        passenger.angle = self.angle*weight
        passenger.rig.walk(False)
        self.pose_passenger(dt, weight)
        end = QPointF(actor.root.x()+self.toward*self.release_spacing*self.height, self.floor)
        base = self.passenger_start*(1.-lower)+end*lower
        self.apply_contact(dt, weight, base)
        actor.rig.draw()
        actor.redraw()
        passenger.redraw()
        self.after_draw(weight)
        return self.elapsed < travel_end+self.lower_time

    def _release_pet(self, pet, interruptor, interrupted):
        """结束搬运对单名角色的控制，并按结束或中断的情况恢复其姿态。"""
        if interrupted and pet is self.passenger and pet is not interruptor and abs(pet.angle) > .04:
            pet.leave_window()
        else:
            super()._release_pet(pet, interruptor, interrupted)
