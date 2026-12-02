"""Offline, evidence-bounded failure attribution. Never imported by a detector.

history uses only committed archives. seal/outputs consume explicitly completed
runs, hash every consumed file, and write only to a separate destination. No
detection, frontend recomputation, cache writes in old results, or fitting jobs.
"""
from __future__ import annotations

import argparse
import collections
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FIXED_COMMIT = "0f64efe4803278e8bec1e8a68d5df2bb59ce2a21"
ORDER = ["initial", "joint_0", "joint_1", "pre_surface", "surface_fitted",
         "surface_grow_0", "surface_grow_1", "surface_merged", "surface_competed", "final"]
KINDS = {"plane", "sphere", "cylinder"}


def read_json(path):
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        return json.load(stream)


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def write_text(path, value):
    # Stable Git/archive bytes on Windows as well as Linux (Python 3.9+).
    with Path(path).open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(value)


def scene_name(value):
    # Windows absolute paths also need to work when reports are read on Linux.
    return str(value).replace("\\", "/").rstrip("/").split("/")[-1]


def metrics(coverage, purity):
    iou = None
    if coverage is not None and purity is not None:
        iou = 1 / (1 / coverage + 1 / purity - 1) if coverage > 0 and purity > 0 else 0.
    return {"coverage": coverage, "purity": purity, "iou": iou}


def snapshot(stage, ownership, explanations, kind, evidence, *, exhaustive=True,
             gt_points=None):
    """No model observed != proof of absence unless enumeration is sufficient.

    Historical focus summaries contain the top eight ALL-TYPE explanations by
    coverage. Unlisted coverage cannot exceed the last retained coverage. This
    bound can prove lack of a >=95% explanation, but cannot prove low-IoU
    candidate absence or identify a unique model lineage.
    """
    typed = [m for m in explanations if m["type"] == kind]
    best = max(typed, key=lambda m: (m.get("iou") or 0., m["coverage"]), default=None)
    best_any = max(explanations, key=lambda m: m["coverage"], default=None)
    witness = any(m["coverage"] >= .95 and m["purity"] >= .95 for m in typed)
    negative_proven = exhaustive or (bool(explanations) and explanations[-1]["coverage"] < .95)
    adequate = True if witness else (False if negative_proven else None)
    fragments = sum(m["coverage"] >= .05 for m in explanations)
    count_exact = exhaustive or (bool(explanations) and explanations[-1]["coverage"] < .05)
    duplicate_count = sum(m["coverage"] >= .95 for m in typed)
    return {
        "stage": stage, "ownership": ownership, "gt_points": gt_points,
        "best_same_type": best, "best_any_type": best_any,
        "adequate_same_type_support": adequate,
        "exclusive_fragment_count": fragments if ownership == "exclusive" else None,
        "fragment_count_kind": ("exact" if count_exact else "lower_bound") if ownership == "exclusive" else "not_applicable",
        "potential_explanation_count": len(explanations) if ownership == "potential" else None,
        "high_coverage_same_type_explanations": duplicate_count,
        "enumeration": "exhaustive" if exhaustive else "top8_by_coverage",
        "explanations": explanations, "evidence": evidence,
    }


def trace_events(stages):
    """Observe state changes; never equate first observation with causal onset."""
    events = []
    previous = {}
    first_failure = None
    for state in stages:
        adequate = state["adequate_same_type_support"]
        if adequate is False and first_failure is None:
            first_failure = state["stage"]
        ownership = state["ownership"]
        old = previous.get(ownership)
        if old:
            before, after = old["best_same_type"], state["best_same_type"]
            if before is not None and after is not None:
                events.append({"kind": "best_support_delta", "from": old["stage"],
                               "to": state["stage"], "ownership": ownership,
                               "coverage_delta": after["coverage"] - before["coverage"],
                               "identity_continuity": "unknown; best model may change"})
            if old["adequate_same_type_support"] is not None and adequate is not None:
                if old["adequate_same_type_support"] != adequate:
                    events.append({"kind": "recovery" if adequate else "failure_or_refailure",
                                   "from": old["stage"], "to": state["stage"],
                                   "ownership": ownership})
        if ownership == "exclusive" and adequate is False:
            potential = previous.get("potential")
            if potential and potential["adequate_same_type_support"] is True:
                events.append({"kind": "potential_witness_then_exclusive_failure",
                               "from": potential["stage"], "to": state["stage"],
                               "ownership": "cross_semantics",
                               "cause": "unknown; competition/retirement and intervening changes require logs"})
        previous[ownership] = state
    return first_failure, events


def make_record(cohort, scene, seed, config_id, face, stages, source):
    first, events = trace_events(stages)
    first_state = next((s for s in stages if s["stage"] == first), None)
    observed_class = None
    if first_state:
        best = first_state["best_same_type"]
        deficits = []
        if best is None:
            deficits.append("no_same_type_explanation_at_recorded_stage")
        else:
            if best["coverage"] < .95:
                deficits.append("coverage_below_95pct")
            if best["purity"] < .95:
                deficits.append("purity_below_95pct")
        observed_class = first_state["ownership"] + ":" + "+".join(deficits)
    return {
        "cohort": cohort, "scene": scene, "seed": seed, "config_id": config_id,
        "gt": face["gt"], "gt_type": face["type"], "gt_points": face["gt_points"],
        "source_commit": None, "effective_config_sha256": None,
        "first_observed_failure_stage": first,
        "first_observed_failure_class": observed_class,
        "first_causal_failure_stage": None,
        "causal_status": "unknown; first observed deficit is not causal onset",
        "secondary_reasons": [], "events": events, "stages": stages,
        "official_final": face, "type_conversion": None, "wrong_merge": None,
        "duplicate_competition": None, "candidate_lifecycle": [],
        "provenance": source,
        "missing_evidence": ["unique lineage/parameter-version IDs", "per-point competition cost ledger"],
    }


def history(root):
    base = root / "docs/artifacts/surface_refine_v8"
    diagnoses = read_json(base / "diagnosis_attribution.json.gz")
    candidate = read_json(base / "candidate_attribution.json.gz")
    focuses = read_json(base / "stage_attribution.json.gz")["stages"]
    # Diagnoses were prepared from v6 all_faces, not from the later r2 focus run.
    old_faces = read_json(root / "docs/artifacts/surface_refine_v6/all_faces.json.gz")
    old_index = {(r["sample"], r["seed"], r["gt"]): r for r in old_faces if r["method"] == "lm"}
    focus_faces = read_json(base / "r2_focus_report_faces.json.gz")
    focus_index = {(r["sample"], r["seed"], r["method"], r["gt"]): r for r in focus_faces}
    candidates = {(r["sample"], r["seed"], r["gt"]): r for r in candidate}
    records = []
    for row in diagnoses:
        name = scene_name(row["sample"])
        key = name, row["seed"], row["gt"]
        face = old_index[key]
        record = make_record("historical_v8_diagnosis_from_v6_lm", name, row["seed"], "lm", face, [],
                             {"file": "docs/artifacts/surface_refine_v8/diagnosis_attribution.json.gz",
                              "scope": "historical, pre-correctness; support refits are offline experiments"})
        record["secondary_reasons"] = row["offline_reasons"]
        record["support_refit_populations"] = row["populations"]
        record["candidate_lifecycle"] = candidates[key]["stages"]
        record["first_observed_failure_stage"] = "final"
        record["first_observed_failure_class"] = "official_final_incomplete; earlier_cause_unknown"
        record["missing_evidence"] += ["exhaustive pre-pilot history", "full per-stage labels for this cohort"]
        # The candidate support can establish contamination at the accepted pool.
        # Its absence cannot establish generation failure. Do not turn offline
        # fits on three different supports into actual pipeline snapshots.
        records.append(record)
    for run in focuses:
        final_faces = run["stages"]["final"]["faces"]
        for final_face in final_faces:
            key = run["sample"], run["seed"], run["method"], final_face["gt"]
            face = focus_index[key]
            states = []
            for name in ORDER:
                if name not in run["stages"]:
                    continue
                stage = run["stages"][name]
                archived_face = next(f for f in stage["faces"] if f["gt"] == face["gt"])
                models = [{**m, **metrics(m["coverage"], m["purity"])} for m in archived_face["explanations"]]
                ownership = "exclusive" if stage["ownership"] == "exclusive labels" else "potential"
                states.append(snapshot(name, ownership, models, face["type"],
                                       "docs/artifacts/surface_refine_v8/stage_attribution.json.gz",
                                       exhaustive=len(models) < 8, gt_points=face["gt_points"]))
            record = make_record("historical_v8_r2_focus", run["sample"], run["seed"], run["method"], face, states,
                                 {"file": "docs/artifacts/surface_refine_v8/stage_attribution.json.gz",
                                  "scope": "historical focus; lm/joint/types are distinct configurations"})
            records.append(record)
    summary = {
        "historical_failure_occurrences": len(diagnoses),
        "historical_distinct_scene_gt_faces": len({(scene_name(r["sample"]), r["gt"]) for r in diagnoses}),
        "failure_types": dict(collections.Counter(r["type"] for r in diagnoses)),
        "historical_reason_counts_nonexclusive": dict(collections.Counter(reason for r in diagnoses for reason in r["offline_reasons"])),
        "focus_run_cases": len(focuses), "focus_face_run_records": len(records) - len(diagnoses),
        "focus_distinct_scene_gt_faces": len({(r["sample"], f["gt"]) for r in focuses for f in r["stages"]["final"]["faces"]}),
        "current_fixed_version_formal_attribution": "outside historical scope; use separate completed-producer formal archive",
    }
    return records, summary


def inventory(root):
    """Small committed archives only; never scan live results or build folders."""
    entries = []
    for version in range(4, 9):
        folder = root / f"docs/artifacts/surface_refine_v{version}"
        manifest = next((folder / n for n in ["sha256.json", "artifact_sha256.json"] if (folder / n).exists()), None)
        expected = read_json(manifest) if manifest else {}
        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(folder).as_posix()
            entry = {"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size, "sha256": sha(path)}
            if rel in expected and isinstance(expected[rel], str):
                entry["archived_sha256_match"] = entry["sha256"] == expected[rel]
                if not entry["archived_sha256_match"] and path.suffix in {".py", ".md", ".log", ".json"}:
                    entry["lf_normalized_sha256_match"] = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == expected[rel]
            if path.suffix == ".zip":
                with zipfile.ZipFile(path) as archive:
                    entry["zip_crc_error"] = archive.testzip()
                    entry["members"] = archive.namelist()
            entries.append(entry)
    return entries


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json_text(row[k]) if isinstance(row.get(k), (dict, list)) else row.get(k) for k in fields})


def write_report(output, records, summary):
    output.mkdir(parents=True, exist_ok=True)
    summary = {**summary, "records": len(records),
               "first_observed_failure_counts": dict(collections.Counter(str(r["first_observed_failure_stage"]) for r in records)),
               "causal_unknown_records": sum(r["first_causal_failure_stage"] is None for r in records),
               "event_counts": dict(collections.Counter(e["kind"] for r in records for e in r["events"]))}
    groups = collections.defaultdict(list)
    comparisons = collections.defaultdict(dict)
    for record in records:
        groups[(record["cohort"], record["config_id"], record["seed"])].append(record)
        provenance = record["provenance"]
        group = provenance.get("comparison_group")
        role = provenance.get("role")
        if group and role in {"baseline", "current_fixed"}:
            key = group, record["scene"], record["seed"], record["gt"]
            if role in comparisons[key]:
                raise ValueError("Comparison group has multiple runs for the same role")
            comparisons[key][role] = record
    summary["by_cohort_config_seed"] = [
        {"cohort": key[0], "config_id": key[1], "seed": key[2], "face_records": len(values),
         "primary_large_face_records": sum(r["official_final"].get("primary_large_face", r["gt_points"] >= 50000) for r in values),
         "complete": sum(r["official_final"]["complete"] for r in values),
         "incomplete": sum(not r["official_final"]["complete"] for r in values)}
        for key, values in sorted(groups.items())]
    pairs = []
    for key, roles in sorted(comparisons.items()):
        if set(roles) != {"baseline", "current_fixed"}:
            pairs.append({"comparison_group": key[0], "scene": key[1], "seed": key[2], "gt": key[3], "status": "missing_pair"})
            continue
        before, after = (roles[role]["official_final"] for role in ["baseline", "current_fixed"])
        if roles["baseline"]["gt_points"] != roles["current_fixed"]["gt_points"]:
            raise ValueError("Comparison GT support counts differ")
        for field in ["gt_labels_sha256", "gt_primitives_sha256", "parameter_units"]:
            a = roles["baseline"]["provenance"].get(field)
            b = roles["current_fixed"]["provenance"].get(field)
            if a is not None and b is not None and a != b:
                raise ValueError("Comparison ground truth fingerprints or parameter units differ")
        pairs.append({"comparison_group": key[0], "scene": key[1], "seed": key[2], "gt": key[3], "status": "paired",
                      "primary_large_face": after.get("primary_large_face"),
                      "gained_complete": after["complete"] and not before["complete"],
                      "lost_complete": before["complete"] and not after["complete"],
                      "coverage_delta": after["coverage"] - before["coverage"],
                      "purity_delta": after["purity"] - before["purity"],
                      "fragments_delta": after["substantial_prediction_fragments"] - before["substantial_prediction_fragments"],
                      "parameter_error_before": before.get("parameter_error"), "parameter_error_after": after.get("parameter_error")})
    summary["explicitly_paired_faces"] = sum(r["status"] == "paired" for r in pairs)
    payload = {"schema_version": "round03/1", "records": records, "summary": summary}
    with (output / "normalized_attribution.json.gz").open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as stream:
            stream.write(json_text(payload).encode("utf-8"))
    write_text(output / "summary.json", json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    flat = []
    stages = []
    for record in records:
        final = record["official_final"]
        flat.append({**record, "final_coverage": final["coverage"], "final_purity": final["purity"],
                     "final_iou": final["iou"], "final_complete": final["complete"],
                     "final_fragments": final["substantial_prediction_fragments"],
                     "final_rmse": final.get("visible_support_rmse"), "final_parameter_error": final.get("parameter_error"),
                     "actual_metrics_semantics": "official Hungarian match; see stages for best same-type models"})
        for state in record["stages"] + record.get("candidate_snapshots", []):
            best = state["best_same_type"] or {}
            stages.append({**{k: record[k] for k in ["cohort", "scene", "seed", "config_id", "gt", "gt_type", "gt_points"]},
                           **state, "best_model_id": best.get("audit_id"),
                           "potential_coverage": best.get("coverage") if state["ownership"] == "potential" else None,
                           "exclusive_coverage": best.get("coverage") if state["ownership"] == "exclusive" else None,
                           "purity": best.get("purity"), "iou": best.get("iou"),
                           "geometry_rmse": best.get("geometry_rmse"), "parameter_error": best.get("parameter_error")})
    write_csv(output / "failure_attribution.csv", flat, ["cohort", "scene", "gt", "gt_type", "gt_points", "seed", "config_id", "source_commit", "effective_config_sha256", "first_observed_failure_stage", "first_observed_failure_class", "first_causal_failure_stage", "causal_status", "final_coverage", "final_purity", "final_iou", "final_complete", "final_fragments", "final_rmse", "final_parameter_error", "type_conversion", "wrong_merge", "duplicate_competition", "secondary_reasons", "events", "candidate_lifecycle", "missing_evidence", "provenance", "actual_metrics_semantics"])
    write_csv(output / "stage_metrics.csv", stages, ["cohort", "scene", "gt", "gt_type", "gt_points", "seed", "config_id", "stage", "ownership", "best_model_id", "potential_coverage", "exclusive_coverage", "purity", "iou", "exclusive_fragment_count", "fragment_count_kind", "potential_explanation_count", "high_coverage_same_type_explanations", "adequate_same_type_support", "geometry_rmse", "parameter_error", "enumeration", "evidence"])
    write_csv(output / "paired_faces.csv", pairs, ["comparison_group", "scene", "seed", "gt", "status", "primary_large_face", "gained_complete", "lost_complete", "coverage_delta", "purity_delta", "fragments_delta", "parameter_error_before", "parameter_error_after"])
    historical = all(r["cohort"].startswith("historical_") for r in records)
    report = ["# 离线逐面归因报告\n\n",
              "历史前置证据；当前修复版正式结果单独接入，不与历史分母混合。\n\n" if historical else "显式完成并封存的生产输出离线评价；源码/程序对应关系仍以生产方指纹核对。\n\n",
              "首次观察到不足不等于唯一因果起点；未知保持null。潜在解释不是排他碎片，污染不是已证明的合并操作。\n\n",
              "| cohort | config | seed | 面记录 | 完整 | 不完整 |\n|---|---|---:|---:|---:|---:|\n"]
    for group in summary["by_cohort_config_seed"]:
        report.append(f"| {group['cohort']} | {group['config_id']} | {group['seed']} | {group['face_records']} | {group['complete']} | {group['incomplete']} |\n")
    report += ["\n下表列实际最终不完整的记录；未先筛大面，主大面标识和所有记录见CSV/JSON。不同cohort不得相加当独立失败数。\n\n",
               "| cohort/config | scene/GT | seed | 覆盖 | 纯度 | 排他碎片 | 最早观察不足 |\n|---|---|---:|---:|---:|---:|---|\n"]
    for r in records:
        face = r["official_final"]
        if not face["complete"]:
            report.append(f"| {r['cohort']}/{r['config_id']} | {r['scene']}/{r['gt']} | {r['seed']} | {face['coverage']:.4%} | {face['purity']:.4%} | {face['substantial_prediction_fragments']} | {r['first_observed_failure_stage'] or 'unknown'} |\n")
    report.append("\n细节、恢复/再失效、候选来源/拒绝、RMSE/参数误差和缺失证据：`normalized_attribution.json.gz`、`stage_metrics.csv`、`failure_attribution.csv`。显式前后配对：`paired_faces.csv`。\n")
    write_text(output / "attribution_report.md", "".join(report))
    return summary


def resolve(base, value):
    path = Path(value)
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def verify_seal(manifest):
    if manifest.get("schema_version") != "round03-sealed/1" or not manifest.get("producer_finished"):
        raise ValueError("A completed, sealed manifest is required; never consume running experiments")
    for item in manifest["files"]:
        path = Path(item["path"])
        if path.stat().st_size != item["bytes"] or sha(path) != item["sha256"]:
            raise ValueError(f"Sealed input changed: {path}")
    sealed = {r["path"] for r in manifest["files"]}
    if not manifest.get("runs"):
        raise ValueError("Empty sealed run list")
    for run in manifest["runs"]:
        if run.get("status") != "complete":
            raise ValueError("Sealed run is not complete")
        if not re.fullmatch(r"[0-9a-f]{40}", run.get("source_commit", "")):
            raise ValueError("Invalid source commit in sealed run")
        if run.get("role") == "current_fixed" and run["source_commit"] != FIXED_COMMIT:
            raise ValueError("Incorrect current_fixed source commit")
        if not set(run["sealed_files"]).issubset(sealed):
            raise ValueError("Run references unsealed inputs")
        required = {run["run_file"], run["prefix"] + "_primitives.json"}
        required.update(str(Path(run["sample"]) / n) for n in ["metadata.json", "gt_labels.csv", "gt_primitives.json"])
        required.update(run["stage_files"])
        labels = run["prefix"] + "_labels.csv"
        required.add(labels if labels in run["sealed_files"] else run.get("labels_npz", "missing labels"))
        if not required.issubset(set(run["sealed_files"])):
            raise ValueError("Required native inputs are not sealed")


def seal(plan_path, destination):
    plan = read_json(plan_path)
    if plan.get("producer_finished") is not True or not plan.get("runs"):
        raise ValueError("Set producer_finished=true only after the producer has finished; runs must be nonempty")
    consumed = set()
    runs = []
    for run in plan["runs"]:
        if run.get("status") != "complete":
            raise ValueError("Every run must be explicitly marked complete")
        if not re.fullmatch(r"[0-9a-f]{40}", run.get("source_commit", "")):
            raise ValueError("Every run needs an exact source_commit; do not infer it from directory names")
        if run.get("role") == "current_fixed" and run["source_commit"] != FIXED_COMMIT:
            raise ValueError("Current fixed role must refer to the requested correctness commit")
        r = dict(run)
        for key in ["sample", "prefix", "run_file", "labels_npz"]:
            if key in r:
                r[key] = str(resolve(plan_path.parent, r[key]))
        if not Path(r["run_file"]).is_file():
            raise ValueError("Missing completion run_file")
        prefix = Path(r["prefix"])
        for protected in [Path(r["sample"]), prefix.parent]:
            if destination.resolve().is_relative_to(protected):
                raise ValueError("Seal destination must be outside producer and sample directories")
        paths = [Path(r["run_file"]), Path(str(prefix) + "_primitives.json")]
        sample = Path(r["sample"])
        paths += [sample / name for name in ["gt_labels.csv", "gt_primitives.json", "metadata.json"]]
        labels = Path(str(prefix) + "_labels.csv")
        if labels.exists():
            paths.append(labels)
        elif "labels_npz" in r:
            paths.append(Path(r["labels_npz"]))
        else:
            raise ValueError("Need native labels CSV or labels_npz from the completed producer")
        # Only native trace names belonging to this exact prefix, no shadow
        # branches or side outputs. Full stage files, not top-k summaries.
        r["stage_files"] = []
        for path in sorted(prefix.parent.glob(prefix.name + "_stage_*.json")):
            stage = path.name[len(prefix.name + "_stage_"):-5]
            if stage not in ORDER and not re.fullmatch(r"joint_\d+", stage):
                continue
            files = [path]
            for extension in [".labels.bin", ".supports.bin"]:
                p = path.with_suffix(extension)
                if p.exists():
                    files.append(p)
            if len(files) == 1:
                raise ValueError(f"Trace has no support or labels: {path}")
            r["stage_files"].append(str(path))
            paths += files
        r["sealed_files"] = sorted(str(p.resolve()) for p in paths)
        consumed.update(r["sealed_files"])
        runs.append(r)
    manifest = {"schema_version": "round03-sealed/1", "producer_finished": True, "runs": runs,
                "provenance_limit": "source commit declared by producer; output hashes alone do not prove binary/source correspondence",
                "files": [{"path": p, "bytes": Path(p).stat().st_size, "sha256": sha(p)} for p in sorted(consumed)]}
    if str(destination.resolve()) in consumed:
        raise ValueError("Manifest must not overwrite an input")
    destination.parent.mkdir(parents=True, exist_ok=True)
    write_text(destination, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest


def strategy_matrix(input_path, output, markdown):
    rows = read_json(input_path)
    if [r["strategy"] for r in rows] != list("ABCDEFGHI"):
        raise ValueError("Strategy matrix must retain all A-I entries in order")
    fields = ["strategy", "topic", "confirmed_problems", "source_locations", "trigger_conditions",
              "historical_experiments_and_negative_results", "existing_mechanisms", "unresolved_questions",
              "evidence_strength", "independent_experiment", "controls_and_acceptance", "interactions",
              "evidence_files", "requires_round02"]
    if any(set(fields) - r.keys() for r in rows):
        raise ValueError("Incomplete strategy evidence row")
    output.parent.mkdir(parents=True, exist_ok=True)
    write_csv(output, rows, fields)
    labels = ["策略", "主题", "已确认问题", "对应源码", "触发条件", "历史实验及负结果", "已有机制",
              "尚未解决", "证据强度", "推荐独立实验", "控制与验收", "潜在交互", "证据文件", "第02轮接入及剩余缺口"]
    parts = ["# 第03轮：A～I策略问题与证据矩阵\n",
             "静态审计基线：`0f64efe4803278e8bec1e8a68d5df2bb59ce2a21`。日期：2026-12-02。\n",
             "本轮只建立研究问题与独立实验，不修改算法，也不恢复负实验开关。证据不足的策略仍保留。\n",
             "强证据只覆盖明示反例/范围，不自动推广至当前修复版本。每项实验须先冻结输入、配置、预算、评价口径；单变量验证后才讨论交互。\n",
             "唯一编辑源为 `docs/artifacts/round03/strategy_evidence.json`；CSV与本文件由离线工具matrix命令生成。\n"]
    for row in rows:
        parts.append(f"\n## {row['strategy']}：{row['topic']}\n")
        for key, label in zip(fields[2:], labels[2:]):
            value = row[key]
            if isinstance(value, list):
                value = "；".join(value)
            parts.append(f"\n**{label}**：{value}\n")
    markdown.parent.mkdir(parents=True, exist_ok=True)
    write_text(markdown, "".join(parts))
    return {"strategies": len(rows), "coverage": "A-I"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("history")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("seal")
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("outputs")
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("matrix")
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--markdown", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "history":
        # No writes to any historical or production directory.
        for version in range(4, 9):
            protected = (args.root / f"docs/artifacts/surface_refine_v{version}").resolve()
            if args.output.resolve().is_relative_to(protected) or protected.is_relative_to(args.output.resolve()):
                parser.error("Use a separate round03 output directory")
        records, summary = history(args.root)
        files = inventory(args.root)
        summary["archive_hash_mismatches"] = [r["path"] for r in files if r.get("archived_sha256_match") is False]
        summary["archive_lf_only_mismatches"] = [r["path"] for r in files if r.get("lf_normalized_sha256_match")]
        summary["archive_zip_crc_errors"] = [r["path"] for r in files if r.get("zip_crc_error")]
        result = write_report(args.output, records, summary)
        write_text(args.output / "historical_inventory.json", json.dumps(files, ensure_ascii=False, indent=2) + "\n")
        print(json_text(result))
    elif args.mode == "seal":
        result = seal(args.plan.resolve(), args.output)
        print(json_text({"runs": len(result["runs"]), "sealed_files": len(result["files"])}))
    elif args.mode == "matrix":
        print(json_text(strategy_matrix(args.input, args.output, args.markdown)))
    else:
        from round03_native_outputs import outputs
        manifest = read_json(args.manifest)
        verify_seal(manifest)
        records = outputs(manifest, args.output)
        # Check again before publishing to catch accidental source changes.
        verify_seal(manifest)
        print(json_text(write_report(args.output, records, {"source": str(args.manifest.resolve()), "manifest_sha256": sha(args.manifest), "formal_scope": "completed producer outputs; missing stages remain unknown"})))


if __name__ == "__main__":
    main()
