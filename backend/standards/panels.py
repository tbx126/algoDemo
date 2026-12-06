"""统一可视化面板构造器（S5）：将各通道评测结果转换为前端 PanelRenderer.vue 可直接渲染的标准 EvalPanel 列表。"""
from __future__ import annotations

from typing import Any


def build_image_panels(task: str, per_class: list[dict[str, Any]], metrics: dict[str, Any]) -> list[dict[str, Any]]:
    """为图像类统一评测通道构造标准 bar 面板。"""
    panels: list[dict[str, Any]] = []
    if per_class:
        title_map = {
            "image-classification": "各类别召回率",
            "image-dehazing": "按雾浓度（β）的 PSNR 表现",
            "ocr": "按文本类别的字符准确率",
        }
        unit = " dB" if task == "image-dehazing" else "%"
        panels.append({
            "id": "per_class",
            "title": title_map.get(task, "分项指标对比"),
            "kind": "bar",
            "unit": unit,
            "items": [
                {"label": str(c.get("label", "")), "value": float(c.get("value", 0.0))}
                for c in per_class
            ],
        })
    return panels


def build_sf_panels(viz: dict[str, Any], metrics: dict[str, Any], algo_label: str) -> list[dict[str, Any]]:
    """将 vizServerFault 转换为标准 EvalPanel 列表（保留 vizServerFault 兼容）。"""
    panels: list[dict[str, Any]] = []
    baselines = viz.get("baselines") or []
    if baselines:
        rows = [{
            "name": f"{algo_label}（当前）",
            "highlight": True,
            "fault_f1": f"{metrics.get('fault_f1', 0):.1f}%",
            "event_recall": f"{metrics.get('event_recall', 0):.1f}%",
            "false_alarm_rate": f"{metrics.get('false_alarm_rate', 0):.1f}%",
        }]
        for b in baselines:
            bm = b.get("metrics") or {}
            rows.append({
                "name": str(b.get("name", b.get("key", ""))),
                "fault_f1": f"{bm.get('fault_f1', 0):.1f}%",
                "event_recall": f"{bm.get('event_recall', 0):.1f}%",
                "false_alarm_rate": f"{bm.get('false_alarm_rate', 0):.1f}%",
            })
        panels.append({
            "id": "baselines",
            "title": "参照基线（全判正常 / 静态阈值告警）",
            "kind": "table",
            "columns": [
                {"key": "name", "label": "方法"},
                {"key": "fault_f1", "label": "故障检测 F1", "align": "right"},
                {"key": "event_recall", "label": "事件检出率", "align": "right"},
                {"key": "false_alarm_rate", "label": "误报率", "align": "right"},
            ],
            "rows": rows,
        })

    tc = viz.get("thresholdCurve") or []
    if tc:
        panels.append({
            "id": "threshold_sweep",
            "title": "阈值扫描（逐分钟故障概率）",
            "kind": "line",
            "xLabel": "报警阈值",
            "yLabel": "比例",
            "yUnit": "%",
            "series": [
                {"name": "故障检测 F1", "points": [{"x": float(p["th"]), "y": float(p.get("f1", 0))} for p in tc]},
                {"name": "误报率", "dashed": True, "points": [{"x": float(p["th"]), "y": float(p.get("far", 0))} for p in tc]},
            ],
        })

    cdf = viz.get("delayCdf") or []
    if cdf:
        panels.append({
            "id": "delay_cdf",
            "title": "检测时延累计分布 (CDF)",
            "kind": "cdf",
            "xLabel": "检测时延",
            "xUnit": " 分钟",
            "points": [{"x": float(p.get("delay", p.get("x", 0))), "y": float(p.get("pct", p.get("y", 0)))} for p in cdf],
        })

    return panels


def build_pf_panels(viz: dict[str, Any], metrics: dict[str, Any], algo_label: str) -> list[dict[str, Any]]:
    """将 vizPowerForecast 转换为标准 EvalPanel 列表（保留 vizPowerForecast 兼容）。"""
    panels: list[dict[str, Any]] = []
    baselines = viz.get("baselines") or []
    if baselines:
        rows = [{
            "name": f"{algo_label}（当前）",
            "highlight": True,
            "accuracy": f"{metrics.get('accuracy_rate', 0):.2f}%",
            "nrmse": f"{metrics.get('nrmse', 0):.2f}%",
        }]
        for b in baselines:
            rows.append({
                "name": str(b.get("name", b.get("key", ""))),
                "accuracy": f"{float(b.get('accuracy', 0)):.2f}%",
                "nrmse": f"{float(b.get('nrmse', 0)):.2f}%",
            })
        panels.append({
            "id": "baselines",
            "title": "参照基线（同一测试集、同一考核口径）",
            "kind": "table",
            "columns": [
                {"key": "name", "label": "方法"},
                {"key": "accuracy", "label": "考核准确率", "align": "right"},
                {"key": "nrmse", "label": "NRMSE", "align": "right"},
            ],
            "rows": rows,
        })

    diurnal = viz.get("diurnalCurve") or []
    if diurnal:
        panels.append({
            "id": "diurnal_curve",
            "title": "24 小时日内平均出力对齐曲线",
            "kind": "line",
            "xLabel": "时刻",
            "xUnit": "h",
            "yLabel": "平均出力",
            "yUnit": "MW",
            "series": [
                {"name": "实测出力", "points": [{"x": float(p["hour"]), "y": float(p.get("truth", 0))} for p in diurnal]},
                {"name": f"{algo_label} 预测", "points": [{"x": float(p["hour"]), "y": float(p.get("pred", 0))} for p in diurnal]},
            ],
        })

    cdf = viz.get("errorCdf") or []
    if cdf:
        panels.append({
            "id": "error_cdf",
            "title": "逐小时绝对误差累计分布 (CDF)",
            "kind": "cdf",
            "xLabel": "绝对误差",
            "xUnit": " MW",
            "points": [{"x": float(p.get("err", p.get("x", 0))), "y": float(p.get("pct", p.get("y", 0)))} for p in cdf],
        })

    return panels
