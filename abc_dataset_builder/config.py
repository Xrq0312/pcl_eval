"""Configuration loading and validation for the ABC dataset builder."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Dict

import yaml


DEFAULT_CONFIG: Dict[str, Any] = {
    "schema_version": 1,
    "seed": 20261121,
    "paths": {
        "upstream": "data/upstream/abc",
        "catalog": "data/abc_geometry_v1/catalog.jsonl",
        "manifest": "datasets/abc_geometry_v1_manifest.json",
        "output": "data/abc_geometry_v1/scenes",
        "report": "data/abc_geometry_v1/report",
    },
    "download": {"chunk": 0, "version": "v00"},
    "catalog": {
        "max_source_bytes": 4_000_000,
        "min_faces": 5,
        "preferred_max_faces": 40,
        "complex_max_faces": 100,
        "min_regular_area_fraction": 0.60,
        "min_dimension_m": 1.0e-4,
        "max_dimension_m": 10.0,
    },
    "dataset": {
        "id": "abc_geometry_v1",
        "num_scenes": 100,
        "max_source_uses": 3,
        "scene_max_size_ratio": 10.0,
        "split_ratios": {"train": 0.70, "validation": 0.15, "test": 0.15},
        "minimum_visible_scenes_per_type": 30,
        "minimum_visible_instances_per_type": 100,
        "resolutions": {
            "base": [1024, 1024],
            "medium": [2048, 2048],
            "high": [4000, 5000],
        },
    },
    "camera": {
        "objective": "instance_coverage",
        "vertical_fov_degrees": 50.0,
        "pilot_width": 256,
        "pilot_height": 320,
        "candidate_views": 24,
        "frame_margin": 1.20,
    },
    "render": {
        "tile_width": 512,
        "tile_height": 512,
        "linear_deflection_relative": 1.0e-4,
        "linear_deflection_min_m": 1.0e-6,
        "linear_deflection_max_m": 1.0e-4,
        "angular_deflection_rad": 0.10,
        "max_remesh_attempts": 3,
        "export_pcd": False,
    },
    "validation": {
        "projection_abs_m": 2.0e-6,
        "projection_relative": 5.0e-6,
        "residual_mean_factor": 1.0,
        "residual_p95_factor": 1.5,
        "residual_max_factor": 3.0,
    },
    "noise": {
        "light": {
            "relative_sigma": 0.0002,
            "random_missing": 0.005,
            "local_holes": 1,
            "edge_outlier_fraction": 0.0025,
        },
        "medium": {
            "relative_sigma": 0.0005,
            "random_missing": 0.02,
            "local_holes": 3,
            "edge_outlier_fraction": 0.01,
        },
        "heavy": {
            "relative_sigma": 0.001,
            "random_missing": 0.05,
            "local_holes": 6,
            "edge_outlier_fraction": 0.02,
        },
    },
    "quality": {
        "focus": "all_instances",
        "enforce_occupancy": True,
        "minimum_usable_instances_per_object": 2,
        "large_instance_points": 10000,
        "minimum_large_face_visibility": 0.0,
        "occlusion_candidate_views": 12,
        "enabled": False,
        "candidate_attempts": 50,
        "compact_layout": False,
        "usable_instance_points": 100,
        "profiles": {
            "simple": {
                "max_aspect_ratio": 12.0,
                "min_compactness": 0.35,
                "max_scene_size_ratio": 1.0,
                "min_occupancy": 0.12,
                "min_object_points": 10000,
                "min_usable_target_instances": 3,
            },
            "medium": {
                "max_aspect_ratio": 15.0,
                "min_compactness": 0.30,
                "max_scene_size_ratio": 3.0,
                "min_occupancy": 0.10,
                "min_object_points": 3000,
                "min_usable_target_instances": 4,
            },
            "complex": {
                "max_aspect_ratio": 30.0,
                "min_compactness": 0.20,
                "max_scene_size_ratio": 5.0,
                "min_occupancy": 0.07,
                "min_object_points": 1500,
                "min_usable_target_instances": 6,
            },
            "hard": {
                "max_aspect_ratio": 60.0,
                "min_compactness": 0.12,
                "max_scene_size_ratio": 6.0,
                "min_occupancy": 0.05,
                "min_object_points": 750,
                "min_usable_target_instances": 8,
            },
        },
    },
}


def _merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


def validate_config(config: Dict[str, Any]) -> None:
    if config.get("schema_version") != 1:
        raise ValueError("only configuration schema_version=1 is supported")
    if config["dataset"]["num_scenes"] != 100:
        raise ValueError("v1 protocol requires exactly 100 base scenes")
    split_ratios = config["dataset"]["split_ratios"]
    if set(split_ratios) != {"train", "validation", "test"}:
        raise ValueError("dataset.split_ratios must define train, validation and test")
    if any(float(value) <= 0 for value in split_ratios.values()) or abs(sum(split_ratios.values()) - 1.0) > 1e-9:
        raise ValueError("dataset.split_ratios must be positive and sum to one")
    if not (0.0 < config["camera"]["vertical_fov_degrees"] < 179.0):
        raise ValueError("camera.vertical_fov_degrees must be in (0, 179)")
    if config["camera"]["objective"] not in {"instance_coverage", "large_surfaces"}:
        raise ValueError("camera.objective must be instance_coverage or large_surfaces")
    if float(config["camera"]["frame_margin"]) < 1.0:
        raise ValueError("camera.frame_margin must be >= 1 to keep the whole object in frame")
    for difficulty, bounds in config["dataset"].get("multi_part_count_ranges", {}).items():
        if difficulty not in {"medium", "complex", "hard"} or len(bounds) != 2 or not (2 <= bounds[0] <= bounds[1] <= 10):
            raise ValueError("multi_part_count_ranges must use inclusive bounds between 2 and 10")
    for name in ("tile_width", "tile_height"):
        if int(config["render"][name]) <= 0:
            raise ValueError(f"render.{name} must be positive")
    for name, resolution in config["dataset"]["resolutions"].items():
        if len(resolution) != 2 or any(int(value) <= 0 for value in resolution):
            raise ValueError(f"dataset.resolutions.{name} must be [positive_width, positive_height]")
    quality = config["quality"]
    if int(quality["large_instance_points"]) < 1 or not 0 <= float(quality["minimum_large_face_visibility"]) <= 1:
        raise ValueError("invalid large-surface point or visibility threshold")
    if int(quality["minimum_usable_instances_per_object"]) < 1 or int(quality["occlusion_candidate_views"]) < 1:
        raise ValueError("per-object instance and occlusion candidate counts must be positive")
    if quality["enabled"]:
        if int(quality["candidate_attempts"]) <= 0:
            raise ValueError("quality.candidate_attempts must be positive")
        for difficulty in ("simple", "medium", "complex", "hard"):
            profile = quality["profiles"][difficulty]
            occupancy = float(profile["min_occupancy"])
            if not (0.0 <= occupancy < 1.0) or (quality.get("enforce_occupancy", True) and occupancy == 0):
                raise ValueError(f"invalid occupancy threshold for {difficulty}")


def load_config(path: str | Path | None = None) -> Dict[str, Any]:
    config = copy.deepcopy(DEFAULT_CONFIG)
    if path:
        source = Path(path)
        with source.open("r", encoding="utf-8") as stream:
            override = yaml.safe_load(stream) or {}
        if not isinstance(override, dict):
            raise ValueError(f"{source}: configuration root must be a mapping")
        config = _merge(config, override)
    validate_config(config)
    return config
