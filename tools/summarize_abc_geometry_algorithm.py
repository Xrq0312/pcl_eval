"""Summarize native primitive fitting on ABC Geometry v1/v2 test splits."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np


TARGET_TYPES = ("plane", "sphere", "cylinder")
TYPE_ID = {1: "plane", 2: "sphere", 3: "cylinder", 4: "other"}
BINS = (
    ("tiny_<100", 0, 100),
    ("small_100_999", 100, 1000),
    ("medium_1k_9999", 1000, 10000),
    ("large_10k_plus", 10000, None),
)


def mean(values):
    return float(sum(values) / len(values)) if values else None


def safe_ratio(numerator, denominator):
    return float(numerator / denominator) if denominator else None


def size_bin(size):
    for name, low, high in BINS:
        if size >= low and (high is None or size < high):
            return name
    raise AssertionError(size)


def summarize(name, samples_root, results_root):
    samples_root = Path(samples_root)
    results_root = Path(results_root)
    evaluations = sorted(results_root.glob("joint_opt/*/evaluation.json"))
    totals = defaultdict(float)
    instances = defaultdict(lambda: defaultdict(int))
    parameter_errors = defaultdict(list)
    scene_metrics = defaultdict(list)
    confusion = defaultdict(lambda: defaultdict(int))

    for evaluation_path in evaluations:
        evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
        sample_name = evaluation_path.parent.name
        sample_metadata = json.loads(
            (samples_root / sample_name / "metadata.json").read_text(encoding="utf-8"))
        source_render = Path(sample_metadata["source_render"])
        with np.load(source_render / "point_labels.npz", allow_pickle=False) as labels:
            instance_id = labels["instance_id"]
            type_id = labels["type_id"]
        unique, first_indices, counts = np.unique(
            instance_id, return_index=True, return_counts=True)
        type_by_instance = {
            int(value): TYPE_ID[int(type_id[index])]
            for value, index in zip(unique, first_indices)
        }
        count_by_instance = dict(zip(map(int, unique), map(int, counts)))
        pairs = {int(item["gt"]): item
                 for item in evaluation["final_instance"]["matched_pairs"]}
        for gt_id, count in count_by_instance.items():
            primitive_type = type_by_instance[gt_id]
            if primitive_type not in TARGET_TYPES:
                continue
            pair = pairs.get(gt_id)
            detected = bool(pair and float(pair["iou"]) >= 0.5)
            typed = bool(detected and pair["pred_type"] == primitive_type)
            groups = ["all", size_bin(count), primitive_type]
            if count >= 100:
                groups.append("usable_100_plus")
            for group in groups:
                instances[group]["gt"] += 1
                instances[group]["detected"] += int(detected)
                instances[group]["typed"] += int(typed)

        final = evaluation["final_instance"]
        totals["points"] += int(evaluation["num_points"])
        totals["gt"] += int(final["num_gt_target"])
        totals["pred"] += int(final["num_pred_target"])
        totals["detected"] += int(final["num_detected_target"])
        totals["typed"] += int(final["num_detected_typed"])
        totals["algorithm_seconds"] += float(
            evaluation.get("timing_seconds", {}).get("total", 0.0))
        scene_metrics["recall"].append(float(final["detection_target_rate"]))
        scene_metrics["precision"].append(float(final["detection_target_precision"]))
        scene_metrics["typed_recall"].append(float(final["detection_typed_rate"]))
        scene_metrics["miou"].append(float(final["miou_target"]))
        scene_metrics["point_accuracy"].append(
            float(evaluation["point_type_accuracy_target"]))
        scene_metrics["unassigned_rate"].append(
            float(evaluation["failures"]["unassigned_ratio"]))
        for actual, predicted in evaluation["point_type_confusion"].items():
            for predicted_type, value in predicted.items():
                confusion[actual][predicted_type] += int(value)
        for item in evaluation.get("parameter_errors", []):
            if item["type"] == "cylinder":
                for key in ("axis_angle_deg", "axis_line_dist",
                            "radius_abs_err", "radius_rel_err"):
                    parameter_errors[key].append(float(item[key]))

    target_points = sum(confusion[actual][predicted]
                        for actual in TARGET_TYPES
                        for predicted in confusion[actual])
    correct_target_points = sum(confusion[actual][actual]
                                for actual in TARGET_TYPES)
    instance_summary = {}
    for group, values in instances.items():
        instance_summary[group] = {
            **values,
            "recall": safe_ratio(values["detected"], values["gt"]),
            "typed_recall": safe_ratio(values["typed"], values["gt"]),
        }
    return {
        "dataset": name,
        "scenes": len(evaluations),
        "points": int(totals["points"]),
        "instances": instance_summary,
        "micro": {
            "gt_target_instances": int(totals["gt"]),
            "pred_target_instances": int(totals["pred"]),
            "detected_instances": int(totals["detected"]),
            "typed_detected_instances": int(totals["typed"]),
            "recall": safe_ratio(totals["detected"], totals["gt"]),
            "precision": safe_ratio(totals["detected"], totals["pred"]),
            "typed_recall": safe_ratio(totals["typed"], totals["gt"]),
            "typed_precision": safe_ratio(totals["typed"], totals["pred"]),
            "point_type_accuracy": safe_ratio(correct_target_points, target_points),
        },
        "macro": {key: mean(values) for key, values in scene_metrics.items()},
        "timing": {
            "algorithm_seconds_total": totals["algorithm_seconds"],
            "algorithm_seconds_per_scene": safe_ratio(
                totals["algorithm_seconds"], len(evaluations)),
        },
        "cylinder_parameter_errors": {
            "matches": len(parameter_errors["axis_angle_deg"]),
            **{key: mean(values) for key, values in parameter_errors.items()},
        },
    }


def percent(value):
    return "n/a" if value is None else f"{100.0 * value:.2f}%"


def number(value, digits=6):
    return "n/a" if value is None else f"{value:.{digits}g}"


def report_markdown(results):
    v1, v2 = results
    lines = [
        "# ABC Geometry native algorithm comparison", "",
        "Both datasets use their manifest-defined 15-scene test split at "
        "1024x1024. The native `joint_opt` pipeline is unchanged. Parameters: "
        "minimum 80 points and a per-scene fit distance equal to 0.5% of the "
        "camera-space point-cloud bounding-box diagonal.", "",
        "V1 and v2 contain different CAD scenes, so differences measure the "
        "two benchmark sets under the same protocol, not paired-scene algorithm "
        "improvement.", "",
        "| Metric | v1 | v2 |", "|---|---:|---:|",
    ]
    rows = [
        ("Scenes", v1["scenes"], v2["scenes"]),
        ("Points", f"{v1['points']:,}", f"{v2['points']:,}"),
        ("GT target instances", v1["micro"]["gt_target_instances"],
         v2["micro"]["gt_target_instances"]),
        ("Predicted target instances", v1["micro"]["pred_target_instances"],
         v2["micro"]["pred_target_instances"]),
        ("Instance recall (micro)", percent(v1["micro"]["recall"]),
         percent(v2["micro"]["recall"])),
        ("Instance recall (scene macro)", percent(v1["macro"]["recall"]),
         percent(v2["macro"]["recall"])),
        ("Typed instance recall (micro)", percent(v1["micro"]["typed_recall"]),
         percent(v2["micro"]["typed_recall"])),
        ("Usable >=100-point instance recall",
         percent(v1["instances"]["usable_100_plus"]["recall"]),
         percent(v2["instances"]["usable_100_plus"]["recall"])),
        ("Instance precision (micro)", percent(v1["micro"]["precision"]),
         percent(v2["micro"]["precision"])),
        ("Instance mIoU (scene macro)", number(v1["macro"]["miou"], 4),
         number(v2["macro"]["miou"], 4)),
        ("Point type accuracy (micro)", percent(v1["micro"]["point_type_accuracy"]),
         percent(v2["micro"]["point_type_accuracy"])),
        ("Unassigned points (scene macro)", percent(v1["macro"]["unassigned_rate"]),
         percent(v2["macro"]["unassigned_rate"])),
        ("Algorithm seconds total", number(v1["timing"]["algorithm_seconds_total"], 5),
         number(v2["timing"]["algorithm_seconds_total"], 5)),
        ("Algorithm seconds/scene", number(v1["timing"]["algorithm_seconds_per_scene"], 4),
         number(v2["timing"]["algorithm_seconds_per_scene"], 4)),
    ]
    lines.extend(f"| {label} | {a} | {b} |" for label, a, b in rows)
    lines += ["", "## Recall by visible instance size", "",
              "| GT points | v1 instances | v1 recall | v2 instances | v2 recall |",
              "|---|---:|---:|---:|---:|"]
    for label, _, _ in BINS:
        a = v1["instances"].get(label, {"gt": 0, "recall": None})
        b = v2["instances"].get(label, {"gt": 0, "recall": None})
        lines.append(f"| {label} | {a['gt']} | {percent(a['recall'])} | "
                     f"{b['gt']} | {percent(b['recall'])} |")
    lines += ["", "## Recall by primitive type", "",
              "| Type | v1 instances | v1 recall | v2 instances | v2 recall |",
              "|---|---:|---:|---:|---:|"]
    for label in TARGET_TYPES:
        a = v1["instances"].get(label, {"gt": 0, "recall": None})
        b = v2["instances"].get(label, {"gt": 0, "recall": None})
        lines.append(f"| {label} | {a['gt']} | {percent(a['recall'])} | "
                     f"{b['gt']} | {percent(b['recall'])} |")
    lines += ["", "## Cylinder parameter errors", "",
              "Errors use correctly matched cylinder predictions.", "",
              "| Metric | v1 | v2 |", "|---|---:|---:|",
              f"| Matches | {v1['cylinder_parameter_errors']['matches']} | "
              f"{v2['cylinder_parameter_errors']['matches']} |"]
    for key in ("axis_angle_deg", "axis_line_dist", "radius_abs_err",
                "radius_rel_err"):
        lines.append(f"| {key} | {number(v1['cylinder_parameter_errors'].get(key))} | "
                     f"{number(v2['cylinder_parameter_errors'].get(key))} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--v1-samples", required=True)
    parser.add_argument("--v1-results", required=True)
    parser.add_argument("--v2-samples", required=True)
    parser.add_argument("--v2-results", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    results = [
        summarize("abc_geometry_v1", args.v1_samples, args.v1_results),
        summarize("abc_geometry_v2", args.v2_samples, args.v2_results),
    ]
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    (output / "summary.json").write_text(
        json.dumps({item["dataset"]: item for item in results}, indent=2),
        encoding="utf-8")
    (output / "report.md").write_text(report_markdown(results), encoding="utf-8")
    print(report_markdown(results))


if __name__ == "__main__":
    main()
