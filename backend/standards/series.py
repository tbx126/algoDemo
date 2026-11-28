"""时序标准（服务器故障检测、新能源功率预测）的声明。

指标表直接取自 server_fault_std.METRICS / power_forecast_std.METRICS，保证单一来源。
"""
from __future__ import annotations

import power_forecast_std as pstd
import server_fault_std as sfstd
from standards.base import Metric, Panel, Param, Standard


def _metrics_from_std(defs: list[dict], descs: dict[str, str] | None = None, requires: dict[str, str] | None = None) -> tuple[Metric, ...]:
    descs = descs or {}
    requires = requires or {}
    return tuple(
        Metric(
            key=d["key"],
            label=d["label"],
            higher_is_better=bool(d["higherIsBetter"]),
            unit=d.get("unit", ""),
            digits=2 if d.get("unit") in ("分钟", "MW") else 1,
            desc=descs.get(d["key"], ""),
            primary_ok=bool(d.get("primary")),
            requires_output=requires.get(d["key"]),
        )
        for d in defs
    )


SERVER_FAULT = Standard(
    task=sfstd.TASK,
    version="1.0.0",
    title="服务器运行故障检测标准",
    summary=f"{sfstd.WINDOW} 分钟 × {len(sfstd.CHANNELS)} 通道遥测窗口，逐分钟判断故障并预警未来 {sfstd.WARN_HORIZON} 分钟内的故障",
    interface={
        "style": "batch",
        "entry": f"predict_batch(raw: [N, {sfstd.WINDOW}, {len(sfstd.CHANNELS)}], specs: list[dict]) -> dict",
        "channels": list(sfstd.CHANNELS),
        "outputs": {
            "fault_prob": {"shape": f"[N, {sfstd.WINDOW}]", "range": [0, 1], "required": True, "desc": "逐分钟故障概率"},
            "state": {"shape": f"[N, {sfstd.WINDOW}]", "required": False, "desc": "逐分钟状态码", "values": list(sfstd.STATES)},
            "warn_prob": {"shape": f"[N, {sfstd.WINDOW}]", "range": [0, 1], "required": False, "desc": f"未来 {sfstd.WARN_HORIZON} 分钟内发生故障的概率"},
        },
    },
    dataset={
        "data_dir": "series",
        "label_columns": list(sfstd.LABEL_COLUMNS),
        "series_columns": list(sfstd.SERIES_COLUMNS),
        "meta_required": ["machines"],
    },
    metrics=_metrics_from_std(
        sfstd.METRICS,
        descs={
            "fault_f1": "逐分钟故障概率 ≥ 0.5 判为故障，与真值逐分钟比较计算 F1（不做连续分钟过滤）",
            "fault_auc": "用逐分钟故障概率区分故障分钟与正常分钟的 ROC AUC，与判定阈值无关",
            "state_macro_f1": "逐分钟状态码与真值比较，测试集中出现的每个状态各算 F1 后取平均（需算法输出 state）",
            "event_recall": "在窗口内开始的故障事件中（窗口一开始就处于故障的不计），从故障起点到最后一个故障分钟之间至少有 1 分钟故障概率 ≥ 0.5 的比例",
            "false_alarm_rate": f"全程正常的窗口中，被判为故障的窗口比例：同一故障状态连续 ≥{sfstd.MIN_FAULT_RUN} 分钟才算（有 state 输出时按状态码，否则按故障概率 ≥ 0.5）",
            "detect_delay_min": "已检出的故障事件中，从故障起点到首次故障概率 ≥ 0.5 的分钟数的平均（统计范围同故障事件检出率；没有检出事件时记为 0）",
            "warn_auc": f"只看正常分钟：用预警概率区分「未来 {sfstd.WARN_HORIZON} 分钟内会发生故障」与其余正常分钟的 ROC AUC（需算法输出 warn_prob）",
        },
        requires={"state_macro_f1": "state", "warn_auc": "warn_prob"},
    ),
    evaluator="server_fault_std.evaluate",
    group_label="按故障类型",
    panels=(
        Panel("baselines", "参照基线（全判正常 / 静态阈值告警，同一测试集、同一口径）", "table", "vizServerFault.baselines"),
        Panel("cases", "典型样本：Ground Truth vs 算法预测", "series-window", "vizServerFault.cases", exposes_test_data=True),
        Panel("onset_aligned", "故障起点对齐曲线", "line", "vizServerFault.onsetAligned"),
        Panel("threshold_sweep", "阈值扫描（逐分钟故障概率）", "line", "vizServerFault.thresholdCurve"),
        Panel("delay_cdf", "检测时延累计分布", "cdf", "vizServerFault.delayCdf"),
        Panel("training_curve", "训练曲线", "line", "vizServerFault.history", source="algorithm"),
    ),
    params=(Param("min_fault_run", "故障最短持续分钟", "int", sfstd.MIN_FAULT_RUN, min=1, max=10,
                  desc="窗口内连续多少分钟判为故障才计入，用于抑制孤立毛刺；目前为标准常量，基准暂不能修改"),),
    self_service=False,
    notes=("时序标准暂不开放厂商自助上传，由管理员接入（2026-11-27 决定）",),
)


POWER_FORECAST = Standard(
    task=pstd.TASK,
    version="2.0.0",
    title="新能源短期功率预测标准",
    summary=f"输入前 {pstd.LOOKBACK} 小时实测与气象、NWP 预报，预测次日 {pstd.HORIZON} 小时出力，按装机容量归一化考核",
    interface={
        "style": "batch",
        "entry": f"predict_batch(raw: [N, {pstd.LOOKBACK}, {len(pstd.CHANNELS)}], specs: list[dict]) -> [N, {pstd.HORIZON}]",
        "channels": list(pstd.CHANNELS),
        "outputs": {"power_mw": {"shape": f"[N, {pstd.HORIZON}]", "required": True, "desc": "逐小时出力预测（MW）"}},
    },
    dataset={
        "data_dir": "series",
        "label_columns": list(pstd.LABEL_COLUMNS),
        "meta_required": ["stations"],
    },
    metrics=_metrics_from_std(
        pstd.METRICS,
        descs={
            "accuracy_rate": "(1 − NRMSE) × 100%，低于 0 记为 0；按装机容量归一化，风电计全天，光伏只计 6:00–19:00",
            "nrmse": "预测误差除以装机容量后的均方根，只计考核时段",
            "nmae": "预测误差除以装机容量后的平均绝对值，只计考核时段",
            "r2": "各场站在考核时段内分别计算 1 − 残差平方和 ÷ 总平方和，再取平均；平均值低于 0 记为 0",
            "peak_err_mw": "每个预测日预测最大出力与实际最大出力之差的绝对值，取各日平均（按全天 24 小时）",
            "qualified_rate": f"单日考核准确率 ≥ {pstd.QUALIFIED_ACC:.0f}% 的预测日占比",
            "skill": "(1 − 算法 NRMSE ÷「NWP + 名义功率曲线」基线 NRMSE) × 100%；≤ 0 表示没有优于这条不训练的基线",
            "night_mw": "光伏场站考核时段以外（夜间）预测出力绝对值的平均，应接近 0",
        },
    ),
    evaluator="power_forecast_std.evaluate",
    group_label="按场站",
    panels=(
        Panel("baselines", "参照基线（同一测试集、同一考核口径）", "table", "vizPowerForecast.baselines"),
        Panel("cases", "典型场站样本：Ground Truth vs 算法预测", "series-window", "vizPowerForecast.cases", exposes_test_data=True),
        Panel("horizon_curve", "各预测时刻的归一化 RMSE（算法 vs 基线）", "line", "vizPowerForecast.horizonCurve"),
        Panel("diurnal_curve", "24 小时日内平均出力对齐曲线", "line", "vizPowerForecast.diurnalCurve"),
        Panel("error_cdf", "逐小时绝对误差累计分布", "cdf", "vizPowerForecast.errorCdf"),
        Panel("training_curve", "训练与验证收敛曲线", "line", "vizPowerForecast.history", source="algorithm"),
    ),
    params=(Param("qualified_accuracy", "单日合格线", "float", pstd.QUALIFIED_ACC, min=0, max=100,
                  desc="单日考核准确率达到该值算合格；目前为标准常量，基准暂不能修改"),),
    self_service=False,
    notes=("时序标准暂不开放厂商自助上传，由管理员接入（2026-11-27 决定）",),
)
