"""Inventory historical evaluation artifacts without mixing experiment protocols.

Each directory immediately above a sample is its own experiment. Macro and
micro metrics are explicit; no cross-experiment leaderboard is produced.
"""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path


def audit(root):
    groups = defaultdict(list)
    rejected = []
    for path in sorted(root.rglob("evaluation.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if "final_instance" not in data:
                rejected.append({"path": str(path), "reason": "legacy/unknown schema"})
                continue
            groups[str(path.parent.parent.relative_to(root))].append((path, data))
        except (ValueError, OSError) as exc:
            rejected.append({"path": str(path), "reason": str(exc)})
    rows = []
    for group, entries in groups.items():
        finals = [d["final_instance"] for _, d in entries]
        gt = sum(f["num_gt_target"] for f in finals)
        pred = sum(f.get("num_pred_target", f["num_pred"]) for f in finals)
        # Older reports lack exact detection counts: expose missing micro scores.
        exact = all("num_detected_target" in f and "num_detected_typed" in f for f in finals)
        det = sum(f.get("num_detected_target", 0) for f in finals)
        typed = sum(f.get("num_detected_typed", 0) for f in finals)
        times = [d.get("timing_seconds", {}).get("total") for _, d in entries]
        times = [t for t in times if t is not None]
        cylinders = [p for _, d in entries for p in d.get("parameter_errors", [])
                     if p.get("type") == "cylinder"]
        rows.append({
            "experiment": group, "samples": len(entries), "gt": gt, "pred": pred,
            "recall_micro": det / gt if exact and gt else None,
            "typed_recall_micro": typed / gt if exact and gt else None,
            "precision_micro": det / pred if exact and pred else None,
            "recall_macro": sum(f["detection_target_rate"] for f in finals) / len(finals),
            "miou_micro": sum(f["miou_target"] * f["num_gt_target"] for f in finals) / gt if gt else None,
            "miou_macro": sum(f["miou_target"] for f in finals) / len(finals),
            "algorithm_seconds_mean": sum(times) / len(times) if times else None,
            "timed_samples": len(times), "cylinder_matches": len(cylinders),
            "cylinder_axis_deg": sum(p["axis_angle_deg"] for p in cylinders) / len(cylinders) if cylinders else None,
            "cylinder_radius_rel": sum(p["radius_rel_err"] for p in cylinders) / len(cylinders) if cylinders else None,
        })
    return {"experiments": rows, "unreadable_or_legacy": rejected,
            "files": {g: [str(p.relative_to(root)) for p, _ in entries]
                      for g, entries in groups.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results"))
    parser.add_argument("--output", type=Path, default=Path("results/comprehensive_audit"))
    args = parser.parse_args()
    result = audit(args.root)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "history.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    with (args.output / "history.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        if result["experiments"]:
            writer = csv.DictWriter(stream, fieldnames=list(result["experiments"][0]))
            writer.writeheader()
            writer.writerows(result["experiments"])
    print(json.dumps({"experiments": len(result["experiments"]),
                      "evaluations": sum(len(v) for v in result["files"].values()),
                      "unreadable_or_legacy": len(result["unreadable_or_legacy"])}))


if __name__ == "__main__":
    main()
