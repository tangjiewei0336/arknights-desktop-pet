"""Draw furniture and the broom behind the current desktop sprites."""
import sys
from weakref import WeakSet

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QWidget


class BackgroundLayer(QWidget):
    """A painted prop layer that cannot receive mouse input."""

    visible_layers = WeakSet()

    def __init__(self, view, flags):
        super().__init__(view, flags | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.view = view
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        if sys.platform == "darwin":
            self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.source = QImage()
        self.opacity = 1.

    @classmethod
    def refresh_overlapping(cls, bounds):
        """Refresh occlusion when a nearby sprite moves, changes pose, or hides."""
        for layer in tuple(cls.visible_layers):
            if layer.geometry().intersects(bounds):
                layer.update()

    def foreground_views(self):
        pet = getattr(self.view, "pet", self.view)
        desktop = pet.desktop
        pets = (pet,) if desktop is None else (pet, desktop.home, *desktop.visitor_pets, *desktop.leaving)
        for actor in dict.fromkeys(pets):
            if actor.isVisible():
                yield actor
            if actor.edge_view is not None and actor.edge_view.isVisible():
                yield actor.edge_view

    def set_opacity(self, opacity):
        if self.opacity != opacity:
            self.setWindowOpacity(opacity)
            self.opacity = opacity

    def show_props(self, broom, transform, bench, clip, opacity):
        """Paint source props in viewport coordinates and crop their native window."""
        bounds = QRectF(bench[0]) if bench else QRectF()
        if broom:
            point, image = broom
            bounds = bounds.united(transform.mapRect(QRectF(point, image.deviceIndependentSize())))
        rect = bounds.intersected(QRectF(clip)).toAlignedRect()
        if rect.isEmpty() or not self.view.isVisible():
            self.hide()
            return

        geometry = rect.translated(self.view.pos())
        if self.geometry() != geometry:
            self.setGeometry(geometry)
        self.set_opacity(opacity)
        ratio = self.view.devicePixelRatioF()
        size = rect.size()*ratio
        if self.source.size() != size or self.source.devicePixelRatio() != ratio:
            self.source = QImage(size, QImage.Format_ARGB32_Premultiplied)
            self.source.setDevicePixelRatio(ratio)
        self.source.fill(Qt.transparent)
        painter = QPainter(self.source)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.translate(-rect.topLeft())
        painter.setClipRect(clip)
        if bench:
            target, image, weight = bench
            painter.setOpacity(weight)
            painter.drawImage(target, image)
            painter.setOpacity(1.)
        if broom:
            painter.setTransform(transform, True)
            painter.drawImage(*broom)
        painter.end()
        if not self.isVisible():
            self.show()
            self.visible_layers.add(self)
        self.update()

    def composed_frame(self):
        """Remove the actual foreground silhouettes, regardless of panel order."""
        frame = self.source.copy()
        if frame.isNull():
            return frame
        painter = QPainter(frame)
        painter.setCompositionMode(QPainter.CompositionMode_DestinationOut)
        for view in self.foreground_views():
            if not view.frame.isNull() and self.geometry().intersects(view._painted_bounds.translated(view.pos())):
                painter.drawImage(QPointF(view.pos()-self.pos()), view.frame)
        painter.end()
        return frame

    def hideEvent(self, event):
        self.visible_layers.discard(self)
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.drawImage(0, 0, self.composed_frame())
