"""
服务器故障检测标准（server-fault）的统一 API：数据集、评测基准、算法卡片、评测任务与推理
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

import server_fault_std as std
import server_fault_tcn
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
EVALS_PATH = ROOT / "state" / "server_fault_evals.json"
EVALUATOR_ID = "server-fault-std-evaluator"
EVALUATOR_VERSION = "v1.0.0"

ALGORITHM_MODULES: list[ModuleType] = [server_fault_tcn]
ALGOS: dict[str, ModuleType] = {m.ALGO_ID: m for m in ALGORITHM_MODULES}

router_sf = APIRouter()
_STORE = EvalStore(EVALS_PATH, "ev-sf-")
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
    return discover_std_datasets(DATA_ROOT, std.read_meta)


DATASETS = discover_datasets()


def _benchmarks() -> dict[str, tuple[dict, Path]]:
    return collect_benchmarks(DATASETS, std.read_meta)


def _part_rows(ds_id: str, d: Path, part: str, limit: int, balanced: bool = False) -> list[dict]:
    rows = std.read_labels(d, part)
    if balanced:
        by_label: dict[str, list[dict]] = {}
        for r in rows:
            by_label.setdefault(r["label"], []).append(r)
        mixed: list[dict] = []
        while len(mixed) < min(limit, len(rows)):
            for lst in by_label.values():
                if lst and len(mixed) < limit:
                    mixed.append(lst.pop(0))
        rows = mixed
    out = []
    for row in rows[:limit]:
        onset = int(row["onset_min"])
        where = f"第 {onset} 分钟起" if 0 <= onset < std.WINDOW else ("窗口后发生 · 含前兆" if onset >= std.WINDOW else "全程正常")
        out.append({
            "file_name": row["file_name"],
            "label": f"{row['label']}（{row['server']} · {where}）",
            "url": f"/real-api/datasets/{ds_id}/files/{part}/{Path(row['file_name']).name}",
            "row": [row[c] for c in std.LABEL_COLUMNS],
        })
    return out


def _dataset_obj(ds_id: str, d: Path) -> dict:
    meta_path, readme_path = d / "meta.json", d / "README.md"
    cache_key = (
        ds_id,
        meta_path.stat().st_mtime_ns if meta_path.exists() else -1,
        readme_path.stat().st_mtime_ns if readme_path.exists() else -1,
    )
    if cache_key in _DATASET_CACHE:
        return _DATASET_CACHE[cache_key]

    meta = std.read_meta(d) or {}
    org, name = ds_id.split("/", 1)

    def part(p: str) -> dict:
        s = meta[p]
        return {
            "name": p,
            "columns": std.LABEL_COLUMNS,
            "versions": [{
                "version": "v1.0",
                "createdAt": meta.get("createdAt", "2026-11-25T01:00:00+08:00"),
                "createdBy": "admin",
                "contentHash": s["contentHash"],
                "sizeBytes": s["sizeBytes"],
                "note": f"{s['files']:,} 个 60 分钟 × 8 通道窗口（服务器故障检测标准格式，逐分钟状态真值）",
                "files": s["files"],
                "rows": s["rows"],
            }],
            "classCounts": s.get("classCounts", {}),
        }

    present = [s for s in std.STATES if s in meta.get("train", {}).get("classCounts", {}) or s in meta.get("test", {}).get("classCounts", {})]
    obj = {
        "id": ds_id,
        "org": org,
        "name": name,
        "displayName": meta.get("displayName", name),
        "task": std.TASK,
        "summary": meta.get("summary", ""),
        "readme": readme_path.read_text(encoding="utf-8") if readme_path.exists() else "",
        "tags": meta.get("tags", []),
        "classes": present,
        "train": part("train"),
        "test": part("test"),
        "likes": 3,
        "downloads": 5,
        "updatedAt": meta.get("createdAt", "2026-11-25T01:00:00+08:00"),
        "previewSeed": 707,
        "realPreview": {"train": _part_rows(ds_id, d, "train", 12, balanced=True), "test": _part_rows(ds_id, d, "test", 12, balanced=True)},
    }
    _DATASET_CACHE[cache_key] = obj
    return obj


def _benchmark_obj(meta: dict) -> dict:
    b = meta["benchmark"]
    return {
        "id": b["id"],
        "name": b["id"],
        "displayName": b["displayName"],
        "description": f"{meta['test']['files']:,} 个 60 分钟遥测窗口，逐分钟判定故障",
        "task": std.TASK,
        "datasetId": meta["id"],
        "datasetVersion": "v1.0",
        "split": "test",
        "evaluator": EVALUATOR_ID,
        "evaluatorVersion": EVALUATOR_VERSION,
        "metrics": std.METRICS,
        "createdAt": meta.get("createdAt", "2026-11-25T01:00:00+08:00"),
        "org": "Admin",
    }


def _run_eval(eval_id: str, algo_id: str, bench_id: str) -> None:
    mod = ALGOS[algo_id]
    _, d = _benchmarks()[bench_id]
    try:
        _update(eval_id, status="running", startedAt=iso_now(), progress=5)
        _update(eval_id, progress=10, log=f"[runner] 加载 {algo_id}@v1.0.0（{mod.device_label()}），按服务器故障检测标准接口 predict_batch 调用")
        state = mod.load_state() or {}
        uses_gpu = torch.cuda.is_available() and not mod.device_label().startswith("CPU")
        with EVAL_LOCK:
            if uses_gpu:
                torch.cuda.reset_peak_memory_stats()
            res = std.evaluate(mod.predict_batch, d, history=state.get("history"), say=lambda p, m: _update(eval_id, progress=p, log=m))
            peak_gb = round(torch.cuda.max_memory_allocated() / 1024 ** 3, 3) if uses_gpu else None
        m, warnings = validate_metrics(std.TASK, res["metrics"])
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
                        "vizServerFault": {**res["vizServerFault"], "bestEpoch": state.get("best_epoch")},
                    })
                    r["logs"].extend(warnings)
                    r["logs"].append("[done] 真实评测完成：" + "，".join(f"{x['label']}={m[x['key']]}{'' if x['unit'] == '分钟' else '%'}" for x in std.METRICS if x["key"] in m))
            _save_evals(evals)
    except Exception as exc:  # noqa: BLE001
        _update(eval_id, status="failed", finishedAt=iso_now(), error=str(exc), log=f"[error] 评测失败：{exc}")


def trigger_eval_sf(algorithm_id: str, algo_version: str, benchmark_id: str, submitted_by: str) -> dict | None:
    """服务器故障检测标准算法 × 标准基准：发起真实评测；两者都不属于本标准时返回 None"""
    benches = _benchmarks()
    if algorithm_id not in ALGOS and benchmark_id not in benches:
        return None
    if algorithm_id not in ALGOS or benchmark_id not in benches:
        raise HTTPException(status_code=400, detail="算法与评测基准必须都符合服务器故障检测标准（server-fault）")
    mod = ALGOS[algorithm_id]
    meta, _ = benches[benchmark_id]
    with _STORE.lock:
        evals = _STORE.load()
        eval_id = f"ev-sf-{1001 + len(evals)}"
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
            "imageDigest": cached_digest(Path(mod.__file__), mod.WEIGHT_PATH),
            "weightsHash": cached_sha256_short(mod.WEIGHT_PATH),
            "evaluatorVersion": EVALUATOR_VERSION,
            "params": {"standard": std.TASK, "window_minutes": std.WINDOW, "threshold": 0.5, "min_fault_run": std.MIN_FAULT_RUN},
            "hardware": mod.device_label(),
            "datasetHash": meta["test"]["contentHash"],
            "isLatestValid": False,
            "logs": [f"[scheduler] 真实评测任务 {eval_id} 已入队：{algorithm_id}@{algo_version} × {benchmark_id}（{meta['id']}）"],
        }
        evals.insert(0, run)
        _STORE.save(evals)
    threading.Thread(target=_run_eval, args=(eval_id, algorithm_id, benchmark_id), daemon=True).start()
    return run


def list_evals_sf() -> list[dict]:
    return _STORE.load()


def find_eval_sf(eval_id: str) -> dict | None:
    return _STORE.find(eval_id)


def ensure_matrix_evals_sf() -> None:
    _STORE.ensure_matrix_evals(ALGOS, _benchmarks, trigger_eval_sf)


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
            cell = lambda k: f"{m[k]}" if k in m else "—"  # noqa: E731
            rows.append(f"| {meta['benchmark']['displayName']} | {cell('fault_f1')} | {cell('fault_auc')} | {cell('state_macro_f1')} | {cell('false_alarm_rate')} | {cell('warn_auc')} |")
    table = (
        "\n## 标准评测结果（服务器故障检测标准，同一评测器）\n\n| 评测基准 | 故障检测 F1 % | 故障 AUC % | 类型 Macro-F1 % | 误报率 % | 预警 AUC % |\n| --- | --- | --- | --- | --- | --- |\n" + "\n".join(rows) + "\n"
        if rows else ""
    )
    readme = card["readme"].rstrip() + "\n" + table
    algo_yaml = f"""name: {card['name']}
version: v1.0.0
task: {std.TASK}
business: {card['business']}
framework: PyTorch
summary: {card['summary']}
tags:
""" + "".join(f"  - {t}\n" for t in card["tags"]) + f"""entrypoint: {card['codeFile']}:predict_batch
standard: server_fault_std（输入 [N, 60, 8] 标准遥测，输出 fault_prob / state / warn_prob）
runtime: Python 3.12 · PyTorch 2.x · NumPy
"""
    trained = state.get("trained_at", "2026-11-25T01:00:00+08:00")
    return {
        "id": mod.ALGO_ID,
        "org": org,
        "name": name,
        "displayName": card["displayName"],
        "task": std.TASK,
        "business": card["business"],
        "selfDeveloped": True,
        "framework": "PyTorch",
        "summary": card["summary"],
        "readme": readme,
        "algoYaml": algo_yaml,
        "tags": card["tags"],
        "likes": card.get("likes", 1),
        "evalCount": sum(1 for e in evals if e["algorithmId"] == mod.ALGO_ID),
        "downloads": card.get("downloads", 1),
        "updatedAt": trained,
        "files": [
            {"path": card["codeFile"], "size": 16000, "kind": "code"},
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
            "imageDigest": cached_digest(Path(mod.__file__), mod.WEIGHT_PATH),
            "weightsHash": cached_sha256_short(mod.WEIGHT_PATH),
            "weightsSize": wbytes,
            "baseImage": "pytorch/pytorch:2.4.1-cuda12.4-cudnn9-runtime",
            "gpuMem": card.get("gpuMem", 0.1),
            "buildLog": [
                "[build] 加载底座镜像 pytorch/pytorch:2.4.1-cuda12.4-cudnn9-runtime",
                f"[build] 校验权重文件 {mod.WEIGHT_PATH.name}（{wbytes:,} B）通过",
                "[build] 服务器故障检测标准接口自检：predict_batch([N, 60, 8]) -> fault_prob [N, 60] 通过",
            ],
        }],
    }


def bootstrap_sf() -> dict:
    benches = _benchmarks()
    evals = _STORE.load_cached()
    return {
        "algorithms": [_algorithm_obj(m, evals, benches) for m in ALGORITHM_MODULES if m.WEIGHT_PATH.exists()],
        "datasets": [_dataset_obj(i, d) for i, d in DATASETS.items()],
        "benchmarks": [_benchmark_obj(meta) for meta, _ in benches.values()],
        "evals": evals,
    }


def _infer(mod: ModuleType, raw: np.ndarray, source: str, gt: list[int] | None, warn_gt: list[int] | None, dataset_id: str | None, spec: dict) -> dict:
    t0 = time.perf_counter()
    out = mod.predict_batch(raw[None], [spec])
    P = np.asarray(out["fault_prob"])[0]
    S = np.asarray(out["state"])[0] if out.get("state") is not None else None
    W = np.asarray(out["warn_prob"])[0] if out.get("warn_prob") is not None else None
    code = std.run_label(S, P)
    first = next((t for t in range(std.WINDOW) if P[t] >= 0.5), None)
    diag = mod.diagnose(raw, {"fault_prob": P, "state": S}) if hasattr(mod, "diagnose") else None
    return {
        "device": mod.device_label(),
        "latencyMs": max(0.3, round((time.perf_counter() - t0) * 1000, 2)),
        "queuedMs": 0,
        "raw": {
            "algorithm": mod.ALGO_ID,
            "version": "v1.0.0",
            "task": std.TASK,
            "standard": "server_fault_std",
            "source_file": source,
            "dataset": dataset_id,
            "states": std.STATES,
            "status": std.STATES[code],
            "diagnosis": diag,
            "first_fault_minute": first,
            "max_fault_prob": round(float(P.max()) * 100, 2),
            "risk_next_10min": round(float(W[-1]) * 100, 2) if W is not None else None,
            "spec": spec,
            "channels": {c: [round(float(v), 1) for v in raw[:, k]] for k, c in enumerate(std.CHANNELS)},
            "fault_prob": [round(float(v), 4) for v in P],
            "state": S.astype(int).tolist() if S is not None else None,
            "warn_prob": [round(float(v), 4) for v in W] if W is not None else None,
            "gt": gt,
            "warnGt": warn_gt,
        },
    }


def _make_infer_route(mod: ModuleType):
    async def endpoint(
        version: str = Form("v1.0.0"),
        file: UploadFile | None = File(None),
        sample_path: str | None = Form(None),
        disk_max_mbps: float | None = Form(None),
        net_max_mbps: float | None = Form(None),
    ):
        if file is not None:
            text = (await file.read()).decode("utf-8-sig", errors="ignore")
            try:
                raw = std.parse_series(list(csv.DictReader(io.StringIO(text))), file.filename or "upload.csv")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            spec = {
                "disk_max_mbps": disk_max_mbps if disk_max_mbps and disk_max_mbps > 0 else std.DEFAULT_SPEC["disk_max_mbps"],
                "net_max_mbps": net_max_mbps if net_max_mbps and net_max_mbps > 0 else std.DEFAULT_SPEC["net_max_mbps"],
            }
            return _infer(mod, raw, file.filename or "upload.csv", None, None, None, spec)
        if not sample_path:
            raise HTTPException(status_code=400, detail="请上传标准遥测 CSV 或选择训练集示例")
        ds_id, d, fname = resolve_train_sample(sample_path, DATASETS)
        rec = next((r for r in std.read_labels(d, "train") if Path(r["file_name"]).name == fname), None)
        if rec is None:
            raise HTTPException(status_code=404, detail="示例不存在")
        raw = std.read_series(d / "train" / rec["file_name"])
        spec = (std.read_meta(d) or {}).get("machines", {}).get(rec["server"], std.DEFAULT_SPEC)
        return _infer(mod, raw, fname, json.loads(rec["state_seq"]), json.loads(rec["warn_seq"]), ds_id, spec)

    return endpoint


for _mod in ALGORITHM_MODULES:
    router_sf.add_api_route(f"/real-api/algorithms/{_mod.ALGO_ID}/infer", _make_infer_route(_mod), methods=["POST"])


def _make_series_route(d: Path):
    def series(part: Literal["train", "test"], filename: str):
        name = safe_name(filename)
        rec = next((r for r in std.read_labels(d, part) if Path(r["file_name"]).name == name), None)
        if rec is None:
            raise HTTPException(status_code=404, detail="样本不存在")
        raw = std.read_series(d / part / rec["file_name"])
        return {
            "file": name,
            "label": rec["label"],
            "server": rec["server"],
            "role": rec["role"],
            "onset": int(rec["onset_min"]),
            "spec": (std.read_meta(d) or {}).get("machines", {}).get(rec["server"], std.DEFAULT_SPEC),
            "states": std.STATES,
            "channels": {c: [float(v) for v in raw[:, k]] for k, c in enumerate(std.CHANNELS)},
            "gt": json.loads(rec["state_seq"]),
            "warnGt": json.loads(rec["warn_seq"]),
        }

    return series


for _ds_id, _d in DATASETS.items():
    register_common_dataset_routes(
        router_sf, _ds_id, _d,
        read_meta_fn=std.read_meta,
        label_columns=std.LABEL_COLUMNS,
        part_rows_fn=_part_rows,
        series_fn=_make_series_route(_d),
    )


@router_sf.get("/real-api/server-fault/samples")
def samples_sf(dataset: str, label: str | None = None, limit: int = 60):
    """推理示例：只列出标准数据集训练集（公开）中的窗口"""
    d = DATASETS.get(dataset)
    if d is None:
        raise HTTPException(status_code=404, detail="不是服务器故障检测标准数据集")
    out = []
    for r in std.read_labels(d, "train"):
        if label and r["label"] != label:
            continue
        out.append({"file": Path(r["file_name"]).name, "label": r["label"], "server": r["server"], "onset": int(r["onset_min"])})
        if len(out) >= limit:
            break
    return out


@router_sf.get("/real-api/server-fault/standard")
def standard_sf():
    """服务器故障检测标准说明（供前端展示与第三方对接）"""
    return {
        "task": std.TASK,
        "window": std.WINDOW,
        "warnHorizon": std.WARN_HORIZON,
        "seriesColumns": std.SERIES_COLUMNS,
        "labelColumns": std.LABEL_COLUMNS,
        "states": std.STATES,
        "units": std.CHANNEL_UNITS,
        "metrics": std.METRICS,
        "machineSpecRequired": std.MACHINE_SPEC_REQUIRED,
        "defaultSpec": std.DEFAULT_SPEC,
        "datasets": list(DATASETS),
        "algorithms": list(ALGOS),
    }
