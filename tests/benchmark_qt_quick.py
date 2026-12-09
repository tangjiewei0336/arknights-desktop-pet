"""Probe a Qt Quick pet window with pre-rendered Spine walk frames.

Run from the repository root: python tests/benchmark_qt_quick.py
Qt chooses its native graphics API. Set QSG_RHI_BACKEND to test another API.
Framebuffer alpha is checked on every platform. Windows also checks desktop
compositing and native mouse hit testing against a second window.
The measurement covers Qt raster composition, Quick scene-graph work, window
mask updates and frame swaps. The probe uses the basic render loop with VSync
disabled and the app's 60 Hz frame clock. GPU timings are asynchronous.
"""

import argparse
from functools import partial
import json
import os
from pathlib import Path
import sys
from time import perf_counter_ns

from PySide6.QtCore import QEventLoop, QPoint, QRect, QRectF, QSize, QTimer, Qt, qVersion
from PySide6.QtGui import QColor, QImage, QPainter, QRhiDriverInfo, QRegion, QTransform
from PySide6.QtQuick import QQuickGraphicsConfiguration, QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from benchmark_rendering import times_ms

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deskpet.animation.rig import DENSITY, Rig
from deskpet.animation.roster import ROSTER
from deskpet.desktop.frame_rate import FrameClock
from deskpet.desktop.quick_display import FrameImage
from pet import configure_linux_display, pet_window_flags, set_visible_shape, visible_region


BACKDROP_COLOR = QColor(29, 110, 43)


class SpriteItem(FrameImage):
    """把现有角色帧作为纹理交给 Qt Quick 场景图。"""

    def __init__(self, parent, size):
        super().__init__(parent)
        self.setSize(size)
        self.node_ms = []

    def updatePaintNode(self, node, data):
        start = perf_counter_ns()
        node = super().updatePaintNode(node, data)
        self.node_ms.append((perf_counter_ns() - start) / 1e6)
        return node


def walk_frames(role, ratio):
    rig = Rig(role)
    try:
        rig.set_render_density(ratio)
        rig.walk(True)
        result = []
        for _ in range(48):
            rig.step(1 / 60, 0, 0., 0.)
            result.append(rig.frame.convertToFormat(QImage.Format_ARGB32_Premultiplied))
        return QSize(rig.size // DENSITY, rig.size // DENSITY), result
    finally:
        rig.close()


def desktop_pixels(points):
    """读取测试窗体内的采样点，验证桌面合成的实际颜色。"""
    import ctypes
    from ctypes import wintypes

    user = ctypes.WinDLL("user32")
    user.GetDC.argtypes = [wintypes.HWND]
    user.GetDC.restype = wintypes.HDC
    user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    pixel = ctypes.WinDLL("gdi32").GetPixel
    pixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    pixel.restype = wintypes.DWORD
    dc = user.GetDC(None)
    if not dc:
        raise RuntimeError("Unable to sample desktop pixels")
    try:
        colors = tuple(pixel(dc, p.x(), p.y()) for p in points)
    finally:
        user.ReleaseDC(None, dc)
    if 0xffffffff in colors:
        raise RuntimeError("Desktop sampling is unavailable")
    return colors


def sprite_samples(frame, size):
    """选取背景和角色实体内部各一个逻辑坐标，供像素和命中检查共用。"""
    alpha = frame.scaled(size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    center = QRect(QPoint(), size).center()
    solid = min((QPoint(x, y) for y in range(0, size.height(), 3) for x in range(0, size.width(), 3)
                 if alpha.pixelColor(x, y).alpha() == 255),
                key=lambda p: (p - center).manhattanLength())
    blank = QPoint(4, 4)
    assert alpha.pixelColor(blank).alpha() == 0
    return blank, solid


def physical_samples(window, points):
    ratio = window.devicePixelRatio()
    return [QPoint(round(p.x() * ratio), round(p.y() * ratio)) for p in points]


def show_sprite(window, item, frame, samples):
    item.submit(frame)
    window.show()
    window.raise_()
    if not QTest.qWaitForWindowExposed(window, 5000):
        raise RuntimeError("Qt Quick did not expose the test window")
    captured = window.grabWindow()
    blank, solid = [captured.pixelColor(point) for point in physical_samples(window, samples)]
    assert blank.isValid() and blank.alpha() == 0, "Qt Quick lost the transparent background"
    assert solid.isValid() and solid.alpha() == 255, "Qt Quick lost the solid sprite sample"


def check_native_region(window, apply_mask, mask):
    """比较 Qt 与批量提交后实际安装的 Win32 区域。"""
    import ctypes as ct
    from ctypes import wintypes as wt

    create = ct.windll.gdi32.CreateRectRgn
    create.argtypes = [ct.c_int] * 4
    create.restype = wt.HRGN
    read = ct.windll.user32.GetWindowRgn
    read.argtypes = [wt.HWND, wt.HRGN]
    read.restype = ct.c_int
    equal = ct.windll.gdi32.EqualRgn
    equal.argtypes = [wt.HRGN, wt.HRGN]
    equal.restype = wt.BOOL
    delete = ct.windll.gdi32.DeleteObject
    delete.argtypes = [wt.HGDIOBJ]
    delete.restype = wt.BOOL
    hwnd = int(window.winId())
    expected, actual = create(0, 0, 0, 0), create(0, 0, 0, 0)
    try:
        assert expected and actual, "Unable to allocate test regions"
        set_visible_shape(window, mask)
        assert read(hwnd, expected), "Qt did not install the test region"
        window.setMask(QRegion())
        apply_mask(mask)
        assert read(hwnd, actual), "The candidate did not install the test region"
        assert equal(expected, actual), "The candidate region differs from Qt's native region"
    finally:
        if expected:
            delete(expected)
        if actual:
            delete(actual)


def check_windows_desktop(window, backdrop, item, frame, samples, mask, apply_mask):
    from windows_window_seat_smoke import Desktop, wait_for

    desktop = Desktop()
    background = int(backdrop.winId())
    origin = desktop.rect(background).topLeft()
    points = [origin + p for p in physical_samples(window, samples)]
    wait_for(lambda: all(desktop.hit(background, p.x(), p.y()) for p in points),
             "Test backdrop is covered or the interactive desktop is unavailable")
    background_pixel = BACKDROP_COLOR.red() | BACKDROP_COLOR.green() << 8 | BACKDROP_COLOR.blue() << 16
    backdrop_pixels = (background_pixel, background_pixel)
    wait_for(lambda: desktop_pixels(points) == backdrop_pixels, "The test backdrop did not reach the desktop")

    show_sprite(window, item, frame, samples)
    foreground = int(window.winId())

    def composed_sample():
        colors = desktop_pixels(points)
        return colors if colors[0] == backdrop_pixels[0] and colors[1] != backdrop_pixels[1] else None

    rendered = wait_for(composed_sample, "The desktop did not show both the sprite and the transparent background")
    assert desktop.hit(foreground, points[1].x(), points[1].y())
    bare_click_through = desktop.hit(background, points[0].x(), points[0].y())
    check_native_region(window, apply_mask, mask)
    check_native_region(window, apply_mask, QTransform(-1, 0, 0, 1, window.width(), 0).map(mask))
    apply_mask(QRegion())
    assert all(desktop.hit(background, p.x(), p.y()) for p in points), "The empty mask intercepts input"
    apply_mask(mask)
    wait_for(lambda: desktop.hit(background, points[0].x(), points[0].y()),
             "The window mask did not restore click-through at the transparent sample")
    assert desktop.hit(foreground, points[1].x(), points[1].y())
    assert desktop_pixels(points) == rendered, "The mask changed the sampled desktop colors"
    return {"alpha_composited": True, "bare_click_through": bare_click_through,
            "masked_click_through": True, "masked_sprite_hit": True,
            "same_native_region_as_qt": True, "empty_mask_click_through": True}


def check_window(window, item, frame, apply_mask):
    blank, solid = sprite_samples(frame, window.size())
    mask = visible_region(frame, window.size())
    assert not mask.contains(blank) and mask.contains(solid), "The mask does not match the sprite samples"
    if QApplication.platformName() != "windows":
        show_sprite(window, item, frame, (blank, solid))
        apply_mask(mask)
        return {"framebuffer_alpha": True, "native_desktop": None}
    backdrop = QWidget(None, pet_window_flags())
    backdrop.setStyleSheet(f"background: {BACKDROP_COLOR.name()}")
    backdrop.setGeometry(window.geometry())
    try:
        backdrop.show()
        desktop = check_windows_desktop(window, backdrop, item, frame, (blank, solid), mask, apply_mask)
        return {"framebuffer_alpha": True, "native_desktop": desktop}
    finally:
        backdrop.close()


def raster_composition(frames, size, ratio):
    """测量相同输入和变换的一次 QPainter 全帧合成。"""
    target = QImage(size * ratio, QImage.Format_ARGB32_Premultiplied)
    target.setDevicePixelRatio(ratio)
    rect = QRectF(QPoint(), size)
    samples = []
    for _ in range(3):
        for i, image in enumerate(frames):
            start = perf_counter_ns()
            target.fill(Qt.transparent)
            painter = QPainter(target)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            if i >= len(frames) // 2:
                painter.translate(size.width(), 0)
                painter.scale(-1, 1)
            painter.drawImage(rect, image)
            painter.end()
            samples.append((perf_counter_ns() - start) / 1e6)
    return times_ms(samples[len(frames):])


def measure_quick(window, item, frames, seconds, apply_mask):
    size = window.size()
    flip = QTransform(-1, 0, 0, 1, size.width(), 0)
    frame_index = 0
    completed_gpu_seconds = 0.0
    mask_ms, install_ms, gpu_ms, swaps = [], [], [], []
    clock = FrameClock(60)

    def advance():
        nonlocal frame_index
        image = frames[frame_index]
        mirrored = frame_index >= len(frames) // 2
        start = perf_counter_ns()
        mask = visible_region(image, size)
        if mirrored:
            mask = flip.map(mask)
        built = perf_counter_ns()
        apply_mask(mask)
        mask_ms.append((built - start) / 1e6)
        install_ms.append((perf_counter_ns() - built) / 1e6)
        item.submit(image, mirrored)
        frame_index = (frame_index + 1) % len(frames)

    def gpu_time():
        nonlocal completed_gpu_seconds
        chain = window.swapChain()
        if chain is not None:
            completed_gpu_seconds = chain.currentFrameCommandBuffer().lastCompletedGpuTime()

    def swapped():
        nonlocal completed_gpu_seconds
        swaps.append(perf_counter_ns())
        if completed_gpu_seconds > 0:
            gpu_ms.append(1000 * completed_gpu_seconds)
        completed_gpu_seconds = 0.0

    clock.frame.connect(advance)
    window.beforeRendering.connect(gpu_time, Qt.DirectConnection)
    window.frameSwapped.connect(swapped, Qt.DirectConnection)
    clock.start()
    loop = QEventLoop()
    deadline = QTimer()
    deadline.setTimerType(Qt.PreciseTimer)
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    series = (mask_ms, install_ms, item.node_ms, gpu_ms, swaps)
    try:
        deadline.start(500)
        loop.exec()
        offsets = [len(samples) for samples in series]
        deadline.start(round(1000 * seconds))
        loop.exec()
    finally:
        clock.stop()
        window.beforeRendering.disconnect(gpu_time)
        window.frameSwapped.disconnect(swapped)
    masks, installs, nodes, gpu, presents = [samples[offset:] for samples, offset in zip(series, offsets)]
    return {"mask_build_cpu_ms": times_ms(masks), "mask_install_cpu_ms": times_ms(installs),
            "texture_node_cpu_ms": times_ms(nodes),
            "gpu_frame_ms": times_ms(gpu) if len(gpu) >= 2 else None,
            "frame_swap_interval_ms": times_ms([(b - a) / 1e6 for a, b in zip(presents, presents[1:])])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=ROSTER, default="阿米娅")
    parser.add_argument("--seconds", type=float, default=3)
    parser.add_argument("--qt-mask", action="store_true", help="Use Qt's standard Windows mask submission for comparison")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 60:
        parser.error("--seconds must be between 1 and 60")
    os.environ["QSG_RENDER_LOOP"] = "basic"
    if sys.platform.startswith("linux"):
        configure_linux_display(os.environ)
    app = QApplication([])
    if app.platformName() in ("minimal", "offscreen"):
        parser.error("This probe needs a graphical desktop")
    QQuickWindow.setDefaultAlphaBuffer(True)
    window = QQuickWindow()
    surface = window.requestedFormat()
    surface.setSwapInterval(0)
    window.setFormat(surface)
    config = QQuickGraphicsConfiguration()
    config.setTimestamps(True)
    window.setGraphicsConfiguration(config)
    window.setFlags(pet_window_flags())
    window.setColor(QColor(0, 0, 0, 0))
    screen = app.primaryScreen()
    window.setScreen(screen)
    ratio = window.devicePixelRatio()
    size, frames = walk_frames(args.role, ratio)
    geometry = QRect(QPoint(), size)
    geometry.moveCenter(screen.availableGeometry().center())
    window.setGeometry(geometry)
    item = SpriteItem(window.contentItem(), size)
    apply_mask = partial(set_visible_shape, window)
    mask_submission = "qt"
    if app.platformName() == "windows" and not args.qt_mask:
        from deskpet.desktop.window_mask import WindowsQuickMask

        apply_mask = WindowsQuickMask(window).apply
        mask_submission = "win32_batch"

    try:
        checks = check_window(window, item, frames[0], apply_mask)
        rhi = window.rhi()
        if rhi is None:
            raise RuntimeError("Qt Quick did not initialize an RHI graphics backend")
        driver = rhi.driverInfo()
        adapter = bytes(driver.deviceName).decode("utf-8", errors="replace")
        software_names = ("llvmpipe", "softpipe", "swiftshader", "software rasterizer", "basic render driver")
        if (driver.deviceType == QRhiDriverInfo.DeviceType.CpuDevice
                or any(name in adapter.casefold() for name in software_names)):
            raise RuntimeError(f"{rhi.backendName()} selected a software adapter: {adapter}")
        raster = raster_composition(frames, size, ratio)
        quick = measure_quick(window, item, frames, args.seconds, apply_mask)
        print(json.dumps({"qt": qVersion(), "platform": app.platformName(), "backend": rhi.backendName(),
                          "role": args.role, "adapter": adapter,
                          "dpr": ratio, "source_pixels": frames[0].size().toTuple(),
                          "render_loop": "basic", "swap_interval": window.format().swapInterval(),
                          "mask_submission": mask_submission, "window": checks,
                          "raster_composition_ms": raster, "qt_quick": quick}))
    finally:
        window.close()


if __name__ == "__main__":
    main()
