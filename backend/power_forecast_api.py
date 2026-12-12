"""
新能源功率预测标准（power-forecast）的统一 API：数据集、评测基准、算法卡片、评测任务与推理（与 server_fault_api 同一模式）
"""
from __future__ import annotations

import csv
import io
import json
import threading
import time
from pathlib import Path
from types import ModuleType
from typing import Literal

import numpy as np
import torch
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

import power_forecast_std as pstd
import power_lgbm_autoreg
import power_lgbm_direct
import power_lgbm_hybrid
import power_registry
from eval_lock import EVAL_LOCK
from standards.validation import validate_metrics
from std_api_common import (
    EvalStore,
    cached_digest,
    cached_sha256_short,
    collect_benchmarks,
    discover_std_datasets,
    iso_now,
    register_common_dataset_routes,
    resolve_train_sample,
    safe_name,
)

ROOT = Path(__file__).resolve().parent
DATA_ROOT = ROOT / "data"
EVALS_PATH = ROOT / "state" / "power_forecast_evals.json"
EVALUATOR_ID = "power-forecast-std-evaluator"
EVALUATOR_VERSION = "v2.0.0"
BASE_IMAGE = "pytorch/pytorch:2.4.1-cuda12.4-cudnn9-runtime"

ALGORITHM_MODULES: list[ModuleType] = [
    power_registry,
    power_lgbm_hybrid,
    power_lgbm_direct,
    power_lgbm_autoreg,
]
ALGOS: dict[str, ModuleType] = {m.ALGO_ID: m for m in ALGORITHM_MODULES}

router_pf = APIRouter()
_STORE = EvalStore(EVALS_PATH, "ev-pf-")
_DATASET_CACHE: dict[tuple[str, int, int], dict] = {}
_load_evals = _STORE.load
_save_evals = _STORE.save


def _update(eval_id: str, log: str | None = None, **fields) -> None:
    with _STORE.lock:
        evals = _load_evals()
        for r in evals:
            if r["id"] == eval_id:
                r.update(fields)
                if log:
                    r["logs"].append(log)
        _save_evals(evals)


def discover_datasets() -> dict[str, Path]:
    return discover_std_datasets(DATA_ROOT, pstd.read_meta)


DATASETS = discover_datasets()


def _benchmarks() -> dict[str, tuple[dict, Path]]:
    return collect_benchmarks(DATASETS, pstd.read_meta)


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


def _benchmark_obj(meta: dict) -> dict:
    b = meta["benchmark"]
    return {
        "id": b["id"],
        "name": b["id"],
        "displayName": b["displayName"],
        "description": f"{meta['test']['files']:,} 个日前预测窗口，按装机容量考核",
        "task": pstd.TASK,
        "datasetId": meta["id"],
        "datasetVersion": "v1.0",
        "split": "test",
        "evaluator": EVALUATOR_ID,
        "evaluatorVersion": EVALUATOR_VERSION,
        "metrics": pstd.METRICS,
        "createdAt": meta.get("createdAt", iso_now()),
        "org": "Admin",
    }


def _run_eval(eval_id: str, algo_id: str, bench_id: str) -> None:
    mod = ALGOS[algo_id]
    _, d = _benchmarks()[bench_id]
    try:
        _update(eval_id, status="running", startedAt=iso_now(), progress=5)
        _update(eval_id, progress=10, log=f"[runner] 加载 {algo_id}@v1.0.0（{mod.device_label()}），按功率预测标准接口 predict_batch 调用")
        state = mod.load_state() or {}
        uses_gpu = torch.cuda.is_available() and not mod.device_label().startswith("CPU")
        with EVAL_LOCK:
            if uses_gpu:
                torch.cuda.reset_peak_memory_stats()
            res = pstd.evaluate(mod.predict_batch, d, history=state.get("history"), say=lambda p, m: _update(eval_id, progress=p, log=m))
            peak_gb = round(torch.cuda.max_memory_allocated() / 1024 ** 3, 3) if uses_gpu else None
        m, warnings = validate_metrics(pstd.TASK, res["metrics"])
        with _STORE.lock:
            evals = _load_evals()
            for r in evals:
                if r["id"] != eval_id and r["algorithmId"] == algo_id and r["benchmarkId"] == bench_id:
                    r["isLatestValid"] = False
            for r in evals:
                if r["id"] == eval_id:
                    r.update({
                        "status": "succeeded",
                        "progress": 100,
                        "finishedAt": iso_now(),
                        "metrics": m,
                        "perClass": res["perClass"],
                        "perClassLabel": res["perClassLabel"],
                        "durationSec": res["durationSec"],
                        "latencyMs": res["latencyMs"],
                        "peakGpuMemGB": peak_gb,
                        "isLatestValid": True,
                        "vizPowerForecast": {**res["vizPowerForecast"], "bestEpoch": state.get("best_epoch")},
                    })
                    base = res["vizPowerForecast"]["baselines"]
                    r["logs"].extend(warnings)
                    r["logs"].append("[done] 真实评测完成：" + "，".join(f"{x['label']}={m[x['key']]}{x['unit']}" for x in pstd.METRICS if x["key"] in m))
                    r["logs"].append("[done] 参照基线：" + "，".join(f"{b['name']} 准确率 {b['accuracy']}%" for b in base))
            _save_evals(evals)
    except Exception as exc:  # noqa: BLE001
        _update(eval_id, status="failed", finishedAt=iso_now(), error=str(exc), log=f"[error] 评测失败：{exc}")


def trigger_eval_pf(algorithm_id: str, algo_version: str, benchmark_id: str, submitted_by: str) -> dict | None:
    """功率预测标准算法 × 标准基准：发起真实评测；两者都不属于本标准时返回 None"""
    benches = _benchmarks()
    if algorithm_id not in ALGOS and benchmark_id not in benches:
        return None
    if algorithm_id not in ALGOS or benchmark_id not in benches:
        raise HTTPException(status_code=400, detail="算法与评测基准必须都符合新能源功率预测标准（power-forecast）")
    if algo_version != "v1.0.0":
        raise HTTPException(status_code=400, detail=f"{algorithm_id} 只有 v1.0.0 一个版本")
    mod = ALGOS[algorithm_id]
    meta, _ = benches[benchmark_id]
    with _STORE.lock:
        evals = _STORE.load()
        eval_id = f"ev-pf-{1001 + len(evals)}"
        run = {
            "id": eval_id,
            "algorithmId": algorithm_id,
            "algoVersion": algo_version,
            "benchmarkId": benchmark_id,
            "status": "queued",
            "progress": 0,
            "submittedBy": submitted_by,
            "submittedAt": iso_now(),
            "metrics": {},
            "imageDigest": cached_digest(mod.CODE_PATH, mod.WEIGHT_PATH),
            "weightsHash": cached_sha256_short(mod.WEIGHT_PATH),
            "evaluatorVersion": EVALUATOR_VERSION,
            "params": {
                "standard": pstd.TASK,
                "lookback_hours": pstd.LOOKBACK,
                "horizon_hours": pstd.HORIZON,
                "solar_eval_hours": f"{pstd.SOLAR_EVAL_HOURS.start}:00-{pstd.SOLAR_EVAL_HOURS.stop - 1}:00",
                "qualified_accuracy": pstd.QUALIFIED_ACC,
                "precision": "fp32",
            },
            "hardware": mod.device_label(),
            "datasetHash": meta["test"]["contentHash"],
            "isLatestValid": False,
            "logs": [f"[scheduler] 真实评测任务 {eval_id} 已入队：{algorithm_id}@{algo_version} × {benchmark_id}（{meta['id']}）"],
        }
        evals.insert(0, run)
        _STORE.save(evals)
    threading.Thread(target=_run_eval, args=(eval_id, algorithm_id, benchmark_id), daemon=True).start()
    return run


def list_evals_pf() -> list[dict]:
    return _STORE.load()


def find_eval_pf(eval_id: str) -> dict | None:
    return _STORE.find(eval_id)


def ensure_matrix_evals_pf() -> None:
    _STORE.ensure_matrix_evals(ALGOS, _benchmarks, trigger_eval_pf)


def _algorithm_obj(mod: ModuleType, evals: list[dict], benches: dict) -> dict:
    card = mod.CARD
    state = mod.load_state() or {}
    org, name = mod.ALGO_ID.split("/", 1)
    wbytes = mod.WEIGHT_PATH.stat().st_size if mod.WEIGHT_PATH.exists() else 0
    rows = []
    for bench_id, (meta, _) in benches.items():
        ev = next((e for e in evals if e["algorithmId"] == mod.ALGO_ID and e["benchmarkId"] == bench_id and e.get("isLatestValid")), None)
        if ev:
            m = ev["metrics"]
            base = {b["key"]: b["accuracy"] for b in ev.get("vizPowerForecast", {}).get("baselines", [])}
            rows.append(f"| {meta['benchmark']['displayName']} | {m.get('accuracy_rate', '—')} | {m.get('nrmse', '—')} | {m.get('skill', '—')} | {base.get('nominal', '—')} | {base.get('persistence', '—')} |")
    table = (
        "\n## 标准评测结果（新能源功率预测标准，同一评测器）\n\n| 评测基准 | 考核准确率 % | NRMSE % | 相对 NWP 基线提升 % | 基线：NWP + 名义曲线 % | 基线：持续法 % |\n| --- | --- | --- | --- | --- | --- |\n" + "\n".join(rows) + "\n"
        if rows else ""
    )
    readme = card["readme"].rstrip() + "\n" + table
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
    whash = cached_sha256_short(mod.WEIGHT_PATH)
    return {
        "id": mod.ALGO_ID,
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
        "evalCount": sum(1 for e in evals if e["algorithmId"] == mod.ALGO_ID),
        "downloads": card.get("downloads", 1),
        "updatedAt": trained,
        "files": [
            {"path": card["codeFile"], "size": mod.CODE_PATH.stat().st_size, "kind": "code"},
            {"path": f"weights/{mod.WEIGHT_PATH.name}", "size": wbytes, "kind": "weights"},
            {"path": "algo.yaml", "size": len(algo_yaml.encode("utf-8")), "kind": "config"},
            {"path": "README.md", "size": len(readme.encode("utf-8")), "kind": "doc"},
        ],
        "versions": [{
            "version": "v1.0.0",
            "status": "ready",
            "createdAt": trained,
            "createdBy": "admin",
            "changelog": card["changelog"],
            "imageDigest": cached_digest(mod.CODE_PATH, mod.WEIGHT_PATH),
            "weightsHash": whash,
            "weightsSize": wbytes,
            "baseImage": base_image,
            "gpuMem": card.get("gpuMem", 0.1),
            "buildLog": [
                f"[build] 加载底座镜像 {base_image}",
                f"[build] 校验权重文件 {mod.WEIGHT_PATH.name}（{wbytes:,} B，{whash}）通过",
                "[build] 功率预测标准接口自检：predict_batch([N, 24, 9], specs) -> [N, 24] MW",
            ],
        }],
    }


def bootstrap_pf() -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    benches = _benchmarks()
    evals = _STORE.load_cached()
    return (
        [_algorithm_obj(m, evals, benches) for m in ALGORITHM_MODULES if m.WEIGHT_PATH.exists()],
        [_dataset_obj(i, d) for i, d in DATASETS.items()],
        [_benchmark_obj(meta) for meta, _ in benches.values()],
        evals,
    )


def _infer(mod: ModuleType, raw: np.ndarray, spec: dict, meta: dict, gt: np.ndarray | None, dataset_id: str | None) -> dict:
    t0 = time.perf_counter()
    pred = np.asarray(mod.predict_batch(raw[None], [spec]), dtype=np.float64)[0]
    latency = round((time.perf_counter() - t0) * 1000, 2)
    case = pstd.build_case_payload(raw, spec, meta, gt, pred)
    return {
        "device": mod.device_label(),
        "latencyMs": latency,
        "queuedMs": 0,
        "raw": {
            "algorithm": mod.ALGO_ID,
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


def _make_infer_route(mod: ModuleType):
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
            return _infer(mod, raw, {"kind": kind, "capacity_mw": float(capacity_mw)}, {"file_name": file.filename or "upload.csv", "station": "上传场站"}, None, None)
        if not sample_path:
            raise HTTPException(status_code=400, detail="请上传标准 CSV 或选择训练集示例")
        ds_id, d, fname = resolve_train_sample(sample_path, DATASETS)
        rec = next((r for r in pstd.read_labels(d, "train") if Path(r["file_name"]).name == fname), None)
        if rec is None:
            raise HTTPException(status_code=404, detail="示例不存在")
        raw = pstd.read_series(d / "train" / rec["file_name"])
        spec = pstd.station_spec(pstd.read_meta(d), rec["station"], rec.get("kind"))
        return _infer(mod, raw, spec, rec, np.asarray(json.loads(rec["target_24h"]), dtype=np.float32), ds_id)

    return endpoint


for _mod in ALGORITHM_MODULES:
    router_pf.add_api_route(f"/real-api/algorithms/{_mod.ALGO_ID}/infer", _make_infer_route(_mod), methods=["POST"])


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
        "metrics": pstd.METRICS,
        "datasets": list(DATASETS),
        "algorithms": list(ALGOS),
    }
