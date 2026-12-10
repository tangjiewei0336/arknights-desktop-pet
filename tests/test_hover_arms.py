"""悬停举手时的骨骼连续性、袖子网格和合成回归测试。"""
import math
import os
import re
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QBitmap, QColor, QImage, QPainter, QRegion
from PySide6.QtWidgets import QApplication

from deskpet.animation.rig import DENSITY, Rig, ROOT
from deskpet.animation.roster import ROSTER


def keep_atlas_region(rig, name, color=None):
    """保留一个图集块，隔离要测量的袖片；可选用纯色测试透明度。"""
    asset = ROSTER[rig.name].asset
    atlas = (ROOT / "assets" / f"{asset}.atlas").read_text()
    fields = re.search(rf"^{re.escape(name)}\n  rotate: (\w+)\n  xy: (\d+), (\d+)\n  size: (\d+), (\d+)",
                       atlas, re.MULTILINE)
    rotation, *values = fields.groups()
    x, y, width, height = map(int, values)
    if rotation in ("true", "90", "270"):
        width, height = height, width
    rect = QRect(x, y, width, height)
    fmt = QImage.Format_RGBA8888_Premultiplied
    source = QImage(rig.texture, rig.width, rig.height, rig.width*4, fmt)
    texture = QImage(source.size(), fmt)
    texture.fill(Qt.transparent)
    painter = QPainter(texture)
    try:
        if color is None:
            painter.drawImage(rect, source, rect)
        else:
            painter.fillRect(rect, color)
    finally:
        painter.end()
    rig.texture = bytes(texture.constBits())


def arm_pixels(rig, side):
    """画出独立手臂并返回透明度足以形成轮廓的像素坐标。"""
    box = rig.arm_bounds(side).toAlignedRect().adjusted(-2, -2, 2, 2)
    frame = QImage(box.size()*2, QImage.Format_RGBA8888_Premultiplied)
    frame.fill(Qt.transparent)
    painter = QPainter(frame)
    try:
        painter.scale(2., 2.)
        painter.translate(-box.topLeft())
        rig.paint_arm(painter, side)
    finally:
        painter.end()
    width = frame.width()
    return {divmod(index, width) for index, alpha in enumerate(frame.constBits()[3::4]) if alpha >= 96}


def largest_piece(pixels):
    """返回轮廓中相邻像素连成的最大一片的面积。"""
    largest = 0
    while pixels:
        queue = [pixels.pop()]
        area = 0
        while queue:
            y, x = queue.pop()
            area += 1
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    neighbour = y+dy, x+dx
                    if neighbour in pixels:
                        pixels.remove(neighbour)
                        queue.append(neighbour)
        largest = max(largest, area)
    return largest


class HoverArmsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """创建供骨骼和图像测试使用的 Qt 应用。"""
        cls.app = QApplication.instance() or QApplication([])

    def rig(self, role, size=1.):
        """载入指定干员，并登记测试结束时释放骨骼资源。"""
        rig = Rig(role, size)
        self.addCleanup(rig.close)
        return rig

    def test_mon3tr_raises_the_hand_with_the_coat_panel_in_place(self):
        rig = self.rig("Mon3tr")
        keep_atlas_region(rig, "F_New_Coat_R")
        rig.walk(False)
        rig.step(.32, 0, 0., 0.)
        coat = rig.frame.copy()
        palm = rig.palm(0)
        for weight in (.2, .55, 1., .65, .25, 0.):
            rig.step(0., 0, 0., 0., hands=weight)
            self.assertEqual(rig.frame, coat)
            if weight == 1.:
                self.assertLess(rig.palm(0).y(), palm.y()-.15*rig.standing_height)

    def test_mostima_does_not_lose_sleeve_coverage_during_walk_to_hover(self):
        """验证莫斯提马的前臂在行走转举手时不会被镜像插值压成细线。"""
        rig = self.rig("莫斯提马")
        keep_atlas_region(rig, "F_L_Forearm")
        rig.set_walk_phase(.20)
        rig.step(0., 0, 0., 0.)
        rig.walk(False)
        coverages = []
        for frame in range(19):
            progress = min(1., frame/14.)
            rig.step(1/60, 0, 0., 0., hands=progress*progress*(3.-2.*progress))
            coverages.append(sum(rig.frame.constBits()[3::4]))
        self.assertGreater(coverages[-1], 10000)
        self.assertGreater(min(coverages), .6*min(coverages[0], coverages[-1]))

    def test_translucent_sleeve_is_not_painted_twice_while_raising(self):
        """验证抬臂过程中只合成一次袖片，半透明边缘不会叠深。"""
        rig = self.rig("莫斯提马")
        keep_atlas_region(rig, "F_R_Arm", QColor(60, 120, 180, 128))
        rig.walk(False)
        rig.step(.32, 0, 0., 0.)
        for hands in (.35, .5, .65, .85, 1.):
            with self.subTest(hands=hands):
                rig.step(1/60, 0, 0., 0., hands=hands)
                self.assertEqual(max(rig.frame.constBits()[3::4]), 128)

    def test_texas_cuff_and_sleeve_keep_an_overlapping_seam(self):
        """验证德克萨斯抬臂和放臂时，手套与袖片相连。"""
        for size in (.60, .80, 1.):
            with self.subTest(size=size):
                rig = self.rig("缄默德克萨斯", size)
                rig.set_walk_phase(.20)
                rig.step(0., 0, 0., 0., redraw=False)
                rig.walk(False)
                for hands in (0., .15, .40, .60, .80, 1., .80, .60, .40, .15, 0.):
                    rig.step(.026, 0, 0., 0., hands=hands, redraw=False)
                    for side in (0, 1):
                        pixels = arm_pixels(rig, side)
                        count = len(pixels)
                        self.assertGreater(count, 25)
                        self.assertGreater(largest_piece(pixels), .90*count, (hands, side))

    def test_eyjafjalla_can_raise_both_gloves_without_swinging_the_cape_trim(self):
        rig = self.rig("纯烬艾雅法拉")
        keep_atlas_region(rig, "F_R_Redline")
        rig.walk(False)

        def trim_top(hands):
            rig.step(.03, 0, 0., 0., hands=hands)
            mask = rig.frame.createAlphaMask(Qt.ThresholdDither)
            region = QRegion(QBitmap.fromImage(mask))
            self.assertFalse(region.isEmpty())
            return region.boundingRect().top()*rig.size/(2.*rig.frame.width())

        at_rest = trim_top(0.)
        raised = trim_top(1.)
        self.assertGreater(raised, at_rest-.10*rig.standing_height)
        for side in (0, 1):
            self.assertLess(rig.palm(side).y(), rig.shoulder(side).y()-.11*rig.standing_height)

    def test_long_sleeves_hang_below_the_shoulders_when_palms_rise(self):
        examples = (("余", 1, "F_Clothes_11"), ("余", 1, "F_Clothes_25"),
                    ("逻各斯", 0, "F_L_Sleeve_sa"), ("逻各斯", 1, "F_R_Sleeve_ssb"))
        for name, side, sleeve in examples:
            with self.subTest(name=name, sleeve=sleeve):
                rig = self.rig(name)
                keep_atlas_region(rig, sleeve)
                rig.walk(False)
                rig.step(.32, 0, 0., 0.)
                for hands in (0., .35, .75, 1., .45, 0.):
                    rig.step(1/60, 0, 0., 0., hands=hands)
                    mask = rig.frame.createAlphaMask(Qt.ThresholdDither)
                    bounds = QRegion(QBitmap.fromImage(mask)).boundingRect()
                    self.assertFalse(bounds.isEmpty(), hands)
                    hem = (bounds.bottom()*rig.size/rig.frame.width()-rig.base.y())/DENSITY
                    shoulder = rig.shoulder(side).y()
                    self.assertGreater(hem - shoulder, .17*rig.standing_height, hands)
                    if hands == 1.:
                        self.assertLess(rig.palm(side).y() - shoulder, -.09*rig.standing_height)

    def test_all_operators_move_palms_continuously_through_raise_and_release(self):
        """验证各干员从不同行走相位进入悬停时，抬手和放手不会突然换边。"""
        for name, character in ROSTER.items():
            rig = Rig(name)
            try:
                for phase in (0., .20, .44, .74, .9375):
                    with self.subTest(role=name, phase=phase):
                        rig.walk(True)
                        rig.step(.30, 0, 0., 0., redraw=False)
                        rig.set_walk_phase(phase)
                        rig.step(0., 0, 0., 0., redraw=False)
                        rig.walk(False)
                        prior = None
                        for frame in range(60):
                            progress = min(1., frame/14., max(0., (58-frame)/18.))
                            hands = progress*progress*(3.-2.*progress)
                            rig.step(1/60, 0, 0., 0., hands=hands, redraw=False)
                            offsets = [rig.palm(side)-rig.shoulder(side) for side in character.hand_sides]
                            if prior is not None and hands > .02:
                                for old, current in zip(prior, offsets):
                                    delta = current-old
                                    self.assertLess(math.hypot(delta.x(), delta.y()), .115*rig.standing_height,
                                                    frame)
                            if name == "左乐" and frame == 28:
                                self.assertLess(offsets[0].x(), -.10*rig.standing_height)
                                self.assertGreater(offsets[1].x(), .10*rig.standing_height)
                                self.assertTrue(all(palm.y() < -.09*rig.standing_height for palm in offsets))
                            prior = offsets
            finally:
                rig.close()
