"""Batch submission of a Qt Quick window's shape on Windows."""

import ctypes as ct
from ctypes import wintypes as wt
from struct import Struct, iter_unpack

from PySide6.QtCore import QByteArray, QDataStream, QIODevice, Qt
from PySide6.QtGui import QTransform


_QT_HEADER = Struct("<III")
_QT_REGION_RECTS = 10
_REGION_HEADER = Struct("<4I4i")
_RECT = Struct("<4i")


def _region_data(region):
    """从固定版本的 QDataStream 矩形列表生成 Win32 RGNDATA。"""
    encoded = QByteArray()
    stream = QDataStream(encoded, QIODevice.WriteOnly)
    stream.setVersion(QDataStream.Version.Qt_6_0)
    stream.setByteOrder(QDataStream.ByteOrder.LittleEndian)
    stream << region
    # Qt stores inclusive right/bottom coordinates. Win32 RECT excludes them.
    count = region.rectCount()
    size = count * _RECT.size
    raw = encoded.data()
    if (len(raw) != _QT_HEADER.size + size
            or _QT_HEADER.unpack_from(raw) != (size + 8, _QT_REGION_RECTS, count)):
        raise RuntimeError("Unexpected Qt QRegion stream format")
    left, top, right, bottom = region.boundingRect().getCoords()
    data = bytearray(_REGION_HEADER.size + size)
    _REGION_HEADER.pack_into(data, 0, _REGION_HEADER.size, 1, count, size, left, top, right + 1, bottom + 1)
    for i, (x1, y1, x2, y2) in enumerate(iter_unpack(_RECT.format, raw[_QT_HEADER.size:])):
        _RECT.pack_into(data, _REGION_HEADER.size + i * _RECT.size, x1, y1, x2 + 1, y2 + 1)
    return bytes(data)


class WindowsQuickMask:
    """将无边框 QWindow 的逻辑遮罩转换成一个 Win32 区域。"""

    def __init__(self, window):
        if not window.flags() & Qt.FramelessWindowHint:
            raise ValueError("A window with a frame needs a client-area offset")
        self.window = window
        user = ct.WinDLL("user32", use_last_error=True)
        gdi = ct.WinDLL("gdi32", use_last_error=True)
        self._set_region = user.SetWindowRgn
        self._set_region.argtypes = [wt.HWND, wt.HRGN, wt.BOOL]
        self._set_region.restype = ct.c_int
        self._create_region = gdi.ExtCreateRegion
        self._create_region.argtypes = [ct.c_void_p, wt.DWORD, ct.c_char_p]
        self._create_region.restype = wt.HRGN
        self._create_rect = gdi.CreateRectRgn
        self._create_rect.argtypes = [ct.c_int] * 4
        self._create_rect.restype = wt.HRGN
        self._delete_region = gdi.DeleteObject
        self._delete_region.argtypes = [wt.HGDIOBJ]
        self._delete_region.restype = wt.BOOL

    def apply(self, mask):
        hwnd = int(self.window.winId())
        ratio = self.window.devicePixelRatio()
        physical = QTransform.fromScale(ratio, ratio).map(mask)
        if physical.isEmpty():
            # A null HRGN would restore the full rectangle's hit area.
            native = self._create_rect(0, 0, 0, 0)
        else:
            data = _region_data(physical)
            native = self._create_region(None, len(data), data)
        if not native:
            raise ct.WinError(ct.get_last_error())
        if not self._set_region(hwnd, native, True):
            error = ct.get_last_error()
            self._delete_region(native)
            raise ct.WinError(error)
