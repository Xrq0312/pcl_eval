"""Analytic primitive math shared by export, validation, and tests."""

from __future__ import annotations

from typing import Sequence

import numpy as np

from .util import canonical_direction, transform_direction, transform_point, unit


TYPE_IDS = {"background": 0, "plane": 1, "sphere": 2, "cylinder": 3, "other": 4}
TYPE_NAMES = {value: key for key, value in TYPE_IDS.items()}
TARGET_TYPES = {"plane", "sphere", "cylinder"}


def transform_primitive(primitive: dict, matrix: Sequence[Sequence[float]]) -> dict:
    result = {key: value for key, value in primitive.items()}
    kind = primitive["type"]
    if "centroid" in primitive:
        result["centroid"] = transform_point(matrix, primitive["centroid"]).tolist()
    if kind == "plane":
        result["point"] = transform_point(matrix, primitive["point"]).tolist()
        result["normal"] = transform_direction(matrix, primitive["normal"]).tolist()
    elif kind == "sphere":
        result["center"] = transform_point(matrix, primitive["center"]).tolist()
    elif kind == "cylinder":
        result["axis_point"] = transform_point(matrix, primitive["axis_point"]).tolist()
        result["axis_direction"] = canonical_direction(
            transform_direction(matrix, primitive["axis_direction"])
        ).tolist()
    return result


def primitive_distances(points: np.ndarray, primitive: dict) -> np.ndarray:
    values = np.asarray(points, dtype=np.float64)
    kind = primitive["type"]
    if kind == "plane":
        normal = unit(primitive["normal"])
        point = np.asarray(primitive["point"], dtype=np.float64)
        return np.abs((values - point) @ normal)
    if kind == "sphere":
        center = np.asarray(primitive["center"], dtype=np.float64)
        return np.abs(np.linalg.norm(values - center, axis=1) - float(primitive["radius"]))
    if kind == "cylinder":
        axis = unit(primitive["axis_direction"])
        point = np.asarray(primitive["axis_point"], dtype=np.float64)
        delta = values - point
        radial = delta - np.outer(delta @ axis, axis)
        return np.abs(np.linalg.norm(radial, axis=1) - float(primitive["radius"]))
    return np.full(len(values), np.nan, dtype=np.float64)


def residual_statistics(points: np.ndarray, primitive: dict) -> dict:
    distances = primitive_distances(points, primitive)
    finite = distances[np.isfinite(distances)]
    if len(finite) == 0:
        return {"count": 0, "mean_m": None, "p95_m": None, "max_m": None}
    return {
        "count": int(len(finite)),
        "mean_m": float(np.mean(finite)),
        "p95_m": float(np.percentile(finite, 95)),
        "max_m": float(np.max(finite)),
    }


def camera_intrinsics(width: int, height: int, vertical_fov_degrees: float) -> np.ndarray:
    fov = np.deg2rad(vertical_fov_degrees)
    fy = 0.5 * height / np.tan(0.5 * fov)
    fx = fy
    return np.asarray(
        [[fx, 0.0, (width - 1) * 0.5], [0.0, fy, (height - 1) * 0.5], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )


def look_at_world_from_camera(
    eye: Sequence[float], target: Sequence[float], world_up: Sequence[float] = (0, 0, 1)
) -> np.ndarray:
    eye_value = np.asarray(eye, dtype=np.float64)
    forward = unit(np.asarray(target, dtype=np.float64) - eye_value)
    up = unit(world_up)
    right_raw = np.cross(forward, up)
    if np.linalg.norm(right_raw) < 1.0e-8:
        up = np.asarray([0.0, 1.0, 0.0])
        right_raw = np.cross(forward, up)
    right = unit(right_raw)
    down = unit(np.cross(forward, right))
    transform = np.eye(4, dtype=np.float64)
    transform[:3, :3] = np.column_stack((right, down, forward))
    transform[:3, 3] = eye_value
    return transform
