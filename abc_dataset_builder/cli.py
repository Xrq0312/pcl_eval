"""Command-line interface for the complete ABC geometry dataset workflow."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np

from .catalog import build_catalog
from .config import load_config
from .download import download_bootstrap_mirror, download_chunk
from .io import write_binary_pcd_from_depth
from .noise import generate_noise
from .render import generate_dataset
from .report import build_report, build_visibility_comparison
from .scene import plan_scenes
from .util import read_json
from .validate import discover_renders, validate_dataset


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m abc_dataset_builder",
        description="Build an ordered-depth and point-cloud primitive benchmark from ABC STEP files.",
    )
    parser.add_argument("--config", default="configs/abc_dataset.yaml")
    subparsers = parser.add_subparsers(dest="command", required=True)

    download = subparsers.add_parser("download", help="download and verify one official ABC STEP chunk")
    download.add_argument("--chunk", type=int)
    download.add_argument("--accept-abc-terms", action="store_true")
    download.add_argument("--no-extract", action="store_true")
    download.add_argument("--backend", choices=("auto", "curl", "urllib"), default="auto")

    bootstrap = subparsers.add_parser(
        "download-bootstrap", help="download the first 1000 ABC STEP files from a labeled bootstrap mirror"
    )
    bootstrap.add_argument("--accept-abc-terms", action="store_true")
    bootstrap.add_argument("--limit", type=int, default=1000)
    bootstrap.add_argument("--workers", type=int, default=8)
    bootstrap.add_argument(
        "--skip-missing-over-mib",
        type=float,
        default=0.0,
        help="record and skip only still-missing mirror files larger than this compressed size",
    )

    catalog = subparsers.add_parser("catalog", help="inspect STEP solids and build the model catalog")
    catalog.add_argument("--step-root")
    catalog.add_argument("--output")
    catalog.add_argument("--limit", type=int, default=0)

    plan = subparsers.add_parser("plan", help="write the deterministic 100-scene manifest")
    plan.add_argument("--catalog")
    plan.add_argument("--output")

    preflight = subparsers.add_parser("preflight", help="estimate output storage before rendering")
    preflight.add_argument("--output")

    generate = subparsers.add_parser("generate", help="render scenes from the frozen manifest")
    generate.add_argument("--manifest")
    generate.add_argument("--scene", action="append", help="only generate this scene ID; repeatable")

    validate = subparsers.add_parser("validate", help="validate one render or a dataset tree")
    validate.add_argument("--root")

    report = subparsers.add_parser("report", help="build CSV/JSON/Markdown statistics")
    report.add_argument("--root")
    report.add_argument("--output")
    report.add_argument("--hashes", action="store_true", help="SHA-256 every generated file")

    compare = subparsers.add_parser("compare-visibility", help="compare v1/v2 visibility and previews")
    compare.add_argument("--baseline", required=True)
    compare.add_argument("--candidate", required=True)
    compare.add_argument("--output", required=True)

    noise = subparsers.add_parser("noise", help="derive a deterministic noisy version")
    noise.add_argument("--root", required=True, help="one render directory or a dataset tree")
    noise.add_argument("--preset", choices=("light", "medium", "heavy"), required=True)
    noise.add_argument("--seed", type=int)

    pcd = subparsers.add_parser("export-pcd", help="export binary XYZ PCD alongside existing renders")
    pcd.add_argument("--root", required=True)
    return parser


def _preflight(output: Path, config: dict) -> dict:
    # Conservative bytes/pixel: five images, XYZ PLY, four point-label arrays,
    # temporary buffers and previews. Actual occupancy normally makes this lower.
    resolutions = config["dataset"]["resolutions"]
    base, medium, high = resolutions["base"], resolutions["medium"], resolutions["high"]
    pixels = 100 * base[0] * base[1] + 50 * medium[0] * medium[1] + 20 * high[0] * high[1]
    estimated = int(pixels * 34 * 1.15)
    output.parent.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(output.parent)
    return {
        "render_samples": 170,
        "total_pixels": pixels,
        "estimated_bytes": estimated,
        "estimated_gib": estimated / (1024 ** 3),
        "free_bytes": usage.free,
        "free_gib": usage.free / (1024 ** 3),
        "enough_free_space": usage.free >= estimated,
        "note": "estimate assumes all pixels are valid and includes 15% working-space margin",
    }


def main(argv=None) -> None:
    args = _parser().parse_args(argv)
    config = load_config(args.config)
    paths = config["paths"]
    if args.command == "download":
        result = download_chunk(
            paths["upstream"],
            chunk=config["download"]["chunk"] if args.chunk is None else args.chunk,
            version=config["download"]["version"],
            accept_terms=args.accept_abc_terms,
            extract=not args.no_extract,
            backend=args.backend,
        )
    elif args.command == "download-bootstrap":
        result = download_bootstrap_mirror(
            paths["upstream"],
            accept_terms=args.accept_abc_terms,
            limit=args.limit,
            workers=args.workers,
            skip_missing_over_mib=args.skip_missing_over_mib,
        )
    elif args.command == "catalog":
        result = build_catalog(
            args.step_root or paths["upstream"], args.output or paths["catalog"], config, args.limit
        )
    elif args.command == "plan":
        result = plan_scenes(args.catalog or paths["catalog"], args.output or paths["manifest"], config)
    elif args.command == "preflight":
        result = _preflight(Path(args.output or paths["output"]), config)
        if not result["enough_free_space"]:
            print("ERROR: estimated output does not fit on the destination volume", file=sys.stderr)
    elif args.command == "generate":
        result = generate_dataset(args.manifest or paths["manifest"], config, scene_ids=set(args.scene or []))
        if result["failed_scenes"]:
            print(json.dumps(result, indent=2), file=sys.stderr)
            raise SystemExit(2)
    elif args.command == "validate":
        result = validate_dataset(args.root or paths["output"], config)
        if not result["valid"]:
            print(json.dumps(result, indent=2), file=sys.stderr)
            raise SystemExit(2)
    elif args.command == "report":
        result = build_report(args.root or paths["output"], args.output or paths["report"], args.hashes, config=config)
    elif args.command == "compare-visibility":
        result = build_visibility_comparison(args.baseline, args.candidate, args.output)
    elif args.command == "noise":
        renders = discover_renders(args.root)
        result = {
            "preset": args.preset,
            "renders": [generate_noise(render, args.preset, config, args.seed) for render in renders],
        }
    elif args.command == "export-pcd":
        exported = []
        for render in discover_renders(args.root):
            depth = np.load(render / "depth.npy", mmap_mode="r")
            valid = np.load(render / "valid_mask.npy", mmap_mode="r")
            intrinsic = np.asarray(read_json(render / "camera.json")["intrinsic"], dtype=np.float64)
            count = write_binary_pcd_from_depth(render / "pointcloud.pcd", depth, valid, intrinsic)
            exported.append({"path": str(render / "pointcloud.pcd"), "points": count})
        result = {"exported": exported}
    else:
        raise AssertionError(args.command)
    print(json.dumps(result, indent=2, ensure_ascii=False))
