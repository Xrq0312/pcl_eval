"""Structural, projection, ordering, and analytic-GT validation."""

from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

import numpy as np

from .geometry import TARGET_TYPES, primitive_distances, transform_primitive
from .io import read_binary_xyz_ply
from .util import read_json, write_json


REQUIRED_FILES = (
    "depth.npy",
    "type.npy",
    "instance.npy",
    "object.npy",
    "valid_mask.npy",
    "pointcloud.ply",
    "point_labels.npz",
    "camera.json",
    "primitives.json",
    "metadata.json",
    "preview.png",
)


def discover_renders(root: str | Path) -> list[Path]:
    base = Path(root)
    if (base / "depth.npy").exists():
        return [base]
    renders = []
    for path in base.rglob("depth.npy"):
        relative_parts = path.relative_to(base).parts
        if "noise" in relative_parts:
            continue
        renders.append(path.parent)
    return sorted(renders)


def _array(path: Path, dtype, shape=None):
    value = np.load(path, mmap_mode="r", allow_pickle=False)
    if value.dtype != np.dtype(dtype):
        raise ValueError(f"{path.name}: dtype {value.dtype}, expected {np.dtype(dtype)}")
    if shape is not None and value.shape != shape:
        raise ValueError(f"{path.name}: shape {value.shape}, expected {shape}")
    return value


def validate_render(render_dir: str | Path, config: dict, write_result: bool = True) -> dict:
    root = Path(render_dir)
    errors = []
    warnings = []
    missing = [name for name in REQUIRED_FILES if not (root / name).exists()]
    if missing:
        result = {"valid": False, "errors": [f"missing files: {missing}"], "render_dir": str(root)}
        if write_result:
            write_json(root / "validation.json", result)
        return result
    try:
        depth = _array(root / "depth.npy", np.float32)
        shape = depth.shape
        if len(shape) != 2:
            raise ValueError("depth.npy must be two-dimensional")
        type_image = _array(root / "type.npy", np.uint8, shape)
        instance_image = _array(root / "instance.npy", np.uint32, shape)
        object_image = _array(root / "object.npy", np.uint16, shape)
        valid_mask = _array(root / "valid_mask.npy", np.bool_, shape)
        if np.any(depth[~valid_mask] != 0):
            errors.append("invalid depth pixels must be exactly zero")
        if not np.all(np.isfinite(depth[valid_mask])) or np.any(depth[valid_mask] <= 0):
            errors.append("valid depth values must be finite and positive")
        for name, labels in (("type", type_image), ("instance", instance_image), ("object", object_image)):
            if np.any(labels[~valid_mask] != 0):
                errors.append(f"{name} labels must be zero outside valid_mask")
            if np.any(labels[valid_mask] == 0):
                errors.append(f"{name} labels must be nonzero at valid pixels")
        if np.any(type_image > 4):
            errors.append("type labels must be in [0,4]")

        camera = read_json(root / "camera.json")
        if [camera["height"], camera["width"]] != list(shape):
            errors.append("camera resolution does not match arrays")
        intrinsic = np.asarray(camera["intrinsic"], dtype=np.float64)
        world_from_camera = np.asarray(camera["world_from_camera"], dtype=np.float64)
        camera_from_world = np.asarray(camera["camera_from_world"], dtype=np.float64)
        inverse_error = float(np.max(np.abs(world_from_camera @ camera_from_world - np.eye(4))))
        if inverse_error > 1.0e-9:
            errors.append(f"camera transforms are not inverses (max error {inverse_error})")

        points = read_binary_xyz_ply(root / "pointcloud.ply", mmap=True)
        point_count = int(np.count_nonzero(valid_mask))
        if len(points) != point_count:
            errors.append(f"PLY point count {len(points)} != valid pixels {point_count}")
        with np.load(root / "point_labels.npz", allow_pickle=False) as labels:
            expected_fields = {"type_id", "instance_id", "object_id", "pixel_index"}
            if set(labels.files) != expected_fields:
                errors.append(f"point_labels fields {labels.files} != {sorted(expected_fields)}")
            point_type = labels["type_id"]
            point_instance = labels["instance_id"]
            point_object = labels["object_id"]
            pixel_index = labels["pixel_index"]
        if any(len(value) != point_count for value in (point_type, point_instance, point_object, pixel_index)):
            errors.append("point label lengths do not equal valid point count")
        expected_pixels = np.flatnonzero(valid_mask.reshape(-1)).astype(np.uint32)
        if not np.array_equal(pixel_index, expected_pixels):
            errors.append("pixel_index is not strict row-major valid-mask order")
        if point_count:
            flat_type = type_image.reshape(-1)[expected_pixels]
            flat_instance = instance_image.reshape(-1)[expected_pixels]
            flat_object = object_image.reshape(-1)[expected_pixels]
            if not np.array_equal(point_type, flat_type):
                errors.append("point type labels do not match image labels")
            if not np.array_equal(point_instance, flat_instance):
                errors.append("point instance labels do not match image labels")
            if not np.array_equal(point_object, flat_object):
                errors.append("point object labels do not match image labels")

            rows = pixel_index.astype(np.uint64) // shape[1]
            columns = pixel_index.astype(np.uint64) % shape[1]
            z = depth.reshape(-1)[pixel_index]
            expected_x = (columns - intrinsic[0, 2]) * z / intrinsic[0, 0]
            expected_y = (rows - intrinsic[1, 2]) * z / intrinsic[1, 1]
            expected_points = np.column_stack((expected_x, expected_y, z)).astype(np.float32)
            difference = np.abs(np.asarray(points) - expected_points)
            projection_tolerance = np.maximum(
                float(config["validation"]["projection_abs_m"]),
                float(config["validation"]["projection_relative"]) * np.abs(z),
            )
            if np.any(np.max(difference, axis=1) > projection_tolerance):
                errors.append(
                    f"PLY order/backprojection mismatch; max coordinate error {float(np.max(difference)):.6g} m"
                )
            projected_u = np.rint(points[:, 0] * intrinsic[0, 0] / points[:, 2] + intrinsic[0, 2]).astype(np.int64)
            projected_v = np.rint(points[:, 1] * intrinsic[1, 1] / points[:, 2] + intrinsic[1, 2]).astype(np.int64)
            if not np.array_equal(projected_u, columns.astype(np.int64)) or not np.array_equal(
                projected_v, rows.astype(np.int64)
            ):
                errors.append("PLY points do not reproject to their source pixels")

        primitives_doc = read_json(root / "primitives.json")
        primitives = primitives_doc["primitives"]
        primitive_lookup = {int(item["instance_id"]): item for item in primitives}
        visible_instances = set(int(value) for value in np.unique(point_instance))
        if visible_instances != set(primitive_lookup):
            errors.append("visible instance IDs and primitives.json entries differ")
        metadata = read_json(root / "metadata.json")
        noisy_derivative = bool(metadata.get("noise_preset"))
        if int(metadata.get("point_count", -1)) != point_count:
            errors.append("metadata point_count does not match valid depth pixels")
        if metadata.get("resolution") != [shape[1], shape[0]]:
            errors.append("metadata resolution does not match image arrays")
        measured_valid_fraction = point_count / valid_mask.size
        if not math.isclose(float(metadata.get("valid_fraction", -1)), measured_valid_fraction, rel_tol=0, abs_tol=1e-12):
            errors.append("metadata valid_fraction does not match valid_mask")
        object_lookup = {int(item["object_id"]): item for item in metadata.get("objects", [])}
        parameter_keys = {
            "plane": ("point", "normal"),
            "sphere": ("center", "radius"),
            "cylinder": ("axis_point", "axis_direction", "radius"),
        }
        for instance_id, primitive in primitive_lookup.items():
            mask = point_instance == instance_id
            observed_objects = np.unique(point_object[mask])
            observed_types = np.unique(point_type[mask])
            if not np.array_equal(observed_objects, [primitive["object_id"]]):
                errors.append(f"instance {instance_id} has incorrect object ownership")
            if not np.array_equal(observed_types, [primitive["type_id"]]):
                errors.append(f"instance {instance_id} has incorrect primitive type labels")
            observed_count = int(np.count_nonzero(mask))
            if observed_count != int(primitive["visible_point_count"]):
                errors.append(f"instance {instance_id} visible_point_count mismatch")
            kind = primitive["type"]
            if kind in TARGET_TYPES:
                obj = object_lookup.get(int(primitive["object_id"]))
                if obj is None:
                    errors.append(f"instance {instance_id} references missing object metadata")
                    continue
                expected_world = transform_primitive(primitive["cad_parameters"], obj["world_from_cad"])
                expected_camera = transform_primitive(expected_world, camera_from_world)
                for key in parameter_keys[kind]:
                    if not np.allclose(
                        np.asarray(expected_world[key]), np.asarray(primitive["world_parameters"][key]),
                        rtol=1e-9, atol=1e-9,
                    ):
                        errors.append(f"instance {instance_id} CAD-to-world parameter transform mismatch: {key}")
                    if not np.allclose(
                        np.asarray(expected_camera[key]), np.asarray(primitive["camera_parameters"][key]),
                        rtol=1e-9, atol=1e-9,
                    ):
                        errors.append(f"instance {instance_id} world-to-camera parameter transform mismatch: {key}")
        residual_values = defaultdict(list)
        block = 1_000_000
        for start in range(0, point_count, block):
            end = min(point_count, start + block)
            ids = point_instance[start:end]
            block_points = np.asarray(points[start:end], dtype=np.float64)
            for instance_id in np.unique(ids):
                primitive = primitive_lookup.get(int(instance_id))
                if not primitive or primitive["type"] not in TARGET_TYPES:
                    continue
                distances = primitive_distances(block_points[ids == instance_id], primitive["camera_parameters"])
                residual_values[int(instance_id)].append(distances.astype(np.float32))
        residuals = []
        rules = config["validation"]
        for instance_id, blocks in residual_values.items():
            values = np.concatenate(blocks)
            primitive = primitive_lookup[instance_id]
            stats = {
                "instance_id": instance_id,
                "type": primitive["type"],
                "point_count": int(len(values)),
                "mean_m": float(np.mean(values)),
                "p95_m": float(np.percentile(values, 95)),
                "max_m": float(np.max(values)),
                "mesh_deflection_m": float(primitive["mesh_deflection_m"]),
            }
            thresholds = {
                "mean_m": rules["residual_mean_factor"] * stats["mesh_deflection_m"],
                "p95_m": rules["residual_p95_factor"] * stats["mesh_deflection_m"],
                "max_m": rules["residual_max_factor"] * stats["mesh_deflection_m"],
            }
            stats["passed"] = all(stats[key] <= value for key, value in thresholds.items())
            stats["thresholds"] = thresholds
            stats["expected_ideal_mesh_tolerance"] = not noisy_derivative
            if not stats["passed"] and not noisy_derivative:
                errors.append(f"instance {instance_id} analytic residual exceeds mesh tolerance")
            residuals.append(stats)
    except Exception as error:
        errors.append(f"{type(error).__name__}: {error}")
        point_count = 0
        inverse_error = None
        residuals = []
    result = {
        "schema_version": 1,
        "render_dir": str(root),
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "point_count": point_count,
        "camera_inverse_max_error": inverse_error,
        "primitive_residuals": residuals,
    }
    if write_result:
        write_json(root / "validation.json", result)
    return result


def validate_dataset(root: str | Path, config: dict) -> dict:
    renders = discover_renders(root)
    results = []
    for index, render in enumerate(renders, 1):
        result = validate_render(render, config)
        results.append(result)
        print(f"[{index}/{len(renders)}] {'PASS' if result['valid'] else 'FAIL'} {render}")
    summary = {
        "render_count": len(results),
        "passed": sum(result["valid"] for result in results),
        "failed": sum(not result["valid"] for result in results),
        "valid": bool(results) and all(result["valid"] for result in results),
        "failures": [result for result in results if not result["valid"]],
    }
    write_json(Path(root) / "validation_summary.json", summary)
    return summary
