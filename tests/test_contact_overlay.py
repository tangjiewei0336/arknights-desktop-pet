import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QTransform
from PySide6.QtWidgets import QApplication, QWidget

from deskpet.desktop.contact_overlay import ContactOverlay


class PetView(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setGeometry(90, 80, 40, 40)
        self._body_bounds = self.rect()
        self.frame = QImage(self.size()*2, QImage.Format_ARGB32_Premultiplied)
        self.frame.setDevicePixelRatio(2.)
        self.frame.fill(Qt.transparent)
        painter = QPainter(self.frame)
        painter.fillRect(10, 13, 12, 3, Qt.white)
        painter.fillRect(10, 16, 12, 4, QColor(255, 255, 255, 128))
        painter.end()
        self.root = QPointF(120, 88)
        self.rig = self

    def basis(self):
        return QTransform().scale(-1, 1)

    def arm_bounds(self, side):
        return QRectF(12 if side else -12, 5, 7, 12)

    def paint_arm(self, painter, side):
        painter.fillRect(self.arm_bounds(side), Qt.red)


class ContactOverlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_masks_transformed_arm_with_passenger_alpha(self):
        carrier, passenger = PetView(), PetView()
        overlay = ContactOverlay()
        for window in (carrier, passenger, overlay):
            self.addCleanup(window.close)
        carrier.show()
        passenger.show()
        overlay.refresh(carrier, passenger, 1)
        self.assertTrue(overlay.isVisible())
        self.assertTrue(overlay.windowFlags() & Qt.WindowTransparentForInput)
        self.assertTrue(overlay.testAttribute(Qt.WA_ShowWithoutActivating))
        self.assertEqual(overlay.windowHandle().transientParent(), passenger.windowHandle())

        def pixel(x, y):
            ratio = overlay.frame.devicePixelRatio()
            return overlay.frame.pixelColor(int((x-overlay.x())*ratio), int((y-overlay.y())*ratio))

        self.assertEqual(pixel(104, 94), QColor(Qt.red))
        self.assertEqual(pixel(104, 97).alpha(), 128)
        self.assertEqual(pixel(104, 101).alpha(), 0)
        self.assertEqual(pixel(109, 94).alpha(), 0)

        carrier.root.setX(127)
        overlay.refresh(carrier, passenger, 1)
        self.assertEqual(pixel(104, 94).alpha(), 0)
        self.assertEqual(pixel(110, 94), QColor(Qt.red))

        carrier.root.setX(300)
        overlay.refresh(carrier, passenger, 1)
        self.assertFalse(overlay.isVisible())


if __name__ == "__main__":
    unittest.main()
