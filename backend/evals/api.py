"""评测任务 FastAPI 路由注册与请求模型定义。"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from evals import dispatch, queries


class EvalRequest(BaseModel):
    algorithmId: str
    algoVersion: str
    benchmarkId: str
    submittedBy: str = "admin"


router = APIRouter()


@router.post("/real-api/evals")
def trigger_real_eval(req: EvalRequest):
    return dispatch.trigger_eval(req)


@router.get("/real-api/evals")
def list_real_evals():
    return queries.list_evals()


@router.get("/real-api/evals/{eval_id}")
def get_real_eval(eval_id: str):
    return queries.get_eval(eval_id)
