"""Dependency-light regression tests for the ABC dataset builder."""

import tempfile
import unittest
import importlib.util
import contextlib
import io
from unittest.mock import patch
from pathlib import Path

import numpy as np

from abc_dataset_builder.config import load_config, validate_config
from abc_dataset_builder.geometry import (
    camera_intrinsics,
    look_at_world_from_camera,
    primitive_distances,
    transform_primitive,
)
from abc_dataset_builder.io import (
    read_binary_xyz_ply,
    write_binary_ply_from_depth,
    write_point_labels,
)
from abc_dataset_builder.noise import generate_noise
from abc_dataset_builder.report import build_report
from abc_dataset_builder.render import (
    assess_pilot_quality, assess_render_quality, _isolated_object_scenes,
    _measure_large_face_visibility, _rays, _cast, _ray_scene,
)
from abc_dataset_builder.scene import plan_scenes
from abc_dataset_builder.util import write_jsonl
from abc_dataset_builder.util import write_json
from abc_dataset_builder.validate import validate_render


class GeometryTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("OCC"), "OpenCascade is not installed")
    def test_mesh_budget_rejects_before_export(self):
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from abc_dataset_builder.occ import triangulate_solid
        shape = BRepPrimAPI_MakeBox(0.1, 0.1, 0.1).Shape()
        with self.assertRaisesRegex(RuntimeError, "mesh_triangle_budget_exceeded"):
            triangulate_solid(shape, 0.001, 0.1, max_triangles=1)
        with self.assertRaisesRegex(RuntimeError, "mesh_vertex_budget_exceeded"):
            triangulate_solid(shape, 0.001, 0.1, max_vertices=1)

    def test_analytic_distances_and_transform(self):
        plane = {"type": "plane", "point": [0, 0, 1], "normal": [0, 0, 1]}
        points = np.asarray([[1, 2, 1], [0, 0, 1.25]])
        np.testing.assert_allclose(primitive_distances(points, plane), [0, 0.25])
        transform = np.eye(4)
        transform[:3, 3] = [2, 3, 4]
        moved = transform_primitive(plane, transform)
        np.testing.assert_allclose(moved["point"], [2, 3, 5])
        np.testing.assert_allclose(moved["normal"], [0, 0, 1])

        sphere = {"type": "sphere", "center": [0, 0, 0], "radius": 2.0}
        np.testing.assert_allclose(primitive_distances(np.asarray([[2, 0, 0], [0, 0, 1]]), sphere), [0, 1])
        cylinder = {"type": "cylinder", "axis_point": [0, 0, 0], "axis_direction": [0, 0, 1], "radius": 1}
        np.testing.assert_allclose(primitive_distances(np.asarray([[1, 0, 4], [1.5, 0, -2]]), cylinder), [0, 0.5])

    def test_camera_convention(self):
        world_from_camera = look_at_world_from_camera([0, -3, 1], [0, 0, 1])
        np.testing.assert_allclose(world_from_camera[:3, 3], [0, -3, 1])
        np.testing.assert_allclose(world_from_camera[:3, :3].T @ world_from_camera[:3, :3], np.eye(3), atol=1e-12)
        intrinsic = camera_intrinsics(640, 480, 50)
        self.assertEqual(intrinsic[0, 2], 319.5)
        self.assertEqual(intrinsic[1, 2], 239.5)

    @unittest.skipUnless(importlib.util.find_spec("open3d"), "Open3D is not installed")
    def test_open3d_raycast_index_dtype(self):
        from abc_dataset_builder.render import _cast, _ray_scene

        geometry = {
            "vertices": np.asarray([[-1, -1, 1], [1, -1, 1], [0, 1, 1]], dtype=np.float32),
            "triangles": np.asarray([[0, 1, 2]], dtype=np.int32),
        }
        scene = _ray_scene(geometry)
        depth, primitive_id = _cast(
            scene, np.asarray([[[0, 0, 0, 0, 0, 1]]], dtype=np.float32)
        )
        self.assertAlmostEqual(float(depth[0, 0]), 1.0, delta=1.0e-6)
        self.assertEqual(int(primitive_id[0, 0]), 0)


class IOTests(unittest.TestCase):
    def test_ply_and_labels_are_row_major(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            depth = np.asarray([[1.0, 0.0, 2.0], [0.0, 3.0, 4.0]], dtype=np.float32)
            valid = depth > 0
            intrinsic = np.asarray([[2, 0, 1], [0, 2, 0.5], [0, 0, 1]], dtype=np.float64)
            count = write_binary_ply_from_depth(root / "cloud.ply", depth, valid, intrinsic, row_block=1)
            self.assertEqual(count, 4)
            points = np.asarray(read_binary_xyz_ply(root / "cloud.ply"))
            expected = np.asarray([[-0.5, -0.25, 1], [1, -0.5, 2], [0, 0.75, 3], [2, 1, 4]], dtype=np.float32)
            np.testing.assert_allclose(points, expected)
            type_image = np.where(valid, 1, 0).astype(np.uint8)
            instance = np.arange(6, dtype=np.uint32).reshape(2, 3) + 1
            instance[~valid] = 0
            objects = np.where(valid, 1, 0).astype(np.uint16)
            write_point_labels(root / "labels.npz", valid, type_image, instance, objects)
            with np.load(root / "labels.npz") as labels:
                np.testing.assert_array_equal(labels["pixel_index"], [0, 2, 4, 5])
                np.testing.assert_array_equal(labels["instance_id"], [1, 3, 5, 6])
            del points

    def test_complete_render_contract_validates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            height, width = 4, 5
            depth = np.ones((height, width), dtype=np.float32)
            valid = np.ones((height, width), dtype=bool)
            type_image = np.ones((height, width), dtype=np.uint8)
            instance = np.ones((height, width), dtype=np.uint32)
            objects = np.ones((height, width), dtype=np.uint16)
            for name, value in (
                ("depth.npy", depth), ("valid_mask.npy", valid), ("type.npy", type_image),
                ("instance.npy", instance), ("object.npy", objects),
            ):
                np.save(root / name, value, allow_pickle=False)
            intrinsic = camera_intrinsics(width, height, 50)
            write_binary_ply_from_depth(root / "pointcloud.ply", depth, valid, intrinsic)
            write_point_labels(root / "point_labels.npz", valid, type_image, instance, objects)
            write_json(root / "camera.json", {
                "width": width, "height": height, "intrinsic": intrinsic.tolist(),
                "world_from_camera": np.eye(4).tolist(), "camera_from_world": np.eye(4).tolist(),
            })
            primitive = {
                "object_id": 1, "instance_id": 1, "cad_face_id": 1, "source_model_id": "fixture",
                "type": "plane", "type_id": 1, "visible_point_count": width * height,
                "mesh_deflection_m": 1e-6,
                "cad_parameters": {"type": "plane", "point": [0, 0, 1], "normal": [0, 0, 1]},
                "world_parameters": {"type": "plane", "point": [0, 0, 1], "normal": [0, 0, 1]},
                "camera_parameters": {"type": "plane", "point": [0, 0, 1], "normal": [0, 0, 1]},
            }
            write_json(root / "primitives.json", {"primitives": [primitive]})
            write_json(root / "metadata.json", {
                "scene_id": "fixture", "difficulty": "simple", "layout": "single", "seed": 1,
                "resolution": [width, height], "point_count": width * height,
                "valid_fraction": 1.0, "object_count": 1, "visible_surface_count": 1,
                "generation_seconds": 0.0,
                "objects": [{"object_id": 1, "world_from_cad": np.eye(4).tolist()}],
            })
            (root / "preview.png").write_bytes(b"fixture")
            result = validate_render(root, load_config(None))
            self.assertTrue(result["valid"], result["errors"])
            noise_result = generate_noise(root, "light", load_config(None), seed=7)
            noisy_validation = validate_render(noise_result["output"], load_config(None))
            self.assertTrue(noisy_validation["valid"], noisy_validation["errors"])
            report = build_report(root, root / "report")
            self.assertEqual(report["render_count"], 1)
            self.assertFalse(report["protocol_passed"])


class ProtocolTests(unittest.TestCase):
    @staticmethod
    def _asset(index, kind="plane"):
        counts = {"plane": 1, "sphere": 0, "cylinder": 0, "other": 4}
        counts[kind] = max(counts[kind], 1)
        faces = [
            {"cad_face_id": 1, "type": kind, "type_id": {"plane": 1, "sphere": 2, "cylinder": 3}[kind],
             "area_m2": 1, "centroid": [0, 0, 0],
             **({"point": [0, 0, 0], "normal": [0, 0, 1]} if kind == "plane" else {}),
             **({"center": [0, 0, 0], "radius": 1} if kind == "sphere" else {}),
             **({"axis_point": [0, 0, 0], "axis_direction": [0, 0, 1], "radius": 1} if kind == "cylinder" else {})},
        ]
        for face_id in range(2, 6):
            faces.append({"cad_face_id": face_id, "type": "other", "type_id": 4, "area_m2": 1, "centroid": [0, 0, 0]})
        return {
            "asset_id": f"asset_{index}", "source_model_id": f"model_{index}", "source_step": f"{index}.step",
            "source_sha256": f"hash{index}", "solid_index": 1, "face_count": 5, "candidate_pool": "regular",
            "surface_counts": counts, "small_face_count": index % 2, "bbox_min_m": [-0.5, -0.5, 0],
            "bbox_max_m": [0.5, 0.5, 1], "dimensions_m": [1, 1, 1], "total_area_m2": 6, "faces": faces,
        }

    def test_scene_protocol_exact_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = [self._asset(index, ("cylinder" if index % 3 == 0 else "sphere" if index % 7 == 0 else "plane")) for index in range(300)]
            write_jsonl(root / "catalog.jsonl", assets)
            config = load_config(None)
            config["dataset"]["max_source_uses"] = 10
            manifest = plan_scenes(root / "catalog.jsonl", root / "manifest.json", config)
            self.assertEqual(manifest["scene_count"], 100)
            self.assertEqual(manifest["render_count"], 170)
            self.assertEqual(manifest["difficulty_counts"], {"simple": 20, "medium": 40, "complex": 30, "hard": 10})
            self.assertEqual(manifest["part_count_bands"], {"1": 30, "2-5": 50, "6-10": 20})
            self.assertEqual(manifest["resolution_counts"], {"1024x1024": 100, "2048x2048": 50, "4000x5000": 20})
            self.assertEqual(manifest["split_counts"], {"train": 70, "validation": 15, "test": 15})
            source_splits = {}
            for scene in manifest["scenes"]:
                for obj in scene["objects"]:
                    source_splits.setdefault(obj["source_model_id"], set()).add(scene["split"])
            self.assertTrue(all(len(splits) == 1 for splits in source_splits.values()))

    def test_visibility_quality_gates(self):
        config = load_config(None)
        config["quality"]["enabled"] = True
        scene = {"difficulty": "medium", "objects": [{"object_id": 1}, {"object_id": 2}]}
        pilot = {
            "pilot_occupancy": 0.15,
            "pilot_object_pixels": {1: 2000, 2: 1500},
            "pilot_target_instance_pixels": {1: 100, 2: 90, 3: 80, 4: 70},
            "pilot_target_instance_objects": {1: 1, 2: 1, 3: 2, 4: 2},
        }
        accepted = assess_pilot_quality(scene, pilot, config)
        self.assertTrue(accepted["accepted"], accepted)
        pilot["pilot_object_pixels"][2] = 1
        rejected = assess_pilot_quality(scene, pilot, config)
        self.assertIn("object_points_below_threshold", rejected["reasons"])

        primitives = [
            {"instance_id": 1, "type": "plane", "object_id": 1, "visible_point_count": 500},
            {"instance_id": 2, "type": "cylinder", "object_id": 1, "visible_point_count": 400},
            {"instance_id": 3, "type": "plane", "object_id": 2, "visible_point_count": 300},
            {"instance_id": 4, "type": "sphere", "object_id": 2, "visible_point_count": 200},
        ]
        rendered = assess_render_quality(
            scene, 150000, 1024, 1024, {1: 80000, 2: 70000}, primitives, config
        )
        self.assertTrue(rendered["accepted"], rendered)

    def test_large_surface_protocol_counts_and_splits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = [self._asset(index, "cylinder" if index % 3 == 0 else "plane") for index in range(300)]
            write_jsonl(root / "catalog.jsonl", assets)
            config = load_config(Path(__file__).resolve().parents[1] / "configs/abc_dataset_v3.yaml")
            # Exercise deterministic planning without native CAD dependencies.
            config["quality"]["enabled"] = False
            manifest = plan_scenes(root / "catalog.jsonl", root / "manifest.json", config)
            counts = [len(scene["objects"]) for scene in manifest["scenes"]]
            self.assertEqual(sum(count <= 3 for count in counts), 90)
            self.assertEqual(sum(4 <= count <= 6 for count in counts), 10)
            self.assertEqual(manifest["render_count"], 170)
            self.assertEqual(manifest["split_counts"], {"train": 70, "validation": 15, "test": 15})
            split_lookup = {}
            for scene in manifest["scenes"]:
                for obj in scene["objects"]:
                    split_lookup.setdefault(obj["source_model_id"], set()).add(scene["split"])
            self.assertTrue(all(len(splits) == 1 for splits in split_lookup.values()))
            config["dataset"]["multi_part_count_ranges"]["hard"] = [6, 4]
            with self.assertRaises(ValueError):
                validate_config(config)

    def test_large_surface_gates_reject_tiny_or_occluded_objects(self):
        config = load_config(Path(__file__).resolve().parents[1] / "configs/abc_dataset_v3.yaml")
        scene = {"difficulty": "medium", "objects": [{"object_id": 1}, {"object_id": 2}]}
        primitives = [
            {"instance_id": 1, "type": "plane", "object_id": 1, "visible_point_count": 250000},
            {"instance_id": 2, "type": "cylinder", "object_id": 2, "visible_point_count": 250000},
        ]
        visible = {"minimum_large_face_visibility": 0.98}
        result = assess_render_quality(scene, 500000, 1024, 1024, {1: 250000, 2: 250000}, primitives, config, visible)
        self.assertTrue(result["accepted"], result)
        # A well sampled object made only of small Faces must not satisfy the gate.
        primitives[1]["visible_point_count"] = 5000
        result = assess_render_quality(scene, 500000, 1024, 1024, {1: 250000, 2: 250000}, primitives, config, visible)
        self.assertIn("object_without_large_target_face", result["reasons"])

        primitives[1]["visible_point_count"] = 250000
        result = assess_render_quality(scene, 500000, 1024, 1024, {1: 250000, 2: 250000}, primitives, config,
                                       {"minimum_large_face_visibility": 0.7})
        self.assertIn("large_face_occluded", result["reasons"])
        # Doubling both dimensions scales the major-Face point threshold by four.
        primitives[1]["visible_point_count"] = 20000
        result = assess_render_quality(scene, 2000000, 2048, 2048, {1: 1000000, 2: 1000000}, primitives, config, visible)
        self.assertIn("object_without_large_target_face", result["reasons"])

    def test_crowded_scene_fallback_keeps_quality_and_count_bands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = [self._asset(index, "cylinder" if index % 3 == 0 else "plane") for index in range(300)]
            write_jsonl(root / "catalog.jsonl", assets)
            config = load_config(Path(__file__).resolve().parents[1] / "configs/abc_dataset_v3.yaml")
            config["quality"]["resume_planning"] = False
            config["dataset"]["max_source_uses"] = 10
            def camera(scene, *_):
                if len(scene["objects"]) > (4 if scene["difficulty"] == "hard" else 2):
                    raise RuntimeError("crowded test scene")
                return np.eye(4), {"pilot_occupancy": 0.6}
            with patch("abc_dataset_builder.render._catalog_context", return_value=({}, root)), \
                 patch("abc_dataset_builder.render._load_scene_geometry", return_value={}), \
                 patch("abc_dataset_builder.render._ray_scene", return_value=None), \
                 patch("abc_dataset_builder.render._choose_camera", side_effect=camera), \
                 patch("abc_dataset_builder.render.assess_pilot_quality", return_value={"accepted": True}), \
                 contextlib.redirect_stdout(io.StringIO()):
                manifest = plan_scenes(root / "catalog.jsonl", root / "manifest.json", config)
            reduced = [scene for scene in manifest["scenes"] if scene["requested_object_count"] > len(scene["objects"])]
            self.assertTrue(reduced)
            self.assertTrue(all(scene["planning_attempt"] >= 5 for scene in reduced))
            self.assertEqual(sum(len(scene["objects"]) <= 3 for scene in manifest["scenes"]), 90)
            self.assertEqual(sum(4 <= len(scene["objects"]) <= 6 for scene in manifest["scenes"]), 10)

    def test_occupancy_is_optional_but_large_faces_remain_required(self):
        config = load_config(Path(__file__).resolve().parents[1] / "configs/abc_dataset_v3.yaml")
        config["quality"]["profiles"]["medium"]["min_occupancy"] = 0.6
        scene = {"difficulty": "medium", "objects": [{"object_id": 1}, {"object_id": 2}]}
        primitives = [
            {"instance_id": 1, "type": "plane", "object_id": 1, "visible_point_count": 125000},
            {"instance_id": 2, "type": "cylinder", "object_id": 2, "visible_point_count": 125000},
        ]
        visibility = {"minimum_large_face_visibility": 0.99}
        result = assess_render_quality(scene, 250000, 1024, 1024, {1: 125000, 2: 125000},
                                       primitives, config, visibility)
        self.assertTrue(result["accepted"], result)
        config["quality"]["enforce_occupancy"] = True
        result = assess_render_quality(scene, 250000, 1024, 1024, {1: 125000, 2: 125000},
                                       primitives, config, visibility)
        self.assertIn("occupancy_below_threshold", result["reasons"])

    @unittest.skipUnless(importlib.util.find_spec("open3d"), "Open3D is not installed")
    def test_isolated_reference_detects_hidden_large_face(self):
        square = np.asarray([[-0.4, -0.4, 1], [0.4, -0.4, 1], [0.4, 0.4, 1], [-0.4, 0.4, 1]], dtype=np.float32)
        behind = square.copy()
        behind[:, 2] = 2
        geometry = {
            "vertices": np.concatenate([square, behind]),
            "triangles": np.asarray([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.int32),
            "triangle_object": np.asarray([1, 1, 2, 2]),
            "triangle_instance": np.asarray([1, 1, 2, 2]),
            "triangle_type": np.ones(4, dtype=np.uint8),
        }
        rays = _rays(64, 64, camera_intrinsics(64, 64, 50), np.eye(4))
        depth, ids = _cast(_ray_scene(geometry), rays)
        instance_ids, counts = np.unique(geometry["triangle_instance"][ids[np.isfinite(depth)].astype(np.int64)], return_counts=True)
        visibility = _measure_large_face_visibility(geometry, _isolated_object_scenes(geometry), rays,
                                                     dict(zip(instance_ids, counts)), 100)
        self.assertEqual(visibility["large_face_visible_fraction"][1], 1.0)
        self.assertEqual(visibility["large_face_visible_fraction"][2], 0.0)


if __name__ == "__main__":
    unittest.main()
