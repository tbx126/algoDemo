"""工作室流程预览、运行和发布。"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi import HTTPException
from pydantic import BaseModel

from services.studio_engine import (
    generate_pipeline_predictor_code,
    publish_studio_pipeline,
    run_studio_batch_eval,
    run_studio_sample,
)


router = APIRouter()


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


@router.post("/real-api/studio/run-sample")
def studio_run_sample_endpoint(req: StudioGraphReq):
    try:
        return run_studio_sample(req.nodes, req.edges, sample_index=req.sampleIndex)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/real-api/studio/run-eval")
def studio_run_eval_endpoint(req: StudioGraphReq):
    try:
        return run_studio_batch_eval(req.nodes, req.edges, sample_count=req.sampleCount)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/real-api/studio/preview-code")
def studio_preview_code_endpoint(req: StudioPublishReq):
    try:
        code, base_id = generate_pipeline_predictor_code(req.nodes, req.edges, req.meta.get("task", "image-dehazing"))
        return {"code": code, "baseAlgorithmId": base_id}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/real-api/studio/publish")
def studio_publish_endpoint(req: StudioPublishReq):
    try:
        return publish_studio_pipeline(req.nodes, req.edges, req.meta, created_by=req.createdBy, role=req.role)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
