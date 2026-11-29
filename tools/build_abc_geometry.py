"""Plan, generate, validate and inventory an ABC geometry dataset locally."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time
import traceback
import faulthandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
for variable in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(variable, "4")

from abc_dataset_builder.config import load_config
from abc_dataset_builder.render import generate_dataset
from abc_dataset_builder.scene import plan_scenes
from abc_dataset_builder.validate import validate_dataset
from abc_dataset_builder.report import build_report
from abc_dataset_builder.util import read_json, sha256_file, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--debug-stalls", action="store_true",
                        help="dump Python stacks every 120 seconds for native dependency diagnostics")
    args = parser.parse_args()
    config = load_config(args.config)
    args.log.parent.mkdir(parents=True, exist_ok=True)
    with args.log.open("a", encoding="utf-8", buffering=1) as log:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            started = time.perf_counter()
            if args.debug_stalls:
                faulthandler.dump_traceback_later(120, repeat=True, file=log)
            try:
                manifest_path = Path(config["paths"]["manifest"])
                identity_files = [args.config, *sorted(Path("abc_dataset_builder").glob("*.py"))]
                fingerprint = {
                    "python": sys.version, "config": config,
                    "thread_environment": {key: os.environ.get(key) for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")},
                    "files": {str(path): sha256_file(path) for path in identity_files},
                    "catalog_sha256": sha256_file(config["paths"]["catalog"]),
                }
                write_json(args.log.parent / "build_fingerprint.json", fingerprint)
                if not manifest_path.exists():
                    print("PLANNING", flush=True)
                    plan_scenes(config["paths"]["catalog"], manifest_path, config)
                else:
                    manifest = read_json(manifest_path)
                    if manifest["dataset_id"] != config["dataset"]["id"] or manifest["quality_policy"] != config["quality"] or manifest["camera_policy"] != config["camera"]:
                        raise RuntimeError("existing manifest has different dataset/camera/quality policies")
                    print("USING FROZEN MANIFEST", flush=True)
                if args.plan_only:
                    return
                print("GENERATING", flush=True)
                generated = generate_dataset(manifest_path, config)
                if generated["failed_scenes"]:
                    raise RuntimeError(json.dumps(generated["failed_scenes"]))
                print("VALIDATING", flush=True)
                validation = validate_dataset(config["paths"]["output"], config)
                if not validation["valid"]:
                    raise RuntimeError(json.dumps(validation["failures"]))
                print("REPORTING", flush=True)
                report = build_report(config["paths"]["output"], config["paths"]["report"], True, config=config)
                if not report["protocol_passed"]:
                    raise RuntimeError("protocol failed: " + json.dumps(report["protocol_checks"]))
                print("COMPLETE " + json.dumps({"elapsed_seconds": time.perf_counter() - started,
                                                "scenes": report["base_scene_count"], "renders": report["render_count"]}), flush=True)
            except Exception:
                traceback.print_exc()
                raise SystemExit(1)
            finally:
                if args.debug_stalls:
                    faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    main()
