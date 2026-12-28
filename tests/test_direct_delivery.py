"""Real Qt desktops, temporary grant stores and TLS peers connected only by a socket pair."""
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWidgets import QApplication, QMessageBox

from deskpet.network.direct import DirectSession
from deskpet.network.direct_channel import DirectChannel
from deskpet.network.direct_trust import DirectGrants, DirectPairing, TRUST_LIFETIME
from deskpet.network.file_courier import FileCourier
from deskpet.network.roaming_ui import RoamingDesktop
from pet import Amiya
from tests.test_direct_channel import secure_pair


class DirectGrantTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a, self.b = [DirectGrants(self.root/k) for k in ("a", "b")]
        self.out, self.back = [], []
        self.connect()

    def connect(self, left="1"*32, right="2"*32):
        self.x = DirectPairing(self.a, (left, right), self.out.append)
        self.y = DirectPairing(self.b, (right, left), self.back.append)
        self.x.introduce()
        self.y.introduce()
        self.x.receive(self.back.pop())
        self.y.receive(self.out.pop())

    def pair(self):
        self.x.request()
        self.y.receive(self.out.pop())
        self.assertFalse(self.y.trusted)
        self.y.approve(self.y.pending)
        self.x.receive(self.back.pop())
        self.assertFalse(self.x.trusted)
        self.y.receive(self.out.pop())
        self.x.receive(self.back.pop())
        self.assertTrue(self.x.trusted and self.y.trusted)

    def test_confirmation_persists_only_per_pair_and_proofs_are_session_bound(self):
        self.pair()
        self.assertEqual(self.x.key, self.y.key)
        if os.name != "nt":
            self.assertEqual(self.a.path.stat().st_mode & 0o777, 0o600)
        self.a = DirectGrants(self.root/"a")
        self.b = DirectGrants(self.root/"b")
        self.connect("3"*32, "4"*32)
        self.assertTrue(self.x.trusted and self.y.trusted)
        self.y.introduce()
        proof = self.back.pop()
        self.assertNotIn(self.x.key, str(proof))
        other = DirectPairing(self.a, ("5"*32, "6"*32), self.out.append)
        other.receive(proof)
        self.assertFalse(other.trusted)
        self.b.forget(self.y.key)
        self.connect("7"*32, "8"*32)
        self.assertFalse(self.x.trusted or self.y.trusted)

    def test_denial_timeout_unsolicited_and_late_approval_cannot_grant(self):
        self.x.request()
        self.y.receive(self.out.pop())
        self.y.decline()
        self.x.receive(self.back.pop())
        self.assertFalse(self.a.records or self.b.records)
        self.x.request()
        self.y.receive(self.out.pop())
        self.y.approve(self.y.pending)
        approval = self.back.pop()
        self.x.receive(dict(approval, nonce="0"*64))
        self.x.deadline = 0
        self.x.receive(approval)
        self.y.receive(dict(op="ready", nonce=self.y.pending))
        self.assertFalse(self.a.records or self.b.records)
        self.assertFalse(self.x.trusted or self.y.trusted)

    def test_write_failure_does_not_confirm_or_enable_auto_save(self):
        self.x.request()
        self.y.receive(self.out.pop())
        self.y.approve(self.y.pending)
        with patch("deskpet.network.direct_trust.QSaveFile") as save:
            save.return_value.open.return_value = False
            with self.assertRaises(OSError):
                self.x.receive(self.back.pop())
        self.assertFalse(self.out or self.a.records or self.b.records)
        self.assertFalse(self.x.trusted or self.y.trusted)

    def test_expiry_and_failed_writes_are_fail_closed(self):
        self.pair()
        with patch("deskpet.network.direct_trust.time.time", return_value=time.time()+TRUST_LIFETIME+1):
            self.assertFalse(self.x.trusted)
            self.x.completed()
            self.connect()
            self.assertFalse(self.x.trusted or self.y.trusted)
        self.connect()
        self.pair()
        with patch.object(self.a, "_save", side_effect=OSError):
            with self.assertRaises(OSError):
                self.a.forget(self.x.key)
            self.assertFalse(self.x.trusted)
            self.assertTrue(self.a.unsaved)
        self.a.retry()
        self.assertFalse(DirectGrants(self.root/"a").records)
        self.a.path.write_bytes(b"{")
        damaged = DirectGrants(self.root/"a")
        self.assertTrue(damaged.error)
        self.assertFalse(damaged.records)
        with self.assertRaises(OSError):
            damaged.grant("a"*64)


class DirectDeliveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.target = self.root/"inbox"
        self.source = self.root/"note.txt"
        self.source.write_bytes(b"hello world")
        self.enterContext(patch.object(FileCourier, "directory", self.target))
        self.enterContext(patch.object(FileCourier, "tip"))
        self.enterContext(patch.object(DirectSession, "create"))  # never contact rendezvous
        self.desks = []
        self.threads = []
        self.addCleanup(self.shutdown)
        for n in range(2):
            prefs = QSettings(str(self.root/f"{n}.ini"), QSettings.IniFormat)
            prefs.setValue("social/localEnabled", False)
            prefs.setValue("lan/name", ("博士", "罗德岛")[n])
            with patch("pet.QSettings", return_value=prefs):
                home = Amiya("阿米娅", size=60)
                desk = RoamingDesktop(home, identity_directory=self.root/f"device{n}")
            self.desks.append(desk)
            home.show()
            home.timer.stop()
            home.show_settings(network=True)
            self.assertFalse(desk.files.devices())
        self.host, self.guest = self.desks
        self.left, self.right = (d.direct_panel for d in self.desks)
        self.connect()

    def shutdown(self):
        for desk in self.desks:
            desk.close()
        for worker in self.threads:
            worker.join(3)
            self.assertFalse(worker.is_alive())

    def until(self, check):
        deadline = time.monotonic()+5
        while not check():
            self.app.processEvents()
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.003)

    def connect(self):
        a, b = secure_pair()
        ids = [os.urandom(16).hex(), os.urandom(16).hex()]
        for dialog, sock in ((self.left, a), (self.right, b)):
            dialog.create.click()
            session = dialog.session
            session._channel = DirectChannel(sock, session._emit, tuple(ids))
            session._emit("connected", ids[1])
            ids.reverse()
            worker = threading.Thread(target=self.run_channel, args=(session,), daemon=True)
            self.threads.append(worker)
            worker.start()
        self.until(lambda: all(d.trust.pair and d.trust.pair.phase != "initial" for d in (self.left,self.right)))

    @staticmethod
    def run_channel(session):
        try:
            session._channel.run()
        except (ValueError, OSError):
            pass
        finally:
            session._emit("closed", "已断开")

    def trust(self):
        self.assertEqual(self.left.trust.pair.code, self.right.trust.pair.code)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes) as confirm:
            self.left.trust.action.click()
            self.until(lambda: self.right.trust.pair.phase == "incoming")
            self.assertFalse(self.left.trusted or self.right.trusted)
            self.right.trust.action.click()
            self.until(lambda: self.left.trusted and self.right.trusted)
            self.assertEqual(confirm.call_count, 2)
        self.assertFalse(self.host.files.trust.entries() or self.guest.files.trust.entries())

    def drop(self, *paths):
        home = self.host.home
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths or (self.source,)])
        center = home.body_region.boundingRect().center()
        event = QDragEnterEvent(center, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(home, event)
        self.assertTrue(event.isAccepted())
        event = QDropEvent(QPointF(center), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(home, event)
        self.assertTrue(event.isAccepted())
        item = self.host.files.parcels[-1]
        self.until(lambda: item.picker)
        self.assertEqual(item.state, "draft")
        return item

    def send(self):
        item = self.drop()
        row = item.picker.devices.item(0)
        self.assertIn("IPv6 直连", row.text())
        item.picker.choose(row)
        self.assertEqual(item.state, "sending")
        return item

    def finish_portal(self, pet):
        for _ in range(450):
            if not pet.portal:
                return
            pet.advance_portal(.04)
        self.fail("portal failed to finish")

    def close_settings(self):
        for desk in self.desks:
            desk.home.settings_dialog.close()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        for desk in self.desks:
            self.assertIsNone(desk.home.settings_dialog)
            self.assertFalse(desk.direct_panel.isVisible())
            self.assertTrue(desk.files.direct.session)

    def enable_lan(self, *, trust=False):
        for desk in self.desks:
            desk.net.local_networks = lambda: []
            desk.net.start(QHostAddress.LocalHost, 0)
        self.host.net.announce(QHostAddress.LocalHost, self.guest.net.udp.localPort())
        self.until(lambda: all(d.net.file_devices() for d in self.desks))
        if trust:
            for desk, other in ((self.host, self.guest), (self.guest, self.host)):
                desk.files.trust.grant(other.net.identity, other.net.name)
                desk.files.check_authorizations()

    def wait_match(self):
        self.until(lambda: self.host.files.pairing.routes.peer == self.guest.net.identity and
                   self.guest.files.pairing.routes.peer == self.host.net.identity)

    def test_background_manual_offer_and_chat_return_to_the_same_page(self):
        route = self.left.route
        self.close_settings()
        self.left.session.send_text("测试消息")
        self.until(lambda: "测试消息" in self.right.log.toPlainText())
        self.assertIn("有新动态", self.guest.tray_network.text())
        self.assertNotIn("测试消息", self.guest.tray_network.text())
        item = self.send()
        self.until(lambda: self.right.pending)
        self.assertIn("待接收文件", self.guest.tray_network.text())
        self.assertFalse(self.target.exists())
        self.assertIsNone(self.guest.home.settings_dialog)
        self.guest.tray_network.trigger()
        settings = self.guest.home.settings_dialog
        self.assertIs(self.right.window(), settings)
        self.assertTrue(self.right.offer.isVisible())
        self.assertFalse(self.right.log.isVisible())
        self.assertEqual(self.right.chat.text(), "有新消息")
        self.right.chat.click()
        self.assertTrue(self.right.log.isVisible())
        self.assertEqual(settings.tabs.currentIndex(), 1)
        self.right.decline.click()
        self.until(lambda: item.state == "draft")
        self.assertEqual(self.left.route, route)
        self.assertIn("IPv6 已连接", self.guest.tray_network.text())
        self.right.end.click()
        self.until(lambda: self.left.session is None)
        self.assertFalse(self.right.log.toPlainText())
        self.assertFalse(self.host.files.devices())

    def test_background_trust_request_stays_pending_then_auto_saves_while_hidden(self):
        self.guest.home.settings_dialog.close()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.left.trust.action.click()
            self.until(lambda: "待确认互信" in self.guest.tray_network.text())
            self.assertFalse(self.right.trusted)
            self.guest.tray_network.trigger()
            self.right.trust.action.click()
        self.until(lambda: self.left.trusted and self.right.trusted)
        self.close_settings()
        self.send()
        self.until(lambda: self.guest.files.parcels)
        self.assertIsNone(self.guest.home.settings_dialog)
        self.assertEqual((self.target/self.source.name).read_bytes(), b"hello world")
        self.assertIs(self.host.home.show_settings(network=True).direct, self.left)

    def test_direct_only_trust_and_revocation_from_shared_device_list(self):
        left, right = (d.home.settings_dialog.trust for d in self.desks)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            for panel in (left, right):
                panel.refresh()
                self.assertEqual(panel.online.count(), 1)
                panel.online.setCurrentRow(0)
                self.assertIn("IPv6", panel.add.text())
                panel.add.click()
                if panel is left:
                    self.until(lambda: self.right.trust.pair.phase == "incoming")
        self.until(lambda: self.left.trusted and self.right.trusted)
        left.refresh()
        self.assertEqual((left.online.count(), left.devices.count()), (0, 1))
        left.devices.setCurrentRow(0)
        self.assertIn("IPv6", left.revoke.text())
        left.revoke.click()
        self.until(lambda: self.right.session is None)
        self.assertFalse(self.host.files.direct_grants.records)
        self.assertFalse(self.host.files.trust.entries() or self.guest.files.trust.entries())

    def test_verified_dual_stack_one_row_and_real_lan_batch_while_hidden(self):
        self.enable_lan(trust=True)
        self.wait_match()
        panel = self.host.home.settings_dialog.trust
        panel.refresh()
        self.assertEqual(panel.devices.count(), 1)
        self.assertEqual(panel.online.count(), 0)
        self.assertIn("IPv6 逐次确认", panel.devices.item(0).text())
        self.assertFalse(self.left.trusted or self.right.trusted)
        self.close_settings()
        extra = self.root/"more.txt"
        extra.write_bytes(b"second")
        item = self.drop(self.source, extra)
        picker = item.picker
        self.assertEqual(picker.devices.count(), 1)
        row = picker.devices.item(0)
        self.assertIn("局域网优先", row.data(Qt.UserRole)[3])
        self.assertEqual(row.data(Qt.UserRole)[0], self.guest.net.identity)
        self.assertTrue(row.flags() & Qt.ItemIsEnabled)
        picker.choose(row)
        self.assertEqual(item.peer, self.guest.net.identity)
        self.assertFalse(self.left.job)
        self.until(lambda: self.guest.files.parcels and self.guest.files.parcels[0].state == "received")
        self.assertEqual([p.read_bytes() for p in self.guest.files.parcels[0].paths],
                         [b"hello world", b"second"])
        self.assertFalse(self.right.pending or self.right.trusted)

    def test_live_lan_toggle_updates_picker_and_falls_back_without_auto_accept(self):
        self.enable_lan(trust=True)
        self.wait_match()
        single = self.drop()
        self.host.net.stop()
        self.until(lambda: not self.guest.files.pairing.routes.peer)
        self.assertEqual(single.picker.devices.count(), 1)
        self.assertEqual(single.picker.devices.item(0).data(Qt.UserRole)[0], self.left.route)
        single.picker.choose(single.picker.devices.item(0))
        self.until(lambda: self.right.pending)
        self.assertFalse(self.target.exists())
        self.right.decline.click()
        self.until(lambda: single.state == "draft")
        self.host.net.start(QHostAddress.LocalHost, 0)
        self.host.net.announce(QHostAddress.LocalHost, self.guest.net.udp.localPort())
        self.wait_match()
        self.assertEqual([row[0] for row in self.host.files.devices()], [self.guest.net.identity])

    def test_discovery_message_omits_stable_identity_and_match_fails_on_unrelated_host(self):
        from deskpet.network.route_match import _tag
        with patch.object(self.left.session, "trust_message", wraps=self.left.session.trust_message) as send:
            self.enable_lan(trust=True)
            self.wait_match()
            hint, = [c.args[0] for c in send.call_args_list if c.args[0].get("op") == "routes"]
        self.assertEqual(set(hint), {"op", "hint", "secret"})
        self.assertNotIn(self.host.net.identity, str(hint))
        self.assertNotIn(self.host.net.name, str(hint))
        match = self.host.files.pairing.routes
        match.receive({"op": "routes", "secret": "b"*64, "hint": _tag("b"*64, "hint", "a"*32)})
        self.assertFalse(match.peer)
        self.assertEqual(len(self.host.files.devices()), 2)
        self.assertFalse(self.left.trusted)

    def test_dual_stack_no_lan_grant_then_lan_revocation_does_not_inherit_permission(self):
        self.trust()
        self.enable_lan()
        self.wait_match()
        self.assertFalse(self.host.files.trusted_devices())
        item = self.drop()
        self.assertEqual(item.picker.devices.count(), 1)
        self.assertEqual(item.picker.devices.item(0).data(Qt.UserRole)[:2], (self.left.route, "罗德岛"))
        panel = self.host.home.settings_dialog.trust
        panel.refresh()
        self.assertEqual((panel.online.count(), panel.devices.count()), (1, 0))
        self.assertIn("IPv6 已互信", panel.online.item(0).text())
        self.host.files.trust.grant(self.guest.net.identity, self.guest.net.name)
        self.host.files.check_authorizations()
        panel.refresh()
        self.assertEqual((panel.online.count(), panel.devices.count()), (0, 1))
        self.assertEqual(item.picker.devices.item(0).data(Qt.UserRole)[0], self.guest.net.identity)
        panel.devices.setCurrentRow(0)
        self.assertIn("局域网", panel.revoke.text())
        panel.revoke.click()
        self.assertFalse(self.host.files.trust.entries())
        self.assertEqual(item.picker.devices.item(0).data(Qt.UserRole)[0], self.left.route)
        self.assertTrue(self.left.trusted and self.right.trusted)
        self.left.stop()
        self.assertFalse(self.host.files.devices())
        self.assertFalse(self.host.files.pairing.routes.peer)

    def test_unverified_hint_never_merges_and_old_proof_does_not_cross_sessions(self):
        with patch("deskpet.network.route_match._secure_client", side_effect=OSError):
            self.enable_lan(trust=True)
            match = self.host.files.pairing.routes
            self.until(lambda: match._candidate() and match.retry.isActive() and not match.pending)
            self.assertFalse(match.peer)
            self.assertEqual(len(self.host.files.devices()), 2)
            route = match._candidate()
            old = dict(type="route-check", src=route[0], dst=route[2],
                       proof=match._proof(route, outgoing=False))
            self.left.stop()
            self.until(lambda: self.right.session is None)
            self.connect()
            self.until(lambda: match._candidate())
            self.assertFalse(match._valid(old, match._candidate(), "route-check"))
            self.assertFalse(match.peer)
            self.assertEqual(len(self.host.files.devices()), 2)
        match.retry.stop()
        match.refresh()
        self.wait_match()
        self.assertEqual(len(self.host.files.devices()), 1)
        self.left.stop()
        self.assertEqual(self.host.files.devices()[0][0], self.guest.net.identity)

    def test_direct_only_manual_approval_and_both_portals(self):
        self.assertFalse(self.host.net.identity)
        item = self.send()
        self.until(lambda: self.right.pending)
        self.assertFalse(self.target.exists())
        self.assertFalse(self.guest.files.parcels)
        with patch("deskpet.network.direct_ui.QFileDialog.getExistingDirectory", return_value=str(self.target)):
            self.right.accept_file.click()
        self.until(lambda: self.guest.files.parcels and item.state == "dispatch")
        self.assertTrue(self.host.home.portal)
        self.finish_portal(self.host.home)
        self.assertTrue(self.host.home.isVisible())
        self.assertFalse(self.host.files.parcels)
        incoming, = self.guest.files.parcels
        self.assertEqual(incoming.paths[0].read_bytes(), self.source.read_bytes())
        self.assertTrue(incoming.pet.direct_courier)
        self.finish_portal(incoming.pet)
        self.guest.files.take(incoming)
        self.finish_portal(incoming.pet)
        self.assertNotIn(incoming.pet, self.guest.local_guests)
        self.assertFalse(self.host.net.active or self.guest.net.active)

    def test_automatic_save_after_reconnection_revoke_and_no_overwrite(self):
        self.trust()
        self.left.stop()
        self.until(lambda: self.right.session is None)
        self.assertFalse(self.host.files.devices())
        self.connect()
        self.assertTrue(self.left.trusted and self.right.trusted)
        self.target.mkdir()
        existing = self.target/self.source.name
        existing.write_bytes(b"original")
        with patch("deskpet.network.direct_ui.QFileDialog.getExistingDirectory", side_effect=AssertionError):
            self.send()
            self.until(lambda: self.guest.files.parcels)
        self.assertEqual(existing.read_bytes(), b"original")
        self.assertEqual((self.target/"note (1).txt").read_bytes(), self.source.read_bytes())
        self.right.trust.forget(self.right.trust.pair.key)
        self.until(lambda: self.left.session is None)
        self.connect()
        self.assertFalse(self.left.trusted or self.right.trusted)

    def test_trust_applies_to_dialog_file_in_reverse_direction_and_offline_revoke(self):
        self.trust()
        self.right.chat.click()
        with patch("deskpet.network.direct_ui.QFileDialog.getOpenFileName", return_value=(str(self.source), "")):
            self.right.file.click()
        self.until(lambda: self.target.exists() and (self.target/self.source.name).exists())
        self.assertFalse(self.left.pending)
        self.assertFalse(self.host.files.parcels)
        self.assertEqual((self.target/self.source.name).read_bytes(), self.source.read_bytes())
        self.right.stop()
        self.until(lambda: self.left.session is None)
        self.right.trust.populate()
        action, = self.right.trust.menu.actions()
        action.trigger()
        self.assertFalse(DirectGrants(self.root/"device1").records)
        self.connect()
        self.assertFalse(self.left.trusted or self.right.trusted)
        self.send()
        self.until(lambda: self.right.pending)

    def test_cancel_mid_transfer_cleans_partial_file_and_keeps_chat(self):
        self.source.write_bytes(b"x" * 1_000_000)
        with patch("deskpet.network.direct_channel.UPLOAD_BYTES_PER_SECOND", 65536):
            item = self.send()
            self.until(lambda: self.right.pending)
            with patch("deskpet.network.direct_ui.QFileDialog.getExistingDirectory", return_value=str(self.target)):
                self.right.accept_file.click()
            self.until(lambda: item.fraction > 0. and self.right.progress.isVisible())
            item.shelf.cancelled.emit()
            self.until(lambda: item.state == "draft" and not self.right.busy)
        self.assertTrue(self.source.exists())
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertFalse(self.guest.files.parcels)
        self.right.message.setText("ok")
        self.right.send.click()
        self.until(lambda: "ok" in self.left.log.toPlainText())

    def test_old_consent_cannot_accept_next_offer_and_old_job_cannot_finish_it(self):
        item = self.send()
        self.until(lambda: self.right.pending)
        token, job = self.right.offer_token, item.job
        self.right.decline.click()
        self.until(lambda: item.state == "draft" and self.left.file.isEnabled())
        self.host.files.send(item, self.left.route)
        self.until(lambda: self.right.pending)
        with self.assertRaises(ValueError):
            self.right.session.answer(True, self.target, token=token)
        self.left.session._emit("delivery_result", (job, True))
        self.assertEqual(item.state, "sending")
        self.assertFalse(self.target.exists())
        self.assertFalse(self.host.home.portal)

    def test_disconnect_during_mutual_confirmation_discards_answer(self):
        def replacement(*args):
            self.right.stop()
            return QMessageBox.Yes

        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.left.trust.action.click()
        self.until(lambda: self.right.trust.pair.phase == "incoming")
        with patch.object(QMessageBox, "question", side_effect=replacement):
            self.right.trust.action.click()
        self.until(lambda: self.left.session is None)
        self.assertFalse(self.host.files.direct_grants.records or self.guest.files.direct_grants.records)

    def test_legacy_peer_no_extension_can_transfer_but_never_auto_accepts(self):
        self.trust()
        self.left.stop()
        self.until(lambda: self.right.session is None)
        a, b = secure_pair()
        for dialog, sock, identities in ((self.left, a, ("a"*32,"b"*32)), (self.right, b, None)):
            dialog.create.click()
            session = dialog.session
            session._channel = DirectChannel(sock, session._emit, identities)
            session._emit("connected", "legacy")
            worker = threading.Thread(target=self.run_channel, args=(session,), daemon=True)
            self.threads.append(worker)
            worker.start()
        self.send()
        self.until(lambda: self.right.pending)
        self.assertFalse(self.left.trust.action.isEnabled())
        self.assertFalse(self.right.trusted)
        self.assertFalse(self.target.exists())

    def test_rejection_cancel_busy_and_disconnect_preserve_draft(self):
        item = self.send()
        self.until(lambda: self.right.pending)
        self.right.decline.click()
        self.until(lambda: item.state == "draft" and self.left.file.isEnabled())
        self.host.files.send(item, self.left.route)
        self.until(lambda: self.right.pending)
        busy = self.drop()
        self.assertFalse(busy.picker.devices.item(0).flags() & Qt.ItemIsEnabled)
        item.shelf.cancelled.emit()
        self.until(lambda: item.state == "draft" and not self.right.pending and self.left.file.isEnabled())
        self.assertTrue(self.right.send.isEnabled())
        old_route = self.left.route
        self.host.files.send(item, old_route)
        self.until(lambda: self.right.pending)
        self.right.stop()
        self.until(lambda: self.left.session is None)
        self.assertEqual(item.state, "draft")
        self.assertFalse(busy.picker.devices.count())
        self.connect()
        self.host.files.send(item, old_route)
        self.assertEqual(item.state, "draft")
        self.assertFalse(self.right.pending)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.source.read_bytes(), b"hello world")

    def test_batch_disabled_and_live_lan_list_remains_separate(self):
        from types import SimpleNamespace
        extra = self.root/"other.txt"
        extra.write_bytes(b"test")
        item = self.drop(self.source, extra)
        row = item.picker.devices.item(0)
        self.assertFalse(row.flags() & Qt.ItemIsEnabled)
        self.host.files.send(item, self.left.route)
        self.assertEqual(item.state, "draft")
        lan = SimpleNamespace(name="局域网", role="阿米娅", address=QHostAddress("127.0.0.1"))
        with patch.object(self.host.files, "trusted_devices", return_value={"a"*32:lan}):
            self.host.files.devices_changed()
            self.assertEqual(item.picker.devices.count(), 2)
            self.left.stop()
            self.assertEqual(item.picker.devices.count(), 1)
            self.assertEqual(item.state, "draft")
            self.assertFalse(self.host.files.transport.jobs)
