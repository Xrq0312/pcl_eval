"""Paired final-face reports; incomplete matrices are never called full regressions."""
import argparse
from collections import defaultdict
import csv
import gzip
import json
from pathlib import Path
import numpy as np

PARAMETERS = ["radius_mm", "axis_rad", "axis_offset_mm", "center_mm", "normal_rad", "offset_mm"]


def stat(values, higher_is_better=False):
    return {"n": len(values), "median": float(np.median(values)), "p95": float(np.quantile(values, .95)),
            "p05": float(np.quantile(values, .05)),
            "worst": float(min(values) if higher_is_better else max(values))} if values else {
                "n": 0, "median": None, "p95": None, "p05": None, "worst": None}


def records(root, faces_file="faces.json"):
    for file in sorted(root.glob("seed_*/*/*/scene_*/run.json")):
        folder = file.parent
        yield (folder.parents[1].name, folder.parent.name, int(folder.parents[2].name[5:]), folder.name,
               json.loads((folder / faces_file).read_text()), json.loads(file.read_text()), folder)


def metric_failures(face):
    """Observed metric failures, not causal fit rejection reasons."""
    return ";".join(name for name, failed in [
        ("wrong_type", not face["correct_type"]),
        ("coverage_below95", face["coverage"] < .95),
        ("purity_below95", face["purity"] < .95)] if failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--roots", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-scenes", type=int, default=100)
    parser.add_argument("--faces-file", default="faces.json")
    parser.add_argument("--min-gt-points", type=int, default=50000)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    baseline = {}
    for track, variant, seed, sample, faces, run, folder in records(args.baseline, args.faces_file):
        if variant == "baseline":
            baseline[track, seed, sample] = faces
    summaries, changes, gains, losses = [], [], [], []
    for root in args.roots:
        groups = defaultdict(list)
        for row in records(root, args.faces_file):
            groups[row[:3]].append(row)
        for (track, variant, seed), runs in sorted(groups.items()):
            before, after, missing = [], [], []
            for _, _, _, sample, faces, run, folder in runs:
                prior = baseline.get((track, seed, sample))
                if prior is None:
                    missing.append(sample)
                    continue
                lookup = {f["gt"]: f for f in prior}
                if {f["gt"] for f in faces} != set(lookup):
                    raise ValueError(f"GT face IDs changed: {sample}")
                for face in faces:
                    old = lookup.get(face["gt"])
                    if old is None or face["gt_points"] != old["gt_points"]:
                        raise ValueError(f"GT population changed: {sample}/{face['gt']}")
                    if face["gt_points"] < args.min_gt_points:
                        continue
                    before.append(old)
                    after.append(face)
                    row = {"cohort": root.name, "track": track, "variant": variant, "seed": seed,
                           "sample": sample, "gt": face["gt"], "type": face["type"],
                           "gt_points": face["gt_points"],
                           "gain": bool(face["complete"] and not old["complete"]),
                           "loss": bool(old["complete"] and not face["complete"]),
                           "coverage_before": old["coverage"], "coverage_after": face["coverage"],
                           "purity_before": old["purity"], "purity_after": face["purity"],
                           "fragments_before": old["substantial_prediction_fragments"],
                           "fragments_after": face["substantial_prediction_fragments"],
                           "correct_type_before": old["correct_type"], "correct_type_after": face["correct_type"],
                           "metric_failures_before": metric_failures(old),
                           "metric_failures_after": metric_failures(face),
                           "before": old, "after": face}
                    changes.append(row)
                    if row["gain"]:
                        gains.append(row)
                    if row["loss"]:
                        losses.append(row)
            if not after:
                continue
            metrics = {}
            for name, data in [("before", before), ("after", after)]:
                total = sum(f["gt_points"] for f in data)
                metrics[name] = {"faces": len(data), "complete": sum(bool(f["complete"]) for f in data),
                    "weighted_coverage": sum(f["coverage"] * f["gt_points"] for f in data) / total,
                    "purity": stat([f["purity"] for f in data], higher_is_better=True),
                    "fragmented": sum(f["substantial_prediction_fragments"] > 1 for f in data),
                    "contaminated_matches": sum(bool(f.get("merged")) for f in data)}
            parameters, population_parameters, complete_parameters = {}, {}, {}
            for key in PARAMETERS:
                population_parameters[key] = {
                    "before": stat([f["parameter_error"][key] for f in before if f["correct_type"] and key in f.get("parameter_error", {})]),
                    "after": stat([f["parameter_error"][key] for f in after if f["correct_type"] and key in f.get("parameter_error", {})])}
                pairs = [(b["parameter_error"][key], a["parameter_error"][key]) for b, a in zip(before, after)
                         if b["correct_type"] and a["correct_type"] and key in b.get("parameter_error", {}) and key in a.get("parameter_error", {})]
                if pairs:
                    delta = [a-b for b, a in pairs]
                    parameters[key] = {"before": stat([b for b, a in pairs]), "after": stat([a for b, a in pairs]),
                                       "delta": stat(delta), "improved": sum(x < -1e-10 for x in delta),
                                       "worsened": sum(x > 1e-10 for x in delta)}
                complete_pairs = [(b["parameter_error"][key], a["parameter_error"][key]) for b, a in zip(before, after)
                                  if b["complete"] and a["complete"] and key in b.get("parameter_error", {}) and key in a.get("parameter_error", {})]
                if complete_pairs:
                    complete_parameters[key] = {"before": stat([b for b, a in complete_pairs]),
                                                "after": stat([a for b, a in complete_pairs]),
                                                "delta": stat([a-b for b, a in complete_pairs])}
            full = len(runs) == args.expected_scenes and not missing
            summaries.append({"cohort": root.name, "track": track, "variant": variant, "seed": seed,
                "scenes": len(runs), "full_matrix": full, "missing_baseline": missing, **metrics,
                "complete_delta": metrics["after"]["complete"] - metrics["before"]["complete"],
                "parameter_errors_common_correct_matches": parameters,
                "parameter_errors_all_correct_matches": population_parameters,
                "parameter_errors_common_complete_faces": complete_parameters,
                "elapsed_seconds": stat([r[5]["elapsed_seconds"] for r in runs]),
                "peak_memory_bytes": max(r[5]["peak_memory_bytes"] for r in runs),
                "final_model_counts": stat([r[5].get("proposal_counts", {}).get("surface:final_models", 0) for r in runs]),
                "full_generation": all("--accepted-candidates" not in r[5]["fingerprint"]["command"] for r in runs)})
    gates = []
    by_track = defaultdict(list)
    for row in summaries:
        by_track[row["cohort"], row["track"], row["variant"]].append(row)
    for (cohort, track, variant), rows in sorted(by_track.items()):
        complete_matrix = ({r["seed"] for r in rows} == {1337, 2027, 7331}
                           and all(r["full_matrix"] and r["full_generation"] for r in rows))
        primary = args.min_gt_points == 50000 and args.faces_file == "faces.json" and args.expected_scenes == 100
        gates.append({"cohort": cohort, "track": track, "variant": variant,
                      "three_seed_full_generation_complete": complete_matrix,
                      "primary_acceptance_population": primary,
                      "complete_face_gate_passed": primary and complete_matrix and all(r["complete_delta"] > 0 for r in rows),
                      "seed_deltas": {str(r["seed"]): r["complete_delta"] for r in rows},
                      "manual_quality_review": "pending", "default_promotion": False})
    result = {"population": {"faces_file": args.faces_file, "minimum_visible_gt_points": args.min_gt_points,
                              "expected_scenes": args.expected_scenes},
              "summaries": summaries, "complete_face_gates": gates, "gains": gains, "losses": losses,
              "historical_unresolved_early_causes": {"count": 5, "status": "pending",
                  "note": "Historical finding supplied for this task; no missing early trace is inferred from fresh reruns."},
              "historical_missing_accepted_files": "Still missing; fresh protocol does not fill historical coverage.",
              "promotion": "Requires all three full-matrix seeds to improve, then explicit per-face quality review and independent data confirmation."}
    (args.output / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    with gzip.open(args.output / "paired_faces.json.gz", "wt", encoding="utf-8") as stream:
        json.dump(changes, stream, allow_nan=False)
    flat = [{k: v for k, v in r.items() if k not in {"before", "after"}} for r in changes]
    for row, detailed in zip(flat, changes):
        for key in PARAMETERS:
            for side in ("before", "after"):
                row[key + "_" + side] = detailed[side].get("parameter_error", {}).get(key)
    if flat:
        with (args.output / "face_review.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(flat[0]))
            writer.writeheader()
            writer.writerows(flat)
    for row in summaries:
        print(row["cohort"], row["track"], row["variant"], row["seed"],
              f"{row['before']['complete']}->{row['after']['complete']}/{row['after']['faces']}",
              f"scenes={row['scenes']} full={row['full_matrix']}")


if __name__ == "__main__":
    main()
