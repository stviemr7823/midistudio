"""Camera projection and framing witnesses."""

import unittest

import numpy as np

from types import SimpleNamespace, MethodType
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

        self.camera._playhead_sec = 3.0
        self.camera._measure_geometry = SimpleNamespace(
            starts=np.array([0.0, 2.0, 6.0, 9.0]),
            ends=np.array([2.0, 6.0, 9.0, 25.0]),
        )

        for name in (
            "_active_measure_interval",
            "_camera_center_x",
            "_visible_time_bounds",
        ):
            setattr(
                self.camera,
                name,
                MethodType(
                    getattr(SequenceViewport3D, name),
                    self.camera,
                ),
            )

    def matrix(self, aspect):
        return SequenceViewport3D._compute_vp_matrix(
            self.camera, aspect
        )

    def test_playhead_center(self):
        center = 0.0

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


    def test_measure_boundary_selection(self):
        self.camera._playhead_sec = 2.0
        self.assertEqual(
            self.camera._active_measure_interval(),
            (2.0, 6.0),
        )

        self.camera._playhead_sec = 6.0
        self.assertEqual(
            self.camera._active_measure_interval(),
            (6.0, 9.0),
        )

    def test_playhead_center_survives_orbit_and_zoom(self):
        for sec in (0.0, 3.0, 6.0, 22.0):
            self.camera._playhead_sec = sec

            point = np.array([
                0.0,
                0.8, 0.0, 1.0,
            ], dtype=np.float32)

            for yaw in (0.0, 90.0, 180.0, 270.0):
                for pitch in (12.0, 66.0, 85.0):
                    for distance in (8.0, 15.0, 48.0):
                        self.camera._yaw_deg = yaw
                        self.camera._pitch_deg = pitch
                        self.camera._distance = distance

                        clip = self.matrix(2.5) @ point

                        np.testing.assert_allclose(
                            clip[:2] / clip[3],
                            [0.0, 0.0],
                            atol=3e-6,
                        )

    def test_camera_stationary_during_playback(self):
        self.camera._playhead_sec = 0.0
        initial = self.matrix(2.5)

        # Cross several measure boundaries and seek.
        for sec in (
            0.1, 1.9, 2.0, 2.1,
            5.9, 6.0, 6.1,
            9.0, 15.0, 24.9, 3.0,
        ):
            self.camera._playhead_sec = sec

            self.assertEqual(
                self.camera._camera_center_x(), 0.0
            )

            np.testing.assert_array_equal(
                self.matrix(2.5), initial
            )

    def test_long_measure_not_culled(self):
        self.camera._playhead_sec = 22.0
        lower, upper = self.camera._visible_time_bounds()

        self.assertLessEqual(lower, 9.0)
        self.assertGreaterEqual(upper, 25.0)

    def test_empty_document_camera(self):
        self.camera._measure_geometry = SimpleNamespace(
            starts=np.array([]),
            ends=np.array([]),
        )

        self.assertIsNone(
            self.camera._active_measure_interval()
        )

        self.assertEqual(
            self.camera._camera_center_x(), 0.0
        )

        self.assertTrue(
            np.isfinite(self.matrix(2.5)).all()
        )


if __name__ == "__main__":
    unittest.main()
