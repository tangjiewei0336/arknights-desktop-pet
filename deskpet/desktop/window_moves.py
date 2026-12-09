"""Move a frame's Win32 input windows in a single native transaction."""

import ctypes as ct
from ctypes import wintypes as wt
from functools import lru_cache


@lru_cache(maxsize=1)
def _move_api():
    user = ct.WinDLL("user32")
    user.GetWindowRect.argtypes = [wt.HWND, wt.LPRECT]
    user.BeginDeferWindowPos.argtypes = [ct.c_int]
    user.BeginDeferWindowPos.restype = wt.HANDLE
    user.DeferWindowPos.argtypes = [wt.HANDLE, wt.HWND, wt.HWND, ct.c_int, ct.c_int,
                                   ct.c_int, ct.c_int, wt.UINT]
    user.DeferWindowPos.restype = wt.HANDLE
    user.EndDeferWindowPos.argtypes = [wt.HANDLE]
    return user


def move_input_windows(placements):
    """Use the existing physical origin for moves within each pet's screen."""
    if len(placements) < 2:
        return
    user = _move_api()
    moves = []
    rect = wt.RECT()
    for widget, target in placements:
        delta = target - widget.pos()
        if delta.isNull() or not widget.isVisible():
            continue
        window = widget.windowHandle()
        if window is None or window.screen() != widget.display:
            continue
        hwnd = int(widget.winId())
        if user.GetWindowRect(hwnd, ct.byref(rect)):
            scale = widget.devicePixelRatioF()
            moves.append((hwnd, rect.left + round(delta.x()*scale), rect.top + round(delta.y()*scale)))
    if len(moves) < 2:
        return
    batch = user.BeginDeferWindowPos(len(moves))
    for hwnd, x, y in moves:
        if not batch:
            return  # QWidget.move completes any move that was not applied.
        # NOSIZE | NOZORDER | NOACTIVATE | NOOWNERZORDER | NOSENDCHANGING
        batch = user.DeferWindowPos(batch, hwnd, None, x, y, 0, 0, 0x0615)
    if batch:
        user.EndDeferWindowPos(batch)
