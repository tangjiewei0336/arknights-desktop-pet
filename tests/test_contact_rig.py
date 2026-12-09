"""Grounded leg and arm contacts on the final rendered pose."""

import math
import unittest

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QPainter

from deskpet.animation.rig import Rig


class ContactRigTest(unittest.TestCase):
    def rig(self, name="阿米娅", **pose):
        """加载指定测试骨骼并应用初始姿态，登记测试结束时的释放。"""
        rig = Rig(name, .55)
        self.addCleanup(rig.close)
        rig.walk(False)
        rig.step(.32, 0, 0., 0., **pose)
        return rig

    def test_hand_aim_preserves_the_other_arm_and_already_posed_legs(self):
        """验证单手 IK 不会改变另一侧手臂及已设定的腿部姿态。"""
        rig = self.rig(flip=(10., 12., -15., 15., 32., .25))
        shoulder = rig.shoulder(0)
        other = rig.palm(1)
        feet = rig.support(), rig.support(math.pi/2)
        target = shoulder + QPointF(-19., -6.)

        rig.aim_hand(0, target)

        self.assertLess((rig.palm(0)-target).manhattanLength(), .01)
        self.assertEqual(rig.shoulder(0), shoulder)
        self.assertEqual(rig.palm(1), other)
        self.assertEqual((rig.support(), rig.support(math.pi/2)), feet)

    def test_weighted_palm_mesh_meets_the_target(self):
        """验证带权重求解后，实际手掌网格到达给定目标。"""
        rig = self.rig("缪尔赛思")
        target = rig.shoulder(0) + QPointF(-24., -8.)

        rig.aim_hand(0, target)

        self.assertLess((rig.palm(0)-target).manhattanLength(), .02)

    def test_crouch_keeps_both_soles_planted(self):
        """验证下蹲时两只脚的鞋底都保持在地面上。"""
        rig = self.rig()
        before = (*rig.support()[:2], *rig.support(math.pi/2)[:2])
        hip = rig.hip()

        rig.crouch(8.)

        after = (*rig.support()[:2], *rig.support(math.pi/2)[:2])
        self.assertAlmostEqual(rig.hip().y()-hip.y(), 8., delta=.01)
        for old, current in zip(before, after):
            self.assertAlmostEqual(old, current, delta=.01)

    def test_arm_paint_matches_its_bounds_for_spine_and_illustrated_costumes(self):
        """验证 Spine 和自制角色的独立手臂像素都落在所报告的边界内。"""
        for name in ("阿米娅", "大肥鱼"):
            with self.subTest(name=name):
                rig = self.rig(name)
                image = QImage(250, 250, QImage.Format_RGBA8888_Premultiplied)
                image.fill(Qt.transparent)
                painter = QPainter(image)
                painter.translate(125., 170.)
                transform = painter.transform()
                try:
                    bounds = rig.paint_arm(painter, 0)
                    self.assertEqual(painter.transform(), transform)
                finally:
                    painter.end()
                self.assertEqual(bounds, rig.arm_bounds(0))
                region = transform.mapRect(bounds).toAlignedRect()
                alpha = sum(image.constBits()[3::4])
                self.assertGreater(alpha, 0)
                self.assertEqual(alpha, sum(image.copy(region).constBits()[3::4]))
