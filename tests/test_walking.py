import math
import unittest
from unittest.mock import patch

from deskpet.animation.rig import DENSITY, Rig
from deskpet.animation.roster import ROSTER


class WalkingTest(unittest.TestCase):
    def test_wisdel_feet_stay_continuous_and_planted_across_walk_cycles(self):
        """验证维什戴尔走路循环交接时脚底连续并保持接地。"""
        role = "维什戴尔"
        rig = Rig(role)
        self.addCleanup(rig.close)
        gait = ROSTER[role].gait
        # The authored Move clip lasts eight seconds and contains six strides.
        samples = 8 * 60
        stride = gait.stride * rig.scale / DENSITY
        previous = None
        planted = [[], []]
        with patch.object(rig, "draw"):
            for frame in range(samples + 1):
                phase = (frame % samples) / samples
                rig.set_walk_phase(phase)
                rig.step(0., 0, 0., 0.)
                positions = tuple(zip(rig.support()[:2], rig.support(math.pi / 2)[:2]))
                if previous is not None:
                    for foot, last in zip(positions, previous):
                        self.assertLess(math.dist(foot, last), .024*stride)
                previous = positions
                for side, (x, _) in enumerate(positions):
                    offset = math.remainder(phase * gait.cycles - gait.left_midstance - .5 * side, 1.)
                    if abs(offset) <= .17:
                        # Cancel the body's travel to compare the support foot
                        # in desktop coordinates over each planted interval.
                        planted[side].append(x + offset * stride)
        for samples_on_floor in planted:
            self.assertLess(max(samples_on_floor) - min(samples_on_floor), .0024*stride)
