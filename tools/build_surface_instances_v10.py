"""Build v10 from stable inputs and bind the resulting binaries to their hashes."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs():
    files = [ROOT / "CMakeLists.txt", ROOT / "CMakePresets.json"]
    for directory, pattern in (("src", "*.cpp"), ("src", "*.inc"), ("include/pcl_eval", "*.hpp"), ("tests", "*.cpp"), ("tests", "*.inc")):
        files.extend(sorted((ROOT / directory).glob(pattern)))
    return {str(p.relative_to(ROOT)): digest(p) for p in files}


def main():
    before = inputs()
    # Force both production translation units and the implementation-including
    # test to be read again. This also avoids stale incremental objects from
    # exploratory builds whose inputs changed while a compiler was running.
    for name in ("src/primitive_pipeline.cpp", "src/main.cpp", "tests/test_surface_instances_v10.cpp"):
        os.utime(ROOT / name, None)
    subprocess.run(["cmake", "--build", "build-native", "--config", "Release", "--target",
                    "native_surface_instances_v10", "surface_instances_v10_tests", "--parallel", "2"], cwd=ROOT, check=True)
    if inputs() != before:
        raise RuntimeError("Build inputs changed during compilation; no verified build stamp written")
    folder = ROOT / "build-native/Release"
    for name in ("native_surface_instances_v10", "surface_instances_v10_tests"):
        exe = folder / (name + ".exe")
        stamp = {"inputs": before, "executable": digest(exe), "build_inputs_stable": True,
                 "command": "tools/run_python.ps1 tools/build_surface_instances_v10.py"}
        exe.with_suffix(".build.json").write_text(json.dumps(stamp, indent=2), encoding="utf-8")
    print("Verified unchanged build inputs and stamped both v10 executables", flush=True)


if __name__ == "__main__":
    main()
