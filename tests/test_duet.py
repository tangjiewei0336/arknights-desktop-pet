"""Exercise paired dancing on real Qt pet windows with a simulated local audio source."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QSettings
from PySide6.QtNetwork import QTcpSocket
from PySide6.QtWidgets import QApplication

from deskpet.network.lan import Link
from deskpet.animation.music import Rhythm
from pet import Amiya
from deskpet.network.roaming_ui import RoamingDesktop
from tests.test_displays import Display


class DuetTest(unittest.TestCase):
    step = .04

    @classmethod
    def setUpClass(cls):
        """创建双人舞测试所需的 Qt 应用。"""
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        """建立隔离的桌宠、虚拟节拍和桌面控制器。"""
        temp = self.enterContext(tempfile.TemporaryDirectory())
        settings = QSettings(str(Path(temp) / "desktop.ini"), QSettings.IniFormat)
        self.enterContext(patch("pet.QSettings", return_value=settings))
        self.enterContext(patch("pet.QCursor.pos", return_value=QPoint(-4000, -4000)))
        self.now = self.origin = time.monotonic()
        self.enterContext(patch("time.monotonic", side_effect=lambda: self.now))
        self.source = SimpleNamespace(state=Rhythm(), stop_event=Event(), thread=Mock(), error="")
        self.source.thread.is_alive.side_effect = lambda: not self.source.stop_event.is_set()
        self.capture = self.enterContext(patch("pet.MusicInput", return_value=self.source))
        self.home = Amiya(size=100)
        self.desk = RoamingDesktop(self.home)
        self.home.show()
        self.home.timer.stop()
        self.addCleanup(self.close_desktop)
        self.playing = False

    def close_desktop(self):
        """停止测试桌面及角色，并清理 Qt 窗体。"""
        for link in tuple(self.desk.guests):
            self.desk.net.visitorLeft.emit(link)
        self.desk.close()
        self.home.close()

    def arrive(self, role, direction=1):
        """按指定角色和方向模拟一名访客到达。"""
        link = Link(QTcpSocket(), self.desk.net)
        self.desk.net.visitorArrived.emit(link, dict(role=role, name="访客", size=100,
                                                     direction=direction, distance=0.))
        guest = self.desk.guests[link]
        guest.timer.stop()
        return link, guest

    def frame(self):
        """推进一帧测试时钟、音频和桌面角色状态。"""
        self.now += self.step
        if self.playing:
            self.source.state = Rhythm(self.now, self.origin, .5, True, .82, "轻快", "展开")
        for pet in (self.home, *self.desk.guests.values()):
            pet.tick()

    def until(self, condition, seconds=18):
        """持续推进帧，直到给定条件成立或超过模拟时限。"""
        for _ in range(round(seconds/self.step)):
            self.frame()
            if condition():
                return
        self.fail("Timed out waiting for duet stage")

    def partnered(self, guest):
        """判断指定访客是否成为本机角色的当前舞伴。"""
        return (self.desk.duet is not None and self.desk.duet.guest is guest and
                self.home.mode == guest.mode == "dance")

    def start_music(self):
        """将测试音乐源切换到可供双人舞使用的播放状态。"""
        self.home.toggle_music(True)
        self.playing = True

    def test_silent_desktop_never_starts_a_capture_or_a_duet(self):
        """验证安静桌面不会为访客另开录音或触发共舞。"""
        _, guest = self.arrive("缪尔赛思")
        self.until(lambda: guest.mode == "walk")
        for _ in range(65):
            self.frame()
            self.assertEqual((self.home.mode, guest.mode), ("walk", "walk"))
            self.assertIsNone(self.desk.duet)
        self.capture.assert_not_called()
        self.home.toggle_music(True)
        for _ in range(40):
            self.frame()
            self.assertEqual((self.home.mode, guest.mode), ("walk", "walk"))
            self.assertIsNone(self.desk.duet)
        self.capture.assert_called_once()

    def test_solo_guest_walks_in_and_both_follow_one_song_until_silence(self):
        """验证访客会走到本机角色身边共舞，音乐结束后恢复原状态。"""
        self.start_music()
        self.until(lambda: self.home.mode == "dance")
        self.assertIsNone(self.desk.duet)
        _, guest = self.arrive("塞雷娅")
        self.assertEqual(guest.mode, "enter")
        previous = [pet.root.x() for pet in (self.home, guest)]
        initial_gap = abs(previous[0]-previous[1])
        for _ in range(round(18/self.step)):
            self.frame()
            current = [pet.root.x() for pet in (self.home, guest)]
            for pet, x, y in zip((self.home, guest), current, previous):
                self.assertLessEqual(abs(x-y), max(4., pet.rig.walk_speed*self.step*2.),
                                     "A dancer changed its window position in one jump")
            previous = current
            if self.partnered(guest):
                break
        self.assertTrue(self.partnered(guest))
        self.assertLess(abs(self.home.root.x()-guest.root.x()), initial_gap)
        self.assertGreater(abs(self.home.root.x()-guest.root.x()), 35.)
        self.assertTrue(self.home.isVisible() and guest.isVisible())
        self.assertEqual(guest.owner, "访客")
        self.assertEqual(self.home.facing, -guest.facing)
        pair = self.desk.duet
        first_beat = pair.beat
        for _ in range(85):
            self.frame()
            self.assertIs(self.desk.duet, pair)
            self.assertEqual(self.home.mode, guest.mode)
            self.assertAlmostEqual(self.home.dance_beats, guest.dance_beats, delta=.10)
            self.assertEqual(self.home.dance_phrase, guest.dance_phrase)
            self.assertEqual(self.home.dance_move, guest.dance_move)
        self.assertAlmostEqual(pair.beat-first_beat, 85*self.step/.5, delta=.18)
        self.capture.assert_called_once()
        self.source.thread.start.assert_called_once_with()

        self.playing = False
        self.until(lambda: self.desk.duet is None and self.home.mode == guest.mode == "walk", seconds=4)
        self.assertTrue(guest.isVisible())
        self.assertFalse(self.source.stop_event.is_set())

    def test_second_visitor_does_not_steal_partner_and_can_join_after_recall(self):
        """验证第二个访客不会抢占当前舞伴，在原舞伴被召回后可以加入。"""
        self.start_music()
        first, guest = self.arrive("缪尔赛思")
        self.until(lambda: self.partnered(guest))
        pair = self.desk.duet
        _, newcomer = self.arrive("塞雷娅", direction=-1)
        self.until(lambda: newcomer.mode == "walk")
        for _ in range(65):
            self.frame()
            self.assertIs(self.desk.duet, pair)
            self.assertIs(self.desk.duet.guest, guest)
            self.assertNotEqual(newcomer.mode, "dance")
        self.desk.net.visitorLeft.emit(first)
        self.assertNotIn(first, self.desk.guests)
        self.assertTrue(guest.isHidden())
        self.until(lambda: self.partnered(newcomer))
        self.capture.assert_called_once()
        self.assertFalse(self.source.stop_event.is_set())

    def test_visitor_on_second_display_walks_across_the_shared_edge_to_dance(self):
        """验证另一块屏幕的访客会跨过相邻边缘来与本机角色共舞。"""
        screens = []
        left = Display(screens, (0, 0, 640, 720))
        right = Display(screens, (640, 0, 640, 720))
        self.home.display = right
        self.home.root.setX(right.availableGeometry().center().x())
        self.home.redraw()
        self.start_music()
        self.until(lambda: self.home.mode == "dance")
        _, guest = self.arrive("缪尔赛思")
        guest.display = left
        wall_hit = Mock()
        guest.wallHit.connect(wall_hit)
        self.until(lambda: guest.mode == "cross")
        self.assertIs(guest.cross_target, right)
        self.assertEqual(self.home.mode, "dance")
        self.assertIsNone(self.desk.duet)
        before = guest.root.x()
        for _ in range(round(24/self.step)):
            self.frame()
            x = guest.root.x()
            self.assertLessEqual(abs(x-before), max(4., guest.rig.walk_speed*self.step*2.))
            before = x
            if self.partnered(guest):
                break
        self.assertIs(guest.display, right)
        self.assertTrue(self.partnered(guest))
        wall_hit.assert_not_called()
