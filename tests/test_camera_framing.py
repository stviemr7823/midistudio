"""Camera projection and framing witnesses."""

import unittest

import numpy as np

from types import SimpleNamespace
from midi_studio.ui.viewport_3d import SequenceViewport3D


class CameraFramingTests(unittest.TestCase):

    def setUp(self):
        self.camera = SimpleNamespace(
            _yaw_deg=-12.0,
            _pitch_deg=66.0,
            _distance=21.0,
            WINDOW_BACK_SEC=SequenceViewport3D.WINDOW_BACK_SEC,
            WINDOW_AHEAD_SEC=SequenceViewport3D.WINDOW_AHEAD_SEC,
            TIME_SCALE=SequenceViewport3D.TIME_SCALE,
        )

    def matrix(self, aspect):
        return SequenceViewport3D._compute_vp_matrix(
            self.camera, aspect
        )

    def test_time_window_center(self):
        center = (
            self.camera.WINDOW_AHEAD_SEC
            - self.camera.WINDOW_BACK_SEC
        ) * self.camera.TIME_SCALE * 0.5

        point = np.array(
            [center, 0.8, 0.0, 1.0],
            dtype=np.float32,
        )

        clip = self.matrix(2.5) @ point
        projected = clip[:3] / clip[3]

        np.testing.assert_allclose(
            projected[:2], [0.0, 0.0], atol=1e-6
        )

    def test_narrow_projection_compensation(self):
        standard = self.matrix(1.5)
        narrow = self.matrix(1.0)

        np.testing.assert_allclose(
            standard[0], narrow[0], atol=1e-6
        )

    def test_finite_projection(self):
        for aspect in (0.5, 1.0, 1.5, 2.0, 3.5):
            for yaw in (0.0, 90.0, 180.0, 270.0):
                for pitch in (12.0, 66.0, 85.0):
                    self.camera._yaw_deg = yaw
                    self.camera._pitch_deg = pitch

                    matrix = self.matrix(aspect)

                    self.assertEqual(matrix.shape, (4, 4))
                    self.assertTrue(
                        np.isfinite(matrix).all()
                    )

    def test_manual_zoom_remains_effective(self):
        initial = self.matrix(2.5)

        self.camera._distance = 15.0
        zoomed = self.matrix(2.5)

        self.assertFalse(np.allclose(initial, zoomed))


if __name__ == "__main__":
    unittest.main()
