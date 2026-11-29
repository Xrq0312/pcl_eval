"""Native dependency smoke test for the ABC STEP dataset builder.

Creates a temporary 100 x 80 x 50 mm STEP box and exercises the complete
catalog -> render -> file contract -> validation path at 64 x 48 pixels.
No ABC data or persistent output is required.
"""

from __future__ import annotations

import tempfile
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from abc_dataset_builder.catalog import build_catalog
from abc_dataset_builder.config import load_config
from abc_dataset_builder.render import generate_dataset
from abc_dataset_builder.util import iter_jsonl, write_json
from abc_dataset_builder.validate import validate_dataset


def write_box_step(path: Path) -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    shape = BRepPrimAPI_MakeBox(100.0, 80.0, 50.0).Shape()
    writer = STEPControl_Writer()
    if writer.Transfer(shape, STEPControl_AsIs) != IFSelect_RetDone:
        raise RuntimeError("failed to transfer synthetic box to STEP")
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise RuntimeError("failed to write synthetic STEP box")


def main() -> None:
    config = load_config(None)
    config["camera"]["pilot_width"] = 64
    config["camera"]["pilot_height"] = 48
    config["camera"]["candidate_views"] = 6
    config["render"]["tile_width"] = 32
    config["render"]["tile_height"] = 32
    with tempfile.TemporaryDirectory(prefix="abc_builder_smoke_") as directory:
        root = Path(directory)
        step_root = root / "step"
        step_root.mkdir()
        write_box_step(step_root / "box.step")
        catalog_path = root / "catalog.jsonl"
        catalog_summary = build_catalog(step_root, catalog_path, config)
        asset = next(iter_jsonl(catalog_path))
        if asset["candidate_pool"] != "regular":
            raise AssertionError(f"synthetic STEP box was not accepted: {asset}")
        manifest = {
            "schema_version": 1,
            "dataset_id": "abc_geometry_smoke",
            "seed": 7,
            "split": "evaluation",
            "catalog": str(catalog_path),
            "scene_count": 1,
            "render_count": 1,
            "scenes": [
                {
                    "scene_id": "scene_000001",
                    "scene_index": 1,
                    "seed": 7,
                    "difficulty": "simple",
                    "layout": "single",
                    "camera_hint": [1.0, 1.0, 0.7],
                    "resolutions": [[64, 48]],
                    "objects": [
                        {
                            "object_id": 1,
                            "asset_id": asset["asset_id"],
                            "source_model_id": asset["source_model_id"],
                            "source_step": asset["source_step"],
                            "source_sha256": asset["source_sha256"],
                            "solid_index": asset["solid_index"],
                            "face_count": asset["face_count"],
                            "first_instance_id": 1,
                            "world_from_cad": np.eye(4).tolist(),
                        }
                    ],
                }
            ],
        }
        manifest_path = root / "manifest.json"
        write_json(manifest_path, manifest)
        config["paths"]["output"] = str(root / "scenes")
        generation = generate_dataset(manifest_path, config)
        if generation["failed_scenes"]:
            raise AssertionError(generation)
        validation = validate_dataset(config["paths"]["output"], config)
        if not validation["valid"]:
            raise AssertionError(validation)
        print(
            {
                "catalog": catalog_summary,
                "generation": generation,
                "validation": {
                    "renders": validation["render_count"],
                    "passed": validation["passed"],
                },
            }
        )


if __name__ == "__main__":
    main()
