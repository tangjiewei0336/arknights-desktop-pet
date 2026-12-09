"""Present desktop-pet frames in an input-transparent Qt Quick window."""

import os

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer, qInfo, qWarning
from PySide6.QtGui import QColor, QImage, QPainter, QRhiDriverInfo, QRegion
from PySide6.QtQuick import QQuickItem, QQuickWindow, QSGImageNode, QSGTexture
from PySide6.QtWidgets import QApplication, QWidget


_INPUT_OPACITY = 1 / 255


def enable_gpu_display(app):
    """在 Windows 桌面启用 Qt Quick 帧合成，保持 Python 场景图回调在 GUI 线程。"""
    if app.platformName() != "windows":
        return
    os.environ["QSG_RENDER_LOOP"] = "basic"
    QQuickWindow.setDefaultAlphaBuffer(True)
    app.setProperty("gpuPetDisplay", True)


class FrameImage(QQuickItem):
    """使用场景图纹理显示预乘透明度图像。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFlag(QQuickItem.Flag.ItemHasContents)
        self.frame = QImage()
        self.mirrored = False

    def submit(self, frame, mirrored=False):
        self.frame = frame
        self.mirrored = mirrored
        self.update()

    def updatePaintNode(self, node, data):
        if self.frame.isNull():
            return node
        if node is None:
            node = self.window().createImageNode()
            node.setOwnsTexture(True)
            node.setFiltering(QSGTexture.Filtering.Linear)
        node.setTexture(self.window().createTextureFromImage(self.frame))
        node.setRect(QRectF(0, 0, self.width(), self.height()))
        transform = QSGImageNode.TextureCoordinatesTransformFlag
        node.setTextureCoordinatesTransform(transform.MirrorHorizontally if self.mirrored else transform.NoTransform)
        return node


class PetFrameDisplay(QObject):
    """将实际桌宠帧交给 GPU，保留原窗体的输入命中、拖放和桌面层级。"""

    @classmethod
    def create(cls, widget, opacity):
        if QApplication.instance().property("gpuPetDisplay"):
            return cls(widget, opacity)
        return None

    def __init__(self, widget, opacity):
        super().__init__(widget)
        self.opacity = opacity
        self.available = True
        self.backend = None
        self.adapter = None
        self._frame = QImage()
        self._controls = ()
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.timeout.connect(self._sync)

        self.window = QQuickWindow()
        # The owner sets the stacking band, including when the pet sits on a host.
        self.window.setFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus
                             | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        surface = self.window.requestedFormat()
        surface.setSwapInterval(0)
        self.window.setFormat(surface)
        self.window.setColor(QColor(0, 0, 0, 0))
        self.item = FrameImage(self.window.contentItem())
        self.item.setOpacity(opacity)
        self.window.frameSwapped.connect(self._confirm_adapter)
        self.window.sceneGraphError.connect(self._fallback)
        self.widget.destroyed.connect(self.window.deleteLater)
        self.widget.windowTitleChanged.connect(self._set_title)
        self.widget.installEventFilter(self)
        self._set_title()
        self.widget.setWindowOpacity(_INPUT_OPACITY)

    @property
    def widget(self):
        return self.parent()

    def set_opacity(self, value):
        self.opacity = value
        if self.available:
            self.item.setOpacity(value)
        else:
            self.widget.setWindowOpacity(value)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QEvent.Hide, QEvent.Close):
            self._sync_timer.stop()
            self.window.hide()
            self.window.setTransientParent(None)
            self.window.destroy()
        elif self.available and kind in (QEvent.Show, QEvent.Move, QEvent.Resize, QEvent.WinIdChange,
                                         QEvent.WindowStateChange, QEvent.DevicePixelRatioChange):
            self._sync_timer.start(0)
        return False

    def present(self, frame, controls=()):
        if not self.available:
            return
        self._frame = frame
        self._controls = controls
        self._sync_timer.stop()
        self._sync()

    def _sync(self):
        if not self.available or not self.widget.isVisible() or self.widget.isMinimized() or self._frame.isNull():
            self.window.hide()
            return
        owner = self.widget.windowHandle()
        if owner is None:
            return
        if self.window.transientParent() != owner:
            self.window.setTransientParent(owner)
        if self.window.screen() != owner.screen():
            self.window.setScreen(owner.screen())
        geometry = self.widget.geometry()
        if self.window.geometry() != geometry:
            self.window.setGeometry(geometry)
        self.item.setSize(geometry.size())
        frame = self._frame
        buttons = [button for button in self._controls if button.isVisible()]
        if buttons:
            frame = frame.copy()
            painter = QPainter(frame)
            for button in buttons:
                button.render(painter, button.pos(), QRegion(), QWidget.RenderFlag.DrawChildren)
            painter.end()
        self.item.submit(frame)
        if not self.window.isVisible():
            self.window.show()

    def _set_title(self):
        self.window.setTitle(f"{self.widget.windowTitle()} · {self.backend or 'Qt Quick'}")

    def _confirm_adapter(self):
        if self.backend is not None or not self.available:
            return
        rhi = self.window.rhi()
        if rhi is None:
            self._fallback(None, "未找到 QRhi 图形后端")
            return
        driver = rhi.driverInfo()
        if driver.deviceType == QRhiDriverInfo.DeviceType.CpuDevice:
            self._fallback(None, "系统提供的是软件图形适配器")
            return
        self.backend = rhi.backendName()
        self.adapter = bytes(driver.deviceName).decode("utf-8", errors="replace")
        self._set_title()
        qInfo(f"桌宠 GPU 显示 {self.backend} ({self.adapter})")

    def _fallback(self, _error, message):
        if not self.available:
            return
        self.available = False
        self._sync_timer.stop()
        self.window.hide()
        self.widget.setWindowOpacity(self.opacity)
        self.widget.update()
        qWarning(f"桌宠显示已切换到 Qt Widgets：{message}")
