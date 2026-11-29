"""Compare cylinder errors on common GT matches, separating added/lost matches."""
import argparse
import json
from pathlib import Path


def load(root):
    values = {}
    for path in sorted(root.glob("*/evaluation.json")):
        for error in json.loads(path.read_text(encoding="utf-8")).get("parameter_errors", []):
            if error["type"] == "cylinder":
                values[(path.parent.name, int(error["gt"]))] = error
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    before, after = load(args.baseline), load(args.candidate)
    common = sorted(before.keys() & after.keys())
    result = {"common": [{"sample": k[0], "gt": k[1], "before": before[k], "after": after[k]}
                         for k in common],
              "added": [{"sample": k[0], **after[k]} for k in sorted(after.keys() - before.keys())],
              "lost": [{"sample": k[0], **before[k]} for k in sorted(before.keys() - after.keys())]}
    result["common_mean"] = {label: {metric: sum(values[k][metric] for k in common) / len(common)
                                     if common else None
                                     for metric in ("axis_angle_deg", "radius_rel_err", "axis_line_dist")}
                             for label, values in (("before", before), ("after", after))}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"common": len(common), "added": len(result["added"]),
                      "lost": len(result["lost"]), "common_mean": result["common_mean"]}, indent=2))


if __name__ == "__main__":
    main()
