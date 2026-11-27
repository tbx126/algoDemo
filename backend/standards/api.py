"""评测标准目录接口：前端从这里读取指标、面板与参数定义（取代前端重复维护的指标表）。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from standards.base import PLATFORM_METRICS
from standards.registry import get_standard, list_standards

router = APIRouter()


def _platform_metrics() -> list[dict]:
    from dataclasses import asdict

    return [asdict(m) for m in PLATFORM_METRICS]


@router.get("/real-api/standards")
def list_standards_endpoint() -> dict:
    return {"standards": [s.to_dict() for s in list_standards()], "platformMetrics": _platform_metrics()}


@router.get("/real-api/standards/{task}")
def get_standard_endpoint(task: str) -> dict:
    s = get_standard(task)
    if s is None:
        raise HTTPException(status_code=404, detail=f"评测标准不存在：{task}")
    return {**s.to_dict(), "platformMetrics": _platform_metrics()}
