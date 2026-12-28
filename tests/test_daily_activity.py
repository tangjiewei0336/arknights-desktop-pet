"""Daily Sentry opt-in. No real network, system preferences or hardware probes."""
from datetime import date
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from deskpet.desktop import daily_activity as activity, sentry_transport as sentry
from deskpet.desktop.diagnostics import Diagnostics
from deskpet.network.roaming_ui import RoamingDesktop
from pet import Amiya, run_desktop
from tests.test_diagnostics import DSN, ENDPOINT, Reply


class DailyActivityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"ARKNIGHTS_PET_SENTRY_DSN": DSN}))
        self.clock = self.enterContext(patch.object(activity, "date", wraps=date))
        self.clock.today.return_value = date(2026, 12, 18)
        self.network = self.enterContext(patch.object(activity, "QNetworkAccessManager"))
        self.post = self.network.return_value.post
        self.post.return_value = Reply()
        self.manual = self.enterContext(patch("deskpet.desktop.diagnostics.QNetworkAccessManager"))
        self.profile = self.enterContext(patch("deskpet.desktop.diagnostic_report.system_profile", return_value={}))
        self.project = sentry.project_from_dsn(DSN)

    def open(self, dsn=DSN):
        settings = QSettings(str(self.root / "prefs.ini"), QSettings.IniFormat)
        service = activity.DailyActivity(self.root, settings, sentry.project_from_dsn(dsn))
        self.addCleanup(service.close)
        service.start()
        return service

    def choose(self, service, text="同意并开启"):
        dialog = service._prompt
        self.assertIsNotNone(dialog)
        next(button for button in dialog.buttons() if button.text() == text).click()
        self.assertIsNone(service._prompt)

    def payload(self, index=-1):
        request, raw = self.post.call_args_list[index].args
        header, item, body = raw.split(b"\n", 2)
        self.assertEqual(request.url().toString(), ENDPOINT)
        self.assertEqual(json.loads(item), {"type": "event", "length": len(body)-1})
        event = json.loads(body)
        uid = event.pop("event_id")
        self.assertRegex(uid, "^[0-9a-f]{32}$")
        self.assertEqual(json.loads(header), {"event_id": uid})
        self.assertEqual(event, {"message": "daily_active", "level": "info"})
        return uid

    def test_first_launch_close_declines_and_never_asks_again(self):
        service = self.open()
        self.assertFalse(service.enabled)
        self.assertFalse(service._timer.isActive())
        self.assertEqual(service._prompt.defaultButton().text(), "不同意")
        self.assertIn("来源 IP", service._prompt.informativeText())
        self.assertIn(ENDPOINT, service._prompt.informativeText())
        self.assertNotIn(self.project.public_key, service._prompt.informativeText())
        service.check_day()
        service._prompt.close()
        self.assertFalse(service.enabled)
        service.close()
        again = self.open()
        self.assertIsNone(again._prompt)
        self.assertFalse(again.enabled)
        self.network.assert_not_called()
        self.profile.assert_not_called()

    def test_desktop_entrypoint_prompts_once_and_does_not_send_pending_crash(self):
        app = Mock()
        app.platformName.return_value = "offscreen"
        desk = Mock()
        desk.settings = QSettings(str(self.root / "prefs.ini"), QSettings.IniFormat)
        directory = self.root / "ArknightsDesktopPet"
        directory.mkdir()
        with Diagnostics(directory) as previous:
            previous.set_enabled(True)
            previous.capture("fatal", ValueError, None)
        self.profile.reset_mock()

        def first_run():
            self.assertFalse(desk.diagnostics.enabled)
            self.assertTrue(desk.diagnostics.has_error)
            self.network.assert_not_called()
            self.choose(desk.activity)
            self.post.return_value.finished.emit()
            return 0

        with (patch("pet.QStandardPaths") as paths, patch("pet.Amiya"),
              patch("deskpet.desktop.resource_import.imports") as imports,
              patch("deskpet.desktop.rehearsal.Rehearsal") as rehearsal,
              patch("deskpet.network.roaming_ui.RoamingDesktop", return_value=desk)):
            paths.writableLocation.return_value = str(self.root)
            app.exec.side_effect = first_run
            self.assertEqual(run_desktop(app), 0)
            imports.return_value.start_watching.assert_called_once_with()
            rehearsal.assert_called_once_with(desk)
            self.assertFalse(desk.activity._timer.isActive())
            app.exec.side_effect = None
            app.exec.return_value = 0
            self.assertEqual(run_desktop(app), 0)
            self.assertEqual(app.exec.call_count, 2)
        self.post.assert_called_once()
        self.payload()
        self.assertIsNotNone(json.loads(previous.path.read_text())["pending"])
        self.manual.assert_not_called()
        self.profile.assert_not_called()

    def test_no_valid_dsn_no_network_or_prompt_and_no_grant_in_advance(self):
        for dsn in ("", "http://example.invalid"):
            service = self.open(dsn)
            service.set_enabled(True)
            self.assertFalse(service.enabled)
            self.assertIsNone(service._prompt)
            self.assertFalse(service.path.exists())
            service.close()
        self.assertIsNotNone(self.open()._prompt)
        self.network.assert_not_called()

    def test_grant_posts_only_daily_event_and_deduplicates_across_restart_and_toggle(self):
        service = self.open()
        self.network.assert_not_called()
        self.choose(service)
        self.assertTrue(service.enabled)
        self.assertTrue(service._timer.isActive())
        self.payload()
        self.assertEqual(json.loads(service.path.read_text()), {"allowed": True, "day": "2026-12-18"})
        self.assertEqual(service.settings.value(activity.CHOICE), ENDPOINT)
        self.assertNotIn(self.project.public_key, (self.root / "prefs.ini").read_text())
        self.assertFalse((self.root / "diagnostics-v1.json").exists())
        self.post.return_value.finished.emit()
        service._timer.timeout.emit()
        service.set_enabled(False)
        service.set_enabled(True)
        service.close()
        restarted = self.open()
        self.assertIsNone(restarted._prompt)
        self.assertTrue(restarted.enabled)
        self.post.assert_called_once()
        self.manual.assert_not_called()
        self.profile.assert_not_called()

    def test_midnight_sleep_clock_rollback_and_missed_days(self):
        service = self.open()
        self.choose(service)
        self.post.return_value.finished.emit()
        for day in (19, 19, 18, 19, 24, 24):
            self.clock.today.return_value = date(2026, 12, day)
            self.post.return_value = Reply()
            service._timer.timeout.emit()
            self.post.return_value.finished.emit()
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(len({self.payload(i) for i in range(3)}), 3)
        service.close()
        self.clock.today.return_value = date(2026, 12, 25)
        self.open()
        self.assertEqual(self.post.call_count, 4)

    def test_project_change_requires_consent_and_does_not_reset_date(self):
        service = self.open()
        self.choose(service)
        service.close()
        other = self.open(DSN + "1")
        self.assertFalse(other.enabled)
        self.assertIn("/421/envelope/", other._prompt.informativeText())
        self.choose(other)
        self.post.assert_called_once()
        self.clock.today.return_value = date(2026, 12, 19)
        other.check_day()
        self.assertEqual(self.post.call_count, 2)
        self.assertIn("/421/envelope/", self.post.call_args.args[0].url().toString())

    def test_previously_enabled_can_be_revoked_without_dsn(self):
        service = self.open()
        self.choose(service)
        service.close()
        unconfigured = self.open("")
        self.assertFalse(unconfigured._timer.isActive())
        self.clock.today.return_value = date(2026, 12, 19)
        unconfigured.check_day()
        unconfigured.set_enabled(False)
        unconfigured.close()
        self.assertFalse(self.open().enabled)
        self.post.assert_called_once()

    def test_synchronous_exception_and_http_failure_do_not_retry(self):
        service = self.open()
        self.post.side_effect = OSError("private message")
        self.choose(service)
        self.assertNotIn("private message", service.status)
        self.post.side_effect = None
        service.check_day()
        service.close()
        restarted = self.open()
        self.post.assert_called_once()
        self.clock.today.return_value = date(2026, 12, 19)
        restarted.check_day()
        self.post.return_value.attribute.return_value = 503
        self.post.return_value.finished.emit()
        self.assertIn("不再重试", restarted.status)
        restarted.check_day()
        self.assertEqual(self.post.call_count, 2)

    def test_invalid_state_or_failed_day_reservation_never_posts(self):
        service = self.open()
        with patch.object(service, "_write_marker", side_effect=[True, OSError("disk")]):
            self.choose(service)
        self.assertIn("未发送", service.status)
        service.close()
        for raw in (b"{", b'{"allowed":1,"day":""}', b'{"allowed":true,"day":"invalid"}', b"x"*257):
            service.path.write_bytes(raw)
            bad = self.open()
            self.assertFalse(bad.enabled)
            self.assertIsNone(bad._prompt)
            bad.close()
        self.network.assert_not_called()

    def test_failed_consent_write_never_sends(self):
        service = self.open()
        with patch.object(service, "_write_choice", return_value=False):
            self.choose(service)
        self.assertFalse(service.enabled)
        self.assertFalse(json.loads(service.path.read_text())["allowed"])
        self.network.assert_not_called()

    def test_each_store_can_veto_on_its_own_and_double_failure_has_retry(self):
        service = self.open()
        self.choose(service)
        for target in ("_write_choice", "_write_marker"):
            with patch.object(service, target, return_value=False):
                service.set_enabled(False)
            service.close()
            service = self.open()
            self.assertFalse(service.enabled)
            self.assertIsNone(service._prompt)
            service.set_enabled(True)
        with (patch.object(service, "_write_choice", return_value=False),
              patch.object(service, "_write_marker", return_value=False)):
            service.set_enabled(False)
        self.assertTrue(service.retry_disable)
        self.assertFalse(service.enabled)
        self.assertFalse(service._timer.isActive())
        self.assertIn("未保存", service.status)
        service.set_enabled(False)
        self.assertFalse(service.retry_disable)
        service.close()
        self.clock.today.return_value = date(2026, 12, 19)
        self.assertFalse(self.open().enabled)
        self.post.assert_called_once()

    def test_revoke_aborts_and_ignores_late_completion(self):
        service = self.open()
        old = self.post.return_value
        old.abort.side_effect = old.finished.emit
        self.choose(service)
        service.set_enabled(False)
        old.abort.assert_called_once()
        self.assertFalse(service._timer.isActive())
        self.clock.today.return_value = date(2026, 12, 19)
        service.check_day()
        self.post.assert_called_once()
        self.post.return_value = Reply()
        service.set_enabled(True)
        old.finished.emit()
        self.assertIs(service._reply, self.post.return_value)
        self.assertEqual(self.post.call_count, 2)

    def test_reentrant_disable_during_post_does_not_keep_a_reply(self):
        service = self.open()
        delayed = Reply()

        def revoke(*args):
            service.set_enabled(False)
            service.set_enabled(True)
            return delayed

        self.post.side_effect = revoke
        self.choose(service)
        delayed.abort.assert_called_once()
        self.assertIsNone(service._reply)
        self.post.assert_called_once()

    def test_actual_settings_and_diagnostics_are_independent(self):
        service = self.open()
        self.choose(service, "不同意")
        with patch("pet.QSettings", return_value=service.settings):
            pet = Amiya(size=60)
            desk = RoamingDesktop(pet, identity_directory=self.root / "identity")
        self.addCleanup(desk.close)
        desk.activity = service
        diag = Diagnostics(self.root)
        self.addCleanup(diag.close)
        diag.attach(desk)
        dialog = pet.show_settings()
        dialog.tabs.setCurrentIndex(dialog.tabs.count()-1)
        self.assertFalse(dialog.activity_switch.isChecked())
        dialog.activity_switch.click()
        self.assertTrue(service.enabled)
        self.assertFalse(diag.enabled)
        self.profile.assert_not_called()
        dialog.diagnostic_switch.click()
        diag.capture("main", ValueError, None)
        self.manual.assert_not_called()
        preview = diag.preview(True)
        self.assertIn("exception", json.loads(preview.body))
        dialog.activity_switch.click()
        self.assertFalse(service.enabled)
        self.assertTrue(diag.enabled)
        self.assertTrue(diag.has_error)
        self.manual.assert_not_called()
        self.post.assert_called_once()
        self.payload()
        dialog.diagnostic_switch.click()
        self.assertFalse(diag.send(preview))
        self.manual.assert_not_called()
