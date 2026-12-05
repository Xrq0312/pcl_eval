"""Freeze new CAD sources; selection never reads detector outputs or scores."""
import argparse
import copy
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from abc_dataset_builder.config import load_config
from abc_dataset_builder.scene import _ground_transform
from abc_dataset_builder.render import generate_dataset
from adapt_abc_geometry import convert_render
from build_surface_v8_holdout import fingerprint


def read(path):
    data = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    return json.loads(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "results/surface_support_v9/holdout")
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--replace-quality-failures", action="store_true",
                        help="Use the next deterministic unused source of the same type for render-quality failures only")
    args = parser.parse_args()
    args.output = args.output.resolve()
    catalog = args.data_root.resolve() / "data/abc_geometry_v1/catalog.jsonl"
    assets = [json.loads(line) for line in catalog.read_text().splitlines()]
    manifests = list((ROOT / "datasets").glob("*manifest.json"))
    manifests += list((args.data_root / "results").glob("**/*manifest.json"))
    manifests += [p for p in (ROOT / "results").glob("**/*manifest.json") if not p.resolve().is_relative_to(args.output)]
    manifests += list((ROOT / "docs/artifacts").glob("**/*manifest.json.gz"))
    used_ids, used_hashes = set(), set()
    def collect(value):
        if isinstance(value, dict):
            if value.get("source_model_id") is not None:
                used_ids.add(str(value["source_model_id"]))
            if value.get("source_sha256"):
                used_hashes.add(value["source_sha256"])
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)
    exclusions = {}
    for path in sorted(set(manifests)):
        data = read(path)
        before = len(used_ids)
        collect(data)
        if len(used_ids) != before:
            exclusions[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    used_geometry = {fingerprint(a) for a in assets if a["source_model_id"] in used_ids or a["source_sha256"] in used_hashes}
    candidates = [a for a in assets if a["source_model_id"] not in used_ids and a["source_sha256"] not in used_hashes
                  and fingerprint(a) not in used_geometry and a["valid_brep"] and a["face_count"] <= 40
                  and a["regular_area_fraction"] >= .6 and .01 < a["diagonal_m"] < 1.
                  and max(a["dimensions_m"]) / max(min(a["dimensions_m"]), 1e-9) < 12]
    candidates.sort(key=lambda a: hashlib.sha256(("support-v9-20261204/" + a["asset_id"]).encode()).hexdigest())
    chosen, selected_ids, selected_geometry, selected_hashes = [], set(), set(), set()
    for kind in ["sphere", "cylinder", "plane"]:
        count = 0
        for asset in candidates:
            fp = fingerprint(asset)
            if not asset["surface_counts"][kind] or asset["source_model_id"] in selected_ids or fp in selected_geometry or asset["source_sha256"] in selected_hashes:
                continue
            chosen.append((kind, asset))
            selected_ids.add(asset["source_model_id"])
            selected_geometry.add(fp)
            selected_hashes.add(asset["source_sha256"])
            count += 1
            if count == 4:
                break
        if count != 4:
            raise ValueError(f"Insufficient genuinely unused {kind} sources; do not silently reduce holdout")
    config = copy.deepcopy(load_config(ROOT / "configs/abc_dataset_v3.yaml"))
    config["dataset"].update(id="abc_geometry_support_v9_holdout", num_scenes=12)
    config["paths"].update(catalog=str(catalog), output=str(args.output / "scenes"),
                           manifest=str(args.output / "manifest.json"), report=str(args.output / "report"))
    scenes = []
    def make_scene(index, kind, asset):
        return {"scene_id": f"scene_{500001 + index:06d}", "scene_index": 500001 + index,
                       "split": "new_holdout", "seed": 20261204 + index, "difficulty": "simple",
                       "layout": "single", "camera_hint": None, "resolutions": [[1024, 1024]],
                       "camera_frame_margin": config["camera"]["frame_margin"], "requested_object_count": 1,
                       "stratum": kind, "objects": [{"object_id": 1, "asset_id": asset["asset_id"],
                           "source_model_id": asset["source_model_id"], "source_step": asset["source_step"],
                           "source_sha256": asset["source_sha256"], "solid_index": asset["solid_index"],
                           "face_count": asset["face_count"], "first_instance_id": 1,
                           "world_from_cad": _ground_transform(asset, [0, 0], index * .618).tolist()}]}
    for index, (kind, asset) in enumerate(chosen):
        scenes.append(make_scene(index, kind, asset))
    manifest = {"dataset_id": config["dataset"]["id"], "catalog": str(catalog), "scenes": scenes,
                "quality_policy": config["quality"], "camera_policy": config["camera"],
                "selection": "12 new sources; 4 per analytic type; deterministic input-only filters",
                "exclusion_manifest_sha256": exclusions,
                "exclusion": {"historical_source_ids": sorted(used_ids), "historical_step_sha256": sorted(used_hashes),
                              "source_overlap": len(selected_ids & used_ids),
                              "step_hash_overlap": len({a["source_sha256"] for _, a in chosen} & used_hashes),
                              "geometry_fingerprint_overlap": len(selected_geometry & used_geometry)}}
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / "manifest.json"
    if path.exists() and read(path) != manifest:
        raise ValueError("Frozen source selection changed")
    path.write_text(json.dumps(manifest, indent=2))
    (args.output / "config.json").write_text(json.dumps(config, indent=2))
    print("Frozen 12 new source/hash/geometry-disjoint CAD sources; no detector scores read", flush=True)
    if args.render:
        def render_frozen(specification, job_path):
            resolved = copy.deepcopy(specification)
            for scene in resolved["scenes"]:
                previous = args.output / "scenes" / scene["scene_id"] / "scene.json"
                if previous.exists():
                    prior = read(previous)
                    if any(prior.get(k) != scene.get(k) for k in ["objects", "resolutions", "seed"]):
                        raise ValueError("Existing render differs from frozen input")
                    scene["world_from_camera"] = prior["world_from_camera"]
            job_path.parent.mkdir(parents=True, exist_ok=True)
            job_path.write_text(json.dumps(resolved, indent=2))
            return generate_dataset(job_path, config)
        generation = render_frozen(manifest, args.output / "admission/render_manifest.json")
        (args.output / "initial_generation.json").write_text(json.dumps(generation, indent=2))
        failed = {r["scene_id"] for r in generation["failed_scenes"]}
        admitted = [s for s in scenes if s["scene_id"] not in failed]
        attempts = list(generation["failed_scenes"])
        replacements = []
        if failed and not args.replace_quality_failures:
            raise RuntimeError("Holdout rendering failed; retain failures without score-based replacements")
        for initial in [s for s in scenes if s["scene_id"] in failed]:
            kind = initial["stratum"]
            for retry in range(12):
                asset = next((a for a in candidates if a["surface_counts"][kind]
                              and a["source_model_id"] not in selected_ids and fingerprint(a) not in selected_geometry and a["source_sha256"] not in selected_hashes), None)
                if asset is None:
                    raise RuntimeError("No unused replacement source")
                selected_ids.add(asset["source_model_id"])
                selected_geometry.add(fingerprint(asset))
                selected_hashes.add(asset["source_sha256"])
                replacement = make_scene(12 + len(replacements), kind, asset)
                replacement["scene_id"] = f"scene_{600001 + len(replacements):06d}"
                replacement["scene_index"] = 600001 + len(replacements)
                replacement["replaces_render_quality_failure"] = initial["scene_id"]
                replacements.append(replacement)
                replacement_manifest = {**manifest, "scenes": [replacement],
                    "selection": "Next deterministic unused source of the same type, exclusively after render-quality failure; no detector output read"}
                replacement_path = args.output / "admission" / f"replacement_{len(replacements):02d}_manifest.json"
                if replacement_path.exists() and read(replacement_path) != replacement_manifest:
                    raise ValueError("Frozen quality replacement changed")
                replacement_path.write_text(json.dumps(replacement_manifest, indent=2))
                result = render_frozen(replacement_manifest, replacement_path.with_name(replacement_path.stem + "_render.json"))
                if result["failed_scenes"]:
                    attempts.extend(result["failed_scenes"])
                else:
                    admitted.append(replacement)
                    break
            else:
                raise RuntimeError("Twelve deterministic quality replacements failed; no detector-based selection allowed")
        evaluation_manifest = {**manifest, "scenes": admitted, "render_quality_failures": attempts,
                               "attempted_source_count": len(scenes) + len(replacements)}
        evaluation_path = args.output / "evaluation_manifest.json"
        if evaluation_path.exists() and read(evaluation_path) != evaluation_manifest:
            raise ValueError("Independent evaluation inputs changed")
        evaluation_path.write_text(json.dumps(evaluation_manifest, indent=2))
        if len(admitted) != 12:
            raise RuntimeError("Holdout must contain 12 admitted sources")
        for scene in admitted:
            convert_render(args.output / "scenes" / scene["scene_id"] / "renders/1024x1024",
                           args.output / "samples" / scene["scene_id"])
        print(f"Rendered/adapted 12 holdout scenes; retained {len(attempts)} quality failures", flush=True)


if __name__ == "__main__":
    main()
