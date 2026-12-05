"""Independent output audit counterexamples; no detector or GT required."""
import copy
import unittest
import numpy as np
from run_surface_instances_v10 import expand, validate_state
from audit_surface_instances_v10_lifecycle import audit


class InstanceAuditTests(unittest.TestCase):
    def fixture(self):
        xyz = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [1., 1., 0.]])
        labels = np.zeros(4, dtype=np.int32)
        model = {"type": "plane", "coefficients": [0., 0., 1., 0.], "points": 4, "rmse": 0.}
        state = {"schema": 1, "geometries": [{"id": 9, "type": "plane", "coefficients": model["coefficients"]}],
                 "instances": [{"id": 3, "geometry_id": 9, "fragments": [1, 2],
                                "domain": {"core_ranges": [[0, 1]], "boundary_ranges": [[1, 3]], "frontier_ranges": [], "anchor_ranges": [[0, 1]]}}],
                 "fragments": [{"id": 1, "instance_id": 3, "point_ranges": [[0, 2]]},
                               {"id": 2, "instance_id": 3, "point_ranges": [[2, 2]]}]}
        return {"models": [model], "surface_state": state}, labels, xyz

    def test_multiple_fragments_one_instance(self):
        prediction, labels, xyz = self.fixture()
        self.assertEqual(validate_state(prediction, labels, xyz), [0.])

    def test_bad_ranges(self):
        for ranges in ([[0, 3], [2, 1]], [[4, 1]], [[0, 0]], [[-1, 1]]):
            with self.assertRaises(ValueError):
                expand(ranges, 4)

    def test_duplicate_or_wrong_owner(self):
        for mode in ("duplicate", "wrong_owner", "wrong_support", "bad_rmse", "outside_core"):
            prediction, labels, xyz = self.fixture()
            if mode == "duplicate":
                prediction["surface_state"]["instances"][0]["fragments"].append(1)
            elif mode == "wrong_owner":
                prediction["surface_state"]["fragments"][0]["instance_id"] = 7
            elif mode == "wrong_support":
                prediction["surface_state"]["fragments"][1]["point_ranges"] = [[1, 2]]
            elif mode == "bad_rmse":
                prediction["models"][0]["rmse"] = 1.
            else:
                prediction["surface_state"]["instances"][0]["domain"]["core_ranges"] = [[4, 1]]
            with self.assertRaises(ValueError, msg=mode):
                validate_state(prediction, labels, xyz)

    def test_lifecycle_rejects_unknown_and_missing_receivers(self):
        prediction, _, _ = self.fixture()
        prediction["diagnostics"] = {"proposals": [{"audit_id": 7}, {"audit_id": 8}]}
        prediction["models"][0]["audit_id"] = 7
        prediction["surface_state"]["candidates"] = [
            {"audit_id": 7, "state": "output", "reason": "validated_instance"},
            {"audit_id": 8, "state": "merged", "reason": "joint_union_instance_3"}]
        self.assertEqual(audit(prediction)["unresolved"], 0)
        for state, reason in (("pending", ""), ("merged", "joint_union_instance_999"), ("output", "wrong")):
            invalid = copy.deepcopy(prediction)
            invalid["surface_state"]["candidates"][1].update(state=state, reason=reason)
            with self.assertRaises(ValueError):
                audit(invalid)


if __name__ == "__main__":
    unittest.main()
