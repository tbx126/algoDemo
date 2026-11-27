"""评测标准声明的测试：声明与实际计算一致、声明自洽、目录接口可用。"""
import base64
import csv
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import custom_registry
import power_forecast_std as pstd
import server
import server_fault_std as sfstd
from standards.base import PLATFORM_METRICS
from standards.registry import STANDARDS, get_standard

IMAGE_TASKS = ["image-classification", "image-dehazing", "object-detection", "ocr"]


def _concrete_keys(std) -> set[str]:
    """标准声明能产出的具体指标 key：无参数指标用定义 key，带参数指标用历史别名（S1 阶段输出仍是旧 key）。"""
    keys: set[str] = set()
    for m in std.metrics:
        keys |= set(m.aliases) if m.params else {m.key}
    return keys


# ==================== 声明自洽 ====================


def test_注册表覆盖六个已实现评测的任务类型():
    assert set(STANDARDS) == {"image-classification", "image-dehazing", "object-detection", "ocr", "server-fault", "power-forecast"}


@pytest.mark.parametrize("task", sorted(STANDARDS))
def test_每个标准的声明自洽(task):
    std = STANDARDS[task]
    keys = [m.key for m in std.metrics]
    assert len(keys) == len(set(keys)), "指标 key 重复"
    assert any(m.primary_ok for m in std.metrics), "至少要有一个可作主指标的指标"
    panel_ids = [p.id for p in std.panels]
    assert len(panel_ids) == len(set(panel_ids)), "面板 id 重复"
    for m in std.metrics:
        if m.requires_output:
            assert m.requires_output in std.interface["outputs"], f"{m.key} 依赖未声明的输出 {m.requires_output}"
        for p in m.params:
            assert "{" + p.key + "}" in m.label, f"{m.key} 的名称没有 {{{p.key}}} 占位"
        for alias, values in m.aliases.items():
            assert set(values) == {p.key for p in m.params}, f"别名 {alias} 的参数与声明不一致"
    for p in list(std.params) + [q for m in std.metrics for q in m.params]:
        if p.choices:
            assert p.default in p.choices
        if p.min is not None:
            assert p.default >= p.min
        if p.max is not None:
            assert p.default <= p.max


def test_按历史别名能找到带参数的指标定义():
    cls = get_standard("image-classification")
    assert cls.metric("top1").key == "top_k_acc"
    assert cls.metric("top_k_acc").aliases["top1"] == {"k": 1}
    assert cls.metric("not-a-metric") is None


# ==================== 声明与实际计算一致 ====================


@pytest.mark.parametrize("std_mod, task", [(sfstd, "server-fault"), (pstd, "power-forecast")])
def test_时序标准的指标与std模块单一来源一致(std_mod, task):
    std = STANDARDS[task]
    declared = [(m.key, m.label, m.higher_is_better, m.unit, m.primary_ok) for m in std.metrics]
    source = [(d["key"], d["label"], d["higherIsBetter"], d.get("unit", ""), bool(d.get("primary"))) for d in std_mod.METRICS]
    assert declared == source


def _png(color=(120, 120, 120)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="PNG")
    return buf.getvalue()


def _write_dataset(tmp_path, task: str):
    """为每个图像任务写一个两行的最小测试集（images/ + labels.csv）。"""
    img_dir = tmp_path / "images"
    img_dir.mkdir()
    for name in ("a.png", "b.png"):
        (img_dir / name).write_bytes(_png())
    if task == "image-dehazing":
        clear = tmp_path / "clear"
        clear.mkdir()
        for name in ("a.png", "b.png"):
            (clear / name).write_bytes(_png((128, 128, 128)))
        rows = [{"file_name": f"images/{n}", "clear_file": f"clear/{n}", "beta": b} for n, b in (("a.png", 1.0), ("b.png", 2.0))]
    elif task == "image-classification":
        rows = [{"file_name": "images/a.png", "label": "猫"}, {"file_name": "images/b.png", "label": "狗"}]
    elif task == "object-detection":
        rows = [
            {"file_name": "images/a.png", "label": "人员", "x_min": 0.1, "y_min": 0.1, "x_max": 0.5, "y_max": 0.5},
            {"file_name": "images/b.png", "label": "人员", "x_min": 0.2, "y_min": 0.2, "x_max": 0.6, "y_max": 0.6},
        ]
    else:  # ocr
        rows = [{"file_name": "images/a.png", "text": "ABC", "category": "金额"}, {"file_name": "images/b.png", "text": "XYZ", "category": "日期"}]
    with (tmp_path / "labels.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _fake_algo_output(task: str) -> dict:
    if task == "image-dehazing":
        return {"outputImage": "data:image/png;base64," + base64.b64encode(_png((126, 126, 126))).decode(), "latencyMs": 1.0}
    if task == "image-classification":
        return {"classification": [{"label": "猫", "score": 0.9}, {"label": "狗", "score": 0.1}], "latencyMs": 1.0}
    if task == "object-detection":
        return {"detections": [{"label": "人员", "score": 0.9, "box": [0.1, 0.1, 0.5, 0.5]}], "latencyMs": 1.0}
    return {"text": "ABC", "latencyMs": 1.0}


@pytest.mark.parametrize("task", IMAGE_TASKS)
def test_图像标准声明的指标与统一评测实际输出一致(tmp_path, monkeypatch, task):
    """在最小测试集上真实运行 run_unified_evaluation，输出的指标 key 必须正好是标准声明的那些"""
    _write_dataset(tmp_path, task)
    monkeypatch.setattr(custom_registry, "_resolve_dataset_test_dir", lambda dataset_id: (tmp_path, "/files"))
    monkeypatch.setattr(custom_registry, "_run_any_algo_on_bytes", lambda *a, **k: _fake_algo_output(task))
    monkeypatch.setattr(custom_registry, "hardware_label", lambda: "test-hw")
    bench = {"id": f"t-{task}", "task": task, "datasetId": "Admin/test", "metrics": []}

    res = custom_registry.run_unified_evaluation("Org/algo", "v1.0.0", bench, {})

    assert set(res["metrics"]) == _concrete_keys(STANDARDS[task])


def test_平台性能指标只在基准声明时写入(tmp_path, monkeypatch):
    _write_dataset(tmp_path, "ocr")
    monkeypatch.setattr(custom_registry, "_resolve_dataset_test_dir", lambda dataset_id: (tmp_path, "/files"))
    monkeypatch.setattr(custom_registry, "_run_any_algo_on_bytes", lambda *a, **k: _fake_algo_output("ocr"))
    monkeypatch.setattr(custom_registry, "hardware_label", lambda: "test-hw")
    keys = [m.key for m in PLATFORM_METRICS]
    bench = {"id": "t-ocr", "task": "ocr", "datasetId": "Admin/test", "metrics": [{"key": k} for k in keys]}

    res = custom_registry.run_unified_evaluation("Org/algo", "v1.0.0", bench, {})

    assert set(keys) <= set(res["metrics"])


# ==================== 目录接口 ====================


def test_标准目录接口列出全部标准与平台指标():
    resp = TestClient(server.app).get("/real-api/standards")
    assert resp.status_code == 200
    body = resp.json()
    assert {s["task"] for s in body["standards"]} == set(STANDARDS)
    assert [m["key"] for m in body["platformMetrics"]] == [m.key for m in PLATFORM_METRICS]
    det = next(s for s in body["standards"] if s["task"] == "object-detection")
    assert next(m for m in det["metrics"] if m["key"] == "map")["known_issue"]


def test_单个标准接口与不存在的任务():
    client = TestClient(server.app)
    resp = client.get("/real-api/standards/server-fault")
    assert resp.status_code == 200
    assert resp.json()["self_service"] is False
    assert [p["id"] for p in resp.json()["panels"]] == [p.id for p in STANDARDS["server-fault"].panels]
    missing = client.get("/real-api/standards/no-such-task")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "评测标准不存在：no-such-task"
