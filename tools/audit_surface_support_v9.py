"""Input/output geometry and domain audit; never opens GT or face evaluations."""
import argparse
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from abc_dataset_builder.io import read_binary_xyz_ply
from uncertainty_surface_v7 import confidence


@lru_cache(maxsize=2)
def points(path):
    return read_binary_xyz_ply(path).astype(np.float64)


@lru_cache(maxsize=256)
def fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def residual(x, model):
    c = np.asarray(model["coefficients"])
    if model["type"] == "plane":
        return np.abs(x @ c[:3] + c[3])
    delta = x - c[:3]
    if model["type"] == "sphere":
        return np.abs(np.linalg.norm(delta, axis=1) - c[3])
    return np.abs(np.linalg.norm(delta - np.outer(delta @ c[3:6], c[3:6]), axis=1) - c[6])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roots", nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--confidence", action="store_true")
    args = parser.parse_args()
    rows = []
    for root in args.roots:
        for file in sorted(root.glob("seed_*/*/*/scene_*/run.json")):
            run = json.loads(file.read_text())
            command = run["fingerprint"]["command"]
            input_path = command[command.index("--input") + 1]
            pixel_path = command[command.index("--pixel-map") + 1]
            if fingerprint(input_path) != run["fingerprint"]["input"] or fingerprint(pixel_path) != run["fingerprint"]["pixels"]:
                raise ValueError(f"Frozen input changed: {file}")
            xyz = points(input_path)
            folder = file.parent
            with gzip.open(folder / "out_primitives.json.gz", "rb") as stream:
                raw = stream.read()
            expected = run["output_sha256"]["out_primitives.json"]
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError(f"Output metadata hash changed: {folder}")
            metadata = json.loads(raw)
            labels = np.load(folder / "labels.npz")["labels"]
            if len(labels) != len(xyz) or np.any(labels < -1) or np.any(labels >= len(metadata["models"])):
                raise ValueError(f"Invalid labels: {folder}")
            domains = {d["id"]: d for d in metadata.get("support_domains", [])}
            max_rmse_error = 0.
            for model in metadata["models"]:
                ids = np.flatnonzero(labels == model["id"])
                if len(ids) != model["points"]:
                    raise ValueError(f"Support count mismatch: {folder}/{model['id']}")
                errors = residual(xyz[ids], model)
                rmse = float(np.sqrt(np.mean(errors**2))) if len(ids) else 0.
                max_rmse_error = max(max_rmse_error, abs(rmse - model["rmse"]))
                if abs(rmse - model["rmse"]) > 1e-9:
                    raise ValueError(f"Geometric RMSE mismatch: {folder}/{model['id']}")
                if len(errors) and np.max(errors) > model["fit_threshold"] + 1e-9:
                    raise ValueError(f"Illegal final support: {folder}/{model['id']}")
                if "support_domain_id" in model:
                    domain = domains[model["support_domain_id"]]
                    ranges = np.asarray(domain["point_ranges"], dtype=np.int64)
                    positions = np.searchsorted(ranges[:, 0], ids, side="right") - 1
                    if np.any(positions < 0) or np.any(ids >= ranges[positions, 0] + ranges[positions, 1]):
                        raise ValueError(f"Final ownership outside finite domain: {folder}/{model['id']}")
                if args.confidence:
                    selected = ids[::max(1, (len(ids) + 4095) // 4096)]
                    result = confidence(xyz[selected], np.asarray(model["coefficients"]), model["type"], metadata["config"]["distance"])
                    rows.append({"run": str(folder), "model": model["id"], "type": model["type"],
                                 "support": len(ids), "rmse": rmse, "confidence": result})
            rows.append({"run": str(folder), "models": len(metadata["models"]), "max_rmse_error": max_rmse_error,
                         "labels_and_finite_domains_valid": True})
            if len(rows) % 50 == 0:
                print("Audited records", len(rows), flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"scope": "Input-only, conditional confidence; weak directions are unbounded. No GT read.",
                                       "records": rows}, indent=2))
    print("Audited", sum("models" in row for row in rows), "runs", flush=True)


if __name__ == "__main__":
    main()
