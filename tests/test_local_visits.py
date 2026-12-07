"""Exercise offline visitors through the desktop controller and actual Qt pets."""
import math
import os
from pathlib import Path
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, QRect, QSettings
from PySide6.QtWidgets import QApplication, QMenu

from deskpet.animation.music import Rhythm
from deskpet.network.roaming_ui import RoamingDesktop
from pet import Amiya, visible_region


class LocalVisitsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.settings = QSettings(str(self.folder / "prefs.ini"), QSettings.IniFormat)
        with patch("pet.QSettings", return_value=self.settings):
            self.home = Amiya("阿米娅", size=60)
        self.desk = RoamingDesktop(self.home, identity_directory=self.folder / "identity")
        self.addCleanup(self.desk.close)
        self.home.show()
        self.home.timer.stop()

    def spawn(self):
        previous = set(self.desk.local_guests)
        self.desk.next_local_visit = 0.
        self.desk.local_visit_tick()
        guest, = self.desk.local_guests.keys() - previous
        guest.timer.stop()
        area = guest.display.availableGeometry()
        edge = area.left() if guest.facing > 0 else area.right() + 1
        guest.root.setX(edge + guest.facing * guest.edge_span())
        guest.advance_crossing(.04)
        self.assertEqual(guest.mode, "walk")
        return guest

    def test_accessible_from_settings_and_arrivals_respect_five_pet_limit(self):
        menu = QMenu()
        self.home.add_pet_settings(menu)
        toggle = next(action for action in menu.actions() if action.text() == "单机随机串门")
        self.assertFalse(toggle.isChecked())
        toggle.trigger()
        self.assertTrue(self.settings.value("localVisitsEnabled", False, type=bool))
        guests = [self.spawn() for _ in range(4)]
        self.assertFalse(self.desk.net.identity)
        self.assertEqual(len({guest.rig.name for guest in guests}), 4)
        for guest in guests:
            self.assertIs(guest.display, self.home.display)
            self.assertEqual(guest.owner, guest.rig.name)
            self.assertFalse(guest.name_rect.isEmpty())
        self.assertFalse(self.desk.net.has_visitor_room("remote-peer"))
        self.desk.next_local_visit = 0.
        self.desk.local_visit_tick()
        self.assertEqual(len(self.desk.visitor_pets), 4)

        toggle.trigger()
        self.assertFalse(self.desk.local_visit_timer.isActive())
        self.assertTrue(all(guest.mode == "exit" for guest in guests))
        self.assertFalse(self.desk.net.has_visitor_room())
        leaving = guests[0]
        area = leaving.display.availableGeometry()
        edge = area.right() + 1 if leaving.facing > 0 else area.left()
        leaving.root.setX(edge + leaving.facing * leaving.edge_span())
        leaving.advance_crossing(.04)
        self.assertTrue(self.desk.net.has_visitor_room())

    def test_held_file_stays_local_and_passes_back_on_dismissal(self):
        self.desk.set_local_visits(True)
        guest = self.spawn()
        path = self.folder / "样本.txt"
        path.write_text("单机暂存", encoding="utf-8")
        files = self.desk.files
        with (patch.object(files, "trusted_devices", return_value={"one": None, "two": None}),
              patch.object(files, "devices", side_effect=AssertionError("local file opened LAN chooser"))):
            self.assertTrue(files.drop(guest, [path]))
            parcel = files.parcel_in_hand(guest)
            self.assertTrue(guest.rig.carrying and parcel.local_only)
            with patch("pet.QCursor.pos", return_value=QPoint(-10000, -10000)):
                start = guest.root.x()
                for _ in range(6):
                    guest.last_time -= .025
                    guest.tick()
                self.assertEqual(guest.root.x(), start)
                self.assertEqual(guest.rig.walk_phase(), 0.)
                files.take(parcel)
                guest.last_time -= .025
                guest.tick()
                self.assertNotEqual(guest.root.x(), start)
            self.assertTrue(files.drop(guest, [path]))
            parcel = files.parcel_in_hand(guest)
            files.activate(parcel)
            files.show_picker(parcel)
            self.assertIsNone(parcel.picker)
            self.desk.local_guests[guest] = 0.
            self.desk.next_local_visit = math.inf
            self.desk.local_visit_tick()
            self.assertEqual(guest.mode, "walk")
            guest.sendHome.emit()
            self.assertEqual(guest.mode, "exit")
            self.assertIs(files.parcel_in_hand(self.home), parcel)
            self.assertTrue(parcel.local_only)
            self.assertEqual(parcel.paths[0].read_text(encoding="utf-8"), "单机暂存")

    def test_visit_expiry_lets_the_guest_finish_resting(self):
        self.desk.set_local_visits(True)
        guest = self.spawn()
        self.home.start_rest()
        bench = self.home.bench
        guest.root.setX(bench.seat_x(-self.home.facing))
        guest.start_rest(bench, automatic=True)
        guest.advance_rest(.26, guest.rest_area())
        self.desk.local_guests[guest] = 0.
        self.desk.next_local_visit = math.inf

        self.desk.local_visit_tick()
        self.assertEqual(guest.mode, "rest")
        self.assertIn(guest, bench.occupants.values())
        guest.rest_until = 0.
        guest.tick()
        self.assertEqual(guest.mode, "rise")
        self.desk.local_visit_tick()
        self.assertEqual(guest.mode, "rise")
        guest.advance_rest(.26, guest.rest_area())
        self.desk.local_visit_tick()
        self.assertEqual(guest.mode, "exit")
        self.assertEqual(list(bench.occupants.values()), [self.home])

    def test_dismissed_sitter_stands_and_walks_to_edge_without_being_clipped(self):
        self.desk.set_local_visits(True)
        guest = self.spawn()
        # The default offscreen Qt display is narrow enough for the original
        # edge viewport to reach the middle. Use a wider desktop here.
        area = QRect(0, 0, 1920, 1080)
        guest.display = SimpleNamespace(availableGeometry=lambda: area)
        guest.root.setX(area.center().x() + 30)
        guest.start_rest()
        guest.advance_rest(.26, area)
        bench = guest.bench
        seated_x = guest.root.x()

        guest.sendHome.emit()
        guest.sendHome.emit()
        self.assertEqual(guest.mode, "rise")
        self.assertFalse(guest.acceptDrops())
        self.assertIn(guest, bench.occupants.values())
        self.assertEqual(guest.root.x(), seated_x)
        guest.advance_rest(.26, area)
        self.assertEqual(guest.mode, "exit")
        self.assertFalse(bench.occupants)
        for _ in range(5):
            self.assertTrue(guest.rect().contains(guest.origin.toPoint()))
            self.assertFalse(visible_region(guest.frame, guest.size()).isEmpty())
            previous_x = guest.root.x()
            guest.advance_crossing(.04)
            self.assertAlmostEqual(guest.root.x()-previous_x, guest.rig.walk_speed*.04)
        guest.root.setX(area.right() + 1 + guest.edge_span())
        guest.advance_crossing(.04)
        self.assertNotIn(guest, self.desk.local_guests)
        self.assertTrue(guest.isHidden())

    def test_available_guests_share_the_same_dance_clock(self):
        self.desk.set_local_visits(True)
        partner, other = self.spawn(), self.spawn()
        area = self.home.display.availableGeometry()
        center = area.center().x()
        for pet, x in ((self.home, center - 53), (partner, center + 53), (other, center + 215)):
            pet.root.setX(x)
        music = self.home.music = SimpleNamespace(stop_event=Event())
        self.home.dance_choice = "交替提膝"
        start = time.monotonic()
        for frame in range(80):
            now = start + frame * .04
            music.state = Rhythm(now, start, .5, True, .8, "轻快", "展开")
            for pet in (self.home, partner, other):
                self.desk.duet_tick(pet, .04, now, area)
        self.assertIs(self.desk.duet.guest, partner)
        for pet in (self.home, partner, other):
            self.assertEqual((pet.mode, pet.dance_move), ("dance", "交替提膝"))
            self.assertAlmostEqual(pet.dance_beats, self.desk.duet.beat)
        other.carry_files(True)
        self.assertEqual(other.mode, "walk")
        self.assertFalse(self.desk.duet_tick(other, .04, now, area))
