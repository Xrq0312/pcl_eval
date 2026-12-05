"""Reproducible, full-generation support-domain ablations (GT is offline only)."""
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
import threading
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import psutil

import run_surface_v8_final as reference_evaluation
from run_surface_v8_final import evaluate

_original_load_gt = reference_evaluation.load_gt
_gt_lock = threading.Lock()

@lru_cache(maxsize=8)
def _cached_gt(sample):
    return _original_load_gt(sample)

def _offline_gt(sample):
    with _gt_lock:
        return _cached_gt(sample)

reference_evaluation.load_gt = _offline_gt

ROOT = Path(__file__).resolve().parents[1]
FLAGS = {
    "baseline": [], "lineage": ["v9_lineage"], "domains": ["v9_domains"],
    "selection": ["v9_selection"], "competition": ["v9_competition"],
    "equivalence": ["v9_equivalence"], "pool": ["v9_pool"],
    "pilot": ["v9_pilot"], "all": ["v9_all"],
}


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")


def validate_finite_domains(prediction, labels):
    """Reject inconsistent detector output before the first ground-truth read."""
    domains = {d["id"]: d for d in prediction.get("support_domains", [])}
    if not domains:
        if any("support_domain_id" in m for m in prediction["models"]):
            raise ValueError("Missing finite support-domain table")
        return
    ordered = np.argsort(labels, kind="stable")
    sorted_labels = labels[ordered]
    for model in prediction["models"]:
        if "support_domain_id" not in model:
            continue
        domain = domains[model["support_domain_id"]]
        begin, end = np.searchsorted(sorted_labels, [model["id"], model["id"] + 1])
        ids = ordered[begin:end]
        ranges = np.asarray(domain["point_ranges"], dtype=np.int64).reshape(-1, 2)
        if not len(ids):
            continue
        if not len(ranges):
            raise ValueError(f"Nonempty model {model['id']} has an empty finite domain")
        positions = np.searchsorted(ranges[:, 0], ids, side="right") - 1
        if np.any(positions < 0) or np.any(ids >= ranges[positions, 0] + ranges[positions, 1]):
            raise ValueError(f"Final model {model['id']} owns points outside its finite domain")


def freeze(executable, destination, source_freeze=None):
    destination.mkdir(parents=True, exist_ok=True)
    paths = [ROOT / "CMakeLists.txt", ROOT / "CMakePresets.json"]
    paths += sorted((ROOT / "configs").glob("*v9*.json"))
    paths += [ROOT / "tools" / name for name in ["evaluate.py", "evaluate_large_surfaces.py",
                                               "run_surface_v8_final.py", "python_v7.py"]]
    for folder, pattern in [("src", "*.cpp"), ("src", "*.inc"),
                            ("include/pcl_eval", "*.hpp"), ("tools", "*v9*.py")]:
        paths.extend(sorted((ROOT / folder).glob(pattern)))
    hashes = {str(p.relative_to(ROOT)): sha(p) for p in paths}
    hashes["executable"] = sha(executable)
    runtime = sorted(executable.parent.glob("*.dll"))
    hashes["runtime"] = {p.name: sha(p) for p in runtime}
    if source_freeze:
        original = json.loads(source_freeze.read_text())
        if original["executable"] != sha(executable):
            raise ValueError("Baseline executable does not match original source freeze")
        hashes = {**original, "runtime": hashes["runtime"], "driver": sha(__file__)}
    marker = destination / "sources.json"
    if marker.exists() and json.loads(marker.read_text()) != hashes:
        raise ValueError("Frozen source/executable changed; use a new destination")
    if not marker.exists():
        import zipfile
        if source_freeze:
            shutil.copy2(source_freeze.parent / "sources.zip", destination / "sources.zip")
        else:
            with zipfile.ZipFile(destination / "sources.zip", "w", zipfile.ZIP_DEFLATED) as archive:
                for p in paths:
                    archive.write(p, str(p.relative_to(ROOT)))
        shutil.copy2(executable, destination / "detector.exe")
        for dependency in runtime:
            shutil.copy2(dependency, destination / dependency.name)
        shutil.copy2(__file__, destination / "driver.py")
        dump(marker, hashes)
    return destination / "detector.exe", hashes


def cases(data_root, scenes, seeds, samples=None):
    if samples:
        rows = [{"scene_id": p.name, "split": "new_holdout", "sample": p}
                for p in sorted(samples.glob("scene_*")) if (p / "points.ply").exists()]
    else:
        rows = json.loads((ROOT / "datasets/abc_geometry_v3_manifest.json").read_text())["scenes"]
    folders = {"train": "results/surface_refine_v5/train_samples",
               "test": "results/surface_refine_v5/test_samples",
               "validation": "results/abc_geometry_v3_algorithm/validation_samples"}
    for row in rows:
        name = row["scene_id"]
        if scenes and name not in scenes:
            continue
        sample = row.get("sample", data_root / folders.get(row["split"], "") / name)
        for file in ["points.ply", "pixel_map.txt", "metadata.json", "gt_labels.csv", "gt_primitives.json"]:
            if not (sample / file).exists():
                raise FileNotFoundError(sample / file)
        for seed in seeds:
            yield sample, seed, row["split"]


def run_case(job, args, executable, sources):
    sample, seed, split, track, variant = job
    folder = args.output / f"seed_{seed}" / track / variant / sample.name
    folder.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((sample / "metadata.json").read_text())
    prefix = folder / "out"
    command = [str(executable), "--input", str(sample / "points.ply"),
               "--pixel-map", str(sample / "pixel_map.txt"), "--output-prefix", str(prefix),
               "--stage", "surface_refine", "--repair-invalid-normals", "--min-points", "1000",
               "--distance", str(.005 * metadata["bbox_diagonal"]), "--seed", str(seed),
               "--threads", str(args.threads), "--surface-experiment", "recommended", "--audit-candidates"]
    if track == "lm":
        command += ["--surface-experiment", "b2_lm"]
    for flag in FLAGS[variant]:
        command += ["--surface-experiment", flag]
    for flag in args.extra_flags:
        command += ["--surface-experiment", flag]
    if args.trace:
        command += ["--trace-stages"]
    replay_bytes = None
    if args.replay_from:
        source = args.replay_from / f"seed_{seed}" / track / "baseline" / sample.name / "out_primitives.json.gz"
        with gzip.open(source, "rb") as stream:
            replay_bytes = stream.read()
        command += ["--accepted-candidates", str(folder / "frozen_candidates.json")]
    fp = {"input": sha(sample / "points.ply"), "pixels": sha(sample / "pixel_map.txt"),
          "executable": sources["executable"], "command": command, "protocol": "v9-fresh-generation-1"}
    if replay_bytes is not None:
        fp["protocol"] = "v9-fresh-baseline-candidate-replay-1"
        fp["candidate_sha256"] = hashlib.sha256(replay_bytes).hexdigest()
    marker = folder / "run.json"
    if marker.exists():
        previous = json.loads(marker.read_text())
        if previous["fingerprint"] != fp:
            raise ValueError(f"Run fingerprint changed: {folder}")
        if sha(folder / "labels.npz") != previous["labels_sha256"]:
            raise ValueError(f"Saved labels changed: {folder}")
        return json.loads((folder / "faces.json").read_text())
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(ROOT / "build-native/Release"),
                                  "C:/vcpkg/vcpkg/installed/x64-windows/bin", env.get("PATH", "")])
    start, peak = time.monotonic(), 0
    if replay_bytes is not None:
        (folder / "frozen_candidates.json").write_bytes(replay_bytes)
    with (folder / "fit.log").open("w", encoding="utf-8") as stream:
        process = subprocess.Popen(command, env=env, stdout=stream, stderr=subprocess.STDOUT)
        monitor = psutil.Process(process.pid)
        while process.poll() is None:
            try:
                info = monitor.memory_info()
                peak = max(peak, getattr(info, "peak_wset", info.rss))
            except psutil.NoSuchProcess:
                pass
            if time.monotonic() - start > 7200:
                process.kill()
                process.wait()
                raise TimeoutError(folder)
            time.sleep(.1)
        if process.returncode:
            raise RuntimeError(f"Detector failed ({process.returncode}): {folder / 'fit.log'}")
    elapsed = time.monotonic() - start
    labels_file = Path(str(prefix) + "_labels.csv")
    with labels_file.open(newline="") as stream:
        reader = csv.reader(stream)
        next(reader)
        labels = np.fromiter((int(r[-1]) for r in reader), dtype=np.int32)
    prediction_file = Path(str(prefix) + "_primitives.json")
    prediction = json.loads(prediction_file.read_text())
    if len(labels) != metadata["num_points"]:
        raise ValueError("Output point count differs from input")
    counts = np.bincount(labels[labels >= 0], minlength=len(prediction["models"]))
    if len(counts) != len(prediction["models"]) or any(int(m["points"]) != int(counts[i]) for i, m in enumerate(prediction["models"])):
        raise ValueError("Model support differs from exclusive labels")
    validate_finite_domains(prediction, labels)
    # First access to ground truth is after the detector has exited.
    faces = evaluate(sample, labels, prediction, track + "/" + variant, seed)
    dump(folder / "faces.json", faces)
    np.savez_compressed(folder / "labels.npz", labels=labels)
    hashes = {p.name: sha(p) for p in [labels_file, prediction_file, Path(str(prefix) + "_models.csv")]}
    with prediction_file.open("rb") as source, gzip.open(str(prediction_file) + ".gz", "wb") as target:
        shutil.copyfileobj(source, target)
    dump(marker, {"fingerprint": fp, "split": split, "elapsed_seconds": elapsed,
                  "peak_memory_bytes": peak, "output_sha256": hashes,
                  "labels_sha256": sha(folder / "labels.npz"), "timing": prediction.get("timing_seconds", {}),
                  "proposal_counts": prediction.get("diagnostics", {}).get("proposal_counts", {})})
    # Keep compressed labels, exact metadata and hashes; discard duplicate full-cloud exports.
    for path in [labels_file, prediction_file, Path(str(prefix) + "_segmented.ply")]:
        path.unlink()
    if replay_bytes is not None:
        (folder / "frozen_candidates.json").unlink()
    return faces


def main():
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0x8003)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--exe", type=Path, default=ROOT / "build-native/Release/native_primitive_fit.exe")
    parser.add_argument("--output", type=Path, default=ROOT / "results/surface_support_v9")
    parser.add_argument("--variants", default="baseline")
    parser.add_argument("--tracks", default="recommended,lm")
    parser.add_argument("--seeds", default="1337,2027,7331")
    parser.add_argument("--scenes", default="")
    parser.add_argument("--samples", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--extra-flags", default="")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--freeze-only", action="store_true")
    parser.add_argument("--source-freeze", type=Path)
    parser.add_argument("--case-matrix", type=Path)
    parser.add_argument("--replay-from", type=Path)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.extra_flags = [x for x in args.extra_flags.split(",") if x]
    variants, tracks = args.variants.split(","), args.tracks.split(",")
    if set(variants) - FLAGS.keys() or set(tracks) - {"recommended", "lm"}:
        parser.error("Unknown variant or track")
    if args.replay_from and (set(variants) & {"domains", "pool", "pilot", "all"} or
                             set(args.extra_flags) & {"v9_domains", "v9_pool", "v9_pilot", "v9_all"}):
        parser.error("Domain construction, pool and pilot mechanisms require full candidate generation")
    executable, sources = freeze(args.exe.resolve(), args.output / "frozen", args.source_freeze)
    if args.freeze_only:
        print("Frozen", executable, flush=True)
        return
    selected = set(args.scenes.split(",")) if args.scenes else None
    inputs = list(cases(args.data_root.resolve(), selected, list(map(int, args.seeds.split(","))), args.samples))
    jobs = [(*case, track, variant) for case in inputs for track in tracks for variant in variants]
    matrix = json.loads(args.case_matrix.read_text()) if args.case_matrix else None
    if matrix is not None:
        if set(variants) - matrix.keys():
            parser.error("Every requested variant needs a focus-case list")
        jobs = [job for job in jobs if job[0].name in matrix[job[4]]]
    dump(args.output / "plan.json", {"inputs": [[str(p), s, split] for p, s, split in inputs],
                                   "variants": variants, "tracks": tracks, "sources": sources,
                                   "extra_flags": args.extra_flags, "trace": args.trace,
                                   "case_matrix": matrix, "replay_from": str(args.replay_from) if args.replay_from else None})
    totals, failures = {}, []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_case, job, args, executable, sources): job for job in jobs}
        for index, future in enumerate(as_completed(futures), 1):
            job = futures[future]
            try:
                faces = future.result()
            except Exception as error:
                failure = {"sample": job[0].name, "seed": job[1], "track": job[3], "variant": job[4], "error": str(error)}
                failures.append(failure)
                dump(args.output / "failures.json", failures)
                print(f"FAILED {index}/{len(jobs)} {failure}", flush=True)
                continue
            large = [f for f in faces if f["gt_points"] >= 50000]
            count = sum(bool(f["complete"]) for f in large)
            key = f"{job[3]}/{job[4]}/{job[1]}"
            total = totals.setdefault(key, {"complete": 0, "faces": 0, "runs": 0})
            total["complete"] += count
            total["faces"] += len(large)
            total["runs"] += 1
            print(f"{index}/{len(jobs)} {job[0].name} {key}: {count}/{len(large)}", flush=True)
            dump(args.output / "summary.json", totals)
    if failures:
        raise RuntimeError(f"{len(failures)} runs failed; matrix is incomplete")


if __name__ == "__main__":
    main()
