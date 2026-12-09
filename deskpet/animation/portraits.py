"""Portraits shared by the operator and device pickers."""
from PySide6.QtGui import QPixmap

from deskpet.animation.role_assets import asset_path
from deskpet.animation.roster import ROSTER


def portrait(role):
    """按角色从可用的资源包载入头像。"""
    profile = ROSTER.get(role)
    if profile is None:
        return QPixmap()
    path = asset_path(role, f"portraits/{profile.asset}.png")
    return QPixmap(str(path)) if path.is_file() else QPixmap()
