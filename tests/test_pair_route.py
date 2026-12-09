import unittest
from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRect

from deskpet.animation.actions._route import PairRoute


class Screen:
    def __init__(self, geometry):
        self.rect = geometry

    def geometry(self):
        return self.rect

    def availableGeometry(self):
        return self.rect.adjusted(0, 20, 0, -10)

    def virtualSiblings(self):
        return self.siblings


class PairRouteTest(unittest.TestCase):
    def test_half_the_combined_width_and_continuous_projection_across_a_seam(self):
        left = Screen(QRect(0, 0, 1200, 800))
        right = Screen(QRect(1200, -200, 1600, 1030))
        mirror = Screen(right.geometry())
        left.siblings = right.siblings = [left, right, mirror]
        route = PairRoute(left, 1, 700., 50., 140.)
        self.assertEqual(route.distance, 1400.)
        pet = SimpleNamespace(root=QPointF(1203., 750.))
        self.assertEqual(route.viewport(pet, route.segments[1])[2], QPointF(1203., 780.))
        reverse = PairRoute(right, -1, 1500., 50., 140.)
        self.assertEqual(reverse.distance, 1400.)
        self.assertFalse(route.valid([left]))
