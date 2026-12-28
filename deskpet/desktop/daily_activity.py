"""Opt-in daily counts, isolated from manual diagnostic reports. Runs under the desktop instance lock."""
from datetime import date
import json

from PySide6.QtCore import QObject, QSaveFile, QSettings, Qt, QTimer
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QMessageBox

from deskpet.desktop import sentry_transport as sentry


CHOICE = "privacy/dailyActivityV1"
OFF = "off"


class DailyActivity(QObject):
    def __init__(self, directory, settings, project):
        super().__init__()
        self.path = directory / "daily-active-v1.json"
        self.settings = settings
        self.project = project
        self.status = ""
        self.enabled = False
        self.retry_disable = False
        self._started = False
        self._generation = 0
        self._prompt = self._reply = None
        self._last_day = None
        self._timer = QTimer(self)
        self._timer.setInterval(60_000)
        self._timer.timeout.connect(self.check_day)

    @property
    def notice(self):
        if not self.project:
            return "未配置有效 Sentry DSN，不会上报活跃事件。"
        return (
            "用于估算每日活跃量。同意后会记住选择，从今天起，桌宠运行时每天自动向 Sentry "
            "发送一次 daily_active。只含固定事件名、级别和单次随机事件编号。"
            "不传用户或设备 ID、机型、帧率、日志或错误报告。\n"
            f"接收地址  {self.project.endpoint}\n"
            "接收方及网络代理可看到来源 IP。可随时在「设置 → 帮助与支持」关闭，"
            "已发出的事件无法撤回。拒绝不影响使用。崩溃诊断仍须单独预览并逐次确认。"
        )

    def _read_marker(self):
        if self.path.is_symlink():
            raise ValueError
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(257)
        except FileNotFoundError:
            return None
        if len(raw) > 256:
            raise ValueError
        data = json.loads(raw)
        if (type(data) is not dict or data.keys() != {"allowed", "day"}
                or type(data["allowed"]) is not bool or type(data["day"]) is not str):
            raise ValueError
        if data["day"]:
            self._last_day = date.fromisoformat(data["day"])
        return data["allowed"]

    def _write_marker(self, allowed, day):
        # Both this marker AND a project-specific preference are necessary. Either
        # successful opt-out write vetoes auto-send even if the other store fails.
        if self.path.is_symlink():
            return False
        body = json.dumps({"allowed": allowed, "day": day.isoformat() if day else ""}).encode("ascii")
        file = QSaveFile(str(self.path))
        return file.open(QSaveFile.WriteOnly) and file.write(body) == len(body) and file.commit()

    def _save_marker(self, allowed, day):
        try:
            return self._write_marker(allowed, day)
        except (OSError, RuntimeError):
            return False

    def _write_choice(self, value):
        try:
            self.settings.setValue(CHOICE, value)
            self.settings.sync()
            return self.settings.status() == QSettings.NoError
        except (OSError, RuntimeError):
            return False

    def start(self):
        if self._started:
            return
        self._started = True
        choice = self.settings.value(CHOICE)
        try:
            allowed = self._read_marker()
        except (OSError, ValueError, RecursionError):
            self._last_day = date.today()
            self.status = "本地统计记录异常，已关闭。重新启用后最早明天发送。"
            return
        if choice == OFF or allowed is False:
            return
        if not self.project:
            # Still let the user revoke a previously granted permission in Settings.
            self.enabled = allowed is True and isinstance(choice, str) and choice.startswith("https://")
            return
        if allowed is True and choice == self.project.endpoint and self.settings.status() == QSettings.NoError:
            self._activate()
            return
        box = self._prompt = QMessageBox()
        box.setWindowTitle("明日方舟桌宠 · 每日活跃统计")
        box.setTextFormat(Qt.PlainText)
        box.setText("允许每天自动发送一次活跃事件吗？")
        box.setInformativeText(self.notice)
        decline = box.addButton("不同意", QMessageBox.RejectRole)
        agree = box.addButton("同意并开启", QMessageBox.AcceptRole)
        box.setDefaultButton(decline)
        box.setEscapeButton(decline)
        box.setAttribute(Qt.WA_DeleteOnClose)

        def answered():
            if self._prompt is box:
                self._prompt = None
                self.set_enabled(box.clickedButton() is agree)

        box.finished.connect(answered)
        box.open()

    def set_enabled(self, enabled):
        if not self._started or type(enabled) is not bool or (enabled and not self.project):
            return
        if self._prompt is not None:
            box, self._prompt = self._prompt, None
            box.reject()
        self._stop()
        # Never let an error writing one veto prevent the other from being written.
        marker_ok = self._save_marker(enabled, self._last_day)
        choice_ok = self._write_choice(self.project.endpoint if enabled and marker_ok else OFF)
        self.retry_disable = False
        if enabled and marker_ok and choice_ok:
            self._activate()
        elif enabled:
            if marker_ok:
                self._save_marker(False, self._last_day)
            self.status = "无法保存同意，未开启每日统计。"
        elif marker_ok or choice_ok:
            self.status = "已关闭每日统计。"
        else:
            self.retry_disable = True
            self.status = "本次已停止，但关闭选择未保存。请重试关闭，否则下次启动可能仍会上报。"

    def _activate(self):
        self.enabled = True
        self.status = "已开启每日统计。"
        self._timer.start()
        self.check_day()

    def check_day(self):
        if not self._started or not self.enabled or self.project is None or self._reply is not None:
            return
        today = date.today()
        if self._last_day is not None and today <= self._last_day:
            return
        # Reserve before POST. A timeout or abrupt exit cannot tell us whether
        # Sentry received the request. Never retry a reserved day or backfill gaps.
        if not self._save_marker(True, today):
            self.status = "无法保存日期，未发送。"
            return
        self._last_day = today
        generation = self._generation
        manager = None
        try:
            manager = QNetworkAccessManager(self)
            reply = manager.post(sentry.request(self.project), sentry.envelope(sentry.daily_active_bytes()))
            if generation != self._generation:
                reply.abort()
                manager.deleteLater()
                return
            self._reply = reply
            reply.finished.connect(self._finished)
            self.status = "正在发送今日活跃事件…"
        except Exception:
            self._reply = None
            if manager is not None:
                manager.deleteLater()
            if self.enabled:
                self.status = "发送失败，今天不再重试。"

    def _finished(self):
        if self._reply is None or self.sender() is not self._reply:
            return
        reply, self._reply = self._reply, None
        code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        ok = reply.error() == QNetworkReply.NoError and code is not None and 200 <= code < 300
        reply.manager().deleteLater()
        self.status = "Sentry 已接受本次请求。" if ok else "发送失败，今天不再重试。"

    def _stop(self):
        self.enabled = False
        self._generation += 1
        self._timer.stop()
        if self._reply is not None:
            reply, self._reply = self._reply, None
            try:
                reply.abort()
                reply.manager().deleteLater()
            except RuntimeError:
                # A Qt object already being destroyed must not prevent saving a veto.
                pass

    def close(self):
        self._started = False
        if self._prompt is not None:
            box, self._prompt = self._prompt, None
            box.reject()
        self._stop()
