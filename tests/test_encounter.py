"""Exercise the optional room without opening real windows or camera."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMenu

from deskpet.desktop import encounter


class EncounterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="桌宠 会客室 ")))
        self.enterContext(patch.object(encounter, "ROOT", self.root))
        self.enterContext(patch.object(encounter.sys, "platform", "win32"))
        self.enterContext(patch.object(encounter.sys, "frozen", False, create=True))

    def install(self, root, name="Encounter"):
        folder = root / name
        (folder / "scene").mkdir(parents=True)
        (folder / "scene/index.html").touch()
        exe = folder / "DeskpetEncounter.exe"
        exe.touch()
        return exe

    def test_menu_requires_local_complete_windows_build(self):
        menu = QMenu()
        self.assertIsNone(encounter.add_encounter_action(menu))
        self.assertEqual(menu.actions(), [])
        exe = self.install(self.root / "dist")
        with patch.object(encounter.sys, "platform", "linux"):
            self.assertIsNone(encounter.add_encounter_action(menu))
        (exe.parent / "scene/index.html").unlink()
        self.assertIsNone(encounter.encounter_path())

    def test_source_prefers_complete_development_room_and_respects_study(self):
        with patch.object(encounter, "ROOT", self.root / "pet"):
            dist = self.root / "Deskpet-Encounter/dist"
            classic = self.install(dist)
            fresh = self.install(dist, "Encounter-Embodied")
            self.assertEqual(encounter.encounter_path(), fresh)
            index = fresh.parent / "scene/index.html"
            index.unlink()
            self.assertEqual(encounter.encounter_path(), classic)
            index.touch()
            (classic.parent / "engine").mkdir()
            (classic.parent / "engine/study-origin.txt").touch()
            self.assertEqual(encounter.encounter_path(), classic)

    def test_macos_adjacent_bundle_and_demo(self):
        root = self.root / "Applications"
        app = root / "DeskpetEncounter.app"
        binary = app / "Contents/MacOS/DeskpetEncounter"
        binary.parent.mkdir(parents=True)
        binary.touch()
        scene = app / "Contents/Resources/scene/index.html"
        scene.parent.mkdir(parents=True)
        scene.touch()
        pet = root / "Desktop Pet.app/Contents/MacOS/Desktop Pet"
        with patch.object(encounter.sys, "platform", "darwin"), patch.object(encounter.sys, "frozen", True), \
                patch.object(encounter.sys, "executable", str(pet)), \
                patch.object(encounter.QProcess, "startDetached", return_value=(True, 123)) as run:
            self.assertEqual(encounter.encounter_path(), app)
            self.assertTrue(encounter.open_encounter(demo=True))
            run.assert_called_once_with("/usr/bin/open", [str(app), "--args", "--demo"], str(root))

    def test_source_menu_and_demo_launch_detached_in_own_folder(self):
        exe = self.install(self.root / "dist")
        menu = QMenu()
        action = encounter.add_encounter_action(menu)
        self.assertEqual(action.text(), "3D 会客室")
        with patch.object(encounter.QProcess, "startDetached", return_value=(True, 100)) as run:
            action.trigger()
            run.assert_called_once_with(str(exe), [], str(exe.parent))
            self.assertTrue(encounter.open_encounter(demo=True))
            run.assert_called_with(str(exe), ["--demo"], str(exe.parent))

    def test_portable_build_uses_its_sibling_only_and_handles_launch_failure(self):
        self.install(self.root / "dist")
        app = self.root / "Portable/ArknightsDesktopPet.exe"
        with patch.object(encounter.sys, "frozen", True), patch.object(encounter.sys, "executable", str(app)):
            self.assertIsNone(encounter.encounter_path())
            exe = self.install(app.parent)
            self.assertEqual(encounter.encounter_path(), exe)
            with patch.object(encounter.QProcess, "startDetached", return_value=(False, 0)), \
                    patch.object(encounter.QMessageBox, "information") as notice:
                self.assertFalse(encounter.open_encounter())
                notice.assert_called_once()
