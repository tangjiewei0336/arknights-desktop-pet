import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QTransform
from PySide6.QtWidgets import QApplication, QWidget

from deskpet.desktop.contact_overlay import ContactOverlay


class PetView(QWidget):
    def __init__(self):
        """构造带可控变换和透明画面的覆盖层测试替身。"""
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
        """返回角色替身用于接触测试的姿态变换。"""
        return QTransform().scale(-1, 1)

    def arm_bounds(self, side):
        """返回测试替身的手臂绘制边界。"""
        return QRectF(12 if side else -12, 5, 7, 12)

    def paint_arm(self, painter, side):
        """绘制固定颜色的测试手臂以便检查遮挡。"""
        painter.fillRect(self.arm_bounds(side), Qt.red)


class ContactOverlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """创建供图像和桌面覆盖层测试共用的 Qt 应用。"""
        cls.app = QApplication.instance() or QApplication([])

    def test_masks_transformed_arm_with_passenger_alpha(self):
        """验证经过变换的手臂覆盖只出现在与乘员有效像素重叠的地方。"""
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
            """读取覆盖层在指定像素坐标处的颜色。"""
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
