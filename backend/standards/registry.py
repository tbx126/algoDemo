"""评测标准注册表：按任务类型查找标准。"""
from __future__ import annotations

from standards.base import Standard
from standards.image import IMAGE_CLASSIFICATION, IMAGE_DEHAZING, OBJECT_DETECTION, OCR
from standards.series import POWER_FORECAST, SERVER_FAULT

STANDARDS: dict[str, Standard] = {
    s.task: s
    for s in (IMAGE_CLASSIFICATION, IMAGE_DEHAZING, OBJECT_DETECTION, OCR, SERVER_FAULT, POWER_FORECAST)
}


def list_standards() -> list[Standard]:
    return list(STANDARDS.values())


def get_standard(task: str) -> Standard | None:
    return STANDARDS.get(task)
