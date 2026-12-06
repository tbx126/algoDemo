"""评测基准配置模型与校验（S3）：确保基准只能从所属评测标准的声明中勾选指标、面板与参数，并在已有成绩后冻结排名规则。"""
from __future__ import annotations

from typing import Any

from standards.base import PLATFORM_METRICS, Param, Standard

_PLATFORM_KEYS = {m.key for m in PLATFORM_METRICS}


class BenchmarkConfigError(ValueError):
    """评测基准配置不符合标准或违反冻结规则。"""


def _parse_metric_key(key: str) -> tuple[str, dict[str, str]]:
    """解析可能带参数的指标 key，例如 `top_k_acc@k=1` -> (`top_k_acc`, {'k': '1'})。"""
    if "@" not in key:
        return key, {}
    base, raw_params = key.split("@", 1)
    parsed: dict[str, str] = {}
    for part in raw_params.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            parsed[k.strip()] = v.strip()
    return base.strip(), parsed


def _validate_param_value(p: Param, value: Any) -> Any:
    if p.type == "int":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
            raise BenchmarkConfigError(f"参数「{p.label}」（{p.key}）必须为整数，收到：{value!r}")
        value = int(value)
    elif p.type == "float":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise BenchmarkConfigError(f"参数「{p.label}」（{p.key}）必须为数值，收到：{value!r}")
        value = float(value)
    elif p.type == "bool":
        if not isinstance(value, bool):
            raise BenchmarkConfigError(f"参数「{p.label}」（{p.key}）必须为布尔值，收到：{value!r}")
    if p.choices and value not in p.choices:
        raise BenchmarkConfigError(f"参数「{p.label}」（{p.key}）取值 {value!r} 不在允许范围 {list(p.choices)} 内")
    if isinstance(value, (int, float)):
        if p.min is not None and value < p.min:
            raise BenchmarkConfigError(f"参数「{p.label}」（{p.key}）不能小于 {p.min}，收到：{value}")
        if p.max is not None and value > p.max:
            raise BenchmarkConfigError(f"参数「{p.label}」（{p.key}）不能大于 {p.max}，收到：{value}")
    return value


def validate_benchmark_config(
    task: str,
    metrics: list[dict[str, Any]],
    *,
    enabled_panels: list[str] | None = None,
    params: dict[str, Any] | None = None,
    custom_script: bool = False,
) -> dict[str, Any]:
    """按任务标准校验基准配置，返回标准化后的 BenchmarkConfig 字典。"""
    if not metrics:
        raise BenchmarkConfigError("评测基准至少需要配置 1 个指标")

    seen_keys: set[str] = set()
    primaries: list[dict[str, Any]] = []
    for m in metrics:
        k = str(m.get("key") or "").strip()
        lbl = str(m.get("label") or "").strip()
        if not k or not lbl:
            raise BenchmarkConfigError("每个指标都必须填写非空的 key 和显示名称")
        if k in seen_keys:
            raise BenchmarkConfigError(f"指标 key 重复：{k}")
        seen_keys.add(k)
        if m.get("primary"):
            primaries.append(m)

    if len(primaries) != 1:
        raise BenchmarkConfigError("评测基准必须且只能指定 1 个主指标")

    from standards.registry import get_standard

    std: Standard | None = get_standard(task)
    if std is None or custom_script:
        return {
            "standardVersion": std.version if std else None,
            "enabledPanels": list(enabled_panels) if enabled_panels is not None else [],
            "params": dict(params or {}),
        }

    # 校验指标是否全部在标准或平台性能指标声明内
    for m in metrics:
        k = str(m["key"]).strip()
        if k in _PLATFORM_KEYS:
            if m.get("primary"):
                raise BenchmarkConfigError(f"平台性能指标「{k}」不能作为排行榜主指标")
            continue
        base_key, _ = _parse_metric_key(k)
        sm = std.metric(k) or std.metric(base_key)
        if sm is None:
            raise BenchmarkConfigError(f"指标「{k}」不在标准「{std.title}」的声明目录中")
        if m.get("primary") and not sm.primary_ok:
            raise BenchmarkConfigError(f"指标「{sm.label}」（{k}）在标准「{std.title}」中不允许作为主指标")

    # 校验面板勾选
    valid_panel_ids = {p.id for p in std.panels}
    if enabled_panels is None:
        final_panels = [p.id for p in std.panels]
    else:
        unknown_panels = [pid for pid in enabled_panels if pid not in valid_panel_ids]
        if unknown_panels:
            raise BenchmarkConfigError(f"标准「{std.title}」未声明以下可视化面板：{', '.join(unknown_panels)}")
        final_panels = list(dict.fromkeys(enabled_panels))

    # 校验评测参数
    param_map = {p.key: p for p in std.params}
    raw_params = dict(params or {})
    unknown_params = [k for k in raw_params if k not in param_map]
    if unknown_params:
        raise BenchmarkConfigError(f"标准「{std.title}」未声明以下评测参数：{', '.join(unknown_params)}")
    final_params: dict[str, Any] = {}
    for p in std.params:
        val = raw_params.get(p.key, p.default)
        final_params[p.key] = _validate_param_value(p, val)

    return {
        "standardVersion": std.version,
        "enabledPanels": final_panels,
        "params": final_params,
    }


def build_default_config(task: str, metrics: list[dict[str, Any]], *, custom_script: bool = False) -> dict[str, Any]:
    """为已有基准自动生成一份合法的默认配置（用于向后兼容旧基准）。"""
    from standards.registry import get_standard

    std = get_standard(task)
    return {
        "standardVersion": std.version if std else None,
        "enabledPanels": [p.id for p in std.panels] if (std and not custom_script) else [],
        "params": {p.key: p.default for p in std.params} if (std and not custom_script) else {},
    }


def check_freeze_on_update(
    existing_bench: dict[str, Any],
    patch: dict[str, Any],
    *,
    has_succeeded_evals: bool,
) -> None:
    """基准一旦有成功评测记录，影响排名的配置（测试集版本、指标、参数、评测器）即冻结。"""
    if not has_succeeded_evals:
        return
    frozen_fields = {
        "datasetVersion": "测试集版本",
        "metrics": "指标配置",
        "params": "评测参数",
        "evaluator": "评测器",
        "evaluatorVersion": "评测器版本",
    }
    changed: list[str] = []
    for key, label in frozen_fields.items():
        if key in patch and patch[key] is not None and patch[key] != existing_bench.get(key):
            changed.append(label)
    if changed:
        raise BenchmarkConfigError(
            f"该评测基准已有成功评测记录，以下影响排名的配置已冻结，不可修改：{'、'.join(changed)}。如需变更请新建评测基准。"
        )
