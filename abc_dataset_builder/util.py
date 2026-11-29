"""Small dependency-light shared utilities."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

import numpy as np


def sha256_file(path: str | Path, block_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(block_size), b""):
            digest.update(block)
    return digest.hexdigest()


def md5_file(path: str | Path, block_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.md5()  # nosec - required to verify the official ABC manifest
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(block_size), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, ensure_ascii=False)
        stream.write("\n")
    os.replace(temporary, target)


def read_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as stream:
        return json.load(stream)


def iter_jsonl(path: str | Path) -> Iterator[dict]:
    with Path(path).open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error


def write_jsonl(path: str | Path, rows: Iterable[dict]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
    os.replace(temporary, target)


def unit(vector: Sequence[float], eps: float = 1.0e-12) -> np.ndarray:
    value = np.asarray(vector, dtype=np.float64)
    norm = float(np.linalg.norm(value))
    if norm <= eps:
        raise ValueError("zero-length direction")
    return value / norm


def canonical_direction(vector: Sequence[float]) -> np.ndarray:
    value = unit(vector)
    for component in value:
        if abs(component) > 1.0e-12:
            return value if component > 0 else -value
    return value


def transform_point(matrix: Sequence[Sequence[float]], point: Sequence[float]) -> np.ndarray:
    transform = np.asarray(matrix, dtype=np.float64)
    homogeneous = np.r_[np.asarray(point, dtype=np.float64), 1.0]
    return (transform @ homogeneous)[:3]


def transform_direction(matrix: Sequence[Sequence[float]], direction: Sequence[float]) -> np.ndarray:
    transform = np.asarray(matrix, dtype=np.float64)
    return unit(transform[:3, :3] @ np.asarray(direction, dtype=np.float64))


def stable_seed(base_seed: int, *parts: object) -> int:
    payload = "|".join([str(base_seed), *(str(part) for part in parts)])
    return int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest()[:8], "little")


def atomic_directory(final_path: str | Path):
    """Context manager returning a sibling temp directory and atomically publishing it."""
    final = Path(final_path)

    class _AtomicDirectory:
        def __enter__(self) -> Path:
            final.parent.mkdir(parents=True, exist_ok=True)
            self.path = Path(tempfile.mkdtemp(prefix=f".{final.name}.", dir=final.parent))
            return self.path

        def __exit__(self, exc_type, exc, traceback) -> bool:
            if exc_type is None:
                if final.exists():
                    raise FileExistsError(f"refusing to replace existing directory: {final}")
                os.replace(self.path, final)
            else:
                shutil.rmtree(self.path, ignore_errors=True)
            return False

    return _AtomicDirectory()


def chunks(length: int, size: int) -> Iterator[tuple[int, int]]:
    for start in range(0, length, size):
        yield start, min(start + size, length)
