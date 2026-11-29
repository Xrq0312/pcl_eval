"""Dataset inventory, CSV tables, plots, Markdown, and hashes."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

import numpy as np

from .util import read_json, sha256_file, write_json
from .validate import REQUIRED_FILES, discover_renders


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _plots(report_dir: Path, instance_rows: list[dict], scene_rows: list[dict]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    types = [row["type"] for row in instance_rows]
    counts = Counter(types)
    labels = ["plane", "sphere", "cylinder", "other"]
    axes[0].bar(labels, [counts.get(label, 0) for label in labels])
    axes[0].set_title("Visible surface instances")
    point_counts = [row["point_count"] for row in instance_rows if row["point_count"] > 0]
    if point_counts:
        axes[1].hist(np.log10(point_counts), bins=30)
    axes[1].set_xlabel("log10(points per instance)")
    axes[1].set_title("Instance size distribution")
    figure.tight_layout()
    figure.savefig(report_dir / "statistics.png", dpi=140)
    plt.close(figure)


def build_report(dataset_root: str | Path, report_root: str | Path, include_hashes: bool = False,
                 config: dict | None = None) -> dict:
    if config is None:
        from .config import load_config
        config = load_config(None)
    large_focus = config["quality"].get("focus") == "large_surfaces"
    root = Path(dataset_root)
    destination = Path(report_root)
    destination.mkdir(parents=True, exist_ok=True)
    renders = discover_renders(root)
    scene_rows = []
    instance_rows = []
    hashes = []
    dataset_ids = set()
    for render in renders:
        metadata = read_json(render / "metadata.json")
        dataset_ids.add(metadata.get("dataset_id", "unknown"))
        primitives = read_json(render / "primitives.json")["primitives"]
        validation_path = render / "validation.json"
        validation = read_json(validation_path) if validation_path.exists() else {"valid": None, "primitive_residuals": []}
        residual_lookup = {item["instance_id"]: item for item in validation.get("primitive_residuals", [])}
        size_bytes = sum((render / name).stat().st_size for name in REQUIRED_FILES if (render / name).exists())
        pointcloud_bytes = (render / "pointcloud.ply").stat().st_size
        resolution = f"{metadata['resolution'][0]}x{metadata['resolution'][1]}"
        quality = metadata.get("quality_metrics", {})
        if quality.get("object_points"):
            minimum_object_points = min(int(value) for value in quality["object_points"].values())
        else:
            with np.load(render / "point_labels.npz") as labels:
                object_ids, object_counts = np.unique(labels["object_id"], return_counts=True)
            lookup = {int(key): int(value) for key, value in zip(object_ids, object_counts)}
            minimum_object_points = min(
                (lookup.get(index, 0) for index in range(1, int(metadata["object_count"]) + 1)),
                default=0,
            )
        scene_rows.append(
            {
                "scene_id": metadata["scene_id"],
                "split": metadata.get("split", "unspecified"),
                "render_dir": str(render.relative_to(root)),
                "difficulty": metadata["difficulty"],
                "layout": metadata["layout"],
                "resolution": resolution,
                "object_count": metadata["object_count"],
                "surface_count": metadata["visible_surface_count"],
                "point_count": metadata["point_count"],
                "valid_fraction": metadata["valid_fraction"],
                "generation_seconds": metadata["generation_seconds"],
                "size_bytes": size_bytes,
                "pointcloud_bytes": pointcloud_bytes,
                "validation_passed": validation.get("valid"),
                "minimum_object_points": minimum_object_points,
                "usable_target_instances": quality.get("usable_target_instances"),
                "tiny_target_instances": quality.get("tiny_target_instances"),
                "quality_gate_passed": quality.get("accepted"),
                "large_target_instances": quality.get("large_target_instances"),
                "minimum_large_faces_per_object": min(quality.get("large_target_instances_by_object", {}).values(), default=0),
                "minimum_large_face_visibility": (quality.get("face_visibility") or {}).get("minimum_large_face_visibility"),
            }
        )
        for primitive in primitives:
            residual = residual_lookup.get(primitive["instance_id"], {})
            instance_rows.append(
                {
                    "scene_id": metadata["scene_id"],
                    "resolution": resolution,
                    "object_id": primitive["object_id"],
                    "instance_id": primitive["instance_id"],
                    "cad_face_id": primitive["cad_face_id"],
                    "source_model_id": primitive["source_model_id"],
                    "type": primitive["type"],
                    "point_count": primitive["visible_point_count"],
                    "visibility_tier": primitive.get("visibility_tier"),
                    "mean_m": residual.get("mean_m"),
                    "p95_m": residual.get("p95_m"),
                    "max_m": residual.get("max_m"),
                }
            )
        if include_hashes:
            for path in sorted(render.iterdir()):
                if path.is_file():
                    hashes.append(
                        {
                            "path": path.relative_to(root).as_posix(),
                            "bytes": path.stat().st_size,
                            "sha256": sha256_file(path),
                        }
                    )
    scene_fields = [
        "scene_id", "split", "render_dir", "difficulty", "layout", "resolution", "object_count",
        "surface_count", "point_count", "valid_fraction", "generation_seconds", "size_bytes",
        "pointcloud_bytes", "validation_passed",
        "minimum_object_points", "usable_target_instances", "tiny_target_instances",
        "quality_gate_passed",
        "large_target_instances", "minimum_large_faces_per_object", "minimum_large_face_visibility",
    ]
    instance_fields = [
        "scene_id", "resolution", "object_id", "instance_id", "cad_face_id", "source_model_id",
        "type", "point_count", "visibility_tier", "mean_m", "p95_m", "max_m",
    ]
    _write_csv(destination / "scenes.csv", scene_rows, scene_fields)
    _write_csv(destination / "instances.csv", instance_rows, instance_fields)
    if include_hashes:
        _write_csv(destination / "sha256.csv", hashes, ["path", "bytes", "sha256"])
    type_counts = Counter(row["type"] for row in instance_rows)
    resolution_counts = Counter(row["resolution"] for row in scene_rows)
    unique_instances = {
        (row["scene_id"], row["instance_id"], row["type"])
        for row in instance_rows
    }
    unique_type_counts = Counter(kind for _, _, kind in unique_instances)
    type_scene_counts = {
        kind: len({row["scene_id"] for row in instance_rows if row["type"] == kind})
        for kind in ("plane", "sphere", "cylinder")
    }
    base_width, base_height = config["dataset"]["resolutions"]["base"]
    base_name = f"{base_width}x{base_height}"
    low_resolution_instances = [row for row in instance_rows if row["resolution"] == base_name]
    base_scene_rows = {}
    for row in scene_rows:
        base_scene_rows.setdefault(row["scene_id"], row)
    difficulty_counts = Counter(row["difficulty"] for row in base_scene_rows.values())
    split_counts = Counter(row["split"] for row in base_scene_rows.values())
    part_bands = {
        "1": sum(row["object_count"] == 1 for row in base_scene_rows.values()),
        "2-5": sum(2 <= row["object_count"] <= 5 for row in base_scene_rows.values()),
        "6-10": sum(6 <= row["object_count"] <= 10 for row in base_scene_rows.values()),
    }
    size_bin_counts = {}
    for kind in ("plane", "sphere", "cylinder"):
        values = [row["point_count"] for row in low_resolution_instances if row["type"] == kind]
        size_bin_counts[kind] = {
            "small_1_999": sum(1 <= value < 1000 for value in values),
            "medium_1000_9999": sum(1000 <= value < 10000 for value in values),
            "large_10000_plus": sum(value >= 10000 for value in values),
        }
    quality_protocol = any(
        row["quality_gate_passed"] is not None for row in base_scene_rows.values()
    )
    protocol_checks = {
        "base_scenes_100": len(set(row["scene_id"] for row in scene_rows)) == 100,
        "renders_170": len(scene_rows) == 170,
        "resolution_counts": dict(resolution_counts) == {
            "x".join(map(str, config["dataset"]["resolutions"][tier])): count
            for tier, count in (("base", 100), ("medium", 50), ("high", 20))
        },
        "difficulty_counts": dict(difficulty_counts) == {
            "simple": 20, "medium": 40, "complex": 30, "hard": 10
        },
        "part_count_bands": part_bands == {"1": 30, "2-5": 50, "6-10": 20},
        "split_counts": dict(split_counts) == {"train": 70, "validation": 15, "test": 15},
        "minimum_scene_coverage_per_target_type": all(value >= config["dataset"]["minimum_visible_scenes_per_type"] for value in type_scene_counts.values()),
        "minimum_unique_instances_per_target_type": all(
            unique_type_counts[kind] >= config["dataset"]["minimum_visible_instances_per_type"] for kind in ("plane", "sphere", "cylinder")
        ),
        "ten_instances_per_size_bin_and_type": all(
            value >= 10 for bins in size_bin_counts.values() for value in bins.values()
        ),
        "ten_million_point_sample": max((row["point_count"] for row in scene_rows), default=0) >= 10_000_000,
        "quality_gates_pass": all(
            row["quality_gate_passed"] in (None, True) for row in base_scene_rows.values()
        ),
        "minimum_scene_occupancy_5_percent": min(
            (row["valid_fraction"] for row in base_scene_rows.values()), default=0.0
        ) >= 0.05 if quality_protocol else True,
        "median_scene_occupancy_10_percent": ((
            float(np.median([row["valid_fraction"] for row in base_scene_rows.values()]))
            if base_scene_rows else 0.0
        ) >= 0.10) if quality_protocol else True,
        "all_validations_pass": bool(scene_rows) and all(row["validation_passed"] is True for row in scene_rows),
    }
    if large_focus:
        protocol_checks.pop("ten_instances_per_size_bin_and_type")
        if not config["quality"].get("enforce_occupancy", True):
            protocol_checks.pop("minimum_scene_occupancy_5_percent")
            protocol_checks.pop("median_scene_occupancy_10_percent")
        protocol_checks["part_count_bands"] = (
            sum(1 <= row["object_count"] <= 3 for row in base_scene_rows.values()) == 90
            and sum(4 <= row["object_count"] <= 6 for row in base_scene_rows.values()) == 10
        )
        protocol_checks["all_objects_have_large_target_face"] = all(
            row["minimum_large_faces_per_object"] >= 1 for row in base_scene_rows.values()
        )
        protocol_checks["large_faces_preserved_at_base_resolution"] = all(
            row["minimum_large_face_visibility"] is not None
            and row["minimum_large_face_visibility"] >= config["quality"]["minimum_large_face_visibility"]
            for row in base_scene_rows.values()
        )
        protocol_checks["ten_large_faces_per_target_type"] = all(
            sum(row["type"] == kind and row["point_count"] >= config["quality"]["large_instance_points"]
                for row in low_resolution_instances) >= 10 for kind in ("plane", "sphere", "cylinder")
        )
    residual_summary = {}
    for kind in ("plane", "sphere", "cylinder"):
        values = [row for row in instance_rows if row["type"] == kind and row["mean_m"] is not None]
        total = sum(row["point_count"] for row in values)
        residual_summary[kind] = {
            "instance_observations": len(values),
            "weighted_mean_m": (
                sum(row["mean_m"] * row["point_count"] for row in values) / total if total else None
            ),
            "p95_of_instance_p95_m": (
                float(np.percentile([row["p95_m"] for row in values], 95)) if values else None
            ),
            "max_m": max((row["max_m"] for row in values), default=None),
        }
    pointcloud_sizes = [row["pointcloud_bytes"] for row in scene_rows]
    point_counts_by_resolution = {}
    for resolution in sorted(resolution_counts):
        values = [row["point_count"] for row in scene_rows if row["resolution"] == resolution]
        point_counts_by_resolution[resolution] = {
            "samples": len(values),
            "min": min(values),
            "mean": float(np.mean(values)),
            "max": max(values),
        }
    summary = {
        "schema_version": 1,
        "focus": config["quality"]["focus"],
        "dataset_id": next(iter(dataset_ids)) if len(dataset_ids) == 1 else "mixed",
        "base_scene_count": len(set(row["scene_id"] for row in scene_rows)),
        "render_count": len(scene_rows),
        "object_observations": sum(row["object_count"] for row in scene_rows),
        "visible_instance_counts": dict(type_counts),
        "unique_visible_instance_counts": dict(unique_type_counts),
        "target_type_scene_counts": type_scene_counts,
        "target_type_size_bins_at_1024": size_bin_counts,
        "resolution_counts": dict(resolution_counts),
        "point_counts_by_resolution": point_counts_by_resolution,
        "split_counts": dict(split_counts),
        "total_points": sum(row["point_count"] for row in scene_rows),
        "total_bytes": sum(row["size_bytes"] for row in scene_rows),
        "pointcloud_file_bytes": {
            "total": sum(pointcloud_sizes),
            "min": min(pointcloud_sizes, default=0),
            "mean": float(np.mean(pointcloud_sizes)) if pointcloud_sizes else 0.0,
            "max": max(pointcloud_sizes, default=0),
        },
        "analytic_residual_summary": residual_summary,
        "mean_valid_fraction": float(np.mean([row["valid_fraction"] for row in scene_rows])) if scene_rows else 0.0,
        "base_visibility_quality": {
            "minimum_occupancy": min(
                (row["valid_fraction"] for row in base_scene_rows.values()), default=0.0
            ),
            "median_occupancy": (
                float(np.median([row["valid_fraction"] for row in base_scene_rows.values()]))
                if base_scene_rows else 0.0
            ),
            "minimum_object_points": min(
                (row["minimum_object_points"] for row in base_scene_rows.values()), default=0
            ),
            "median_minimum_object_points": float(np.median([
                row["minimum_object_points"] for row in base_scene_rows.values()
            ])) if base_scene_rows else 0.0,
            "large_target_faces": sum(row["point_count"] >= config["quality"]["large_instance_points"]
                                      and row["type"] in {"plane", "sphere", "cylinder"}
                                      for row in low_resolution_instances),
            "minimum_large_face_visibility": min((row["minimum_large_face_visibility"]
                for row in base_scene_rows.values() if row["minimum_large_face_visibility"] is not None), default=None),
        },
        "generation_seconds": sum(row["generation_seconds"] for row in scene_rows),
        "validation_passed": sum(row["validation_passed"] is True for row in scene_rows),
        "validation_failed": sum(row["validation_passed"] is False for row in scene_rows),
        "hash_manifest_included": include_hashes,
        "protocol_checks": protocol_checks,
        "protocol_passed": all(protocol_checks.values()),
    }
    write_json(destination / "report.json", summary)
    _plots(destination, instance_rows, scene_rows)
    markdown = f"""# {summary['dataset_id']} Dataset Report

- Base scenes: {summary['base_scene_count']}
- Render samples: {summary['render_count']}
- Total points: {summary['total_points']:,}
- Total size: {summary['total_bytes'] / (1024 ** 3):.2f} GiB
- Mean valid-pixel fraction: {summary['mean_valid_fraction']:.4f}
- Point-cloud files: {summary['pointcloud_file_bytes']['total'] / (1024 ** 3):.2f} GiB total
- Generation time: {summary['generation_seconds'] / 3600:.2f} hours
- Validation: {summary['validation_passed']} passed, {summary['validation_failed']} failed
- Resolution counts: {dict(resolution_counts)}
- Visible instance counts: {dict(type_counts)}
- Protocol acceptance: {'PASS' if summary['protocol_passed'] else 'FAIL'}

Machine-readable details are in `report.json`, `scenes.csv`, and `instances.csv`.
"""
    (destination / "report.md").write_text(markdown, encoding="utf-8")
    return summary


def _visibility_inventory(dataset_root: str | Path) -> list[dict]:
    records = []
    for render in discover_renders(dataset_root):
        metadata = read_json(render / "metadata.json")
        if metadata["resolution"] != [1024, 1024]:
            continue
        quality = metadata.get("quality_metrics", {})
        if quality.get("object_points"):
            object_points = [int(value) for value in quality["object_points"].values()]
            usable = int(quality.get("usable_target_instances", 0))
            tiny = int(quality.get("tiny_target_instances", 0))
        else:
            with np.load(render / "point_labels.npz") as labels:
                ids, counts = np.unique(labels["object_id"], return_counts=True)
            lookup = {int(key): int(value) for key, value in zip(ids, counts)}
            object_points = [lookup.get(index, 0) for index in range(1, metadata["object_count"] + 1)]
            primitives = read_json(render / "primitives.json")["primitives"]
            target = [item for item in primitives if item["type"] in {"plane", "sphere", "cylinder"}]
            usable = sum(int(item["visible_point_count"]) >= 100 for item in target)
            tiny = sum(int(item["visible_point_count"]) < 100 for item in target)
        records.append(
            {
                "scene_id": metadata["scene_id"],
                "difficulty": metadata["difficulty"],
                "occupancy": float(metadata["valid_fraction"]),
                "minimum_object_points": min(object_points, default=0),
                "usable_target_instances": usable,
                "tiny_target_instances": tiny,
                "preview": str(render / "preview.png"),
            }
        )
    return records


def _visibility_metrics(records: list[dict]) -> dict:
    occupancies = [item["occupancy"] for item in records]
    object_minima = [item["minimum_object_points"] for item in records]
    return {
        "scenes": len(records),
        "minimum_occupancy": min(occupancies, default=0.0),
        "median_occupancy": float(np.median(occupancies)) if occupancies else 0.0,
        "scenes_below_5_percent": sum(value < 0.05 for value in occupancies),
        "minimum_object_points": min(object_minima, default=0),
        "median_minimum_object_points": (
            float(np.median(object_minima)) if object_minima else 0.0
        ),
        "objects_too_small_scenes": sum(value < 750 for value in object_minima),
        "usable_target_instances": sum(item["usable_target_instances"] for item in records),
        "tiny_target_instances": sum(item["tiny_target_instances"] for item in records),
    }


def _worst_contact_sheet(records: list[dict], output: Path, title: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    worst = sorted(records, key=lambda item: (item["occupancy"], item["minimum_object_points"]))[:20]
    figure, axes = plt.subplots(4, 5, figsize=(20, 14))
    for axis, item in zip(axes.flat, worst):
        axis.imshow(plt.imread(item["preview"]))
        axis.set_title(
            f"{item['scene_id']}\nocc={item['occupancy']:.3f}, min obj={item['minimum_object_points']}",
            fontsize=9,
        )
        axis.axis("off")
    for axis in axes.flat[len(worst):]:
        axis.axis("off")
    figure.suptitle(title)
    figure.tight_layout()
    figure.savefig(output, dpi=110)
    plt.close(figure)


def build_visibility_comparison(
    baseline_root: str | Path, candidate_root: str | Path, output_root: str | Path
) -> dict:
    destination = Path(output_root)
    destination.mkdir(parents=True, exist_ok=True)
    baseline = _visibility_inventory(baseline_root)
    candidate = _visibility_inventory(candidate_root)
    result = {
        "schema_version": 1,
        "baseline_root": str(baseline_root),
        "candidate_root": str(candidate_root),
        "baseline": _visibility_metrics(baseline),
        "candidate": _visibility_metrics(candidate),
    }
    write_json(destination / "comparison.json", result)
    _worst_contact_sheet(baseline, destination / "worst_v1.png", "v1 lowest-visibility scenes")
    _worst_contact_sheet(candidate, destination / "worst_v2.png", "v2 lowest-visibility scenes")
    markdown = f"""# ABC Geometry visibility comparison

| Metric | v1 | v2 |
|---|---:|---:|
| Minimum occupancy | {result['baseline']['minimum_occupancy']:.4f} | {result['candidate']['minimum_occupancy']:.4f} |
| Median occupancy | {result['baseline']['median_occupancy']:.4f} | {result['candidate']['median_occupancy']:.4f} |
| Scenes below 5% | {result['baseline']['scenes_below_5_percent']} | {result['candidate']['scenes_below_5_percent']} |
| Minimum object points | {result['baseline']['minimum_object_points']} | {result['candidate']['minimum_object_points']} |
| Median scene-min object points | {result['baseline']['median_minimum_object_points']:.0f} | {result['candidate']['median_minimum_object_points']:.0f} |
| Scenes with an object below 750 points | {result['baseline']['objects_too_small_scenes']} | {result['candidate']['objects_too_small_scenes']} |

See `worst_v1.png`, `worst_v2.png`, and `comparison.json` for audit details.
"""
    (destination / "comparison.md").write_text(markdown, encoding="utf-8")
    return result
