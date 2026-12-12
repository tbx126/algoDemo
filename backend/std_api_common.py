"""标准时序 API（power-forecast / server-fault）共享基础设施：哈希缓存、评测存储、数据集发现与通用路由。"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Literal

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
            h.update(p.read_bytes())
    val = "sha256:" + h.hexdigest()
    _HASH_CACHE[key] = val
    return val


def cached_sha256_short(path: Path) -> str:
    if not path.exists():
        return ""
    key = (("short",) + file_sig(path),)  # type: ignore[assignment]
    cached = _HASH_CACHE.get(key)  # type: ignore[arg-type]
    if cached is not None:
        return cached
    val = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    _HASH_CACHE[key] = val  # type: ignore[index]
    return val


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


def collect_benchmarks(datasets: dict[str, Path], read_meta_fn: Callable[[Path], dict | None]) -> dict[str, tuple[dict, Path]]:
    out: dict[str, tuple[dict, Path]] = {}
    for d in datasets.values():
        meta = read_meta_fn(d)
        if meta and meta.get("benchmark"):
            out[meta["benchmark"]["id"]] = (meta, d)
    return out


class EvalStore:
    """线程安全的评测记录 JSON 存储，带原子写入重试与只读 mtime 缓存。"""

    def __init__(self, path: Path, id_prefix: str):
        self.path = path
        self.id_prefix = id_prefix
        self.lock = threading.Lock()
        self._cache: tuple[int, int, list[dict]] | None = None

    def load(self) -> list[dict]:
        if self.path.exists():
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                return []
        return []

    def load_cached(self) -> list[dict]:
        if not self.path.exists():
            return []
        st = self.path.stat()
        if self._cache and self._cache[0] == st.st_mtime_ns and self._cache[1] == st.st_size:
            return self._cache[2]
        data = self.load()
        self._cache = (st.st_mtime_ns, st.st_size, data)
        return data

    def save(self, evals: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(evals, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(6):
            try:
                tmp.replace(self.path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def update(self, eval_id: str, log: str | None = None, **fields: Any) -> None:
        with self.lock:
            evals = self.load()
            for r in evals:
                if r["id"] == eval_id:
                    r.update(fields)
                    if log:
                        r["logs"].append(log)
            self.save(evals)

    def find(self, eval_id: str) -> dict | None:
        if not eval_id.startswith(self.id_prefix):
            return None
        return next((r for r in self.load() if r["id"] == eval_id), None)

    def ensure_matrix_evals(
        self,
        algos: dict[str, ModuleType],
        benchmarks_fn: Callable[[], dict[str, tuple[dict, Path]]],
        trigger_fn: Callable[[str, str, str, str], dict | None],
    ) -> None:
        def worker() -> None:
            done = {(r["algorithmId"], r["benchmarkId"]) for r in self.load() if r.get("status") in ("succeeded", "running", "queued")}
            for algo_id, mod in algos.items():
                if not mod.WEIGHT_PATH.exists():
                    continue
                for bench_id in benchmarks_fn():
                    if (algo_id, bench_id) not in done:
                        run = trigger_fn(algo_id, "v1.0.0", bench_id, "admin")
                        while run:
                            cur = self.find(run["id"])
                            if not cur or cur["status"] in ("succeeded", "failed"):
                                break
                            threading.Event().wait(0.3)

        threading.Thread(target=worker, daemon=True).start()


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
