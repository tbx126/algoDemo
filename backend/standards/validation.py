"""评测结果的统一校验（设计 S2）：在写回评测记录之前检查评测器输出的指标。

规则（按任务对应的评测标准）：
- 标准声明的指标必须全部出现且为有限数；依赖可选输出（requires_output）的指标允许缺失或为 None。
- 任何出现的指标值为 NaN / Inf / 非数值 → 校验失败（BACKLOG B6：算法输出含 NaN 时指标会虚高或失真）。
- 未在标准或平台性能指标中声明的 key → 丢弃并返回一条警告，不写入结果。
- 自定义评测器（hasCustomScript）在 S6 之前没有声明：只检查数值有限，不检查 key。
"""
from __future__ import annotations

import math
from typing import Any

from standards.base import PLATFORM_METRICS
from standards.registry import get_standard

_PLATFORM_KEYS = {m.key for m in PLATFORM_METRICS}


class MetricValidationError(ValueError):
    """评测结果不符合标准：评测判为 failed，错误信息说明原因。"""


def _is_finite_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate_metrics(task: str, metrics: dict[str, Any], *, custom_script: bool = False) -> tuple[dict[str, Any], list[str]]:
    """校验评测器输出的指标，返回（可写入记录的指标, 警告日志列表）；不合格时抛 MetricValidationError。"""
    std = get_standard(task)
    if std is None or custom_script:
        bad = [k for k, v in metrics.items() if v is not None and not _is_finite_number(v)]
        if bad:
            raise MetricValidationError(f"评测结果包含非有限数值的指标：{', '.join(f'{k}={metrics[k]!r}' for k in bad)}")
        return dict(metrics), []

    clean: dict[str, Any] = {}
    warnings: list[str] = []
    for key, value in metrics.items():
        m = std.metric(key)
        if m is None and key not in _PLATFORM_KEYS:
            warnings.append(f"[warn] 评测器输出了标准「{std.title}」未声明的指标 {key}={value!r}，已丢弃")
            continue
        if value is None and m is not None and m.requires_output:
            clean[key] = None
            continue
        if not _is_finite_number(value):
            label = m.label if m else key
            raise MetricValidationError(f"指标「{label}」（{key}）的值无效：{value!r}，可能是算法输出含 NaN/Inf 或格式不符合标准")
        clean[key] = value

    missing = []
    for m in std.metrics:
        if m.requires_output:
            continue
        present = m.key in clean or any(a in clean for a in m.aliases)
        if not present:
            missing.append(f"{m.label}（{m.key}）")
    if missing:
        raise MetricValidationError(f"评测结果缺少标准「{std.title}」要求的指标：{', '.join(missing)}")
    return clean, warnings
