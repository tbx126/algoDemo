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
import zipfile
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app_state import (
    OCR_DATA_DIR,
    _STATE_LOCK,
    load_dataset_meta,
    load_dehaze_meta,
    load_dehaze_state,
    load_ocr_meta,
    load_state,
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
    hardware_label,
    infer_image_bytes,
    infer_random,
    warm_containers,
)
from dehaze_registry import (
    DEHAZE_ALGOS,
    DEHAZE_DATA_DIR,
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
    safe_slug,
    save_custom_algorithm,
    save_custom_dataset_part,
    save_custom_state,
    update_custom_benchmark,
    validate_algorithm_package,
    validate_dataset_zip,
)
from evals.api import router as evals_router
from standards.api import router as standards_router
from studio_engine import (
    generate_pipeline_predictor_code,
    publish_studio_pipeline,
    run_studio_batch_eval,
    run_studio_sample,
)
from power_forecast_api import (  # 新能源短期功率预测标准
    bootstrap_pf,
    ensure_matrix_evals_pf,
    router_pf,
)
from server_fault_api import (  # 服务器故障检测标准（全部标准算法与数据集）
    bootstrap_sf,
    ensure_matrix_evals_sf,
    router_sf,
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
app.add_middleware(GZipMiddleware, minimum_size=1000)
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

    # 详情页专用大体积可视化曲线（vizPowerForecast / vizServerFault，合计 ~250KB）在 /real-api/evals/{id} 按需加载，bootstrap 仅返回摘要字段
    slim_evals = [
        {k: v for k, v in ev.items() if k not in ("vizPowerForecast", "vizServerFault")}
        if ("vizPowerForecast" in ev or "vizServerFault" in ev)
        else ev
        for ev in evals
    ]

    return {
        "algorithm": cat_dog,
        "algorithms": algorithms,
        "dataset": cat_dog_ds,
        "datasets": datasets,
        "benchmark": cat_dog_bench,
        "benchmarks": benchmarks,
        "evals": slim_evals,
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


app.include_router(evals_router)
app.include_router(standards_router)  # 评测标准目录（指标、面板、参数声明）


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


@app.patch("/real-api/benchmarks/{bench_id}")
def update_custom_benchmark_endpoint(bench_id: str, patch: dict):
    try:
        return update_custom_benchmark(bench_id, patch)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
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
