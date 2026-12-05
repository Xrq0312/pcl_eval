"""Summarize frozen v10 results without changing detector state or thresholds."""
import argparse
import csv
import json
import gzip
from functools import lru_cache
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from run_surface_instances_v10 import read_json, dump, sha
from evaluate import load_gt, pred_type_of
from evaluate_large_surfaces import analyze_labels


@lru_cache(maxsize=16)
def ground_truth(sample):
    return load_gt(sample)


def parameter_error(model, truth):
    if model["type"] != truth["type"]:
        return {}
    c = np.asarray(model["coefficients"])
    if model["type"] == "sphere":
        return {"radius_mm": float(1000 * abs(c[3] - truth["radius"])), "center_mm": float(1000 * np.linalg.norm(c[:3] - truth["center"]))}
    if model["type"] == "cylinder":
        axis = np.asarray(truth["axis_direction"])
        return {"radius_mm": float(1000 * abs(c[6] - truth["radius"])), "axis_rad": float(np.arccos(np.clip(abs(c[3:6] @ axis), 0, 1))),
                "axis_offset_mm": float(1000 * np.linalg.norm(np.cross(c[:3] - truth["axis_point"], axis)))}
    normal = np.asarray(truth["normal"])
    sign = 1 if c[:3] @ normal >= 0 else -1
    return {"normal_rad": float(np.arccos(np.clip(abs(c[:3] @ normal), 0, 1))),
            "offset_mm": float(1000 * abs(sign * c[3] + normal @ np.asarray(truth["point"])))}


def stats(values):
    if not values:
        return {"n": 0}
    return {"n": len(values), "median": float(np.median(values)), "p05": float(np.percentile(values, 5)),
            "p95": float(np.percentile(values, 95)), "min": float(min(values)), "max": float(max(values))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline-root", type=Path,
                        help="Re-evaluate frozen labels for all visible faces, including below the old 10k reporting floor")
    args = parser.parse_args()
    grouped, faces, changes = defaultdict(list), [], []
    prior_by_group, baseline_runs, all_pairs = defaultdict(list), defaultdict(list), []
    paired_parameters = defaultdict(lambda: defaultdict(list))
    truth_inputs = {}
    for file in sorted(args.root.glob("seed_*/*/*/scene_*/run.json")):
        folder = file.parent
        seed, track, variant = folder.parents[2].name, folder.parents[1].name, folder.parent.name
        run = read_json(file)
        grouped[seed, track, variant].append(run)
        current = read_json(folder / "faces_all.json")
        faces.extend(current)
        paired = folder / "paired_faces.json"
        pairs = read_json(paired) if paired.exists() else []
        if args.baseline_root:
            reference = args.baseline_root / seed / track / "baseline" / folder.name
            baseline_run = read_json(reference / "run.json")
            if any(run["fingerprint"][k] != baseline_run["fingerprint"][k] for k in ("input", "pixels")):
                raise ValueError("All-visible baseline does not use the paired input")
            sample = str(Path(run["fingerprint"]["command"][2]).parent)
            if sample not in truth_inputs:
                truth_inputs[sample] = {name: sha(Path(sample) / name) for name in ("gt_labels.csv", "gt_primitives.json")}
            gt, _, primitives = ground_truth(sample)
            types = {p["instance_id"]: p["type"] for p in primitives}
            truth = {p["instance_id"]: p for p in primitives}
            old_labels = np.load(reference / "labels.npz")["labels"]
            old_meta = read_json(reference / "out_primitives.json.gz")
            baseline_runs[seed, track, variant].append({"models": len(old_meta["models"])})
            before = analyze_labels(gt, old_labels, types, pred_type_of(old_meta, "final"), 1, .95, .95)
            cached = {f["gt"]: f for f in read_json(reference / "faces.json")}
            for f in before:
                if f["gt"] in cached and any(f[k] != cached[f["gt"]][k] for k in (
                        "gt_points", "coverage", "purity", "complete", "correct_type", "substantial_prediction_fragments")):
                    raise ValueError("All-visible re-evaluation changed an existing baseline face record")
                f["parameter_error"] = parameter_error(old_meta["models"][f["pred"]], truth[f["gt"]]) if f["pred"] >= 0 else {}
            prior_by_group[seed, track, variant].extend(before)
            old_by_id = {f["gt"]: f for f in before}
            pairs = [{"gt": f["gt"], "before": old_by_id[f["gt"]], "after": f} for f in current]
        if pairs:
            for row in pairs:
                a, b = row["before"], row["after"]
                all_pairs.append({"scene": folder.name, "seed": seed, "track": track, "variant": variant, **row})
                for population, eligible in (("common_correct_type_matches", a["correct_type"] and b["correct_type"]),
                                             ("common_complete_faces", a["complete"] and b["complete"])):
                    if eligible:
                        for param, value in b.get("parameter_error", {}).items():
                            if param in a.get("parameter_error", {}):
                                paired_parameters[(seed, track, variant), population][param].append((a["parameter_error"][param], value))
                changes.append({"scene": folder.name, "seed": seed, "track": track, "variant": variant, "gt": row["gt"],
                                "gt_type": b["type"], "gt_points": b["gt_points"], "before_complete": a["complete"], "after_complete": b["complete"],
                                "correct_type_before": a["correct_type"], "correct_type_after": b["correct_type"],
                                "coverage_before": a["coverage"], "coverage_after": b["coverage"], "purity_before": a["purity"],
                                "purity_after": b["purity"], "fragments_before": a["substantial_prediction_fragments"],
                                "fragments_after": b["substantial_prediction_fragments"],
                                "failure_metrics_after": ";".join(k for k, failed in (
                                    ("type", not b["correct_type"]), ("coverage", b["coverage"] < .95),
                                    ("purity", b["purity"] < .95)) if failed)})
    summaries = []
    for key, runs in grouped.items():
        rows = [f for f in faces if ("seed_" + str(f["seed"]), f["track"], f["variant"]) == key]
        populations = {}
        for name, low, high in (("all_visible", 1, float("inf")), ("under_1000", 1, 1000),
                                ("1000_10k", 1000, 10000), ("10k_50k", 10000, 50000), ("large", 50000, float("inf"))):
            subset = [f for f in rows if low <= f["gt_points"] < high]
            parameters = defaultdict(list)
            for f in subset:
                for param, value in f["parameter_error"].items():
                    parameters[param].append(value)
            populations[name] = {"faces": len(subset), "complete": sum(f["complete"] for f in subset),
                                 "purity": stats([f["purity"] for f in subset]), "coverage": stats([f["coverage"] for f in subset]),
                                 "fragmented_faces": sum(f["substantial_prediction_fragments"] > 1 for f in subset),
                                 "parameters_all_correct_type_matches": {k: stats(v) for k, v in parameters.items()}}
        full = len(runs) == 100 and all(r["fingerprint"]["mode"] == "full_generation" for r in runs)
        paired_stats = {}
        for population in ("common_correct_type_matches", "common_complete_faces"):
            paired_stats[population] = {p: {"before": stats([a for a, _ in values]), "after": stats([b for _, b in values]),
                                          "delta": stats([b - a for a, b in values])}
                                       for p, values in paired_parameters[key, population].items()}
        before_rows = prior_by_group[key]
        before_population = {}
        for name, low, high in (("all_visible", 1, float("inf")), ("under_1000", 1, 1000),
                                ("1000_10k", 1000, 10000), ("10k_50k", 10000, 50000), ("large", 50000, float("inf"))):
            subset = [f for f in before_rows if low <= f["gt_points"] < high]
            before_population[name] = {"faces": len(subset), "complete": sum(f["complete"] for f in subset),
                                       "purity": stats([f["purity"] for f in subset]), "coverage": stats([f["coverage"] for f in subset]),
                                       "fragmented_faces": sum(f["substantial_prediction_fragments"] > 1 for f in subset)}
            paired_subset = [f for f in changes if (f["seed"], f["track"], f["variant"]) == key and low <= f["gt_points"] < high]
            populations[name]["gains"] = sum(not f["before_complete"] and f["after_complete"] for f in paired_subset)
            populations[name]["losses"] = sum(f["before_complete"] and not f["after_complete"] for f in paired_subset)
        summaries.append({"seed": key[0], "track": key[1], "variant": key[2], "runs": len(runs), "full100": full,
                          "models": stats([r["models"] for r in runs]), "geometries": stats([r["geometries"] for r in runs]),
                          "fragments": stats([r["fragments"] for r in runs]), "unassigned": stats([r["unassigned_fraction"] for r in runs]),
                          "runtime_seconds": stats([r["elapsed_seconds"] for r in runs]), "peak_memory_bytes": stats([r["peak_memory_bytes"] for r in runs]),
                          "large_gains": sum(len(r.get("gains", [])) for r in runs), "large_losses": sum(len(r.get("losses", [])) for r in runs),
                          "populations": populations, "before_populations": before_population, "paired_parameters": paired_stats,
                          "before_models": stats([r["models"] for r in baseline_runs[key]])})
    args.output.mkdir(parents=True, exist_ok=True)
    dump(args.output / "summary.json", {"summaries": summaries, "promotion": "No automatic promotion; focused/replay results are not full100 evidence."})
    dump(args.output / "faces_all.json", faces)
    dump(args.output / "evaluation_inputs.json", truth_inputs)
    with gzip.open(args.output / "paired_faces_all.json.gz", "wt", encoding="utf-8") as stream:
        json.dump(all_pairs, stream, allow_nan=False)
    if changes:
        with (args.output / "face_changes.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(changes[0]));writer.writeheader();writer.writerows(changes)
    losses = [f for f in changes if f["before_complete"] and not f["after_complete"]]
    dump(args.output / "loss_review.json", {
        "scope": "Every lost complete face; metric failure categories are observations, not causal claims",
        "all_visible_losses": len(losses),
        "large_losses": sum(f["gt_points"] >= 50000 for f in losses),
        "large_failure_metrics": dict(Counter(f["failure_metrics_after"] for f in losses if f["gt_points"] >= 50000)),
        "by_scene_type": dict(Counter(f["scene"] + "/" + f["gt_type"] for f in losses)),
        "losses": losses,
    })
    print(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    main()
