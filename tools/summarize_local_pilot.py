"""Summarize local-pilot ablations with exact detection decisions and size bins."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from audit_history import audit


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def summarize(results, samples, baseline=None):
    report = audit(results)
    report["strata"] = {}
    report["baseline_comparison"] = []
    for stage in sorted(p for p in results.iterdir() if p.is_dir()):
        groups = defaultdict(Counter)
        counters = Counter()
        paths = sorted(stage.glob("*/evaluation.json"))
        if not paths:
            continue
        for path in paths:
            sizes, types = Counter(), {}
            with (samples / path.parent.name / "gt_labels.csv").open(newline="") as stream:
                for row in csv.DictReader(stream):
                    g = int(row["instance_id"])
                    sizes[g] += 1
                    types[g] = row["primitive_type"]
            evaluation = json.loads(path.read_text(encoding="utf-8"))
            final = evaluation["final_instance"]
            missed = set(final["gt_unmatched_target"])
            pairs = {p["gt"]: p for p in final["matched_pairs"]}
            for g, size in sizes.items():
                if g == -1 or types[g] not in ("plane", "sphere", "cylinder"):
                    continue
                detected = g not in missed
                typed = detected and pairs[g]["pred_type"] == types[g]
                bin_name = "le100" if size <= 100 else "101_500" if size <= 500 else "gt500"
                for key in ("all", bin_name, types[g]):
                    groups[key].update(gt=1, detected=int(detected), typed=int(typed))
            meta = json.loads((path.parent / "out_primitives.json").read_text(encoding="utf-8"))
            counters.update(meta.get("diagnostics", {}).get("proposal_counts", {}))
            if baseline and stage.name == "joint_opt":
                for name in ("out_labels.csv", "out_models.csv"):
                    old = baseline / stage.name / path.parent.name / name
                    report["baseline_comparison"].append({
                        "sample": path.parent.name, "file": name,
                        "sha256_equal": old.exists() and sha256(old) == sha256(path.parent / name)})
        report["strata"][stage.name] = {
            "groups": {k: dict(v, recall=v["detected"] / v["gt"],
                               typed_recall=v["typed"] / v["gt"]) for k, v in groups.items()},
            "proposal_counts": dict(counters)}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    result = summarize(args.results, args.samples, args.baseline)
    (args.results / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["experiments"], indent=2))
    print("baseline equal:", sum(r["sha256_equal"] for r in result["baseline_comparison"]),
          "/", len(result["baseline_comparison"]))


if __name__ == "__main__":
    main()
