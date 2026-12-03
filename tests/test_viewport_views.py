"""Tests for pluggable 3D viewport view registry without an OpenGL context."""

import unittest
import numpy as np

from midi_studio.models import NOTE_DTYPE
from midi_studio.ui.viewport_views import (
    ViewportRenderContext,
    resolve_view_plugin,
    view_mode_labels,
)


class ViewportViewsTests(unittest.TestCase):

    def _ctx(self) -> ViewportRenderContext:
        return ViewportRenderContext(
            doc=None,
            playhead_sec=0.0,
            time_scale=1.6,
            lane_spacing=0.95,
            max_bar_height=3.2,
            x_min=-3.2,
            x_max=16.0,
            z_half=7.125,
            visible=(True,) * 16,
            muted=(False,) * 16,
            solo=(False,) * 16,
        )

    def test_default_and_lookup(self):
        labels = view_mode_labels()
        self.assertEqual(labels[0], "Velocity Bars")
        self.assertIn("Pitch Contour", labels)

        self.assertEqual(resolve_view_plugin("unknown").mode_id, "velocity_bars")
        self.assertEqual(resolve_view_plugin("Pitch Contour").mode_id, "pitch_contour")

    def test_velocity_bars_vs_pitch_contour_elevation(self):
        note = np.array([(0, 72, 90, 0, 480, 0.0, 0.5, 0)], dtype=NOTE_DTYPE)[0]
        ctx = self._ctx()

        vel_y, vel_h = resolve_view_plugin("velocity_bars").build_note_geometry(
            ctx, note, 0, 90.0, 0.5, 0.4, False
        )
        pitch_y, pitch_h = resolve_view_plugin("pitch_contour").build_note_geometry(
            ctx, note, 0, 90.0, 0.5, 0.4, False
        )

        self.assertEqual(vel_y, 0.0)
        self.assertGreater(vel_h, 2.0)
        self.assertGreater(pitch_y, 2.0)
        self.assertLess(pitch_h, 0.5)


if __name__ == "__main__":
    unittest.main()