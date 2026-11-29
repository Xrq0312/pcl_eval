"""Deterministic noisy-depth derivatives that preserve analytic GT."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np

from .io import write_binary_ply_from_depth, write_point_labels
from .render import _preview
from .util import atomic_directory, read_json, stable_seed, write_json


def _edge_mask(depth: np.ndarray, valid: np.ndarray, instance: np.ndarray) -> np.ndarray:
    edge = np.zeros(valid.shape, dtype=bool)
    horizontal = valid[:, 1:] & valid[:, :-1] & (
        (instance[:, 1:] != instance[:, :-1])
        | (np.abs(depth[:, 1:] - depth[:, :-1]) > 0.01 * np.minimum(depth[:, 1:], depth[:, :-1]))
    )
    vertical = valid[1:, :] & valid[:-1, :] & (
        (instance[1:, :] != instance[:-1, :])
        | (np.abs(depth[1:, :] - depth[:-1, :]) > 0.01 * np.minimum(depth[1:, :], depth[:-1, :]))
    )
    edge[:, 1:] |= horizontal
    edge[:, :-1] |= horizontal
    edge[1:, :] |= vertical
    edge[:-1, :] |= vertical
    return edge


def generate_noise(render_dir: str | Path, preset: str, config: dict, seed: int | None = None) -> dict:
    source = Path(render_dir)
    if preset not in config["noise"]:
        raise ValueError(f"unknown noise preset {preset!r}; choose from {sorted(config['noise'])}")
    settings = config["noise"][preset]
    metadata = read_json(source / "metadata.json")
    actual_seed = int(seed if seed is not None else stable_seed(metadata["seed"], "noise", preset))
    rng = np.random.default_rng(actual_seed)
    depth = np.load(source / "depth.npy", mmap_mode="r")
    valid = np.load(source / "valid_mask.npy", mmap_mode="r")
    type_image = np.load(source / "type.npy", mmap_mode="r")
    instance = np.load(source / "instance.npy", mmap_mode="r")
    object_image = np.load(source / "object.npy", mmap_mode="r")
    destination = source / "noise" / preset
    with atomic_directory(destination) as temp:
        noisy_depth = np.asarray(depth).copy()
        noisy_valid = np.asarray(valid).copy()
        sigma = settings["relative_sigma"] * noisy_depth
        noisy_depth[noisy_valid] += rng.normal(0.0, sigma[noisy_valid]).astype(np.float32)
        random_drop = rng.random(noisy_valid.shape) < settings["random_missing"]
        noisy_valid &= ~random_drop
        yy, xx = np.ogrid[: depth.shape[0], : depth.shape[1]]
        for _ in range(int(settings["local_holes"])):
            center_y = int(rng.integers(depth.shape[0]))
            center_x = int(rng.integers(depth.shape[1]))
            radius_y = max(2, int(rng.uniform(0.005, 0.02) * depth.shape[0]))
            radius_x = max(2, int(rng.uniform(0.005, 0.02) * depth.shape[1]))
            hole = ((yy - center_y) / radius_y) ** 2 + ((xx - center_x) / radius_x) ** 2 <= 1
            noisy_valid &= ~hole
        edge = _edge_mask(np.asarray(depth), np.asarray(valid), np.asarray(instance))
        edge_candidates = np.flatnonzero(edge & noisy_valid)
        edge_count = int(settings["edge_outlier_fraction"] * edge_candidates.size)
        if edge_count:
            chosen = rng.choice(edge_candidates, size=edge_count, replace=False)
            flat = noisy_depth.reshape(-1)
            edge_sigma = np.maximum(sigma.reshape(-1)[chosen], 1.0e-6)
            flat[chosen] += rng.choice([-1.0, 1.0], edge_count) * 3.0 * edge_sigma
        noisy_valid &= noisy_depth > 0
        noisy_depth[~noisy_valid] = 0
        noisy_type = np.where(noisy_valid, type_image, 0).astype(np.uint8)
        noisy_instance = np.where(noisy_valid, instance, 0).astype(np.uint32)
        noisy_object = np.where(noisy_valid, object_image, 0).astype(np.uint16)
        np.save(temp / "depth.npy", noisy_depth, allow_pickle=False)
        np.save(temp / "valid_mask.npy", noisy_valid, allow_pickle=False)
        np.save(temp / "type.npy", noisy_type, allow_pickle=False)
        np.save(temp / "instance.npy", noisy_instance, allow_pickle=False)
        np.save(temp / "object.npy", noisy_object, allow_pickle=False)
        camera = read_json(source / "camera.json")
        intrinsic = np.asarray(camera["intrinsic"], dtype=np.float64)
        point_count = write_binary_ply_from_depth(temp / "pointcloud.ply", noisy_depth, noisy_valid, intrinsic)
        write_point_labels(temp / "point_labels.npz", noisy_valid, noisy_type, noisy_instance, noisy_object)
        shutil.copy2(source / "camera.json", temp / "camera.json")
        primitives_doc = read_json(source / "primitives.json")
        visible_ids, visible_counts = np.unique(noisy_instance[noisy_valid], return_counts=True)
        count_lookup = {int(instance_id): int(count) for instance_id, count in zip(visible_ids, visible_counts)}
        noisy_primitives = []
        for primitive in primitives_doc["primitives"]:
            count = count_lookup.get(int(primitive["instance_id"]), 0)
            if count:
                noisy_primitives.append({**primitive, "visible_point_count": count})
        write_json(temp / "primitives.json", {**primitives_doc, "primitives": noisy_primitives})
        noise_metadata = {
            **metadata,
            "derived_from": str(source),
            "noise_preset": preset,
            "noise_seed": actual_seed,
            "noise_parameters": settings,
            "point_count": point_count,
            "valid_fraction": point_count / noisy_valid.size,
            "analytic_gt_unchanged": True,
        }
        write_json(temp / "metadata.json", noise_metadata)
        _preview(temp / "preview.png", noisy_depth, noisy_type, noisy_instance, noisy_object)
    return {"output": str(destination), "point_count": point_count, "seed": actual_seed}
