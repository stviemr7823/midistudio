"""Adaptive velocity viewport channel geometry witnesses."""

import unittest
from types import SimpleNamespace

import numpy as np

from midi_studio.ui.viewport_3d import (
    SequenceViewport3D,
    _channel_layout,
)


class VelocityChannelLayoutTests(unittest.TestCase):

    spacing = SequenceViewport3D.LANE_SPACING

    def layout(self, channels):
        return _channel_layout(channels, self.spacing)

    def test_solo_centered(self):
        positions, extent = self.layout([6])
        self.assertEqual(positions, {6: 0.0})
        self.assertGreater(extent, 0.0)

    def test_quartet_centered(self):
        positions, extent = self.layout([1, 2, 3, 4])

        self.assertEqual(list(positions), [1, 2, 3, 4])

        np.testing.assert_allclose(
            list(positions.values()),
            [-1.425, -0.475, 0.475, 1.425],
        )
        self.assertAlmostEqual(extent, 1.425)

    def test_nonconsecutive_channels(self):
        positions, extent = self.layout([0, 6, 15])

        self.assertEqual(list(positions), [0, 6, 15])

        np.testing.assert_allclose(
            list(positions.values()),
            [-0.95, 0.0, 0.95],
        )
        self.assertAlmostEqual(extent, 0.95)

    def test_full_channel_legacy_parity(self):
        positions, extent = self.layout(range(16))

        for ch in range(16):
            self.assertEqual(
                positions[ch],
                (ch - 7.5) * self.spacing,
            )

        self.assertEqual(extent, 7.5 * self.spacing)

    def test_order_and_duplicate_independence(self):
        self.assertEqual(
            self.layout([15, 6, 0, 6, 15, 0]),
            self.layout([0, 6, 15]),
        )

    def test_empty_document_geometry(self):
        positions, extent = self.layout([])
        self.assertEqual(positions, {})
        self.assertGreater(extent, 0.0)

    def test_invalid_channels_excluded(self):
        positions, _ = self.layout([-1, 2, 16])
        self.assertEqual(positions, {2: 0.0})

    def test_all_channel_counts_centered(self):
        for count in range(1, 17):
            with self.subTest(count=count):
                positions, extent = self.layout(range(count))
                values = list(positions.values())

                self.assertAlmostEqual(sum(values), 0.0)

                np.testing.assert_allclose(
                    np.diff(values),
                    self.spacing,
                )
                self.assertGreaterEqual(
                    extent, max(abs(v) for v in values)
                )

    def test_mix_does_not_rearrange_channels(self):
        positions, extent = self.layout([1, 2, 3, 4])

        viewport = SimpleNamespace(
            _channel_positions=positions,
            _channel_half_extent=extent,
            update=lambda: None,
        )

        visible = [True] * 16
        muted = [False] * 16
        solo = [False] * 16

        visible[1] = False
        muted[2] = True
        solo[3] = True

        SequenceViewport3D.set_channel_mix(
            viewport, visible, muted, solo
        )

        self.assertIs(
            viewport._channel_positions, positions
        )
        self.assertEqual(
            viewport._channel_half_extent, extent
        )
        self.assertEqual(viewport._visible, visible)
        self.assertEqual(viewport._muted, muted)
        self.assertEqual(viewport._solo, solo)


if __name__ == "__main__":
    unittest.main()
