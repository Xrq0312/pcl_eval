"""Account for every attempted/frozen candidate without reading ground truth."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

TERMINAL = {"invalid_sample", "invalid_model", "pilot_rejected", "pilot_observability_rejected",
            "pool_evicted", "pool_duplicate", "region_refit_rejected", "region_support_rejected",
            "region_geometry_rejected", "filtered_support", "filtered_parameters", "filtered_observability",
            "selection_novelty_rejected", "selection_model_limit", "joint_pruned_support", "joint_refit_failed",
            "joint_rmse_rejected", "joint_quality_rejected", "surface_physical_component_rejected",
            "surface_seed_rejected", "surface_refit_rejected", "surface_retired", "surface_component_rejected",
            "surface_final_support_rejected", "surface_synchronization_rejected", "surface_merged_into", "v9_selection_rejected",
            "v9_selection_replaced", "v9_selection_redundant", "v9_equivalence_merged", "final"}
PROGRESS = {"sampled", "pool_seen", "pool_kept", "screened", "refit_updated", "refit_unchanged",
            "refit_fallback", "accepted", "region_accepted", "selection_kept", "selected",
            "initial_assignment", "joint_refit_attempt", "joint_refit_pass", "joint_refit_fallback",
            "joint_assignment", "premerge", "surface_refitted", "surface_merged", "v9_domain_bounded",
            "v9_selection_kept", "v9_patch_refitted", "v9_old_model_preserved", "v9_growth_committed",
            "v9_growth_rollback", "v9_inherited_small_patch", "v9_alternative_after_old_rejection"}
PROGRESS.update({"v9_validated_type_alternative", "v9_validated_type_selected"})
PROGRESS.update({"v9_residual_model_retained"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roots", nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    rows, unresolved = [], []
    for root in args.roots:
        for runfile in sorted(root.glob("seed_*/*/*/scene_*/run.json")):
            folder = runfile.parent
            with gzip.open(folder / "out_primitives.json.gz", "rt") as stream:
                metadata = json.load(stream)
            history = defaultdict(list)
            for event in metadata["diagnostics"]["candidate_audit"]:
                if event["id"] >= 0:
                    history[event["id"]].append(event)
            final_ids = {model["audit_id"] for model in metadata["models"]}
            fates = Counter()
            pending = []
            derived = []
            for candidate, events in history.items():
                fate = None
                for event in events:
                    name = event["event"]
                    if name in PROGRESS:
                        fate = None
                    # An explicit empty premerge state never enters surface construction.
                    # This is evidence in the frozen trace, not an inferred fit failure.
                    if name == "premerge" and event.get("model", {}).get("points") == 0:
                        fate = "empty_support_before_surface"
                    if name in TERMINAL or name.startswith("selection_duplicate_of_"):
                        fate = name
                if candidate in final_ids:
                    fate = "final"
                elif fate is None:
                    pending.append({"candidate": candidate, "last_event": events[-1]["event"]})
                    fate = "unresolved"
                fates[fate] += 1
                if fate == "empty_support_before_surface":
                    derived.append({"candidate": candidate, "event": "premerge", "points": 0})
            row = {"run": str(folder), "candidates": len(history), "fates": dict(fates),
                   "unresolved": pending, "derived_terminal_evidence": derived}
            rows.append(row)
            unresolved.extend({"run": str(folder), **candidate} for candidate in pending)
    result = {"runs": len(rows), "candidates": sum(r["candidates"] for r in rows),
              "unresolved_current_runs": unresolved, "records": rows,
              "historical_early_failures_pending": 5,
              "note": "Historical missing early causes remain pending; current trace accounting cannot resolve them retroactively."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2))
    print("Lifecycle runs", len(rows), "unresolved candidates", len(unresolved), flush=True)
    if args.strict and unresolved:
        raise RuntimeError("Current candidate lifecycle is incomplete")


if __name__ == "__main__":
    main()
