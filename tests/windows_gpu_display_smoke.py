"""Verify the real GPU-backed pet window on an interactive Windows desktop."""

from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QPoint, QPointF, QSettings, QTimer
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from benchmark_qt_quick import desktop_pixels, sprite_samples
from deskpet.desktop.quick_display import enable_gpu_display
from pet import Amiya, pet_window_flags
from windows_window_seat_smoke import Desktop, wait_for


def check(actor, backdrop):
    actor.timer.stop()
    actor.root = QPointF(QApplication.primaryScreen().availableGeometry().center())
    actor.redraw()
    backdrop.setStyleSheet("background: #1d6e2b")
    backdrop.setGeometry(actor.geometry())
    backdrop.show()
    actor.show()
    actor.raise_()

    display = actor.gpu_display
    assert display is not None
    wait_for(lambda: display.backend, "The actual pet did not initialize its hardware display")
    desktop = Desktop()
    window = display.window
    pet = int(actor.winId())
    canvas = int(window.winId())
    back = int(backdrop.winId())
    assert desktop.rect(canvas) == desktop.rect(pet)
    assert desktop.user.GetWindow(canvas, 4) == pet
    blank, body = sprite_samples(actor.frame, actor.size())
    origin = desktop.rect(pet).topLeft()
    ratio = window.devicePixelRatio()

    def physical(point):
        return QPoint(round(point.x()*ratio), round(point.y()*ratio))

    def hit(hwnd, point):
        p = origin + physical(point)
        return desktop.hit(hwnd, p.x(), p.y())

    assert hit(back, blank) and hit(pet, body), "The display window changed desktop input routing"
    captured = window.grabWindow()
    assert captured.pixelColor(physical(blank)).alpha() == 0
    sample = captured.pixelColor(physical(body))
    assert sample.alpha() == 255
    expected = (0x2b6e1d, sample.red() | sample.green() << 8 | sample.blue() << 16)
    wait_for(lambda: desktop_pixels([origin + physical(blank), origin + physical(body)]) == expected,
             "The hardware-rendered frame did not reach the desktop")

    actor.mode = "hover"
    actor.hover_time = 1.2
    actor.redraw()
    QTest.qWait(60)
    media = actor.buttons[0]
    assert media.isVisible() and hit(pet, media.geometry().center())
    assert window.grabWindow().pixelColor(physical(media.geometry().center())).alpha() > 100

    actions = []

    def dismiss_menu():
        menu = QApplication.activePopupWidget()
        if isinstance(menu, QMenu):
            actions.extend(action.text() for action in menu.actions())
            menu.close()

    QTimer.singleShot(50, dismiss_menu)
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(QApplication.closeAllWindows)
    timeout.start(1000)
    try:
        QApplication.sendEvent(actor, QContextMenuEvent(QContextMenuEvent.Mouse, body, actor.mapToGlobal(body)))
    finally:
        timeout.stop()
    assert {"设置", "退出桌宠"}.issubset(actions), "The real context menu did not open"

    actor.set_mouse_passthrough(True)
    wait_for(lambda: window.isVisible() and hit(back, body), "Native pass-through did not enable")
    actor.set_mouse_passthrough(False)
    wait_for(lambda: window.isVisible() and hit(int(actor.winId()), body), "Native pass-through did not disable")
    actor.hide()
    assert not window.isVisible(), "The GPU viewport stayed visible after the pet hid"
    actor.show()
    wait_for(window.isVisible, "The GPU viewport did not restore with the pet")
    print(f"{display.backend} ({display.adapter}): desktop pixels, native input, media, menu, and visibility passed.")


def main():
    app = QApplication([])
    assert app.platformName() == "windows"
    enable_gpu_display(app)
    with tempfile.TemporaryDirectory() as temporary:
        settings = QSettings(str(Path(temporary) / "gpu.ini"), QSettings.IniFormat)
        with patch("pet.QSettings", return_value=settings):
            actor = Amiya("阿米娅")
        backdrop = QWidget(None, pet_window_flags())
        try:
            check(actor, backdrop)
        finally:
            actor.close()
            actor.rig.close()
            backdrop.close()


if __name__ == "__main__":
    main()
