"""Verify the real GPU-backed pet window on an interactive Windows desktop."""

from pathlib import Path
import argparse
import sys
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from benchmark_qt_quick import desktop_pixels, sprite_samples
from deskpet.desktop.quick_display import enable_gpu_display
from pet import Amiya, pet_window_flags
from windows_window_seat_smoke import Desktop, wait_for


def compare_silhouette(reference, actual):
    assert reference.size() == actual.size()
    reference = reference.convertToFormat(QImage.Format_RGBA8888)
    actual = actual.convertToFormat(QImage.Format_RGBA8888)
    a, b = bytes(reference.constBits())[3::4], bytes(actual.constBits())[3::4]
    overlap = sum(x >= 128 and y >= 128 for x, y in zip(a, b))
    union = sum(x >= 128 or y >= 128 for x, y in zip(a, b))
    assert union and overlap / union >= .95, "GPU and software outlines do not align"
    return overlap / union


def check(actor, backdrop):
    actor.timer.stop()
    area = QApplication.primaryScreen().availableGeometry()
    actor.root = QPointF(area.center().x(), area.bottom() - 16 + actor.ground_offset())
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
    reference = window.grabWindow()
    actor.redraw()
    assert display.draws_mesh, "The desktop pet did not switch to GPU geometry"
    mesh_image = window.grabWindow()
    silhouette_overlap = compare_silhouette(reference, mesh_image)
    if actor.owner:
        assert not display.badge_item.frame.isNull() and display.badge_item.isVisible(), "GPU visitor name label is missing"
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
    media = actor.buttons[0]
    wait_for(lambda: media.isVisible() and hit(pet, media.geometry().center()),
             "The hover media button did not receive native input")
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
    expected_actions = {"送回主人身边"} if actor.owner else {"设置", "退出桌宠"}
    assert expected_actions.issubset(actions), "The real context menu did not open"

    actor.set_mouse_passthrough(True)
    wait_for(lambda: window.isVisible() and hit(back, body), "Native pass-through did not enable")
    actor.set_mouse_passthrough(False)
    wait_for(lambda: window.isVisible() and hit(int(actor.winId()), body), "Native pass-through did not disable")
    actor.hide()
    assert not window.isVisible(), "The GPU viewport stayed visible after the pet hid"
    actor.show()
    wait_for(window.isVisible, "The GPU viewport did not restore with the pet")
    assert display.draws_mesh
    print(f"{display.backend} ({display.adapter}): {silhouette_overlap:.2%} silhouette overlap. "
          "Desktop pixels, native input, media, menu, and visibility passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", default="阿米娅")
    parser.add_argument("--guest", action="store_true", help="also verify the GPU visitor name label")
    parser.add_argument("--shared", action="store_true", help="verify walking pets in one transparent window")
    args = parser.parse_args()
    app = QApplication([])
    assert app.platformName() == "windows"
    enable_gpu_display(app)
    with tempfile.TemporaryDirectory() as temporary:
        settings = QSettings(str(Path(temporary) / "gpu.ini"), QSettings.IniFormat)
        if args.shared:
            check_shared(settings)
            return
        with patch("pet.QSettings", return_value=settings):
            actor = Amiya(args.role, owner=args.role if args.guest else "")
        backdrop = QWidget(None, pet_window_flags())
        try:
            check(actor, backdrop)
        finally:
            actor.close()
            actor.rig.close()
            backdrop.close()


def check_shared(settings):
    screen = QApplication.primaryScreen()
    area = screen.availableGeometry()
    backdrop = QWidget(None, pet_window_flags() & ~Qt.WindowStaysOnTopHint)
    backdrop.setStyleSheet("background: #1d6e2b")
    backdrop.setGeometry(area)
    backdrop.show()
    with patch("pet.QSettings", return_value=settings):
        actors = [Amiya("阿米娅"), Amiya("异客", owner="Visitor")]
    try:
        for index, actor in enumerate(actors):
            actor.timer.stop()
            actor.root = QPointF(area.left() + area.width() * (1 + 2*index) / 4, area.bottom() - 100)
            actor.show()
            actor.redraw()
        wait_for(lambda: all(actor.gpu_display.backend for actor in actors), "GPU did not initialize")
        for actor in actors:
            actor.redraw()
        views = [actor.gpu_display for actor in actors]
        window = views[0].view_window
        assert all(view.shared and view.view_window == window for view in views)
        assert window.geometry() == screen.geometry()
        wait_for(window.isExposed, "The shared GPU window did not become exposed")
        desktop = Desktop()
        back = int(backdrop.winId())
        ratio = window.devicePixelRatio()
        frame = window.grabWindow()
        screen_origin = desktop.rect(int(window.winId())).topLeft()
        for actor in actors:
            blank, body = sprite_samples(actor.frame, actor.size())
            origin = desktop.rect(int(actor.winId())).topLeft()
            blank, body = (origin + QPoint(round(p.x()*ratio), round(p.y()*ratio)) for p in (blank, body))
            assert desktop.hit(back, blank.x(), blank.y())
            assert desktop.hit(int(actor.winId()), body.x(), body.y())
            sample = frame.pixelColor(body - screen_origin)
            assert sample.alpha() >= 240, (actor.rig.name, body, screen_origin, sample.getRgb(),
                                          actor.geometry(), actor.gpu_display.content.position())

            def reached_desktop():
                bg, color = desktop_pixels((blank, body))
                return bg == 0x2b6e1d and all(abs((color >> shift & 255) - value) <= 2
                                              for shift, value in zip((0, 8, 16), sample.getRgb()))

            wait_for(reached_desktop, "The shared GPU window did not reach the Windows desktop")
        actors[0].mode = "hover"
        actors[0].redraw()
        assert not views[0].shared and views[0].window.isVisible() and views[1].shared
        assert views[0].window.transientParent() == actors[0].windowHandle()
        for actor in actors:
            actor.hide()
        assert not window.isVisible()
        print("Two pets shared one GPU window. Desktop pixels, native input, and private hover passed.")
    finally:
        for actor in actors:
            actor.close()
            actor.rig.close()
        backdrop.close()


if __name__ == "__main__":
    main()
