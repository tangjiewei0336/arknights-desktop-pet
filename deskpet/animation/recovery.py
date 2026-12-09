"""共用的落地缓冲与起身姿势采样。"""
from dataclasses import dataclass

from PySide6.QtCore import QPointF

from deskpet.animation.rig import CHEST


def _ease(value):
    """将阶段进度限制在零到一，并平滑阶段两端的速度。"""
    value = max(0., min(1., value))
    return value*value*(3.-2.*value)


def recovery_pose(keys, elapsed, contact):
    """按秒采样落地后的六项骨骼姿势，并从实际触地姿势开始。"""
    for (start, first), (end, second) in zip(keys, keys[1:]):
        if start == 0.:
            first = contact
        if elapsed < end:
            blend = _ease((elapsed-start)/(end-start))
            return tuple(a+(b-a)*blend for a, b in zip(first, second))
    return keys[-1][1]


# 每项依次为躯干、大腿、小腿、上臂、前臂的角度和手臂混合权重。
CHEST_RECOVERY = (
    (0.,  (0, 0, 0, 0, 0, 0.)),
    (.17, (35, 46, -36, 40, 64, .82)),
    (.45, (13, 18, -12, 27, 35, .52)),
    (.67, (0, 0, 0, 0, 0, 0.)),
)
LEG_RECOVERY = (
    (0.,  (0, 0, 0, 0, 0, 0.)),
    (.20, (52, 64, -43, 58, 72, .90)),
    (.50, (43, 71, -53, 29, 18, .97)),
    (.75, (24, 32, -27, 14, 24, .75)),
    (1.,  (0, 0, 0, 0, 0, 0.)),
)

# 双人搬运先把搭档放到地上，之后才让其撑地、收腿并站起。
# 两个动作使用同一个起身执行器，只更换阶段时长和关键姿势。
DRAG_RISE = (
    (0.,   (0, 0, 0, 0, 0, 0.)),
    (.18, (18, 28, -22, 42, 58, .72)),
    (.43, (49, 72, -53, 64, 78, .94)),
    (.68, (34, 48, -36, 26, 38, .74)),
    (1.05, (0, 0, 0, 0, 0, 0.)),
)
CARRY_RISE = (
    (0.,   (0, 0, 0, 0, 0, 0.)),
    (.16, (20, 30, -23, 34, 50, .72)),
    (.38, (43, 61, -44, 48, 68, .91)),
    (.61, (29, 40, -29, 22, 32, .66)),
    (.88, (0, 0, 0, 0, 0, 0.)),
)
RISE_ANGLE = (
    (0., (1.,)), (.22, (.91,)), (.51, (.47,)), (.78, (.12,)), (1., (0.,)),
)


def grounded_root_y(pet, floor):
    """按鞋底和当前轮廓的最低点，把倾斜角色放在地面上。"""
    sole_bottom = -pet.rig.support(pet.angle*pet.facing)[2]
    body_bottom = pet.basis().map(pet.silhouette()).boundingRect().bottom()
    # 站直时回到常规鞋底基线，避免离开起身器的下一帧突然下沉。
    extra = max(0., body_bottom-sole_bottom)
    return floor-sole_bottom-extra*_ease(abs(pet.angle)/.18)


@dataclass
class GroundRise:
    """从当前倾角开始，让被放下的角色撑地、屈膝并恢复站立。"""

    pet: object
    floor: float
    keys: tuple
    angle: float
    x: float
    elapsed: float = 0.

    @classmethod
    def from_pet(cls, pet, floor, keys):
        """记录角色的起始倾角与站位，供多个搬运动作复用。"""
        return cls(pet, floor, keys, pet.angle, pet.root.x())

    def advance(self, dt):
        """推进一次起身，更新骨骼和贴地位置，返回是否仍在起身。"""
        self.elapsed = min(self.keys[-1][0], self.elapsed+max(0., dt))
        duration = self.keys[-1][0]
        fraction = self.elapsed/duration
        # 先撑起上身，再把重心移到膝脚，最后完全站直。
        angle_fraction = recovery_pose(RISE_ANGLE, fraction, RISE_ANGLE[0][1])[0]
        pet = self.pet
        pet.angle = self.angle*angle_fraction
        pose = recovery_pose(self.keys, self.elapsed, self.keys[0][1])
        pet.rig.walk(False)
        pet.rig.step(dt, 0, 0., pet.angle*pet.facing,
                     face=pet.face_override or 0, flip=pose, grip=CHEST, redraw=False)
        # 轮廓来自绘制帧，必须先更新图像再测量地面支撑。
        pet.rig.draw()
        pet.root = QPointF(self.x, grounded_root_y(pet, self.floor))
        return self.elapsed < duration
