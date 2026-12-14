import io
import zipfile

from fastapi.testclient import TestClient

from api import datasets, studio
from services import studio_engine, templates
import server


def test_no_evaluation_center_routes():
    with TestClient(server.app) as client:
        paths = client.get("/openapi.json").json()["paths"]
        for prefix in ("evals", "benchmarks", "standards", "templates/evaluator"):
            assert not any(path.startswith("/real-api/" + prefix) for path in paths)
        assert "/real-api/bootstrap" in paths


def test_工作室批量评测_透传参数与结果(monkeypatch):
    """nodes/edges/sampleCount 原样传给 run_studio_batch_eval，结果原样返回；sampleCount 缺省为 12"""
    calls = []

    def fake_batch_eval(nodes, edges, sample_count):
        calls.append((nodes, edges, sample_count))
        return {"metrics": {"psnr": 20.0}, "samples": []}

    monkeypatch.setattr(studio, "run_studio_batch_eval", fake_batch_eval)
    client = TestClient(server.app)
    nodes, edges = [{"id": "n1"}], [{"from": "n1", "to": "n2"}]

    resp = client.post("/real-api/studio/run-eval", json={"nodes": nodes, "edges": edges, "sampleCount": 5})
    assert resp.status_code == 200
    assert resp.json() == {"metrics": {"psnr": 20.0}, "samples": []}

    client.post("/real-api/studio/run-eval", json={"nodes": nodes, "edges": edges})
    assert calls == [(nodes, edges, 5), (nodes, edges, 12)]


def test_工作室批量评测_异常转为400(monkeypatch):
    """run_studio_batch_eval 抛出任何异常都转成 400，detail 为异常消息"""

    def boom(nodes, edges, sample_count):
        raise ValueError("流程图缺少输出节点")

    monkeypatch.setattr(studio, "run_studio_batch_eval", boom)
    resp = TestClient(server.app).post("/real-api/studio/run-eval", json={"nodes": [], "edges": []})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "流程图缺少输出节点"


def test_s6_unified_algorithm_template_structure():
    for task in ("image-classification", "image-dehazing", "server-fault", "power-forecast"):
        zbytes = templates.build_template_algorithm_zip(task)
        with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
            names = set(zf.namelist())
            assert "algo.yaml" in names
            assert "predictor.py" in names
            yaml_txt = zf.read("algo.yaml").decode("utf-8")
            assert f"standard: {task}@" in yaml_txt
            assert "entry: predictor.py" in yaml_txt


def test_published_pipeline_handles_python_settings():
    nodes = [
        {"id": "pre", "type": "preprocess", "config": {"enabled": True, "extra": None}},
        {"id": "base", "type": "algorithm", "config": {"algorithmId": "Admin/random"}},
    ]
    code, base_id = studio_engine.generate_pipeline_predictor_code(
        nodes, [{"source": "pre", "target": "base"}], "image-classification"
    )
    namespace = {}
    exec(code, namespace)
    assert base_id == "Admin/random"
    assert namespace["PRE_CONFIGS"] == [nodes[0]["config"]]
    assert namespace["run_algorithm"] is studio_engine.run_algorithm


def test_image_archive_includes_clear_images(tmp_path, monkeypatch):
    monkeypatch.setattr(datasets, "DEHAZE_DATA_DIR", tmp_path)
    part = tmp_path / "train"
    for folder in ("images", "clear"):
        (part / folder).mkdir(parents=True)
        (part / folder / "sample.jpg").write_bytes(b"sample")
    (part / "labels.csv").write_text("file_name,clear_file")
    with TestClient(server.app) as client:
        result = client.get("/real-api/datasets/Admin/dehaze-dataset/download/train")
        assert result.status_code == 200
        with zipfile.ZipFile(io.BytesIO(result.content)) as archive:
            assert archive.namelist() == [
                "train/labels.csv", "train/images/sample.jpg", "train/clear/sample.jpg"
            ]


def test_series_metadata_and_labels(tmp_path):
    from standards import power_forecast, server_fault

    for standard, other in [(power_forecast, server_fault), (server_fault, power_forecast)]:
        (tmp_path / "meta.json").write_text('{"task": "' + standard.TASK + '"}')
        assert standard.read_meta(tmp_path)["task"] == standard.TASK
        assert other.read_meta(tmp_path) is None
        record = dict.fromkeys(standard.LABEL_COLUMNS, "test")
        standard.write_labels(tmp_path / "train/labels.csv", [record])
        assert standard.read_labels(tmp_path, "train") == [record]
        size, digest = standard.pack_zip(tmp_path, "train")
        assert size > 0 and digest.startswith("sha256:")
