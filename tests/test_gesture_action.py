"""Solo gestures layer on the actor's base pose and keep it grounded."""

import unittest

from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QTransform

from deskpet.animation.actions.nod import Nod
from deskpet.animation.actions.wave import Wave
from deskpet.animation.rig import Rig


class Screen:
    def availableGeometry(self):
        """返回手势测试使用的固定可用屏幕范围。"""
        return QRect(0, 0, 1000, 650)


class Actor:
    def __init__(self, rig, screen, *, carrying=False, mode="walk"):
        """将真实骨骼配置为可控制交互、表情和角色状态的测试替身。"""
        self.rig = rig
        self.display = screen
        self.rig.carrying = carrying
        self.rig.carry_side = 0
        self.root = QPointF(320., 640.)
        self.size_percent = 55
        self.mode = mode
        self.facing, self.angle, self.side = 1, 0., 0
        self.menu_open = self.file_drag_over = self.local_guest = False
        self.file_press = self.portal = self.descent = self.window_seat = None
        self.visible = True
        rig.step(.2, 0, 0., 0., face=5)

    def reaction(self, dt):
        """返回测试角色固定的表情和冲击权重。"""
        return 0., 5

    def isVisible(self):
        """返回用于手势可用性检查的模拟可见状态。"""
        return self.visible

    def ground_offset(self):
        """从实际骨骼取得测试角色当前的脚底支撑偏移。"""
        return self.rig.support()[2]

    def basis(self):
        """返回测试角色按当前方向镜像的姿态变换。"""
        return QTransform().scale(self.facing, 1.)

    def redraw(self):
        """提供空的窗体重绘接口，手势测试只检查骨骼状态。"""
        pass


class GestureActionTest(unittest.TestCase):
    def setUp(self):
        """初始化各手势测试共用的屏幕替身。"""
        self.screen = Screen()

    def actor(self, name="阿米娅", **kwargs):
        """加载指定角色骨骼并建立手势测试角色，登记骨骼释放。"""
        rig = Rig(name, .55)
        self.addCleanup(rig.close)
        return Actor(rig, self.screen, **kwargs)

    def gesture(self, actor, gesture_type, **kwargs):
        """构建指定手势并让测试角色进入可执行手势的状态。"""
        gesture = gesture_type(actor, duration=1.2, intensity=.9, **kwargs)
        actor.mode = "gesture"
        return gesture

    def test_nod_alters_only_the_head_and_blends_back_to_idle(self):
        """验证点头只影响头部，并能平滑恢复到待机姿势。"""
        actor, idle = (self.actor(carrying=True, mode="hover") for _ in range(2))
        gesture = self.gesture(actor, Nod)
        idle.rig.walk(False)

        self.assertTrue(gesture.advance(.45))
        idle.rig.step(.45, 0, 0., 0., face=5)
        self.assertNotEqual(actor.rig.head_bounds(), idle.rig.head_bounds())
        self.assertEqual(actor.rig.palm(0), idle.rig.palm(0))
        self.assertEqual(actor.rig.palm(1), idle.rig.palm(1))
        self.assertEqual(actor.rig.support(), idle.rig.support())
        self.assertEqual(actor.root.x(), 320.)
        self.assertAlmostEqual(actor.root.y()-actor.ground_offset(), 643.)

        self.assertFalse(gesture.advance(.75))
        idle.rig.step(.75, 0, 0., 0., face=5)
        self.assertEqual(actor.rig.head_bounds(), idle.rig.head_bounds())
        gesture.release()
        self.assertEqual(actor.mode, "hover")

    def test_wave_uses_only_the_spare_hand(self):
        """验证持物角色用空着的手挥动，持物手保持原状态。"""
        actor, idle = (self.actor(carrying=True) for _ in range(2))
        gesture = self.gesture(actor, Wave)
        idle.rig.walk(False)

        gesture.advance(.46)
        idle.rig.step(.46, 0, 0., 0., face=5)
        self.assertEqual(actor.rig.head_bounds(), idle.rig.head_bounds())
        self.assertEqual(actor.rig.palm(0), idle.rig.palm(0))
        self.assertGreater((actor.rig.palm(1)-idle.rig.palm(1)).manhattanLength(), 10.)
        self.assertEqual(actor.rig.support(), idle.rig.support())
        self.assertTrue(actor.rig.carrying)
        self.assertEqual(actor.rig.carry_side, 0)

    def test_single_arm_can_wave_only_when_free(self):
        """验证单手角色只在唯一手臂空闲时接受挥手操作。"""
        actor = self.actor("塔露拉（友方）", carrying=True)
        self.assertFalse(Wave.can_start(actor))
        self.assertTrue(Nod.can_start(actor))
        actor.rig.carrying = False
        self.assertTrue(Wave.can_start(actor))
        gesture = self.gesture(actor, Wave)
        self.assertEqual(gesture.hand, 0)
        self.assertTrue(gesture.advance(.46))

    def test_wave_keeps_the_authored_clipboard_in_the_forward_hand(self):
        """验证挥手不会移走正向手握着的原始剪贴板。"""
        actor, idle = (self.actor("缪尔赛思") for _ in range(2))
        gesture = self.gesture(actor, Wave)
        idle.rig.walk(False)

        gesture.advance(.46)
        idle.rig.step(.46, 0, 0., 0., face=5)
        self.assertEqual(actor.rig.palm(1), idle.rig.palm(1))
        self.assertGreater((actor.rig.palm(0)-idle.rig.palm(0)).manhattanLength(), 10.)

    def test_target_loss_interrupts_and_restores_actor(self):
        """验证目标离开后手势中断，发起者恢复原状态。"""
        actor, target = self.actor(), self.actor()
        target.root.setX(220.)
        gesture = self.gesture(actor, Wave, target=target)
        self.assertEqual(actor.facing, -1)
        self.assertTrue(gesture.still_available())
        target.visible = False
        self.assertFalse(gesture.still_available())
        gesture.release(interrupted=True)
        self.assertEqual(actor.mode, "walk")
        self.assertEqual(actor.facing, 1)

    def test_gesture_requires_a_standing_actor_and_visible_target(self):
        """验证手势要求站立的发起者和仍可见的目标。"""
        actor, target = self.actor(), self.actor()
        self.assertTrue(Nod.can_start(actor, target))
        target.visible = False
        self.assertFalse(Nod.can_start(actor, target))
        actor.mode = "held"
        self.assertFalse(Nod.can_start(actor))

    def test_grab_can_interrupt_a_wave_without_jumping_at_the_hand(self):
        """验证鼠标抓取能中断挥手并保持抓点的视觉连续性。"""
        actor, target = self.actor(), self.actor()
        target.root.setX(220.)
        gesture = self.gesture(actor, Wave, target=target)
        gesture.advance(.46)
        hand = actor.basis().map(actor.rig.palm(gesture.hand))

        gesture.release(interrupted=True, preserve_pose=True)

        self.assertEqual(actor.mode, "walk")
        self.assertEqual(actor.basis().map(actor.rig.palm(gesture.hand)), hand)
