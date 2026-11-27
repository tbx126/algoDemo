"""server.py 中三个后台评测执行函数的特征测试（纯内存隔离，不触发线程与真实推理）"""
from __future__ import annotations

import copy
import pytest

import app_state
import custom_registry
import dehaze_registry
import eval_lock
from evals import runners
import model_registry

FIXED_NOW = "2026-11-27T12:00:00+08:00"
FIXED_HW = "MockGPU 16GB"


def _make_eval_record(
    eval_id: str,
    algorithm_id: str,
    algo_version: str,
    benchmark_id: str,
    *,
    status: str = "queued",
    is_latest_valid: bool = False,
) -> dict:
    return {
        "id": eval_id,
        "algorithmId": algorithm_id,
        "algoVersion": algo_version,
        "benchmarkId": benchmark_id,
        "status": status,
        "progress": 0,
        "metrics": {},
        "isLatestValid": is_latest_valid,
        "logs": [],
    }


@pytest.fixture()
def isolated_env(monkeypatch):
    """把状态读写、时间、硬件标签和真实评测函数全部替换为内存假实现。"""
    stores: dict[str, dict | None] = {
        "state": {"updatedAt": "2026-11-01T00:00:00+08:00", "versions": [], "evals": []},
        "dehaze": {"algorithms": {}, "evals": []},
        "custom": {"algorithms": [], "benchmarks": [], "evals": []},
    }
    save_counts = {"state": 0, "dehaze": 0, "custom": 0}

    def _load(key: str):
        val = stores[key]
        return copy.deepcopy(val) if val is not None else None

    def _save(key: str, data: dict):
        save_counts[key] += 1
        stores[key] = copy.deepcopy(data)

    monkeypatch.setattr(app_state, "load_state", lambda: _load("state"))
    monkeypatch.setattr(app_state, "save_state", lambda st: _save("state", st))
    monkeypatch.setattr(app_state, "load_dehaze_state", lambda: _load("dehaze"))
    monkeypatch.setattr(app_state, "save_dehaze_state", lambda st: _save("dehaze", st))
    monkeypatch.setattr(custom_registry, "load_custom_state", lambda: _load("custom"))
    monkeypatch.setattr(custom_registry, "save_custom_state", lambda st: _save("custom", st))
    monkeypatch.setattr(app_state, "iso_now", lambda: FIXED_NOW)
    monkeypatch.setattr(model_registry, "hardware_label", lambda: FIXED_HW)

    return {"stores": stores, "save_counts": save_counts}


# ==================== _run_eval_bg ====================


def test_run_eval_bg_成功更新状态指标日志与最新有效标记(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    target = _make_eval_record("ev-new", "Admin/cat-dog-classifier", "v2.0.0", "cat-dog-cls-bench")
    same_combo_old = _make_eval_record(
        "ev-old", "Admin/cat-dog-classifier", "v2.0.0", "cat-dog-cls-bench", status="succeeded", is_latest_valid=True
    )
    diff_version = _make_eval_record(
        "ev-v1", "Admin/cat-dog-classifier", "v1.0.0", "cat-dog-cls-bench", status="succeeded", is_latest_valid=True
    )
    diff_algo = _make_eval_record(
        "ev-rand", "Admin/random", "v2.0.0", "cat-dog-cls-bench", status="succeeded", is_latest_valid=True
    )
    diff_bench = _make_eval_record(
        "ev-other-bench", "Admin/cat-dog-classifier", "v2.0.0", "other-bench", status="succeeded", is_latest_valid=True
    )
    stores["state"]["evals"] = [target, same_combo_old, diff_version, diff_algo, diff_bench]

    observed = {}
    fake_res = {
        "metrics": {"top1": 96.5, "f1": 96.4, "precision": 96.3, "recall": 96.2},
        "durationSec": 12.3,
        "peakGpuMemGB": 1.8,
        "latencyMs": 2.4,
        "hardware": FIXED_HW,
        "perClass": [{"label": "猫", "precision": 97.0}],
        "errorSamples": [{"file_name": "test/001.jpg"}],
        "correctSamples": 965,
        "totalSamples": 1000,
    }

    def fake_eval_version(version, on_progress=None):
        observed["version"] = version
        cur = next(r for r in stores["state"]["evals"] if r["id"] == "ev-new")
        observed["status_before_progress"] = cur["status"]
        on_progress(50, "进度消息")
        cur_mid = next(r for r in stores["state"]["evals"] if r["id"] == "ev-new")
        observed["progress_after_callback"] = cur_mid["progress"]
        return fake_res

    def fail_if_called(*args, **kwargs):
        raise AssertionError("不应调用 evaluate_random_on_test")

    monkeypatch.setattr(model_registry, "evaluate_version_on_test", fake_eval_version)
    monkeypatch.setattr(model_registry, "evaluate_random_on_test", fail_if_called)

    runners._run_eval_bg("ev-new", "Admin/cat-dog-classifier", "v2.0.0")

    assert observed == {
        "version": "v2.0.0",
        "status_before_progress": "running",
        "progress_after_callback": 50,
    }
    evals = {r["id"]: r for r in stores["state"]["evals"]}
    run = evals["ev-new"]
    assert run["status"] == "succeeded"
    assert run["progress"] == 100
    assert run["startedAt"] == FIXED_NOW
    assert run["finishedAt"] == FIXED_NOW
    assert run["metrics"] == fake_res["metrics"]
    assert run["durationSec"] == fake_res["durationSec"]
    assert run["peakGpuMemGB"] == fake_res["peakGpuMemGB"]
    assert run["latencyMs"] == fake_res["latencyMs"]
    assert run["hardware"] == fake_res["hardware"]
    assert run["perClass"] == fake_res["perClass"]
    assert run["errorSamples"] == fake_res["errorSamples"]
    assert run["isLatestValid"] is True
    assert len(run["logs"]) == 3
    assert run["logs"][0] == f"[scheduler] 开始在 {FIXED_HW} 上执行真实评测"
    assert run["logs"][1] == "进度消息"
    assert run["logs"][2] == "[done] 真实评测完成：965/1000 正确，平均单图 2.4 ms，已更新排行榜"

    assert stores["state"]["updatedAt"] == FIXED_NOW
    assert evals["ev-old"]["isLatestValid"] is False
    assert evals["ev-v1"]["isLatestValid"] is True
    assert evals["ev-rand"]["isLatestValid"] is True
    assert evals["ev-other-bench"]["isLatestValid"] is True


def test_run_eval_bg_随机基线调用随机评测并记录CPU硬件标签(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    stores["state"]["evals"] = [
        _make_eval_record("ev-rand-1", "Admin/random", "v1.0.0", "cat-dog-cls-bench")
    ]
    called = {"random": False}

    def fake_eval_random(on_progress=None):
        called["random"] = True
        on_progress(50, "进度消息")
        return {
            "metrics": {"top1": 50.1, "f1": 50.1, "precision": 50.1, "recall": 50.1},
            "durationSec": 1.2,
            "peakGpuMemGB": 0.0,
            "latencyMs": 0.3,
            "hardware": "CPU · Python random",
            "perClass": [],
            "errorSamples": [],
            "correctSamples": 501,
            "totalSamples": 1000,
        }

    def fail_if_called(*args, **kwargs):
        raise AssertionError("不应调用 evaluate_version_on_test")

    monkeypatch.setattr(model_registry, "evaluate_random_on_test", fake_eval_random)
    monkeypatch.setattr(model_registry, "evaluate_version_on_test", fail_if_called)

    runners._run_eval_bg("ev-rand-1", "Admin/random", "v1.0.0")

    assert called["random"] is True
    run = stores["state"]["evals"][0]
    assert run["status"] == "succeeded"
    assert run["logs"][0] == "[scheduler] 开始在 CPU · Python random 上执行真实评测"
    assert "CPU · Python random" in run["logs"][0]


def test_run_eval_bg_评测抛异常时标记失败并记录错误日志(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    fail_rec = _make_eval_record("ev-fail", "Admin/cat-dog-classifier", "v1.0.0", "cat-dog-cls-bench")
    same_combo_old = _make_eval_record(
        "ev-fail-old",
        "Admin/cat-dog-classifier",
        "v1.0.0",
        "cat-dog-cls-bench",
        status="succeeded",
        is_latest_valid=True,
    )
    stores["state"]["evals"] = [fail_rec, same_combo_old]

    def fake_boom(version, on_progress=None):
        on_progress(50, "进度消息")
        raise RuntimeError("boom")

    monkeypatch.setattr(model_registry, "evaluate_version_on_test", fake_boom)

    runners._run_eval_bg("ev-fail", "Admin/cat-dog-classifier", "v1.0.0")

    evals = {r["id"]: r for r in stores["state"]["evals"]}
    run = evals["ev-fail"]
    assert run["status"] == "failed"
    assert run["finishedAt"] == FIXED_NOW
    assert run["error"] == "boom"
    assert run["logs"][-1].startswith("[error] 评测失败：")
    assert run["logs"][-1] == "[error] 评测失败：boom"
    assert run["isLatestValid"] is False
    assert evals["ev-fail-old"]["isLatestValid"] is True


def test_run_eval_bg_on_progress传None消息仅更新进度不追加日志(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    stores["state"]["evals"] = [
        _make_eval_record("ev-prog-none", "Admin/cat-dog-classifier", "v1.0.0", "cat-dog-cls-bench")
    ]
    observed = {}

    def fake_eval_version(version, on_progress=None):
        cur_before = next(r for r in stores["state"]["evals"] if r["id"] == "ev-prog-none")
        observed["logs_before"] = list(cur_before["logs"])
        on_progress(30, None)
        cur_after = next(r for r in stores["state"]["evals"] if r["id"] == "ev-prog-none")
        observed["progress_after_callback"] = cur_after["progress"]
        observed["logs_after_callback"] = list(cur_after["logs"])
        return {
            "metrics": {"top1": 90.0, "f1": 90.0, "precision": 90.0, "recall": 90.0},
            "durationSec": 1.0,
            "peakGpuMemGB": 1.0,
            "latencyMs": 1.0,
            "hardware": FIXED_HW,
            "perClass": [],
            "errorSamples": [],
            "correctSamples": 90,
            "totalSamples": 100,
        }

    monkeypatch.setattr(model_registry, "evaluate_version_on_test", fake_eval_version)

    runners._run_eval_bg("ev-prog-none", "Admin/cat-dog-classifier", "v1.0.0")

    assert observed["progress_after_callback"] == 30
    assert observed["logs_after_callback"] == observed["logs_before"]
    run = stores["state"]["evals"][0]
    assert run["status"] == "succeeded"
    assert run["progress"] == 100
    assert len(run["logs"]) == 2
    assert run["logs"][0] == f"[scheduler] 开始在 {FIXED_HW} 上执行真实评测"
    assert run["logs"][1] == "[done] 真实评测完成：90/100 正确，平均单图 1.0 ms，已更新排行榜"


def test_run_eval_bg_评测记录不存在时不报错(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    existing = _make_eval_record("ev-other", "Admin/cat-dog-classifier", "v1.0.0", "cat-dog-cls-bench", status="succeeded")
    stores["state"]["evals"] = [existing]

    def fake_eval_version(version, on_progress=None):
        on_progress(50, "进度消息")
        return {
            "metrics": {"top1": 90.0, "f1": 90.0, "precision": 90.0, "recall": 90.0},
            "durationSec": 1.0,
            "peakGpuMemGB": 1.0,
            "latencyMs": 1.0,
            "hardware": FIXED_HW,
            "perClass": [],
            "errorSamples": [],
            "correctSamples": 90,
            "totalSamples": 100,
        }

    monkeypatch.setattr(model_registry, "evaluate_version_on_test", fake_eval_version)

    runners._run_eval_bg("ev-missing", "Admin/cat-dog-classifier", "v1.0.0")

    assert stores["state"]["evals"] == [existing]


# ==================== _run_dehaze_eval_bg ====================


def test_run_dehaze_eval_bg_成功更新状态指标日志与最新有效标记(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    algo_id, spec = next((aid, s) for aid, s in dehaze_registry.DEHAZE_ALGOS.items() if s.arch != "dcp")
    other_algo_id = next(aid for aid in dehaze_registry.DEHAZE_ALGOS if aid != algo_id)

    target = _make_eval_record("ev-dh-new", algo_id, "v1.0.0", "dehaze-bench")
    same_combo_old = _make_eval_record(
        "ev-dh-old", algo_id, "v1.0.0", "dehaze-bench", status="succeeded", is_latest_valid=True
    )
    diff_version = _make_eval_record(
        "ev-dh-v2", algo_id, "v2.0.0", "dehaze-bench", status="succeeded", is_latest_valid=True
    )
    diff_algo = _make_eval_record(
        "ev-dh-dcp", other_algo_id, "v1.0.0", "dehaze-bench", status="succeeded", is_latest_valid=True
    )
    diff_bench = _make_eval_record(
        "ev-dh-b2", algo_id, "v1.0.0", "other-dehaze-bench", status="succeeded", is_latest_valid=True
    )
    stores["dehaze"]["evals"] = [target, same_combo_old, diff_version, diff_algo, diff_bench]

    observed = {}
    fake_res = {
        "metrics": {"psnr": 28.45, "ssim": 0.9123},
        "durationSec": 8.5,
        "peakGpuMemGB": 0.9,
        "latencyMs": 15.2,
        "perClass": [{"scene": "indoor", "psnr": 29.1}],
        "errorSamples": [{"file_name": "hazy/01.png"}],
    }

    def fake_dehaze_eval(passed_algo_id, on_progress=None):
        observed["algo_id"] = passed_algo_id
        cur = next(r for r in stores["dehaze"]["evals"] if r["id"] == "ev-dh-new")
        observed["status_before_progress"] = cur["status"]
        on_progress(50, "进度消息")
        cur_mid = next(r for r in stores["dehaze"]["evals"] if r["id"] == "ev-dh-new")
        observed["progress_after_callback"] = cur_mid["progress"]
        return fake_res

    monkeypatch.setattr(dehaze_registry, "evaluate_dehaze_on_test", fake_dehaze_eval)

    runners._run_dehaze_eval_bg("ev-dh-new", algo_id)

    assert observed == {
        "algo_id": algo_id,
        "status_before_progress": "running",
        "progress_after_callback": 50,
    }
    evals = {r["id"]: r for r in stores["dehaze"]["evals"]}
    run = evals["ev-dh-new"]
    assert run["status"] == "succeeded"
    assert run["progress"] == 100
    assert run["startedAt"] == FIXED_NOW
    assert run["finishedAt"] == FIXED_NOW
    assert run["metrics"] == fake_res["metrics"]
    assert run["durationSec"] == fake_res["durationSec"]
    assert run["peakGpuMemGB"] == fake_res["peakGpuMemGB"]
    assert run["latencyMs"] == fake_res["latencyMs"]
    assert run["perClass"] == fake_res["perClass"]
    assert run["errorSamples"] == fake_res["errorSamples"]
    assert run["isLatestValid"] is True
    assert len(run["logs"]) == 3
    assert run["logs"][0] == f"[scheduler] 开始在 {FIXED_HW} 上执行真实去雾评测（{spec.title}）"
    assert run["logs"][1] == "进度消息"
    assert run["logs"][2] == "[done] 真实评测完成：PSNR=28.45 dB，SSIM=0.9123，平均单图 15.2 ms，已更新排行榜"

    assert evals["ev-dh-old"]["isLatestValid"] is False
    assert evals["ev-dh-v2"]["isLatestValid"] is True
    assert evals["ev-dh-dcp"]["isLatestValid"] is True
    assert evals["ev-dh-b2"]["isLatestValid"] is True


def test_run_dehaze_eval_bg_dcp分支记录CPU硬件标签(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    algo_id, spec = next((aid, s) for aid, s in dehaze_registry.DEHAZE_ALGOS.items() if s.arch == "dcp")
    stores["dehaze"]["evals"] = [
        _make_eval_record("ev-dh-dcp-1", algo_id, spec.version, "dehaze-bench")
    ]
    observed = {}

    def fake_dehaze_eval(passed_algo_id, on_progress=None):
        observed["algo_id"] = passed_algo_id
        on_progress(50, "进度消息")
        return {
            "metrics": {"psnr": 21.5, "ssim": 0.78},
            "durationSec": 3.0,
            "peakGpuMemGB": 0.0,
            "latencyMs": 12.0,
            "perClass": [],
            "errorSamples": [],
        }

    monkeypatch.setattr(dehaze_registry, "evaluate_dehaze_on_test", fake_dehaze_eval)

    runners._run_dehaze_eval_bg("ev-dh-dcp-1", algo_id)

    assert observed["algo_id"] == algo_id
    run = stores["dehaze"]["evals"][0]
    assert run["status"] == "succeeded"
    assert "CPU (NumPy + Pillow)" in run["logs"][0]
    assert run["logs"][0] == f"[scheduler] 开始在 CPU (NumPy + Pillow) 上执行真实去雾评测（{spec.title}）"


def test_run_dehaze_eval_bg_评测抛异常时标记失败并记录错误日志(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    algo_id = next(aid for aid, s in dehaze_registry.DEHAZE_ALGOS.items() if s.arch != "dcp")
    fail_rec = _make_eval_record("ev-dh-fail", algo_id, "v1.0.0", "dehaze-bench")
    same_combo_old = _make_eval_record(
        "ev-dh-fail-old", algo_id, "v1.0.0", "dehaze-bench", status="succeeded", is_latest_valid=True
    )
    stores["dehaze"]["evals"] = [fail_rec, same_combo_old]

    def fake_boom(passed_algo_id, on_progress=None):
        on_progress(50, "进度消息")
        raise RuntimeError("boom")

    monkeypatch.setattr(dehaze_registry, "evaluate_dehaze_on_test", fake_boom)

    runners._run_dehaze_eval_bg("ev-dh-fail", algo_id)

    evals = {r["id"]: r for r in stores["dehaze"]["evals"]}
    run = evals["ev-dh-fail"]
    assert run["status"] == "failed"
    assert run["finishedAt"] == FIXED_NOW
    assert run["error"] == "boom"
    assert run["logs"][-1].startswith("[error] 评测失败：")
    assert run["logs"][-1] == "[error] 评测失败：boom"
    assert run["isLatestValid"] is False
    assert evals["ev-dh-fail-old"]["isLatestValid"] is True


def test_run_dehaze_eval_bg_on_progress传None消息仅更新进度不追加日志(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    algo_id, spec = next((aid, s) for aid, s in dehaze_registry.DEHAZE_ALGOS.items() if s.arch != "dcp")
    stores["dehaze"]["evals"] = [
        _make_eval_record("ev-dh-prog-none", algo_id, spec.version, "dehaze-bench")
    ]
    observed = {}

    def fake_dehaze_eval(passed_algo_id, on_progress=None):
        cur_before = next(r for r in stores["dehaze"]["evals"] if r["id"] == "ev-dh-prog-none")
        observed["logs_before"] = list(cur_before["logs"])
        on_progress(30, None)
        cur_after = next(r for r in stores["dehaze"]["evals"] if r["id"] == "ev-dh-prog-none")
        observed["progress_after_callback"] = cur_after["progress"]
        observed["logs_after_callback"] = list(cur_after["logs"])
        return {
            "metrics": {"psnr": 25.0, "ssim": 0.85},
            "durationSec": 2.0,
            "peakGpuMemGB": 0.5,
            "latencyMs": 5.0,
            "perClass": [],
            "errorSamples": [],
        }

    monkeypatch.setattr(dehaze_registry, "evaluate_dehaze_on_test", fake_dehaze_eval)

    runners._run_dehaze_eval_bg("ev-dh-prog-none", algo_id)

    assert observed["progress_after_callback"] == 30
    assert observed["logs_after_callback"] == observed["logs_before"]
    run = stores["dehaze"]["evals"][0]
    assert run["status"] == "succeeded"
    assert run["progress"] == 100
    assert len(run["logs"]) == 2
    assert run["logs"][0] == f"[scheduler] 开始在 {FIXED_HW} 上执行真实去雾评测（{spec.title}）"
    assert run["logs"][1] == "[done] 真实评测完成：PSNR=25.00 dB，SSIM=0.8500，平均单图 5.0 ms，已更新排行榜"


def test_run_dehaze_eval_bg_评测记录不存在时不报错(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    algo_id = next(aid for aid, s in dehaze_registry.DEHAZE_ALGOS.items() if s.arch != "dcp")
    existing = _make_eval_record("ev-dh-keep", algo_id, "v1.0.0", "dehaze-bench", status="succeeded")
    stores["dehaze"]["evals"] = [existing]

    def fake_dehaze_eval(passed_algo_id, on_progress=None):
        on_progress(50, "进度消息")
        return {
            "metrics": {"psnr": 25.0, "ssim": 0.85},
            "durationSec": 2.0,
            "peakGpuMemGB": 0.5,
            "latencyMs": 5.0,
            "perClass": [],
            "errorSamples": [],
        }

    monkeypatch.setattr(dehaze_registry, "evaluate_dehaze_on_test", fake_dehaze_eval)

    runners._run_dehaze_eval_bg("ev-dh-missing", algo_id)

    assert stores["dehaze"]["evals"] == [existing]


def test_run_dehaze_eval_bg_去雾状态为None时不报错(monkeypatch, isolated_env):
    isolated_env["stores"]["dehaze"] = None
    algo_id = next(aid for aid, s in dehaze_registry.DEHAZE_ALGOS.items() if s.arch != "dcp")

    def fake_dehaze_eval(passed_algo_id, on_progress=None):
        on_progress(50, "进度消息")
        return {
            "metrics": {"psnr": 25.0, "ssim": 0.85},
            "durationSec": 2.0,
            "peakGpuMemGB": 0.5,
            "latencyMs": 5.0,
            "perClass": [],
            "errorSamples": [],
        }

    monkeypatch.setattr(dehaze_registry, "evaluate_dehaze_on_test", fake_dehaze_eval)

    runners._run_dehaze_eval_bg("ev-dh-none", algo_id)

    assert isolated_env["stores"]["dehaze"] is None
    assert isolated_env["save_counts"]["dehaze"] == 0


# ==================== _run_unified_eval_bg ====================


def test_run_unified_eval_bg_成功更新状态指标日志最新有效标记与算法evalCount(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    algo_id = "User/custom-net"
    bench = {"id": "bench-custom-1", "task": "image-classification"}
    params = {"batch_size": 16}

    target = _make_eval_record("ev-u-new", algo_id, "v1.0.0", "bench-custom-1")
    same_combo_old = _make_eval_record(
        "ev-u-old", algo_id, "v1.0.0", "bench-custom-1", status="succeeded", is_latest_valid=True
    )
    same_algo_failed = _make_eval_record(
        "ev-u-failed", algo_id, "v0.9.0", "bench-custom-1", status="failed", is_latest_valid=False
    )
    diff_version = _make_eval_record(
        "ev-u-v2", algo_id, "v2.0.0", "bench-custom-1", status="succeeded", is_latest_valid=True
    )
    diff_algo = _make_eval_record(
        "ev-u-other-algo", "User/other-net", "v1.0.0", "bench-custom-1", status="succeeded", is_latest_valid=True
    )
    diff_bench = _make_eval_record(
        "ev-u-other-bench", algo_id, "v1.0.0", "bench-custom-2", status="succeeded", is_latest_valid=True
    )
    stores["custom"]["evals"] = [
        target,
        same_combo_old,
        same_algo_failed,
        diff_version,
        diff_algo,
        diff_bench,
    ]
    stores["custom"]["algorithms"] = [
        {"id": algo_id, "evalCount": 0, "versions": [{"version": "v1.0.0"}]},
        {"id": "User/other-net", "evalCount": 9, "versions": [{"version": "v1.0.0"}]},
    ]

    observed = {}
    fake_res = {
        "metrics": {"top1": 91.2, "f1": 91.2, "precision": 91.2, "recall": 91.2},
        "durationSec": 4.2,
        "peakGpuMemGB": 1.2,
        "latencyMs": 3.5,
        "hardware": FIXED_HW,
        "perClass": [{"label": "A", "f1": 91.2}],
        "errorSamples": [{"id": "s-3"}],
        "totalSamples": 200,
    }

    def fake_unified_eval(passed_algo_id, passed_ver, passed_bench, passed_params, on_progress=None):
        observed["args"] = (passed_algo_id, passed_ver, passed_bench, passed_params)
        cur = next(r for r in stores["custom"]["evals"] if r["id"] == "ev-u-new")
        observed["status_before_progress"] = cur["status"]
        on_progress(50, "进度消息")
        cur_mid = next(r for r in stores["custom"]["evals"] if r["id"] == "ev-u-new")
        observed["progress_after_callback"] = cur_mid["progress"]
        return fake_res

    monkeypatch.setattr(custom_registry, "run_unified_evaluation", fake_unified_eval)

    runners._run_unified_eval_bg("ev-u-new", algo_id, "v1.0.0", bench, params)

    assert observed == {
        "args": (algo_id, "v1.0.0", bench, params),
        "status_before_progress": "running",
        "progress_after_callback": 50,
    }
    evals = {r["id"]: r for r in stores["custom"]["evals"]}
    run = evals["ev-u-new"]
    assert run["status"] == "succeeded"
    assert run["progress"] == 100
    assert run["startedAt"] == FIXED_NOW
    assert run["finishedAt"] == FIXED_NOW
    assert run["metrics"] == fake_res["metrics"]
    assert run["durationSec"] == fake_res["durationSec"]
    assert run["peakGpuMemGB"] == fake_res["peakGpuMemGB"]
    assert run["latencyMs"] == fake_res["latencyMs"]
    assert run["hardware"] == fake_res["hardware"]
    assert run["perClass"] == fake_res["perClass"]
    assert run["errorSamples"] == fake_res["errorSamples"]
    assert run["isLatestValid"] is True
    assert len(run["logs"]) == 3
    assert run["logs"][0] == f"[scheduler] 开始在 {FIXED_HW} 上执行标准化真实评测"
    assert run["logs"][1] == "进度消息"
    assert run["logs"][2] == "[done] 真实评测完成（200 条样本，均耗 3.5 ms），已更新排行榜"

    assert evals["ev-u-old"]["isLatestValid"] is False
    assert evals["ev-u-v2"]["isLatestValid"] is True
    assert evals["ev-u-other-algo"]["isLatestValid"] is True
    assert evals["ev-u-other-bench"]["isLatestValid"] is True

    algos = {a["id"]: a for a in stores["custom"]["algorithms"]}
    expected_succeeded_count = len(
        [e for e in stores["custom"]["evals"] if e["algorithmId"] == algo_id and e["status"] == "succeeded"]
    )
    assert expected_succeeded_count == 4
    assert algos[algo_id]["evalCount"] == expected_succeeded_count
    assert algos["User/other-net"]["evalCount"] == 9


def test_run_unified_eval_bg_评测抛异常时标记失败并记录错误日志(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    fail_rec = _make_eval_record("ev-u-fail", "User/custom-net", "v1.0.0", "bench-custom-1")
    same_combo_old = _make_eval_record(
        "ev-u-fail-old",
        "User/custom-net",
        "v1.0.0",
        "bench-custom-1",
        status="succeeded",
        is_latest_valid=True,
    )
    stores["custom"]["evals"] = [fail_rec, same_combo_old]

    def fake_boom(algo_id, ver, bench, params, on_progress=None):
        on_progress(50, "进度消息")
        raise RuntimeError("boom")

    monkeypatch.setattr(custom_registry, "run_unified_evaluation", fake_boom)

    runners._run_unified_eval_bg("ev-u-fail", "User/custom-net", "v1.0.0", {"id": "bench-custom-1"}, {})

    evals = {r["id"]: r for r in stores["custom"]["evals"]}
    run = evals["ev-u-fail"]
    assert run["status"] == "failed"
    assert run["finishedAt"] == FIXED_NOW
    assert run["error"] == "boom"
    assert run["logs"][-1].startswith("[error] 评测失败：")
    assert run["logs"][-1] == "[error] 评测失败：boom"
    assert run["isLatestValid"] is False
    assert evals["ev-u-fail-old"]["isLatestValid"] is True


def test_run_unified_eval_bg_on_progress传None消息仅更新进度不追加日志(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    stores["custom"]["evals"] = [
        _make_eval_record("ev-u-prog-none", "User/custom-net", "v1.0.0", "bench-custom-1")
    ]
    observed = {}

    def fake_unified_eval(algo_id, ver, bench, params, on_progress=None):
        cur_before = next(r for r in stores["custom"]["evals"] if r["id"] == "ev-u-prog-none")
        observed["logs_before"] = list(cur_before["logs"])
        on_progress(30, None)
        cur_after = next(r for r in stores["custom"]["evals"] if r["id"] == "ev-u-prog-none")
        observed["progress_after_callback"] = cur_after["progress"]
        observed["logs_after_callback"] = list(cur_after["logs"])
        return {
            "metrics": {"top1": 80.0, "f1": 80.0, "precision": 80.0, "recall": 80.0},
            "durationSec": 1.0,
            "peakGpuMemGB": 0.5,
            "latencyMs": 2.0,
            "hardware": FIXED_HW,
            "perClass": [],
            "errorSamples": [],
            "totalSamples": 10,
        }

    monkeypatch.setattr(custom_registry, "run_unified_evaluation", fake_unified_eval)

    runners._run_unified_eval_bg("ev-u-prog-none", "User/custom-net", "v1.0.0", {"id": "bench-custom-1"}, {})

    assert observed["progress_after_callback"] == 30
    assert observed["logs_after_callback"] == observed["logs_before"]
    run = stores["custom"]["evals"][0]
    assert run["status"] == "succeeded"
    assert run["progress"] == 100
    assert len(run["logs"]) == 2
    assert run["logs"][0] == f"[scheduler] 开始在 {FIXED_HW} 上执行标准化真实评测"
    assert run["logs"][1] == "[done] 真实评测完成（10 条样本，均耗 2.0 ms），已更新排行榜"


def test_run_unified_eval_bg_评测记录不存在时不报错(monkeypatch, isolated_env):
    stores = isolated_env["stores"]
    existing = _make_eval_record("ev-u-keep", "User/custom-net", "v1.0.0", "bench-custom-1", status="succeeded")
    stores["custom"]["evals"] = [existing]

    def fake_unified_eval(algo_id, ver, bench, params, on_progress=None):
        on_progress(50, "进度消息")
        return {
            "metrics": {"top1": 80.0, "f1": 80.0, "precision": 80.0, "recall": 80.0},
            "durationSec": 1.0,
            "peakGpuMemGB": 0.5,
            "latencyMs": 2.0,
            "hardware": FIXED_HW,
            "perClass": [],
            "errorSamples": [],
            "totalSamples": 10,
        }

    monkeypatch.setattr(custom_registry, "run_unified_evaluation", fake_unified_eval)

    runners._run_unified_eval_bg("ev-u-missing", "User/custom-net", "v1.0.0", {"id": "bench-custom-1"}, {})

    assert stores["custom"]["evals"] == [existing]


# ==================== EVAL_LOCK：所有通道的评测串行执行 ====================


@pytest.mark.parametrize("channel", ["cat-dog", "dehaze", "unified"])
def test_其他评测持有EVAL_LOCK时排队保持queued_释放后才执行(monkeypatch, isolated_env, channel):
    """EVAL_LOCK 被占用时后台执行函数阻塞等待：记录保持 queued、评测函数未被调用；释放后正常完成"""
    import threading

    stores = isolated_env["stores"]
    called = threading.Event()
    res = {
        "metrics": {"top1": 90.0, "f1": 90.0, "precision": 90.0, "recall": 90.0, "psnr": 20.0, "ssim": 0.8},
        "durationSec": 1.0, "peakGpuMemGB": 0.1, "latencyMs": 2.0, "hardware": FIXED_HW,
        "perClass": [], "errorSamples": [], "correctSamples": 9, "totalSamples": 10,
    }

    def fake_eval(*_args, **_kwargs):
        called.set()
        return res

    if channel == "cat-dog":
        key, target = "state", lambda: runners._run_eval_bg("ev-lock", "Admin/cat-dog-classifier", "v1.0.0")
        monkeypatch.setattr(model_registry, "evaluate_version_on_test", fake_eval)
    elif channel == "dehaze":
        algo_id = next(iter(dehaze_registry.DEHAZE_ALGOS))
        key, target = "dehaze", lambda: runners._run_dehaze_eval_bg("ev-lock", algo_id)
        monkeypatch.setattr(dehaze_registry, "evaluate_dehaze_on_test", fake_eval)
    else:
        key, target = "custom", lambda: runners._run_unified_eval_bg("ev-lock", "Org/algo", "v1.0.0", {"id": "b"}, {})
        monkeypatch.setattr(custom_registry, "run_unified_evaluation", fake_eval)
    stores[key]["evals"] = [_make_eval_record("ev-lock", "a", "v1.0.0", "b")]

    eval_lock.EVAL_LOCK.acquire()
    try:
        worker = threading.Thread(target=target, daemon=True)
        worker.start()
        worker.join(timeout=0.3)
        assert worker.is_alive()
        assert not called.is_set()
        assert stores[key]["evals"][0]["status"] == "queued"
    finally:
        eval_lock.EVAL_LOCK.release()
    worker.join(timeout=5)
    assert not worker.is_alive()
    assert stores[key]["evals"][0]["status"] == "succeeded"
