"""A detected fragment or a merged patch must not count as a complete Face."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from evaluate_large_surfaces import analyze_labels


class CompletenessTests(unittest.TestCase):
    def test_complete_face(self):
        rows = analyze_labels(np.ones(100, dtype=int), np.zeros(100, dtype=int), {1: "plane"}, ["plane"], 50)
        self.assertTrue(rows[0]["complete"])

    def test_half_fragments_are_detected_but_incomplete(self):
        rows = analyze_labels(np.ones(100, dtype=int), np.repeat([0, 1], 50), {1: "plane"}, ["plane", "plane"], 50)
        self.assertTrue(rows[0]["typed_detected_iou_0_5"])
        self.assertFalse(rows[0]["complete"])
        self.assertEqual(rows[0]["substantial_prediction_fragments"], 2)

    def test_merged_faces_fail_purity(self):
        rows = analyze_labels(np.repeat([1, 2], 50), np.zeros(100, dtype=int), {1: "plane", 2: "plane"}, ["plane"], 40)
        self.assertFalse(any(row["complete"] for row in rows))
        self.assertEqual(rows[0]["coverage"], 1)
        self.assertEqual(rows[0]["purity"], 0.5)

    def test_wrong_type_and_unassigned_fail(self):
        gt = np.ones(100, dtype=int)
        self.assertFalse(analyze_labels(gt, np.zeros(100, dtype=int), {1: "plane"}, ["cylinder"], 50)[0]["complete"])
        self.assertFalse(analyze_labels(gt, np.full(100, -1), {1: "plane"}, [], 50)[0]["complete"])


if __name__ == "__main__":
    unittest.main()
