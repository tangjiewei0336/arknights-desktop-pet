"""A walk through a vertical plane on a single desktop, in logical pixels."""
import math

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPen, QRadialGradient


def ease(t):
    """将零到一的进度平滑映射为传送门开合比例。"""
    t = max(0., min(1., t))
    return t*t*(3.-2.*t)


class FilePortal:
    """The two hosts expose opposite halves of the same direction of travel."""

    def __init__(self, screen_area, door_x, direction, height, entering):
        """在可用屏幕范围内确定传送门尺寸、朝向和可见侧。"""
        margin = min(18., screen_area.width()/4.)
        self.x = max(screen_area.left()+margin, min(screen_area.right()-margin, door_x))
        self.bottom = screen_area.bottom()-2.
        self.height = min(height*1.12+22., screen_area.height()-4.)
        self.width = max(18., height*.13)
        self.entering = entering
        self.visible_side = direction if entering else -direction
        self.elapsed = 0.
        self.remaining = 1.

    def corner(self, pet):
        """计算桌宠窗体的位置，使可见一侧保有足够的走路空间。"""
        area = pet.display.availableGeometry()
        # Give most of the window to the visible half of the stride.
        left = self.x - pet.width()*(.80 if self.visible_side < 0 else .20)
        return QPoint(round(max(area.left(), min(left, area.right()+1-pet.width()))),
                      max(area.top(), area.bottom()+1-pet.height()))

    def clip(self, widget):
        """返回门户平面一侧应显示角色的窗体局部裁剪矩形。"""
        x = self.x-widget.x()
        if self.visible_side < 0:
            return QRectF(0., 0., x, widget.height())
        return QRectF(x, 0., widget.width()-x, widget.height())

    def bounds(self, widget):
        """返回传送门在指定窗体中的绘制边界。"""
        return QRectF(self.x-widget.x()-self.width, self.bottom-widget.y()-self.height,
                      self.width*2., self.height+2.).toAlignedRect()

    def paint(self, painter, widget):
        """按开合进度绘制传送门的竖向光线、柔光和上升光点。"""
        strength = ease(self.elapsed/.27)*ease(self.remaining/.26)
        if strength <= 0.:
            return
        x = self.x-widget.x()
        mid = self.bottom-widget.y()-self.height*.5
        height = self.height*(.15+.85*strength)
        top, bottom = mid-height*.5, mid+height*.5
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        painter.setOpacity(strength)
        painter.save()
        painter.translate(x, mid)
        painter.scale(self.width, height*.5)
        glow = QRadialGradient(0., 0., 1.)
        for stop, rgba in ((0., (203,247,255,205)), (.08, (130,222,255,165)),
                           (.26, (81,194,251,73)), (.58, (77,173,237,25)), (1., (64,164,226,0))):
            glow.setColorAt(stop, QColor(*rgba))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QRectF(-1., -1., 2., 2.))
        painter.restore()
        line = QLinearGradient(x, top, x, bottom)
        for stop, alpha in ((0.,0), (.10,160), (.25,235), (.75,235), (.90,160), (1.,0)):
            line.setColorAt(stop, QColor(224,249,255,alpha))
        painter.setPen(QPen(line, 1.6))
        painter.drawLine(QPointF(x,top), QPointF(x,bottom))
        # A few rising motes make the fixed plane readable against light backgrounds.
        painter.setPen(Qt.NoPen)
        for i in range(5):
            t = (i/5. + self.elapsed*.42) % 1.
            sway = math.sin(math.tau*(t+.33*i))
            painter.setBrush(QColor(151,227,255,round(140*math.sin(math.pi*t)**2)))
            painter.drawEllipse(QPointF(x+sway*self.width*(.20+.30*t), bottom-height*t), 1.1, 1.7)
        painter.restore()
