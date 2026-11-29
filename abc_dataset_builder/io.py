"""Streaming point-cloud and point-label I/O."""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path

import numpy as np


def _camera_points(depth: np.ndarray, intrinsic: np.ndarray, row_start: int = 0) -> np.ndarray:
    rows, cols = depth.shape
    yy, xx = np.mgrid[row_start : row_start + rows, 0:cols]
    z = depth.astype(np.float32, copy=False)
    x = (xx.astype(np.float32) - np.float32(intrinsic[0, 2])) * z / np.float32(intrinsic[0, 0])
    y = (yy.astype(np.float32) - np.float32(intrinsic[1, 2])) * z / np.float32(intrinsic[1, 1])
    return np.stack((x, y, z), axis=-1)


def write_binary_ply_from_depth(
    path: str | Path,
    depth: np.ndarray,
    valid_mask: np.ndarray,
    intrinsic: np.ndarray,
    row_block: int = 256,
) -> int:
    target = Path(path)
    count = int(np.count_nonzero(valid_mask))
    header = (
        "ply\nformat binary_little_endian 1.0\n"
        f"element vertex {count}\n"
        "property float x\nproperty float y\nproperty float z\nend_header\n"
    ).encode("ascii")
    with target.open("wb") as stream:
        stream.write(header)
        for start in range(0, depth.shape[0], row_block):
            end = min(depth.shape[0], start + row_block)
            points = _camera_points(depth[start:end], intrinsic, start)
            points[valid_mask[start:end]].astype("<f4", copy=False).tofile(stream)
    return count


def write_binary_pcd_from_depth(
    path: str | Path,
    depth: np.ndarray,
    valid_mask: np.ndarray,
    intrinsic: np.ndarray,
    row_block: int = 256,
) -> int:
    target = Path(path)
    count = int(np.count_nonzero(valid_mask))
    header = (
        "# .PCD v0.7\nVERSION 0.7\nFIELDS x y z\nSIZE 4 4 4\nTYPE F F F\n"
        f"COUNT 1 1 1\nWIDTH {count}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\n"
        f"POINTS {count}\nDATA binary\n"
    ).encode("ascii")
    with target.open("wb") as stream:
        stream.write(header)
        for start in range(0, depth.shape[0], row_block):
            end = min(depth.shape[0], start + row_block)
            points = _camera_points(depth[start:end], intrinsic, start)
            points[valid_mask[start:end]].astype("<f4", copy=False).tofile(stream)
    return count


def _stored_npz(path: Path, arrays: dict[str, np.ndarray]) -> None:
    temporary_dir = Path(tempfile.mkdtemp(prefix="point_labels_", dir=path.parent))
    try:
        files = []
        for name, array in arrays.items():
            item = temporary_dir / f"{name}.npy"
            np.save(item, array, allow_pickle=False)
            files.append(item)
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            for item in files:
                archive.write(item, arcname=item.name)
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)


def write_point_labels(
    path: str | Path,
    valid_mask: np.ndarray,
    type_image: np.ndarray,
    instance_image: np.ndarray,
    object_image: np.ndarray,
) -> int:
    count = int(np.count_nonzero(valid_mask))
    parent = Path(path).parent
    temp_dir = Path(tempfile.mkdtemp(prefix="labels_memmap_", dir=parent))
    try:
        arrays = {
            "type_id": np.lib.format.open_memmap(temp_dir / "type_id.dat", mode="w+", dtype=np.uint8, shape=(count,)),
            "instance_id": np.lib.format.open_memmap(
                temp_dir / "instance_id.dat", mode="w+", dtype=np.uint32, shape=(count,)
            ),
            "object_id": np.lib.format.open_memmap(temp_dir / "object_id.dat", mode="w+", dtype=np.uint16, shape=(count,)),
            "pixel_index": np.lib.format.open_memmap(
                temp_dir / "pixel_index.dat", mode="w+", dtype=np.uint32, shape=(count,)
            ),
        }
        cursor = 0
        width = valid_mask.shape[1]
        for row in range(valid_mask.shape[0]):
            mask = valid_mask[row]
            amount = int(np.count_nonzero(mask))
            if amount == 0:
                continue
            section = slice(cursor, cursor + amount)
            arrays["type_id"][section] = type_image[row, mask]
            arrays["instance_id"][section] = instance_image[row, mask]
            arrays["object_id"][section] = object_image[row, mask]
            columns = np.flatnonzero(mask).astype(np.uint32)
            arrays["pixel_index"][section] = np.uint32(row * width) + columns
            cursor += amount
        for array in arrays.values():
            array.flush()
        _stored_npz(Path(path), arrays)
    finally:
        # On Windows, numpy memmaps keep their backing files open until the
        # mmap handles are explicitly closed.  Without this, rmtree silently
        # leaves a labels_memmap_* directory inside the published sample.
        for array in locals().get("arrays", {}).values():
            mmap_handle = getattr(array, "_mmap", None)
            if mmap_handle is not None:
                mmap_handle.close()
        shutil.rmtree(temp_dir, ignore_errors=True)
    return count


def ply_vertex_count_and_offset(path: str | Path) -> tuple[int, int]:
    count = None
    with Path(path).open("rb") as stream:
        while True:
            line = stream.readline()
            if not line:
                raise ValueError(f"{path}: truncated PLY header")
            decoded = line.decode("ascii", errors="strict").strip()
            if decoded.startswith("element vertex "):
                count = int(decoded.split()[-1])
            if decoded == "end_header":
                offset = stream.tell()
                break
    if count is None:
        raise ValueError(f"{path}: no vertex element")
    return count, offset


def read_binary_xyz_ply(path: str | Path, mmap: bool = True) -> np.ndarray:
    count, offset = ply_vertex_count_and_offset(path)
    expected = offset + count * 3 * 4
    if Path(path).stat().st_size != expected:
        raise ValueError(f"{path}: expected XYZ-only binary PLY size {expected}")
    if mmap:
        return np.memmap(path, mode="r", dtype="<f4", offset=offset, shape=(count, 3))
    with Path(path).open("rb") as stream:
        stream.seek(offset)
        return np.fromfile(stream, dtype="<f4", count=count * 3).reshape(count, 3)
