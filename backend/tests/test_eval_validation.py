"""评测结果统一校验（评测标准 S2）的测试：校验规则本身，以及接入后各通道的行为。"""
import copy
import math
from types import SimpleNamespace

import pytest

import app_state
import model_registry
import server_fault_api
import server_fault_std as sfstd
from evals import runners
from standards.validation import MetricValidationError, validate_metrics

CLS_OK = {"top1": 90.0, "f1": 89.0, "precision": 88.0, "recall": 87.0}
SF_OK = {m["key"]: 50.0 for m in sfstd.METRICS}


# ==================== 校验规则 ====================


def test_完整指标原样通过且没有警告():
    clean, warnings = validate_metrics("image-classification", dict(CLS_OK))
    assert clean == CLS_OK
    assert warnings == []


def test_历史别名top1满足带参数指标top_k_acc():
    clean, _ = validate_metrics("image-classification", dict(CLS_OK))
    assert "top1" in clean


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, "88", True, None])
def test_指标值不是有限数时校验失败并指出指标(bad):
    with pytest.raises(MetricValidationError, match=r"指标「Macro-F1」（f1）的值无效"):
        validate_metrics("image-classification", {**CLS_OK, "f1": bad})


def test_缺少标准要求的指标时校验失败并列出缺失项():
    with pytest.raises(MetricValidationError, match=r"缺少.*宏平均精确率（precision）.*宏平均召回率（recall）"):
        validate_metrics("image-classification", {"top1": 90.0, "f1": 89.0})


def test_未声明的指标被丢弃并给出警告():
    clean, warnings = validate_metrics("image-classification", {**CLS_OK, "accuracy": 90.0})
    assert "accuracy" not in clean
    assert len(warnings) == 1 and "accuracy" in warnings[0] and warnings[0].startswith("[warn]")


def test_平台性能指标不算未声明():
    clean, warnings = validate_metrics("image-classification", {**CLS_OK, "latency_ms": 3.2, "peak_mem_gb": 1.1})
    assert clean["latency_ms"] == 3.2 and clean["peak_mem_gb"] == 1.1
    assert warnings == []


def test_依赖可选输出的指标允许缺失或为None():
    optional = {"state_macro_f1", "warn_auc"}
    without = {k: v for k, v in SF_OK.items() if k not in optional}
    clean, _ = validate_metrics("server-fault", dict(without))
    assert set(clean) == set(without)
    clean, _ = validate_metrics("server-fault", {**without, "warn_auc": None})
    assert clean["warn_auc"] is None


def test_依赖可选输出的指标出现时仍须是有限数():
    with pytest.raises(MetricValidationError, match="warn_auc"):
        validate_metrics("server-fault", {**SF_OK, "warn_auc": math.nan})


def test_自定义评测器只检查数值有限_不检查key():
    clean, warnings = validate_metrics("image-classification", {"score": 1.0, "matched": 3}, custom_script=True)
    assert clean == {"score": 1.0, "matched": 3} and warnings == []
    with pytest.raises(MetricValidationError, match="score"):
        validate_metrics("image-classification", {"score": math.nan}, custom_script=True)


def test_没有标准的任务类型只检查数值有限():
    clean, _ = validate_metrics("custom", {"anything": 1.0})
    assert clean == {"anything": 1.0}


# ==================== 接入后的通道行为 ====================


@pytest.fixture()
def cat_dog_env(monkeypatch):
    """猫狗通道：内存 state，一条待执行记录 + 一条同组合的旧上榜记录。"""
    old = {"id": "ev-old", "algorithmId": "Admin/cat-dog-classifier", "algoVersion": "v1.0.0", "benchmarkId": "cat-dog-cls-bench",
           "status": "succeeded", "isLatestValid": True, "metrics": dict(CLS_OK), "logs": []}
    new = {"id": "ev-new", "algorithmId": "Admin/cat-dog-classifier", "algoVersion": "v1.0.0", "benchmarkId": "cat-dog-cls-bench",
           "status": "queued", "progress": 0, "isLatestValid": False, "metrics": {}, "logs": []}
    box = {"state": {"versions": [], "evals": [new, old]}}
    monkeypatch.setattr(app_state, "load_state", lambda: copy.deepcopy(box["state"]))
    monkeypatch.setattr(app_state, "save_state", lambda st: box.__setitem__("state", copy.deepcopy(st)))
    monkeypatch.setattr(app_state, "iso_now", lambda: "2026-11-27T00:00:00+08:00")
    monkeypatch.setattr(model_registry, "hardware_label", lambda: "test-hw")
    return box


def _fake_cat_dog_result(metrics: dict) -> dict:
    return {"metrics": metrics, "durationSec": 1.0, "peakGpuMemGB": None, "latencyMs": 2.0, "hardware": "test-hw",
            "perClass": [], "errorSamples": [], "correctSamples": 9, "totalSamples": 10}


def test_猫狗通道_算法输出NaN时评测失败_不写指标_旧成绩继续上榜(monkeypatch, cat_dog_env):
    monkeypatch.setattr(model_registry, "evaluate_version_on_test", lambda v, on_progress=None: _fake_cat_dog_result({**CLS_OK, "top1": math.nan}))
    runners._run_eval_bg("ev-new", "Admin/cat-dog-classifier", "v1.0.0")
    new, old = cat_dog_env["state"]["evals"]
    assert new["status"] == "failed"
    assert "Top-{k} 准确率（top_k_acc）" in new["error"] or "top1" in new["error"]
    assert new["metrics"] == {}
    assert new["isLatestValid"] is False
    assert old["isLatestValid"] is True


def test_猫狗通道_未声明指标被丢弃_警告写在完成日志之前(monkeypatch, cat_dog_env):
    monkeypatch.setattr(model_registry, "evaluate_version_on_test", lambda v, on_progress=None: _fake_cat_dog_result({**CLS_OK, "accuracy": 90.0}))
    runners._run_eval_bg("ev-new", "Admin/cat-dog-classifier", "v1.0.0")
    new, old = cat_dog_env["state"]["evals"]
    assert new["status"] == "succeeded"
    assert new["metrics"] == CLS_OK
    assert new["logs"][-2].startswith("[warn]") and "accuracy" in new["logs"][-2]
    assert new["logs"][-1].startswith("[done]")
    assert old["isLatestValid"] is False


def test_服务器故障通道_缺少必需指标时评测失败(monkeypatch):
    rec = {"id": "ev-sf-x", "algorithmId": "sf-algo", "benchmarkId": "sf-bench", "status": "queued", "logs": [], "metrics": {}}
    box = {"evals": [rec]}
    monkeypatch.setattr(server_fault_api, "_load_evals", lambda: copy.deepcopy(box["evals"]))
    monkeypatch.setattr(server_fault_api, "_save_evals", lambda ev: box.__setitem__("evals", copy.deepcopy(ev)))
    fake_mod = SimpleNamespace(load_state=lambda: {}, device_label=lambda: "CPU", predict_batch=None)
    monkeypatch.setattr(server_fault_api, "ALGOS", {"sf-algo": fake_mod})
    monkeypatch.setattr(server_fault_api, "_benchmarks", lambda: {"sf-bench": ({}, None)})
    partial = {k: v for k, v in SF_OK.items() if k != "fault_f1"}
    monkeypatch.setattr(server_fault_api.std, "evaluate", lambda *a, **k: {"metrics": partial})

    server_fault_api._run_eval("ev-sf-x", "sf-algo", "sf-bench")

    r = box["evals"][0]
    assert r["status"] == "failed"
    assert "fault_f1" in r["error"]
    assert r["logs"][-1].startswith("[error]")
