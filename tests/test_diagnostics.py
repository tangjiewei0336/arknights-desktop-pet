"""Offline privacy boundary, lifecycle, UI and actual frame-counter tests."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QPlainTextEdit, QPushButton

from deskpet.desktop import diagnostic_report as report
from deskpet.desktop.diagnostics import Diagnostics
from deskpet.desktop import sentry_transport as sentry
from deskpet.desktop.frame_rate import FrameTimer, log_render_error
from deskpet.network.roaming_ui import RoamingDesktop
from pet import Amiya


SECRET = "PrivacyCanary_8AD /Users/Someone/private.txt 192.0.2.1 person@example.invalid"
# Reserved .invalid test domain, placeholder public key, no project or network.
DSN = "https://" + "0"*32 + "@ingest.example.invalid/42"
ENDPOINT = "https://ingest.example.invalid/api/42/envelope/"


class Reply(QObject):
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.abort = Mock()
        self.manager = Mock()
        self.error = Mock(return_value=QNetworkReply.NoError)
        self.attribute = Mock(return_value=204)


class Actor:
    mode = "walk"
    gpu_display = None
    fullscreen_hidden = False
    rendered_frame_count = 0
    owner = SECRET
    timer = SimpleNamespace(isActive=lambda: True)

    def isVisible(self):
        return True

    def isMinimized(self):
        return False


class DiagnosticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"ARKNIGHTS_PET_SENTRY_DSN": ""}))
        self.hardware = self.enterContext(patch.object(report, "_hardware", return_value=(SECRET, SECRET)))
        self.network = self.enterContext(patch("deskpet.desktop.diagnostics.QNetworkAccessManager"))
        self.reply = Reply()
        self.post = self.network.return_value.post
        self.post.return_value = self.reply
        self.main = self.enterContext(patch("sys.excepthook"))
        self.thread = self.enterContext(patch("threading.excepthook"))
        self.diag = self.open()
        self.desk = SimpleNamespace(home=Actor(), visitor_pets=[], leaving=[], frame_rate=60)

    def open(self):
        service = Diagnostics(self.folder)
        self.addCleanup(service.close)
        return service

    def enable(self):
        self.diag.attach(self.desk)
        self.diag.set_enabled(True)

    def configure(self):
        self.diag.project = sentry.project_from_dsn(DSN)
        self.assertIsNotNone(self.diag.project)

    def sent_event(self):
        request, envelope = self.post.call_args.args
        header, item, payload = envelope.split(b"\n", 2)
        body = payload[:-1]
        self.assertTrue(payload.endswith(b"\n"))
        event = json.loads(body)
        self.assertRegex(event["event_id"], r"^[a-f0-9]{32}$")
        self.assertEqual(json.loads(header), {"event_id": event["event_id"]})
        self.assertEqual(json.loads(item), {"type": "event", "length": len(body)})
        self.assertEqual(request.url().toString(), ENDPOINT)
        self.assertEqual(bytes(request.rawHeader("Content-Type")), b"application/x-sentry-envelope")
        self.assertEqual(bytes(request.rawHeader("X-Sentry-Auth")), b"Sentry sentry_version=7, sentry_key=" + b"0"*32)
        self.assertEqual({bytes(h).lower() for h in request.rawHeaderList()},
                         {b"x-sentry-auth", b"content-type", b"user-agent"})
        self.assertNotIn(b"0"*32, envelope)
        self.assertNotIn(SECRET.encode(), envelope)
        return event, body

    def test_default_has_no_probes_hooks_storage_timer_or_transport_even_with_endpoint(self):
        with patch.dict(os.environ, {"ARKNIGHTS_PET_SENTRY_DSN": DSN}):
            diag = self.open()
        diag.attach(self.desk)
        diag.set_enabled("false")
        diag.capture("main", ValueError, None)
        diag.sample()
        self.assertIsNone(diag.preview(False))
        self.assertFalse(diag.timer.isActive())
        self.assertFalse(diag.path.exists())
        self.assertIs(sys.excepthook, self.main)
        self.assertIs(threading.excepthook, self.thread)
        self.hardware.assert_not_called()
        self.network.assert_not_called()

    def test_opt_in_scrubs_real_stack_and_restarts_with_only_latest_error(self):
        self.enable()
        diag = self.diag
        diag.capture("main", TimeoutError, None)
        try:
            FrameTimer.set_frame_rate(None, SECRET)
        except ValueError:
            sys.excepthook(*sys.exc_info())
        self.main.assert_called_once()
        before = diag.preview(True)
        self.assertFalse(diag.send(before))
        self.network.assert_not_called()
        self.assertNotIn(SECRET, diag.path.read_text())
        data = json.loads(diag.path.read_text())["pending"]
        self.assertEqual(set(data), {"schema", "system", "fps", "error"})
        self.assertNotIn("model", data["system"])
        self.assertNotIn("cpu", data["system"])
        self.assertEqual(data["error"]["type"], "ValueError")
        self.assertEqual([f["module"] for f in data["error"]["frames"]], ["frames"])
        self.assertGreater(data["error"]["frames"][0]["line"], 0)
        diag.close()
        self.assertIs(sys.excepthook, self.main)
        self.assertIs(threading.excepthook, self.thread)
        reopened = self.open()
        self.assertFalse(reopened.enabled)
        self.assertFalse(reopened.timer.isActive())
        previous = reopened.preview(True)
        self.assertFalse(reopened.send(previous))
        self.assertEqual(json.loads(previous.body)["exception"], json.loads(before.body)["exception"])
        self.assertNotEqual(json.loads(previous.body)["event_id"], json.loads(before.body)["event_id"])
        reopened.clear()
        self.assertIsNone(reopened.preview(False))
        self.assertFalse(reopened.timer.isActive())
        self.assertNotIn("ValueError", reopened.path.read_text())
        self.assertFalse(self.open().enabled)

    def test_worker_exception_custom_class_and_thread_name_never_serialized(self):
        self.enable()
        custom = type(SECRET, (ValueError,), {"__str__": lambda self: 1 / 0})

        def crash():
            raise custom(SECRET)

        thread = threading.Thread(target=crash, name=SECRET)
        thread.start()
        thread.join(3)
        self.thread.assert_called_once()
        body = self.diag.preview(True).body
        self.assertNotIn(SECRET.encode(), body)
        event = json.loads(body)
        self.assertEqual(event["exception"], {"values": [{"type": "other"}]})
        self.assertEqual(event["extra"]["source"], "thread")

    def test_spoofed_filename_and_globals_do_not_identify_app_code(self):
        import pet
        self.enable()
        for namespace in (dict(vars(pet)), vars(pet)):
            try:
                exec(compile("raise KeyError('private')", pet.__file__, "exec"), namespace)
            except KeyError as error:
                self.diag.capture("main", type(error), error.__traceback__)
            self.assertNotIn("stacktrace", json.loads(self.diag.preview(True).body)["exception"]["values"][0])

    def test_startup_unwind_and_failed_storage_do_not_mask_exceptions(self):
        diag = self.diag
        self.assertFalse(diag.enabled)
        self.hardware.assert_not_called()
        with self.assertRaises(ValueError), diag:
            diag.set_enabled(True)
            raise ValueError(SECRET)
        self.assertIs(sys.excepthook, self.main)
        diag = self.open()
        event = json.loads(diag.preview(True).body)
        self.assertEqual(event["level"], "fatal")
        self.assertEqual(event["exception"]["values"], [{"type": "ValueError"}])
        diag.clear()
        diag.set_enabled(True)
        with patch.object(diag, "_save", side_effect=OSError(SECRET)):
            sys.excepthook(RuntimeError, RuntimeError(SECRET), None)
        self.main.assert_called_once()
        self.assertNotIn(SECRET, diag.status)
        other = Mock()
        with patch("sys.excepthook", other):
            diag.close()
            self.assertIs(sys.excepthook, other)

    def test_hardware_normalization_only_outputs_known_classes(self):
        for model, cpu, family in (
                ("Mac14,2", "Apple M2 Pro", "Apple M2"),
                ("XPS 13 9310", "11th Gen Intel(R) Core(TM) i7-1165G7 @ 2.80GHz", "Intel Core i7"),
                ("Surface Laptop 4", "AMD Ryzen 7 5700U with Radeon Graphics", "AMD Ryzen 7")):
            self.hardware.return_value = model, cpu
            profile = report.system_profile()
            self.assertEqual(profile["cpu"], family)
            self.assertEqual(profile["model"], model)
        self.hardware.return_value = "Mac14,2" + SECRET, "Apple M4 " + SECRET
        profile = report.system_profile()
        self.assertNotIn("model", profile)
        self.assertNotIn("cpu", profile)
        self.hardware.side_effect = OSError(SECRET)
        self.assertNotIn(SECRET, str(report.system_profile()))

    def test_main_failure_samples_immediately_but_threads_use_last_snapshot(self):
        self.enable()
        self.desk.home.mode = "pair"
        self.diag.capture("render", RuntimeError, None)
        self.desk.home.mode = "rest"
        thread = threading.Thread(target=self.diag.capture, args=("thread", IndexError, None))
        thread.start()
        thread.join(3)
        last = json.loads(self.diag.preview(True).body)["extra"]["scenes"][-1]
        self.assertEqual((last["event"], last["interacting"], last["resting"]), ("failure", 1, 0))

    def test_stable_visible_actors_only_grouped_by_population_and_limit(self):
        diag, desk = self.diag, self.desk
        a, b, hidden = desk.home, Actor(), Actor()
        hidden.fullscreen_hidden = True
        desk.visitor_pets = [hidden]
        with patch("deskpet.desktop.diagnostics.perf_counter") as clock:
            clock.return_value = 0
            self.enable()

            def step(now, first, second=0):
                clock.return_value = now
                a.rendered_frame_count += first
                b.rendered_frame_count += second
                diag.sample()

            step(1, 60)
            step(2, 40)
            desk.visitor_pets.append(b)
            desk.leaving = [b]  # Must not double count an actor in transition.
            step(3, 60, 5)
            step(4, 50, 30)
            desk.frame_rate = 30
            step(5, 60, 30)
            step(6, 20, 30)
            step(10, 2, 2)  # sleep
            step(11, -3, 6)  # counter reset
            desk.visitor_pets = [Actor()]
            desk.leaving = []
            step(12, 25)
        summary = json.loads(diag.preview(False).body)["extra"]
        self.assertEqual(summary["fps"], [
            {"visible": 1, "limit": 60, "mean": 50, "minimum": 40},
            {"visible": 2, "limit": 30, "mean": 25, "minimum": 25},
            {"visible": 2, "limit": 60, "mean": 40, "minimum": 40},
        ])
        self.assertNotIn("error", summary)
        self.assertFalse(diag.path.exists())
        diag.clear()
        self.assertEqual(json.loads(diag.preview(False).body)["extra"]["fps"], [])

    def test_bounded_scene_independent_of_unmodified_private_local_log_and_throttle(self):
        self.enable()
        actor = self.desk.home
        actor.desktop = self.desk
        actor.gpu_display = SimpleNamespace(available=True, backend=SECRET)
        for index in range(25):
            actor.mode = SECRET if index % 2 else "rest"
            self.diag.sample("gpu")
        actor.rig = SimpleNamespace(name=SECRET, outfit=SECRET)
        actor._next_render_log = 0
        failure = ValueError(SECRET)
        with patch("deskpet.desktop.frame_rate._render_log") as logger:
            Amiya.recover_frame(actor, "draw", failure, 1)
            Amiya.recover_frame(actor, "worker", failure, 1)
            logger.return_value.error.assert_called_once_with(
                "%s %s %s %s %s: %s", SECRET, SECRET, "rest", SECRET, "draw", failure, exc_info=failure)
            log_render_error(actor, "wheelchair", failure)
        self.assertNotIn("wheelchair", [s["event"] for s in self.diag._scenes])
        self.diag.capture("main", RuntimeError, None)
        body = self.diag.preview(True).body
        self.assertNotIn(SECRET.encode(), body)
        scenes = json.loads(body)["extra"]["scenes"]
        self.assertEqual(len(scenes), report.MAX_SCENES)
        self.assertIn("worker", [s["event"] for s in scenes])
        self.assertEqual(scenes[-1]["resting"], 1)

    def test_effect_failures_keep_specifics_in_local_log_only(self):
        from deskpet.desktop import easter_eggs

        self.enable()
        pet = self.desk.home
        pet.desktop = self.desk
        pet.rig = SimpleNamespace(outfit=SECRET)
        pet.display = object()
        pet.control = SimpleNamespace(active=False)
        self.desk.cup = self.desk.stool_race = None
        eggs = SimpleNamespace(desktop=self.desk, current=None, available=lambda _: True,
                               splash=(pet, pet.rig, pet.display, "A"))
        error = ValueError(SECRET)
        with (patch.object(easter_eggs, "uses_seat", return_value=False),
              patch.object(easter_eggs, "SOUL_SHADOWS", {SECRET: SECRET}),
              patch.object(easter_eggs, "FlowingShape", side_effect=error),
              patch.object(easter_eggs, "SoulShadow", side_effect=error),
              patch.object(easter_eggs, "log_render_error") as local):
            easter_eggs.EasterEggs._landed(eggs, pet)
            local.assert_called_once_with(pet, "flowing_shape", error)
            self.diag.sample()
            easter_eggs.EasterEggs.flipped(eggs, pet)
            local.assert_called_with(pet, "soul_shadow", error)
        self.diag.capture("main", RuntimeError, None)
        body = self.diag.preview(True).body
        self.assertNotIn(SECRET.encode(), body)
        self.assertEqual([s["event"] for s in json.loads(body)["extra"]["scenes"]],
                         ["start", "effect", "scene", "effect", "failure"])

    def test_untrusted_reports_rejected_before_restore_or_preview(self):
        self.enable()
        self.diag.capture("main", KeyError, None)
        valid = json.loads(self.diag.path.read_text())["pending"]
        self.diag.close()
        self.hardware.reset_mock()
        for section, key, value in (
                (None, "schema", True), (None, "owner", SECRET), ("system", "model", SECRET),
                ("system", "qt", "6.11.0+username"), ("error", "message", SECRET),
                ("error", "type", SECRET), ("error", "frames", [{"module": "pet", "line": True}]),
                ("error", "frames", [{"module": "pet", "line": 1, "extra": SECRET}]),
                ("error", "frames", [{"module": "../pet", "line": 1}]),
                ("error", "scenes", valid["error"]["scenes"] * 20),
                (None, "fps", [{"visible": 1, "limit": 60, "mean": 4.5, "minimum": 2}])):
            with self.subTest(key=key):
                data = deepcopy(valid)
                (data[section] if section else data)[key] = value
                with self.assertRaises(ValueError):
                    sentry.event_bytes(data)
                self.diag.path.write_text(json.dumps({"enabled": True, "pending": data}))
                diag = self.open()
                self.assertFalse(diag.enabled)
                self.assertIsNone(diag.preview(True))
        for raw in (b"{", b"x"*16385, b'{"enabled":1,"pending":null}', b"\xff"):
            self.diag.path.write_bytes(raw)
            self.assertFalse(self.open().enabled)
        self.hardware.assert_not_called()
        self.network.assert_not_called()

    def test_fps_and_scene_rows_must_be_internally_consistent(self):
        self.enable()
        self.diag.capture("main", ValueError, None)
        item = json.loads(self.diag.path.read_text())["pending"]
        row = {"visible": 2, "limit": 60, "mean": 40, "minimum": 35}
        item["fps"] = [row, row]
        self.assertFalse(report.valid(item))
        item["fps"] = [dict(row, minimum=55)]
        self.assertFalse(report.valid(item))
        item["fps"] = [row]
        self.assertTrue(report.valid(item))
        item["error"]["scenes"][0].update(resting=1, interacting=1)
        self.assertFalse(report.valid(item))

    def test_malformed_endpoint_or_changed_target_cannot_reuse_open_preview(self):
        self.enable()
        snap = self.diag.preview(False)
        self.configure()
        self.assertFalse(self.diag.send(snap))
        snap = self.diag.preview(False)
        self.diag.project = sentry.project_from_dsn(DSN.replace("0"*32, "1"*32))
        self.assertFalse(self.diag.send(snap))
        self.network.assert_not_called()

    def test_endpoint_restrictions(self):
        self.assertEqual(sentry.project_from_dsn(DSN).endpoint, ENDPOINT)
        for url in ("", "https://example.invalid", DSN.replace("https:", "http:"),
                    DSN.replace("ingest.example.invalid", "127.0.0.1"), DSN.replace("@", ":secret@"),
                    DSN.replace("@", "@one.invalid@"), DSN.replace("/42", ":443/42"),
                    DSN + "?id=123", DSN + "#x", DSN + "/../private", DSN + "%2f", DSN + "\n"):
            self.assertIsNone(sentry.project_from_dsn(url))

    def test_one_shot_frozen_preview_no_redirects_cookies_or_background_retry(self):
        self.enable()
        diag = self.diag
        self.configure()
        first = diag.preview(False)
        diag.dismiss_preview()
        self.assertFalse(diag.send(first))
        snap = diag.preview(False)
        diag.capture("main", ValueError, None)
        self.network.assert_not_called()
        self.assertTrue(diag.send(snap))
        request = self.post.call_args.args[0]
        event, body = self.sent_event()
        self.assertEqual(body, snap.body)
        self.assertEqual(set(event), {"event_id", "platform", "level", "message", "extra"})
        self.assertEqual(event["message"], "desktop_fps")
        self.assertEqual(set(event["extra"]), {"schema", "system", "fps"})
        attr = QNetworkRequest.Attribute
        self.assertEqual(request.attribute(attr.RedirectPolicyAttribute), QNetworkRequest.ManualRedirectPolicy)
        for key in (attr.CookieLoadControlAttribute, attr.CookieSaveControlAttribute, attr.AuthenticationReuseAttribute):
            self.assertEqual(request.attribute(key), QNetworkRequest.Manual)
        self.reply.attribute.return_value = 302
        self.reply.finished.emit()
        self.assertIn("失败", diag.status)
        self.assertFalse(diag.send(snap))
        self.post.assert_called_once()
        self.assertTrue(diag.has_error)

    def test_stale_errors_success_race_and_revocation_abort(self):
        self.enable()
        diag = self.diag
        self.configure()
        diag.capture("main", ValueError, None)
        old = diag.preview(True)
        diag.capture("main", TypeError, None)
        self.assertFalse(diag.send(old))
        self.assertTrue(diag.send(diag.preview(True)))
        diag.capture("main", IndexError, None)
        self.reply.finished.emit()
        self.assertTrue(diag.has_error)
        self.assertTrue(diag.send(diag.preview(True)))
        self.reply.finished.emit()
        self.assertFalse(diag.has_error)
        self.assertIsNone(json.loads(diag.path.read_text())["pending"])
        self.assertTrue(diag.send(diag.preview(False)))
        diag.set_enabled(False)
        self.reply.abort.assert_called_once()
        self.main.assert_not_called()
        self.assertFalse(diag.sending)
        self.assertFalse(diag.send(old))

    def test_actual_settings_switch_review_render_recovery_and_clear(self):
        settings = QSettings(str(self.folder / "prefs.ini"), QSettings.IniFormat)
        with patch("pet.QSettings", return_value=settings):
            home = Amiya(size=60)
            desk = RoamingDesktop(home, identity_directory=self.folder / "identity")
        self.addCleanup(desk.close)
        home.show()
        self.diag.attach(desk)
        dialog = home.show_settings()
        dialog.tabs.setCurrentIndex(dialog.tabs.count()-1)
        self.assertFalse(dialog.diagnostic_switch.isChecked())
        dialog.diagnostic_switch.click()
        with patch("deskpet.desktop.frame_rate._render_log"):
            home.timer.finish_frame(Mock(side_effect=RuntimeError(SECRET)), Mock())
        dialog.refresh()
        self.assertTrue(dialog.error_report.isEnabled())
        observed = []

        def review(window):
            body = window.findChild(QPlainTextEdit)
            send = next(b for b in window.findChildren(QPushButton) if b.text() == "发送本次预览")
            check = window.findChild(QCheckBox)
            observed.append((body.isReadOnly(), json.loads(body.toPlainText()), send.isEnabled(), check.isEnabled()))
            return QDialog.Rejected

        with patch.object(QDialog, "exec", review):
            dialog.error_report.click()
        readonly, data, sendable, confirm = observed[0]
        self.assertEqual((readonly, sendable, confirm), (True, False, False))
        self.assertEqual(data["extra"]["source"], "render")
        frames = data["exception"]["values"][0]["stacktrace"]["frames"]
        self.assertIn("frames", [f["module"] for f in frames])
        self.assertNotIn(SECRET, str(data))
        self.network.assert_not_called()
        self.configure()
        reviewed = []

        def approve(window):
            check = window.findChild(QCheckBox)
            send = next(b for b in window.findChildren(QPushButton) if b.text() == "发送本次预览")
            before = send.isEnabled()
            check.click()
            reviewed.append((before, send.isEnabled(), window.findChild(QPlainTextEdit).toPlainText()))
            return QDialog.Accepted

        with patch.object(QDialog, "exec", approve):
            dialog.performance_report.click()
        self.assertEqual(reviewed, [(False, True, self.sent_event()[1].decode("ascii"))])
        self.reply.finished.emit()
        dialog.refresh()
        dialog.clear_reports.click()
        self.assertFalse(dialog.error_report.isEnabled())
        with patch.object(self.diag, "_save", return_value=False):
            dialog.diagnostic_switch.click()
        self.assertFalse(self.diag.enabled)
        self.assertFalse(dialog.performance_report.isEnabled())
        self.assertEqual(dialog.clear_reports.text(), "重试清理")
        self.assertTrue(dialog.clear_reports.isEnabled())
        self.assertIn("失败", dialog.diagnostic_status.text())
        dialog.clear_reports.click()
        self.assertFalse(self.diag.cleanup_failed)
        self.assertFalse(dialog.clear_reports.isEnabled())

    def test_final_error_envelope_contains_only_allowlisted_event_fields(self):
        self.hardware.return_value = "Mac14,2", "Apple M2 Pro"
        self.configure()
        with patch("deskpet.desktop.diagnostics.perf_counter") as clock:
            clock.return_value = 0.
            self.enable()
            clock.return_value = 1.
            self.desk.home.rendered_frame_count = 54
            self.diag.sample()
        try:
            FrameTimer.set_frame_rate(None, SECRET)
        except ValueError:
            sys.excepthook(*sys.exc_info())
        snap = self.diag.preview(True)
        self.network.assert_not_called()
        self.assertTrue(self.diag.send(snap))
        event, body = self.sent_event()
        self.assertEqual(body, snap.body)
        self.assertEqual(set(event), {"event_id", "platform", "level", "exception", "extra"})
        self.assertEqual((event["level"], event["platform"]), ("error", "python"))
        fault = event["exception"]["values"][0]
        line = fault["stacktrace"]["frames"][0]["lineno"]
        self.assertEqual(event["exception"], {"values": [{"type": "ValueError", "stacktrace": {
            "frames": [{"module": "frames", "lineno": line}]}}]})
        self.assertGreater(line, 0)
        extra = event["extra"]
        self.assertEqual(set(extra), {"schema", "system", "fps", "source", "scenes"})
        self.assertEqual(extra["system"]["release"], (report.ROOT / "packaging/VERSION").read_text().strip())
        self.assertEqual(extra["system"]["model"], "Mac14,2")
        self.assertEqual(extra["system"]["cpu"], "Apple M2")
        self.assertLessEqual(extra["system"].keys(), report.SYSTEM_FIELDS.keys())
        self.assertEqual(extra["fps"], [{"visible": 1, "limit": 60, "mean": 54, "minimum": 54}])
        self.assertEqual(extra["source"], "main")
        for scene in extra["scenes"]:
            self.assertEqual(set(scene), {"event", "limit", "visible", "gpu", "resting", "interacting"})
        for key in (b'"user"', b'"server_name"', b'"contexts"', b'"breadcrumbs"', b'"request"',
                    b'"trace"', b'"transaction"', b'"attachments"', b'"vars"', b'"filename"',
                    b'"abs_path"', b'"sdk"', b'"modules"', b'"message"', b'"timestamp"', b'"logentry"'):
            self.assertNotIn(key, body)

    def test_failed_revocation_is_off_even_on_restart_and_allows_retry(self):
        self.enable()
        diag = self.diag
        diag.capture("main", RuntimeError, None)
        original = diag.path.read_bytes()
        self.assertNotIn(b'"enabled"', original)
        with patch("deskpet.desktop.diagnostics.QSaveFile") as file:
            file.return_value.commit.return_value = False
            file.return_value.write.side_effect = len
            diag.set_enabled(False)
            file.return_value.commit.assert_called_once()
        self.assertFalse(diag.enabled)
        self.assertFalse(diag.timer.isActive())
        self.assertTrue(diag.cleanup_failed)
        self.assertIn("清理失败", diag.status)
        self.assertNotIn("已清空", diag.status)
        self.assertEqual(diag.path.read_bytes(), original)
        self.hardware.reset_mock()
        after = self.open()
        self.assertFalse(after.enabled)
        self.assertTrue(after.has_error)
        self.assertIs(sys.excepthook, self.main)
        self.assertIs(threading.excepthook, self.thread)
        self.hardware.assert_not_called()
        self.assertFalse(after.send(after.preview(True)))
        with patch.object(after, "_save", side_effect=OSError(SECRET)):
            after.clear()
        self.assertTrue(after.cleanup_failed)
        self.assertNotIn(SECRET, after.status)
        after.clear()
        self.assertFalse(after.cleanup_failed)
        self.assertEqual(json.loads(after.path.read_text()), {"pending": None})
        self.assertFalse(self.open().has_error)
        self.network.assert_not_called()

    def test_legacy_consent_cannot_start_a_new_session(self):
        self.diag.path.write_text('{"enabled":true,"pending":null}')
        diag = self.open()
        diag.attach(self.desk)
        self.assertFalse(diag.enabled)
        self.assertFalse(diag.timer.isActive())
        self.hardware.assert_not_called()
        self.assertIs(sys.excepthook, self.main)

    def test_delayed_old_exception_callbacks_cannot_cross_revoke_or_clear(self):
        self.enable()
        args = SimpleNamespace(exc_type=RuntimeError, exc_traceback=None)
        for action in ("revoke", "clear"):
            with self.subTest(action=action):
                main, thread = sys.excepthook, threading.excepthook
                if action == "revoke":
                    self.diag.set_enabled(False)
                    self.diag.set_enabled(True)
                else:
                    self.diag.clear()
                main(ValueError, ValueError(SECRET), None)
                worker = threading.Thread(target=thread, args=(args,))
                worker.start()
                worker.join(3)
                self.assertFalse(worker.is_alive())
                self.assertFalse(self.diag.has_error)
                self.assertIsNone(json.loads(self.diag.path.read_text())["pending"])
        self.assertEqual(self.main.call_count, 2)
        self.assertEqual(self.thread.call_count, 2)
        sys.excepthook(TypeError, TypeError(SECRET), None)
        self.assertTrue(self.diag.has_error)

    def test_identical_recurrence_invalidates_preview_and_survives_acknowledgement(self):
        self.enable()
        self.configure()
        diag = self.diag
        diag.capture("main", RuntimeError, None)
        snap = diag.preview(True)
        original = diag.path.read_bytes()
        diag.capture("main", RuntimeError, None)
        self.assertFalse(diag.send(snap))
        self.assertTrue(diag.send(diag.preview(True)))
        diag.capture("main", RuntimeError, None)
        self.reply.finished.emit()
        self.assertTrue(diag.has_error)
        self.assertEqual(diag.path.read_bytes(), original)
        diag.close()
        self.assertTrue(self.open().has_error)

    def test_fatal_survives_recoverable_and_thread_errors_and_an_older_ack(self):
        self.enable()
        self.configure()
        diag = self.diag
        diag.capture("render", KeyError, None)
        self.assertTrue(diag.send(diag.preview(True)))
        diag.capture("fatal", RuntimeError, None)
        saved = diag.path.read_bytes()
        for source in ("thread", "main", "render"):
            diag.capture(source, IndexError, None)
        self.reply.finished.emit()
        self.assertEqual(diag.path.read_bytes(), saved)
        self.assertEqual(json.loads(diag.preview(True).body)["level"], "fatal")
        diag.close()
        reopened = self.open()
        reopened.set_enabled(True)
        reopened.capture("render", ValueError, None)
        self.assertEqual(json.loads(reopened.preview(True).body)["level"], "fatal")

    def test_late_abort_and_finished_callbacks_cannot_clear_new_request(self):
        self.enable()
        self.configure()
        diag = self.diag
        diag.capture("main", KeyError, None)
        self.assertTrue(diag.send(diag.preview(True)))
        self.reply.abort.side_effect = self.reply.finished.emit
        diag.set_enabled(False)
        self.assertFalse(diag.sending)
        diag.set_enabled(True)
        diag.capture("main", RuntimeError, None)
        new = self.post.return_value = Reply()
        self.assertTrue(diag.send(diag.preview(True)))
        self.reply.finished.emit()
        self.assertTrue(diag.sending)
        self.assertTrue(diag.has_error)
        new.finished.emit()
        self.assertFalse(diag.sending)
        self.assertFalse(diag.has_error)
        self.main.assert_not_called()

    def test_transport_failure_retains_pending_and_never_retries_or_exposes_error(self):
        self.enable()
        self.configure()
        self.diag.capture("main", RuntimeError, None)
        self.post.side_effect = OSError(SECRET)
        snap = self.diag.preview(True)
        self.assertFalse(self.diag.send(snap))
        self.assertFalse(self.diag.send(snap))
        self.assertFalse(self.diag.sending)
        self.assertTrue(self.diag.has_error)
        self.assertNotIn(SECRET, self.diag.status)
        self.post.assert_called_once()

    def test_revoke_reentered_during_post_aborts_the_returned_reply(self):
        self.enable()
        self.configure()

        def posting(request, body):
            self.diag.set_enabled(False)
            return self.reply

        self.post.side_effect = posting
        self.assertFalse(self.diag.send(self.diag.preview(False)))
        self.reply.abort.assert_called_once()
        self.assertFalse(self.diag.sending)
        self.assertFalse(self.diag.enabled)
        self.reply.finished.emit()
        self.assertFalse(self.diag.has_error)

    def test_same_error_retries_failed_local_write_without_network(self):
        self.enable()
        with patch.object(self.diag, "_save", return_value=False):
            self.diag.capture("main", ValueError, None)
        self.assertFalse(self.diag.path.exists())
        self.assertIn("内存", self.diag.status)
        self.diag.capture("main", ValueError, None)
        self.assertEqual(json.loads(self.diag.path.read_text())["pending"]["error"]["type"], "ValueError")
        self.network.assert_not_called()

    def test_failed_cleanup_after_success_can_be_retried_without_resending(self):
        self.enable()
        self.configure()
        self.diag.capture("main", RuntimeError, None)
        self.assertTrue(self.diag.send(self.diag.preview(True)))
        with patch.object(self.diag, "_save", side_effect=OSError(SECRET)):
            self.reply.finished.emit()
        self.assertTrue(self.diag.cleanup_failed)
        self.assertIn("可能仍在", self.diag.status)
        self.assertFalse(self.diag.has_error)
        self.assertIsNotNone(json.loads(self.diag.path.read_text())["pending"])
        self.diag.clear()
        self.assertFalse(self.diag.cleanup_failed)
        self.assertIsNone(json.loads(self.diag.path.read_text())["pending"])
        self.post.assert_called_once()

    def test_render_recovery_logging_survives_sampler_failure(self):
        actor = self.desk.home
        actor.desktop = self.desk
        actor._next_render_log = 0
        self.enable()
        failure = ValueError(SECRET)
        with (patch.object(self.diag, "sample", side_effect=RuntimeError(SECRET)),
              patch("pet.log_render_error") as logger):
            Amiya.recover_frame(actor, "draw", failure, 1)
        logger.assert_called_once_with(actor, "draw", failure)

    def test_no_access_to_raw_log_even_if_it_contains_private_text(self):
        log = self.folder / "render.log"
        log.write_text(SECRET)
        original = Path.open
        reads = []

        def observe(path, *args, **kwargs):
            reads.append(path)
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", observe):
            self.enable()
            self.configure()
            self.diag.capture("main", KeyError, None)
            self.assertTrue(self.diag.send(self.diag.preview(True)))
            self.sent_event()
            self.diag.set_enabled(False)
            self.open()
        self.assertNotIn(log, reads)
        self.assertEqual(log.read_text(), SECRET)
