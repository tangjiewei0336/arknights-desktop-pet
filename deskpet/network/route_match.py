"""Match one live direct peer to a discovered LAN peer, without granting either route access."""
import hmac
import re
import secrets
import socket

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QHostAddress

from .file_transfer import _close, _recv, _reply_and_close, _secure_client, _send, _thread
from .lan import node_id


def _tag(secret, *parts):
    data = "/".join(("deskpet/routes/1", *parts)).encode("ascii")
    return hmac.digest(bytes.fromhex(secret), data, "sha256").hex()


class RouteMatch(QObject):
    """Use a session-only hint for discovery, then prove possession on pinned LAN TLS.

    Hints alone never select a recipient. The IPv6 connection sees no persistent
    LAN identifier, and the LAN never sees the random secrets sent over IPv6.
    """
    changed = Signal()

    def __init__(self, transport):
        super().__init__(transport)
        self.transport, self.net = transport, transport.net
        self.session = self.pending = self.verified = None
        self.secret = self.remote = self.hint = ""
        self.retry_ms = 1000
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.timeout.connect(self.refresh)
        self.net.peersChanged.connect(self.refresh)

    def _set(self, route):
        if self.verified != route:
            self.verified = route
            self.changed.emit()

    def start(self, session):
        self.stop()
        self.session = session
        self.advertise()

    def stop(self):
        self.session = None
        self.remote = self.hint = ""
        self.withdraw()

    def withdraw(self):
        self.retry.stop()
        self.retry_ms = 1000
        self._set(None)
        if self.pending:
            _close(self.pending)
            self.pending = None
        if self.secret:
            self.secret = ""
            self._announce({"op": "routes"})

    def _announce(self, data):
        if self.session:
            try:
                self.session.trust_message(data)
            except ValueError:
                self.stop()

    def advertise(self):
        if self.session and self.transport.listener and node_id(self.net.identity):
            self.secret = secrets.token_hex(32)
            self._announce(dict(op="routes", secret=self.secret,
                                hint=_tag(self.secret, "hint", self.net.identity)))
            self.refresh()

    def receive(self, data):
        if not self.session:
            return
        secret, hint = data.get("secret", ""), data.get("hint", "")
        if data != {"op": "routes"} and not all(
                isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x) for x in (secret, hint)):
            return
        self.remote, self.hint = secret, hint
        self.refresh()

    def _candidate(self):
        if not (self.session and self.secret and self.remote and self.transport.listener):
            return None
        for peer, p in self.net.file_devices().items():
            if (peer != self.net.identity and node_id(peer)
                    and hmac.compare_digest(_tag(self.remote, "hint", peer), self.hint)
                    and self.net.local(p.address)):
                ip = QHostAddress(p.address.toIPv4Address()).toString()
                return (peer, (ip, p.file_port), self.net.identity, self.secret, self.remote)
        return None

    @property
    def peer(self):
        if self.verified and self.verified == self._candidate():
            return self.verified[0]
        return ""

    @staticmethod
    def _proof(route, *, outgoing):
        peer, _, local, ours, theirs = route
        if not outgoing:
            local, peer, ours, theirs = peer, local, theirs, ours
        return _tag(ours, "bind", theirs, local, peer)

    def refresh(self):
        route = self._candidate()
        if self.verified != route:
            self._set(None)
        if not route or self.verified:
            self.retry_ms = 1000
            return
        if self.pending or self.retry.isActive():
            return
        # LAN rediscovery can arrive before the new hint on the other socket.
        # Retry quickly once, then back off if a firewall separates the peers.
        self.retry.start(self.retry_ms)
        self.retry_ms = min(60000, self.retry_ms * 2)
        peer, address, local, *_ = route
        identity = self.net.file_identity
        try:
            raw = self.pending = socket.socket()
        except OSError:
            return

        def complete(ok):
            if self.pending is raw:
                self.pending = None
                if ok and route == self._candidate():
                    self._set(route)
                    self.retry.stop()
                    self.retry_ms = 1000
                else:
                    self.refresh()

        def verify():
            ok = False
            try:
                with raw:
                    raw.settimeout(3)
                    raw.connect(address)
                    with _secure_client(raw, identity, peer, pairing=True) as tls:
                        _send(tls, dict(type="route-check", src=local, dst=peer,
                                        proof=self._proof(route, outgoing=True)))
                        reply = _recv(tls, 1024)
                        ok = self._valid(reply, route, "route-ok")
            except (OSError, ValueError):
                pass
            self.transport._post(lambda: complete(ok))
        _thread(verify)

    def _valid(self, msg, route, kind):
        proof = msg.get("proof")
        return (msg.get("type") == kind and msg.get("src") == route[0] and msg.get("dst") == route[2]
                and isinstance(proof, str) and proof.isascii()
                and hmac.compare_digest(self._proof(route, outgoing=False), proof))

    def answer(self, tls, peer, msg):
        # DevicePairing invokes us only after authenticating the LAN certificate.
        route = self._candidate()
        if not route or route[0] != peer or not self._valid(msg, route, "route-check"):
            _close(tls)
            return
        _thread(_reply_and_close, tls, dict(type="route-ok", src=route[2], dst=peer,
                                            proof=self._proof(route, outgoing=True)))
        self._set(route)
        self.retry.stop()
        self.retry_ms = 1000
