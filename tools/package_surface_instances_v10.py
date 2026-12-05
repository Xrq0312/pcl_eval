"""Keep compact, hash-verified evidence; preserve full outputs under results/."""
import argparse
import gzip
import json
from pathlib import Path
import shutil
import zipfile
from run_surface_instances_v10 import read_json, dump, sha

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/artifacts/surface_instances_v10")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    # The frozen production archive predates packaging of test/analysis tools.
    # Preserve those separately, checking every compiled input against its stamp.
    stamp = read_json(ROOT / "build-native/Release/native_surface_instances_v10.build.json")
    if any(sha(ROOT / name) != digest for name, digest in stamp["inputs"].items()):
        raise ValueError("Current verification sources differ from the verified build")
    verification = {ROOT / name for name in stamp["inputs"]}
    verification.update((ROOT / "tools").glob("*surface_instances_v10*.py"))
    verification.update(ROOT / name for name in ("tools/python_v7.py", "tools/run_python.ps1"))
    with zipfile.ZipFile(args.output / "verification_sources.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(verification):
            archive.write(path, path.relative_to(ROOT))
    dump(args.output / "verification_sources.json", {str(p.relative_to(ROOT)): sha(p) for p in sorted(verification)})
    inventory = []
    for run_root in args.runs:
        cohort = run_root.name
        destination = args.output / cohort
        destination.mkdir(exist_ok=True)
        shutil.copy2(run_root / "frozen/sources.json", destination / "sources.json")
        shutil.copy2(run_root / "frozen/sources.zip", destination / "source_snapshot.zip")
        summary, paired, confidence = [], [], []
        plan = read_json(run_root / "plan.json")
        expected = {f"seed_{seed}/{track}/{variant}/{Path(sample).name}" for sample, seed, track, variant in plan["jobs"]}
        if len(expected) != len(plan["jobs"]):
            raise ValueError("Duplicate planned cases")
        for file in sorted(run_root.glob("seed_*/*/*/scene_*/run.json")):
            record = read_json(file)
            folder = file.parent
            if folder.relative_to(run_root).as_posix() not in expected:
                raise ValueError("Completed case is absent from the frozen plan")
            if record["fingerprint"]["executable"] != plan["sources"]["executable"]:
                raise ValueError("Completed case uses a different detector")
            if sha(folder / "labels.npz") != record["labels_sha256"]:
                raise ValueError("Saved label hash changed")
            # JSON is losslessly compressed; its original byte hash remains verifiable.
            compressed = folder / "out_primitives.json.gz"
            import hashlib
            with gzip.open(compressed, "rb") as stream:
                digest = hashlib.sha256(stream.read()).hexdigest()
            if digest != record["output_sha256"]["out_primitives.json"]:
                raise ValueError("Saved detector metadata hash changed")
            summary.append({"case": str(folder.relative_to(run_root)), **record})
            paired_file = folder / "paired_faces.json"
            if paired_file.exists():
                paired.append({"case": str(folder.relative_to(run_root)), "faces": read_json(paired_file)})
            confidence_file = folder / "parameter_confidence.json"
            if confidence_file.exists():
                confidence.append({"case": str(folder.relative_to(run_root)), "sha256": sha(confidence_file),
                                   "models": read_json(confidence_file)})
        dump(destination / "runs.json", summary)
        with gzip.open(destination / "paired_faces.json.gz", "wt", encoding="utf-8") as stream:
            json.dump(paired, stream, allow_nan=False)
        if confidence:
            with gzip.open(destination / "parameter_confidence.json.gz", "wt", encoding="utf-8") as stream:
                json.dump(confidence, stream, allow_nan=False)
        report = run_root.with_name(run_root.name + "_report")
        for name in ("summary.json", "face_changes.csv", "paired_faces_all.json.gz", "evaluation_inputs.json", "loss_review.json"):
            if (report / name).exists():
                shutil.copy2(report / name, destination / name)
        for name in ("lifecycle_final.json", "promotion_bound.json", "superseded.json"):
            if (run_root / name).exists():
                shutil.copy2(run_root / name, destination / name)
        inventory.append({"cohort": cohort, "planned": len(plan["jobs"]), "completed": len(summary),
                          "full_generation": plan["full_generation"], "scope": "Focused engineering gate; not the full100 promotion matrix"})
        inventory[-1]["build_source_verified"] = bool(plan["sources"].get("build_provenance", {}).get("build_inputs_stable"))
    dump(args.output / "inventory.json", inventory)
    hashes = {str(p.relative_to(args.output)): sha(p) for p in sorted(args.output.rglob("*")) if p.is_file() and p.name != "sha256.json"}
    dump(args.output / "sha256.json", hashes)
    print(json.dumps(inventory, indent=2))


if __name__ == "__main__":
    main()
