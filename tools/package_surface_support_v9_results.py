"""Package the fixed V9 experiment evidence, without running or tuning detection."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil

from report_surface_support_v9 import PARAMETERS, stat

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {"baseline_final": 600, "full_lce_r10": 600, "full_lcep_r10": 600,
            "focus_final_r10": 132, "replay_final_r10": 60, "all_smoke_r10": 8,
            "probe_lce_r10": 42, "probe_lcep_r10": 18,
            "holdout_baseline": 72, "holdout_lcep_r10": 72}
NATIVE_SHA = "5bdd1e8f93c1d324220e629f9b059eee1a27983068336e344cd50eea480f7d36"


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")


def csv_write(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def geometry_summary(path, expected):
    # Read the fixed audit writer's indented records in a bounded-memory pass.
    runs = valid = models = confidence = 0
    max_error = 0.
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if re.match(r'\s*"models":', line):
                runs += 1
                models += int(line.split(":", 1)[1].strip().rstrip(","))
            if re.match(r'\s*"model":', line):
                confidence += 1
            if re.match(r'\s*"max_rmse_error":', line):
                max_error = max(max_error, float(line.split(":", 1)[1].strip().rstrip(",")))
            if '"labels_and_finite_domains_valid": true' in line:
                valid += 1
    if runs != expected or valid != expected or max_error > 1e-9:
        raise ValueError(f"Incomplete geometry audit: {path}, {runs}/{valid}")
    return {"file": str(path.relative_to(ROOT)), "sha256": sha(path), "runs": runs,
            "models": models, "conditional_confidence_records": confidence,
            "max_rmse_error": max_error, "labels_and_domains_valid": valid,
            "scope": "Input only. Confidence is conditional on current exclusive support."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results/surface_support_v9")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/artifacts/surface_support_v9")
    args = parser.parse_args()
    base, out = args.results.resolve(), args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cohorts, lookup = {}, {}
    for cohort, expected in EXPECTED.items():
        root = base / cohort
        files = sorted(root.glob("seed_*/*/*/scene_*/run.json"))
        if len(files) != expected or (root / "failures.json").exists():
            raise ValueError(f"Incomplete cohort: {cohort}: {len(files)}/{expected}")
        executable_hashes = set()
        digest = hashlib.sha256()
        for file in files:
            run = json.loads(file.read_text())
            folder = file.parent
            if sha(folder / "labels.npz") != run["labels_sha256"]:
                raise ValueError(f"Labels hash changed: {folder}")
            if sha(folder / "out_models.csv") != run["output_sha256"]["out_models.csv"]:
                raise ValueError(f"Models CSV hash changed: {folder}")
            executable_hashes.add(run["fingerprint"]["executable"])
            digest.update(str(file.relative_to(root)).encode())
            digest.update(bytes.fromhex(sha(file)))
            lookup[cohort, folder.parents[1].name, int(folder.parents[2].name[5:]), folder.name] = run
        if cohort not in {"baseline_final", "holdout_baseline"} and executable_hashes != {NATIVE_SHA}:
            raise ValueError(f"Detector freeze changed: {cohort}")
        cohorts[cohort] = {"runs": len(files), "expected": expected,
                           "run_manifest_sha256": digest.hexdigest(),
                           "executable_sha256": sorted(executable_hashes)}
    quality, parameters, gates = [], [], []
    for name in ("primary", "independent", "all_visible", "independent_all_visible"):
        source = base / ("final_" + name + "_report")
        report = json.loads((source / "summary.json").read_text())
        gates.extend({"report": name, **gate} for gate in report["complete_face_gates"])
        for filename in ("summary.json", "paired_faces.json.gz", "face_review.csv"):
            if filename == "summary.json":
                with gzip.open(out / (name + "_summary.json.gz"), "wt", encoding="utf-8") as stream:
                    json.dump(report, stream, allow_nan=False)
            else:
                shutil.copyfile(source / filename, out / (name + "_" + filename))
        for row in report["summaries"]:
            scenes = [p.name for p in (base / row["cohort"] / f"seed_{row['seed']}" /
                      row["track"] / row["variant"]).glob("scene_*") if (p / "run.json").exists()]
            baseline = "holdout_baseline" if name.startswith("independent") else "baseline_final"
            prior = [lookup[baseline, row["track"], row["seed"], scene] for scene in scenes]
            q = {"report": name, "cohort": row["cohort"], "track": row["track"],
                 "variant": row["variant"], "seed": row["seed"], "scenes": row["scenes"],
                 "full_generation": row["full_generation"], "faces": row["after"]["faces"],
                 "complete_delta": row["complete_delta"]}
            for side in ("before", "after"):
                for key in ("complete", "weighted_coverage", "fragmented", "contaminated_matches"):
                    q[side + "_" + key] = row[side][key]
                for key, value in row[side]["purity"].items():
                    q[side + "_purity_" + key] = value
            before_models = stat([r["proposal_counts"]["surface:final_models"] for r in prior])
            for side, metrics in (("before", before_models), ("after", row["final_model_counts"])):
                for key in ("median", "p95", "worst"):
                    q[side + "_models_" + key] = metrics[key]
            quality.append(q)
            for population in ("all_correct_matches", "common_correct_matches", "common_complete_faces"):
                for key in PARAMETERS:
                    values = row["parameter_errors_" + population].get(key)
                    if not values:
                        continue
                    for side in ("before", "after", "delta"):
                        if side in values:
                            parameters.append({"report": name, "cohort": row["cohort"],
                                "track": row["track"], "variant": row["variant"], "seed": row["seed"],
                                "population": population, "parameter": key, "side": side, **values[side]})
    csv_write(out / "quality_statistics.csv", quality)
    csv_write(out / "parameter_statistics.csv", parameters)
    lifecycle = json.loads((base / "final_lifecycle_audit.json").read_text())
    expected_current = sum(n for c, n in EXPECTED.items() if c not in {"baseline_final", "holdout_baseline"})
    if lifecycle["runs"] != expected_current or lifecycle["unresolved_current_runs"]:
        raise ValueError("Current lifecycle audit incomplete")
    fates = Counter()
    evidence = []
    for row in lifecycle["records"]:
        fates.update(row["fates"])
        evidence.extend({"run": row["run"], **e} for e in row["derived_terminal_evidence"])
    geometry = [geometry_summary(base / name, n) for name, n in [
        ("baseline_final_audit.json", 600), ("holdout_baseline_audit.json", 72),
        ("core_and_focus_geometry_audit.json", 732), ("final_generation_geometry_audit.json", 668),
        ("probe_lce_r10_geometry_audit.json", 42), ("probe_lcep_r10_geometry_audit.json", 18),
        ("holdout_lcep_r10_audit.json", 72)]]
    population = json.loads((base / "all_visible_population_audit.json").read_text())
    if population["runs"] != 1944:
        raise ValueError("Incomplete all-visible-face reassessment")
    dump(out / "audit_summary.json", {"cohorts": cohorts, "geometry": geometry,
         "geometry_runs": sum(r["runs"] for r in geometry),
         "lifecycle": {"runs": lifecycle["runs"], "candidates": lifecycle["candidates"],
             "unresolved": 0, "fates": dict(fates), "derived_terminal_evidence": evidence,
             "file_sha256": sha(base / "final_lifecycle_audit.json")},
         "all_visible_reassessment": {k: v for k, v in population.items() if k != "records"},
         "historical_early_failures_pending": 5})
    dump(out / "acceptance.json", {"native_sha256": NATIVE_SHA,
         "status": "Rejected for default promotion: both full-generation combinations lose complete faces on every seed.",
         "recommended_changed": False, "gates": gates,
         "historical_early_failures_pending": 5,
         "manual_quality_signoff": "Not accepted; all per-face changes and parameter tails retained for review."})
    sources = [p for p in (ROOT / "tools").glob("*v9*.py")]
    sources += [ROOT / "tools/run_surface_v8_final.py", ROOT / "tools/evaluate.py",
                ROOT / "tools/evaluate_large_surfaces.py"]
    dump(out / "reporting_sources.json", {"timing": "Offline analysis changes after every native run finished; no detector or label changes.",
         "sha256": {str(p.relative_to(ROOT)): sha(p) for p in sorted(sources)}})
    print("Packaged", sum(EXPECTED.values()), "verified runs;", lifecycle["runs"],
          "current lifecycle traces;", len(quality), "quality rows;", len(parameters), "parameter rows")


if __name__ == "__main__":
    main()
