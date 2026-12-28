"""Pairwise IPv6 auto-save grants. None of these messages go to the rendezvous service."""
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import time

from PySide6.QtCore import QFileDevice, QSaveFile

from deskpet.network.file_trust import TRUST_LIFETIME


LIMIT = 32
HEX = re.compile("[0-9a-f]{64}")
PROMPT_SECONDS = 90


def label_for(key):
    return hashlib.sha256(bytes.fromhex(key)).hexdigest()[:12].upper()


def _proof(key, sender, receiver):
    # The two freshly authenticated TLS certificate IDs bind each proof to
    # this connection and direction. Never advertise a saved device ID.
    context = f"deskpet/ipv6/remember/1/{sender}/{receiver}".encode("ascii")
    return hmac.digest(bytes.fromhex(key), context, "sha256").hex()


def _pair_key(request, approval):
    # Both parties contribute fresh entropy inside the authenticated TLS stream.
    return hashlib.sha256(bytes.fromhex(request + approval)).hexdigest()


class DirectGrants:
    """One private, atomic, user-local file. Never store addresses, paths or account names."""
    def __init__(self, directory):
        self.path = Path(directory) / "ipv6-grants.json"
        self.records = {}
        self.error = False
        self.unsaved = False
        try:
            if self.path.is_symlink():
                raise ValueError
            with self.path.open("rb") as stream:
                raw = stream.read(8193)
            if len(raw) > 8192:
                raise ValueError
            data = json.loads(raw)
            if not isinstance(data, dict) or len(data) > LIMIT or any(
                    not HEX.fullmatch(k) or type(t) is not int or not 0 <= t < 2**63 for k, t in data.items()):
                raise ValueError
            self.records = data
            self.expire()
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError):
            self.error = True  # Never overwrite an unreadable grant file.

    def _save(self, records):
        if self.error or self.path.is_symlink():
            raise OSError("无法读取互信记录")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        data = json.dumps(records).encode("ascii")
        out = QSaveFile(str(self.path))
        if not (out.open(QSaveFile.WriteOnly)
                and out.setPermissions(QFileDevice.ReadOwner | QFileDevice.WriteOwner)
                and out.write(data) == len(data) and out.commit()):
            out.cancelWriting()
            raise OSError("无法保存互信记录")
        self.records = records
        self.unsaved = False

    def valid(self, key):
        return (not self.unsaved and key in self.records
                and 0 <= time.time() - self.records[key] < TRUST_LIFETIME)

    def expire(self):
        if not self.unsaved:
            self.records = {k: t for k, t in self.records.items() if self.valid(k)}

    def grant(self, key):
        if self.unsaved:
            raise OSError("请先重试保存撤回")
        self.expire()
        if len(self.records) >= LIMIT and key not in self.records:
            raise ValueError("互信列表已满，请先撤回不再使用的设备")
        self._save({**self.records, key: int(time.time())})

    def forget(self, key):
        self.records.pop(key, None)
        self.unsaved = True  # Revoke in memory even if disk cleanup fails.
        self._save(self.records)

    def retry(self):
        if self.unsaved:
            self._save(self.records)


class DirectPairing:
    """One connection. The GUI calls request/approve only after explicit local consent."""
    def __init__(self, store, identities, send):
        self.store = store
        self.local, self.peer = identities
        self.send = send
        self.key = self.pending = None
        self.phase = "initial"
        self.deadline = 0.
        self.code = hashlib.sha256("".join(sorted(identities)).encode("ascii")).hexdigest()[:10].upper()

    @property
    def trusted(self):
        return self.phase == "trusted" and self.store.valid(self.key)

    def introduce(self):
        self.store.expire()
        proofs = [_proof(k, self.local, self.peer) for k in self.store.records if self.store.valid(k)]
        # Keep the number and order of other relationships private.
        proofs.extend(secrets.token_hex(32) for _ in range(LIMIT - len(proofs)))
        secrets.SystemRandom().shuffle(proofs)
        self.send({"op": "hello", "proofs": proofs, "routes": 1})

    def _wait(self, phase, nonce):
        self.phase, self.pending = phase, nonce
        self.deadline = time.monotonic() + PROMPT_SECONDS

    def reset(self):
        self.key = self.pending = None
        self.phase = "idle"

    def expire(self):
        if self.pending and time.monotonic() >= self.deadline:
            self.reset()
        if self.phase == "trusted" and not self.trusted:
            self.reset()

    def request(self):
        if self.phase != "idle" or self.store.error or self.store.unsaved:
            return
        nonce = secrets.token_hex(32)
        self.send({"op": "request", "nonce": nonce})
        self._wait("outgoing", nonce)

    def approve(self, nonce):
        self.expire()
        if self.phase != "incoming" or nonce != self.pending:
            return
        approval = secrets.token_hex(32)
        self.send({"op": "approve", "nonce": nonce, "part": approval})
        self.key = _pair_key(nonce, approval)
        self._wait("confirming", nonce)

    def decline(self):
        if self.pending:
            nonce = self.pending
            self.reset()
            self.send({"op": "decline", "nonce": nonce})

    def receive(self, data):
        self.expire()
        if not isinstance(data, dict):
            return
        op = data.get("op")
        if op == "hello" and self.phase == "initial":
            proofs = data.get("proofs")
            if not isinstance(proofs, list) or len(proofs) != LIMIT or not all(
                    isinstance(p, str) and HEX.fullmatch(p) for p in proofs):
                return
            self.reset()
            for key in self.store.records:
                expected = _proof(key, self.peer, self.local)
                if self.store.valid(key) and any(hmac.compare_digest(expected, p) for p in proofs):
                    self.key, self.phase = key, "trusted"
                    break
            return

        nonce = data.get("nonce")
        if not isinstance(nonce, str) or not HEX.fullmatch(nonce):
            return
        if op == "request":
            if self.phase == "idle" and not self.store.error and not self.store.unsaved:
                self._wait("incoming", nonce)
            else:
                self.send({"op": "decline", "nonce": nonce})
            return
        if self.pending != nonce:
            return
        if op == "decline":
            self.reset()
        elif op == "approve" and self.phase == "outgoing":
            approval = data.get("part")
            if isinstance(approval, str) and HEX.fullmatch(approval):
                self.key = _pair_key(nonce, approval)
                self.store.grant(self.key)
                self.send({"op": "ack", "nonce": nonce})
                self._wait("accepted", nonce)
        elif op == "ack" and self.phase == "confirming":
            self.store.grant(self.key)
            self.send({"op": "ready", "nonce": nonce})
            self.phase, self.pending = "trusted", None
        elif op == "ready" and self.phase == "accepted":
            self.phase, self.pending = "trusted", None

    def completed(self):
        if self.trusted:
            self.store.grant(self.key)
