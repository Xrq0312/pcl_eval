"""STEP inventory and candidate selection metadata."""

from __future__ import annotations

import time
from pathlib import Path

from .occ import inspect_solid, read_step_solids
from .util import sha256_file, write_json, write_jsonl


def discover_step_files(root: str | Path) -> list[Path]:
    base = Path(root)
    files = (
        list(base.rglob("*.step"))
        + list(base.rglob("*.stp"))
        + list(base.rglob("*.STEP"))
        + list(base.rglob("*.STP"))
    )
    return sorted(set(files), key=lambda item: item.as_posix())


def classify_candidate(row: dict, config: dict) -> str | None:
    rules = config["catalog"]
    face_count = int(row["face_count"])
    dimensions = row["dimensions_m"]
    if not row["valid_brep"] or row["volume_m3"] <= 0:
        return None
    if face_count < rules["min_faces"] or face_count > rules["complex_max_faces"]:
        return None
    if min(dimensions) < rules["min_dimension_m"] or max(dimensions) > rules["max_dimension_m"]:
        return None
    if sum(row["surface_counts"][kind] for kind in ("plane", "sphere", "cylinder")) == 0:
        return None
    if (
        face_count <= rules["preferred_max_faces"]
        and row["regular_area_fraction"] >= rules["min_regular_area_fraction"]
    ):
        return "regular"
    return "complex"


def build_catalog(step_root: str | Path, output: str | Path, config: dict, limit: int = 0) -> dict:
    files = discover_step_files(step_root)
    if limit > 0:
        files = files[:limit]
    if not files:
        raise RuntimeError(f"no STEP files found under {step_root}")
    started = time.perf_counter()
    rows: list[dict] = []
    failures: list[dict] = []
    skipped_sources: list[dict] = []
    root = Path(step_root).resolve()
    for file_index, path in enumerate(files, 1):
        source_bytes = path.stat().st_size
        max_source_bytes = int(config["catalog"].get("max_source_bytes", 0))
        if max_source_bytes > 0 and source_bytes > max_source_bytes:
            skipped_sources.append(
                {
                    "source_step": str(path),
                    "reason": "source_file_too_large",
                    "source_bytes": source_bytes,
                    "max_source_bytes": max_source_bytes,
                }
            )
            if file_index % 25 == 0 or file_index == len(files):
                print(f"[{file_index}/{len(files)}] {path.name}: SKIP {source_bytes} bytes")
            continue
        try:
            digest = sha256_file(path)
            solids = read_step_solids(path)
            for solid_index, solid in enumerate(solids, 1):
                details = inspect_solid(solid, solid_index)
                row = {
                    "asset_id": f"{path.stem}_s{solid_index:03d}",
                    "source_model_id": path.stem,
                    "source_step": path.resolve().relative_to(root).as_posix(),
                    "source_sha256": digest,
                    "solid_count_in_source": len(solids),
                    "source_unit": "STEP-declared",
                    "working_unit": "meter",
                    **details,
                }
                row["candidate_pool"] = classify_candidate(row, config)
                rows.append(row)
            if file_index % 25 == 0 or file_index == len(files):
                print(f"[{file_index}/{len(files)}] {path.name}: {len(solids)} solids")
        except Exception as error:  # continue inventorying malformed upstream files
            failures.append({"source_step": str(path), "error": f"{type(error).__name__}: {error}"})
            print(f"[{file_index}/{len(files)}] {path.name}: ERROR {error}")
    write_jsonl(output, rows)
    summary = {
        "schema_version": 1,
        "step_root": str(root),
        "step_files": len(files),
        "solid_assets": len(rows),
        "regular_candidates": sum(row["candidate_pool"] == "regular" for row in rows),
        "complex_candidates": sum(row["candidate_pool"] == "complex" for row in rows),
        "skipped_sources": skipped_sources,
        "failures": failures,
        "elapsed_seconds": time.perf_counter() - started,
    }
    write_json(Path(output).with_suffix(".summary.json"), summary)
    return summary
