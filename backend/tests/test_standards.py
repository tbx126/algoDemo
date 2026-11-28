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


@pytest.mark.parametrize("task", sorted(STANDARDS))
def test_每个指标都有口径说明(task):
    """评测规则页按指标展示口径说明；空说明会显示「—」，让用户无从知道指标怎么算。"""
    missing = [m.key for m in STANDARDS[task].metrics if not (m.desc or "").strip()]
    assert not missing, f"{task} 的指标缺少口径说明：{missing}"


def test_平台性能指标都有口径说明():
    missing = [m.key for m in PLATFORM_METRICS if not (m.desc or "").strip()]
    assert not missing, f"平台指标缺少口径说明：{missing}"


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


@pytest.mark.parametrize("peak, expect_mem", [(1.37, True), (None, False)])
def test_平台性能指标_显存峰值按实测写入_测不到时不写(tmp_path, monkeypatch, peak, expect_mem):
    """latency_ms 总是写入；peak_mem_gb 只在测到 GPU 显存峰值时写入（不再固定 0.25）"""
    _write_dataset(tmp_path, "ocr")
    monkeypatch.setattr(custom_registry, "_resolve_dataset_test_dir", lambda dataset_id: (tmp_path, "/files"))
    monkeypatch.setattr(custom_registry, "_run_any_algo_on_bytes", lambda *a, **k: _fake_algo_output("ocr"))
    monkeypatch.setattr(custom_registry, "hardware_label", lambda: "test-hw")
    monkeypatch.setattr(custom_registry, "_gpu_peak_gb", lambda: peak)
    keys = [m.key for m in PLATFORM_METRICS]
    bench = {"id": "t-ocr", "task": "ocr", "datasetId": "Admin/test", "metrics": [{"key": k} for k in keys]}

    res = custom_registry.run_unified_evaluation("Org/algo", "v1.0.0", bench, {})

    assert "latency_ms" in res["metrics"]
    assert res["peakGpuMemGB"] == peak
    assert ("peak_mem_gb" in res["metrics"]) is expect_mem
    if expect_mem:
        assert res["metrics"]["peak_mem_gb"] == peak


def test_检测评测输出真实mAP_完美预测为100(tmp_path, monkeypatch):
    """检测框与真值完全重合、类别一致时，mAP@50 与 mAP@[.5:.95] 都应为 100"""
    _write_dataset(tmp_path, "object-detection")
    monkeypatch.setattr(custom_registry, "_resolve_dataset_test_dir", lambda dataset_id: (tmp_path, "/files"))
    monkeypatch.setattr(custom_registry, "hardware_label", lambda: "test-hw")

    def perfect(algorithm_id, version, task, image_bytes, params):
        # 两张 8×8 图片的真值框（像素坐标）换算成归一化 xywh；两张图内容相同，按调用顺序返回
        perfect.calls += 1
        x1, y1, x2, y2 = (0.1, 0.1, 0.5, 0.5) if perfect.calls == 1 else (0.2, 0.2, 0.6, 0.6)
        return {"detections": [{"label": "人员", "score": 0.9, "box": [x1 / 8, y1 / 8, (x2 - x1) / 8, (y2 - y1) / 8]}], "latencyMs": 1.0}

    perfect.calls = 0
    monkeypatch.setattr(custom_registry, "_run_any_algo_on_bytes", perfect)
    bench = {"id": "t-det", "task": "object-detection", "datasetId": "Admin/test", "metrics": []}

    res = custom_registry.run_unified_evaluation("Org/algo", "v1.0.0", bench, {})

    assert res["metrics"] == {"map": 100.0, "map50": 100.0, "precision": 100.0, "recall": 100.0}


# ==================== 已知答案：图像识别 / OCR / 去雾 ====================
# 在两张图的最小测试集上真实运行 run_unified_evaluation，结果必须等于手算值。
# 测试集：图像识别真值为 [猫, 狗]；OCR 真值为 ["ABC", "XYZ"]；去雾真值为纯灰 128。


def _run_with_outputs(tmp_path, monkeypatch, task: str, outputs: list[dict]) -> dict:
    """按调用顺序为两张图返回给定的算法输出，返回评测指标"""
    _write_dataset(tmp_path, task)
    monkeypatch.setattr(custom_registry, "_resolve_dataset_test_dir", lambda dataset_id: (tmp_path, "/files"))
    monkeypatch.setattr(custom_registry, "hardware_label", lambda: "test-hw")
    it = iter(outputs)
    monkeypatch.setattr(custom_registry, "_run_any_algo_on_bytes", lambda *a, **k: {**next(it), "latencyMs": 1.0})
    bench = {"id": f"t-{task}", "task": task, "datasetId": "Admin/test", "metrics": []}
    return custom_registry.run_unified_evaluation("Org/algo", "v1.0.0", bench, {})["metrics"]


def _cls(label: str) -> dict:
    return {"classification": [{"label": label, "score": 0.9}]}


@pytest.mark.parametrize(
    "preds, expected",
    [
        (["猫", "狗"], {"top1": 100.0, "f1": 100.0, "precision": 100.0, "recall": 100.0}),  # 全对
        (["狗", "猫"], {"top1": 0.0, "f1": 0.0, "precision": 0.0, "recall": 0.0}),  # 全错
        # 常数预测「猫」：猫 P=0.5 R=1 F1=2/3；狗 P=R=F1=0 → 宏平均 P=25、R=50、F1=33.33
        (["猫", "猫"], {"top1": 50.0, "f1": 33.33, "precision": 25.0, "recall": 50.0}),
    ],
    ids=["全对", "全错", "常数预测"],
)
def test_图像识别指标已知答案(tmp_path, monkeypatch, preds, expected):
    assert _run_with_outputs(tmp_path, monkeypatch, "image-classification", [_cls(p) for p in preds]) == expected


@pytest.mark.parametrize(
    "preds, expected",
    [
        (["ABC", "XYZ"], {"char_acc": 100.0, "exact_acc": 100.0, "cer": 0.0}),  # 全对
        (["", ""], {"char_acc": 0.0, "exact_acc": 0.0, "cer": 100.0}),  # 全空：6 个字符全部删除
        (["ABD", "XYZ"], {"char_acc": 83.33, "exact_acc": 50.0, "cer": 16.67}),  # 错 1 个字符：1 / 6
        # 多识别出 12 个字符：CER = 12 / 6 = 200%，字符准确率截断为 0
        (["ABC" + "X" * 6, "XYZ" + "X" * 6], {"char_acc": 0.0, "exact_acc": 0.0, "cer": 200.0}),
    ],
    ids=["全对", "全空", "错一个字符", "过长输出"],
)
def test_OCR指标已知答案(tmp_path, monkeypatch, preds, expected):
    assert _run_with_outputs(tmp_path, monkeypatch, "ocr", [{"text": p} for p in preds]) == expected


def _gray_url(level: int) -> dict:
    return {"outputImage": "data:image/png;base64," + base64.b64encode(_png((level, level, level))).decode()}


def test_去雾指标已知答案_完美复原为PSNR上限50与SSIM为1(tmp_path, monkeypatch):
    m = _run_with_outputs(tmp_path, monkeypatch, "image-dehazing", [_gray_url(128), _gray_url(128)])
    assert m == {"psnr": 50.0, "ssim": 1.0}


def test_去雾指标已知答案_整体偏差两个灰度级(tmp_path, monkeypatch):
    """输出 126、真值 128：MSE = (2/255)²，PSNR = 20·log10(255/2) ≈ 42.11 dB"""
    m = _run_with_outputs(tmp_path, monkeypatch, "image-dehazing", [_gray_url(126), _gray_url(126)])
    assert m["psnr"] == 42.11
    assert 0.99 < m["ssim"] < 1.0


# ==================== 目录接口 ====================


def test_标准目录接口列出全部标准与平台指标():
    resp = TestClient(server.app).get("/real-api/standards")
    assert resp.status_code == 200
    body = resp.json()
    assert {s["task"] for s in body["standards"]} == set(STANDARDS)
    assert [m["key"] for m in body["platformMetrics"]] == [m.key for m in PLATFORM_METRICS]
    det = next(s for s in body["standards"] if s["task"] == "object-detection")
    assert all(not m["known_issue"] for m in det["metrics"])
    assert all(not m["known_issue"] for m in body["platformMetrics"])


def test_单个标准接口与不存在的任务():
    client = TestClient(server.app)
    resp = client.get("/real-api/standards/server-fault")
    assert resp.status_code == 200
    assert resp.json()["self_service"] is False
    assert [p["id"] for p in resp.json()["panels"]] == [p.id for p in STANDARDS["server-fault"].panels]
    missing = client.get("/real-api/standards/no-such-task")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "评测标准不存在：no-such-task"
