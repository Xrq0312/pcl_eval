"""Adapt generated ABC Geometry renders to pcl_eval's unified format.

The point cloud is hard-linked when possible, so adapting a large render does
not duplicate its PLY payload.  Labels and analytic parameters stay in camera
coordinates, matching pointcloud.ply exactly.
"""
import argparse
import csv
import json
import os
import shutil
from pathlib import Path

import numpy as np


TYPE_NAMES = {1: "plane", 2: "sphere", 3: "cylinder", 4: "other"}


def link_or_copy(source, destination):
    if destination.exists():
        destination.unlink()
    try:
        os.link(source, destination)
        return "hardlink"
    except OSError:
        shutil.copy2(source, destination)
        return "copy"


def primitive_for_evaluator(source):
    params = source["camera_parameters"]
    primitive = {
        "instance_id": int(source["instance_id"]),
        "object_id": int(source["object_id"]),
        "cad_face_id": int(source["cad_face_id"]),
        "type": source["type"],
        "has_params": source["type"] in {"plane", "sphere", "cylinder"},
        "source_model_id": source["source_model_id"],
    }
    if source["type"] == "plane":
        primitive.update(normal=params["normal"], point=params["point"])
    elif source["type"] == "sphere":
        primitive.update(center=params["center"], radius=params["radius"])
    elif source["type"] == "cylinder":
        primitive.update(axis_point=params["axis_point"],
                         axis_direction=params["axis_direction"],
                         radius=params["radius"])
    return primitive


def write_pixel_map(path, width, height, pixel_indices, point_count):
    mapping = np.full(width * height, -1, dtype=np.int32)
    mapping[pixel_indices] = np.arange(point_count, dtype=np.int32)
    with path.open("w", encoding="ascii", newline="\n") as stream:
        stream.write(f"{width} {height}\n")
        for start in range(0, len(mapping), 16384):
            block = mapping[start:start + 16384]
            stream.write(" ".join(map(str, block.tolist())))
            stream.write("\n")


def convert_render(render, output):
    render = Path(render)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with np.load(render / "point_labels.npz", allow_pickle=False) as labels:
        type_ids = labels["type_id"].astype(np.int64, copy=False)
        instance_ids = labels["instance_id"].astype(np.int64, copy=False)
        pixel_indices = labels["pixel_index"].astype(np.int64, copy=False)
    camera = json.loads((render / "camera.json").read_text(encoding="utf-8"))
    depth = np.load(render / "depth.npy", mmap_mode="r")
    width = int(camera["width"])
    height = int(camera["height"])
    intrinsic = np.asarray(camera["intrinsic"], dtype=float)
    z = np.asarray(depth).reshape(-1)[pixel_indices].astype(float, copy=False)
    u = pixel_indices % width
    v = pixel_indices // width
    points = np.column_stack(((u - intrinsic[0, 2]) * z / intrinsic[0, 0],
                              (v - intrinsic[1, 2]) * z / intrinsic[1, 1], z))
    bounds_min = points.min(axis=0)
    bounds_max = points.max(axis=0)
    bbox_diagonal = float(np.linalg.norm(bounds_max - bounds_min))
    source_primitives = json.loads(
        (render / "primitives.json").read_text(encoding="utf-8"))["primitives"]
    primitives = [primitive_for_evaluator(item) for item in source_primitives]
    primitive_ids = {item["instance_id"] for item in primitives}
    label_ids = set(np.unique(instance_ids).tolist())
    if primitive_ids != label_ids:
        raise RuntimeError(
            f"primitive/label instance mismatch: primitives={len(primitive_ids)}, "
            f"labels={len(label_ids)}")
    unknown_types = set(np.unique(type_ids).tolist()) - set(TYPE_NAMES)
    if unknown_types:
        raise RuntimeError(f"unknown type IDs: {sorted(unknown_types)}")

    link_kind = link_or_copy(render / "pointcloud.ply", output / "points.ply")
    with (output / "gt_labels.csv").open(
            "w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["point_index", "instance_id", "primitive_type"])
        writer.writerows((index, int(instance_id), TYPE_NAMES[int(type_id)])
                         for index, (instance_id, type_id) in enumerate(
                             zip(instance_ids, type_ids)))
    with (output / "gt_primitives.json").open("w", encoding="utf-8") as stream:
        json.dump({"primitives": primitives}, stream, indent=2)
    write_pixel_map(output / "pixel_map.txt", width, height, pixel_indices,
                    len(instance_ids))

    source_metadata = json.loads(
        (render / "metadata.json").read_text(encoding="utf-8"))
    metadata = {
        "dataset": source_metadata.get("dataset_id"),
        "source_render": str(render.resolve()),
        "coordinates": "camera",
        "num_points": len(instance_ids),
        "num_instances": len(primitives),
        "resolution": [width, height],
        "bbox_min": bounds_min.tolist(),
        "bbox_max": bounds_max.tolist(),
        "bbox_diagonal": bbox_diagonal,
        "pointcloud_materialization": link_kind,
    }
    (output / "metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True,
                        help="Directory containing scene_* directories")
    parser.add_argument("--out-root", required=True)
    parser.add_argument("--resolution", default="1024x1024")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--scene", action="append", default=[])
    parser.add_argument("--manifest")
    parser.add_argument("--split", choices=("train", "validation", "test"))
    args = parser.parse_args()

    root = Path(args.dataset_root)
    scenes = sorted(path for path in root.glob("scene_*") if path.is_dir())
    if args.split:
        if not args.manifest:
            parser.error("--manifest is required with --split")
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        selected = {item["scene_id"] for item in manifest["scenes"]
                    if item["split"] == args.split}
        scenes = [path for path in scenes if path.name in selected]
    if args.scene:
        requested = set(args.scene)
        scenes = [path for path in scenes if path.name in requested]
    if args.limit:
        scenes = scenes[:args.limit]
    report = []
    for scene in scenes:
        render = scene / "renders" / args.resolution
        if not render.is_dir():
            continue
        metadata = convert_render(render, Path(args.out_root) / scene.name)
        report.append({"sample": scene.name, **metadata})
        print(f"{scene.name}: {metadata['num_points']} points, "
              f"{metadata['num_instances']} instances")
    Path(args.out_root).mkdir(parents=True, exist_ok=True)
    (Path(args.out_root) / "adapt_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8")
    print(f"adapted {len(report)} samples")


if __name__ == "__main__":
    main()
