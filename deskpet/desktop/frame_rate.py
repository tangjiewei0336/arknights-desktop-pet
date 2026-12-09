"""Keep all active pets at a given frame rate on the same Qt wake-up."""
from functools import lru_cache
import math
from time import monotonic

from PySide6.QtCore import QMetaMethod, QObject, Qt, QTimer, Signal


FRAME_RATES = (30, 45, 60, 90, 120)
DEFAULT_FRAME_RATE = 60


class FrameClock(QTimer):
    """同帧更新所有角色，让 Qt 一次处理各个窗口的重绘请求。"""

    frame = Signal()

    def __init__(self, fps):
        super().__init__()
        self.fps = fps
        self.setTimerType(Qt.PreciseTimer)
        self.setSingleShot(True)
        self.timeout.connect(self._advance)

    def start(self):
        """从当前时刻重新计时，丢弃暂停前的帧时间。"""
        self._deadline = monotonic() + 1. / self.fps
        super().start(math.ceil(1000 / self.fps))

    def _advance(self):
        """累加精确帧间隔，抵消整数毫秒舍入误差，长时间停顿后不补帧。"""
        if not self.isSignalConnected(QMetaMethod.fromSignal(self.frame)):
            return
        now = monotonic()
        period = 1. / self.fps
        if now - self._deadline > period / 2:
            self._deadline = now
        self._deadline += period
        # 在绘制前预约下一帧，把所有角色的绘制耗时计入帧间隔。
        super().start(math.ceil((self._deadline - now) * 1000))
        self.frame.emit()


@lru_cache(maxsize=len(FRAME_RATES))
def _clock(fps):
    """每档只创建一个时钟，无订阅时在下一次唤醒自动停表。"""
    return FrameClock(fps)


class FrameTimer(QObject):
    """每个角色可独立暂停、离场和恢复，时钟不保留对角色的强引用。"""

    timeout = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        saved = str(parent.settings.value("frameRate", DEFAULT_FRAME_RATE))
        self.frame_rate = next((fps for fps in FRAME_RATES if str(fps) == saved), DEFAULT_FRAME_RATE)
        self._clock = None

    def set_frame_rate(self, fps):
        """切换帧率时保留暂停状态，避免唤醒已出访的角色。"""
        if not isinstance(fps, int) or fps not in FRAME_RATES:
            raise ValueError(f"不支持的帧率：{fps}")
        if fps == self.frame_rate:
            return
        active = self.isActive()
        self.stop()
        self.frame_rate = fps
        if active:
            self.start()

    def isActive(self):
        return self._clock is not None

    def start(self):
        if self._clock is None:
            self._clock = _clock(self.frame_rate)
            self._clock.frame.connect(self.timeout)
            if not self._clock.isActive():
                self._clock.start()

    def stop(self):
        if self._clock is not None:
            self._clock.frame.disconnect(self.timeout)
            self._clock = None
