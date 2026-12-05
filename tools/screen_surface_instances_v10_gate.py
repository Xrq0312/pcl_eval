"""Reject a frozen candidate once even perfect unseen faces cannot pass promotion."""
import argparse
from collections import defaultdict
from pathlib import Path
from run_surface_instances_v10 import ROOT, read_json, dump


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--variant", default="all")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    protocol = read_json(ROOT / "configs/surface_instances_v10.json")
    frozen = read_json(args.root / "frozen/sources.json")
    if not frozen.get("build_provenance", {}).get("build_inputs_stable"):
        raise ValueError("Early rejection requires a source-verified frozen build")
    groups = defaultdict(list)
    for file in sorted(args.root.glob(f"seed_*/*/{args.variant}/scene_*/run.json")):
        run = read_json(file)
        if (run["fingerprint"]["mode"] != "full_generation" or
                run["fingerprint"]["executable"] != frozen["executable"] or "gains" not in run):
            raise ValueError("Mixed, replayed or unpaired evidence cannot prove full-generation rejection")
        folder = file.parent
        key = int(folder.parents[2].name.split("_")[1]), folder.parents[1].name
        groups[key].append((folder.name, run))
    rows = []
    for (seed, track), cases in sorted(groups.items()):
        total = sum(run["large_faces"] for _, run in cases)
        complete = sum(run["complete_large"] for _, run in cases)
        misses = total - complete
        if total > 167 or len({scene for scene, _ in cases}) != len(cases):
            raise ValueError("Evidence does not belong to the fixed 167-face protocol")
        baseline = protocol["baseline_complete"][track][protocol["seeds"].index(seed)]
        rows.append({"seed": seed, "track": track, "observed_scenes": len(cases), "observed_large_faces": total,
                     "observed_complete": complete, "unavoidable_misses": misses, "baseline_complete": baseline,
                     "best_possible_complete_100": 167 - misses, "strict_improvement_possible": 167 - misses > baseline})
    rejected = any(not r["strict_improvement_possible"] for r in rows)
    result = {"status": "provably_cannot_promote" if rejected else "not_yet_decided", "denominator": 167,
              "assumption": "The unchanged, paired 100-scene / 167-large-face benchmark; completed frozen cases cannot be revised.",
              "bound": "167 minus already observed misses, assuming every unseen face becomes complete",
              "groups": rows}
    dump(args.output, result)
    print(result["status"])
    for row in rows:
        print(row)


if __name__ == "__main__":
    main()
