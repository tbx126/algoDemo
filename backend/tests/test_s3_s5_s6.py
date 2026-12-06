"""S3（基准配置校验与冻结）、S5（统一面板构造）与 S6（自定义评测器校验、统一算法包模板）单元测试。"""
from __future__ import annotations

import io
import zipfile

import pytest

import custom_registry
from standards.config import BenchmarkConfigError, check_freeze_on_update, validate_benchmark_config
from standards.panels import build_image_panels, build_pf_panels, build_sf_panels


def test_s3_validate_standard_metrics_and_primary():
    cfg = validate_benchmark_config(
        "image-classification",
        [
            {"key": "top1", "label": "Top-1", "higherIsBetter": True, "unit": "%", "primary": True},
            {"key": "f1", "label": "Macro-F1", "higherIsBetter": True, "unit": "%"},
            {"key": "latency_ms", "label": "单图耗时", "higherIsBetter": False, "unit": "ms"},
        ],
    )
    assert cfg["standardVersion"] == "1.0.0"

    # 未声明的指标 key 应拒绝
    with pytest.raises(BenchmarkConfigError, match="不在标准"):
        validate_benchmark_config(
            "image-classification",
            [{"key": "non_existent", "label": "X", "higherIsBetter": True, "primary": True}],
        )

    # 非 primary_ok 指标不能设为主指标
    with pytest.raises(BenchmarkConfigError, match="不允许作为主指标"):
        validate_benchmark_config(
            "image-classification",
            [{"key": "f1", "label": "Macro-F1", "higherIsBetter": True, "primary": True}],
        )


def test_s3_validate_panels_and_params():
    cfg = validate_benchmark_config(
        "server-fault",
        [{"key": "fault_f1", "label": "F1", "higherIsBetter": True, "primary": True}],
        enabled_panels=["baselines", "threshold_sweep"],
        params={"min_fault_run": 5},
    )
    assert cfg["enabledPanels"] == ["baselines", "threshold_sweep"]
    assert cfg["params"]["min_fault_run"] == 5

    with pytest.raises(BenchmarkConfigError, match="未声明以下可视化面板"):
        validate_benchmark_config(
            "server-fault",
            [{"key": "fault_f1", "label": "F1", "higherIsBetter": True, "primary": True}],
            enabled_panels=["unknown_panel"],
        )

    with pytest.raises(BenchmarkConfigError, match="不能大于"):
        validate_benchmark_config(
            "server-fault",
            [{"key": "fault_f1", "label": "F1", "higherIsBetter": True, "primary": True}],
            params={"min_fault_run": 99},
        )


def test_s3_freeze_on_update():
    existing = {"datasetVersion": "v1.0", "metrics": [{"key": "top1", "primary": True}], "displayName": "Old"}
    # 无成功评测时允许改指标
    check_freeze_on_update(existing, {"datasetVersion": "v2.0"}, has_succeeded_evals=False)
    # 有成功评测时允许改显示名称和面板
    check_freeze_on_update(existing, {"displayName": "New", "enabledPanels": ["baselines"]}, has_succeeded_evals=True)
    # 有成功评测时禁止改测试集版本或指标
    with pytest.raises(BenchmarkConfigError, match="已冻结"):
        check_freeze_on_update(existing, {"datasetVersion": "v2.0"}, has_succeeded_evals=True)


def test_s5_panel_builders():
    img_panels = build_image_panels("image-dehazing", [{"label": "轻雾", "value": 28.5}], {"psnr": 28.5})
    assert len(img_panels) == 1 and img_panels[0]["kind"] == "bar"

    sf_panels = build_sf_panels(
        {
            "baselines": [{"key": "threshold", "name": "静态阈值", "metrics": {"fault_f1": 60.0, "event_recall": 70.0, "false_alarm_rate": 10.0}}],
            "thresholdCurve": [{"th": 0.3, "f1": 80.0, "far": 5.0}, {"th": 0.5, "f1": 85.0, "far": 2.0}],
            "delayCdf": [{"delay": 1, "pct": 50}, {"delay": 3, "pct": 90}],
        },
        {"fault_f1": 85.0, "event_recall": 92.0, "false_alarm_rate": 1.5},
        "Admin/tcn",
    )
    assert {p["kind"] for p in sf_panels} == {"table", "line", "cdf"}

    pf_panels = build_pf_panels(
        {
            "baselines": [{"key": "nominal", "name": "NWP基线", "accuracy": 78.0, "nrmse": 22.0}],
            "diurnalCurve": [{"hour": 0, "truth": 10.0, "pred": 11.0}, {"hour": 12, "truth": 60.0, "pred": 58.0}],
            "errorCdf": [{"err": 1.0, "pct": 40}, {"err": 5.0, "pct": 95}],
        },
        {"accuracy_rate": 86.0, "nrmse": 14.0},
        "Admin/lgbm",
    )
    assert {p["kind"] for p in pf_panels} == {"table", "line", "cdf"}


def test_s6_custom_evaluator_template_and_validation(tmp_path):
    ev_file = tmp_path / "evaluator.py"
    ev_file.write_bytes(custom_registry.build_template_evaluator_py())
    res = custom_registry._validate_custom_evaluator_script(ev_file, "demo-bench", "image-classification")
    assert res["declaredMetrics"] and res["declaredPanels"]

    bad_file = tmp_path / "bad_eval.py"
    bad_file.write_text("def evaluate(p, g):\n    return {'score': float('nan')}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="非有限数值"):
        custom_registry._validate_custom_evaluator_script(bad_file, "bad-bench", "image-classification")


def test_s6_unified_algorithm_template_structure():
    for task in ("image-classification", "image-dehazing", "server-fault", "power-forecast"):
        zbytes = custom_registry.build_template_algorithm_zip(task)
        with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
            names = set(zf.namelist())
            assert "algo.yaml" in names
            assert "predictor.py" in names
            yaml_txt = zf.read("algo.yaml").decode("utf-8")
            assert f"standard: {task}@" in yaml_txt
            assert "entry: predictor.py" in yaml_txt
