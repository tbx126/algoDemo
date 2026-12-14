"""图像、随机基线和上传算法的在线推理。"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.paths import OCR_DATA_DIR, CUSTOM_DATA_ROOT, DATA_DIR, DEHAZE_DATA_DIR
from app.registry import (
    VERSION_SPECS,
    DEHAZE_ALGOS,
    infer_image_bytes,
    infer_random,
    infer_dehaze_bytes,
)
from app.upload_state import safe_slug
from services.algorithms import infer_custom_algorithm


router = APIRouter()


@router.post("/real-api/algorithms/Admin/random/infer")
async def infer_random_endpoint(
    task: str = Form("image-classification"),
    labels: str | None = Form(None),
):
    lbls = [x.strip() for x in labels.split(",") if x.strip()] if labels else None
    return await run_in_threadpool(infer_random, task=task, labels=lbls)


@router.post("/real-api/algorithms/Admin/cat-dog-classifier/infer")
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
        return await run_in_threadpool(infer_image_bytes, version, raw)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"推理失败：{exc}")


@router.post("/real-api/algorithms/Admin/{algo_name}/infer")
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
        return await run_in_threadpool(infer_dehaze_bytes, algo_id, raw)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"去雾推理失败：{exc}")


# ==================== 标准化模板下载 & 自助上传接口 ====================


@router.post("/real-api/algorithms/{org}/{name}/infer")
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
        return await run_in_threadpool(infer_custom_algorithm, algo_id, version, raw)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"自定义算法推理失败：{exc}")


# ==================== 低代码可视化编排实验室（实验性） ====================
