"""Persist mutual-transfer opt-ins keyed by the authenticated file-transfer identity."""
import json
from time import time

from deskpet.network.lan import node_id


# Receive-only grants from older versions never authorize sending files.
GROUP = "lan/trustedFileDevices"
TRUST_LIFETIME = 7 * 24 * 60 * 60


class TrustedDevices:
    def __init__(self, settings, local_identity):
        """为当前设备保存配置后端和读取本机身份的回调。"""
        self.settings = settings
        self.local_identity = local_identity

    @property
    def group(self):
        """返回当前本机身份对应的信任记录配置分组。"""
        return f"{GROUP}/{self.local_identity()}"

    def get(self, peer):
        """读取对端设备的名称和最近活动时间，并清除无效或已过期的记录。"""
        if not node_id(self.local_identity()) or not node_id(peer):
            return None
        key = f"{self.group}/{peer}"
        raw = self.settings.value(key)
        if raw is None:
            return None
        try:
            name, last_active = json.loads(raw)
            if (isinstance(name, str) and name and type(last_active) in (float, int)
                    and 0 <= time() - last_active < TRUST_LIFETIME):
                return name, last_active
        except (TypeError, ValueError):
            pass
        self.revoke(peer)
        return None

    def grant(self, peer, name):
        """为指定设备登记互信关系，并立即同步配置。"""
        if not node_id(self.local_identity()) or not node_id(peer):
            raise ValueError("无效的设备身份")
        self._record_activity(peer, name)
        self.settings.sync()

    def _record_activity(self, peer, name):
        """记录互信设备的显示名称和本次活动时间。"""
        self.settings.setValue(f"{self.group}/{peer}", json.dumps([name, time()], ensure_ascii=False))

    def completed(self, peer):
        """在传输成功后续期仍有效的互信记录。"""
        # A completed transfer can only renew an unexpired, unrevoked grant.
        current = self.get(peer)
        if current:
            # Let QSettings persist this timestamp on its normal schedule. An
            # explicit sync on Windows flushes the registry hive on the GUI thread.
            self._record_activity(peer, current[0])

    def revoke(self, peer):
        """从当前设备的配置中删除指定互信项并同步更改。"""
        self.settings.remove(f"{self.group}/{peer}")
        self.settings.sync()

    def entries(self):
        """列出有效的互信设备及其到期时间，按名称和设备标识排序。"""
        if not node_id(self.local_identity()):
            return []
        self.settings.beginGroup(self.group)
        try:
            peers = self.settings.childKeys()
        finally:
            self.settings.endGroup()
        rows = []
        for peer in peers:
            current = self.get(peer)
            if current:
                rows.append((peer, current[0], current[1] + TRUST_LIFETIME))
        return sorted(rows, key=lambda row: (row[1].casefold(), row[0]))
