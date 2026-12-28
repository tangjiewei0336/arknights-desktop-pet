"""Session-only consent, bounded error storage and manual Sentry submission."""
from collections import deque
import json
import os
import sys
import threading
from time import perf_counter
from typing import NamedTuple
from weakref import ref

from PySide6.QtCore import QFileDevice, QObject, QSaveFile, QTimer
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from deskpet.desktop import diagnostic_report as report, sentry_transport as sentry
from deskpet.desktop.frame_rate import FRAME_RATES


class Preview(NamedTuple):
    project: sentry.Project | None
    body: bytes
    revision: int | None  # None for performance. Local only, never serialized.


class Diagnostics(QObject):
    def __init__(self, directory):
        super().__init__()
        self.path = directory / "diagnostics-v1.json"
        self.project = sentry.project_from_dsn(os.getenv("ARKNIGHTS_PET_SENTRY_DSN", ""))
        self.enabled = False
        self.cleanup_failed = False
        self.status = ""
        self.desktop = None
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.sample)
        self._lock = threading.RLock()
        self._hooks = []
        self._epoch = None
        self._revision = 0
        self._posting = False
        self._dirty = False
        self._reply = self._preview = self._sending = None
        self._pending = None
        self._previous = None
        self._system = {}
        self._scenes = deque(maxlen=report.MAX_SCENES)
        self._groups = {}
        self._restore()

    def __enter__(self):
        return self

    def __exit__(self, kind, value, tb):
        # Python invokes sys.excepthook after the with block has unwound.
        if kind is not None:
            self.capture("fatal", kind, tb)
        self.close()

    def _restore(self):
        """An old report can be reviewed or cleared while off. Never restore consent."""
        try:
            if self.path.is_symlink() or not self.path.is_file():
                return
            with self.path.open("rb") as stream:
                data = stream.read(16385)
            if len(data) > 16384:
                raise ValueError
            state = json.loads(data)
            # Older checkouts stored an enabled flag here. It conveys no permission.
            if (type(state) is not dict or state.keys() not in ({"pending"}, {"pending", "enabled"})
                    or type(state.get("enabled", False)) is not bool):
                raise ValueError
            pending = state["pending"]
            if pending is not None and (not report.valid(pending) or "error" not in pending):
                raise ValueError
            self._pending = pending
        except (OSError, ValueError, RecursionError):
            self.cleanup_failed = True
            self.status = "本地记录无法验证，未加载。可重试清理。"

    def _save(self):
        """Atomically replace just the report. No consent flag, identifiers or raw exceptions."""
        if self._pending is not None and not report.valid(self._pending):
            return False
        data = json.dumps({"pending": self._pending}, allow_nan=False).encode("ascii")
        file = QSaveFile(str(self.path))
        if self.path.is_symlink() or not file.open(QSaveFile.WriteOnly):
            return False
        if sys.platform != "win32" and not file.setPermissions(
                QFileDevice.Permission.ReadOwner | QFileDevice.Permission.WriteOwner):
            file.cancelWriting()
            return False
        return file.write(data) == len(data) and file.commit()

    def _persist(self):
        try:
            return self._save()
        except Exception:
            return False

    def attach(self, desktop):
        self.desktop = desktop
        desktop.diagnostics = self
        if self.enabled:
            self.sample("start")
            self.timer.start()

    def _start(self):
        self._preview = None
        try:
            self._system = report.system_profile()
        except Exception:
            self._system = {}
        self.enabled = True
        epoch = self._epoch = object()
        main, thread = sys.excepthook, threading.excepthook

        def main_hook(kind, value, tb):
            self.capture("main", kind, tb, epoch=epoch)
            main(kind, value, tb)

        def thread_hook(args):
            self.capture("thread", args.exc_type, args.exc_traceback, epoch=epoch)
            thread(args)

        self._hooks = [(sys, main_hook, main), (threading, thread_hook, thread)]
        sys.excepthook, threading.excepthook = main_hook, thread_hook
        if self.desktop is not None:
            self.sample("start")
            self.timer.start()

    def set_enabled(self, enabled):
        with self._lock:
            if type(enabled) is not bool or enabled == self.enabled:
                return
            if enabled:
                self.status = "旧记录可能仍在磁盘，请重试清理。" if self.cleanup_failed else ""
                self._start()
            else:
                self._clear(resume=False)

    def close(self):
        """Revoke in memory before touching Qt. Normal exit preserves the pending snapshot."""
        with self._lock:
            self.enabled = False
            self._epoch = None
            self.timer.stop()
            for target, hook, previous in self._hooks:
                if target.excepthook is hook:
                    target.excepthook = previous
            self._hooks.clear()
            self._system = {}
            self._dirty = False
            self._previous = self._pending = self._preview = self._sending = None
            self._groups.clear()
            self._scenes.clear()
            if self._reply is not None:
                reply, self._reply = self._reply, None
                # Even a synchronous finished() during abort sees an invalidated request.
                try:
                    reply.abort()
                finally:
                    reply.manager().deleteLater()

    def clear(self):
        with self._lock:
            self._clear(resume=self.enabled)

    def _clear(self, resume):
        try:
            self.close()
        except Exception:
            # A deleted Qt reply must not prevent the disk cleanup attempt.
            self.status = "无法确认请求已中止。"
        else:
            self.status = ""
        self.cleanup_failed = not self._persist()
        if self.cleanup_failed:
            self.status += "采集已关闭，磁盘清理失败，旧报告可能仍在。请重试清理。"
        elif resume:
            self._start()
            self.status += "已清空本地诊断，继续采样。"
        else:
            self.status += "采集已关闭，本地诊断已清空。"

    def sample(self, event="scene"):
        """Use the same presented-frame counters as Settings. Never sum FPS across pets."""
        if not self.enabled or self.desktop is None:
            return
        try:
            desk = self.desktop
            actors = dict.fromkeys((desk.home, *desk.visitor_pets, *desk.leaving))
            visible = [pet for pet in actors if pet.isVisible() and not pet.isMinimized()
                       and not pet.fullscreen_hidden and pet.timer.isActive()]
            rate = desk.frame_rate
            if (len(visible) > report.MAX_PETS or type(rate) is not int or rate not in FRAME_RATES
                    or type(event) is not str or event not in report.EVENTS):
                self._previous = None
                return
            scene = {
                "event": event, "visible": len(visible), "limit": rate,
                "gpu": sum(bool(p.gpu_display and p.gpu_display.available) for p in visible),
                "resting": sum(p.mode in ("rest", "rise") for p in visible),
                "interacting": sum(p.mode in ("pair", "gesture") for p in visible),
            }
            with self._lock:
                if not self._scenes or self._scenes[-1] != scene:
                    self._scenes.append(scene)
                if event in ("scene", "start"):
                    self._measure(visible, rate)
        except (RuntimeError, AttributeError, TypeError):
            # A window may have been disposed while Qt unwinds a callback.
            self._previous = None

    def _measure(self, pets, rate):
        now = perf_counter()
        counts = {ref(p): p.rendered_frame_count for p in pets}
        previous = self._previous
        self._previous = (now, rate, counts)
        if not counts or previous is None:
            return
        then, limit, before = previous
        elapsed = now - then
        if limit != rate or before.keys() != counts.keys() or not .5 <= elapsed <= 2.5:
            return
        deltas = [counts[key] - before[key] for key in counts]
        if min(deltas) < 0 or max(deltas) > 240 * elapsed:
            return
        fps = sum(deltas) / (len(pets) * elapsed)
        key = len(pets), rate
        samples, total, minimum = self._groups.get(key, (0, 0., fps))
        self._groups[key] = samples + 1, total + fps, min(minimum, fps)

    def _summary(self):
        rows = [{"visible": count, "limit": limit, "mean": round(total / samples), "minimum": round(minimum)}
                for (count, limit), (samples, total, minimum) in sorted(self._groups.items())]
        return {"schema": 1, "system": self._system, "fps": rows}

    def capture(self, source, kind, tb, *, epoch=None):
        """Workers use only cached counts. Check the installing hook's epoch under the write lock."""
        try:
            with self._lock:
                if not self.enabled or (epoch is not None and epoch is not self._epoch):
                    return
                if any(kind is cls for cls in (SystemExit, KeyboardInterrupt, GeneratorExit)):
                    return
                if threading.current_thread() is threading.main_thread():
                    self.sample("failure")
                item = self._summary()
                item["error"] = report.failure(source, kind, tb, self._scenes)
                if not report.valid(item):
                    return
                if self.has_error and (report.SOURCES.index(item["error"]["source"]) <
                                       report.SOURCES.index(self._pending["error"]["source"])):
                    return
                # Even an identical recurrence invalidates a preview or an in-flight acknowledgement.
                self._revision += 1
                if self._pending == item and not self._dirty:
                    return
                self._pending = item
                was_dirty = self._dirty
                self._dirty = not self._persist()
                if self._dirty:
                    self.status = "本次报告仅在内存中，磁盘可能保留旧报告。"
                elif was_dirty or self.cleanup_failed:
                    self.cleanup_failed = False
                    self.status = "本次报告已保存在本机。"
        except Exception:
            # Never replace the original exception or prevent its hook.
            self.status = "无法保存本次错误报告。"

    @property
    def has_error(self):
        return self._pending is not None

    @property
    def sending(self):
        return self._posting or self._reply is not None

    def preview(self, error):
        with self._lock:
            if self.sending or not (error or self.enabled):
                return None
            item = self._pending if error else self._summary()
            if not report.valid(item):
                return None
            self._preview = Preview(self.project if self.enabled else None, sentry.event_bytes(item),
                                    self._revision if error else None)
            return self._preview

    def dismiss_preview(self):
        self._preview = None

    def send(self, preview):
        """A reviewed event is single-use, bound to its project and authorized session."""
        with self._lock:
            if (not self.enabled or self.sending or preview is None or preview is not self._preview
                    or self.project is None or self.project is not preview.project):
                return False
            self._preview = None
            if preview.revision is not None and (not self.has_error or self._revision != preview.revision):
                self.status = "错误报告已更新，请重新查看。"
                return False
            epoch = self._epoch
            self._posting = True
            manager = None
            try:
                manager = QNetworkAccessManager(self)
                reply = manager.post(sentry.request(self.project), sentry.envelope(preview.body))
                # A Qt callback can re-enter the GUI while post() is constructing its reply.
                if self._epoch is not epoch:
                    reply.abort()
                    manager.deleteLater()
                    return False
            except Exception:
                if manager is not None:
                    manager.deleteLater()
                if self._epoch is epoch:
                    self.status = "无法提交至 Sentry，未自动重试。"
                return False
            finally:
                self._posting = False
            self._sending = preview.revision
            self._reply = reply
            reply.finished.connect(self._finished)
            self.status = "正在发送本次预览…"
            return True

    def _finished(self):
        with self._lock:
            if self._reply is None or self.sender() is not self._reply:
                return
            reply, self._reply = self._reply, None
            reply.finished.disconnect(self._finished)
            sent, self._sending = self._sending, None
            code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            success = reply.error() == QNetworkReply.NoError and code is not None and 200 <= code < 300
            reply.manager().deleteLater()
            self.status = "Sentry 已接受本次请求。" if success else "发送失败，未自动重试。"
            if success and sent is not None and self._revision == sent:
                self._pending = None
                self._dirty = False
                self.cleanup_failed = not self._persist()
                if self.cleanup_failed:
                    self.status = "请求已成功，但磁盘清理失败，旧报告可能仍在。请重试清理。"
