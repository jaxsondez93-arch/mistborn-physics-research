import tempfile
import unittest
from pathlib import Path

from run_capacity import MEASURE, RECORD, geometry_gates, reconstruct, template


class FiniteFloorTests(unittest.TestCase):
    def measure(self, *moves):
        hz = 120
        poses = template(5, ())
        fixed = b''.join(RECORD.pack(*p, 0, 0, 0) for p in poses[1:])
        first = RECORD.pack(*poses[0], 0, 0, 0) + fixed
        later = [RECORD.pack(*p, 0, 0, 0) + fixed for p in moves]
        with tempfile.TemporaryDirectory() as folder:
            trace = Path(folder) / 'poses.f32'
            trace.write_bytes(first + b''.join(later) + later[-1] * (round(MEASURE * hz) - len(later)))
            return reconstruct(trace, {'floor_width_m': 9., 'floor_depth_m': 7.,
                                       'floor_top_y_m': 0., 'floor_bottom_y_m': -.25},
                               'stack', len(poses), hz)

    def test_coin_leaves_side_before_falling(self):
        result = self.measure((4.60, .08, 0), (4.67, .04, 0), (4.67, -.30, 0))
        self.assertEqual(result['first_overhang']['step'], 1)
        self.assertEqual(result['first_floor_exit']['step'], 2)
        self.assertEqual(result['first_below_slab_off_floor']['step'], 3)
        self.assertEqual(result['peak_floor_overlap_m'], 0.)
        self.assertIsNone(result['first_slab_traversal'])
        self.assertFalse(geometry_gates(result)['containment'])

    def test_diagonal_corner_miss_is_not_an_overlapping_disk(self):
        # Both horizontal bounding intervals overlap, but the circle misses the corner.
        result = self.measure((4.62, .08, 3.62), (4.62, -.30, 3.62))
        self.assertEqual(result['first_floor_exit']['step'], 1)
        self.assertEqual(result['first_below_slab_off_floor']['step'], 2)
        self.assertIsNone(result['first_below_slab_over_floor'])
        self.assertIsNone(result['first_slab_traversal'])

    def test_overhanging_footprint_can_still_cross_slab(self):
        # Its center misses both extents, but part of the disk is over the corner.
        result = self.measure((4.60, .08, 3.60), (4.60, .01, 3.60), (4.60, -.30, 3.60))
        self.assertIsNone(result['first_floor_exit'])
        self.assertEqual(result['first_slab_traversal']['step'], 3)
        self.assertEqual(result['first_slab_traversal']['coin_index'], 1)
        self.assertGreater(result['peak_floor_overlap_m'], .02)
        self.assertFalse(geometry_gates(result)['no_slab_traversal'])

    def test_reentry_from_below_is_not_a_witnessed_crossing_and_still_fails(self):
        result = self.measure((4.70, .08, 0), (4.70, -.30, 0), (4.60, -.30, 0))
        self.assertEqual(result['first_below_slab_off_floor']['step'], 2)
        self.assertEqual(result['first_below_slab_over_floor']['step'], 3)
        self.assertIsNone(result['first_slab_traversal'])
        gates = geometry_gates(result)
        self.assertFalse(gates['no_slab_traversal'])
        self.assertFalse(gates['containment'])
