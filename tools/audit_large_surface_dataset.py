"""Measure image occupancy, major Faces and physical point sampling; render a contact sheet."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np


TARGETS = {"plane", "sphere", "cylinder"}


def inventory(root: Path, large_points: int = 10000) -> dict:
    rows, source_splits = [], {}
    for metadata_path in sorted(root.glob("scene_*/renders/1024x1024/metadata.json")):
        render = metadata_path.parent
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        primitives = json.loads((render / "primitives.json").read_text(encoding="utf-8"))["primitives"]
        camera = json.loads((render / "camera.json").read_text(encoding="utf-8"))
        depth = np.load(render / "depth.npy", mmap_mode="r")
        instances = np.load(render / "instance.npy", mmap_mode="r")
        objects = np.load(render / "object.npy", mmap_mode="r")
        valid = depth > 0
        ids, counts = np.unique(objects[valid], return_counts=True)
        object_points = dict(zip(ids.tolist(), counts.tolist()))
        targets = [p for p in primitives if p["type"] in TARGETS]
        large = [p for p in targets if p["visible_point_count"] >= large_points]
        largest = {obj["object_id"]: max((p["visible_point_count"] for p in targets
                                        if p["object_id"] == obj["object_id"]), default=0)
                   for obj in metadata["objects"]}
        for obj in metadata["objects"]:
            source_splits.setdefault(obj["source_model_id"], set()).add(metadata["split"])
        # Measure actual adjacent-point distances within one CAD Face, excluding
        # depth/background edges; never use a cross-surface jump as spacing.
        height, width = depth.shape
        flat = np.arange(0, height * width - 1, 16)
        pair = (flat % width < width - 1) & (depth.ravel()[flat] > 0)
        flat = flat[pair]
        pair = (instances.ravel()[flat] == instances.ravel()[flat + 1])
        flat = flat[pair]
        z0, z1 = depth.ravel()[flat].astype(float), depth.ravel()[flat + 1].astype(float)
        u, v = flat % width, flat // width
        intrinsic = np.asarray(camera["intrinsic"])
        dz = z1 - z0
        dx = ((u + 1 - intrinsic[0, 2]) * z1 - (u - intrinsic[0, 2]) * z0) / intrinsic[0, 0]
        dy = (v - intrinsic[1, 2]) * dz / intrinsic[1, 1]
        distances = np.sqrt(dx * dx + dy * dy + dz * dz)
        quality = metadata.get("quality_metrics", {})
        rows.append({
            "scene_id": metadata["scene_id"], "split": metadata["split"],
            "difficulty": metadata["difficulty"], "objects": metadata["object_count"],
            "points": metadata["point_count"], "occupancy": metadata["valid_fraction"],
            "minimum_object_points": min(object_points.values(), default=0),
            "minimum_object_largest_target_face_points": min(largest.values(), default=0),
            "large_target_faces": len(large),
            "large_target_point_fraction": sum(p["visible_point_count"] for p in large) / max(metadata["point_count"], 1),
            "adjacent_same_face_spacing_median_m": float(np.median(distances)) if len(distances) else None,
            "minimum_large_face_visibility": (quality.get("face_visibility") or {}).get("minimum_large_face_visibility"),
            "render": str(render),
        })
    values = lambda key: np.asarray([r[key] for r in rows if r[key] is not None])
    summary = {
        "scenes": len(rows),
        "objects_1_to_3_scenes": sum(r["objects"] <= 3 for r in rows),
        "objects_4_to_6_scenes": sum(4 <= r["objects"] <= 6 for r in rows),
        "large_face_threshold_at_1024": large_points,
        "minimum_occupancy": float(np.min(values("occupancy"))) if rows else None,
        "median_occupancy": float(np.median(values("occupancy"))) if rows else None,
        "median_valid_points": float(np.median(values("points"))) if rows else None,
        "minimum_object_points": int(np.min(values("minimum_object_points"))) if rows else None,
        "median_scene_minimum_object_points": float(np.median(values("minimum_object_points"))) if rows else None,
        "minimum_object_largest_target_face_points": int(np.min(values("minimum_object_largest_target_face_points"))) if rows else None,
        "median_scene_minimum_largest_target_face_points": float(np.median(values("minimum_object_largest_target_face_points"))) if rows else None,
        "large_target_faces": sum(r["large_target_faces"] for r in rows),
        "median_large_target_point_fraction": float(np.median(values("large_target_point_fraction"))) if rows else None,
        "median_same_face_spacing_m": float(np.median(values("adjacent_same_face_spacing_median_m"))) if rows else None,
        "minimum_large_face_visibility": float(np.min(values("minimum_large_face_visibility"))) if len(values("minimum_large_face_visibility")) else None,
        "source_split_leakage": [key for key, splits in source_splits.items() if len(splits) != 1],
    }
    return {"root": str(root), "summary": summary, "scenes": rows,
            "source_splits": {key: sorted(value) for key, value in source_splits.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    before, after = inventory(args.baseline), inventory(args.candidate)
    shared = before["source_splits"].keys() & after["source_splits"].keys()
    cross_version_leakage = [key for key in shared if before["source_splits"][key] != after["source_splits"][key]]
    result = {"baseline": before, "candidate": after, "cross_version_source_split_changes": cross_version_leakage,
              "note": "Scene compositions differ. Comparisons describe dataset visibility, not paired algorithm improvements. Physical spacing also depends on CAD dimensions."}
    (args.output / "comparison.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    for label, data in (("v2", before), ("v3", after)):
        with (args.output / f"{label}_scenes.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(data["scenes"][0]))
            writer.writeheader()
            writer.writerows(data["scenes"])
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    palette = np.asarray([[12, 17, 28], [66, 135, 245], [239, 83, 80], [255, 193, 7], [135, 143, 155]], dtype=np.uint8)
    fig, axes = plt.subplots(2, 4, figsize=(16, 8))
    for row, (label, data) in enumerate((("v2", before), ("v3", after))):
        lookup = {r["scene_id"]: r for r in data["scenes"]}
        for col, index in enumerate((5, 45, 75, 95)):
            item = lookup[f"scene_{index:06d}"]
            types = np.load(Path(item["render"]) / "type.npy", mmap_mode="r")
            axes[row, col].imshow(palette[types[::2, ::2]])
            axes[row, col].set_title(f"{label} / {item['scene_id']} / {item['objects']} object(s)\n"
                                     f"occupancy {item['occupancy']:.1%} | min object {item['minimum_object_points']:,} pts", fontsize=10)
            axes[row, col].axis("off")
    fig.suptitle("Larger visible surfaces: dataset compositions differ", fontsize=16)
    fig.tight_layout()
    fig.savefig(args.output / "overview.png", dpi=130)
    plt.close(fig)
    print(json.dumps({"baseline": before["summary"], "candidate": after["summary"],
                      "cross_version_source_split_changes": cross_version_leakage}, indent=2))


if __name__ == "__main__":
    main()
