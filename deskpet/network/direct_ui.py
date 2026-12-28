"""Desktop-owned direct connection controls embedded in the network settings page."""
from pathlib import Path
import re
import time
from uuid import uuid4

from PySide6.QtCore import QLocale, Qt, Slot
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLineEdit, QPlainTextEdit,
    QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from deskpet.network.direct import DirectSession, INVITE_SECONDS, PEER_PORT
from deskpet.network.direct_trust import label_for
from deskpet.network.direct_trust_ui import TrustBar
from deskpet.network.file_widgets import DIALOG_STYLE, label


EXPIRY = f"{INVITE_SECONDS // 60} 分钟有效"
STYLE = DIALOG_STYLE + """
QLabel#muted {color: #adc1c8;}
QLabel#status {color: #85e7df;}
QLineEdit, QPlainTextEdit {background: #21323b; color: #eff6f8; border: 1px solid #425a64;
                           border-radius: 7px; padding: 7px 10px; font-size: 14px;}
QLineEdit:focus, QPlainTextEdit:focus {border-color: #81e1dc;}
QPushButton {font-size: 14px; padding: 6px 11px;}
QPushButton:disabled, QPushButton#accept:disabled, QLineEdit:disabled {
    background: #223139; color: #92a2a5; border: 1px solid #3a494d;}
QWidget#offer {background: #294147; border-radius: 8px;}
QProgressBar {background: #283c45; color: #eff6f8; border: none; border-radius: 4px;
              text-align: center; font-size: 12px; height: 18px;}
QProgressBar::chunk {background: #26736e; border-radius: 4px;}
"""


def button(title, action, primary=False):
    control = QPushButton(title)
    control.setAutoDefault(False)
    if primary:
        control.setObjectName("accept")
    control.clicked.connect(action)
    return control


def wrap_long_words(text):
    """Keep long filenames in both status and consent labels from moving controls off screen."""
    return re.sub(r"(\S{16})(?=\S)", r"\1" + "\u200b", text)


class DirectPanel(QWidget):
    def __init__(self, files=None):
        super().__init__()
        self.files = files
        self.route = self.short_id = self.job = ""
        self.busy = False
        self.session = None
        self.pending = None
        self.unread = False
        self.next_tip = 0.
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(label("IPv6 直连", self, 16, True))
        self.status = label("尚未连接", self, 13)
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        header.addWidget(self.status, 1)
        self.chat = button("消息与文件", self.toggle_chat)
        self.chat.setCheckable(True)
        header.addWidget(self.chat)
        self.trust = TrustBar(self, files.direct_grants) if files else None
        if self.trust:
            header.addWidget(self.trust.manage)
        self.end = button("断开", self.stop)
        header.addWidget(self.end)
        layout.addLayout(header)
        self.detail = label("", self, 13)
        self.detail.setToolTip(f"服务器只协商连接，消息和文件由两台设备直接传输。至少一方需允许 TCP {PEER_PORT} 入站。")
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)

        invite = QHBoxLayout()
        self.create = button("创建邀请", lambda: self.start(), True)
        self.code = QLineEdit()
        self.code.setAccessibleName("邀请码")
        self.code.setPlaceholderText(f"粘贴邀请码（{EXPIRY}）")
        self.code.textChanged.connect(self.update_join)
        self.code.returnPressed.connect(self.join_peer)
        self.join = button("加入", self.join_peer)
        self.copy = button("复制邀请码", self.copy_code, True)
        invite.addWidget(self.create)
        invite.addWidget(self.code, 1)
        invite.addWidget(self.join)
        invite.addWidget(self.copy)
        layout.addLayout(invite)
        if self.trust:
            layout.addWidget(self.trust)

        self.thread_view = QWidget()
        thread = QVBoxLayout(self.thread_view)
        thread.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.thread_view)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setAccessibleName("本次会话")
        self.log.setFixedHeight(92)
        thread.addWidget(self.log)

        self.offer = QWidget()
        self.offer.setObjectName("offer")
        incoming = QHBoxLayout(self.offer)
        self.filename = label("", self, 14)
        self.filename.setWordWrap(True)
        self.decline = button("拒绝", lambda: self.answer(False))
        self.accept_file = button("选择目录并接收", lambda: self.answer(True), True)
        incoming.addWidget(self.filename, 1)
        incoming.addWidget(self.decline)
        incoming.addWidget(self.accept_file)
        layout.addWidget(self.offer)
        self.progress = QProgressBar()
        self.progress.setAccessibleName("文件传输进度")
        layout.addWidget(self.progress)

        compose = QHBoxLayout()
        self.file = button("发送文件", self.send_file)
        self.message = QLineEdit()
        self.message.setAccessibleName("消息")
        self.message.setPlaceholderText("输入消息，按回车发送")
        self.message.returnPressed.connect(self.send_text)
        self.send = button("发送", self.send_text, True)
        compose.addWidget(self.file)
        compose.addWidget(self.message, 1)
        compose.addWidget(self.send)
        thread.addLayout(compose)
        # RoamingDesktop closes the session even when the settings page is hidden.
        self.reset()

    def detach(self):
        """Settings dialogs are short-lived. Keep the same hidden panel and session."""
        self.hide()
        self.setParent(None)

    def showEvent(self, event):
        super().showEvent(event)
        self.unread = False
        self.update_tray()

    def update_tray(self, notice=""):
        if not self.files:
            return
        if notice and (not self.isVisible() or self.window().isMinimized()
                       or not self.window().isActiveWindow()):
            self.unread = True
            if time.monotonic() >= self.next_tip:
                self.next_tip = time.monotonic() + 4
                self.files.tip(f"{notice}，请在「设备与互信」中查看")
        action = getattr(self.files.desk, "tray_network", None)
        if action:
            state = ("待接收文件" if self.pending else
                     "待确认互信" if self.trust and self.trust.pair and self.trust.pair.phase == "incoming" else
                     "有新动态" if self.unread else "IPv6 已连接" if self.route else
                     "等待连接" if self.session else "")
            action.setText("设备与互信" + (" · " + state if state else ""))

    def toggle_chat(self, opened):
        self.chat.setText("收起消息" if opened else "消息与文件")
        self.thread_view.setVisible(opened)
        if opened:
            self.unread = False
            self.update_tray()
            self.message.setFocus()

    def conversation(self, connected):
        self.chat.setVisible(connected)
        self.chat.setChecked(False)
        self.toggle_chat(False)
        if self.trust:
            self.trust.refresh()
        self.detail.setText("关闭设置后保持连接。断开或退出桌宠后清空会话。" if connected else
                            "只与可信好友分享邀请码。双方可见对方公网 IPv6。关闭设置后保持连接，点击「断开」结束。")

    def update_join(self):
        self.join.setEnabled(self.session is None and bool(self.code.text().strip()))

    def reset(self):
        self.create.show()
        self.code.show()
        self.code.setReadOnly(False)
        self.copy.hide()
        self.join.show()
        self.update_join()
        self.end.hide()
        self.pending = None
        self.filename.clear()
        self.offer.hide()
        self.progress.hide()
        self.file.setEnabled(False)
        self.message.clear()
        self.message.setEnabled(False)
        self.send.setEnabled(False)
        self.log.clear()
        self.unread = False
        self.conversation(False)
        self.update_tray()

    def join_peer(self):
        if self.join.isEnabled():
            self.start(self.code.text().strip())

    def start(self, code=""):
        if self.session is not None:
            return
        self.create.hide()
        self.join.hide()
        self.code.hide()
        self.end.show()
        self.status.setText("正在协商连接…")
        self.log.clear()
        try:
            self.session = DirectSession(self)
            self.session.notice.connect(self.on_notice)
            if code:
                self.session.join(code)
            else:
                self.session.create()
            self.update_tray()
        except ValueError as error:
            self.stop()
            self.code.setText(code)
            self.status.setText(wrap_long_words(str(error)))

    def stop(self):
        session, self.session = self.session, None
        job, self.job = self.job, ""
        self.route = self.short_id = ""
        self.busy = False
        if self.trust:
            self.files.pairing.routes.stop()
            self.trust.reset()
            self.files.devices_changed()
            if job:
                self.files.failed(job, "直连已断开，未确认送达。文件仍在暂存架。", False)
        if session is not None:
            session.stop()
            session.deleteLater()
        self.code.clear()
        self.reset()
        self.status.setText("已断开")

    @property
    def trusted(self):
        return bool(self.trust and self.trust.pair and self.trust.pair.trusted)

    @property
    def target_name(self):
        if self.files:
            peer = self.files.net.file_devices().get(self.files.pairing.routes.peer)
            if peer:
                return f"{peer.name} · IPv6"
        suffix = label_for(self.trust.pair.key) if self.trusted else self.short_id
        return f"IPv6 直连 · {suffix}"

    def send_delivery(self, route, job, path, role):
        if not self.session or not self.route or route != self.route:
            raise ValueError("直连已变化，请重新选择接收设备")
        if self.job or self.busy or not self.file.isEnabled():
            raise ValueError("请等待当前直连文件传输结束")
        self.session.send_file(path, job=job, courier=role)
        self.job = job
        self.file.setEnabled(False)
        self.log.appendPlainText(f"已请求干员送件　{Path(path).name}")

    def cancel_delivery(self, job):
        if self.job == job and self.session:
            try:
                self.session.cancel_delivery(job)
            except ValueError:
                self.stop()

    def copy_code(self):
        QApplication.clipboard().setText(self.code.text())
        self.copy.setText("已复制")

    def send_text(self):
        text = self.message.text()
        if self.session is None or not text.strip():
            return
        try:
            self.session.send_text(text)
            self.message.clear()
        except ValueError as error:
            self.status.setText(str(error))

    def send_file(self):
        session = self.session
        path, _ = QFileDialog.getOpenFileName(self, "选择要发送的文件")
        if path and self.session is session and self.file.isEnabled():
            try:
                session.send_file(path)
                self.log.appendPlainText(f"已请求发送　{Path(path).name}")
            except ValueError as error:
                self.status.setText(str(error))

    def answer(self, accept):
        # A file picker can run a nested event loop. Never apply consent to a later offer.
        pending = self.pending
        directory = QFileDialog.getExistingDirectory(self, "选择保存目录") if accept else ""
        if pending is None or self.pending is not pending:
            return
        try:
            if self.offer_token is None:
                self.session.answer(bool(directory), directory)
            else:
                self.session.answer(bool(directory), directory, token=self.offer_token)
            self.pending = None
            self.offer.hide()
            self.update_tray()
        except ValueError as error:
            self.status.setText(str(error))

    @Slot(str, object)
    def on_notice(self, kind, value):
        if self.session is None or self.sender() is not self.session:
            return
        if kind == "status":
            self.status.setText(wrap_long_words(value))
        elif kind == "code":
            self.code.setText(value)
            self.code.setReadOnly(True)
            self.code.show()
            self.copy.setText("复制邀请码")
            self.copy.show()
            self.status.setText(f"等待好友加入 · 邀请码 {EXPIRY}")
        elif kind == "connected":
            self.route = "ipv6:" + uuid4().hex
            self.short_id = value[:8]
            self.code.clear()
            self.code.hide()
            self.copy.hide()
            self.status.setText("已直连")
            self.conversation(True)
            self.log.appendPlainText(f"本次连接 · {self.short_id}　可把单个文件拖给主控干员送件。")
            self.message.setEnabled(True)
            self.send.setEnabled(True)
            self.file.setEnabled(True)
            self.update_tray("IPv6 好友已连接")
            if self.files:
                self.files.devices_changed()
        elif kind == "trust_ready" and self.trust:
            self.trust.start(value)
        elif kind == "trust" and self.trust and self.trust.pair:
            pair = self.trust.pair
            if isinstance(value, dict) and value.get("op") == "routes":
                self.files.pairing.routes.receive(value)
                return
            initial = pair.phase == "initial"
            incoming = pair.phase == "incoming"
            self.trust.run(lambda: self.trust.pair.receive(value))
            if self.trust.pair is pair and isinstance(value, dict):
                if initial and pair.phase != "initial" and value.get("routes") == 1:
                    self.files.pairing.routes.start(self.session)
                if not incoming and pair.phase == "incoming":
                    self.update_tray("收到 IPv6 互信申请")
        elif kind == "closed":
            self.stop()
            self.status.setText(wrap_long_words(value))
        elif kind in ("sent", "message"):
            sender = "我" if kind == "sent" else "好友"
            self.log.appendPlainText("\n".join(f"{sender}　{line}" for line in value.splitlines()))
            if kind == "message":
                if not self.chat.isChecked():
                    self.chat.setText("有新消息")
                self.update_tray("收到好友消息")
        elif kind == "busy":
            self.busy = value
            self.file.setEnabled(not value and not self.job)
            if not value:
                self.pending = None
                self.offer.hide()
                self.progress.hide()
                self.update_tray()
            if self.files:
                self.files.devices_changed()
        elif kind == "offer":
            name, size = value[:2]
            self.offer_token = value[2] if len(value) > 2 else None
            if self.trusted and self.offer_token is not None:
                try:
                    self.session.answer(True, self.files.directory, token=self.offer_token)
                except ValueError as error:
                    self.status.setText(str(error))
                return
            self.pending = object()
            source = value[3]+"送来文件" if len(value) > 3 and value[3] else "好友发来文件"
            self.filename.setText(f"{source} · {QLocale().formattedDataSize(size)}\n{wrap_long_words(name)}")
            self.offer.show()
            self.file.setEnabled(False)
            self.update_tray("收到待确认的文件")
        elif kind == "progress":
            done, total = value
            self.progress.setValue(done * 100 // total if total else 100)
            self.progress.show()
        elif kind == "delivery_progress" and self.job and value[0] == self.job:
            self.files.progress(*value)
        elif kind == "delivery_result" and self.job and value[0] == self.job:
            job, self.job = self.job, ""
            self.file.setEnabled(not self.busy)
            self.files.direct_result(job, value[1])
            self.files.devices_changed()
        elif kind == "delivery_arrived" and self.files:
            self.files.direct_arrival(self.target_name, *value)
        elif kind in ("received", "file_sent"):
            if kind == "received":
                self.log.appendPlainText(f"文件已保存至　{value}")
                self.update_tray("好友文件已保存")
            if self.trusted:
                self.trust.run(self.trust.pair.completed)
