"""Small deterministic geometry tests for provisional MONAI research viewer."""
import unittest

import numpy as np

from desktop.pipeline_viewer import candidate_location


class ProvisionalMappingTests(unittest.TestCase):
    def test_lps_world_center_to_dicom_row_column(self):
        # DICOM row axis X, column axis Y; 0.5mm in-plane, 2mm slice.
        first = np.asarray([-100.0, -200.0, -500.0])
        series = [
            (float(-500 + 2*k), None,
             first + np.array([0.0, 0.0, float(2*k)]),
             np.array([1.0, 0.0, 0.0]),
             np.array([0.0, 1.0, 0.0]),
             [0.5, 0.5], 512, 512)
            for k in range(4)
        ]
        slice_idx, col, row = candidate_location(
            [-90.0, -180.0, -496.0, 4.0, 4.0, 4.0], series)
        self.assertEqual(slice_idx, 2)
        self.assertAlmostEqual(col, 20)
        self.assertAlmostEqual(row, 40)

    def test_out_of_frame_center_rejected(self):
        series = [(-500, None, np.array([-100.0, -200.0, -500.0]),
                   np.array([1.0, 0.0, 0.0]),
                   np.array([0.0, 1.0, 0.0]), [0.5, 0.5], 512, 512)]
        with self.assertRaises(ValueError):
            candidate_location([-200, -180, -500, 2, 2, 2], series)


if __name__ == "__main__":
    unittest.main()
