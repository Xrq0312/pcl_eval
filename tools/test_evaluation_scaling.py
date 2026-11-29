"""Equivalence checks for histogram IoU and streamed proposal diagnostics."""
import unittest
from unittest.mock import patch

import numpy as np
import evaluate as ev


class EvaluationScalingTest(unittest.TestCase):
    def test_iou_random_sparse_ids_and_background(self):
        rng = np.random.default_rng(1337)
        for n in (0, 1, 100, 1000):
            for _ in range(10):
                gt = rng.choice([-1, 4, 1234567], n)
                pred = rng.choice([-1, 8, 90, 9999999], n)
                gids, pids, actual, gm, pm = ev.iou_matrix(gt, pred)
                expected = np.zeros_like(actual)
                for i, g in enumerate(gids):
                    for j, p in enumerate(pids):
                        expected[i, j] = np.count_nonzero((gt == g) & (pred == p)) / np.count_nonzero((gt == g) | (pred == p))
                np.testing.assert_array_equal(actual, expected)
                np.testing.assert_array_equal(ev.iou_matrix(gt, pred, False)[2], expected)
                for g in gids:
                    np.testing.assert_array_equal(gm[g], gt == g)
                for p in pids:
                    np.testing.assert_array_equal(pm[p], pred == p)

    def test_length_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            ev.iou_matrix(np.array([0]), np.array([]))

    def test_proposals_match_reference_and_evaluate_once(self):
        rng = np.random.default_rng(23)
        points = rng.normal(size=(300, 3))
        normals = rng.normal(size=(300, 3))
        normals[0] = 0
        gt = rng.choice([-1, 2, 9, 15, 99], len(points))
        primitives = {2: {"type": "plane"}, 9: {"type": "plane"},
                      15: {"type": "cylinder"}, 99: {"type": "cone"}}
        models = [
            {"type": "plane", "coefficients": [0, 0, 1, 0]},
            {"type": "plane", "coefficients": [1, 0, 0, 0],
             "local_scope_center": [0, 0, 0], "local_scope_radius": 1.0},
            {"type": "cylinder", "coefficients": [0, 0, 0, 0, 0, 1, 1]},
            {"type": "sphere", "coefficients": [0, 0, 0, 1]},
        ]
        for normal_input in (None, normals):
            config = {"distance": 0.5}
            with patch.object(ev, "proposal_support", wraps=ev.proposal_support) as support:
                actual = ev.proposal_best_ious(gt, primitives, models, points, normal_input, config)
                self.assertEqual(support.call_count, 3)
            for g, primitive in primitives.items():
                if primitive["type"] in ev.TARGET_TYPES:
                    self.assertEqual(actual[g], ev.best_typed_model_iou(
                        gt == g, primitive["type"], models, points, normal_input, config))


if __name__ == "__main__":
    unittest.main()
