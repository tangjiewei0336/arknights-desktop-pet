"""Drag the packaged desktop pet onto a real window on the Windows desktop."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import subprocess
import sys
import time

from PySide6.QtCore import QRect, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget


class Desktop:
    def __init__(self):
        self.pressed = False
        self.user = ct.WinDLL("user32", use_last_error=True)
        self.frame = ct.WinDLL("dwmapi").DwmGetWindowAttribute
        self.callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        self.user.EnumWindows.argtypes = [self.callback, wt.LPARAM]
        self.user.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
        self.user.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
        self.user.GetWindowRect.argtypes = [wt.HWND, ct.POINTER(wt.RECT)]
        self.user.IsWindowVisible.argtypes = [wt.HWND]
        self.user.WindowFromPoint.argtypes = [wt.POINT]
        self.user.WindowFromPoint.restype = wt.HWND
        self.user.GetAncestor.argtypes = [wt.HWND, wt.UINT]
        self.user.GetAncestor.restype = wt.HWND
        self.user.GetWindow.argtypes = [wt.HWND, wt.UINT]
        self.user.GetWindow.restype = wt.HWND
        self.user.GetCursorPos.argtypes = [ct.POINTER(wt.POINT)]
        self.user.SetCursorPos.argtypes = [ct.c_int, ct.c_int]
        self.user.mouse_event.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ct.c_size_t]
        self.frame.argtypes = [wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD]

    def windows(self, pid):
        """返回指定桌宠进程的可见窗口及其标题。"""
        windows = {}

        @self.callback
        def visit(hwnd, _):
            owner = wt.DWORD()
            self.user.GetWindowThreadProcessId(hwnd, ct.byref(owner))
            if owner.value == pid and self.user.IsWindowVisible(hwnd):
                title = ct.create_unicode_buffer(256)
                self.user.GetWindowTextW(hwnd, title, len(title))
                windows[hwnd] = title.value
            return True

        self.user.EnumWindows(visit, 0)
        return windows

    def rect(self, hwnd, *, frame=False):
        """返回物理像素坐标，宿主窗沿取 DWM 的可见窗框。"""
        bounds = wt.RECT()
        if frame:
            assert self.frame(hwnd, 9, ct.byref(bounds), ct.sizeof(bounds)) == 0
        else:
            assert self.user.GetWindowRect(hwnd, ct.byref(bounds))
        return QRect(bounds.left, bounds.top, bounds.right - bounds.left, bounds.bottom - bounds.top)

    def hit(self, hwnd, x, y):
        return self.user.GetAncestor(self.user.WindowFromPoint(wt.POINT(x, y)), 2) == hwnd

    def move(self, x, y):
        assert self.user.SetCursorPos(x, y), ct.WinError(ct.get_last_error())

    def button(self, down):
        if self.pressed != down:
            self.user.mouse_event(0x0002 if down else 0x0004, 0, 0, 0, 0)
            self.pressed = down


def wait_for(probe, message, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = probe()
        if result:
            return result
        QTest.qWait(25)
    raise AssertionError(message)


def grab(desktop, pet, floor, lift, tolerance):
    """从角色可命中的轮廓里选择靠近头部中心的抓点。"""
    for fraction in (.25, .38, .52) * 3:
        rect = desktop.rect(pet)
        hits = [(x, y) for y in range(rect.top(), rect.bottom() + 1, 5)
                for x in range(rect.left(), rect.right() + 1, 5)
                if desktop.hit(pet, x, y)]
        if not hits:
            QTest.qWait(150)
            continue
        top, bottom = min(y for _, y in hits), max(y for _, y in hits)
        row = min({y for _, y in hits}, key=lambda y: abs(y - (top + fraction * (bottom - top))))
        xs = sorted(x for x, y in hits if y == row)
        x = xs[len(xs)//2]
        desktop.move(x, row)
        if not desktop.hit(pet, x, row):
            continue
        desktop.button(True)
        QTest.qWait(60)
        desktop.move(x, row - lift)
        QTest.qWait(240)
        if desktop.rect(pet).top() < floor - tolerance:
            return bottom - top
        desktop.button(False)
    raise AssertionError(f"The mouse could not lift the pet from the desktop at y={floor}")


def silhouette_bounds(desktop, pet, stride):
    """Use the visible input shape to track a seat even when its viewport is clamped."""
    rect = desktop.rect(pet)
    bounds = QRect()
    for y in range(rect.top(), rect.bottom()+1, stride):
        for x in range(rect.left(), rect.right()+1, stride):
            if desktop.hit(pet, x, y):
                bounds = bounds.united(QRect(x, y, 1, 1))
    return bounds


def check(pid, *, role=None, gpu=False):
    app = QApplication([])
    assert app.platformName() == "windows", "The window seat check needs a Windows desktop"
    screen = app.primaryScreen()
    area = screen.availableGeometry()
    scale = screen.devicePixelRatio()
    tolerance = round(4 * scale)
    desktop = Desktop()
    cursor = wt.POINT()
    assert desktop.user.GetCursorPos(ct.byref(cursor))
    role = role or QSettings("ArknightsDesktopPet", "ArknightsDesktopPet").value("role") or "阿米娅"
    host = QWidget()
    host.setWindowTitle("Desktop pet window seat test")
    host.setGeometry(area.left() + area.width()//6, area.top() + area.height()//2,
                     area.width()*2//3, area.height()//4)
    host.show()
    host.raise_()
    host.activateWindow()
    try:
        hwnd = int(host.winId())
        pet = wait_for(lambda: next((w for w, title in desktop.windows(pid).items()
                                     if title == role), None),
                       f"Could not find the visible {role} window in process {pid}", timeout=12)
        if gpu:
            def gpu_follows_pet():
                return any(title.startswith(f"{role} · ") and title != f"{role} · Qt Quick"
                           and desktop.user.GetWindow(w, 4) == pet and desktop.rect(w) == desktop.rect(pet)
                           for w, title in desktop.windows(pid).items())

            wait_for(gpu_follows_pet, "The GPU viewport did not align with the pet before dragging")
        QTest.qWait(250)
        edge = desktop.rect(hwnd, frame=True)
        floor = desktop.rect(pet).top()
        lift = round(100 * scale)
        height = grab(desktop, pet, floor, lift, tolerance)

        def glow():
            for window in desktop.windows(pid):
                if window != pet:
                    rect = desktop.rect(window)
                    if (rect.width() >= edge.width()//2 and rect.height() <= 24 * scale and
                            abs(rect.center().y() - edge.top()) <= tolerance):
                        return window
            return None

        y = edge.top() - round(.4 * height)
        step = round(35 * scale)
        attempts = []
        for offset in (0, -step, step, -2*step, 2*step):
            desktop.move(edge.center().x(), y + offset)
            QTest.qWait(240)
            if glow():
                break
            attempts.append((y + offset, desktop.rect(pet).getRect()))
        else:
            windows = [(title, desktop.rect(hwnd).getRect()) for hwnd, title in desktop.windows(pid).items()]
            raise AssertionError(f"No edge highlight for host {edge.getRect()}, drags {attempts}, windows {windows}")
        desktop.button(False)
        wait_for(lambda: not glow(), "Window edge glow remained visible after release")
        QTest.qWait(850)
        seat = desktop.rect(pet)
        assert seat.top() < floor - lift, "The pet fell back to the desktop after release"
        if gpu:
            wait_for(gpu_follows_pet, "The GPU viewport did not follow the pet into the seat")
        stride = round(8 * scale)
        seated_body = silhouette_bounds(desktop, pet, stride)
        assert not seated_body.isEmpty(), "The pet did not have a visible seated shape"

        host.move(host.pos().x() + 44, host.pos().y() + 60)
        QTest.qWait(50)
        moved_edge = desktop.rect(hwnd, frame=True)
        delta = moved_edge.topLeft() - edge.topLeft()
        assert delta.y() > tolerance, "The test host did not move"

        def follows_host():
            if pet not in desktop.windows(pid):
                return False
            body = silhouette_bounds(desktop, pet, stride)
            offset = body.center() - seated_body.center() - delta
            return not body.isEmpty() and offset.manhattanLength() <= tolerance + 2*stride

        wait_for(follows_host, "The seated pet did not follow the host window")
        if gpu:
            wait_for(gpu_follows_pet, "The GPU viewport did not follow the moved host window")
        host.showMinimized()
        wait_for(lambda: pet in desktop.windows(pid) and abs(desktop.rect(pet).top() - floor) <= tolerance,
                 "The pet did not return to the desktop when the host was minimized")
        x = desktop.rect(pet).x()
        wait_for(lambda: abs(desktop.rect(pet).x() - x) > tolerance,
                 "The pet did not resume walking after landing")
        if gpu:
            wait_for(gpu_follows_pet, "The GPU viewport did not follow the pet back onto the desktop")
        print("Drag, edge highlight, seating, host movement, and return to walking passed.")
    finally:
        desktop.button(False)
        desktop.move(cursor.x, cursor.y)
        host.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--exe", type=Path, help="unpacked ArknightsDesktopPet.exe")
    target.add_argument("--pid", type=int, help="already running desktop pet")
    parser.add_argument("--role", help="role displayed by the pet when it differs from the saved setting")
    parser.add_argument("--gpu", action="store_true", help="verify the GPU viewport follows the input window")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("this check requires Windows")
    if args.pid:
        check(args.pid, role=args.role, gpu=args.gpu)
        return
    exe = args.exe.resolve(strict=True)
    # A hidden build console can otherwise hide the first Qt window.
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=1)  # SW_SHOWNORMAL
    app = subprocess.Popen([exe], cwd=exe.parent, startupinfo=startup)
    try:
        check(app.pid, role=args.role, gpu=args.gpu)
    finally:
        app.terminate()
        app.wait(timeout=15)


if __name__ == "__main__":
    main()
