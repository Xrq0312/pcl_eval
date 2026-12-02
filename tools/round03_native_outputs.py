"""Read completed native CSV/NPZ and native stage binaries, without detection.

Final scoring reuses evaluate_large_surfaces.analyze_labels (full Hungarian).
Candidate support reuses evaluate.proposal_support only for generation models;
surface support uses recorded indices, since growth has different predicates.
"""
from __future__ import annotations

import csv
from pathlib import Path
import hashlib
import struct

import numpy as np

from evaluate import parameter_errors, pred_surface_distances, proposal_support
from evaluate_large_surfaces import analyze_labels
from round03_diagnostics import (KINDS, ORDER, json_text, make_record, metrics,
                                 read_json, sha, snapshot)


def integer_labels(values, size, models):
    values = np.asarray(values)
    if values.ndim != 1 or len(values) != size or not np.isfinite(values).all():
        raise ValueError("Label shape/count/nonfinite mismatch")
    if not np.equal(values, np.floor(values)).all() or ((values < -1) | (values >= models)).any():
        raise ValueError("Invalid/noninteger model label")
    return values.astype(np.int32)


def indexed_gt(path):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        def values():
            for index, row in enumerate(reader):
                if int(row["point_index"]) != index:
                    raise ValueError("GT point order must be contiguous; no silent row alignment")
                yield int(row["instance_id"])
        return np.fromiter(values(), dtype=np.int64)


def read_observations(path, count, models):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        fields = next(csv.reader(stream))
    required = ["point_index", "x", "y", "z", "primitive_id"]
    if not all(name in fields for name in required):
        raise ValueError("Native CSV is missing coordinates/index/primitive_id")
    normal_names = ["normal_x", "normal_y", "normal_z"]
    has_normals = all(n in fields for n in normal_names)
    has_premerge = "premerge_primitive_id" in fields
    names = required + (normal_names if has_normals else []) + (["premerge_primitive_id"] if has_premerge else [])
    data = np.loadtxt(path, delimiter=",", skiprows=1, usecols=[fields.index(n) for n in names], ndmin=2)
    if len(data) != count or not np.array_equal(data[:, 0], np.arange(count)):
        raise ValueError("Prediction point order/count mismatch")
    if not np.isfinite(data[:, 1:4]).all():
        raise ValueError("Nonfinite detector coordinates")
    normals = data[:, 5:8] if has_normals else None
    premerge = data[:, -1] if has_premerge else None
    return data[:, 1:4], normals, integer_labels(data[:, 4], count, models), premerge


def read_supports(path, models, count):
    supports = []
    with path.open("rb") as stream:
        for model in models:
            header = stream.read(8)
            if len(header) != 8:
                raise ValueError("Truncated support count")
            n, = struct.unpack("<Q", header)
            if n > count:
                raise ValueError("Support count exceeds input count")
            raw = stream.read(4 * n)
            if len(raw) != 4 * n:
                raise ValueError("Truncated support indices")
            ids = np.frombuffer(raw, dtype="<i4")
            if (ids < 0).any() or (ids >= count).any() or len(np.unique(ids)) != n:
                raise ValueError("Invalid or duplicate support index")
            if model.get("points", n) != n:
                raise ValueError("Trace JSON/binary support counts differ")
            supports.append(ids)
        if stream.read(1):
            raise ValueError("Trailing support bytes")
    return supports


def safe_parameter_errors(truth, model):
    if truth["type"] != model["type"] or truth.get("has_params") is False:
        return None
    try:
        # Repository convention: length in input units, angles in degrees.
        # Line distance is gauge invariant; no error between arbitrary axis points.
        return parameter_errors(truth, model["type"], model["coefficients"])
    except (KeyError, TypeError, ValueError):
        return None


def stage_states(stage, ownership, models, supports, gt, truths, xyz, evidence):
    explanations = {gid: [] for gid in truths}
    for index, (model, ids) in enumerate(zip(models, supports)):
        gids, counts = np.unique(gt[ids], return_counts=True)
        rmse = None
        if xyz is not None and len(ids):
            distance = pred_surface_distances(xyz[ids], model["type"], model["coefficients"])
            rmse = float(np.sqrt(np.mean(distance ** 2)))
        for gid, overlap in zip(gids, counts):
            if gid not in truths:
                continue
            n = truths[gid]["visible_points"]
            explanations[gid].append({
                "model_index": index, "audit_id": model.get("audit_id", model.get("id")),
                "type": model["type"], "points": len(ids),
                **metrics(float(overlap / n), float(overlap / len(ids))),
                "geometry_rmse": rmse, "reported_rmse": model.get("rmse"),
                "parameter_error": safe_parameter_errors(truths[gid], model),
                "proposal_source": model.get("proposal_source", model.get("source")),
                "parent_model": model.get("parent_model"), "fit_threshold": model.get("fit_threshold"),
                "coefficients": model["coefficients"],
            })
    states = {}
    for gid, truth in truths.items():
        models_for_face = sorted(explanations[gid], key=lambda m: -m["coverage"])
        states[gid] = snapshot(stage, ownership, models_for_face, truth["type"], evidence,
                               gt_points=truth["visible_points"])
    return states


def state_sort(name):
    if name.startswith("joint_"):
        return 1, int(name.split("_")[1])
    return ORDER.index(name), 0


def stage_sort(path, prefix):
    return state_sort(Path(path).name[len(prefix.name + "_stage_"):-5])


def outputs(manifest, output):
    output = output.resolve()
    # Destination must be separate even if the input is technically writable.
    for run in manifest["runs"]:
        for protected in [Path(run["sample"]), Path(run["prefix"]).parent]:
            if output.is_relative_to(protected) or protected.is_relative_to(output):
                raise ValueError("Output must be disjoint from sample and producer result directories")
    records = []
    seen = set()
    for run in manifest["runs"]:  # Sequential; no worker pool or frontend.
        prefix = Path(run["prefix"])
        meta = read_json(str(prefix) + "_primitives.json")
        sample = Path(run["sample"])
        gt = indexed_gt(sample / "gt_labels.csv")
        sample_meta = read_json(sample / "metadata.json")
        if len(gt) != sample_meta["num_points"]:
            raise ValueError("Metadata/GT count mismatch")
        models = meta["models"]
        if meta.get("num_points", len(gt)) != len(gt):
            raise ValueError("Native metadata/GT point count mismatch")
        if meta.get("config", {}).get("seed", run["seed"]) != run["seed"]:
            raise ValueError("Plan seed differs from effective native config")
        if [m["id"] for m in models] != list(range(len(models))):
            raise ValueError("Native final model IDs must be contiguous")
        xyz = normals = premerge = None
        csv_path = Path(str(prefix) + "_labels.csv")
        if str(csv_path.resolve()) in run["sealed_files"]:
            xyz, normals, labels, premerge = read_observations(csv_path, len(gt), len(models))
        else:
            with np.load(run["labels_npz"], allow_pickle=False) as archive:
                labels = integer_labels(archive["labels"], len(gt), len(models))
                if "premerge" in archive:
                    premerge = archive["premerge"].copy()
        counts = np.bincount(labels[labels >= 0], minlength=len(models))
        consistency_issues = []
        for index, model in enumerate(models):
            if model["points"] != counts[index]:
                consistency_issues.append({"stage": "final", "kind": "metadata_vs_exclusive_count", "model_index": index,
                                           "declared": model["points"], "actual": int(counts[index])})
        primitives = read_json(sample / "gt_primitives.json")["primitives"]
        all_truth = {p["instance_id"]: p for p in primitives}
        present, counts = np.unique(gt, return_counts=True)
        for gid in present:
            if gid != -1 and gid not in all_truth:
                raise ValueError("Visible GT has no primitive/type metadata")
        truths = {int(gid): {**all_truth[gid], "visible_points": int(n)} for gid, n in zip(present, counts)
                  if gid in all_truth and all_truth[gid]["type"] in KINDS}
        final = analyze_labels(gt, labels, {k: p["type"] for k, p in all_truth.items()},
                               {i: m["type"] for i, m in enumerate(models)}, minimum_points=1)
        by_gt = {r["gt"]: [] for r in final}
        support_sets = {r["gt"]: {} for r in final}

        def add_state(stage, ownership, stage_models, supports, evidence):
            states = stage_states(stage, ownership, stage_models, supports, gt, truths, xyz, evidence)
            for gid, state in states.items():
                by_gt[gid].append(state)
                if state["best_same_type"]:
                    support_sets[gid][stage] = supports[state["best_same_type"]["model_index"]]

        for path_string in sorted(run["stage_files"], key=lambda p: stage_sort(p, prefix)):
            path = Path(path_string)
            stage = path.name[len(prefix.name + "_stage_"):-5]
            if stage == "final":
                continue  # Always use actual final labels, not a stale trace.
            stage_models = read_json(path)
            label_path, support_path = path.with_suffix(".labels.bin"), path.with_suffix(".supports.bin")
            if str(label_path) in run["sealed_files"]:
                raw = np.fromfile(label_path, dtype="<i4")
                if label_path.stat().st_size != 4 * len(gt):
                    raise ValueError("Truncated stage labels")
                stage_labels = integer_labels(raw, len(gt), len(stage_models))
                supports = [np.flatnonzero(stage_labels == i) for i in range(len(stage_models))]
                if str(support_path) in run["sealed_files"]:
                    declared = read_supports(support_path, stage_models, len(gt))
                    for index, (actual_ids, declared_ids) in enumerate(zip(supports, declared)):
                        if not np.array_equal(np.sort(actual_ids), np.sort(declared_ids)):
                            consistency_issues.append({"stage": stage, "kind": "recorded_support_vs_exclusive_labels", "model_index": index,
                                                       "declared_count": len(declared_ids), "actual_count": len(actual_ids)})
                ownership = "exclusive"
            else:
                supports = read_supports(support_path, stage_models, len(gt))
                ownership = "potential"
            add_state(stage, ownership, stage_models, supports, str(path))
        if premerge is not None and "premerge_models" in meta and not any(s["stage"] == "pre_surface" for states in by_gt.values() for s in states):
            premerge_models = meta["premerge_models"]
            premerge = integer_labels(premerge, len(gt), len(premerge_models))
            add_state("pre_surface", "exclusive", premerge_models,
                      [np.flatnonzero(premerge == i) for i in range(len(premerge_models))],
                      (str(csv_path) + ":premerge_primitive_id" if xyz is not None else run["labels_npz"] + ":premerge") + " + premerge_models")
        add_state("final", "exclusive", models, [np.flatnonzero(labels == i) for i in range(len(models))], str(prefix) + "_labels")
        for states in by_gt.values():
            states.sort(key=lambda s: state_sort(s["stage"]))
        diagnostics = meta.get("diagnostics", {})
        lifecycle = diagnostics.get("candidate_audit", [])
        candidates = {r["gt"]: [] for r in final}
        # These are generation snapshot collections, not a chronological path
        # from refit_failed to filtered. Rejection collections are side branches.
        if xyz is not None and normals is not None:
            for collection in ["screened_proposals", "refit_failed_proposals", "filtered_proposals", "proposals", "selected_models"]:
                candidate_models = diagnostics.get(collection)
                if candidate_models is None:
                    continue
                frozen = meta.get("config", {}).get("v5", {}).get("accepted_candidates")
                if frozen and collection in {"screened_proposals", "refit_failed_proposals", "filtered_proposals"}:
                    continue  # Skipped generation cannot produce negative evidence.
                collected = {gid: [] for gid in truths}
                valid_count = 0
                for model in candidate_models:
                    coeff = model.get("coefficients", [])
                    if not coeff or not all(isinstance(x, (int, float)) and np.isfinite(x) for x in coeff):
                        continue
                    if not (model.get("fit_threshold") or meta.get("config", {}).get("distance")):
                        continue  # Missing threshold is unknown, never zero support.
                    support = np.flatnonzero(proposal_support(model, xyz, normals, meta["config"]))
                    one = stage_states(collection, "potential", [model], [support], gt, truths, xyz, str(prefix) + "_primitives.json")
                    for gid, state in one.items():
                        for entry in state["explanations"]:
                            entry["model_index"] = valid_count
                            collected[gid].append(entry)
                    valid_count += 1
                for gid, explanations in collected.items():
                    state = snapshot(collection, "potential", sorted(explanations, key=lambda m: -m["coverage"]),
                                     truths[gid]["type"], str(prefix) + "_primitives.json", gt_points=truths[gid]["visible_points"])
                    state["predicate"] = "generation distance + normal + local scope; not surface growth"
                    state["collection_role"] = "rejected_side_branch" if collection in {"refit_failed_proposals", "filtered_proposals"} else "retained_snapshot"
                    if valid_count != len(candidate_models):
                        state["enumeration"] = "partial_invalid_or_missing_geometry"
                        if state["adequate_same_type_support"] is False:
                            state["adequate_same_type_support"] = None
                    candidates[gid].append(state)
        for face in final:
            gid = face["gt"]
            key = run["scene"], run["seed"], run["config_id"], gid
            if key in seen:
                raise ValueError("Duplicate scene/seed/config/GT run; use distinct config IDs for before/after")
            seen.add(key)
            model = models[face["pred"]] if face["pred"] >= 0 else None
            face["parameter_error"] = safe_parameter_errors(truths[gid], model) if model else None
            if model:
                face["visible_support_rmse"] = model["rmse"]
                face["rmse_evidence"] = "producer reported"
                if xyz is not None:
                    ids = np.flatnonzero(labels == face["pred"])
                    distance = pred_surface_distances(xyz[ids], model["type"], model["coefficients"])
                    face["visible_support_rmse"] = float(np.sqrt(np.mean(distance ** 2)))
                    face["rmse_evidence"] = "recomputed on native CSV coordinates"
            width, height = sample_meta.get("resolution", [1024, 1024])
            face["primary_large_face"] = face["gt_points"] >= 50000 * width * height / (1024 * 1024)
            record = make_record("completed_native_outputs", run["scene"], run["seed"], run["config_id"], face, by_gt[gid],
                                 {"run_file": run["run_file"], "role": run.get("role"),
                                  "sample": str(sample), "prefix": str(prefix),
                                  "gt_labels_sha256": sha(sample / "gt_labels.csv"),
                                  "gt_primitives_sha256": sha(sample / "gt_primitives.json"),
                                  "scope": manifest["provenance_limit"], "parameter_units": "input length units; degrees",
                                  "effective_config": meta.get("config"), "producer_run": read_json(run["run_file"]),
                                  "comparison_group": run.get("comparison_group")})
            record["source_commit"] = run["source_commit"]
            record["state_consistency_issues"] = consistency_issues
            if consistency_issues:
                record["missing_evidence"].append("producer state inconsistent; exclusive labels are authoritative for ownership")
            record["effective_config_sha256"] = hashlib.sha256(json_text(meta.get("config", {})).encode()).hexdigest()
            record["candidate_snapshots"] = candidates[gid]
            # Events have model identity and reasons but no GT-specific coverage.
            # Keep them without pretending a global winning_support is GT support.
            ids = {m.get("audit_id") for s in by_gt[gid] for m in s["explanations"]}
            record["candidate_lifecycle"] = [e for e in lifecycle if e.get("id") in ids and e.get("id", -1) >= 0]
            record["provenance"]["lifecycle_scope"] = "IDs seen in face explanations; audit IDs can alias across split/merge"
            record["secondary_reasons"] = ([] if face["correct_type"] else ["official_final_type_mismatch_or_unmatched"])
            if consistency_issues:
                record["secondary_reasons"].append("producer_state_consistency_failure")
            if face["coverage"] < .95:
                record["secondary_reasons"].append("official_final_exclusive_coverage_below_95pct")
            if face["purity"] < .95:
                record["secondary_reasons"].append("official_final_purity_below_95pct; contamination is not proof of a merge operation")
            if xyz is None or normals is None:
                record["missing_evidence"] += ["detector observations/normals; candidate support not reconstructed"]
            present_stages = {s["stage"] for s in by_gt[gid]}
            record["missing_evidence"] += [s for s in ORDER if s not in present_stages]
            # Exact entering/leaving points of the selected best support, without
            # asserting that best-at-each-stage is the same physical model.
            previous = {}
            for state in by_gt[gid]:
                stage, ownership = state["stage"], state["ownership"]
                if stage not in support_sets[gid]:
                    continue
                current = support_sets[gid][stage]
                if ownership in previous:
                    old_stage, old_ids = previous[ownership]
                    entering = np.setdiff1d(current, old_ids)
                    leaving = np.setdiff1d(old_ids, current)
                    record["events"].append({"kind": "selected_best_support_transfer", "from": old_stage, "to": stage,
                                             "ownership": ownership, "gt_points_entered": int(np.count_nonzero(gt[entering] == gid)),
                                             "gt_points_left": int(np.count_nonzero(gt[leaving] == gid)),
                                             "all_points_entered": len(entering), "all_points_left": len(leaving),
                                             "identity_continuity": "unknown; best model may change"})
                previous[ownership] = stage, current
            records.append(record)
    return records
