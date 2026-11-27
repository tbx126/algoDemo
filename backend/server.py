"""
AlgoHub 真实后端服务（FastAPI + PyTorch）：
为猫狗识别算法（Admin/cat-dog-classifier）、猫狗数据集（Admin/cat-dog-dataset）
与猫狗评测基准（cat-dog-cls-bench）提供完全真实的：
  - 数据集图片与 labels.csv 读取、真实 ZIP 打包下载
  - 多版本模型在线推理（v1.0.0 / v2.0.0 / v3.0.0 真实前向推理）
  - 异步真实测试集评测与进度查询

共享状态见 app_state.py，内置资产卡片构造见 builtin_catalog.py。
"""
from __future__ import annotations

import json
import threading
import zipfile
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app_state import (
    OCR_DATA_DIR,
    _STATE_LOCK,
    iso_now,
    load_dataset_meta,
    load_dehaze_meta,
    load_dehaze_state,
    load_ocr_meta,
    load_state,
    save_dehaze_state,
    save_state,
)
from builtin_catalog import (
    build_dehaze_algorithms,
    build_dehaze_benchmark,
    build_dehaze_dataset,
    build_ocr_dataset,
    build_random_algorithm,
    build_real_algorithm,
    build_real_benchmark,
    build_real_dataset,
    read_dehaze_part_rows,
    read_ocr_part_rows,
    read_part_rows,
)
from model_registry import (
    DATA_DIR,
    VERSION_SPECS,
    evaluate_random_on_test,
    evaluate_version_on_test,
    hardware_label,
    infer_image_bytes,
    infer_random,
    warm_containers,
)
from dehaze_registry import (
    DEHAZE_ALGOS,
    DEHAZE_DATA_DIR,
    evaluate_dehaze_on_test,
    infer_dehaze_bytes,
)
from custom_registry import (
    CUSTOM_DATA_ROOT,
    CUSTOM_MODELS_ROOT,
    _CUSTOM_LOCK,
    build_template_algorithm_zip,
    build_template_dataset_zip,
    build_template_evaluator_py,
    create_custom_benchmark,
    infer_custom_algorithm,
    load_custom_state,
    read_custom_dataset_rows,
    run_unified_evaluation,
    safe_slug,
    save_custom_algorithm,
    save_custom_dataset_part,
    save_custom_state,
    validate_algorithm_package,
    validate_dataset_zip,
)
from eval_lock import EVAL_LOCK
from studio_engine import (
    generate_pipeline_predictor_code,
    publish_studio_pipeline,
    run_studio_batch_eval,
    run_studio_sample,
)
from power_forecast_api import (  # 新能源短期功率预测标准
    bootstrap_pf,
    ensure_matrix_evals_pf,
    find_eval_pf,
    list_evals_pf,
    router_pf,
    trigger_eval_pf,
)
from server_fault_api import (  # 服务器故障检测标准（全部标准算法与数据集）
    bootstrap_sf,
    ensure_matrix_evals_sf,
    find_eval_sf,
    list_evals_sf,
    router_sf,
    trigger_eval_sf,
)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """服务启动时在后台补齐 SF/PF 标准的「全部算法 × 全部基准」矩阵评测。

    放在 lifespan 而不是模块顶层：仅 import server（测试、脚本）时不会启动后台评测线程。
    """
    ensure_matrix_evals_sf()
    ensure_matrix_evals_pf()
    yield


app = FastAPI(title="AlgoHub Real Backend", version="0.1.0", lifespan=_lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
# 服务器故障检测标准 & 功率预测标准路由：必须先于通用 /real-api/algorithms/Admin/{algo_name}/infer 注册
app.include_router(router_sf)
app.include_router(router_pf)


@app.get("/real-api/health")
def health():
    return {"ok": True, "hardware": hardware_label(), "warmContainers": warm_containers()}


@app.get("/real-api/bootstrap")
def bootstrap():
    with _STATE_LOCK:
        state = load_state()
        dstate = load_dehaze_state()
    meta = load_dataset_meta()
    dmeta = load_dehaze_meta()
    ometa = load_ocr_meta()
    cat_dog = build_real_algorithm(state)
    rand_algo = build_random_algorithm(state)
    cat_dog_ds = build_real_dataset(meta)
    cat_dog_bench = build_real_benchmark(meta)

    algorithms = [cat_dog]
    datasets = [cat_dog_ds]
    benchmarks = [cat_dog_bench]
    evals = list(state["evals"])

    if dstate and dmeta:
        algorithms.extend(build_dehaze_algorithms(dstate, dmeta))
        datasets.append(build_dehaze_dataset(dmeta))
        benchmarks.append(build_dehaze_benchmark(dmeta))
        evals.extend(dstate["evals"])

    if ometa:
        datasets.append(build_ocr_dataset(ometa))

    pf_algos, pf_dss, pf_benches, pf_evals = bootstrap_pf()  # 功率预测标准
    algorithms.extend(pf_algos)
    datasets.extend(pf_dss)
    benchmarks.extend(pf_benches)
    evals.extend(pf_evals)

    sf = bootstrap_sf()  # 服务器故障检测标准
    algorithms.extend(sf["algorithms"])
    datasets.extend(sf["datasets"])
    benchmarks.extend(sf["benchmarks"])
    evals.extend(sf["evals"])

    algorithms.append(rand_algo)

    with _CUSTOM_LOCK:
        cstate = load_custom_state()
    algorithms = list(cstate["algorithms"]) + algorithms
    datasets = list(cstate["datasets"]) + datasets
    benchmarks = list(cstate["benchmarks"]) + benchmarks
    evals = list(cstate["evals"]) + evals

    return {
        "algorithm": cat_dog,
        "algorithms": algorithms,
        "dataset": cat_dog_ds,
        "datasets": datasets,
        "benchmark": cat_dog_bench,
        "benchmarks": benchmarks,
        "evals": evals,
        "realAlgoIds": [a["id"] for a in algorithms],
        "realDatasetIds": [d["id"] for d in datasets],
        "realBenchmarkIds": [b["id"] for b in benchmarks],
        "warmContainers": warm_containers(),
    }


@app.get("/real-api/datasets/Admin/cat-dog-dataset/part/{part}")
def get_dataset_part(part: Literal["train", "test"], limit: int = 200):
    meta = load_dataset_meta()
    rows = read_part_rows(part, limit=max(1, min(limit, 500)))
    return {
        "part": part,
        "columns": ["file_name", "label"],
        "total": meta[part]["files"],
        "rows": rows,
    }


@app.get("/real-api/datasets/Admin/cat-dog-dataset/files/{part}/{filename}")
def get_dataset_file(part: Literal["train", "test"], filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    path = DATA_DIR / part / "images" / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="图片不存在")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/real-api/datasets/Admin/cat-dog-dataset/download/{part}")
def download_dataset_part(part: Literal["train", "test"]):
    part_dir = DATA_DIR / part
    if not part_dir.exists():
        raise HTTPException(status_code=404, detail="数据集分片不存在")
    zip_path = DATA_DIR / f"cat-dog-dataset-{part}-v1.0.zip"
    if not zip_path.exists():
        tmp = zip_path.with_suffix(".zip.tmp")
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zf:
            csv_path = part_dir / "labels.csv"
            if csv_path.exists():
                zf.write(csv_path, arcname=f"{part}/labels.csv")
            for img in sorted((part_dir / "images").glob("*.jpg")):
                zf.write(img, arcname=f"{part}/images/{img.name}")
        tmp.replace(zip_path)
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"cat-dog-dataset-{part}-v1.0.zip",
    )


@app.get("/real-api/datasets/Admin/dehaze-dataset/part/{part}")
def get_dehaze_dataset_part(part: Literal["train", "test"], limit: int = 200):
    dmeta = load_dehaze_meta()
    if not dmeta:
        raise HTTPException(status_code=503, detail="去雾数据集尚未初始化")
    rows = read_dehaze_part_rows(part, limit=max(1, min(limit, 500)))
    return {
        "part": part,
        "columns": ["file_name", "clear_file", "beta", "airlight"],
        "total": dmeta[part]["files"],
        "rows": rows,
    }


@app.get("/real-api/datasets/Admin/dehaze-dataset/files/{part}/{filename}")
def get_dehaze_dataset_file(part: Literal["train", "test"], filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    path = DEHAZE_DATA_DIR / part / "images" / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="图片不存在")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/real-api/datasets/Admin/dehaze-dataset/clear/{part}/{filename}")
def get_dehaze_clear_file(part: Literal["train", "test"], filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    path = DEHAZE_DATA_DIR / part / "clear" / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="清晰真值图不存在")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/real-api/datasets/Admin/dehaze-dataset/download/{part}")
def download_dehaze_dataset_part(part: Literal["train", "test"]):
    part_dir = DEHAZE_DATA_DIR / part
    if not part_dir.exists():
        raise HTTPException(status_code=404, detail="去雾数据集分片不存在")
    zip_path = DEHAZE_DATA_DIR / f"dehaze-dataset-{part}-v1.0.zip"
    if not zip_path.exists():
        tmp = zip_path.with_suffix(".zip.tmp")
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zf:
            csv_path = part_dir / "labels.csv"
            if csv_path.exists():
                zf.write(csv_path, arcname=f"{part}/labels.csv")
            for sub in ("images", "clear"):
                for img in sorted((part_dir / sub).glob("*.jpg")):
                    zf.write(img, arcname=f"{part}/{sub}/{img.name}")
        tmp.replace(zip_path)
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"dehaze-dataset-{part}-v1.0.zip",
    )


@app.get("/real-api/datasets/Admin/sroie-ocr-dataset/part/{part}")
def get_ocr_dataset_part(part: Literal["train", "test"], limit: int = 200):
    ometa = load_ocr_meta()
    if not ometa:
        raise HTTPException(status_code=503, detail="OCR 数据集尚未初始化，请先运行 prepare_ocr_dataset.py")
    rows = read_ocr_part_rows(part, limit=max(1, min(limit, 500)))
    return {
        "part": part,
        "columns": ["file_name", "text", "category", "source_receipt"],
        "total": ometa[part]["files"],
        "rows": rows,
    }


@app.get("/real-api/datasets/Admin/sroie-ocr-dataset/files/{part}/{filename}")
def get_ocr_dataset_file(part: Literal["train", "test"], filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    path = OCR_DATA_DIR / part / "images" / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="图片不存在")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/real-api/datasets/Admin/sroie-ocr-dataset/download/{part}")
def download_ocr_dataset_part(part: Literal["train", "test"]):
    part_dir = OCR_DATA_DIR / part
    if not part_dir.exists():
        raise HTTPException(status_code=404, detail="OCR 数据集分片不存在")
    zip_path = OCR_DATA_DIR / f"sroie-ocr-dataset-{part}-v1.0.zip"
    if not zip_path.exists():
        tmp = zip_path.with_suffix(".zip.tmp")
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zf:
            csv_path = part_dir / "labels.csv"
            if csv_path.exists():
                zf.write(csv_path, arcname=f"{part}/labels.csv")
            for img in sorted((part_dir / "images").glob("*.jpg")):
                zf.write(img, arcname=f"{part}/images/{img.name}")
        tmp.replace(zip_path)
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"sroie-ocr-dataset-{part}-v1.0.zip",
    )


@app.post("/real-api/algorithms/Admin/random/infer")
async def infer_random_endpoint(
    task: str = Form("image-classification"),
    labels: str | None = Form(None),
):
    lbls = [x.strip() for x in labels.split(",") if x.strip()] if labels else None
    return infer_random(task=task, labels=lbls)


@app.post("/real-api/algorithms/Admin/cat-dog-classifier/infer")
async def infer_cat_dog(
    version: str = Form(...),
    file: UploadFile | None = File(None),
    sample_path: str | None = Form(None),
):
    if version not in VERSION_SPECS:
        raise HTTPException(status_code=400, detail=f"不支持的版本：{version}")
    if file is not None:
        raw = await file.read()
    elif sample_path:
        # 形如 /real-api/datasets/Admin/cat-dog-dataset/files/train/train_cat_0001.jpg
        parts = sample_path.strip("/").split("/")
        if len(parts) >= 2 and parts[-2] in ("train", "test"):
            p = DATA_DIR / parts[-2] / "images" / parts[-1]
            if not p.exists():
                raise HTTPException(status_code=404, detail="示例图片不存在")
            raw = p.read_bytes()
        else:
            raise HTTPException(status_code=400, detail="无效的示例图片路径")
    else:
        raise HTTPException(status_code=400, detail="请上传图片或选择示例图片")

    try:
        return infer_image_bytes(version, raw)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"推理失败：{exc}")


@app.post("/real-api/algorithms/Admin/{algo_name}/infer")
async def infer_dehaze_algo(
    algo_name: str,
    version: str = Form("v1.0.0"),
    file: UploadFile | None = File(None),
    sample_path: str | None = Form(None),
):
    algo_id = f"Admin/{algo_name}"
    if algo_id not in DEHAZE_ALGOS:
        return await infer_custom_algorithm_endpoint("Admin", algo_name, version=version, file=file, sample_path=sample_path)
    if file is not None:
        raw = await file.read()
    elif sample_path:
        clean_path = sample_path.split("?", 1)[0]
        parts = clean_path.strip("/").split("/")
        if len(parts) >= 2 and parts[-2] in ("train", "test"):
            p = DEHAZE_DATA_DIR / parts[-2] / "images" / parts[-1]
            if not p.exists():
                raise HTTPException(status_code=404, detail="示例雾图不存在")
            raw = p.read_bytes()
        else:
            raise HTTPException(status_code=400, detail="无效的示例图片路径")
    else:
        raise HTTPException(status_code=400, detail="请上传有雾图片或选择示例图片")

    try:
        return infer_dehaze_bytes(algo_id, raw)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"去雾推理失败：{exc}")


class EvalRequest(BaseModel):
    algorithmId: str
    algoVersion: str
    benchmarkId: str
    submittedBy: str = "admin"


# 评测任务生命周期状态常量
EVAL_STATUS_QUEUED = "queued"
EVAL_STATUS_RUNNING = "running"
EVAL_STATUS_SUCCEEDED = "succeeded"
EVAL_STATUS_FAILED = "failed"

# 各评测通道的评测记录 ID 前缀
EVAL_ID_PREFIX_CAT_DOG = "ev-real-"
EVAL_ID_PREFIX_DEHAZE = "ev-dehaze-"
EVAL_ID_PREFIX_CUSTOM = "ev-custom-"

# 内置随机基线算法的固定镜像摘要与权重哈希占位值
RANDOM_IMAGE_DIGEST = "sha256:random0000000000000000000000000000000000000000000000000000000001"
RANDOM_WEIGHTS_HASH = "sha256:none000000000000000000000000000000000000000000000000000000000000"

# 评测路由分发与查找使用的内置算法及基准 ID
RANDOM_ALGO_ID = "Admin/random"
CAT_DOG_ALGO_ID = "Admin/cat-dog-classifier"
CAT_DOG_BENCH_ID = "cat-dog-cls-bench"
DEHAZE_BENCH_ID = "dehaze-bench"


def _next_eval_id(prefix: str, existing: list) -> str:
    """按当前通道已有评测数量生成顺序评测 ID。"""
    return f"{prefix}{1001 + len(existing)}"


@dataclass(frozen=True)
class _EvalStateStore:
    """一个评测通道的状态存储：用哪把锁、如何读写 state。

    load/save 用 lambda 包一层，调用时才查找模块全局函数，便于测试 monkeypatch。
    """

    lock: Any
    load: Callable[[], dict | None]
    save: Callable[[dict], None]


_CAT_DOG_EVAL_STORE = _EvalStateStore(
    lock=_STATE_LOCK,
    load=lambda: load_state(),
    save=lambda state: save_state(state),
)
_DEHAZE_EVAL_STORE = _EvalStateStore(
    lock=_STATE_LOCK,
    load=lambda: load_dehaze_state(),
    save=lambda state: save_dehaze_state(state),
)
_UNIFIED_EVAL_STORE = _EvalStateStore(
    lock=_CUSTOM_LOCK,
    load=lambda: load_custom_state(),
    save=lambda state: save_custom_state(state),
)


def _update_eval_run(
    store: _EvalStateStore,
    eval_id: str,
    mutate: Callable[[dict, dict], None],
) -> None:
    """加锁读取评测状态，定位目标记录并应用变更后保存；状态或记录缺失时静默返回。"""
    with store.lock:
        state = store.load()
        if not state:
            return
        run = next((r for r in state["evals"] if r["id"] == eval_id), None)
        if not run:
            return
        mutate(run, state)
        store.save(state)


def _make_progress_callback(store: _EvalStateStore, eval_id: str) -> Callable[[int, str | None], None]:
    """构造进度回调函数，按通道存储安全更新评测进度与运行日志。"""
    def on_progress(pct: int, msg: str | None) -> None:
        def _apply(run: dict, _state: dict) -> None:
            run["progress"] = pct
            if msg:
                run["logs"].append(msg)

        _update_eval_run(store, eval_id, _apply)

    return on_progress


def _new_queued_eval_run(
    *,
    eval_id: str,
    req: EvalRequest,
    image_digest: str,
    weights_hash: str,
    evaluator_version: str,
    params: dict[str, Any],
    hardware: str,
    first_log: str,
) -> dict[str, Any]:
    """构造一条刚入队的评测记录（status=queued、progress=0、isLatestValid=False）。"""
    return {
        "id": eval_id,
        "algorithmId": req.algorithmId,
        "algoVersion": req.algoVersion,
        "benchmarkId": req.benchmarkId,
        "status": EVAL_STATUS_QUEUED,
        "progress": 0,
        "submittedBy": req.submittedBy,
        "submittedAt": iso_now(),
        "metrics": {},
        "imageDigest": image_digest,
        "weightsHash": weights_hash,
        "evaluatorVersion": evaluator_version,
        "params": params,
        "hardware": hardware,
        "isLatestValid": False,
        "logs": [first_log],
    }


def _mark_eval_running(run: dict, start_log: str) -> None:
    """将评测记录标记为 running，写入开始时间并追加启动日志。"""
    run["status"] = EVAL_STATUS_RUNNING
    run["startedAt"] = iso_now()
    run["logs"].append(start_log)


def _mark_eval_succeeded(
    run: dict,
    state: dict,
    res: dict,
    *,
    done_log: str,
    set_hardware: bool = True,
    touch_updated_at: bool = False,
) -> None:
    """写入评测成功结果，并将同算法版本与基准的旧记录 isLatestValid 置为 False。"""
    # 同一算法版本×Benchmark 只有最新有效结果上榜
    for other in state["evals"]:
        if (
            other["id"] != run["id"]
            and other["algorithmId"] == run["algorithmId"]
            and other["algoVersion"] == run["algoVersion"]
            and other["benchmarkId"] == run["benchmarkId"]
        ):
            other["isLatestValid"] = False
    run["status"] = EVAL_STATUS_SUCCEEDED
    run["progress"] = 100
    run["finishedAt"] = iso_now()
    run["metrics"] = res["metrics"]
    run["durationSec"] = res["durationSec"]
    run["peakGpuMemGB"] = res["peakGpuMemGB"]
    run["latencyMs"] = res["latencyMs"]
    if set_hardware:
        run["hardware"] = res["hardware"]
    run["isLatestValid"] = True
    run["perClass"] = res["perClass"]
    run["errorSamples"] = res["errorSamples"]
    run["logs"].append(done_log)
    if touch_updated_at:
        state["updatedAt"] = iso_now()


def _mark_eval_failed(run: dict, exc: Exception) -> None:
    """将评测记录标记为 failed，写入结束时间、错误详情与失败日志。"""
    run["status"] = EVAL_STATUS_FAILED
    run["finishedAt"] = iso_now()
    run["error"] = str(exc)
    run["logs"].append(f"[error] 评测失败：{exc}")


def _run_eval_bg(eval_id: str, algorithm_id: str, version: str):
    on_progress = _make_progress_callback(_CAT_DOG_EVAL_STORE, eval_id)

    try:
        hw = "CPU · Python random" if algorithm_id == RANDOM_ALGO_ID else hardware_label()
        start_log = f"[scheduler] 开始在 {hw} 上执行真实评测"
        with EVAL_LOCK:  # 与所有通道的评测串行执行；排队期间记录保持 queued
            _update_eval_run(_CAT_DOG_EVAL_STORE, eval_id, lambda run, _st: _mark_eval_running(run, start_log))
            res = (
                evaluate_random_on_test(on_progress=on_progress)
                if algorithm_id == RANDOM_ALGO_ID
                else evaluate_version_on_test(version, on_progress=on_progress)
            )

        _update_eval_run(
            _CAT_DOG_EVAL_STORE,
            eval_id,
            lambda run, st: _mark_eval_succeeded(
                run,
                st,
                res,
                done_log=(
                    f"[done] 真实评测完成：{res['correctSamples']}/{res['totalSamples']} 正确，"
                    f"平均单图 {res['latencyMs']} ms，已更新排行榜"
                ),
                touch_updated_at=True,
            ),
        )
    except Exception as exc:
        _update_eval_run(_CAT_DOG_EVAL_STORE, eval_id, lambda run, _st: _mark_eval_failed(run, exc))


def _run_dehaze_eval_bg(eval_id: str, algo_id: str):
    on_progress = _make_progress_callback(_DEHAZE_EVAL_STORE, eval_id)

    try:
        spec = DEHAZE_ALGOS[algo_id]
        hw = "CPU (NumPy + Pillow)" if spec.arch == "dcp" else hardware_label()
        start_log = f"[scheduler] 开始在 {hw} 上执行真实去雾评测（{spec.title}）"
        with EVAL_LOCK:  # 与所有通道的评测串行执行；排队期间记录保持 queued
            _update_eval_run(_DEHAZE_EVAL_STORE, eval_id, lambda run, _st: _mark_eval_running(run, start_log))
            res = evaluate_dehaze_on_test(algo_id, on_progress=on_progress)

        _update_eval_run(
            _DEHAZE_EVAL_STORE,
            eval_id,
            lambda run, st: _mark_eval_succeeded(
                run,
                st,
                res,
                done_log=(
                    f"[done] 真实评测完成：PSNR={res['metrics']['psnr']:.2f} dB，"
                    f"SSIM={res['metrics']['ssim']:.4f}，平均单图 {res['latencyMs']} ms，已更新排行榜"
                ),
                set_hardware=False,
            ),
        )
    except Exception as exc:
        _update_eval_run(_DEHAZE_EVAL_STORE, eval_id, lambda run, _st: _mark_eval_failed(run, exc))


@app.post("/real-api/evals")
def trigger_real_eval(req: EvalRequest):
    run_sf = trigger_eval_sf(req.algorithmId, req.algoVersion, req.benchmarkId, req.submittedBy)  # 服务器故障检测标准
    if run_sf is not None:
        return run_sf
    run_pf = trigger_eval_pf(req.algorithmId, req.algoVersion, req.benchmarkId, req.submittedBy)  # 功率预测标准
    if run_pf is not None:
        return run_pf
    if req.algorithmId in DEHAZE_ALGOS and req.benchmarkId == DEHAZE_BENCH_ID:
        with _STATE_LOCK:
            dst = load_dehaze_state()
            if not dst:
                raise HTTPException(status_code=503, detail="去雾模型尚未初始化")
            versions = dst.get("algorithms", {}).get(req.algorithmId, [])
            vrec = next((v for v in versions if v["version"] == req.algoVersion), None)
            if not vrec:
                raise HTTPException(status_code=404, detail="版本不存在")
            spec = DEHAZE_ALGOS[req.algorithmId]
            eval_id = _next_eval_id(EVAL_ID_PREFIX_DEHAZE, dst["evals"])
            first_log = (
                f"[scheduler] 真实去雾评测任务 {eval_id} 已入队，"
                f"目标 {req.algorithmId} {req.algoVersion}（{spec.title}）"
            )
            run = _new_queued_eval_run(
                eval_id=eval_id,
                req=req,
                image_digest=vrec["imageDigest"],
                weights_hash=vrec["weightsHash"],
                evaluator_version="v1.0.0",
                params={"tile_size": 0, "amp_fp16": spec.arch != "dcp"},
                hardware="CPU (NumPy + Pillow)" if spec.arch == "dcp" else hardware_label(),
                first_log=first_log,
            )
            dst["evals"].insert(0, run)
            save_dehaze_state(dst)
        threading.Thread(target=_run_dehaze_eval_bg, args=(eval_id, req.algorithmId), daemon=True).start()
        return run

    if req.algorithmId in (CAT_DOG_ALGO_ID, RANDOM_ALGO_ID) and req.benchmarkId == CAT_DOG_BENCH_ID:
        with _STATE_LOCK:
            st = load_state()
            if req.algorithmId == RANDOM_ALGO_ID:
                vrec = {
                    "imageDigest": RANDOM_IMAGE_DIGEST,
                    "weightsHash": RANDOM_WEIGHTS_HASH,
                }
                params = {"mode": "uniform_random"}
                hw = "CPU · Python random"
            else:
                if req.algoVersion not in VERSION_SPECS:
                    raise HTTPException(status_code=400, detail=f"未知版本：{req.algoVersion}")
                vrec = next((v for v in st["versions"] if v["version"] == req.algoVersion), None)
                if not vrec:
                    raise HTTPException(status_code=404, detail="版本不存在")
                params = {"input_size": VERSION_SPECS[req.algoVersion].input_size, "batch_size": 64, "fp16": True}
                hw = hardware_label()

            eval_id = _next_eval_id(EVAL_ID_PREFIX_CAT_DOG, st["evals"])
            run = _new_queued_eval_run(
                eval_id=eval_id,
                req=req,
                image_digest=vrec["imageDigest"],
                weights_hash=vrec["weightsHash"],
                evaluator_version="v1.2.0",
                params=params,
                hardware=hw,
                first_log=f"[scheduler] 真实评测任务 {eval_id} 已入队，目标 {req.algorithmId} {req.algoVersion}",
            )
            st["evals"].insert(0, run)
            save_state(st)

        threading.Thread(target=_run_eval_bg, args=(eval_id, req.algorithmId, req.algoVersion), daemon=True).start()
        return run

    # 统一真实评测通道：支持任意内置/用户上传算法 × 任意内置/用户创建评测基准
    return _trigger_unified_eval(req)


def _find_any_benchmark(bench_id: str) -> dict | None:
    if bench_id == CAT_DOG_BENCH_ID:
        return build_real_benchmark(load_dataset_meta())
    if bench_id == DEHAZE_BENCH_ID:
        dm = load_dehaze_meta()
        return build_dehaze_benchmark(dm) if dm else None
    with _CUSTOM_LOCK:
        cst = load_custom_state()
    return next((b for b in cst["benchmarks"] if b["id"] == bench_id), None)


def _find_any_algo_version(algo_id: str, version: str) -> tuple[dict | None, dict | None]:
    if algo_id == CAT_DOG_ALGO_ID:
        st = load_state()
        return (
            {"id": algo_id, "task": "image-classification"},
            next((v for v in st["versions"] if v["version"] == version), None),
        )
    if algo_id == RANDOM_ALGO_ID:
        return {"id": algo_id, "task": "custom"}, {
            "version": version,
            "imageDigest": RANDOM_IMAGE_DIGEST,
            "weightsHash": RANDOM_WEIGHTS_HASH,
        }
    if algo_id in DEHAZE_ALGOS:
        dst = load_dehaze_state()
        vers = (dst or {}).get("algorithms", {}).get(algo_id, [])
        return {"id": algo_id, "task": "image-dehazing"}, next((v for v in vers if v["version"] == version), None)
    with _CUSTOM_LOCK:
        cst = load_custom_state()
    algo = next((a for a in cst["algorithms"] if a["id"] == algo_id), None)
    if not algo:
        return None, None
    return algo, next((v for v in algo["versions"] if v["version"] == version), None)


def _run_unified_eval_bg(eval_id: str, algorithm_id: str, version: str, bench: dict, params: dict):
    on_progress = _make_progress_callback(_UNIFIED_EVAL_STORE, eval_id)

    try:
        start_log = f"[scheduler] 开始在 {hardware_label()} 上执行标准化真实评测"
        with EVAL_LOCK:  # 与所有通道的评测串行执行；排队期间记录保持 queued
            _update_eval_run(_UNIFIED_EVAL_STORE, eval_id, lambda run, _cst: _mark_eval_running(run, start_log))
            res = run_unified_evaluation(algorithm_id, version, bench, params, on_progress=on_progress)

        def _finish(run: dict, cst: dict) -> None:
            _mark_eval_succeeded(
                run,
                cst,
                res,
                done_log=f"[done] 真实评测完成（{res['totalSamples']} 条样本，均耗 {res['latencyMs']} ms），已更新排行榜",
            )
            # 更新自定义算法 evalCount
            ca = next((a for a in cst["algorithms"] if a["id"] == algorithm_id), None)
            if ca:
                ca["evalCount"] = len([
                    e for e in cst["evals"]
                    if e["algorithmId"] == algorithm_id and e["status"] == EVAL_STATUS_SUCCEEDED
                ])

        _update_eval_run(_UNIFIED_EVAL_STORE, eval_id, _finish)
    except Exception as exc:
        _update_eval_run(_UNIFIED_EVAL_STORE, eval_id, lambda run, _cst: _mark_eval_failed(run, exc))


def _trigger_unified_eval(req: EvalRequest) -> dict:
    bench = _find_any_benchmark(req.benchmarkId)
    if not bench:
        raise HTTPException(status_code=404, detail=f"真实评测基准不存在：{req.benchmarkId}")
    algo, vrec = _find_any_algo_version(req.algorithmId, req.algoVersion)
    if not algo or not vrec:
        raise HTTPException(status_code=404, detail=f"真实算法或版本不存在：{req.algorithmId}@{req.algoVersion}")

    with _CUSTOM_LOCK:
        cst = load_custom_state()
        eval_id = _next_eval_id(EVAL_ID_PREFIX_CUSTOM, cst["evals"])
        first_log = (
            f"[scheduler] 标准化真实评测任务 {eval_id} 已入队："
            f"{req.algorithmId} {req.algoVersion} × {req.benchmarkId}"
        )
        run = _new_queued_eval_run(
            eval_id=eval_id,
            req=req,
            image_digest=vrec.get("imageDigest", ""),
            weights_hash=vrec.get("weightsHash", ""),
            evaluator_version=bench.get("evaluatorVersion", "v1.0.0"),
            params={},
            hardware=hardware_label(),
            first_log=first_log,
        )
        cst["evals"].insert(0, run)
        save_custom_state(cst)

    threading.Thread(
        target=_run_unified_eval_bg,
        args=(eval_id, req.algorithmId, req.algoVersion, bench, {}),
        daemon=True,
    ).start()
    return run


@app.get("/real-api/evals")
def list_real_evals():
    with _STATE_LOCK:
        evals = list(load_state()["evals"])
        dst = load_dehaze_state()
        if dst:
            evals.extend(dst["evals"])
    evals.extend(list_evals_pf())  # 功率预测标准
    evals.extend(list_evals_sf())  # 服务器故障检测标准
    with _CUSTOM_LOCK:
        evals = list(load_custom_state()["evals"]) + evals
    return evals


@app.get("/real-api/evals/{eval_id}")
def get_real_eval(eval_id: str):
    run_sf = find_eval_sf(eval_id)  # 服务器故障检测标准
    if run_sf is not None:
        return run_sf
    run_pf = find_eval_pf(eval_id)  # 功率预测标准
    if run_pf is not None:
        return run_pf
    with _CUSTOM_LOCK:
        cst = load_custom_state()
    run = next((r for r in cst["evals"] if r["id"] == eval_id), None)
    if run:
        return run
    with _STATE_LOCK:
        st = load_state()
        dst = load_dehaze_state()
    run = next((r for r in st["evals"] if r["id"] == eval_id), None)
    if not run and dst:
        run = next((r for r in dst["evals"] if r["id"] == eval_id), None)
    if not run:
        raise HTTPException(status_code=404, detail="评测记录不存在")
    return run


# ==================== 标准化模板下载 & 自助上传接口 ====================
@app.get("/real-api/templates/dataset/{task}")
def download_dataset_template(task: str, part: Literal["train", "test"] = "train"):
    data = build_template_dataset_zip(task, part=part)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="template-{task}-{part}.zip"'},
    )


@app.get("/real-api/templates/algorithm/{task}")
def download_algorithm_template(task: str):
    data = build_template_algorithm_zip(task)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="template-algo-{task}.zip"'},
    )


@app.get("/real-api/templates/evaluator")
def download_evaluator_template():
    data = build_template_evaluator_py()
    return Response(
        content=data,
        media_type="text/x-python",
        headers={"Content-Disposition": 'attachment; filename="evaluator_template.py"'},
    )


@app.post("/real-api/datasets/validate")
async def validate_custom_dataset_endpoint(
    zip_file: UploadFile = File(...),
    task: str = Form(...),
    part: Literal["train", "test"] = Form("train"),
    classes_json: str = Form("[]"),
    dataset_id: str | None = Form(None),
):
    raw = await zip_file.read()
    try:
        classes = json.loads(classes_json) if classes_json else []
    except Exception:
        classes = []
    expected_cols = None
    if dataset_id:
        with _CUSTOM_LOCK:
            cst = load_custom_state()
        ex = next((d for d in cst["datasets"] if d["id"] == dataset_id), None)
        if ex:
            other = ex["test"] if part == "train" else ex["train"]
            if other:
                expected_cols = other["columns"]
    return validate_dataset_zip(raw, task, part, classes or None, expected_cols)


@app.post("/real-api/datasets")
async def create_custom_dataset_endpoint(
    org: str = Form(...),
    name: str = Form(...),
    task: str = Form(...),
    summary: str = Form(...),
    classes_json: str = Form("[]"),
    note: str = Form("首个版本"),
    created_by: str = Form("admin"),
    zip_file: UploadFile = File(...),
):
    raw = await zip_file.read()
    try:
        classes = json.loads(classes_json) if classes_json else []
        return save_custom_dataset_part(
            org=org,
            name=name,
            task=task,
            part="train",
            zip_bytes=raw,
            note=note,
            created_by=created_by,
            summary=summary,
            classes=classes,
            is_new=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/real-api/datasets/{org}/{name}/{part}")
async def upload_custom_dataset_part_endpoint(
    org: str,
    name: str,
    part: Literal["train", "test"],
    note: str = Form("增量更新"),
    created_by: str = Form("admin"),
    zip_file: UploadFile = File(...),
):
    raw = await zip_file.read()
    try:
        return save_custom_dataset_part(
            org=org,
            name=name,
            task="",
            part=part,
            zip_bytes=raw,
            note=note,
            created_by=created_by,
            is_new=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/real-api/datasets/{org}/{name}/part/{part}")
def get_custom_dataset_part_endpoint(org: str, name: str, part: Literal["train", "test"], limit: int = 200):
    ds_id = f"{org}/{name}"
    with _CUSTOM_LOCK:
        cst = load_custom_state()
    ds = next((d for d in cst["datasets"] if d["id"] == ds_id), None)
    if not ds or not ds.get(part):
        raise HTTPException(status_code=404, detail="数据集或分片不存在")
    rows = read_custom_dataset_rows(org, name, part, limit=max(1, min(limit, 500)))
    return {
        "part": part,
        "columns": ds[part]["columns"],
        "total": ds[part]["versions"][0]["files"],
        "rows": rows,
    }


@app.get("/real-api/datasets/{org}/{name}/files/{part}/{filename}")
def get_custom_dataset_file_endpoint(org: str, name: str, part: Literal["train", "test"], filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    part_dir = CUSTOM_DATA_ROOT / safe_slug(org, name) / part
    for candidate in (part_dir / "images" / filename, part_dir / filename):
        if candidate.exists():
            return FileResponse(candidate, headers={"Cache-Control": "no-store"})
    raise HTTPException(status_code=404, detail="文件不存在")


@app.get("/real-api/datasets/{org}/{name}/download/{part}")
def download_custom_dataset_part_endpoint(org: str, name: str, part: Literal["train", "test"]):
    ds_root = CUSTOM_DATA_ROOT / safe_slug(org, name)
    latest_zip = ds_root / f"{name}-{part}-latest.zip"
    if not latest_zip.exists():
        raise HTTPException(status_code=404, detail="压缩包不存在")
    return FileResponse(latest_zip, media_type="application/zip", filename=f"{name}-{part}.zip")


@app.delete("/real-api/datasets/{org}/{name}")
def delete_custom_dataset_endpoint(org: str, name: str):
    ds_id = f"{org}/{name}"
    with _CUSTOM_LOCK:
        cst = load_custom_state()
        cst["datasets"] = [d for d in cst["datasets"] if d["id"] != ds_id]
        removed_benches = {b["id"] for b in cst["benchmarks"] if b["datasetId"] == ds_id}
        cst["benchmarks"] = [b for b in cst["benchmarks"] if b["datasetId"] != ds_id]
        cst["evals"] = [e for e in cst["evals"] if e["benchmarkId"] not in removed_benches]
        save_custom_state(cst)
    return {"ok": True}


@app.post("/real-api/algorithms/validate")
async def validate_custom_algorithm_endpoint(
    task: str = Form(...),
    package_file: UploadFile = File(...),
):
    raw = await package_file.read()
    return validate_algorithm_package(package_file.filename or "predictor.py", raw, task)


@app.post("/real-api/algorithms")
async def create_custom_algorithm_endpoint(
    metadata_json: str = Form(...),
    created_by: str = Form("admin"),
    role: str = Form("admin"),
    package_file: UploadFile = File(...),
):
    try:
        meta = json.loads(metadata_json)
        raw = await package_file.read()
        return save_custom_algorithm(meta, package_file.filename or "predictor.py", raw, created_by=created_by, role=role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/real-api/algorithms/{org}/{name}/approve")
def approve_custom_algorithm_endpoint(org: str, name: str, version: str = Form(...)):
    algo_id = f"{org}/{name}"
    with _CUSTOM_LOCK:
        cst = load_custom_state()
        algo = next((a for a in cst["algorithms"] if a["id"] == algo_id), None)
        if not algo:
            raise HTTPException(status_code=404, detail="算法不存在")
        ver = next((v for v in algo["versions"] if v["version"] == version), None)
        if not ver:
            raise HTTPException(status_code=404, detail="版本不存在")
        ver["status"] = "ready"
        ver["buildLog"].append("[review] 管理员审核通过，版本已就绪")
        save_custom_state(cst)
        return ver


@app.delete("/real-api/algorithms/{org}/{name}")
def delete_custom_algorithm_endpoint(org: str, name: str):
    algo_id = f"{org}/{name}"
    with _CUSTOM_LOCK:
        cst = load_custom_state()
        cst["algorithms"] = [a for a in cst["algorithms"] if a["id"] != algo_id]
        cst["evals"] = [e for e in cst["evals"] if e["algorithmId"] != algo_id]
        save_custom_state(cst)
    return {"ok": True}


@app.post("/real-api/algorithms/{org}/{name}/infer")
async def infer_custom_algorithm_endpoint(
    org: str,
    name: str,
    version: str = Form("v1.0.0"),
    file: UploadFile | None = File(None),
    sample_path: str | None = Form(None),
):
    algo_id = f"{org}/{name}"
    if file is not None:
        raw = await file.read()
    elif sample_path:
        clean = sample_path.split("?", 1)[0].strip("/")
        # 支持 /real-api/datasets/{ds_org}/{ds_name}/files/{part}/{filename}
        parts = clean.split("/")
        if len(parts) >= 7 and parts[0] == "real-api" and parts[1] == "datasets" and parts[4] == "files":
            ds_org, ds_name, part, fname = parts[2], parts[3], parts[5], parts[6]
            if f"{ds_org}/{ds_name}" == "Admin/cat-dog-dataset":
                p = DATA_DIR / part / "images" / fname
            elif f"{ds_org}/{ds_name}" == "Admin/dehaze-dataset":
                p = DEHAZE_DATA_DIR / part / "images" / fname
            elif f"{ds_org}/{ds_name}" == "Admin/sroie-ocr-dataset":
                p = OCR_DATA_DIR / part / "images" / fname
            else:
                p = CUSTOM_DATA_ROOT / safe_slug(ds_org, ds_name) / part / "images" / fname
            if not p.exists():
                raise HTTPException(status_code=404, detail="示例图片不存在")
            raw = p.read_bytes()
        else:
            raise HTTPException(status_code=400, detail="无效的示例图片路径")
    else:
        raise HTTPException(status_code=400, detail="请上传图片或选择示例图片")

    try:
        return infer_custom_algorithm(algo_id, version, raw)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"自定义算法推理失败：{exc}")


@app.post("/real-api/benchmarks")
async def create_custom_benchmark_endpoint(
    metadata_json: str = Form(...),
    evaluator_script: UploadFile | None = File(None),
):
    try:
        meta = json.loads(metadata_json)
        script_bytes = await evaluator_script.read() if evaluator_script is not None else None
        return create_custom_benchmark(meta, evaluator_script_bytes=script_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ==================== 低代码可视化编排实验室（实验性） ====================
class StudioGraphReq(BaseModel):
    nodes: list[dict]
    edges: list[dict]
    sampleIndex: int | None = None
    sampleCount: int = 12


class StudioPublishReq(BaseModel):
    nodes: list[dict]
    edges: list[dict]
    meta: dict
    createdBy: str = "admin"
    role: str = "admin"


@app.post("/real-api/studio/run-sample")
def studio_run_sample_endpoint(req: StudioGraphReq):
    try:
        return run_studio_sample(req.nodes, req.edges, sample_index=req.sampleIndex)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/real-api/studio/run-eval")
def studio_run_eval_endpoint(req: StudioGraphReq):
    try:
        return run_studio_batch_eval(req.nodes, req.edges, sample_count=req.sampleCount)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/real-api/studio/preview-code")
def studio_preview_code_endpoint(req: StudioPublishReq):
    try:
        code, base_id = generate_pipeline_predictor_code(req.nodes, req.edges, req.meta.get("task", "image-dehazing"))
        return {"code": code, "baseAlgorithmId": base_id}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/real-api/studio/publish")
def studio_publish_endpoint(req: StudioPublishReq):
    try:
        return publish_studio_pipeline(req.nodes, req.edges, req.meta, created_by=req.createdBy, role=req.role)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
