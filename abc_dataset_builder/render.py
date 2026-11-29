"""Open3D raycasting renderer and dataset writer."""

from __future__ import annotations

import math
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

from .geometry import (
    TARGET_TYPES,
    camera_intrinsics,
    look_at_world_from_camera,
    primitive_distances,
    transform_primitive,
)
from .io import write_binary_pcd_from_depth, write_binary_ply_from_depth, write_point_labels
from .occ import intersection_volume, read_step_solids, transformed_shape, triangulate_solid
from .util import atomic_directory, iter_jsonl, read_json, write_json


def require_open3d():
    try:
        import open3d as o3d
    except ImportError as error:
        raise RuntimeError(
            "Open3D is required for rendering. Create the environment from environment-abc.yml"
        ) from error
    return o3d


@lru_cache(maxsize=8)
def _cached_step_solids(path: str, size: int, modified_ns: int):
    # Candidate retries often revisit different solids from one STEP assembly.
    # Size/mtime invalidate this bounded, process-local cache if a source changes.
    return read_step_solids(path)


def _catalog_context(catalog_path: Path) -> tuple[dict[str, dict], Path]:
    assets = {row["asset_id"]: row for row in iter_jsonl(catalog_path)}
    summary_path = catalog_path.with_suffix(".summary.json")
    if not summary_path.exists():
        raise RuntimeError(f"missing catalog summary: {summary_path}")
    summary = read_json(summary_path)
    return assets, Path(summary["step_root"])


def _mesh_target_residual(mesh: dict, face_lookup: dict[int, dict]) -> float:
    """Estimate the largest analytic sag over target-type mesh triangles."""
    largest = 0.0
    vertices = mesh["vertices"].astype(np.float64, copy=False)
    for face_id in np.unique(mesh["triangle_faces"]):
        face = face_lookup[int(face_id)]
        if face["type"] not in TARGET_TYPES:
            continue
        triangles = mesh["triangles"][mesh["triangle_faces"] == face_id]
        corners = vertices[triangles]
        samples = np.concatenate(
            (
                corners.mean(axis=1),
                0.5 * (corners[:, 0] + corners[:, 1]),
                0.5 * (corners[:, 1] + corners[:, 2]),
                0.5 * (corners[:, 2] + corners[:, 0]),
            ),
            axis=0,
        )
        if len(samples):
            largest = max(largest, float(np.max(primitive_distances(samples, face))))
    return largest


def _load_scene_geometry(scene: dict, assets: dict[str, dict], step_root: Path, config: dict) -> dict:
    vertices = []
    triangles = []
    triangle_type = []
    triangle_instance = []
    triangle_object = []
    primitives = []
    small_instance_ids = []
    world_shapes = []
    vertex_cursor = 0
    for obj in scene["objects"]:
        asset = assets[obj["asset_id"]]
        source = step_root / asset["source_step"]
        source_stat = source.stat()
        solids = _cached_step_solids(str(source), source_stat.st_size, source_stat.st_mtime_ns)
        solid = solids[int(asset["solid_index"]) - 1]
        matrix = np.asarray(obj["world_from_cad"], dtype=np.float64)
        world_shape = transformed_shape(solid, matrix)
        low, high = asset["bbox_min_m"], asset["bbox_max_m"]
        corners = np.asarray([[x, y, z, 1] for x in (low[0], high[0])
                              for y in (low[1], high[1]) for z in (low[2], high[2])])
        world_corners = (matrix @ corners.T).T[:, :3]
        bounds_low, bounds_high = world_corners.min(axis=0), world_corners.max(axis=0)
        for previous, previous_volume, previous_low, previous_high in world_shapes:
            # Disjoint transformed CAD bounding boxes prove zero intersection;
            # exact B-Rep Boolean operations are needed only for overlapping boxes.
            if np.any(bounds_high <= previous_low) or np.any(previous_high <= bounds_low):
                continue
            overlap = intersection_volume(world_shape, previous)
            smaller = min(float(asset["volume_m3"]), previous_volume)
            if smaller > 0 and overlap / smaller > 1.0e-8:
                raise RuntimeError(
                    f"scene {scene['scene_id']} has penetrating objects: overlap fraction {overlap / smaller:.3g}"
                )
        world_shapes.append((world_shape, float(asset["volume_m3"]), bounds_low, bounds_high))
        render_config = config["render"]
        deflection = float(
            np.clip(
                render_config["linear_deflection_relative"] * asset["diagonal_m"],
                render_config["linear_deflection_min_m"],
                render_config["linear_deflection_max_m"],
            )
        )
        face_lookup = {face["cad_face_id"]: face for face in asset["faces"]}
        requested_deflection = deflection
        mesh_residual = math.inf
        best_mesh = None
        best_requested_deflection = requested_deflection
        for attempt in range(int(render_config.get("max_remesh_attempts", 1))):
            requested_deflection = deflection / (2 ** attempt)
            candidate_mesh = triangulate_solid(
                solid, requested_deflection, render_config["angular_deflection_rad"],
                max_triangles=int(render_config.get("max_mesh_triangles", 0)),
                max_vertices=int(render_config.get("max_mesh_vertices", 0)),
            )
            candidate_residual = _mesh_target_residual(candidate_mesh, face_lookup)
            if candidate_residual < mesh_residual:
                mesh = best_mesh = candidate_mesh
                mesh_residual = candidate_residual
                best_requested_deflection = requested_deflection
            if mesh_residual <= 0.75 * deflection:
                break
        if best_mesh is None:
            raise RuntimeError(f"asset {asset['asset_id']} produced no mesh")
        requested_deflection = best_requested_deflection
        effective_mesh_tolerance = max(deflection, mesh_residual)
        cad_tolerance_limited = bool(mesh_residual > 0.75 * deflection)
        local_vertices = mesh["vertices"].astype(np.float64)
        homogeneous = np.column_stack((local_vertices, np.ones(len(local_vertices))))
        world_vertices = (matrix @ homogeneous.T).T[:, :3].astype(np.float32)
        vertices.append(world_vertices)
        triangles.append(mesh["triangles"] + vertex_cursor)
        vertex_cursor += len(world_vertices)
        for face_id in mesh["triangle_faces"]:
            face = face_lookup[int(face_id)]
            triangle_type.append(face["type_id"])
            triangle_instance.append(obj["first_instance_id"] + int(face_id) - 1)
            triangle_object.append(obj["object_id"])
        for face in asset["faces"]:
            local = {**face}
            world = transform_primitive(local, matrix)
            primitives.append(
                {
                    "object_id": obj["object_id"],
                    "instance_id": obj["first_instance_id"] + face["cad_face_id"] - 1,
                    "source_model_id": obj["source_model_id"],
                    "source_sha256": obj["source_sha256"],
                    "cad_face_id": face["cad_face_id"],
                    "type": face["type"],
                    "type_id": face["type_id"],
                    "mesh_deflection_m": effective_mesh_tolerance,
                    "target_mesh_deflection_m": deflection,
                    "mesher_requested_deflection_m": requested_deflection,
                    "mesh_sampled_max_residual_m": mesh_residual,
                    "cad_tolerance_limited": cad_tolerance_limited,
                    "cad_parameters": local,
                    "world_parameters": world,
                }
            )
            if asset["total_area_m2"] > 0 and face["area_m2"] <= 0.01 * asset["total_area_m2"]:
                small_instance_ids.append(obj["first_instance_id"] + face["cad_face_id"] - 1)
    return {
        "vertices": np.concatenate(vertices).astype(np.float32),
        "triangles": np.concatenate(triangles).astype(np.int32),
        "triangle_type": np.asarray(triangle_type, dtype=np.uint8),
        "triangle_instance": np.asarray(triangle_instance, dtype=np.uint32),
        "triangle_object": np.asarray(triangle_object, dtype=np.uint16),
        "primitives": primitives,
        "small_instance_ids": np.asarray(small_instance_ids, dtype=np.uint32),
    }


def _ray_scene(geometry: dict):
    o3d = require_open3d()
    # Pilot images are small; unrestricted TBB workers oversubscribe the CPU
    # when NumPy/OpenMP are active and can cost more than the raycasts.
    scene = o3d.t.geometry.RaycastingScene(nthreads=4)
    scene.add_triangles(
        o3d.core.Tensor(geometry["vertices"], dtype=o3d.core.Dtype.Float32),
        o3d.core.Tensor(geometry["triangles"].astype(np.uint32, copy=False), dtype=o3d.core.Dtype.UInt32),
    )
    return scene


def _rays(width: int, height: int, intrinsic: np.ndarray, world_from_camera: np.ndarray, x0=0, y0=0, x1=None, y1=None):
    x1 = width if x1 is None else x1
    y1 = height if y1 is None else y1
    yy, xx = np.mgrid[y0:y1, x0:x1]
    directions_camera = np.stack(
        (
            (xx - intrinsic[0, 2]) / intrinsic[0, 0],
            (yy - intrinsic[1, 2]) / intrinsic[1, 1],
            np.ones_like(xx),
        ),
        axis=-1,
    ).astype(np.float32)
    rotation = world_from_camera[:3, :3].astype(np.float32)
    directions_world = directions_camera @ rotation.T
    origins = np.broadcast_to(world_from_camera[:3, 3].astype(np.float32), directions_world.shape)
    return np.concatenate((origins, directions_world), axis=-1).astype(np.float32)


def _cast(scene, rays: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    o3d = require_open3d()
    result = scene.cast_rays(o3d.core.Tensor(rays, dtype=o3d.core.Dtype.Float32), nthreads=4)
    return result["t_hit"].numpy(), result["primitive_ids"].numpy()


def _large_surface_metrics(counts: dict, owners: dict, object_count: int, threshold: float) -> dict:
    large = {int(key): int(value) for key, value in counts.items() if value >= threshold}
    by_object = {index: 0 for index in range(1, object_count + 1)}
    for instance_id in large:
        owner = int(owners.get(instance_id, owners.get(str(instance_id), 0)))
        if owner in by_object:
            by_object[owner] += 1
    return {
        "large_target_instances": len(large),
        "large_target_instance_points": large,
        "large_target_instances_by_object": by_object,
        "large_target_point_count": sum(large.values()),
    }


def _isolated_object_scenes(geometry: dict) -> list[tuple]:
    """Keep original triangle indices so isolated and combined Face IDs agree."""
    result = []
    for object_id in np.unique(geometry["triangle_object"]):
        indices = np.flatnonzero(geometry["triangle_object"] == object_id)
        result.append((_ray_scene({"vertices": geometry["vertices"], "triangles": geometry["triangles"][indices]}), indices))
    return result


def _measure_large_face_visibility(geometry, isolated_scenes, rays, visible_counts, threshold):
    """Inter-object occlusion relative to the same object's isolated view.

    Self-occluded/back-facing surfaces are not part of this reference.
    """
    fractions, isolated_counts = {}, {}
    for isolated, original_indices in isolated_scenes:
        depth, triangle_ids = _cast(isolated, rays)
        hit = original_indices[triangle_ids[np.isfinite(depth)].astype(np.int64)]
        target = hit[geometry["triangle_type"][hit] < 4]
        ids, counts = np.unique(geometry["triangle_instance"][target], return_counts=True)
        for instance_id, count in zip(ids, counts):
            if int(count) >= threshold:
                instance_id = int(instance_id)
                isolated_counts[instance_id] = int(count)
                fractions[instance_id] = min(1.0, visible_counts.get(instance_id, 0) / int(count))
    return {
        "large_face_visible_fraction": fractions,
        "isolated_large_face_points": isolated_counts,
        "minimum_large_face_visibility": min(fractions.values(), default=0.0),
        "reference": "isolated object at the same camera; excludes self-occluded/back-facing surfaces",
    }


def assess_pilot_quality(scene_spec: dict, pilot: dict, config: dict) -> dict:
    """Evaluate pilot pixels in equivalent 1024-resolution point counts."""
    if not config["quality"].get("enabled"):
        return {"accepted": True, "reasons": [], "policy": "disabled"}
    profile = config["quality"]["profiles"][scene_spec["difficulty"]]
    base_width, base_height = config["dataset"]["resolutions"]["base"]
    scale = (base_width * base_height) / (
        int(config["camera"]["pilot_width"]) * int(config["camera"]["pilot_height"])
    )
    object_points = {
        object_id: int(round(pilot["pilot_object_pixels"].get(object_id, 0) * scale))
        for object_id in range(1, len(scene_spec["objects"]) + 1)
    }
    usable_threshold = int(config["quality"]["usable_instance_points"])
    target_instance_points = {
        int(instance_id): int(round(count * scale))
        for instance_id, count in pilot.get("pilot_target_instance_pixels", {}).items()
    }
    usable_ids = {
        instance_id for instance_id, count in target_instance_points.items() if count >= usable_threshold
    }
    usable_by_object = {object_id: 0 for object_id in object_points}
    for instance_id in usable_ids:
        object_id = int(pilot["pilot_target_instance_objects"].get(instance_id, 0))
        if object_id in usable_by_object:
            usable_by_object[object_id] += 1
    minimum_usable = max(
        int(profile["min_usable_target_instances"]),
        int(config["quality"]["minimum_usable_instances_per_object"]) * len(scene_spec["objects"])
    )
    reasons = []
    if config["quality"].get("enforce_occupancy", True) and float(pilot["pilot_occupancy"]) < float(profile["min_occupancy"]):
        reasons.append("occupancy_below_threshold")
    if min(object_points.values(), default=0) < int(profile["min_object_points"]):
        reasons.append("object_points_below_threshold")
    if len(usable_ids) < minimum_usable:
        reasons.append("too_few_usable_target_instances")
    if min(usable_by_object.values(), default=0) < 1:
        reasons.append("object_without_usable_target_instance")
    large = _large_surface_metrics(
        target_instance_points, pilot.get("pilot_target_instance_objects", {}),
        len(scene_spec["objects"]), config["quality"]["large_instance_points"],
    )
    if config["quality"].get("focus") == "large_surfaces":
        if min(large["large_target_instances_by_object"].values(), default=0) < 1:
            reasons.append("object_without_large_target_face")
        if float(pilot.get("face_visibility", {}).get("minimum_large_face_visibility", 0)) < float(config["quality"]["minimum_large_face_visibility"]):
            reasons.append("large_face_occluded")
    return {
        "accepted": not reasons,
        "reasons": reasons,
        "policy": scene_spec["difficulty"],
        "estimated_base_object_points": object_points,
        "estimated_base_target_instance_points": target_instance_points,
        "usable_target_instances": len(usable_ids),
        "usable_target_instances_by_object": usable_by_object,
        "required_usable_target_instances": minimum_usable,
        "thresholds": profile,
        **large,
        "face_visibility": pilot.get("face_visibility"),
    }


def _choose_camera(scene_spec: dict, geometry: dict, ray_scene, config: dict) -> tuple[np.ndarray, dict]:
    vertices = geometry["vertices"].astype(np.float64)
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    center = 0.5 * (low + high)
    radius = max(float(np.linalg.norm(high - low) * 0.5), 1.0e-4)
    camera_config = config["camera"]
    fov = float(camera_config["vertical_fov_degrees"])
    rng = np.random.default_rng(int(scene_spec["seed"]))
    directions = []
    if scene_spec.get("camera_hint"):
        directions.append(np.asarray(scene_spec["camera_hint"], dtype=np.float64))
    if len(scene_spec["objects"]) > 1:
        for degrees in camera_config.get("multi_object_elevations_degrees", []):
            elevation = math.radians(float(degrees))
            for azimuth in np.linspace(0, 2 * math.pi, 8, endpoint=False):
                directions.append(np.asarray([
                    math.cos(elevation) * math.cos(azimuth),
                    math.cos(elevation) * math.sin(azimuth), math.sin(elevation),
                ]))
    for _ in range(int(camera_config["candidate_views"])):
        azimuth = rng.uniform(0, 2 * math.pi)
        elevation = rng.uniform(math.radians(18), math.radians(65))
        directions.append(
            np.asarray(
                [math.cos(elevation) * math.cos(azimuth), math.cos(elevation) * math.sin(azimuth), math.sin(elevation)]
            )
        )
    width, height = int(camera_config["pilot_width"]), int(camera_config["pilot_height"])
    intrinsic = camera_intrinsics(width, height, fov)
    tan_vertical = math.tan(math.radians(fov) * 0.5)
    tan_horizontal = tan_vertical * width / height
    margin = float(scene_spec.get("camera_frame_margin", camera_config["frame_margin"]))
    best = None
    ranked = []
    quality_enabled = bool(config["quality"].get("enabled"))
    profile = config["quality"]["profiles"][scene_spec["difficulty"]]
    base_width, base_height = config["dataset"]["resolutions"]["base"]
    pilot_to_base = (base_width * base_height) / (width * height)
    minimum_object_pilot = float(profile["min_object_points"]) / pilot_to_base
    usable_instance_pilot = float(config["quality"]["usable_instance_points"]) / pilot_to_base
    maximum_instance = int(np.max(geometry["triangle_instance"]))
    instance_owner = np.zeros(maximum_instance + 1, dtype=np.int32)
    instance_kind = np.zeros(maximum_instance + 1, dtype=np.uint8)
    instance_owner[geometry["triangle_instance"]] = geometry["triangle_object"]
    instance_kind[geometry["triangle_instance"]] = geometry["triangle_type"]
    for direction in directions:
        direction = direction / np.linalg.norm(direction)
        orientation = look_at_world_from_camera(center + direction, center)
        relative_camera = (vertices - center) @ orientation[:3, :3]
        required_distance = max(
            float(np.max(margin * np.abs(relative_camera[:, 0]) / tan_horizontal - relative_camera[:, 2])),
            float(np.max(margin * np.abs(relative_camera[:, 1]) / tan_vertical - relative_camera[:, 2])),
            float(-np.min(relative_camera[:, 2]) + radius * 1.0e-4),
        )
        eye = center + max(required_distance, radius * 1.0e-4) * direction
        world_from_camera = look_at_world_from_camera(eye, center)
        depth, triangle_ids = _cast(ray_scene, _rays(width, height, intrinsic, world_from_camera))
        valid = np.isfinite(depth)
        hit_ids = triangle_ids[valid].astype(np.int64)
        if len(hit_ids):
            hit_objects = geometry["triangle_object"][hit_ids]
            hit_instance_values = geometry["triangle_instance"][hit_ids]
            object_histogram = np.bincount(hit_objects)
            object_values = np.flatnonzero(object_histogram)
            objects = len(object_values)
            instance_histogram = np.bincount(hit_instance_values, minlength=maximum_instance + 1)
            hit_instances = np.flatnonzero(instance_histogram)
            instances = len(hit_instances)
            small_visible = int(np.count_nonzero(np.isin(hit_instances, geometry["small_instance_ids"])))
            object_pixels = {int(key): int(object_histogram[key]) for key in object_values}
            target_values = hit_instances[instance_kind[hit_instances] < 4]
            target = int(instance_histogram[target_values].sum())
            target_instance_pixels = {
                int(key): int(instance_histogram[key]) for key in target_values
            }
            target_instance_objects = {int(key): int(instance_owner[key]) for key in target_values}
        else:
            objects = instances = target = 0
            small_visible = 0
            object_pixels = {}
            target_instance_pixels = {}
            target_instance_objects = {}
        occupancy = float(np.mean(valid))
        padded_object_counts = [object_pixels.get(index, 0) for index in range(1, len(scene_spec["objects"]) + 1)]
        qualified_objects = sum(value >= minimum_object_pilot for value in padded_object_counts)
        usable_instances = sum(value >= usable_instance_pilot for value in target_instance_pixels.values())
        if camera_config["objective"] == "large_surfaces":
            large = _large_surface_metrics(
                target_instance_pixels, target_instance_objects, len(scene_spec["objects"]),
                config["quality"]["large_instance_points"] / pilot_to_base,
            )
            score = (
                qualified_objects,
                sum(value > 0 for value in large["large_target_instances_by_object"].values()),
                min((max((value for key, value in target_instance_pixels.items()
                          if target_instance_objects[key] == object_id), default=0)
                     for object_id in range(1, len(scene_spec["objects"]) + 1)), default=0),
                large["large_target_point_count"],
                min(padded_object_counts, default=0),
            )
        elif quality_enabled:
            score = (
                qualified_objects,
                min(padded_object_counts, default=0),
                usable_instances,
                instances,
                occupancy,
            )
        else:
            score = (objects, instances, small_visible, occupancy, target / max(1, valid.size))
        candidate = (
            score,
            world_from_camera,
            {
                "pilot_objects": int(objects),
                "pilot_instances": int(instances),
                "pilot_occupancy": occupancy,
                "pilot_object_pixels": object_pixels,
                "pilot_small_instances": small_visible,
                "pilot_target_instance_pixels": target_instance_pixels,
                "pilot_target_instance_objects": target_instance_objects,
            },
        )
        if best is None or candidate[0] > best[0]:
            best = candidate
        ranked.append(candidate)
    if camera_config["objective"] == "large_surfaces":
        isolated = _isolated_object_scenes(geometry)
        # Only raycast isolated objects for the best initial views.
        ranked.sort(key=lambda item: item[0], reverse=True)
        for candidate in ranked[:int(config["quality"]["occlusion_candidate_views"])]:
            visibility = _measure_large_face_visibility(
                geometry, isolated, _rays(width, height, intrinsic, candidate[1]),
                candidate[2]["pilot_target_instance_pixels"],
                config["quality"]["large_instance_points"] / pilot_to_base,
            )
            candidate[2]["face_visibility"] = {**visibility, "resolution": [width, height]}
            if assess_pilot_quality(scene_spec, candidate[2], config)["accepted"]:
                best = candidate
                break
        else:
            raise RuntimeError(f"no view preserves the large faces of {scene_spec['scene_id']} within quality gates")
    required_objects = len(scene_spec["objects"]) if quality_enabled else max(
        1, int(math.ceil(0.8 * len(scene_spec["objects"])))
    )
    if best is None or best[2]["pilot_objects"] < required_objects:
        raise RuntimeError(f"unable to find a visible camera for {scene_spec['scene_id']}")
    return best[1], best[2]


def _preview(path: Path, depth, type_image, instance_image, object_image) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    max_side = 1200
    stride = max(1, int(math.ceil(max(depth.shape) / max_side)))
    depth_view = depth[::stride, ::stride]
    type_view = np.asarray(type_image[::stride, ::stride], dtype=np.uint8)
    instance_view = np.asarray(instance_image[::stride, ::stride], dtype=np.uint64)
    object_view = np.asarray(object_image[::stride, ::stride], dtype=np.uint64)
    type_palette = np.asarray(
        [[0, 0, 0], [66, 135, 245], [239, 83, 80], [255, 193, 7], [158, 158, 158]],
        dtype=np.uint8,
    )

    def id_colors(values):
        colors = np.stack(
            (
                (values * 37 + 17) % 251 + 4,
                (values * 67 + 29) % 251 + 4,
                (values * 97 + 43) % 251 + 4,
            ),
            axis=-1,
        ).astype(np.uint8)
        colors[values == 0] = 0
        return colors

    images = [depth_view, type_palette[type_view], id_colors(instance_view), id_colors(object_view)]
    titles = ["Z depth (m)", "primitive type", "surface instance", "object instance"]
    cmaps = ["viridis", None, None, None]
    figure, axes = plt.subplots(2, 2, figsize=(12, 10))
    for axis, image, title, cmap in zip(axes.flat, images, titles, cmaps):
        shown = np.asarray(image)
        if title == "Z depth (m)":
            shown = np.ma.masked_where(shown <= 0, shown)
        axis.imshow(shown, cmap=cmap, interpolation="nearest")
        axis.set_title(title)
        axis.axis("off")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _visibility_tier(point_count: int) -> str:
    if point_count < 100:
        return "tiny"
    if point_count < 1000:
        return "small"
    if point_count < 10000:
        return "medium"
    return "large"


def assess_render_quality(
    scene_spec: dict,
    point_count: int,
    width: int,
    height: int,
    object_counts: dict[int, int],
    primitives: list[dict],
    config: dict,
    face_visibility: dict | None = None,
) -> dict:
    if not config["quality"].get("enabled"):
        return {"accepted": True, "reasons": [], "policy": "disabled"}
    profile = config["quality"]["profiles"][scene_spec["difficulty"]]
    object_points = {
        object_id: int(object_counts.get(object_id, 0))
        for object_id in range(1, len(scene_spec["objects"]) + 1)
    }
    threshold = int(config["quality"]["usable_instance_points"])
    usable = [
        primitive
        for primitive in primitives
        if primitive["type"] in TARGET_TYPES and int(primitive["visible_point_count"]) >= threshold
    ]
    usable_by_object = {object_id: 0 for object_id in object_points}
    for primitive in usable:
        usable_by_object[int(primitive["object_id"])] += 1
    required = max(int(profile["min_usable_target_instances"]),
                   int(config["quality"]["minimum_usable_instances_per_object"]) * len(scene_spec["objects"]))
    occupancy = point_count / (width * height)
    reasons = []
    if config["quality"].get("enforce_occupancy", True) and occupancy < float(profile["min_occupancy"]):
        reasons.append("occupancy_below_threshold")
    if min(object_points.values(), default=0) < int(profile["min_object_points"]):
        reasons.append("object_points_below_threshold")
    if len(usable) < required:
        reasons.append("too_few_usable_target_instances")
    if min(usable_by_object.values(), default=0) < 1:
        reasons.append("object_without_usable_target_instance")
    base_width, base_height = config["dataset"]["resolutions"]["base"]
    resolution_scale = (width * height) / (base_width * base_height)
    large = _large_surface_metrics(
        {p["instance_id"]: p["visible_point_count"] for p in primitives if p["type"] in TARGET_TYPES},
        {p["instance_id"]: p["object_id"] for p in primitives}, len(scene_spec["objects"]),
        config["quality"]["large_instance_points"] * resolution_scale,
    )
    if config["quality"].get("focus") == "large_surfaces":
        if min(large["large_target_instances_by_object"].values(), default=0) < 1:
            reasons.append("object_without_large_target_face")
        if not face_visibility or face_visibility["minimum_large_face_visibility"] < config["quality"]["minimum_large_face_visibility"]:
            reasons.append("large_face_occluded")
    return {
        "accepted": not reasons,
        "reasons": reasons,
        "policy": scene_spec["difficulty"],
        "occupancy": occupancy,
        "object_points": object_points,
        "minimum_object_points": min(object_points.values(), default=0),
        "usable_target_instances": len(usable),
        "usable_target_instances_by_object": usable_by_object,
        "tiny_target_instances": sum(
            primitive["type"] in TARGET_TYPES and int(primitive["visible_point_count"]) < threshold
            for primitive in primitives
        ),
        "required_usable_target_instances": required,
        "thresholds": profile,
        **large,
        "large_instance_threshold_points": config["quality"]["large_instance_points"] * resolution_scale,
        "face_visibility": face_visibility,
    }


def _render_resolution(
    output: Path,
    scene_spec: dict,
    geometry: dict,
    ray_scene,
    world_from_camera: np.ndarray,
    pilot: dict,
    width: int,
    height: int,
    config: dict,
) -> dict:
    started = time.perf_counter()
    fov = float(config["camera"]["vertical_fov_degrees"])
    intrinsic = camera_intrinsics(width, height, fov)
    camera_from_world = np.linalg.inv(world_from_camera)
    with atomic_directory(output) as temp:
        depth = np.lib.format.open_memmap(temp / "depth.npy", mode="w+", dtype=np.float32, shape=(height, width))
        type_image = np.lib.format.open_memmap(temp / "type.npy", mode="w+", dtype=np.uint8, shape=(height, width))
        instance_image = np.lib.format.open_memmap(temp / "instance.npy", mode="w+", dtype=np.uint32, shape=(height, width))
        object_image = np.lib.format.open_memmap(temp / "object.npy", mode="w+", dtype=np.uint16, shape=(height, width))
        valid_mask = np.lib.format.open_memmap(temp / "valid_mask.npy", mode="w+", dtype=np.bool_, shape=(height, width))
        tile_width, tile_height = int(config["render"]["tile_width"]), int(config["render"]["tile_height"])
        for y0 in range(0, height, tile_height):
            y1 = min(height, y0 + tile_height)
            for x0 in range(0, width, tile_width):
                x1 = min(width, x0 + tile_width)
                tile_depth, triangle_ids = _cast(
                    ray_scene, _rays(width, height, intrinsic, world_from_camera, x0, y0, x1, y1)
                )
                tile_valid = np.isfinite(tile_depth)
                depth[y0:y1, x0:x1] = np.where(tile_valid, tile_depth, 0).astype(np.float32)
                valid_mask[y0:y1, x0:x1] = tile_valid
                tile_type = np.zeros(tile_valid.shape, dtype=np.uint8)
                tile_instance = np.zeros(tile_valid.shape, dtype=np.uint32)
                tile_object = np.zeros(tile_valid.shape, dtype=np.uint16)
                ids = triangle_ids[tile_valid].astype(np.int64)
                tile_type[tile_valid] = geometry["triangle_type"][ids]
                tile_instance[tile_valid] = geometry["triangle_instance"][ids]
                tile_object[tile_valid] = geometry["triangle_object"][ids]
                type_image[y0:y1, x0:x1] = tile_type
                instance_image[y0:y1, x0:x1] = tile_instance
                object_image[y0:y1, x0:x1] = tile_object
        for array in (depth, type_image, instance_image, object_image, valid_mask):
            array.flush()
        point_count = write_binary_ply_from_depth(temp / "pointcloud.ply", depth, valid_mask, intrinsic)
        write_point_labels(temp / "point_labels.npz", valid_mask, type_image, instance_image, object_image)
        if config["render"].get("export_pcd"):
            write_binary_pcd_from_depth(temp / "pointcloud.pcd", depth, valid_mask, intrinsic)
        visible_ids, visible_counts = np.unique(instance_image[valid_mask], return_counts=True)
        count_lookup = {int(instance): int(count) for instance, count in zip(visible_ids, visible_counts)}
        visible_primitives = []
        for primitive in geometry["primitives"]:
            count = count_lookup.get(int(primitive["instance_id"]), 0)
            if count == 0:
                continue
            value = {**primitive, "visible_point_count": count}
            value["visibility_tier"] = _visibility_tier(count)
            value["camera_parameters"] = transform_primitive(primitive["world_parameters"], camera_from_world)
            visible_primitives.append(value)
        object_values, object_value_counts = np.unique(object_image[valid_mask], return_counts=True)
        object_counts = {
            int(object_id): int(count) for object_id, count in zip(object_values, object_value_counts)
        }
        face_visibility = None
        if config["quality"].get("focus") == "large_surfaces":
            if [width, height] == list(config["dataset"]["resolutions"]["base"]):
                face_visibility = _measure_large_face_visibility(
                    geometry, _isolated_object_scenes(geometry),
                    _rays(width, height, intrinsic, world_from_camera), count_lookup,
                    config["quality"]["large_instance_points"],
                )
                face_visibility["resolution"] = [width, height]
            else:
                face_visibility = pilot.get("face_visibility")
        quality_metrics = assess_render_quality(
            scene_spec,
            point_count,
            width,
            height,
            object_counts,
            visible_primitives,
            config,
            face_visibility=face_visibility,
        )
        base_resolution = list(config["dataset"]["resolutions"]["base"])
        if config["quality"].get("enabled") and [width, height] == base_resolution and not quality_metrics["accepted"]:
            for array in (depth, type_image, instance_image, object_image, valid_mask):
                mmap_handle = getattr(array, "_mmap", None)
                if mmap_handle is not None:
                    mmap_handle.close()
            raise RuntimeError(
                f"scene {scene_spec['scene_id']} failed rendered quality gate: "
                + ", ".join(quality_metrics["reasons"])
            )
        camera = {
            "schema_version": 1,
            "width": width,
            "height": height,
            "intrinsic": intrinsic.tolist(),
            "world_from_camera": world_from_camera.tolist(),
            "camera_from_world": camera_from_world.tolist(),
            "depth_definition": "camera Z in meters; invalid pixels are zero and valid_mask is authoritative",
            "camera_coordinates": "+X right, +Y down, +Z forward",
            "world_coordinates": "right-handed, +Z up",
        }
        write_json(temp / "camera.json", camera)
        write_json(temp / "primitives.json", {"schema_version": 1, "primitives": visible_primitives})
        metadata = {
            "schema_version": 1,
            "dataset_id": config["dataset"]["id"],
            "scene_id": scene_spec["scene_id"],
            "split": scene_spec.get("split", "unspecified"),
            "difficulty": scene_spec["difficulty"],
            "layout": scene_spec["layout"],
            "seed": scene_spec["seed"],
            "resolution": [width, height],
            "point_count": point_count,
            "valid_fraction": point_count / (width * height),
            "object_count": len(scene_spec["objects"]),
            "visible_surface_count": len(visible_primitives),
            "pilot_camera_score": pilot,
            "quality_metrics": quality_metrics,
            "objects": scene_spec["objects"],
            "generation_seconds": time.perf_counter() - started,
        }
        write_json(temp / "metadata.json", metadata)
        _preview(temp / "preview.png", depth, type_image, instance_image, object_image)
        # Windows refuses to rename a directory containing open memory-mapped
        # files. Explicitly close every NPY mapping before atomic publication.
        for array in (depth, type_image, instance_image, object_image, valid_mask):
            mmap_handle = getattr(array, "_mmap", None)
            if mmap_handle is not None:
                mmap_handle.close()
    return metadata


def generate_dataset(manifest_path: str | Path, config: dict, *, scene_ids: set[str] | None = None) -> dict:
    from .validate import REQUIRED_FILES
    manifest = read_json(manifest_path)
    catalog_path = Path(manifest["catalog"])
    assets, step_root = _catalog_context(catalog_path)
    output_root = Path(config["paths"]["output"])
    output_root.mkdir(parents=True, exist_ok=True)
    completed = []
    failed = []
    for scene_spec in manifest["scenes"]:
        if scene_ids and scene_spec["scene_id"] not in scene_ids:
            continue
        scene_dir = output_root / scene_spec["scene_id"]
        try:
            render_dirs = [scene_dir / "renders" / f"{width}x{height}" for width, height in scene_spec["resolutions"]]
            existing_scene_file = scene_dir / "scene.json"
            if existing_scene_file.exists():
                existing_scene = read_json(existing_scene_file)
                matching = all(existing_scene.get(key) == scene_spec.get(key)
                               for key in ("objects", "world_from_camera", "resolutions", "seed"))
                if not matching and any(path.exists() for path in render_dirs):
                    raise RuntimeError("existing renders belong to a different frozen scene; use a new output directory")
                if matching and all(all((path / name).is_file() for name in REQUIRED_FILES) for path in render_dirs):
                    # Avoid reparsing and remeshing CAD when only another scene
                    # needs repair. Full validation still runs in the build driver.
                    completed.extend(str(path) for path in render_dirs)
                    continue
            geometry = _load_scene_geometry(scene_spec, assets, step_root, config)
            ray_scene = _ray_scene(geometry)
            if scene_spec.get("world_from_camera"):
                world_from_camera = np.asarray(scene_spec["world_from_camera"], dtype=np.float64)
                pilot = scene_spec.get("pilot_camera_score", {})
            else:
                world_from_camera, pilot = _choose_camera(scene_spec, geometry, ray_scene, config)
            scene_dir.mkdir(parents=True, exist_ok=True)
            write_json(scene_dir / "scene.json", {**scene_spec, "world_from_camera": world_from_camera.tolist()})
            for width, height in scene_spec["resolutions"]:
                render_dir = scene_dir / "renders" / f"{width}x{height}"
                if render_dir.exists():
                    completed.append(str(render_dir))
                    continue
                _render_resolution(
                    render_dir, scene_spec, geometry, ray_scene, world_from_camera, pilot, width, height, config
                )
                completed.append(str(render_dir))
                print(f"generated {render_dir}")
        except Exception as error:
            failed.append({"scene_id": scene_spec["scene_id"], "error": f"{type(error).__name__}: {error}"})
            print(f"FAILED {scene_spec['scene_id']}: {error}")
    summary = {"completed_renders": len(completed), "failed_scenes": failed, "output_root": str(output_root)}
    write_json(output_root.parent / "generation.json", summary)
    return summary
