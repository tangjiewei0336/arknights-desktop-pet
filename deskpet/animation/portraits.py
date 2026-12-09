"""Portraits shared by the operator and device pickers."""
from PySide6.QtGui import QPixmap

from deskpet import ROOT
from deskpet.animation.roster import ROSTER


def portrait(role):
    """按角色载入并缓存用于选择界面或访客列表的头像。"""
    profile = ROSTER.get(role)
    if profile is None:
        return QPixmap()
    return QPixmap(str(ROOT / "assets" / "portraits" / f"{profile.asset}.png"))
