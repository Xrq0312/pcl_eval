"""Select new input-only CAD sources after the detector freeze, never by score."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
import subprocess

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from abc_dataset_builder.config import load_config
from abc_dataset_builder.scene import _ground_transform
from abc_dataset_builder.render import generate_dataset
from adapt_abc_geometry import convert_render
from build_surface_v8_holdout import fingerprint
from run_surface_instances_v10 import read_json, dump, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--exclude-root", type=Path, action="append", required=True,
                        help="All previous research roots, including surface-support-v9; repeatable")
    parser.add_argument("--detector-freeze", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    freeze = read_json(args.detector_freeze)
    if "executable" not in freeze or not freeze.get("build_provenance", {}).get("build_inputs_stable"):
        raise ValueError("A source-verified v10 detector freeze is required")
    catalog = args.data_root / "data/abc_geometry_v1/catalog.jsonl"
    assets = [json.loads(row) for row in catalog.read_text().splitlines()]
    used_ids, used_hashes, exclusions = set(), set(), {}

    def collect(value):
        if isinstance(value, dict):
            if value.get("source_model_id") is not None:
                used_ids.add(str(value["source_model_id"]))
            if value.get("source_sha256"):
                used_hashes.add(value["source_sha256"])
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    roots = [ROOT / "datasets", ROOT / "docs/artifacts", args.data_root / "results", *args.exclude_root]
    related = subprocess.run(["git", "-c", f"safe.directory={ROOT.as_posix()}", "worktree", "list", "--porcelain"],
                             cwd=ROOT, capture_output=True, text=True, check=True)
    for line in related.stdout.splitlines():
        if line.startswith("worktree "):
            checkout = Path(line[9:])
            roots.extend(checkout / part for part in ("datasets", "docs/artifacts", "results"))
    manifests = set()
    for root in roots:
        if root.is_file():
            manifests.add(root.resolve())
        elif root.exists():
            manifests.update(p.resolve() for p in root.rglob("*manifest.json*"))
    for path in sorted(manifests):
        if args.output.resolve() in path.parents:
            continue
        collect(read_json(path))
        exclusions[str(path)] = sha(path)
    used_geometry = {fingerprint(a) for a in assets if str(a["source_model_id"]) in used_ids or a["source_sha256"] in used_hashes}
    candidates = [a for a in assets if str(a["source_model_id"]) not in used_ids and a["source_sha256"] not in used_hashes
                  and fingerprint(a) not in used_geometry and a["valid_brep"] and a["face_count"] <= 40
                  and a["regular_area_fraction"] >= .6 and .01 < a["diagonal_m"] < 1.
                  and max(a["dimensions_m"]) / max(min(a["dimensions_m"]), 1e-9) < 12]
    candidates.sort(key=lambda a: hashlib.sha256(("surface-instances-v10/" + a["asset_id"]).encode()).hexdigest())
    selected_ids, selected_hashes, selected_geometry = set(), set(), set()

    def choose(kind):
        for asset in candidates:
            fp = fingerprint(asset)
            if asset["surface_counts"][kind] and str(asset["source_model_id"]) not in selected_ids and asset["source_sha256"] not in selected_hashes and fp not in selected_geometry:
                selected_ids.add(str(asset["source_model_id"]))
                selected_hashes.add(asset["source_sha256"])
                selected_geometry.add(fp)
                return asset
        raise ValueError(f"Insufficient genuinely unused {kind} CAD sources")

    config = copy.deepcopy(load_config(ROOT / "configs/abc_dataset_v3.yaml"))
    config["dataset"].update(id="abc_surface_instances_v10_holdout", num_scenes=12)
    config["paths"].update(catalog=str(catalog.resolve()), output=str((args.output / "scenes").resolve()),
                           manifest=str((args.output / "manifest.json").resolve()), report=str((args.output / "report").resolve()))
    scenes = []
    for kind in ("sphere", "cylinder", "plane"):
        for _ in range(4):
            asset = choose(kind)
            index = len(scenes)
            scenes.append({"scene_id": f"scene_{700001 + index:06d}", "scene_index": 700001 + index,
                           "split": "new_holdout", "seed": 20261205 + index, "difficulty": "simple", "layout": "single",
                           "camera_hint": None, "resolutions": [[1024, 1024]], "camera_frame_margin": config["camera"]["frame_margin"],
                           "requested_object_count": 1, "stratum": kind,
                           "objects": [{"object_id": 1, "asset_id": asset["asset_id"], "source_model_id": asset["source_model_id"],
                                        "source_step": asset["source_step"], "source_sha256": asset["source_sha256"],
                                        "solid_index": asset["solid_index"], "face_count": asset["face_count"], "first_instance_id": 1,
                                        "world_from_cad": _ground_transform(asset, [0, 0], index * .618).tolist()}]})
    manifest = {"dataset_id": config["dataset"]["id"], "catalog": str(catalog.resolve()), "scenes": scenes,
                "detector_freeze_sha256": sha(args.detector_freeze), "exclusion_manifest_sha256": exclusions,
                "exclusion": {"source_overlap": len(used_ids & selected_ids), "step_overlap": len(used_hashes & selected_hashes),
                              "geometry_overlap": len(used_geometry & selected_geometry)},
                "selection": "12 deterministic source/hash/geometry-disjoint CADs, four per type; no detector scores read"}
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / "manifest.json"
    if path.exists() and read_json(path) != manifest:
        raise ValueError("Frozen holdout input selection changed")
    dump(path, manifest)
    dump(args.output / "config.json", config)
    if args.render:
        generation = generate_dataset(path, config)
        dump(args.output / "generation.json", generation)
        if generation["failed_scenes"]:
            raise RuntimeError("Render-quality failures preserved; do not replace sources using detection scores")
        for scene in scenes:
            convert_render(args.output / "scenes" / scene["scene_id"] / "renders/1024x1024", args.output / "samples" / scene["scene_id"])
    print("Frozen 12 new CAD sources; excluded previous source IDs, STEP hashes and geometry fingerprints")


if __name__ == "__main__":
    main()
