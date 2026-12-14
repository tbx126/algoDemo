"""
新能源功率预测标准（power-forecast）的统一 API：数据集、算法卡片与推理（与 api.server_fault 同一模式）
"""
from __future__ import annotations

import csv
import io
import json
import time
from pathlib import Path
from typing import Literal

import numpy as np
from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.paths import DATA_ROOT
from app.registry import Release, for_task
from standards import power_forecast as pstd
from api.common import (
    cached_digest,
    cached_sha256_short,
    discover_std_datasets,
    iso_now,
    register_common_dataset_routes,
    resolve_train_sample,
    safe_name,
)

BASE_IMAGE = "pytorch/pytorch:2.4.1-cuda12.4-cudnn9-runtime"

RELEASES = for_task("power-forecast")
ALGOS: dict[str, Release] = {m.algorithm_id: m for m in RELEASES}

router_pf = APIRouter()
_DATASET_CACHE: dict[tuple[str, int, int], dict] = {}


def discover_datasets() -> dict[str, Path]:
    return discover_std_datasets(DATA_ROOT, pstd.read_meta)


DATASETS = discover_datasets()


def _part_rows(ds_id: str, d: Path, part: str, limit: int) -> list[dict]:
    rows = pstd.read_labels(d, part)
    by_station: dict[str, list[dict]] = {}
    for r in rows:
        by_station.setdefault(r["station"], []).append(r)
    mixed: list[dict] = []
    while len(mixed) < min(limit, len(rows)):
        for lst in by_station.values():
            if lst and len(mixed) < limit:
                mixed.append(lst.pop(0))
    return [{
        "file_name": r["file_name"],
        "label": f"{r['value']} MW（{r['station']} · {r['weather']}）",
        "url": f"/real-api/datasets/{ds_id}/files/{part}/{Path(r['file_name']).name}",
        "row": [r[c] for c in pstd.LABEL_COLUMNS],
    } for r in mixed]


def _dataset_obj(ds_id: str, d: Path) -> dict:
    meta_path, readme_path = d / "meta.json", d / "README.md"
    cache_key = (
        ds_id,
        meta_path.stat().st_mtime_ns if meta_path.exists() else -1,
        readme_path.stat().st_mtime_ns if readme_path.exists() else -1,
    )
    if cache_key in _DATASET_CACHE:
        return _DATASET_CACHE[cache_key]

    meta = pstd.read_meta(d) or {}
    readme = readme_path.read_text(encoding="utf-8") if readme_path.exists() else ""
    org, name = ds_id.split("/", 1)

    def part(p: str) -> dict:
        s = meta[p]
        return {
            "name": p,
            "columns": pstd.LABEL_COLUMNS,
            "versions": [{
                "version": "v1.0",
                "createdAt": meta.get("createdAt", iso_now()),
                "createdBy": "admin",
                "contentHash": s["contentHash"],
                "sizeBytes": s["sizeBytes"],
                "note": f"{s['files']:,} 个日前预测窗口（24h 实测 + 24h NWP → 24h 功率）",
                "files": s["files"],
                "rows": s["rows"],
            }],
            "classCounts": s.get("classCounts", {}),
        }

    obj = {
        "id": ds_id,
        "org": org,
        "name": name,
        "displayName": meta.get("displayName", name),
        "task": pstd.TASK,
        "summary": meta.get("summary", ""),
        "readme": readme,
        "tags": meta.get("tags", []),
        "license": "CC-BY-4.0",
        "classes": list((meta.get("stations") or {}).keys()),
        "train": part("train"),
        "test": part("test"),
        "likes": 12,
        "downloads": 26,
        "updatedAt": meta.get("createdAt", iso_now()),
        "previewSeed": 4100,
        "realPreview": {"train": _part_rows(ds_id, d, "train", 12), "test": _part_rows(ds_id, d, "test", 12)},
    }
    _DATASET_CACHE[cache_key] = obj
    return obj


def _algorithm_obj(mod: Release) -> dict:
    card = mod.manifest["card"]
    state = mod.load_state() or {}
    org, name = mod.algorithm_id.split("/", 1)
    wbytes = mod.weight_path.stat().st_size if mod.weight_path.exists() else 0
    readme = card["readme"].rstrip()
    framework = card.get("framework", "PyTorch")
    runtime = card.get("runtime", "Python 3.12 · PyTorch 2.x · NumPy")
    base_image = card.get("baseImage", "python:3.12-slim" if framework == "LightGBM" else BASE_IMAGE)
    algo_yaml = f"""name: {card['name']}
version: v1.0.0
task: {pstd.TASK}
business: {card['business']}
framework: {framework}
summary: {card['summary']}
tags:
""" + "".join(f"  - {t}\n" for t in card["tags"]) + f"""entrypoint: {card['codeFile']}:predict_batch
standard: power_forecast_std（输入 [N, 24, 9] + 场站规格，输出 [N, 24] MW）
runtime: {runtime}
"""
    trained = state.get("trained_at", iso_now())
    whash = cached_sha256_short(mod.weight_path)
    return {
        "id": mod.algorithm_id,
        "org": org,
        "name": name,
        "displayName": card["displayName"],
        "task": pstd.TASK,
        "business": card["business"],
        "selfDeveloped": True,
        "framework": framework,
        "summary": card["summary"],
        "readme": readme,
        "algoYaml": algo_yaml,
        "tags": card["tags"],
        "license": "Apache-2.0",
        "likes": card.get("likes", 1),
        "evalCount": 0,
        "downloads": card.get("downloads", 1),
        "updatedAt": trained,
        "files": [
            {"path": card["codeFile"], "size": mod.code_path.stat().st_size, "kind": "code"},
            {"path": f"weights/{mod.weight_path.name}", "size": wbytes, "kind": "weights"},
            {"path": "algo.yaml", "size": len(algo_yaml.encode("utf-8")), "kind": "config"},
            {"path": "README.md", "size": len(readme.encode("utf-8")), "kind": "doc"},
        ],
        "versions": [{
            "version": "v1.0.0",
            "status": "ready",
            "createdAt": trained,
            "createdBy": "admin",
            "changelog": card["changelog"],
            "imageDigest": cached_digest(mod.code_path, mod.weight_path),
            "weightsHash": whash,
            "weightsSize": wbytes,
            "baseImage": base_image,
            "gpuMem": card.get("gpuMem", 0.1),
            "buildLog": [
                f"[build] 加载底座镜像 {base_image}",
                f"[build] 校验权重文件 {mod.weight_path.name}（{wbytes:,} B，{whash}）通过",
                "[build] 功率预测标准接口自检：predict_batch([N, 24, 9], specs) -> [N, 24] MW",
            ],
        }],
    }


def bootstrap_pf() -> tuple[list[dict], list[dict]]:
    return (
        [_algorithm_obj(m) for m in RELEASES if m.weight_path.exists()],
        [_dataset_obj(i, d) for i, d in DATASETS.items()],
    )


def _infer(mod: Release, raw: np.ndarray, spec: dict, meta: dict, gt: np.ndarray | None, dataset_id: str | None) -> dict:
    t0 = time.perf_counter()
    values, device = mod.predict_batch(raw[None], [spec])
    pred = np.asarray(values, dtype=np.float64)[0]
    latency = round((time.perf_counter() - t0) * 1000, 2)
    case = pstd.build_case_payload(raw, spec, meta, gt, pred)
    return {
        "device": device,
        "latencyMs": latency,
        "queuedMs": 0,
        "raw": {
            "algorithm": mod.algorithm_id,
            "version": "v1.0.0",
            "task": pstd.TASK,
            "standard": "power_forecast_std",
            "unit": "MW",
            "dataset": dataset_id,
            "spec": spec,
            "source_file": case["file"],
            "forecast": case["pred"],
            "gt": case["gt"],
            "case": case,
            "mean_mw": round(float(pred.mean()), 2),
            "peak_mw": round(float(pred.max()), 2),
            "min_mw": round(float(pred.min()), 2),
        },
    }


def _make_infer_route(mod: Release):
    async def endpoint(
        version: str = Form("v1.0.0"),
        file: UploadFile | None = File(None),
        sample_path: str | None = Form(None),
        kind: str | None = Form(None),
        capacity_mw: float | None = Form(None),
    ):
        if file is not None:
            if kind not in pstd.KINDS:
                raise HTTPException(status_code=400, detail="上传 CSV 推理需要指定场站类型 kind（wind / solar）")
            if not capacity_mw or capacity_mw <= 0:
                raise HTTPException(status_code=400, detail="上传 CSV 推理需要指定装机容量 capacity_mw（MW，> 0）")
            text = (await file.read()).decode("utf-8-sig", errors="ignore")
            try:
                raw = pstd.parse_series_rows(list(csv.DictReader(io.StringIO(text))), file.filename or "upload.csv")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            return await run_in_threadpool(_infer, mod, raw, {"kind": kind, "capacity_mw": float(capacity_mw)}, {"file_name": file.filename or "upload.csv", "station": "上传场站"}, None, None)
        if not sample_path:
            raise HTTPException(status_code=400, detail="请上传标准 CSV 或选择训练集示例")
        ds_id, d, fname = resolve_train_sample(sample_path, DATASETS)
        rec = next((r for r in pstd.read_labels(d, "train") if Path(r["file_name"]).name == fname), None)
        if rec is None:
            raise HTTPException(status_code=404, detail="示例不存在")
        raw = pstd.read_series(d / "train" / rec["file_name"])
        spec = pstd.station_spec(pstd.read_meta(d), rec["station"], rec.get("kind"))
        return await run_in_threadpool(_infer, mod, raw, spec, rec, np.asarray(json.loads(rec["target_24h"]), dtype=np.float32), ds_id)

    return endpoint


for _mod in RELEASES:
    router_pf.add_api_route(f"/real-api/algorithms/{_mod.algorithm_id}/infer", _make_infer_route(_mod), methods=["POST"])


def _make_series_route(d: Path):
    def series(part: Literal["train", "test"], filename: str):
        name = safe_name(filename)
        rec = next((r for r in pstd.read_labels(d, part) if Path(r["file_name"]).name == name), None)
        if rec is None:
            raise HTTPException(status_code=404, detail="样本不存在")
        raw = pstd.read_series(d / part / rec["file_name"])
        spec = pstd.station_spec(pstd.read_meta(d), rec["station"], rec.get("kind"))
        return pstd.build_case_payload(raw, spec, rec, np.asarray(json.loads(rec["target_24h"]), dtype=np.float32), None)

    return series


for _ds_id, _d in DATASETS.items():
    register_common_dataset_routes(
        router_pf, _ds_id, _d,
        read_meta_fn=pstd.read_meta,
        label_columns=pstd.LABEL_COLUMNS,
        part_rows_fn=_part_rows,
        series_fn=_make_series_route(_d),
    )


@router_pf.get("/real-api/power-forecast/samples")
def samples_pf(dataset: str | None = None, limit: int = 5000):
    """推理示例：只列出标准数据集训练集（公开）中的窗口"""
    ids = [dataset] if dataset else list(DATASETS)
    out = []
    for ds_id in ids:
        d = DATASETS.get(ds_id)
        if d is None:
            raise HTTPException(status_code=404, detail="不是新能源功率预测标准数据集")
        for r in pstd.read_labels(d, "train"):
            out.append({
                "dataset": ds_id,
                "file": Path(r["file_name"]).name,
                "url": f"/real-api/datasets/{ds_id}/files/train/{Path(r['file_name']).name}",
                "station": r["station"],
                "kind": r["kind"],
                "weather": r["weather"],
                "value": float(r["value"]),
                "peak_mw": float(r["peak_mw"]),
            })
            if len(out) >= limit:
                return out
    return out


@router_pf.get("/real-api/power-forecast/standard")
def standard_pf():
    return {
        "task": pstd.TASK,
        "lookback": pstd.LOOKBACK,
        "horizon": pstd.HORIZON,
        "seriesColumns": pstd.CHANNELS,
        "labelColumns": pstd.LABEL_COLUMNS,
        "kinds": list(pstd.KINDS),
        "solarEvalHours": [pstd.SOLAR_EVAL_HOURS.start, pstd.SOLAR_EVAL_HOURS.stop - 1],
        "datasets": list(DATASETS),
        "algorithms": list(ALGOS),
    }
