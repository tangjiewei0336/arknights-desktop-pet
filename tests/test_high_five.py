import math
import unittest
from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QTransform

from deskpet.animation.actions.high_five import HighFive
from deskpet.animation.contacts import world_anchor
from deskpet.animation.rig import Rig


class PosedPet:
    def __init__(self, role, size, screen, x):
        """建立指定体型、角色和站位的击掌测试替身。"""
        self.rig = Rig(role, size/100)
        self.size_percent = size
        self.display = screen
        self.root = QPointF(x, screen.availableGeometry().bottom()-6)
        self.mode = "pair"
        self.angle = 0.
        self.facing = 1
        self.skip_hover = False
        self.face_override = None
        self.file_drag_over = self.menu_open = False
        self.rig.step(.25, 0, 0., 0.)

    def basis(self):
        """返回把击掌点转换成桌面坐标所用的姿态变换。"""
        return QTransform().rotateRadians(self.angle).scale(self.facing, 1.)

    def isVisible(self):
        """报告测试替身保持可见，允许击掌推进。"""
        return True

    def redraw(self):
        """提供空的重绘接口，击掌测试直接检查骨骼点。"""
        pass


class HighFiveTest(unittest.TestCase):
    def pets(self, roles, sizes, positions):
        """创建一组不同角色与体型的击掌参与者，并登记资源释放。"""
        area = QRect(190, -70, 800, 600)
        screen = SimpleNamespace(availableGeometry=lambda: area)
        pets = [PosedPet(role, size, screen, x) for role, size, x in zip(roles, sizes, positions)]
        for pet in pets:
            self.addCleanup(pet.rig.close)
        return pets

    def test_palms_meet_with_one_arm_and_mixed_sizes(self):
        """验证单臂角色与不同体型的伙伴也能让掌心准确相碰。"""
        actor, partner = self.pets(("阿米娅", "塔露拉（友方）"), (100, 60), (422., 280.))
        move = HighFive(actor, partner)
        self.assertTrue(move.can_start)
        self.assertTrue(move.still_available())
        self.assertEqual(move.hands[1], 0)
        contact_frames = 0
        previous_gap = abs(actor.root.x()-partner.root.x())
        for _ in range(200):
            if not move.advance(.032):
                break
            elapsed = move.elapsed-move.approach_time
            if elapsed < 0.:
                gap = abs(actor.root.x()-partner.root.x())
                self.assertLessEqual(gap, previous_gap)
                previous_gap = gap
            if move.contact_start <= elapsed <= move.contact_end:
                actor_palm = world_anchor(actor, "hand", move.hands[0])
                partner_palm = world_anchor(partner, "hand", move.hands[1])
                self.assertLess((actor_palm-partner_palm).manhattanLength(), 2.)
                for pet in (actor, partner):
                    self.assertAlmostEqual(pet.root.y()-pet.rig.support()[2], move.floor)
                self.assertEqual((actor.facing, partner.facing), (-1, 1))
                contact_frames += 1
        else:
            self.fail("High five did not finish")
        self.assertGreaterEqual(contact_frames, 4)
        move.release()
        self.assertEqual((actor.mode, partner.mode), ("walk", "walk"))

    def test_cancel_preserves_the_grabbed_pose_and_releases_the_partner(self):
        """验证取消击掌时保留被抓角色姿势，并释放另一名参与者。"""
        actor, partner = self.pets(("Mon3tr", "电弧"), (60, 80), (535., 611.))
        move = HighFive(actor, partner)
        for _ in range(math.ceil((move.approach_time+move.contact_start)/.04)):
            move.advance(.04)
        palm = world_anchor(actor, "hand", move.hands[0])
        move.release(actor, interrupted=True)
        self.assertEqual(world_anchor(actor, "hand", move.hands[0]), palm)
        self.assertEqual(partner.mode, "walk")
        self.assertTrue(partner.skip_hover)
        self.assertFalse(move.still_available())
