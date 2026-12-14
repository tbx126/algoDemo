"""内置与上传数据集的浏览、下载和管理。"""
from __future__ import annotations

from pathlib import Path
from typing import Literal
import json
import tempfile
import zipfile

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response

from app.paths import OCR_DATA_DIR, CUSTOM_DATA_ROOT, DATA_DIR, DEHAZE_DATA_DIR
from app.state import load_cat_dog_meta, load_dehaze_meta, load_ocr_meta
from app.upload_state import (
    UPLOAD_LOCK,
    safe_slug,
    load_custom_state,
    save_custom_state,
)
from services.catalog import read_dehaze_part_rows, read_ocr_part_rows, read_cat_dog_rows
from services.datasets import (
    validate_dataset_zip,
    read_custom_dataset_rows,
    save_custom_dataset_part,
)
from services.templates import build_template_dataset_zip


router = APIRouter()


def _image(directory: Path, part: str, filename: str, *, clear=False):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    path = directory / part / ("clear" if clear else "images") / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="清晰真值图不存在" if clear else "图片不存在")
    headers = None if directory == DATA_DIR else {"Cache-Control": "no-store"}
    return FileResponse(path, media_type="image/jpeg", headers=headers)


def _download(directory: Path, part: str, label=""):
    source = directory / part
    if not source.is_dir():
        raise HTTPException(status_code=404, detail=f"{label}数据集分片不存在")
    archive = directory / f"{directory.name}-{part}-v1.0.zip"
    if not archive.exists():
        folders = ("images", "clear") if directory == DEHAZE_DATA_DIR else ("images",)
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            staged = Path(tmp) / archive.name
            with zipfile.ZipFile(staged, "w") as zf:
                labels = source / "labels.csv"
                if labels.is_file():
                    zf.write(labels, arcname=f"{part}/labels.csv")
                for folder in folders:
                    for path in sorted((source / folder).glob("*.jpg")):
                        zf.write(path, arcname=f"{part}/{folder}/{path.name}")
            staged.replace(archive)
    return FileResponse(archive, media_type="application/zip", filename=archive.name)


@router.get("/real-api/datasets/Admin/cat-dog-dataset/part/{part}")
def get_dataset_part(part: Literal["train", "test"], limit: int = 200):
    meta = load_cat_dog_meta()
    rows = read_cat_dog_rows(part, limit=max(1, min(limit, 500)))
    return {
        "part": part,
        "columns": ["file_name", "label"],
        "total": meta[part]["files"],
        "rows": rows,
    }


@router.get("/real-api/datasets/Admin/cat-dog-dataset/files/{part}/{filename}")
def get_dataset_file(part: Literal["train", "test"], filename: str):
    return _image(DATA_DIR, part, filename)


@router.get("/real-api/datasets/Admin/cat-dog-dataset/download/{part}")
def download_dataset_part(part: Literal["train", "test"]):
    return _download(DATA_DIR, part)


@router.get("/real-api/datasets/Admin/dehaze-dataset/part/{part}")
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


@router.get("/real-api/datasets/Admin/dehaze-dataset/files/{part}/{filename}")
def get_dehaze_dataset_file(part: Literal["train", "test"], filename: str):
    return _image(DEHAZE_DATA_DIR, part, filename)


@router.get("/real-api/datasets/Admin/dehaze-dataset/clear/{part}/{filename}")
def get_dehaze_clear_file(part: Literal["train", "test"], filename: str):
    return _image(DEHAZE_DATA_DIR, part, filename, clear=True)


@router.get("/real-api/datasets/Admin/dehaze-dataset/download/{part}")
def download_dehaze_dataset_part(part: Literal["train", "test"]):
    return _download(DEHAZE_DATA_DIR, part, "去雾")


@router.get("/real-api/datasets/Admin/sroie-ocr-dataset/part/{part}")
def get_ocr_dataset_part(part: Literal["train", "test"], limit: int = 200):
    ometa = load_ocr_meta()
    if not ometa:
        raise HTTPException(status_code=503, detail="OCR 数据集尚未初始化，请先运行 scripts/datasets/prepare_ocr.py")
    rows = read_ocr_part_rows(part, limit=max(1, min(limit, 500)))
    return {
        "part": part,
        "columns": ["file_name", "text", "category", "source_receipt"],
        "total": ometa[part]["files"],
        "rows": rows,
    }


@router.get("/real-api/datasets/Admin/sroie-ocr-dataset/files/{part}/{filename}")
def get_ocr_dataset_file(part: Literal["train", "test"], filename: str):
    return _image(OCR_DATA_DIR, part, filename)


@router.get("/real-api/datasets/Admin/sroie-ocr-dataset/download/{part}")
def download_ocr_dataset_part(part: Literal["train", "test"]):
    return _download(OCR_DATA_DIR, part, "OCR ")


@router.get("/real-api/templates/dataset/{task}")
def download_dataset_template(task: str, part: Literal["train", "test"] = "train"):
    data = build_template_dataset_zip(task, part=part)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="template-{task}-{part}.zip"'},
    )


@router.post("/real-api/datasets/validate")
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
        with UPLOAD_LOCK:
            cst = load_custom_state()
        ex = next((d for d in cst["datasets"] if d["id"] == dataset_id), None)
        if ex:
            other = ex["test"] if part == "train" else ex["train"]
            if other:
                expected_cols = other["columns"]
    return await run_in_threadpool(validate_dataset_zip, raw, task, part, classes or None, expected_cols)


@router.post("/real-api/datasets")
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
        return await run_in_threadpool(
            save_custom_dataset_part,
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


@router.post("/real-api/datasets/{org}/{name}/{part}")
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
        return await run_in_threadpool(
            save_custom_dataset_part,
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


@router.get("/real-api/datasets/{org}/{name}/part/{part}")
def get_custom_dataset_part_endpoint(org: str, name: str, part: Literal["train", "test"], limit: int = 200):
    ds_id = f"{org}/{name}"
    with UPLOAD_LOCK:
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


@router.get("/real-api/datasets/{org}/{name}/files/{part}/{filename}")
def get_custom_dataset_file_endpoint(org: str, name: str, part: Literal["train", "test"], filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    part_dir = CUSTOM_DATA_ROOT / safe_slug(org, name) / part
    for candidate in (part_dir / "images" / filename, part_dir / filename):
        if candidate.exists():
            return FileResponse(candidate, headers={"Cache-Control": "no-store"})
    raise HTTPException(status_code=404, detail="文件不存在")


@router.get("/real-api/datasets/{org}/{name}/download/{part}")
def download_custom_dataset_part_endpoint(org: str, name: str, part: Literal["train", "test"]):
    ds_root = CUSTOM_DATA_ROOT / safe_slug(org, name)
    latest_zip = ds_root / f"{name}-{part}-latest.zip"
    if not latest_zip.exists():
        raise HTTPException(status_code=404, detail="压缩包不存在")
    return FileResponse(latest_zip, media_type="application/zip", filename=f"{name}-{part}.zip")


@router.delete("/real-api/datasets/{org}/{name}")
def delete_custom_dataset_endpoint(org: str, name: str):
    ds_id = f"{org}/{name}"
    with UPLOAD_LOCK:
        cst = load_custom_state()
        cst["datasets"] = [d for d in cst["datasets"] if d["id"] != ds_id]
        save_custom_state(cst)
    return {"ok": True}
