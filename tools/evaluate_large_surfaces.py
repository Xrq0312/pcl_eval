"""Evaluate complete, typed recovery of large visible CAD Faces from final labels.

At least 95% GT coverage and 95% prediction purity are required by default.
All GT/prediction pairs participate in a single Hungarian assignment; small
Faces remain in the scene but do not enter the large-Face recall denominator.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from evaluate import iou_matrix, load_gt, load_pred, pred_type_of


def analyze_labels(gt, predicted, gt_types, predicted_types, minimum_points=10000,
                   minimum_coverage=0.95, minimum_purity=0.95):
    gids, pids, ious, _, _ = iou_matrix(gt, predicted, include_masks=False)
    gc = dict(zip(*np.unique(gt, return_counts=True)))
    pc = dict(zip(*np.unique(predicted, return_counts=True)))
    matches = {}
    if ious.size:
        gi, pi = linear_sum_assignment(-ious)
        matches = dict(zip(gi.tolist(), pi.tolist()))
    result = []
    for gi, gid in enumerate(gids):
        if gt_types[gid] not in {"plane", "sphere", "cylinder"} or gc[gid] < minimum_points:
            continue
        pj = matches.get(gi)
        pid = pids[pj] if pj is not None and ious[gi, pj] > 0 else -1
        iou = float(ious[gi, pj]) if pid >= 0 else 0.0
        overlap = int(round(iou * (gc[gid] + pc[pid]) / (1 + iou))) if pid >= 0 else 0
        coverage = overlap / gc[gid]
        purity = overlap / pc[pid] if pid >= 0 else 0.0
        typed = pid >= 0 and gt_types[gid] == predicted_types[pid]
        substantial_fragments = 0
        for j, other_pid in enumerate(pids):
            value = ious[gi, j]
            intersection = value * (gc[gid] + pc[other_pid]) / (1 + value)
            substantial_fragments += intersection >= 0.05 * gc[gid]
        result.append({
            "gt": int(gid), "type": gt_types[gid], "gt_points": int(gc[gid]),
            "pred": int(pid), "pred_points": int(pc[pid]) if pid >= 0 else 0,
            "iou": iou, "coverage": coverage, "purity": purity,
            "correct_type": bool(typed), "typed_detected_iou_0_5": bool(typed and iou >= 0.5),
            "complete": bool(typed and coverage >= minimum_coverage and purity >= minimum_purity),
            "substantial_prediction_fragments": int(substantial_fragments),
        })
    return result


def summarize(rows):
    count = len(rows)
    points = sum(row["gt_points"] for row in rows)
    return {
        "large_faces": count,
        "typed_detected": sum(row["typed_detected_iou_0_5"] for row in rows),
        "typed_recall_iou_0_5": sum(row["typed_detected_iou_0_5"] for row in rows) / count if count else None,
        "complete_faces": sum(row["complete"] for row in rows),
        "complete_face_recall": sum(row["complete"] for row in rows) / count if count else None,
        "point_weighted_coverage": sum(row["coverage"] * row["gt_points"] for row in rows) / points if points else None,
        "fragmented_faces": sum(row["substantial_prediction_fragments"] > 1 for row in rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--large-points", type=int, default=10000,
                        help="visible point threshold at 1024x1024; scales with image area")
    parser.add_argument("--minimum-coverage", type=float, default=0.95)
    parser.add_argument("--minimum-purity", type=float, default=0.95)
    args = parser.parse_args()
    rows, samples = [], []
    expected = sorted(p for p in args.samples.iterdir() if p.is_dir() and (p / "gt_labels.csv").exists())
    if not expected:
        parser.error("no adapted samples found")
    for sample in expected:
        prefix = args.predictions / sample.name / "out"
        gt, _, primitives = load_gt(str(sample))
        _, _, predicted, meta = load_pred(str(prefix))
        metadata = json.loads((sample / "metadata.json").read_text(encoding="utf-8"))
        width, height = metadata["resolution"]
        threshold = args.large_points * width * height / (1024 * 1024)
        records = analyze_labels(gt, predicted, {p["instance_id"]: p["type"] for p in primitives},
                                 pred_type_of(meta, "final"), threshold,
                                 args.minimum_coverage, args.minimum_purity)
        rows.extend({"sample": sample.name, **row} for row in records)
        samples.append({"sample": sample.name, **summarize(records)})
    result = {
        "protocol": {"large_points_at_1024": args.large_points,
                     "minimum_coverage": args.minimum_coverage, "minimum_purity": args.minimum_purity,
                     "matching": "Hungarian over all visible Faces; complete requires correct type",
                     "scope": "visible Face support in one depth frame, not the hidden full CAD surface"},
        "samples": samples, "overall": summarize(rows),
        "by_type": {kind: summarize([r for r in rows if r["type"] == kind]) for kind in ("plane", "sphere", "cylinder")},
        "by_size": {name: summarize([r for r in rows if low <= r["gt_points"] < high])
                    for name, low, high in (("10k_50k", 10000, 50000), ("50k_100k", 50000, 100000), ("100k_plus", 100000, float("inf")))},
        "faces": rows,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "large_surfaces.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    with (args.output / "large_surfaces.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]) if rows else ["sample", "gt"])
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({"samples": len(samples), **result["overall"], "by_type": result["by_type"]}, indent=2))


if __name__ == "__main__":
    main()
