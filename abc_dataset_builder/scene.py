"""Deterministic 100-scene protocol planning."""

from __future__ import annotations

import math
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .util import iter_jsonl, read_json, stable_seed, unit, write_json, sha256_file


PROTOCOL = (
    [("simple", 1)] * 20
    + [("medium", 1)] * 10
    + [("medium", -5)] * 30
    + [("complex", -5)] * 20
    + [("complex", -10)] * 10
    + [("hard", -10)] * 10
)

# Stratified scene quotas preserve every requested difficulty while producing
# an exact 70/15/15 scene split for the fixed v1 protocol.
SPLIT_QUOTAS = {
    "simple": {"train": 14, "validation": 3, "test": 3},
    "medium": {"train": 28, "validation": 6, "test": 6},
    "complex": {"train": 21, "validation": 5, "test": 4},
    "hard": {"train": 7, "validation": 1, "test": 2},
}


def _distributed_labels(counts: dict[str, int]) -> list[str]:
    """Interleave labels while meeting each exact quota."""
    assigned = Counter()
    labels = []
    for _ in range(sum(counts.values())):
        eligible = [name for name, target in counts.items() if assigned[name] < target]
        name = min(eligible, key=lambda item: ((assigned[item] + 1) / counts[item], item))
        labels.append(name)
        assigned[name] += 1
    return labels


def _partition_sources(assets: list[dict], config: dict, seed: int) -> tuple[dict[str, list[dict]], dict[str, str]]:
    source_ids = sorted({asset["source_model_id"] for asset in assets}, key=lambda value: stable_seed(seed, "split", value))
    ratios = config["dataset"]["split_ratios"]
    train_end = round(len(source_ids) * float(ratios["train"]))
    validation_end = train_end + round(len(source_ids) * float(ratios["validation"]))
    source_split = {}
    for index, source_id in enumerate(source_ids):
        split = "train" if index < train_end else "validation" if index < validation_end else "test"
        source_split[source_id] = split
    pools = {name: [] for name in ("train", "validation", "test")}
    for asset in assets:
        pools[source_split[asset["source_model_id"]]].append(asset)
    return pools, source_split


def _rotation_from_to(source, target) -> np.ndarray:
    a = unit(source)
    b = unit(target)
    cross = np.cross(a, b)
    dot = float(np.clip(a @ b, -1.0, 1.0))
    if np.linalg.norm(cross) < 1.0e-10:
        if dot > 0:
            return np.eye(3)
        helper = np.asarray([1.0, 0.0, 0.0]) if abs(a[0]) < 0.8 else np.asarray([0.0, 1.0, 0.0])
        cross = unit(np.cross(a, helper))
        return 2.0 * np.outer(cross, cross) - np.eye(3)
    axis = unit(cross)
    angle = math.acos(dot)
    skew = np.asarray(
        [[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]],
        dtype=np.float64,
    )
    return np.eye(3) + math.sin(angle) * skew + (1.0 - math.cos(angle)) * (skew @ skew)


def _bbox_corners(asset: dict) -> np.ndarray:
    low = np.asarray(asset["bbox_min_m"], dtype=np.float64)
    high = np.asarray(asset["bbox_max_m"], dtype=np.float64)
    return np.asarray(
        [[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]
    )


def _asset_diagonal(asset: dict) -> float:
    return float(asset.get("diagonal_m", np.linalg.norm(asset["dimensions_m"])))


def _asset_aspect_ratio(asset: dict) -> float:
    dimensions = np.asarray(asset["dimensions_m"], dtype=np.float64)
    return float(dimensions.max() / max(float(dimensions.min()), 1.0e-12))


def _asset_compactness(asset: dict) -> float:
    return float(asset["total_area_m2"] / max(_asset_diagonal(asset) ** 2, 1.0e-18))


def _compact_grid_transforms(
    assets: list[dict], rng: np.random.Generator, gap_relative: float,
    quarter_turns: bool = False,
) -> list[np.ndarray]:
    """Pack yawed AABBs into a compact grid without changing CAD scale."""
    yaws = [float(rng.integers(0, 4) * math.pi / 2 if quarter_turns else rng.uniform(-math.pi, math.pi))
            for _ in assets]
    extents = []
    for asset, yaw in zip(assets, yaws):
        cosine, sine = math.cos(yaw), math.sin(yaw)
        rotation = np.asarray([[cosine, -sine, 0], [sine, cosine, 0], [0, 0, 1]], dtype=np.float64)
        corners = (rotation @ _bbox_corners(asset).T).T
        extents.append(corners.max(axis=0) - corners.min(axis=0))
    gap = gap_relative * float(np.median([_asset_diagonal(asset) for asset in assets]))
    columns = int(math.ceil(math.sqrt(len(assets))))
    rows = int(math.ceil(len(assets) / columns))
    column_widths = [0.0] * columns
    row_heights = [0.0] * rows
    for index, extent in enumerate(extents):
        column_widths[index % columns] = max(column_widths[index % columns], float(extent[0]))
        row_heights[index // columns] = max(row_heights[index // columns], float(extent[1]))
    x_centers = []
    cursor = 0.0
    for width in column_widths:
        x_centers.append(cursor + 0.5 * width)
        cursor += width + gap
    y_centers = []
    cursor = 0.0
    for height in row_heights:
        y_centers.append(cursor + 0.5 * height)
        cursor += height + gap
    centers = [
        (x_centers[index % columns], y_centers[index // columns]) for index in range(len(assets))
    ]
    center_array = np.asarray(centers, dtype=np.float64)
    center_array -= 0.5 * (center_array.min(axis=0) + center_array.max(axis=0))
    return [
        _ground_transform(asset, center, yaw)
        for asset, center, yaw in zip(assets, center_array, yaws)
    ]


def _ground_transform(asset: dict, center_xy, yaw: float) -> np.ndarray:
    cosine, sine = math.cos(yaw), math.sin(yaw)
    rotation = np.asarray([[cosine, -sine, 0], [sine, cosine, 0], [0, 0, 1]], dtype=np.float64)
    corners = (rotation @ _bbox_corners(asset).T).T
    transformed_center = 0.5 * (corners.min(axis=0) + corners.max(axis=0))
    translation = np.asarray([center_xy[0], center_xy[1], -corners[:, 2].min()])
    translation[:2] -= transformed_center[:2]
    matrix = np.eye(4)
    matrix[:3, :3] = rotation
    matrix[:3, 3] = translation
    return matrix


def _coaxial_transforms(assets: list[dict], rng: np.random.Generator):
    cylinder_sets = [[face for face in asset["faces"] if face["type"] == "cylinder"] for asset in assets]
    if any(not faces for faces in cylinder_sets):
        return None
    selected_faces = [cylinder_sets[0][int(rng.integers(len(cylinder_sets[0])))] ]
    for faces in cylinder_sets[1:]:
        reference = selected_faces[0]["radius"]
        selected_faces.append(min(faces, key=lambda face: abs(math.log(max(face["radius"], 1e-12) / reference))))
    transforms = []
    cursor_z = 0.0
    for asset, face in zip(assets, selected_faces):
        rotation = _rotation_from_to(face["axis_direction"], [0, 0, 1])
        axis_point = rotation @ np.asarray(face["axis_point"], dtype=np.float64)
        corners = (rotation @ _bbox_corners(asset).T).T
        height = float(corners[:, 2].max() - corners[:, 2].min())
        translation = np.asarray([-axis_point[0], -axis_point[1], cursor_z - corners[:, 2].min()])
        matrix = np.eye(4)
        matrix[:3, :3] = rotation
        matrix[:3, 3] = translation
        transforms.append(matrix)
        cursor_z += height * 1.03
    return transforms, selected_faces


def _part_count(code: int, rng: np.random.Generator) -> int:
    if code == 1:
        return 1
    if code == -5:
        return int(rng.integers(2, 6))
    if code == -10:
        return int(rng.integers(6, 11))
    raise ValueError(code)


def _resolution_assignment(
    difficulty: str, difficulty_index: int, scene_index: int, config: dict
) -> list[list[int]]:
    protocol = config["dataset"]["resolutions"]
    resolutions = [list(protocol["base"])]
    if difficulty == "simple" and scene_index == 16:
        # A compact single part provides the protocol's ten-million-point
        # stress sample without adding background or down/up-sampling.
        resolutions.append(list(protocol["high"]))
    elif difficulty == "medium":
        resolutions.append(list(protocol["medium"]))
    elif difficulty == "complex" and difficulty_index < 10:
        resolutions.append(list(protocol["medium"]))
    elif difficulty == "complex" and 10 < difficulty_index < 20:
        resolutions.append(list(protocol["high"]))
    elif difficulty == "hard":
        resolutions.append(list(protocol["high"]))
    return resolutions


class _AssetChooser:
    def __init__(
        self,
        assets: list[dict],
        max_source_uses: int,
        max_size_ratio: float,
        rng: np.random.Generator,
        quality: dict,
    ):
        self.assets = assets
        self.max_source_uses = max_source_uses
        self.max_size_ratio = max_size_ratio
        self.rng = rng
        self.quality = quality
        self.source_uses = Counter()
        self.type_uses = Counter()

    def choose(self, count: int, difficulty: str, need_cylinders: int = 0) -> list[dict]:
        chosen: list[dict] = []
        used_sources = set()
        profile = self.quality["profiles"][difficulty]
        minimum_compactness = float(profile["min_compactness"])
        if count > 1:
            minimum_compactness = max(minimum_compactness, float(self.quality.get("multi_object_min_compactness", 0)))
        max_size_ratio = (
            float(profile["max_scene_size_ratio"])
            if self.quality.get("enabled")
            else self.max_size_ratio
        )
        for slot in range(count):
            eligible = [
                asset
                for asset in self.assets
                if asset["source_model_id"] not in used_sources
                and self.source_uses[asset["source_model_id"]] < self.max_source_uses
                and (difficulty in {"complex", "hard"} or asset["candidate_pool"] == "regular")
                and (
                    not self.quality.get("enabled")
                    or (
                        _asset_aspect_ratio(asset) <= float(profile["max_aspect_ratio"])
                        and _asset_compactness(asset) >= minimum_compactness
                    )
                )
                and (slot >= need_cylinders or asset["surface_counts"]["cylinder"] > 0)
                and (
                    not chosen
                    or max(
                        [_asset_diagonal(item) for item in chosen] + [_asset_diagonal(asset)]
                    )
                    / min(
                        [_asset_diagonal(item) for item in chosen] + [_asset_diagonal(asset)]
                    )
                    <= max_size_ratio
                )
            ]
            if not eligible:
                raise RuntimeError(
                    "catalog has too few independent candidate models for the v1 protocol; "
                    "catalog more STEP files or raise dataset.max_source_uses"
                )
            scores = []
            for asset in eligible:
                score = 1.0
                if asset["surface_counts"]["sphere"] and self.type_uses["sphere"] < self.type_uses["plane"] * 0.35:
                    score += 8.0
                if asset["surface_counts"]["cylinder"] and self.type_uses["cylinder"] < self.type_uses["plane"] * 0.75:
                    score += 5.0
                if self.quality.get("focus") != "large_surfaces" and difficulty in {"complex", "hard"} and asset["small_face_count"]:
                    score += 2.0
                if slot == 1 and chosen and chosen[0]["surface_counts"]["cylinder"] and asset["surface_counts"]["cylinder"]:
                    reference = chosen[0]["faces"]
                    reference_radii = [face["radius"] for face in reference if face["type"] == "cylinder"]
                    candidate_radii = [face["radius"] for face in asset["faces"] if face["type"] == "cylinder"]
                    relative = min(abs(math.log(max(a, 1e-12) / max(b, 1e-12))) for a in reference_radii for b in candidate_radii)
                    score += 10.0 / (1.0 + 20.0 * relative)
                scores.append(score)
            probabilities = np.asarray(scores, dtype=np.float64)
            probabilities /= probabilities.sum()
            asset = eligible[int(self.rng.choice(len(eligible), p=probabilities))]
            chosen.append(asset)
            used_sources.add(asset["source_model_id"])
            self.source_uses[asset["source_model_id"]] += 1
            for kind in ("plane", "sphere", "cylinder"):
                self.type_uses[kind] += asset["surface_counts"][kind]
        return chosen


def _layout(
    assets: list[dict], difficulty: str, rng: np.random.Generator, config: dict
) -> tuple[str, list, list[float] | None]:
    if len(assets) == 1:
        return "single", [_ground_transform(assets[0], (0, 0), float(rng.uniform(-math.pi, math.pi)))], None
    if (difficulty == "hard" and config["quality"].get("focus") != "large_surfaces"
            and sum(asset["surface_counts"]["cylinder"] > 0 for asset in assets) >= 2):
        coaxial = _coaxial_transforms(assets[:2], rng)
        if coaxial:
            transforms, selected_faces = coaxial
            core_corners = []
            for asset, transform in zip(assets[:2], transforms):
                corners = _bbox_corners(asset)
                homogeneous = np.column_stack((corners, np.ones(len(corners))))
                core_corners.append((transform @ homogeneous.T).T[:, :3])
            cursor = max(float(corners[:, 0].max()) for corners in core_corners)
            if config["quality"].get("compact_layout") and len(assets) > 2:
                extras = _compact_grid_transforms(assets[2:], rng, 0.02)
                extra_low = min(
                    float(((transform @ np.column_stack((_bbox_corners(asset), np.ones(8))).T).T[:, 0].min()))
                    for asset, transform in zip(assets[2:], extras)
                )
                shift_x = cursor - extra_low + 0.02 * float(np.median([_asset_diagonal(a) for a in assets]))
                for transform in extras:
                    transform = transform.copy()
                    transform[0, 3] += shift_x
                    transforms.append(transform)
            else:
                radii = [0.5 * float(np.linalg.norm(asset["dimensions_m"][:2])) for asset in assets]
                for index, asset in enumerate(assets[2:], 2):
                    radius = radii[index]
                    center_x = cursor + 1.05 * radius
                    center_y = 0.20 * radius * (-1 if index % 2 else 1)
                    transforms.append(
                        _ground_transform(asset, (center_x, center_y), float(rng.uniform(-math.pi, math.pi)))
                    )
                    cursor = center_x + 1.05 * radius
            ratio = max(face["radius"] for face in selected_faces) / min(face["radius"] for face in selected_faces)
            layout = "coaxial_similar_radius_occlusion" if ratio <= 1.15 else "coaxial_occlusion"
            return layout, transforms, [0.0, 1.0, 0.25]
    layout = "separated" if difficulty == "medium" else "adjacent_occlusion"
    if config["quality"].get("compact_layout"):
        gap = 0.08 if layout == "separated" else 0.02
        return layout, _compact_grid_transforms(assets, rng, gap,
                quarter_turns=bool(config["quality"].get("grid_yaw_quarter_turns", False))), (
            [0.0, 1.0, 0.35] if layout != "separated" else None
        )
    radii = [max(1.0e-6, 0.5 * float(np.linalg.norm(asset["dimensions_m"][:2]))) for asset in assets]
    centers = []
    cursor = 0.0
    for index, radius in enumerate(radii):
        if layout == "separated":
            cursor += radius if index == 0 else 1.4 * (radii[index - 1] + radius)
            centers.append((cursor, 0.0))
        else:
            cursor += radius if index == 0 else (radii[index - 1] + radius) * 1.02
            centers.append((0.15 * radius * (index % 2), cursor))
    centers_array = np.asarray(centers)
    centers_array -= centers_array.mean(axis=0)
    transforms = [
        _ground_transform(asset, center, float(rng.uniform(-math.pi, math.pi)))
        for asset, center in zip(assets, centers_array)
    ]
    return layout, transforms, ([0.0, 1.0, 0.35] if layout != "separated" else None)


def plan_scenes(catalog_path: str | Path, output: str | Path, config: dict) -> dict:
    assets = [row for row in iter_jsonl(catalog_path) if row.get("candidate_pool")]
    if not assets:
        raise RuntimeError("catalog contains no eligible candidates")
    seed = int(config["seed"])
    rng = np.random.default_rng(seed)
    pools, source_split = _partition_sources(assets, config, seed)
    choosers = {
        name: _AssetChooser(
            pool,
            int(config["dataset"]["max_source_uses"]),
            float(config["dataset"]["scene_max_size_ratio"]),
            rng,
            config["quality"],
        )
        for name, pool in pools.items()
    }
    split_schedules = {name: _distributed_labels(quota) for name, quota in SPLIT_QUOTAS.items()}
    difficulty_seen = Counter()
    scenes = []
    rejection_totals = Counter()
    quality_enabled = bool(config["quality"].get("enabled"))
    checkpoint_path = Path(config["paths"]["output"]).parent / "planning_checkpoint.json"
    checkpoint_enabled = quality_enabled and config["quality"].get("resume_planning", False)
    identity = hashlib.sha256((json.dumps(config, sort_keys=True) + sha256_file(catalog_path)).encode()).hexdigest()
    if checkpoint_enabled and checkpoint_path.exists():
        checkpoint = read_json(checkpoint_path)
        if checkpoint["identity"] != identity:
            raise RuntimeError("planning checkpoint belongs to a different config/catalog; use a new output directory")
        scenes = checkpoint["scenes"]
        rng.bit_generator.state = checkpoint["rng_state"]
        difficulty_seen = Counter(scene["difficulty"] for scene in scenes)
        rejection_totals = Counter(checkpoint["rejection_totals"])
        for split, counters in checkpoint["choosers"].items():
            choosers[split].source_uses = Counter(counters["source_uses"])
            choosers[split].type_uses = Counter(counters["type_uses"])
        print(f"RESUMED {len(scenes)} planned scenes", flush=True)
    if quality_enabled:
        from .render import (
            _catalog_context,
            _choose_camera,
            _load_scene_geometry,
            _ray_scene,
            assess_pilot_quality,
        )

        asset_lookup, step_root = _catalog_context(Path(catalog_path))
    for scene_offset, (difficulty, count_code) in enumerate(PROTOCOL):
        if scene_offset < len(scenes):
            continue
        scene_index = scene_offset + 1
        split = split_schedules[difficulty][difficulty_seen[difficulty]]
        count = _part_count(count_code, rng)
        bounds = config["dataset"].get("multi_part_count_ranges", {}).get(difficulty)
        if count_code != 1 and bounds:
            count = int(rng.integers(int(bounds[0]), int(bounds[1]) + 1))
        requested_count = count
        need_cylinders = min(2, count) if difficulty == "hard" else 0
        difficulty_index = difficulty_seen[difficulty]
        accepted_scene = None
        scene_rejections = Counter()
        maximum_attempts = int(config["quality"]["candidate_attempts"]) if quality_enabled else 1
        for attempt in range(1, maximum_attempts + 1):
            retry_interval = int(config["quality"].get("object_count_retry_interval", 0))
            if bounds and count_code != 1 and retry_interval > 0 and attempt > 1 and (attempt - 1) % retry_interval == 0:
                # Stay inside the requested 1–3 / 4–6 bands, favoring larger
                # visible objects over repeatedly trying a crowded composition.
                count = max(int(bounds[0]), count - 1)
            chooser = choosers[split]
            source_snapshot = chooser.source_uses.copy()
            type_snapshot = chooser.type_uses.copy()
            try:
                selected = chooser.choose(count, difficulty, need_cylinders=need_cylinders)
                layout, transforms, camera_hint = _layout(selected, difficulty, rng, config)
            except RuntimeError as error:
                chooser.source_uses = source_snapshot
                chooser.type_uses = type_snapshot
                if not quality_enabled:
                    raise
                scene_rejections[f"asset_selection: {error}"] += 1
                continue
            objects = []
            instance_cursor = 1
            for object_id, (asset, transform) in enumerate(zip(selected, transforms), 1):
                objects.append(
                    {
                        "object_id": object_id,
                        "asset_id": asset["asset_id"],
                        "source_model_id": asset["source_model_id"],
                        "source_step": asset["source_step"],
                        "source_sha256": asset["source_sha256"],
                        "solid_index": asset["solid_index"],
                        "face_count": asset["face_count"],
                        "first_instance_id": instance_cursor,
                        "world_from_cad": transform.tolist(),
                    }
                )
                instance_cursor += asset["face_count"]
            candidate = {
                "scene_id": f"scene_{scene_index:06d}",
                "scene_index": scene_index,
                "split": split,
                "seed": stable_seed(seed, "scene", scene_index, "attempt", attempt),
                "difficulty": difficulty,
                "layout": layout,
                "camera_hint": camera_hint,
                "resolutions": _resolution_assignment(difficulty, difficulty_index, scene_index, config),
                "camera_frame_margin": float(config["camera"]["frame_margin"]),
                "requested_object_count": requested_count,
                "objects": objects,
            }
            if quality_enabled:
                try:
                    geometry = _load_scene_geometry(candidate, asset_lookup, step_root, config)
                    ray_scene = _ray_scene(geometry)
                    world_from_camera, pilot = _choose_camera(candidate, geometry, ray_scene, config)
                    assessment = assess_pilot_quality(candidate, pilot, config)
                    if not assessment["accepted"]:
                        for reason in assessment["reasons"]:
                            scene_rejections[reason] += 1
                        raise ValueError("pilot quality gate rejected candidate")
                    candidate.update(
                        world_from_camera=world_from_camera.tolist(),
                        pilot_camera_score=pilot,
                        pilot_quality=assessment,
                        planning_attempt=attempt,
                        planning_rejections=dict(scene_rejections),
                    )
                except Exception as error:
                    chooser.source_uses = source_snapshot
                    chooser.type_uses = type_snapshot
                    if not isinstance(error, ValueError) or str(error) != "pilot quality gate rejected candidate":
                        reason = f"{type(error).__name__}: {error}"
                        scene_rejections[reason] += 1
                    if attempt == 1 or attempt % 10 == 0:
                        print(f"RETRY scene_{scene_index:06d} attempt={attempt}: {error}", flush=True)
                    continue
            accepted_scene = candidate
            break
        if accepted_scene is None:
            raise RuntimeError(
                f"unable to qualify {difficulty} scene {scene_index} after {maximum_attempts} attempts; "
                f"rejections={dict(scene_rejections)}"
            )
        rejection_totals.update(scene_rejections)
        scenes.append(accepted_scene)
        if quality_enabled:
            print(f"PLANNED {candidate['scene_id']} {difficulty} objects={count}/{requested_count} "
                  f"occupancy={candidate['pilot_camera_score']['pilot_occupancy']:.3f} "
                  f"attempts={candidate['planning_attempt']}", flush=True)
        difficulty_seen[difficulty] += 1
        if checkpoint_enabled:
            write_json(checkpoint_path, {
                "identity": identity, "scenes": scenes, "rng_state": rng.bit_generator.state,
                "rejection_totals": dict(rejection_totals),
                "choosers": {split: {"source_uses": dict(chooser.source_uses), "type_uses": dict(chooser.type_uses)}
                             for split, chooser in choosers.items()},
            })

    if quality_enabled:
        base = list(config["dataset"]["resolutions"]["base"])
        medium = list(config["dataset"]["resolutions"]["medium"])
        high = list(config["dataset"]["resolutions"]["high"])
        for scene in scenes:
            scene["resolutions"] = [base]
        for scene in [item for item in scenes if item["difficulty"] == "medium"]:
            scene["resolutions"].append(medium)
        complex_scenes = [item for item in scenes if item["difficulty"] == "complex"]
        for scene in complex_scenes[:10]:
            scene["resolutions"].append(medium)
        for scene in complex_scenes[10:19]:
            scene["resolutions"].append(high)
        for scene in [item for item in scenes if item["difficulty"] == "hard"]:
            scene["resolutions"].append(high)
        stress_scene = max(
            (item for item in scenes if item["difficulty"] == "simple"),
            key=lambda item: item["pilot_camera_score"]["pilot_occupancy"],
        )
        stress_scene["resolutions"].append(high)
        if config["quality"].get("focus") != "large_surfaces":
            stress_scene["camera_frame_margin"] = 1.0
        geometry = _load_scene_geometry(stress_scene, asset_lookup, step_root, config)
        ray_scene = _ray_scene(geometry)
        world_from_camera, pilot = _choose_camera(stress_scene, geometry, ray_scene, config)
        assessment = assess_pilot_quality(stress_scene, pilot, config)
        if not assessment["accepted"]:
            raise RuntimeError("ten-million-point stress scene failed quality gate after tight framing")
        stress_scene["world_from_camera"] = world_from_camera.tolist()
        stress_scene["pilot_camera_score"] = pilot
        stress_scene["pilot_quality"] = assessment
    manifest = {
        "schema_version": 1,
        "dataset_id": config["dataset"]["id"],
        "seed": seed,
        "splits": ["train", "validation", "test"],
        "split_counts": dict(Counter(scene["split"] for scene in scenes)),
        "split_source_counts": dict(Counter(source_split.values())),
        "catalog": str(catalog_path),
        "scene_count": len(scenes),
        "render_count": sum(len(scene["resolutions"]) for scene in scenes),
        "difficulty_counts": dict(Counter(scene["difficulty"] for scene in scenes)),
        "part_count_bands": {
            "1": sum(len(scene["objects"]) == 1 for scene in scenes),
            "2-5": sum(2 <= len(scene["objects"]) <= 5 for scene in scenes),
            "6-10": sum(6 <= len(scene["objects"]) <= 10 for scene in scenes),
        },
        "resolution_counts": dict(Counter(
            f"{width}x{height}" for scene in scenes for width, height in scene["resolutions"]
        )),
        "quality_policy": config["quality"],
        "multi_part_count_ranges": config["dataset"].get("multi_part_count_ranges", {}),
        "part_count_histogram": dict(Counter(str(len(scene["objects"])) for scene in scenes)),
        "camera_policy": config["camera"],
        "planning_rejections": dict(rejection_totals),
        "scenes": scenes,
    }
    write_json(output, manifest)
    return manifest
