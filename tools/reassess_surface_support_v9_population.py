"""Offline all-visible-target-face diagnostics from frozen predictions; no fitting."""
import argparse
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import run_surface_v8_final as reference

ROOT = Path(__file__).resolve().parents[1]
original_load_gt = reference.load_gt
reference.load_gt = lru_cache(maxsize=1)(original_load_gt)


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roots", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jobs = []
    for root in args.roots:
        for runfile in root.glob("seed_*/*/*/scene_*/run.json"):
            run = json.loads(runfile.read_text())
            command = run["fingerprint"]["command"]
            sample = Path(command[command.index("--input") + 1]).parent
            if not sample.is_absolute():
                sample = ROOT / sample
            jobs.append((str(sample), runfile, run))
    sources = {str(path.relative_to(ROOT)): sha(path) for path in [
        Path(__file__).resolve(), ROOT / "tools/run_surface_v8_final.py",
        ROOT / "tools/evaluate.py", ROOT / "tools/evaluate_large_surfaces.py"]}
    rows, preserved = [], 0
    for sample_name, runfile, run in sorted(jobs, key=lambda job: (job[0], str(job[1]))):
        folder = runfile.parent
        with gzip.open(folder / "out_primitives.json.gz", "rb") as stream:
            raw = stream.read()
        if hashlib.sha256(raw).hexdigest() != run["output_sha256"]["out_primitives.json"]:
            raise ValueError(f"Frozen metadata changed: {folder}")
        metadata = json.loads(raw)
        del raw
        with np.load(folder / "labels.npz") as archive:
            labels = archive["labels"]
        if sha(folder / "labels.npz") != run["labels_sha256"]:
            raise ValueError(f"Frozen labels changed: {folder}")
        old = json.loads((folder / "faces.json").read_text())
        track, variant = folder.parents[1].name, folder.parent.name
        seed = int(folder.parents[2].name[5:])
        faces = reference.evaluate(Path(sample_name), labels, metadata,
                                   track + "/" + variant, seed, minimum_points=1)
        lookup = {face["gt"]: face for face in faces}
        if [f for f in faces if f["gt_points"] >= 10000] != old:
            raise ValueError(f"Original >=10k evaluation changed: {folder}")
        if any(lookup[face["gt"]] != face for face in old):
            raise ValueError(f"Original evaluation changed: {folder}")
        preserved += len(old)
        output = folder / "faces_all.json"
        output.write_text(json.dumps(faces, indent=2, allow_nan=False), encoding="utf-8")
        rows.append({"run": str(folder), "run_sha256": sha(runfile),
                     "labels_sha256": run["labels_sha256"],
                     "metadata_sha256": run["output_sha256"]["out_primitives.json"],
                     "faces_all_sha256": sha(output), "original_rows_preserved": len(old),
                     "all_visible_target_faces": len(faces)})
        if len(rows) % 50 == 0:
            print("Reassessed", len(rows), "/", len(jobs), flush=True)
    result = {"scope": "Offline labels only; visible plane/sphere/cylinder faces >=1 point. "
                       "Hungarian assignment still includes all GT and predictions. No refit or relabel.",
              "minimum_visible_gt_points": 1, "primary_acceptance_threshold_unchanged": 50000,
              "analysis_source_sha256": sources, "runs": len(rows),
              "original_rows_preserved_exactly": preserved, "records": rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print("All-visible-face diagnostics complete:", len(rows), "runs;", preserved,
          "original >=10k rows exactly preserved", flush=True)


if __name__ == "__main__":
    main()
