"""Small offline tests; no detector, dataset cache, build, or experiment process."""
import copy
import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from round03_diagnostics import (FIXED_COMMIT, ROOT, history, read_json, seal,
                                 snapshot, trace_events, verify_seal, write_report)
from round03_native_outputs import (indexed_gt, integer_labels, outputs,
                                    read_supports, safe_parameter_errors)


def explanation(coverage, purity=1., kind="sphere", identifier=1):
    return {"audit_id": identifier, "type": kind, "coverage": coverage, "purity": purity,
            "iou": 1 / (1 / coverage + 1 / purity - 1) if coverage and purity else 0.}


class AttributionTests(unittest.TestCase):
    def state(self, stage, coverage, ownership="exclusive"):
        return snapshot(stage, ownership, [explanation(coverage)], "sphere", "test")

    def test_potential_is_not_exclusive_fragmentation(self):
        state = snapshot("grown", "potential", [explanation(.99)] * 13, "sphere", "test")
        self.assertIsNone(state["exclusive_fragment_count"])
        self.assertEqual(state["potential_explanation_count"], 13)

    def test_recovery_and_refailure_both_retained(self):
        first, events = trace_events([self.state("initial", .6), self.state("joint_0", .99), self.state("final", .8)])
        self.assertEqual(first, "initial")
        self.assertEqual([e["kind"] for e in events if e["kind"] != "best_support_delta"], ["recovery", "failure_or_refailure"])

    def test_semantics_not_mixed_into_recovery(self):
        first, events = trace_events([self.state("initial", .6), self.state("grown", .99, "potential"), self.state("final", .8)])
        self.assertEqual(first, "initial")
        self.assertNotIn("recovery", [e["kind"] for e in events])
        self.assertIn("potential_witness_then_exclusive_failure", [e["kind"] for e in events])

    def test_top8_negative_requires_coverage_bound(self):
        models = [explanation(.99, .5, "plane")] * 8
        state = snapshot("initial", "exclusive", models, "sphere", "test", exhaustive=False)
        self.assertIsNone(state["adequate_same_type_support"])
        self.assertEqual(state["fragment_count_kind"], "lower_bound")
        state = snapshot("initial", "exclusive", [explanation(.6)] * 8, "sphere", "test", exhaustive=False)
        self.assertFalse(state["adequate_same_type_support"])

    def test_wrong_type_cannot_be_a_positive_witness(self):
        state = snapshot("initial", "exclusive", [explanation(1, 1, "plane")], "sphere", "test")
        self.assertIsNone(state["best_same_type"])
        self.assertFalse(state["adequate_same_type_support"])

    def test_purity_and_best_coverage_are_not_interchangeable(self):
        state = snapshot("initial", "exclusive", [explanation(1, .2), explanation(.96, .99, identifier=2)], "sphere", "test")
        self.assertEqual(state["best_same_type"]["audit_id"], 2)
        self.assertTrue(state["adequate_same_type_support"])

    def test_history_reuses_41_occurrences_and_54_runs(self):
        records, summary = history(ROOT)
        self.assertEqual((summary["historical_failure_occurrences"], summary["historical_distinct_scene_gt_faces"]), (41, 17))
        self.assertEqual((summary["focus_run_cases"], summary["focus_face_run_records"]), (54, 108))
        self.assertEqual(summary["failure_types"], {"cylinder": 29, "plane": 10, "sphere": 2})
        self.assertEqual(len(records), 149)
        self.assertTrue(all(r["source_commit"] is None for r in records))
        self.assertTrue(all(r["first_causal_failure_stage"] is None for r in records))
        self.assertTrue(all(r["wrong_merge"] is None for r in records))
        self.assertIn("not an exhaustive", records[0]["candidate_lifecycle"][0]["negative_evidence"])

    def test_axis_point_gauge_and_plane_sign(self):
        truth = {"type": "cylinder", "axis_point": [0, 0, 7], "axis_direction": [0, 0, 1], "radius": 2}
        model = {"type": "cylinder", "coefficients": [0, 0, -50, 0, 0, -1, 2]}
        self.assertEqual(safe_parameter_errors(truth, model)["axis_line_dist"], 0.)
        truth = {"type": "plane", "point": [0, 0, 2], "normal": [0, 0, 1]}
        self.assertEqual(safe_parameter_errors(truth, {"type": "plane", "coefficients": [0, 0, -1, 2]})["offset_dist"], 0.)

    def test_missing_parameters_are_unknown(self):
        self.assertIsNone(safe_parameter_errors({"type": "sphere", "has_params": False}, {"type": "sphere", "coefficients": [0, 0, 0, 1]}))

    def test_integer_label_validation(self):
        for labels in [[0, .5], [0, 2], [0, -2], [0, float("nan")]]:
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                integer_labels(labels, 2, 2)


class NativeFixtureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="round03_test_")
        self.root = Path(self.temp.name)
        self.sample, self.run = self.root / "sample", self.root / "run"
        self.sample.mkdir()
        self.run.mkdir()
        self.prefix = self.run / "out"
        (self.sample / "gt_labels.csv").write_text("point_index,instance_id\n0,7\n1,7\n2,7\n3,7\n4,8\n5,8\n6,8\n7,8\n")
        self.dump(self.sample / "metadata.json", {"num_points": 8, "resolution": [1024, 1024]})
        self.dump(self.sample / "gt_primitives.json", {"primitives": [
            {"instance_id": 7, "type": "plane", "normal": [0, 0, 1], "point": [0, 0, 0]},
            {"instance_id": 8, "type": "other", "has_params": False}]})
        model = {"id": 0, "audit_id": 42, "type": "plane", "coefficients": [0, 0, 1, 0], "points": 8,
                 "rmse": 0, "fit_threshold": .1, "proposal_source": "global", "parent_model": -1}
        self.meta = {"models": [model], "config": {"distance": .1, "normal_angle_deg": 25},
                     "diagnostics": {"proposals": [model], "candidate_audit": [{"id": 42, "event": "selection_kept", "winning_support": 8}]}}
        self.dump(Path(str(self.prefix) + "_primitives.json"), self.meta)
        lines = ["point_index,x,y,z,normal_x,normal_y,normal_z,primitive_id"]
        lines += [f"{i},{i},0,0,0,0,1,0" for i in range(8)]
        Path(str(self.prefix) + "_labels.csv").write_text("\n".join(lines) + "\n")
        self.dump(self.run / "run.json", {"finished": True, "fingerprint": {"command": ["fixture only"]}})
        self.plan = {"producer_finished": True, "runs": [{"status": "complete", "role": "current_fixed", "source_commit": FIXED_COMMIT,
                     "scene": "fixture", "seed": 1337, "config_id": "after_lm", "sample": "sample", "prefix": "run/out", "run_file": "run/run.json"}]}
        self.plan_path = self.root / "plan.json"
        self.dump(self.plan_path, self.plan)

    def tearDown(self):
        self.temp.cleanup()

    def dump(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def sealed(self):
        return seal(self.plan_path, self.root / "sealed.json")

    def test_completed_native_csv_end_to_end(self):
        manifest = self.sealed()
        verify_seal(manifest)
        records = outputs(manifest, self.root / "report")
        self.assertEqual(len(records), 1)
        row = records[0]
        self.assertEqual(row["official_final"]["coverage"], 1.)
        self.assertEqual(row["official_final"]["purity"], .5)  # other GT must count as pollution
        self.assertFalse(row["official_final"]["complete"])
        self.assertIsNone(row["wrong_merge"])  # pollution != proven merge operation
        self.assertEqual(row["first_observed_failure_stage"], "final")
        self.assertIsNone(row["first_causal_failure_stage"])
        self.assertEqual(len(row["candidate_lifecycle"]), 1)
        self.assertEqual(len(row["candidate_snapshots"]), 1)
        write_report(self.root / "report", records, {})
        self.assertTrue((self.root / "report/stage_metrics.csv").exists())

    def test_npz_without_observations_keeps_candidate_unknown(self):
        Path(str(self.prefix) + "_labels.csv").unlink()
        np.savez(self.run / "labels.npz", labels=np.zeros(8, dtype=np.int32))
        self.plan["runs"][0]["labels_npz"] = "run/labels.npz"
        self.dump(self.plan_path, self.plan)
        records = outputs(self.sealed(), self.root / "report")
        self.assertEqual(records[0]["candidate_snapshots"], [])
        self.assertIn("producer reported", records[0]["official_final"]["rmse_evidence"])

    def test_npz_premerge_is_retained_without_csv(self):
        Path(str(self.prefix) + "_labels.csv").unlink()
        np.savez(self.run / "labels.npz", labels=np.zeros(8,dtype=np.int32),premerge=np.zeros(8,dtype=np.int32))
        self.plan["runs"][0]["labels_npz"]="run/labels.npz"
        self.meta["premerge_models"]=self.meta["models"]
        self.dump(Path(str(self.prefix)+"_primitives.json"),self.meta);self.dump(self.plan_path,self.plan)
        row=outputs(self.sealed(),self.root/"report")[0]
        self.assertEqual([s["stage"] for s in row["stages"]],["pre_surface","final"])
        self.assertIn(":premerge",row["stages"][0]["evidence"])

    def test_stage_supports_and_exact_point_transfers(self):
        stage = Path(str(self.prefix) + "_stage_initial")
        m = {**self.meta["models"][0], "points": 4}
        self.dump(stage.with_suffix(".json"), [m])
        np.array([0, 0, 0, 0, -1, -1, -1, -1], dtype="<i4").tofile(stage.with_suffix(".labels.bin"))
        stage.with_suffix(".supports.bin").write_bytes(struct.pack("<Q4i", 4, 0, 1, 2, 3))
        rows = outputs(self.sealed(), self.root / "report")
        changes = [e for e in rows[0]["events"] if e["kind"] == "selected_best_support_transfer"]
        self.assertEqual(changes[0]["all_points_entered"], 4)
        self.assertEqual(changes[0]["gt_points_entered"], 0)
        self.assertEqual(rows[0]["first_observed_failure_stage"], "final")

    def test_changed_file_is_rejected_after_seal(self):
        manifest = self.sealed()
        self.dump(self.run / "run.json", {"changed": True})
        with self.assertRaisesRegex(ValueError, "changed"):
            verify_seal(manifest)

    def test_unsealed_path_substitution_rejected(self):
        manifest = self.sealed()
        manifest["runs"][0]["prefix"] += "_different"
        with self.assertRaisesRegex(ValueError, "not sealed"):
            verify_seal(manifest)

    def test_incomplete_or_wrong_commit_rejected(self):
        for key, value in [("status", "running"), ("source_commit", "a" * 40)]:
            plan = copy.deepcopy(self.plan)
            plan["runs"][0][key] = value
            self.dump(self.plan_path, plan)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.sealed()

    def test_producer_finished_required(self):
        self.plan["producer_finished"] = False
        self.dump(self.plan_path, self.plan)
        with self.assertRaises(ValueError):
            self.sealed()

    def test_disjoint_destination_required(self):
        with self.assertRaises(ValueError):
            outputs(self.sealed(), self.run / "report")
        with self.assertRaises(ValueError):
            seal(self.plan_path, self.run / "sealed.json")

    def test_corrupt_support_binaries(self):
        path = self.root / "supports.bin"
        for raw in [b"", struct.pack("<Q", 99), struct.pack("<Q", 2) + b"0", struct.pack("<Q2i", 2, 0, 0), struct.pack("<Q1i", 1, -1), struct.pack("<Q1i", 1, 8), struct.pack("<Q", 0) + b"x"]:
            path.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                read_supports(path, [{"points": 1}], 8)

    def test_gt_order_rejected(self):
        path = self.sample / "gt_labels.csv"
        path.write_text("point_index,instance_id\n1,7\n0,7\n")
        with self.assertRaises(ValueError):
            indexed_gt(path)

    def test_final_count_mismatch_is_evidence_not_silent_repair(self):
        self.meta["models"][0]["points"] = 7
        self.dump(Path(str(self.prefix) + "_primitives.json"), self.meta)
        row = outputs(self.sealed(), self.root / "report")[0]
        self.assertEqual(row["state_consistency_issues"][0]["declared"], 7)
        self.assertEqual(row["state_consistency_issues"][0]["actual"], 8)
        self.assertEqual(row["official_final"]["coverage"], 1.)
        self.assertIn("producer_state_consistency_failure", row["secondary_reasons"])

    def test_frozen_accepted_skips_generation_absence_claim(self):
        self.meta["config"]["v5"] = {"accepted_candidates": "historical_accepted.json"}
        self.meta["diagnostics"]["screened_proposals"] = []
        self.meta["diagnostics"]["refit_failed_proposals"] = []
        self.dump(Path(str(self.prefix) + "_primitives.json"), self.meta)
        row = outputs(self.sealed(), self.root / "report")[0]
        self.assertEqual([s["stage"] for s in row["candidate_snapshots"]], ["proposals"])

    def test_premerge_csv_is_used_without_trace(self):
        path = Path(str(self.prefix) + "_labels.csv")
        lines = path.read_text().splitlines()
        path.write_text(lines[0] + ",premerge_primitive_id\n" + "\n".join(line + ",0" for line in lines[1:]) + "\n")
        self.meta["premerge_models"] = self.meta["models"]
        self.dump(Path(str(self.prefix) + "_primitives.json"), self.meta)
        row = outputs(self.sealed(), self.root / "report")[0]
        self.assertEqual([s["stage"] for s in row["stages"]], ["pre_surface", "final"])
        self.assertEqual(row["first_observed_failure_stage"], "pre_surface")

    def test_stage_stale_support_is_kept_as_consistency_evidence(self):
        stage = Path(str(self.prefix) + "_stage_initial")
        self.dump(stage.with_suffix(".json"), [self.meta["models"][0]])
        np.array([0, 0, 0, 0, -1, -1, -1, -1], dtype="<i4").tofile(stage.with_suffix(".labels.bin"))
        stage.with_suffix(".supports.bin").write_bytes(struct.pack("<Q8i", 8, *range(8)))
        row = outputs(self.sealed(), self.root / "report")[0]
        self.assertEqual(row["stages"][0]["best_same_type"]["points"], 4)
        self.assertEqual(row["state_consistency_issues"][0]["kind"], "recorded_support_vs_exclusive_labels")

    def test_schema_on_history_and_native_output(self):
        from jsonschema import Draft202012Validator
        schema = read_json(ROOT / "docs/artifacts/round03/diagnostic_schema.json")
        Draft202012Validator.check_schema(schema)
        records, summary = history(ROOT)
        Draft202012Validator(schema).validate({"schema_version": "round03/1", "records": records, "summary": summary})
        rows = outputs(self.sealed(), self.root / "report")
        Draft202012Validator(schema).validate({"schema_version": "round03/1", "records": rows, "summary": {}})

    def test_explicit_before_after_pair(self):
        rows = outputs(self.sealed(), self.root / "report")
        before, after = copy.deepcopy(rows[0]), copy.deepcopy(rows[0])
        for role, row in [("baseline", before), ("current_fixed", after)]:
            row["provenance"].update(role=role, comparison_group="lm")
            row["config_id"] = role
        before["official_final"].update(complete=True, coverage=1, purity=1)
        summary = write_report(self.root / "report", [before, after], {})
        self.assertEqual(summary["explicitly_paired_faces"], 1)
        import csv
        with (self.root / "report/paired_faces.csv").open() as stream:
            pair = next(csv.DictReader(stream))
        self.assertEqual(pair["lost_complete"], "True")

    def test_comparison_rejects_parameter_unit_mismatch(self):
        rows=outputs(self.sealed(),self.root/"report")
        before,after=copy.deepcopy(rows[0]),copy.deepcopy(rows[0])
        for role,row in [("baseline",before),("current_fixed",after)]:
            row["provenance"].update(role=role,comparison_group="lm");row["config_id"]=role
        before["provenance"]["parameter_units"]="mm; rad"
        with self.assertRaisesRegex(ValueError,"units"):
            write_report(self.root/"report",[before,after],{})


if __name__ == "__main__":
    unittest.main()
