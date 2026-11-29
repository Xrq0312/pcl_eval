"""Explicit, verified downloader for official ABC STEP chunks."""

from __future__ import annotations

import shutil
import subprocess
import sys
import urllib.request
import urllib.parse
import gzip
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .util import md5_file


STEP_LIST_URL = "https://deep-geometry.github.io/abc-dataset/data/step_v00.txt"
SIZE_URL = "https://deep-geometry.github.io/abc-dataset/data/size.yml"
MD5_URL = "https://deep-geometry.github.io/abc-dataset/data/md5.yml"
BOOTSTRAP_INDEX_URL = "https://concept-collection.github.io/abc-step-1000/index.json"
BOOTSTRAP_BASE_URL = "https://concept-collection.github.io/abc-step-1000/"


def _fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "pcl_eval-abc-builder/0.1"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def _fetch_text_curl(url: str) -> str:
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        return _fetch_text(url)
    completed = subprocess.run(
        [curl, "--location", "--fail", "--retry", "3", "--silent", "--show-error", url],
        check=False,
        stdout=subprocess.PIPE,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"curl failed to fetch {url} with exit code {completed.returncode}")
    return completed.stdout.decode("utf-8")


def _parse_scalar_manifest(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        name, value = line.split(":", 1)
        result[name.strip()] = value.strip()
    return result


def official_chunk_info(chunk: int, version: str = "v00") -> dict:
    if version != "v00":
        raise ValueError("the current ABC release exposes STEP version v00")
    if not 0 <= chunk <= 99:
        raise ValueError("ABC chunk must be in [0, 99]")
    filename = f"abc_{chunk:04d}_step_{version}.7z"
    step_lines = _fetch_text(STEP_LIST_URL).splitlines()
    entries = {}
    for line in step_lines:
        fields = line.split()
        if len(fields) == 2:
            entries[fields[1]] = fields[0]
    sizes = _parse_scalar_manifest(_fetch_text(SIZE_URL))
    checksums = _parse_scalar_manifest(_fetch_text(MD5_URL))
    if filename not in entries or filename not in sizes or filename not in checksums:
        raise RuntimeError(f"official ABC manifests do not contain {filename}")
    return {
        "filename": filename,
        "url": entries[filename],
        "size": int(sizes[filename]),
        "md5": checksums[filename].lower(),
        "version": version,
        "chunk": chunk,
    }


def _download_resume(url: str, target: Path, expected_size: int) -> None:
    partial = target.with_suffix(target.suffix + ".part")
    existing = partial.stat().st_size if partial.exists() else 0
    if existing > expected_size:
        raise RuntimeError(f"partial download is larger than expected: {partial}")
    headers = {"User-Agent": "pcl_eval-abc-builder/0.1"}
    if existing:
        headers["Range"] = f"bytes={existing}-"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=120) as response:
        status = getattr(response, "status", None)
        if existing and status != 206:
            existing = 0
            partial.unlink(missing_ok=True)
        mode = "ab" if existing else "wb"
        received = existing
        with partial.open(mode) as stream:
            while True:
                block = response.read(8 * 1024 * 1024)
                if not block:
                    break
                stream.write(block)
                received += len(block)
                percent = 100.0 * received / expected_size
                print(f"\r{target.name}: {received}/{expected_size} bytes ({percent:.1f}%)", end="", file=sys.stderr)
    print(file=sys.stderr)
    if partial.stat().st_size != expected_size:
        raise RuntimeError(
            f"download size mismatch for {partial}: {partial.stat().st_size} != {expected_size}")
    partial.replace(target)


def _download_resume_curl(url: str, target: Path, expected_size: int) -> None:
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise RuntimeError("curl download backend requested but curl was not found")
    partial = target.with_suffix(target.suffix + ".part")
    if partial.exists() and partial.stat().st_size > expected_size:
        raise RuntimeError(f"partial download is larger than expected: {partial}")
    command = [
        curl,
        "--location",
        "--fail",
        "--retry", "5",
        "--retry-delay", "2",
        "--continue-at", "-",
        "--output", str(partial),
        url,
    ]
    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"curl download failed with exit code {completed.returncode}")
    if not partial.exists() or partial.stat().st_size != expected_size:
        actual = partial.stat().st_size if partial.exists() else 0
        raise RuntimeError(f"download size mismatch for {partial}: {actual} != {expected_size}")
    partial.replace(target)


def _safe_extract_7z(archive: Path, destination: Path) -> None:
    try:
        import py7zr
    except ImportError as error:
        raise RuntimeError(
            "py7zr is required to extract ABC chunks; create the environment from environment-abc.yml") from error
    destination.mkdir(parents=True, exist_ok=True)
    with py7zr.SevenZipFile(archive, mode="r") as handle:
        names = handle.getnames()
        for name in names:
            candidate = (destination / name).resolve()
            if destination.resolve() not in candidate.parents and candidate != destination.resolve():
                raise RuntimeError(f"unsafe archive entry: {name}")
        handle.extractall(path=destination)


def download_chunk(
    root: str | Path,
    chunk: int = 0,
    version: str = "v00",
    *,
    accept_terms: bool = False,
    extract: bool = True,
    backend: str = "auto",
) -> dict:
    if not accept_terms:
        raise RuntimeError(
            "ABC download is opt-in. Re-run with --accept-abc-terms after reviewing "
            "https://deep-geometry.github.io/abc-dataset/"
        )
    info = official_chunk_info(chunk, version)
    root_path = Path(root)
    archive_dir = root_path / "archives"
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive = archive_dir / info["filename"]
    if archive.exists() and archive.stat().st_size != info["size"]:
        raise RuntimeError(f"existing archive has wrong size: {archive}")
    if not archive.exists():
        selected_backend = backend
        if selected_backend == "auto":
            selected_backend = "curl" if (shutil.which("curl.exe") or shutil.which("curl")) else "urllib"
        if selected_backend == "curl":
            _download_resume_curl(info["url"], archive, info["size"])
        elif selected_backend == "urllib":
            _download_resume(info["url"], archive, info["size"])
        else:
            raise ValueError("download backend must be auto, curl, or urllib")
    actual_md5 = md5_file(archive)
    if actual_md5 != info["md5"]:
        raise RuntimeError(f"MD5 mismatch for {archive}: {actual_md5} != {info['md5']}")
    extract_dir = root_path / f"abc_{chunk:04d}_step_{version}"
    if extract:
        marker = extract_dir / ".complete"
        if not marker.exists():
            if extract_dir.exists():
                shutil.rmtree(extract_dir)
            _safe_extract_7z(archive, extract_dir)
            marker.write_text(f"{info['filename']}\nmd5={actual_md5}\n", encoding="utf-8")
    return {
        **info,
        "archive": str(archive),
        "extract_dir": str(extract_dir),
        "verified": True,
        "download_backend": backend,
    }


def _bootstrap_one(entry: dict, base_url: str, output: Path, retries: int = 3) -> tuple[str, bool]:
    name = entry["name"]
    if Path(name).name != name or not name.lower().endswith(".step"):
        raise RuntimeError(f"unsafe or invalid bootstrap filename: {name!r}")
    target = output / name
    if target.exists() and target.stat().st_size == int(entry["stepBytes"]):
        return name, False
    target.unlink(missing_ok=True)
    gz_target = output / (name + ".gz.part")
    url = urllib.parse.urljoin(base_url, entry["path"])
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise RuntimeError("the bootstrap mirror downloader requires system curl")
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            completed = subprocess.run(
                [
                    curl,
                    "--location",
                    "--fail",
                    "--retry", "3",
                    "--silent",
                    "--show-error",
                    "--output", str(gz_target),
                    url,
                ],
                check=False,
            )
            if completed.returncode != 0:
                raise RuntimeError(f"curl exit code {completed.returncode}")
            if gz_target.stat().st_size != int(entry["gzBytes"]):
                raise RuntimeError(
                    f"compressed size mismatch for {name}: {gz_target.stat().st_size} != {entry['gzBytes']}"
                )
            temporary = target.with_suffix(target.suffix + ".tmp")
            with gzip.open(gz_target, "rb") as source, temporary.open("wb") as destination:
                shutil.copyfileobj(source, destination, length=1024 * 1024)
            if temporary.stat().st_size != int(entry["stepBytes"]):
                raise RuntimeError(
                    f"STEP size mismatch for {name}: {temporary.stat().st_size} != {entry['stepBytes']}"
                )
            os.replace(temporary, target)
            gz_target.unlink(missing_ok=True)
            return name, True
        except Exception as error:
            last_error = error
            gz_target.unlink(missing_ok=True)
            target.with_suffix(target.suffix + ".tmp").unlink(missing_ok=True)
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"failed to download {name}: {last_error}")


def download_bootstrap_mirror(
    root: str | Path,
    *,
    accept_terms: bool = False,
    limit: int = 1000,
    workers: int = 8,
    skip_missing_over_mib: float = 0.0,
) -> dict:
    """Fetch a size/CRC-verified subset mirror of official ABC chunk 0000.

    This is a pragmatic bootstrap path for networks where the official NYU
    archive is unusably slow. It is deliberately labeled as a mirror and must
    never be reported as having the official whole-archive MD5 verification.
    """
    if not accept_terms:
        raise RuntimeError(
            "ABC download is opt-in. Re-run with --accept-abc-terms after reviewing "
            "https://deep-geometry.github.io/abc-dataset/"
        )
    if not 1 <= limit <= 1000:
        raise ValueError("bootstrap mirror limit must be in [1, 1000]")
    index = json.loads(_fetch_text_curl(BOOTSTRAP_INDEX_URL))
    if index.get("count") != 1000 or index.get("chunk") != "abc_0000_step_v00.7z":
        raise RuntimeError("unexpected abc-step-1000 index metadata")
    entries = index["files"][:limit]
    output = Path(root) / "abc_step_1000_mirror"
    output.mkdir(parents=True, exist_ok=True)
    selected_entries = []
    skipped_oversize = []
    byte_limit = int(skip_missing_over_mib * 1024 * 1024)
    for entry in entries:
        target = output / entry["name"]
        already_valid = target.exists() and target.stat().st_size == int(entry["stepBytes"])
        if not already_valid and byte_limit and int(entry["gzBytes"]) > byte_limit:
            (output / (entry["name"] + ".gz.part")).unlink(missing_ok=True)
            target.with_suffix(target.suffix + ".tmp").unlink(missing_ok=True)
            skipped_oversize.append(
                {
                    "id": entry["id"],
                    "name": entry["name"],
                    "gzBytes": entry["gzBytes"],
                    "stepBytes": entry["stepBytes"],
                }
            )
        else:
            selected_entries.append(entry)
    downloaded = skipped = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = {
            executor.submit(_bootstrap_one, entry, BOOTSTRAP_BASE_URL, output): entry
            for entry in selected_entries
        }
        for completed, future in enumerate(as_completed(futures), 1):
            _, changed = future.result()
            downloaded += int(changed)
            skipped += int(not changed)
            if completed % 25 == 0 or completed == len(selected_entries):
                print(f"bootstrap STEP files: {completed}/{len(selected_entries)}")
    available = sum(
        (output / entry["name"]).exists()
        and (output / entry["name"]).stat().st_size == int(entry["stepBytes"])
        for entry in entries
    )
    provenance = {
        "schema_version": 1,
        "source_dataset": "ABC Dataset v00",
        "source_chunk": index["chunk"],
        "official_source": "https://deep-geometry.github.io/abc-dataset/",
        "mirror": "https://github.com/concept-collection/abc-step-1000",
        "mirror_index": BOOTSTRAP_INDEX_URL,
        "mirror_generated": index.get("generated"),
        "requested_file_count": len(entries),
        "available_file_count": int(available),
        "skipped_oversize": skipped_oversize,
        "verification": "gzip CRC plus mirror-declared compressed and uncompressed byte sizes",
        "official_archive_md5_verified": False,
        "note": "Bootstrap mirror used because the official NYU endpoint was unusably slow; replace with the official archive when available.",
    }
    from .util import write_json

    write_json(output / "provenance.json", provenance)
    return {
        "output": str(output),
        "files": int(available),
        "downloaded": downloaded,
        "skipped": skipped,
        "skipped_oversize": len(skipped_oversize),
        "provenance": provenance,
    }
