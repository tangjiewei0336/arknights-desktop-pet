"""Optional local face-to-face room. Keep WebGL and camera work out of Qt."""
from pathlib import Path
import sys

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QMessageBox

from deskpet import ROOT


def encounter_path():
    """Find only a complete companion beside the app or in the source build."""
    if sys.platform not in ("win32", "darwin"):
        return None
    if getattr(sys, "frozen", False):
        roots = [Path(sys.executable).parent]
        if sys.platform == "darwin":
            bundle = next((p for p in Path(sys.executable).parents if p.suffix == ".app"), None)
            if bundle:
                roots.insert(0, bundle.parent)
    else:
        roots = [ROOT.parent / "Deskpet-Encounter/dist", ROOT / "dist", ROOT]
    if sys.platform == "darwin":
        roots.extend([Path.home() / "Applications", Path("/Applications")])
    for root in roots:
        if sys.platform == "darwin":
            app = root / "DeskpetEncounter.app"
            if ((app / "Contents/MacOS/DeskpetEncounter").is_file() and
                    (app / "Contents/Resources/scene/index.html").is_file()):
                return app
            continue
        folders = [root / "Encounter"]
        # Only a source checkout follows the side-by-side development build.
        # Keep frozen deployments and configured research gateways unchanged.
        if (not getattr(sys, "frozen", False) and root == ROOT.parent / "Deskpet-Encounter/dist"
                and not (folders[0] / "engine/study-origin.txt").exists()):
            folders.insert(0, root / "Encounter-Embodied")
        for folder in folders:
            app = folder / "DeskpetEncounter.exe"
            if app.is_file() and (folder / "scene/index.html").is_file():
                return app
    return None


def open_encounter(parent=None, *, demo=False):
    """Start a detached room, allowing the interactive desktop loop to continue."""
    program = encounter_path()
    if program:
        if sys.platform == "darwin":
            args = [str(program)]
            if demo:
                args.extend(["--args", "--demo"])
            started, _pid = QProcess.startDetached("/usr/bin/open", args, str(program.parent))
        else:
            started, _pid = QProcess.startDetached(
                str(program), ["--demo"] if demo else [], str(program.parent))
        if started:
            return True
    QMessageBox.information(parent, "3D 会客室",
                            "未能打开会客室。请检查 Windows 的 Encounter 文件夹或 Mac 的 DeskpetEncounter.app 是否完整。")
    return False


def add_encounter_action(menu):
    """Keep the ordinary desktop and tray unchanged when the add-on is absent."""
    if encounter_path():
        return menu.addAction("3D 会客室", lambda: open_encounter(menu.parentWidget()))
    return None
