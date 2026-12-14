"""算法模板、上传、审核和删除。"""
from __future__ import annotations

import json
import tarfile
import zipfile

from services.deliveries import register_delivery

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from app.upload_state import iso_now, UPLOAD_LOCK, load_custom_state, save_custom_state
from services.algorithms import validate_algorithm_package, save_custom_algorithm
from services.templates import build_template_algorithm_zip


router = APIRouter()


@router.get("/real-api/templates/algorithm/{task}")
def download_algorithm_template(task: str):
    data = build_template_algorithm_zip(task)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="template-algo-{task}.zip"'},
    )


@router.post("/real-api/deliveries")
def upload_delivery(metadata_json: str = Form(...), created_by: str = Form(...), role: str = Form(...),
                    white: UploadFile | None = File(None), black: UploadFile | None = File(None)):
    try:
        return register_delivery(json.loads(metadata_json), white.file if white else None,
                                 black.file if black else None, created_by, role)
    except (tarfile.TarError, zipfile.BadZipFile, TypeError, KeyError, AttributeError):
        raise HTTPException(400, "请检查归档类型和交付信息") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/real-api/algorithms/validate")
async def validate_custom_algorithm_endpoint(
    task: str = Form(...),
    package_file: UploadFile = File(...),
):
    raw = await package_file.read()
    return await run_in_threadpool(validate_algorithm_package, package_file.filename or "predictor.py", raw, task)


@router.post("/real-api/algorithms")
async def create_custom_algorithm_endpoint(
    metadata_json: str = Form(...),
    created_by: str = Form("admin"),
    role: str = Form("admin"),
    package_file: UploadFile = File(...),
):
    try:
        meta = json.loads(metadata_json)
        raw = await package_file.read()
        return await run_in_threadpool(save_custom_algorithm, meta, package_file.filename or "predictor.py", raw, created_by=created_by, role=role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/real-api/algorithms/{org}/{name}/approve")
def approve_custom_algorithm_endpoint(org: str, name: str, version: str = Form(...), note: str = Form(""), approve: bool = Form(True)):
    algo_id = f"{org}/{name}"
    with UPLOAD_LOCK:
        cst = load_custom_state()
        algo = next((a for a in cst["algorithms"] if a["id"] == algo_id), None)
        if not algo:
            raise HTTPException(status_code=404, detail="算法不存在")
        ver = next((v for v in algo["versions"] if v["version"] == version), None)
        if not ver:
            raise HTTPException(status_code=404, detail="版本不存在")
        ver.update(status="ready" if approve else "rejected", reviewedAt=iso_now(), reviewedBy="admin", reviewNote=note)
        ver["buildLog"].append("[review] 管理员" + ("审核通过" if approve else "驳回") + " " + note)
        save_custom_state(cst)
        return ver


@router.delete("/real-api/algorithms/{org}/{name}")
def delete_custom_algorithm_endpoint(org: str, name: str):
    algo_id = f"{org}/{name}"
    with UPLOAD_LOCK:
        cst = load_custom_state()
        cst["algorithms"] = [a for a in cst["algorithms"] if a["id"] != algo_id]
        save_custom_state(cst)
    return {"ok": True}
