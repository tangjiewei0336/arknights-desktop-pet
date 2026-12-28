"""Explicit approval and offline revocation for the current desktop's IPv6 grants."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QMenu, QMessageBox, QPushButton, QWidget

from .direct_trust import DirectPairing, label_for
from .file_widgets import label


class TrustBar(QWidget):
    def __init__(self, dialog, store):
        super().__init__(dialog)
        self.dialog, self.store = dialog, store
        self.pair = None
        self.last_trusted = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.info = label("", self, 13)
        self.info.setWordWrap(True)
        row.addWidget(self.info, 1)
        self.decline = QPushButton("拒绝")
        self.action = QPushButton("申请互信")
        self.manage = QPushButton("管理互信", dialog)
        self.manage.setAutoDefault(False)
        for button in (self.decline, self.action):
            button.setAutoDefault(False)
            row.addWidget(button)
        self.menu = QMenu(self.manage)
        self.manage.setMenu(self.menu)
        self.menu.aboutToShow.connect(self.populate)
        self.action.clicked.connect(self.confirm)
        self.decline.clicked.connect(lambda: self.run(self.pair.decline) if self.pair else None)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def reset(self):
        self.timer.stop()
        self.pair = None
        self.refresh()

    def start(self, identities):
        self.pair = DirectPairing(self.store, identities, self.dialog.session.trust_message)
        self.run(self.pair.introduce)
        if self.pair:
            self.timer.start(1000)

    def run(self, action):
        try:
            action()
        except (ValueError, OSError) as error:
            if self.pair:
                self.pair.reset()
            self.dialog.stop()
            self.dialog.status.setText(f"互信操作失败，已断开。{error}")
        self.refresh()

    def refresh(self):
        pair = self.pair
        if pair:
            pair.expire()
        phase = pair.phase if pair else ""
        if self.last_trusted != (phase == "trusted"):
            self.last_trusted = phase == "trusted"
            self.dialog.files.devices_changed()
        if self.store.error:
            text = "无法读取互信记录，需逐次确认收件"
        elif self.store.unsaved:
            text = "撤回写盘失败，重启后可能恢复。请在管理互信中重试"
        elif phase == "trusted":
            text = f"已互信 · {label_for(pair.key)} · 自动保存"
        elif phase == "incoming":
            text = f"对方申请自动收件 · 核对码 {pair.code}"
        elif phase == "idle":
            text = f"逐次确认收件 · 核对码 {pair.code}"
        elif phase in ("outgoing", "confirming", "accepted"):
            text = f"等待对方确认 · {pair.code}"
        else:
            text = "逐次确认收件 · 互信需要双方支持"
        self.info.setText(text)
        self.decline.setVisible(phase in ("incoming", "outgoing"))
        self.decline.setText("拒绝" if phase == "incoming" else "取消申请")
        self.action.setText("同意互信" if phase == "incoming" else "申请互信")
        self.action.setEnabled(phase in ("idle", "incoming") and not self.store.error and not self.store.unsaved)
        self.action.setVisible(phase != "trusted" and bool(self.dialog.route))
        self.manage.setVisible(bool(self.store.records) or self.store.unsaved)
        self.setVisible(bool(self.dialog.route or self.store.error or self.store.unsaved))
        self.dialog.update_tray()

    def confirm(self):
        pair = self.pair
        if not pair or pair.phase not in ("idle", "incoming"):
            return
        phase, nonce = pair.phase, pair.pending
        answer = QMessageBox.question(
            self.dialog, "确认 IPv6 文件互信",
            f"请通过可信渠道核对两端显示的核对码 {pair.code}。\n\n"
            "双方确认后，本机会保存这对设备的互信凭据。本次连接和以后用邀请码重连并通过验证时，"
            "双方收到的文件都会自动保存到「下载/明日方舟桌宠」，不会自动打开。文件未经病毒扫描。\n\n"
            "连续 7 天未成功传文件会过期。可随时在「管理互信」撤回。确认信任对方设备吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes or self.pair is not pair:
            return
        pair.expire()
        if pair.phase == phase and pair.pending == nonce:
            self.run(pair.request if phase == "idle" else lambda: pair.approve(nonce))

    def populate(self):
        self.menu.clear()
        if self.store.unsaved:
            self.menu.addAction("重试保存撤回", lambda: self.run(self.store.retry))
        self.store.expire()
        for key in self.store.records:
            current = self.pair and self.pair.key == key
            title = "撤回并断开当前设备" if current else "撤回互信"
            self.menu.addAction(f"{title} · {label_for(key)}", lambda checked=False, k=key: self.forget(k))
        if not self.menu.actions():
            self.menu.addAction("没有有效的互信设备").setEnabled(False)

    def forget(self, key):
        if self.pair and self.pair.key == key:
            self.dialog.stop()
        self.run(lambda: self.store.forget(key))
