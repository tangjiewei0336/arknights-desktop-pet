"""Run with QT_QPA_PLATFORM=cocoa python -m tests.macos_input_smoke."""
import ctypes as ct
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QMargins, QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from deskpet.animation.contacts import world_anchor
from deskpet.animation.rig import CHEST
from deskpet.desktop.pinned_pose import PinnedPose
from pet import Amiya, pet_window_flags, visible_region


def cocoa_ignores_mouse(widget):
    """Read the real NSWindow flag. Qt's topLevelAt reports geometry even in click-through mode."""
    objc = ct.CDLL("/usr/lib/libobjc.A.dylib")
    selector = objc.sel_registerName
    selector.argtypes, selector.restype = (ct.c_char_p,), ct.c_void_p
    send_view = ct.CFUNCTYPE(ct.c_void_p, ct.c_void_p, ct.c_void_p)(("objc_msgSend", objc))
    send_flag = ct.CFUNCTYPE(ct.c_bool, ct.c_void_p, ct.c_void_p)(("objc_msgSend", objc))
    window = send_view(int(widget.winId()), selector(b"window"))
    if not window:
        raise AssertionError("Qt widget is missing its Cocoa window")
    return send_flag(window, selector(b"ignoresMouseEvents"))


class MacOSInputSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "cocoa":
            raise RuntimeError("The macOS input smoke tests require a Cocoa desktop")
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        settings = QSettings(str(Path(folder) / "prefs.ini"), QSettings.IniFormat)
        settings.setValue("windowSeatingEnabled", False)
        with patch("pet.QSettings", return_value=settings):
            self.pet = Amiya("阿米娅", size=100)
        self.back = QWidget(None, pet_window_flags())
        self.back.setAttribute(Qt.WA_ShowWithoutActivating)
        self.back.setAutoFillBackground(True)
        self.addCleanup(self.back.close)
        self.addCleanup(self.pet.rig.close)
        self.addCleanup(self.pet.close)
        self.addCleanup(self.pet.cancel_pointer_interaction)
        self.addCleanup(self.pet.timer.stop)
        self.pet.timer.stop()
        area = self.pet.display.availableGeometry()
        self.cursor = area.topLeft()
        # QTest sends events to the test window. The global pointer sampled
        # by the frame clock comes from the same logical desktop coordinate.
        self.enterContext(patch("pet.QCursor.pos", side_effect=lambda: self.cursor))
        self.pet.root = QPointF(area.center())
        self.pet.redraw()
        bounds = self.pet.geometry().marginsAdded(QMargins(24, 160, 24, 32))
        self.back.setGeometry(bounds.intersected(area))
        self.back.show()
        self.pet.show()
        self.pet.raise_()
        self.assertTrue(QTest.qWaitForWindowExposed(self.pet, 3000))

    def until(self, check, message, timeout=3.):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            if check():
                return
            QTest.qWait(20)
        self.fail(message)

    def move_pointer(self, point):
        self.cursor = QPoint(point)
        QTest.mouseMove(self.pet.windowHandle(), self.pet.mapFromGlobal(point), 0)

    def press_actor(self):
        point = world_anchor(self.pet, "chest").toPoint()
        self.assertIs(self.app.topLevelAt(point), self.pet)
        self.cursor = point
        QTest.mousePress(self.pet, Qt.LeftButton, pos=self.pet.mapFromGlobal(point))
        self.assertEqual(self.pet.mode, "held")
        self.assertIs(QWidget.mouseGrabber(), self.pet)

    def release_actor(self):
        QTest.mouseRelease(self.pet, Qt.LeftButton, pos=self.pet.mapFromGlobal(self.cursor))

    def lift(self):
        self.press_actor()
        self.move_pointer(self.cursor-QPoint(0, 120))
        self.pet.timer.start()
        self.until(lambda: self.pet.pin_hold.progress is not None, "拎起后未显示固定倒计时")

    def test_mask_respects_transparency_with_both_facings_and_carrying_states(self):
        """校验实际屏幕上的 Qt 窗体路由和物理像素遮罩。"""
        pet = self.pet
        for carrying in (False, True):
            pet.carry_files(carrying)
            for facing in (1, -1):
                with self.subTest(carrying=carrying, facing=facing):
                    pet.facing = facing
                    pet.rig.step(.14, 1, 0., 0.)
                    pet.redraw()
                    QTest.qWait(50)
                    corner = pet.mapToGlobal(QPoint(8, 8))
                    bounds = pet.body_region.boundingRect()
                    center = pet.mapToGlobal(bounds.center())
                    ears = pet.mapToGlobal(QPoint(bounds.center().x(), bounds.top()+12))
                    self.assertIs(self.app.topLevelAt(corner), self.back)
                    self.assertIs(self.app.topLevelAt(ears), self.back)
                    self.assertIs(self.app.topLevelAt(center), pet)
                    self.assertFalse(pet.mask().isEmpty())
                    mask = QImage(pet.frame.size(), QImage.Format_ARGB32_Premultiplied)
                    mask.setDevicePixelRatio(pet.frame.devicePixelRatio())
                    mask.fill(Qt.transparent)
                    painter = QPainter(mask)
                    painter.setClipRegion(pet.mask())
                    painter.fillRect(pet.rect(), Qt.white)
                    painter.end()
                    alpha = bytes(pet.frame.constBits())[3::4]
                    coverage = bytes(mask.constBits())[3::4]
                    self.assertTrue(any(0 < a < 255 for a in alpha))
                    self.assertFalse(any(a and not covered for a, covered in zip(alpha, coverage)))

    def test_countdown_restarts_and_pin_survives_resize_and_passthrough(self):
        self.lift()
        pet = self.pet
        self.assertEqual(pet.mode, "held")
        work_area = pet.display.availableGeometry().translated(-pet.pos()).intersected(pet.rect())
        timer = pet.pin_countdown_rect(work_area)
        self.assertFalse(timer.isEmpty())
        self.assertTrue(pet.mask().contains(timer.center()))
        self.assertFalse(pet.body_region.contains(timer.center()))

        self.move_pointer(self.cursor+QPoint(28, 0))
        self.until(lambda: pet.pin_hold.progress is None, "移动后倒计时仍在继续", timeout=.5)
        self.until(lambda: pet.pin_hold.progress is not None, "移动后没有重新计时")
        restarted = pet.pin_hold.since
        self.until(lambda: pet.mode == "pinned", "倒计时结束后仍未固定")
        self.assertGreaterEqual(time.monotonic()-restarted, 4.)
        self.assertIsNone(QWidget.mouseGrabber())
        self.release_actor()
        self.assertEqual(pet.mode, "pinned")
        anchor = QPointF(pet.pin.anchor)

        self.move_pointer((world_anchor(pet, "shoulder", 1)+QPointF(30, 5)).toPoint())
        self.until(lambda: pet.pin.weight > .6, "空闲手未响应靠近的鼠标")
        pet.set_character_size(60)
        self.assertLess((pet.root+pet.held_offset()-anchor).manhattanLength(), .01)
        pet.set_character_size(100)
        pet.set_mouse_passthrough(True)
        self.until(lambda: pet.pin.side is None, "鼠标穿透时手还在追踪指针")
        self.assertTrue(cocoa_ignores_mouse(pet))
        self.assertEqual(pet.pin.anchor, anchor)
        pet.set_mouse_passthrough(False)
        self.until(lambda: not cocoa_ignores_mouse(pet), "关闭穿透后角色无法接收输入")
        self.press_actor()
        self.assertIsNone(pet.pin)
        self.release_actor()
        self.assertEqual(pet.mode, "fall")

    def test_angelina_broom_and_seat_have_independent_native_input(self):
        pet = self.pet
        pet.switch_role("予愿安洁莉娜")
        pet.rig.step(.18, 0, 0., 0., walk_broom=True)
        pet.redraw()
        broom = pet.background_layer
        self.assertTrue(QTest.qWaitForWindowExposed(broom, 3000))
        self.assertTrue(cocoa_ignores_mouse(broom))
        self.assertFalse(cocoa_ignores_mouse(pet))
        pet.set_flight_passthrough(True)
        self.assertTrue(cocoa_ignores_mouse(pet))
        pet.set_flight_passthrough(False)
        self.assertFalse(cocoa_ignores_mouse(pet))

        pet.start_rest()
        pet.advance_rest(.3, pet.rest_area())
        pet.redraw()
        bench = pet.background_layer
        self.assertTrue(QTest.qWaitForWindowExposed(bench, 3000))
        self.assertTrue(cocoa_ignores_mouse(bench))
        empty_seat = visible_region(bench.source, bench.size()).translated(bench.pos()-pet.pos()) - pet.mask()
        self.assertFalse(empty_seat.isEmpty())
        at = pet.mapFromGlobal(world_anchor(pet, "chest").toPoint())
        self.assertTrue(pet.mask().contains(at))
        QTest.mouseClick(pet, Qt.LeftButton, pos=at)
        self.assertEqual(pet.mode, "rise")

    def test_enabling_passthrough_cancels_a_running_hold_countdown(self):
        self.lift()
        pet = self.pet
        pet.set_mouse_passthrough(True)
        self.assertEqual(pet.mode, "fall")
        self.assertIsNone(pet.pin_hold.progress)
        self.assertIsNone(pet.pin)
        self.assertIsNone(QWidget.mouseGrabber())
        self.release_actor()
        self.until(lambda: pet.mode == "walk", "取消抓取后未落地并恢复行走")

    def test_tickle_and_context_release_on_a_pinned_window(self):
        pet = self.pet
        pet.mode, pet.grip, pet.side = "pinned", CHEST, 0
        pet.rig.walk(False)
        pet.pin = PinnedPose(world_anchor(pet, "chest"))
        anchor = QPointF(pet.pin.anchor)
        pet.pin.advance(pet, QPointF(self.cursor), .03, time.monotonic())
        pet.redraw()
        midpoint = ((world_anchor(pet, "chest")+world_anchor(pet, "hip"))*.5).toPoint()
        left, right = midpoint-QPoint(12, 0), midpoint+QPoint(12, 0)
        self.assertIs(self.app.topLevelAt(left), pet)
        self.assertIs(self.app.topLevelAt(right), pet)
        self.move_pointer(left)
        self.move_pointer(right)
        self.assertIsNone(pet.tickle_started, "单次划动误触发挠痒")
        for point in (left, right, left, right, left, right):
            self.move_pointer(point)
            QTest.qWait(25)
        self.assertIsNotNone(pet.tickle_started, "在躯干上快速往返未触发挠痒")
        pet.timer.start()
        self.until(lambda: pet.tickle_started is None, "挠痒反应未结束")
        self.assertEqual(pet.mode, "pinned")
        self.assertLess((world_anchor(pet, "chest")-anchor).manhattanLength(), .01)

        chosen = []

        def select_unpin():
            menu = self.app.activePopupWidget()
            if not isinstance(menu, QMenu):
                return
            for action in menu.actions():
                if action.text() == "解除固定" and action.isEnabled():
                    chosen.append(action.text())
                    menu.setActiveAction(action)
                    QTest.keyClick(menu, Qt.Key_Return)
                    break
            else:
                menu.close()

        timer = QTimer(pet)
        timer.timeout.connect(select_unpin)
        timer.start(20)
        deadline = QTimer(pet)
        deadline.setSingleShot(True)
        deadline.timeout.connect(lambda: self.app.activePopupWidget() and self.app.activePopupWidget().close())
        deadline.start(1500)
        try:
            local = pet.mapFromGlobal(world_anchor(pet, "chest").toPoint())
            event = QContextMenuEvent(QContextMenuEvent.Mouse, local, pet.mapToGlobal(local))
            QApplication.sendEvent(pet, event)
        finally:
            deadline.stop()
            timer.stop()
        self.assertEqual(chosen, ["解除固定"])
        self.assertEqual(pet.mode, "fall")


if __name__ == "__main__":
    unittest.main()
