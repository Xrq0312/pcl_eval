"""Check every accepted root's terminal state without reading ground truth."""
import argparse
from pathlib import Path
from run_surface_instances_v10 import read_json, dump


def audit(prediction):
    state = prediction["surface_state"]
    accepted = [p["audit_id"] for p in prediction["diagnostics"]["proposals"]]
    records = state["candidates"]
    if len(accepted) != len(set(accepted)):
        raise ValueError("Accepted candidates lack unique audit roots")
    if len(records) != len(accepted) or {c["audit_id"] for c in records} != set(accepted):
        raise ValueError("Missing or duplicate candidate terminal states")
    active = {m["audit_id"] for m in prediction["models"]}
    instances = {i["id"] for i in state["instances"]}
    counts = {}
    for candidate in records:
        status, reason = candidate["state"], candidate["reason"]
        if status not in {"output", "reserve", "retired", "merged"} or not reason:
            raise ValueError("Unknown/unexplained candidate terminal state")
        if (status == "output") != (candidate["audit_id"] in active):
            raise ValueError("Candidate output state disagrees with active instance roots")
        if status == "merged":
            prefix = "joint_union_instance_"
            if not reason.startswith(prefix) or int(reason[len(prefix):]) not in instances:
                raise ValueError("Merged candidate lacks a live receiving instance")
        counts[status] = counts.get(status, 0) + 1
    return {"accepted": len(accepted), "terminal_states": counts, "unresolved": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    for file in sorted(args.root.glob("seed_*/*/*/scene_*/run.json")):
        prediction = read_json(file.parent / "out_primitives.json.gz")
        if "surface_state" in prediction:
            rows.append({"case": str(file.parent.relative_to(args.root)), **audit(prediction)})
    dump(args.output, {"completed_cases_audited": len(rows), "unresolved": sum(r["unresolved"] for r in rows), "cases": rows})
    print(f"Audited {len(rows)} completed cases; unresolved roots = 0")


if __name__ == "__main__":
    main()
