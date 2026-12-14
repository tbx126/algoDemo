"""标准时序 API（power-forecast / server-fault）共享基础设施：哈希缓存、数据集发现与通用路由。"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

_TZ = timezone(timedelta(hours=8))
_HASH_CACHE: dict[tuple[tuple[str, int, int], ...], str] = {}


def iso_now() -> str:
    return datetime.now(_TZ).isoformat(timespec="seconds")


def file_sig(p: Path) -> tuple[str, int, int]:
    if not p.exists():
        return (str(p), -1, -1)
    st = p.stat()
    return (str(p), st.st_mtime_ns, st.st_size)


def cached_digest(*paths: Path) -> str:
    key = tuple(file_sig(p) for p in paths)
    cached = _HASH_CACHE.get(key)
    if cached is not None:
        return cached
    h = hashlib.sha256()
    for p in paths:
        if p.exists():
            with p.open("rb") as source:
                for chunk in iter(lambda: source.read(1 << 20), b""):
                    h.update(chunk)
    val = "sha256:" + h.hexdigest()
    _HASH_CACHE[key] = val
    return val


def cached_sha256_short(path: Path) -> str:
    return cached_digest(path)[:23] if path.is_file() else ""


def safe_name(filename: str) -> str:
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    return filename


def resolve_train_sample(sample_path: str, datasets: dict[str, Path]) -> tuple[str, Path, str]:
    """sample_path 形如 /real-api/datasets/{org}/{name}/files/train/{file}；推理示例只允许训练集"""
    parts = sample_path.split("?", 1)[0].strip("/").split("/")
    if len(parts) >= 7 and parts[0] == "real-api" and parts[1] == "datasets" and parts[4] == "files":
        ds_id = f"{parts[2]}/{parts[3]}"
        if ds_id in datasets and parts[5] == "train":
            return ds_id, datasets[ds_id], safe_name(parts[6])
    raise HTTPException(status_code=400, detail="示例只能取自标准数据集的训练集")


def discover_std_datasets(data_root: Path, read_meta_fn: Callable[[Path], dict | None]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    if data_root.exists():
        for d in sorted(data_root.iterdir()):
            meta = read_meta_fn(d) if d.is_dir() else None
            if meta:
                out[meta["id"]] = d
    return out


def register_common_dataset_routes(
    router: APIRouter,
    ds_id: str,
    d: Path,
    *,
    read_meta_fn: Callable[[Path], dict | None],
    label_columns: list[str],
    part_rows_fn: Callable[[str, Path, str, int], list[dict]],
    series_fn: Callable[[Literal["train", "test"], str], dict],
) -> None:
    prefix = f"/real-api/datasets/{ds_id}"

    def part(part: Literal["train", "test"], limit: int = 200):
        meta = read_meta_fn(d) or {}
        return {"part": part, "columns": label_columns, "total": meta.get(part, {}).get("files", 0), "rows": part_rows_fn(ds_id, d, part, max(1, min(limit, 500)))}

    def file(part: Literal["train", "test"], filename: str):
        path = d / part / "series" / safe_name(filename)
        if not path.exists():
            raise HTTPException(status_code=404, detail="时序文件不存在")
        return FileResponse(path, media_type="text/csv")

    def download(part: Literal["train", "test"]):
        zip_path = d / f"{d.name}-{part}-v1.0.zip"
        if not zip_path.exists():
            raise HTTPException(status_code=404, detail="数据集压缩包不存在")
        return FileResponse(zip_path, media_type="application/zip", filename=zip_path.name)

    router.add_api_route(f"{prefix}/part/{{part}}", part, methods=["GET"])
    router.add_api_route(f"{prefix}/files/{{part}}/{{filename}}", file, methods=["GET"])
    router.add_api_route(f"{prefix}/download/{{part}}", download, methods=["GET"])
    router.add_api_route(f"{prefix}/series/{{part}}/{{filename}}", series_fn, methods=["GET"])
