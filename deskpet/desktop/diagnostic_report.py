"""Whitelist for local snapshots, checked again before constructing a Sentry event."""
from collections import deque
import os
from pathlib import Path
import re
import sys
from types import FunctionType

from PySide6.QtCore import QLibraryInfo, QSysInfo

from deskpet import ROOT
from deskpet.desktop.frame_rate import FRAME_RATES, FrameTimer


# Model codes describe a product shared by many machines. Never use a computer name,
# board ID, serial, arbitrary firmware text, or an unrecognized suffix as a fallback.
MODELS = frozenset({
    "MacBookAir9,1", "MacBookAir10,1", "MacBookPro16,1", "MacBookPro16,2", "MacBookPro16,3",
    "MacBookPro17,1", "MacBookPro18,1", "MacBookPro18,2", "MacBookPro18,3", "MacBookPro18,4",
    "Macmini9,1", "iMac21,1", "iMac21,2", "Mac13,1", "Mac13,2", "Mac14,2", "Mac14,3",
    "Mac14,5", "Mac14,6", "Mac14,7", "Mac14,8", "Mac14,9", "Mac14,10", "Mac14,12",
    "Mac14,13", "Mac14,14", "Mac14,15", "Mac15,3", "Mac15,4", "Mac15,5", "Mac15,6",
    "Mac15,7", "Mac15,8", "Mac15,9", "Mac15,10", "Mac15,11", "Mac15,12", "Mac15,13",
    "Mac16,1", "Mac16,2", "Mac16,3", "Mac16,5", "Mac16,6", "Mac16,7", "Mac16,8",
    "Mac16,9", "Mac16,10", "Mac16,11", "Mac16,12", "Mac16,13",
    "Surface Pro 8", "Surface Pro 9", "Surface Laptop 4", "Surface Laptop 5",
    "XPS 13 9310", "XPS 13 9320", "XPS 15 9520", "XPS 15 9530", "Latitude 5420",
    "Latitude 5430", "Latitude 5440", "Framework Laptop 13", "ROG Ally RC71L_RC71L",
})
CPU_FAMILIES = (
    *((rf"Apple M{n}(?: Pro| Max| Ultra)?", f"Apple M{n}") for n in range(1, 6)),
    *((rf"(?:\d{{1,2}}th Gen )?Intel(?:\(R\))? Core(?:\(TM\))? i{n}\b.*", f"Intel Core i{n}")
      for n in (3, 5, 7, 9)),
    (r"Intel(?:\(R\))? Core(?:\(TM\))? Ultra\b.*", "Intel Core Ultra"),
    *((rf"AMD Ryzen {n}\b.*", f"AMD Ryzen {n}") for n in (3, 5, 7, 9)),
    (r"AMD Ryzen AI\b.*", "AMD Ryzen AI"),
    (r"Snapdragon\(R\) X\b.*", "Snapdragon X"),
)
SYSTEM_FIELDS = {
    "release": {"2.8.0", "2.9.1", "3.0.0"},
    "os": {"macOS", "Windows", "Linux"},
    "arch": {"arm64", "x86_64"},
    "model": MODELS,
    "cpu": {family for _, family in CPU_FAMILIES},
    "logical_cpus": {"1-4", "5-8", "9-16", "17-32", "33+"},
    "python": {f"3.{n}" for n in range(10, 16)},
    "qt": {f"6.{n}" for n in range(8, 14)},
}


def _hardware():
    if sys.platform == "darwin":
        import ctypes as ct
        sysctl = ct.CDLL(None).sysctlbyname
        sysctl.argtypes = (ct.c_char_p, ct.c_void_p, ct.POINTER(ct.c_size_t), ct.c_void_p, ct.c_size_t)

        def read(name):
            buf = ct.create_string_buffer(256)
            size = ct.c_size_t(len(buf))
            if sysctl(name, buf, ct.byref(size), None, 0) == 0:
                return buf.value.decode("ascii")
            return ""

        return read(b"hw.model"), read(b"machdep.cpu.brand_string")
    if sys.platform == "win32":
        import winreg

        def read(key, field):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "HARDWARE\\DESCRIPTION\\System\\" + key) as node:
                    return winreg.QueryValueEx(node, field)[0]
            except OSError:
                return ""

        return read("BIOS", "SystemProductName"), read(r"CentralProcessor\0", "ProcessorNameString")
    if sys.platform.startswith("linux"):
        model = cpu = ""
        try:
            with open("/sys/class/dmi/id/product_name", encoding="ascii") as stream:
                model = stream.readline(128).rstrip("\n")
        except (OSError, UnicodeError):
            pass
        try:
            with open("/proc/cpuinfo", encoding="ascii", errors="replace") as stream:
                for line in stream:
                    if line.startswith("model name"):
                        cpu = line.partition(":")[2].strip()
                        break
        except OSError:
            pass
        return model, cpu
    return "", ""


def system_profile():
    """Only called after consent. Omit unavailable fields instead of guessing."""
    profile = {
        "os": {"darwin": "macOS", "win32": "Windows", "linux": "Linux"}.get(sys.platform),
        "arch": QSysInfo.currentCpuArchitecture(),
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "qt": ".".join(map(str, QLibraryInfo.version().segments()[:2])),
    }
    count = os.cpu_count()
    if count and count > 0:
        profile["logical_cpus"] = next(bucket for upper, bucket in (
            (4, "1-4"), (8, "5-8"), (16, "9-16"), (32, "17-32"), (count, "33+")) if count <= upper)
    try:
        profile["release"] = (ROOT / "packaging/VERSION").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        pass
    try:
        model, cpu = _hardware()
        if type(model) is str and model in MODELS:
            profile["model"] = model
        if type(cpu) is str and len(cpu) <= 160:
            for pattern, family in CPU_FAMILIES:
                if re.fullmatch(pattern, cpu):
                    profile["cpu"] = family
                    break
    except (OSError, AttributeError, ImportError, UnicodeError):
        pass
    return {key: value for key, value in profile.items() if value in SYSTEM_FIELDS[key]}


MODULES = {
    "__main__": "pet", "pet": "pet", "deskpet.animation.rig": "rig",
    "deskpet.desktop.frame_rate": "frames", "deskpet.desktop.quick_display": "display",
    "deskpet.desktop.mesh_display": "mesh", "deskpet.desktop.background": "background",
    "deskpet.network.roaming_ui": "desktop", "deskpet.desktop.settings": "settings",
    "deskpet.desktop.residents": "residents", "deskpet.animation.policy": "policy",
    "deskpet.desktop.manual_control": "controls", "deskpet.desktop.window_hang": "hang",
}
ERROR_TYPES = (AssertionError, AttributeError, IndexError, KeyError, MemoryError, NameError,
               OSError, FileNotFoundError, PermissionError, OverflowError, RecursionError,
               RuntimeError, TypeError, ValueError, ZeroDivisionError, ImportError, TimeoutError)
EVENTS = {"start", "scene", "failure", "draw", "present", "worker", "gpu", "mesh", "bench", "rebuild",
          "wheelchair", "effect"}
# One bounded slot. A recovered frame failure cannot displace an unhandled
# exception, and an exception escaping the desktop entry point wins over both.
SOURCES = ("render", "thread", "main", "fatal")
MAX_SCENES = 8
MAX_FRAMES = 12
MAX_PETS = 10


def error_type(kind):
    return next((cls.__name__ for cls in ERROR_TYPES if kind is cls), "other")


def _location(frame):
    # Require the actual imported namespace AND the registered function's code object.
    # A basename, a module prefix, or compile(..., "pet.py", ...) is insufficient.
    namespace = frame.f_globals
    name = namespace.get("__name__")
    if type(name) is not str or name not in MODULES:
        return None
    module = sys.modules.get(name)
    if module is None or vars(module) is not namespace:
        return None
    source = "pet" if name == "__main__" else name
    relative = Path(source.replace(".", "/") + ".py")
    code = frame.f_code
    if Path(namespace.get("__file__", "")) != ROOT / relative:
        return None
    filename = Path(code.co_filename)
    if filename != ROOT / relative and not (getattr(sys, "frozen", False) and filename == relative):
        return None
    parts = getattr(code, "co_qualname", code.co_name).split(".")
    if len(parts) == 2:
        owner = namespace.get(parts[0])
        if not isinstance(owner, type):
            return None
        namespace = vars(owner)
    elif len(parts) != 1:
        return None
    function = namespace.get(parts[-1])
    if isinstance(function, (staticmethod, classmethod)):
        function = function.__func__
    if type(function) is FunctionType and function.__code__ is code:
        return MODULES[name]
    return None


def failure(source, kind, tb, scenes):
    frames = deque(maxlen=MAX_FRAMES)
    while tb is not None:
        # Classify recovery independently of whether this build can verify the source location.
        if source == "main" and tb.tb_frame.f_code is FrameTimer.finish_frame.__code__:
            source = "render"
        module = _location(tb.tb_frame)
        if (module and 1 <= tb.tb_lineno <= 9999
                and any(line == tb.tb_lineno for _, _, line in tb.tb_frame.f_code.co_lines())):
            frames.append({"module": module, "line": tb.tb_lineno})
        tb = tb.tb_next
    return {"source": source, "type": error_type(kind), "frames": list(frames), "scenes": list(scenes)}


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _rows(rows, maximum, **fields):
    return (type(rows) is list and len(rows) <= maximum
            and all(type(row) is dict and row.keys() == fields.keys()
                    and all(check(row[key]) for key, check in fields.items()) for row in rows))


def _rate(value):
    return type(value) is int and value in FRAME_RATES


def valid(report):
    """Fail closed on stale or tampered reports, including extra nested keys and JSON booleans."""
    if type(report) is not dict or report.keys() not in (
            {"schema", "system", "fps"}, {"schema", "system", "fps", "error"}):
        return False
    profile = report["system"]
    if (not _integer(report["schema"], 1, 1) or type(profile) is not dict
            or not all(key in SYSTEM_FIELDS and type(value) is str and value in SYSTEM_FIELDS[key]
                       for key, value in profile.items())):
        return False
    if not _rows(report["fps"], MAX_PETS * len(FRAME_RATES),
                 visible=lambda n: _integer(n, 1, MAX_PETS), limit=_rate,
                 mean=lambda n: _integer(n, 0, 240), minimum=lambda n: _integer(n, 0, 240)):
        return False
    groups = {(row["visible"], row["limit"]) for row in report["fps"]}
    if len(groups) != len(report["fps"]) or any(row["minimum"] > row["mean"] for row in report["fps"]):
        return False
    if "error" not in report:
        return True
    error = report["error"]
    if type(error) is not dict or error.keys() != {"source", "type", "frames", "scenes"}:
        return False

    def count(n):
        return _integer(n, 0, MAX_PETS)

    return (error["source"] in SOURCES
            and error["type"] in ("other", *(cls.__name__ for cls in ERROR_TYPES))
            and _rows(error["frames"], MAX_FRAMES, module=lambda m: m in MODULES.values(),
                      line=lambda n: _integer(n, 1, 9999))
            and _rows(error["scenes"], MAX_SCENES, event=lambda e: type(e) is str and e in EVENTS,
                      visible=count, gpu=count, resting=count, interacting=count, limit=_rate)
            and all(row["gpu"] <= row["visible"] and row["resting"] + row["interacting"] <= row["visible"]
                    for row in error["scenes"]))
