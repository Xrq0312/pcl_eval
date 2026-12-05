"""Frozen v10 staged experiments. The native detector never receives GT paths."""
import argparse
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import psutil
from evaluate import load_gt, pred_type_of
from evaluate_large_surfaces import analyze_labels
from uncertainty_surface_v7 import confidence

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("baseline", "instances", "regions", "local_state", "reservoir", "pool", "pilot", "weak_candidates", "measurement", "all")


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")


def read_json(path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            return json.load(stream)
    return json.loads(path.read_text(encoding="utf-8"))


def expand(ranges, n):
    values = []
    previous = -1
    for start, length in ranges:
        if start < 0 or length < 1 or start <= previous or start + length > n:
            raise ValueError("Invalid or overlapping surface point ranges")
        values.append(np.arange(start, start + length, dtype=np.int32))
        previous = start + length - 1
    return np.concatenate(values) if values else np.empty(0, dtype=np.int32)


def validate_state(prediction, labels, xyz):
    n = len(labels)
    models = prediction["models"]
    if np.any(labels < -1) or np.any(labels >= len(models)):
        raise ValueError("Invalid output label")
    errors = []
    for m, model in enumerate(models):
        points = xyz[labels == m]
        if len(points) != model["points"] or not len(points):
            raise ValueError("Output support count mismatch")
        c = np.asarray(model["coefficients"])
        if model["type"] == "plane":
            residual = np.abs(points @ c[:3] + c[3])
        elif model["type"] == "sphere":
            residual = np.abs(np.linalg.norm(points - c[:3], axis=1) - c[3])
        else:
            d = points - c[:3]
            residual = np.abs(np.linalg.norm(d - (d @ c[3:6])[:, None] * c[3:6], axis=1) - c[6])
        rms = float(np.sqrt(np.mean(residual**2)))
        if not np.isfinite(rms) or abs(rms - model["rmse"]) > max(1e-10, rms * 1e-6):
            raise ValueError("Independent geometric RMSE mismatch")
        errors.append(rms)
    if "surface_state" not in prediction:
        return errors
    state = prediction["surface_state"]
    if state["schema"] != 1 or len(state["instances"]) != len(models):
        raise ValueError("Invalid instance schema")
    geometries = {g["id"]: g for g in state["geometries"]}
    fragments = {f["id"]: f for f in state["fragments"]}
    used = set()
    for m, instance in enumerate(state["instances"]):
        g = geometries[instance["geometry_id"]]
        if g["coefficients"] != models[m]["coefficients"] or g["type"] != models[m]["type"]:
            raise ValueError("Shared geometry mismatch")
        pieces = []
        for fid in instance["fragments"]:
            if fid in used or fragments[fid]["instance_id"] != instance["id"]:
                raise ValueError("Fragment has multiple or incorrect owners")
            used.add(fid)
            pieces.append(expand(fragments[fid]["point_ranges"], n))
        support = np.sort(np.concatenate(pieces)) if pieces else np.empty(0, dtype=np.int32)
        if not np.array_equal(support, np.flatnonzero(labels == m)):
            raise ValueError("Fragments do not partition instance ownership")
        for key in ("core_ranges", "boundary_ranges", "frontier_ranges", "anchor_ranges"):
            ids = expand(instance["domain"][key], n)
            if key in ("core_ranges", "boundary_ranges") and np.any(labels[ids] != m):
                raise ValueError("Current core/boundary outside instance ownership")
    if used != fragments.keys():
        raise ValueError("Orphan support fragments")
    return errors


def freeze(args):
    exe = args.executable.resolve()
    stamp_path = exe.with_suffix(".build.json")
    if not stamp_path.exists():
        raise ValueError("Build v10 with tools/build_surface_instances_v10.py before freezing experiments")
    stamp = read_json(stamp_path)
    if not stamp.get("build_inputs_stable") or stamp["executable"] != sha(exe):
        raise ValueError("Executable does not match its verified build")
    if any(not (ROOT / name).is_file() or sha(ROOT / name) != digest for name, digest in stamp["inputs"].items()):
        raise ValueError("Build inputs changed after the verified build")
    paths = [ROOT / "CMakeLists.txt", ROOT / "CMakePresets.json", ROOT / "configs/surface_instances_v10.json"]
    for folder, pattern in (("src", "*.cpp"), ("src", "*.inc"), ("include/pcl_eval", "*.hpp")):
        paths.extend(sorted((ROOT / folder).glob(pattern)))
    paths += [Path(__file__).resolve(), ROOT / "tools/evaluate.py", ROOT / "tools/evaluate_large_surfaces.py", ROOT / "tools/uncertainty_surface_v7.py"]
    sources = {str(p.relative_to(ROOT)): sha(p) for p in paths}
    sources["executable"] = sha(exe)
    sources["build_provenance"] = stamp
    runtime = sorted(exe.parent.glob("*.dll"))
    sources["runtime"] = {p.name: sha(p) for p in runtime}
    frozen = args.output / "frozen"
    marker = frozen / "sources.json"
    if marker.exists():
        if read_json(marker) != sources:
            raise ValueError("Source or executable changed: use a new output directory")
    else:
        import zipfile
        frozen.mkdir(parents=True)
        with zipfile.ZipFile(frozen / "sources.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for p in paths:
                archive.write(p, p.relative_to(ROOT))
        shutil.copy2(exe, frozen / "detector.exe")
        for dll in runtime:
            shutil.copy2(dll, frozen / dll.name)
        dump(marker, sources)
    return frozen / "detector.exe", sources


def cases(args, protocol):
    if args.samples:
        scenes = [{"scene_id": p.name, "sample": p, "split": "independent"}
                  for p in sorted(args.samples.glob("scene_*")) if (p / "points.ply").exists()]
    else:
        scenes = read_json(ROOT / "datasets/abc_geometry_v3_manifest.json")["scenes"]
    wanted = {f"scene_{int(x):06d}" for x in args.scenes.split(",")} if args.scenes else None
    if not args.full and not args.samples and wanted is None:
        wanted = {f"scene_{x:06d}" for x in protocol["focus_scenes"]}
    folders = {"train": "results/surface_refine_v5/train_samples", "test": "results/surface_refine_v5/test_samples",
               "validation": "results/abc_geometry_v3_algorithm/validation_samples"}
    for scene in scenes:
        if wanted is not None and scene["scene_id"] not in wanted:
            continue
        sample = scene.get("sample", args.data_root / folders.get(scene["split"], "") / scene["scene_id"])
        for name in ("points.ply", "pixel_map.txt", "metadata.json"):
            if not (sample / name).is_file():
                raise FileNotFoundError(sample / name)
        for seed in map(int, args.seeds.split(",")):
            for track in args.tracks.split(","):
                for variant in args.variants.split(","):
                    yield sample, seed, track, variant


def run(job, args, executable, sources):
    sample, seed, track, variant = job
    folder = args.output / f"seed_{seed}" / track / variant / sample.name
    folder.mkdir(parents=True, exist_ok=True)
    meta = read_json(sample / "metadata.json")
    prefix = folder / "out"
    command = [str(executable), "--input", str(sample / "points.ply"), "--pixel-map", str(sample / "pixel_map.txt"),
               "--output-prefix", str(prefix), "--stage", "surface_refine", "--repair-invalid-normals",
               "--distance", str(.005 * meta["bbox_diagonal"]), "--min-points", "1000", "--seed", str(seed),
               "--threads", str(args.threads), "--surface-experiment", "recommended"]
    if track == "lm":
        command += ["--surface-experiment", "b2_lm"]
    if variant != "baseline":
        command += ["--surface-experiment", "v10_" + variant]
    replay = None
    if args.replay_root:
        replay = args.replay_root / f"seed_{seed}" / track / "baseline" / sample.name / "out_primitives.json.gz"
        source_run = read_json(replay.parent / "run.json")
        if (source_run["fingerprint"]["input"] != sha(sample / "points.ply") or
                source_run["fingerprint"]["pixels"] != sha(sample / "pixel_map.txt")):
            raise ValueError("Replay candidates belong to a different input or Pixel Map")
        with gzip.open(replay, "rb") as stream:
            accepted = stream.read()
        if hashlib.sha256(accepted).hexdigest() != source_run["output_sha256"]["out_primitives.json"]:
            raise ValueError("Replay candidate metadata changed from the frozen source")
        (folder / "accepted.json").write_bytes(accepted)
        command += ["--accepted-candidates", str(folder / "accepted.json")]
    fingerprint = {"input": sha(sample / "points.ply"), "pixels": sha(sample / "pixel_map.txt"),
                   "executable": sources["executable"], "command": command,
                   "mode": "downstream_replay" if replay else "full_generation"}
    if replay:
        fingerprint["accepted"] = sha(folder / "accepted.json")
    marker = folder / "run.json"
    if marker.exists():
        previous = read_json(marker)
        if previous["fingerprint"] != fingerprint or sha(folder / "labels.npz") != previous["labels_sha256"]:
            raise ValueError("Run fingerprint or saved labels changed")
        return previous
    env = os.environ.copy()
    env["PATH"] = str(ROOT / "build-native/Release") + os.pathsep + "C:/vcpkg/vcpkg/installed/x64-windows/bin" + os.pathsep + env.get("PATH", "")
    start, peak = time.monotonic(), 0
    with (folder / "fit.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=env)
        monitor = psutil.Process(process.pid)
        while process.poll() is None:
            try:
                memory = monitor.memory_info()
                peak = max(peak, getattr(memory, "peak_wset", memory.rss))
            except psutil.NoSuchProcess:
                pass
            if time.monotonic() - start > 7200:
                process.kill()
                process.wait()
                raise TimeoutError(folder)
            time.sleep(.2)
        if process.returncode:
            raise RuntimeError(f"Detector failed: {folder / 'fit.log'}")
    prediction_path = Path(str(prefix) + "_primitives.json")
    prediction = read_json(prediction_path)
    rows_path = Path(str(prefix) + "_labels.csv")
    xyz = np.empty((meta["num_points"], 3))
    labels = np.empty(meta["num_points"], dtype=np.int32)
    count = 0
    with rows_path.open(newline="") as stream:
        reader = csv.reader(stream)
        next(reader)
        for count, row in enumerate(reader, 1):
            xyz[count - 1] = row[1:4]
            labels[count - 1] = int(row[-1])
    if count != len(labels):
        raise ValueError("Output row count differs from input")
    validate_state(prediction, labels, xyz)
    confidence_rows = []
    if variant in ("measurement", "all"):
        for model in prediction["models"]:
            ids = np.flatnonzero(labels == model["id"])
            representatives = ids[::max(1, (len(ids) + 4095) // 4096)]
            confidence_rows.append({"model": model["id"], "type": model["type"], "support": len(ids),
                                    "evidence": confidence(xyz[representatives], np.asarray(model["coefficients"]), model["type"], prediction["config"]["distance"])})
        dump(folder / "parameter_confidence.json", confidence_rows)
    # All detector execution and ownership auditing precede the first GT read.
    gt, _, primitives = load_gt(str(sample))
    types = {p["instance_id"]: p["type"] for p in primitives}
    faces = analyze_labels(gt, labels, types, pred_type_of(prediction, "final"), 1, .95, .95)
    for face in faces:
        face.update(scene=sample.name, seed=seed, track=track, variant=variant)
        face["parameter_error"] = {}
        face["contaminants"] = []
        if face["pred"] < 0:
            continue
        model = prediction["models"][face["pred"]]
        face["geometric_rmse"] = model["rmse"]
        ids, counts = np.unique(gt[labels == face["pred"]], return_counts=True)
        face["contaminants"] = [{"gt": int(g), "points": int(k)} for g, k in zip(ids, counts) if g != face["gt"]]
        truth = next(p for p in primitives if p["instance_id"] == face["gt"])
        if model["type"] != truth["type"]:
            continue
        c = np.asarray(model["coefficients"])
        error = face["parameter_error"]
        if model["type"] == "sphere":
            error.update(radius_mm=float(1000 * abs(c[3] - truth["radius"])), center_mm=float(1000 * np.linalg.norm(c[:3] - truth["center"])))
        elif model["type"] == "cylinder":
            axis = np.asarray(truth["axis_direction"])
            error.update(radius_mm=float(1000 * abs(c[6] - truth["radius"])), axis_rad=float(np.arccos(np.clip(abs(c[3:6] @ axis), 0, 1))),
                         axis_offset_mm=float(1000 * np.linalg.norm(np.cross(c[:3] - truth["axis_point"], axis))))
        else:
            normal = np.asarray(truth["normal"])
            sign = 1 if c[:3] @ normal >= 0 else -1
            error.update(normal_rad=float(np.arccos(np.clip(abs(c[:3] @ normal), 0, 1))),
                         offset_mm=float(1000 * abs(sign * c[3] + normal @ np.asarray(truth["point"]))))
    dump(folder / "faces_all.json", faces)
    np.savez_compressed(folder / "labels.npz", labels=labels)
    result = {"fingerprint": fingerprint, "elapsed_seconds": time.monotonic() - start, "peak_memory_bytes": peak,
              "models": len(prediction["models"]), "geometries": len(prediction.get("surface_state", {}).get("geometries", [])),
              "fragments": len(prediction.get("surface_state", {}).get("fragments", [])),
              "unassigned_fraction": float(np.mean(labels < 0)), "labels_sha256": sha(folder / "labels.npz"),
              "output_sha256": {p.name: sha(p) for p in (rows_path, prediction_path, Path(str(prefix) + "_models.csv"))},
              "proposal_counts": prediction.get("diagnostics", {}).get("proposal_counts", {}),
              "large_faces": sum(f["gt_points"] >= 50000 for f in faces),
              "complete_large": sum(f["gt_points"] >= 50000 and f["complete"] for f in faces),
              "complete_all": sum(f["complete"] for f in faces)}
    if args.baseline_root:
        reference = args.baseline_root / f"seed_{seed}" / track / "baseline" / sample.name
        baseline_run = read_json(reference / "run.json")
        if any(fingerprint[k] != baseline_run["fingerprint"][k] for k in ("input", "pixels")):
            raise ValueError("Paired baseline uses different input")
        prior = np.load(reference / "labels.npz")["labels"]
        result["default_labels_identical"] = bool(np.array_equal(prior, labels)) if variant == "baseline" else None
        prior_meta = read_json(reference / "out_primitives.json.gz")
        if variant == "baseline":
            keys = ("type", "coefficients", "fit_threshold", "rmse", "score", "points")
            identical = len(prior_meta["models"]) == len(prediction["models"]) and all(
                all(a[k] == b[k] for k in keys) for a, b in zip(prior_meta["models"], prediction["models"]))
            result["default_models_identical"] = identical
            if not identical or not result["default_labels_identical"]:
                raise ValueError("Disabled v10 changed baseline")
        prior_faces = read_json(reference / "faces.json")
        by_id = {f["gt"]: f for f in prior_faces}
        changes = [{"gt": f["gt"], "before": by_id[f["gt"]], "after": f} for f in faces if f["gt"] in by_id]
        dump(folder / "paired_faces.json", changes)
        result["gains"] = [r["gt"] for r in changes if r["after"]["gt_points"] >= 50000 and r["after"]["complete"] and not r["before"]["complete"]]
        result["losses"] = [r["gt"] for r in changes if r["after"]["gt_points"] >= 50000 and r["before"]["complete"] and not r["after"]["complete"]]
    with prediction_path.open("rb") as src, gzip.open(str(prediction_path) + ".gz", "wb") as dest:
        shutil.copyfileobj(src, dest)
    dump(marker, result)
    for path in (rows_path, prediction_path, Path(str(prefix) + "_segmented.ply")):
        path.unlink()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path, default=ROOT / "build-native/Release/native_surface_instances_v10.exe")
    parser.add_argument("--baseline-root", type=Path)
    parser.add_argument("--replay-root", type=Path)
    parser.add_argument("--samples", type=Path)
    parser.add_argument("--variants", default="instances")
    parser.add_argument("--tracks", default="recommended,lm")
    parser.add_argument("--seeds", default="1337,2027,7331")
    parser.add_argument("--scenes", default="")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if set(args.variants.split(",")) - set(VARIANTS) or set(args.tracks.split(",")) - {"recommended", "lm"}:
        parser.error("Unknown variant or track")
    if args.full and len(args.variants.split(",")) != 1:
        parser.error("Only one frozen finalist may enter a full regression")
    args.output = args.output.resolve()
    protocol = read_json(ROOT / "configs/surface_instances_v10.json")
    executable, sources = freeze(args)
    jobs = list(cases(args, protocol))
    if not jobs:
        raise ValueError("No cases selected")
    dump(args.output / "plan.json", {"jobs": [[str(x) for x in job] for job in jobs], "full_generation": not bool(args.replay_root), "sources": sources})
    completed = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run, job, args, executable, sources): job for job in jobs}
        for future in as_completed(futures):
            record = future.result()
            job = futures[future]
            completed.append({"scene": job[0].name, "seed": job[1], "track": job[2], "variant": job[3], **record})
            dump(args.output / "progress.json", completed)
            print(f"{len(completed)}/{len(jobs)} {job[0].name} {job[1:]} models={record['models']} complete={record['complete_large']}", flush=True)
    dump(args.output / "summary.json", completed)


if __name__ == "__main__":
    main()
