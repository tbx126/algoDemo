"""POST /real-api/evals 接口（trigger_real_eval 与 _trigger_unified_eval）的特征测试"""
import threading
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app_state
import custom_registry
import dehaze_registry
import evals.dispatch
import evals.runners
import model_registry
import power_forecast_api
import server
import server_fault_api


@pytest.fixture
def eval_env(monkeypatch):
    """隔离状态读写、后台线程、外部通道与硬件标签的测试环境"""
    dehaze_algos_state = {
        algo_id: [
            {
                "version": spec.version,
                "imageDigest": f"sha256:dehaze-img-{spec.arch}",
                "weightsHash": f"sha256:dehaze-wt-{spec.arch}",
            }
        ]
        for algo_id, spec in dehaze_registry.DEHAZE_ALGOS.items()
    }

    env = SimpleNamespace(
        state={
            "versions": [
                {
                    "version": "v1.0.0",
                    "imageDigest": "sha256:catdog-v1",
                    "weightsHash": "sha256:weights-v1",
                },
                {
                    "version": "v2.0.0",
                    "imageDigest": "sha256:catdog-v2",
                    "weightsHash": "sha256:weights-v2",
                },
            ],
            "evals": [],
        },
        dehaze_state={
            "algorithms": dehaze_algos_state,
            "evals": [],
        },
        custom_state={
            "algorithms": [],
            "datasets": [],
            "benchmarks": [],
            "evals": [],
        },
        threads=[],
        client=None,
    )

    def fake_load_state():
        return env.state

    def fake_save_state(st):
        env.state = st

    def fake_load_dehaze_state():
        return env.dehaze_state

    def fake_save_dehaze_state(dst):
        env.dehaze_state = dst

    def fake_load_custom_state():
        return env.custom_state

    def fake_save_custom_state(cst):
        env.custom_state = cst

    class FakeThread:
        def __init__(self, target=None, args=(), kwargs=None, daemon=None):
            self.target = target
            self.args = args
            self.kwargs = kwargs
            self.daemon = daemon
            self.started = False
            env.threads.append(self)

        def start(self):
            self.started = True

    def fail_meta(*args, **kwargs):
        raise AssertionError("不应读取真实元数据")

    monkeypatch.setattr(app_state, "load_state", fake_load_state)
    monkeypatch.setattr(app_state, "save_state", fake_save_state)
    monkeypatch.setattr(app_state, "load_dehaze_state", fake_load_dehaze_state)
    monkeypatch.setattr(app_state, "save_dehaze_state", fake_save_dehaze_state)
    monkeypatch.setattr(custom_registry, "load_custom_state", fake_load_custom_state)
    monkeypatch.setattr(custom_registry, "save_custom_state", fake_save_custom_state)
    monkeypatch.setattr(app_state, "load_dataset_meta", fail_meta)
    monkeypatch.setattr(app_state, "load_dehaze_meta", fail_meta)
    # 仅替换 evals.dispatch 模块引用的 threading，避免影响 TestClient 内部 anyio 线程
    monkeypatch.setattr(
        evals.dispatch,
        "threading",
        SimpleNamespace(Thread=FakeThread, Lock=threading.Lock),
    )
    monkeypatch.setattr(server_fault_api, "trigger_eval_sf", lambda *args, **kwargs: None)
    monkeypatch.setattr(power_forecast_api, "trigger_eval_pf", lambda *args, **kwargs: None)
    monkeypatch.setattr(model_registry, "hardware_label", lambda: "MockGPU (24GB)")

    env.client = TestClient(server.app)
    return env


def test_sf_通道命中时直接返回(eval_env, monkeypatch):
    """trigger_eval_sf 返回非 None 时直接返回其结果，不再调用 pf 或其他通道"""
    sf_calls = []
    expected = {"id": "ev-sf-9001", "status": "queued", "channel": "sf"}

    def fake_sf(algo_id, version, bench_id, submitted_by):
        sf_calls.append((algo_id, version, bench_id, submitted_by))
        return expected

    def fail_pf(*args, **kwargs):
        raise AssertionError("sf 命中后不应再调用 trigger_eval_pf")

    monkeypatch.setattr(server_fault_api, "trigger_eval_sf", fake_sf)
    monkeypatch.setattr(power_forecast_api, "trigger_eval_pf", fail_pf)

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "Admin/cat-dog-classifier",
            "algoVersion": "v1.0.0",
            "benchmarkId": "cat-dog-cls-bench",
            "submittedBy": "alice",
        },
    )

    assert resp.status_code == 200
    assert resp.json() == expected
    assert sf_calls == [("Admin/cat-dog-classifier", "v1.0.0", "cat-dog-cls-bench", "alice")]
    assert eval_env.threads == []


def test_pf_通道命中时直接返回(eval_env, monkeypatch):
    """trigger_eval_sf 返回 None 且 trigger_eval_pf 返回非 None 时直接返回 pf 结果"""
    pf_calls = []
    expected = {"id": "ev-pf-9002", "status": "queued", "channel": "pf"}

    def fake_pf(algo_id, version, bench_id, submitted_by):
        pf_calls.append((algo_id, version, bench_id, submitted_by))
        return expected

    monkeypatch.setattr(power_forecast_api, "trigger_eval_pf", fake_pf)

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "Admin/power-algo",
            "algoVersion": "v1.0.0",
            "benchmarkId": "power-bench",
        },
    )

    assert resp.status_code == 200
    assert resp.json() == expected
    assert pf_calls == [("Admin/power-algo", "v1.0.0", "power-bench", "admin")]
    assert eval_env.threads == []


def test_去雾通道_状态为空返回503(eval_env):
    """dehaze state 为 None 时返回 503"""
    algo_id = next(iter(dehaze_registry.DEHAZE_ALGOS))
    eval_env.dehaze_state = None

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": algo_id,
            "algoVersion": "v1.0.0",
            "benchmarkId": "dehaze-bench",
        },
    )

    assert resp.status_code == 503
    assert resp.json()["detail"] == "去雾模型尚未初始化"
    assert eval_env.threads == []


def test_去雾通道_版本不存在返回404(eval_env):
    """dehaze 算法版本不在 dehaze state 中时返回 404"""
    algo_id = next(iter(dehaze_registry.DEHAZE_ALGOS))

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": algo_id,
            "algoVersion": "v9.9.9",
            "benchmarkId": "dehaze-bench",
        },
    )

    assert resp.status_code == 404
    assert resp.json()["detail"] == "版本不存在"
    assert eval_env.threads == []


def test_去雾通道_成功入队并记录字段与后台线程(eval_env):
    """dehaze 通道入队时生成 ev-dehaze- 编号、插至 evals 首位并启动去雾后台线程"""
    algo_id, spec = next((k, v) for k, v in dehaze_registry.DEHAZE_ALGOS.items() if v.arch == "dcp")
    eval_env.dehaze_state["evals"] = [
        {"id": "ev-dehaze-1001"},
        {"id": "ev-dehaze-1002"},
    ]

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": algo_id,
            "algoVersion": spec.version,
            "benchmarkId": "dehaze-bench",
            "submittedBy": "tester",
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == "ev-dehaze-1003"
    assert data["status"] == "queued"
    assert data["progress"] == 0
    assert data["evaluatorVersion"] == "v1.0.0"
    assert data["params"] == {"tile_size": 0, "amp_fp16": spec.arch != "dcp"}
    assert data["hardware"] == "CPU (NumPy + Pillow)"
    assert data["submittedBy"] == "tester"
    assert data["isLatestValid"] is False
    assert eval_env.dehaze_state["evals"][0] == data
    assert len(eval_env.dehaze_state["evals"]) == 3

    assert len(eval_env.threads) == 1
    thread = eval_env.threads[0]
    assert thread.target is evals.runners._run_dehaze_eval_bg
    assert thread.args == (data["id"], algo_id)
    assert thread.daemon is True
    assert thread.started is True


def test_去雾通道_非dcp算法启用fp16并采用硬件标签(eval_env):
    """非 dcp 去雾算法入队时开启 amp_fp16 并使用 hardware_label 返回的硬件标签"""
    algo_id, spec = next((k, v) for k, v in dehaze_registry.DEHAZE_ALGOS.items() if v.arch != "dcp")
    eval_env.dehaze_state["evals"] = [{"id": "ev-dehaze-1001"}]

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": algo_id,
            "algoVersion": spec.version,
            "benchmarkId": "dehaze-bench",
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == "ev-dehaze-1002"
    assert data["status"] == "queued"
    assert data["progress"] == 0
    assert data["evaluatorVersion"] == "v1.0.0"
    assert data["params"] == {"tile_size": 0, "amp_fp16": True}
    assert data["hardware"] == "MockGPU (24GB)"
    assert data["submittedBy"] == "admin"
    assert data["isLatestValid"] is False
    assert eval_env.dehaze_state["evals"][0] == data

    assert len(eval_env.threads) == 1
    thread = eval_env.threads[0]
    assert thread.target is evals.runners._run_dehaze_eval_bg
    assert thread.args == (data["id"], algo_id)
    assert thread.daemon is True
    assert thread.started is True


def test_猫狗通道_未知版本返回400(eval_env):
    """Admin/cat-dog-classifier 版本不在 VERSION_SPECS 时返回 400"""
    assert "v9.9.9" not in model_registry.VERSION_SPECS

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "Admin/cat-dog-classifier",
            "algoVersion": "v9.9.9",
            "benchmarkId": "cat-dog-cls-bench",
        },
    )

    assert resp.status_code == 400
    assert resp.json()["detail"] == "未知版本：v9.9.9"
    assert eval_env.threads == []


def test_猫狗通道_版本未就绪返回404(eval_env):
    """版本在 VERSION_SPECS 中但不在 state.versions 中时返回 404"""
    assert "v3.0.0" in model_registry.VERSION_SPECS

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "Admin/cat-dog-classifier",
            "algoVersion": "v3.0.0",
            "benchmarkId": "cat-dog-cls-bench",
        },
    )

    assert resp.status_code == 404
    assert resp.json()["detail"] == "版本不存在"
    assert eval_env.threads == []


def test_猫狗通道_成功入队并记录字段与后台线程(eval_env):
    """Admin/cat-dog-classifier 成功入队时记录分类参数并启动 _run_eval_bg"""
    eval_env.state["evals"] = [{"id": "ev-real-1001"}]

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "Admin/cat-dog-classifier",
            "algoVersion": "v1.0.0",
            "benchmarkId": "cat-dog-cls-bench",
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == "ev-real-1002"
    assert data["status"] == "queued"
    assert data["progress"] == 0
    assert data["evaluatorVersion"] == "v1.2.0"
    assert data["params"] == {
        "input_size": model_registry.VERSION_SPECS["v1.0.0"].input_size,
        "batch_size": 64,
        "fp16": True,
    }
    assert data["hardware"] == "MockGPU (24GB)"
    assert data["imageDigest"] == "sha256:catdog-v1"
    assert data["weightsHash"] == "sha256:weights-v1"
    assert data["submittedBy"] == "admin"
    assert data["isLatestValid"] is False
    assert eval_env.state["evals"][0] == data

    assert len(eval_env.threads) == 1
    thread = eval_env.threads[0]
    assert thread.target is evals.runners._run_eval_bg
    assert thread.args == (data["id"], "Admin/cat-dog-classifier", "v1.0.0")
    assert thread.daemon is True
    assert thread.started is True


def test_随机基线通道_成功入队并固定CPU参数(eval_env):
    """Admin/random 在 cat-dog-cls-bench 上使用 uniform_random 参数与固定 CPU 硬件标签"""
    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "Admin/random",
            "algoVersion": "v1.0.0",
            "benchmarkId": "cat-dog-cls-bench",
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["id"].startswith("ev-real-")
    assert data["status"] == "queued"
    assert data["progress"] == 0
    assert data["evaluatorVersion"] == "v1.2.0"
    assert data["params"] == {"mode": "uniform_random"}
    assert data["hardware"] == "CPU · Python random"
    assert data["submittedBy"] == "admin"
    assert data["isLatestValid"] is False
    assert eval_env.state["evals"][0] == data

    assert len(eval_env.threads) == 1
    thread = eval_env.threads[0]
    assert thread.target is evals.runners._run_eval_bg
    assert thread.args == (data["id"], "Admin/random", "v1.0.0")
    assert thread.daemon is True
    assert thread.started is True


def test_随机基线通道_任意版本号成功入队(eval_env):
    """Admin/random 不校验 VERSION_SPECS，使用任意版本号也能成功入队"""
    assert "v9.9.9" not in model_registry.VERSION_SPECS

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "Admin/random",
            "algoVersion": "v9.9.9",
            "benchmarkId": "cat-dog-cls-bench",
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == "ev-real-1001"
    assert data["algoVersion"] == "v9.9.9"
    assert data["status"] == "queued"
    assert data["progress"] == 0
    assert data["evaluatorVersion"] == "v1.2.0"
    assert data["params"] == {"mode": "uniform_random"}
    assert data["hardware"] == "CPU · Python random"
    assert data["submittedBy"] == "admin"
    assert data["isLatestValid"] is False
    assert eval_env.state["evals"][0] == data

    assert len(eval_env.threads) == 1
    thread = eval_env.threads[0]
    assert thread.target is evals.runners._run_eval_bg
    assert thread.args == (data["id"], "Admin/random", "v9.9.9")
    assert thread.daemon is True
    assert thread.started is True


@pytest.mark.parametrize(
    ("algorithm_id", "benchmark_id"),
    [
        (next(iter(dehaze_registry.DEHAZE_ALGOS)), "other-bench"),
        ("Admin/cat-dog-classifier", "other-bench"),
    ],
)
def test_跨通道回退到统一通道(eval_env, monkeypatch, algorithm_id, benchmark_id):
    """去雾算法配非 dehaze-bench、猫狗算法配非 cat-dog-cls-bench 时均进入 _trigger_unified_eval"""
    bench = {"id": benchmark_id, "evaluatorVersion": "v1.5.0"}
    algo = {"id": algorithm_id}
    vrec = {"version": "v1.0.0", "imageDigest": "sha256:u-img", "weightsHash": "sha256:u-wt"}
    monkeypatch.setattr(evals.dispatch, "_find_any_benchmark", lambda bench_id: bench)
    monkeypatch.setattr(evals.dispatch, "_find_any_algo_version", lambda algo_id, version: (algo, vrec))

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": algorithm_id,
            "algoVersion": "v1.0.0",
            "benchmarkId": benchmark_id,
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["id"].startswith("ev-custom-")
    assert data["algorithmId"] == algorithm_id
    assert data["benchmarkId"] == benchmark_id
    assert data["status"] == "queued"
    assert data["evaluatorVersion"] == "v1.5.0"
    assert eval_env.custom_state["evals"][0] == data

    assert len(eval_env.threads) == 1
    thread = eval_env.threads[0]
    assert thread.target is evals.runners._run_unified_eval_bg
    assert thread.args == (data["id"], algorithm_id, "v1.0.0", bench, {})
    assert thread.daemon is True
    assert thread.started is True


def test_统一通道_基准不存在返回404(eval_env, monkeypatch):
    """_find_any_benchmark 返回 None 时统一通道返回 404"""
    monkeypatch.setattr(evals.dispatch, "_find_any_benchmark", lambda bench_id: None)
    monkeypatch.setattr(
        evals.dispatch,
        "_find_any_algo_version",
        lambda algo_id, version: ({"id": algo_id}, {"version": version}),
    )

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "User/my-algo",
            "algoVersion": "v1.0.0",
            "benchmarkId": "missing-bench",
        },
    )

    assert resp.status_code == 404
    assert resp.json()["detail"] == "真实评测基准不存在：missing-bench"
    assert eval_env.threads == []


@pytest.mark.parametrize(
    "algo_pair",
    [
        (None, None),
        ({"id": "User/my-algo"}, None),
    ],
)
def test_统一通道_算法或版本不存在返回404(eval_env, monkeypatch, algo_pair):
    """_find_any_algo_version 返回缺算法或缺版本时统一通道返回 404"""
    monkeypatch.setattr(evals.dispatch, "_find_any_benchmark", lambda bench_id: {"id": bench_id})
    monkeypatch.setattr(evals.dispatch, "_find_any_algo_version", lambda algo_id, version: algo_pair)

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "User/my-algo",
            "algoVersion": "v2.0.0",
            "benchmarkId": "custom-bench",
        },
    )

    assert resp.status_code == 404
    assert resp.json()["detail"] == "真实算法或版本不存在：User/my-algo@v2.0.0"
    assert eval_env.threads == []


def test_统一通道_成功入队并读取基准与版本元信息(eval_env, monkeypatch):
    """统一通道成功入队时使用基准 evaluatorVersion、版本摘要信息并启动 _run_unified_eval_bg"""
    bench = {"id": "custom-bench", "evaluatorVersion": "v2.5.0"}
    algo = {"id": "User/my-algo", "task": "image-classification"}
    vrec = {
        "version": "v1.0.0",
        "imageDigest": "sha256:img-123",
        "weightsHash": "sha256:wt-456",
    }
    monkeypatch.setattr(evals.dispatch, "_find_any_benchmark", lambda bench_id: bench)
    monkeypatch.setattr(evals.dispatch, "_find_any_algo_version", lambda algo_id, version: (algo, vrec))
    eval_env.custom_state["evals"] = [{"id": "ev-custom-1001"}]

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "User/my-algo",
            "algoVersion": "v1.0.0",
            "benchmarkId": "custom-bench",
            "submittedBy": "bob",
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == "ev-custom-1002"
    assert data["status"] == "queued"
    assert data["progress"] == 0
    assert data["evaluatorVersion"] == "v2.5.0"
    assert data["imageDigest"] == "sha256:img-123"
    assert data["weightsHash"] == "sha256:wt-456"
    assert data["params"] == {}
    assert data["hardware"] == "MockGPU (24GB)"
    assert data["logs"][0].startswith("[scheduler]")
    assert eval_env.custom_state["evals"][0] == data

    assert len(eval_env.threads) == 1
    thread = eval_env.threads[0]
    assert thread.target is evals.runners._run_unified_eval_bg
    assert thread.args == (data["id"], "User/my-algo", "v1.0.0", bench, {})
    assert thread.daemon is True
    assert thread.started is True


def test_统一通道_缺省字段回退默认值(eval_env, monkeypatch):
    """基准缺省 evaluatorVersion 时回退 v1.0.0，版本缺省摘要字段时回退空串"""
    bench = {"id": "custom-bench"}
    algo = {"id": "User/my-algo"}
    vrec = {"version": "v1.0.0"}
    monkeypatch.setattr(evals.dispatch, "_find_any_benchmark", lambda bench_id: bench)
    monkeypatch.setattr(evals.dispatch, "_find_any_algo_version", lambda algo_id, version: (algo, vrec))

    resp = eval_env.client.post(
        "/real-api/evals",
        json={
            "algorithmId": "User/my-algo",
            "algoVersion": "v1.0.0",
            "benchmarkId": "custom-bench",
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["id"].startswith("ev-custom-")
    assert data["evaluatorVersion"] == "v1.0.0"
    assert data["imageDigest"] == ""
    assert data["weightsHash"] == ""
    assert data["logs"][0].startswith("[scheduler]")
    assert eval_env.threads[0].target is evals.runners._run_unified_eval_bg


def test_评测列表_按custom_猫狗_去雾_pf_sf顺序合并(eval_env, monkeypatch):
    """GET /real-api/evals 按 custom、cat-dog、dehaze、pf、sf 顺序返回全部评测记录"""
    eval_env.custom_state["evals"] = [
        {"id": "ev-custom-1", "source": "custom"},
        {"id": "ev-custom-2", "source": "custom"},
    ]
    eval_env.state["evals"] = [{"id": "ev-catdog-1", "source": "catdog"}]
    eval_env.dehaze_state["evals"] = [{"id": "ev-dehaze-1", "source": "dehaze"}]
    monkeypatch.setattr(
        power_forecast_api,
        "list_evals_pf",
        lambda: [{"id": "ev-pf-1", "source": "pf"}],
    )
    monkeypatch.setattr(
        server_fault_api,
        "list_evals_sf",
        lambda: [{"id": "ev-sf-1", "source": "sf"}],
    )

    resp = eval_env.client.get("/real-api/evals")

    assert resp.status_code == 200
    assert resp.json() == [
        {"id": "ev-custom-1", "source": "custom"},
        {"id": "ev-custom-2", "source": "custom"},
        {"id": "ev-catdog-1", "source": "catdog"},
        {"id": "ev-dehaze-1", "source": "dehaze"},
        {"id": "ev-pf-1", "source": "pf"},
        {"id": "ev-sf-1", "source": "sf"},
    ]
    assert len(eval_env.state["evals"]) == 1


def test_评测列表_去雾状态为空时跳过且不报错(eval_env, monkeypatch):
    """load_dehaze_state 返回 None 时跳过去雾列表并正常合并其余来源"""
    eval_env.dehaze_state = None
    eval_env.custom_state["evals"] = [{"id": "ev-custom-1", "source": "custom"}]
    eval_env.state["evals"] = [{"id": "ev-catdog-1", "source": "catdog"}]
    monkeypatch.setattr(power_forecast_api, "list_evals_pf", lambda: [{"id": "ev-pf-1", "source": "pf"}])
    monkeypatch.setattr(server_fault_api, "list_evals_sf", lambda: [{"id": "ev-sf-1", "source": "sf"}])

    resp = eval_env.client.get("/real-api/evals")

    assert resp.status_code == 200
    assert resp.json() == [
        {"id": "ev-custom-1", "source": "custom"},
        {"id": "ev-catdog-1", "source": "catdog"},
        {"id": "ev-pf-1", "source": "pf"},
        {"id": "ev-sf-1", "source": "sf"},
    ]


def test_评测详情_sf命中时直接返回且优先于其他来源(eval_env, monkeypatch):
    """find_eval_sf 命中时直接返回，不再回退到 pf、custom、cat-dog 或 dehaze"""
    shared_id = "ev-shared-1"
    sf_record = {"id": shared_id, "source": "sf"}
    eval_env.custom_state["evals"] = [{"id": shared_id, "source": "custom"}]
    eval_env.state["evals"] = [{"id": shared_id, "source": "catdog"}]
    eval_env.dehaze_state["evals"] = [{"id": shared_id, "source": "dehaze"}]

    sf_calls = []

    def fake_find_sf(eval_id):
        sf_calls.append(eval_id)
        return sf_record

    def fail_find_pf(*args, **kwargs):
        raise AssertionError("find_eval_sf 命中后不应再调用 find_eval_pf")

    monkeypatch.setattr(server_fault_api, "find_eval_sf", fake_find_sf)
    monkeypatch.setattr(power_forecast_api, "find_eval_pf", fail_find_pf)

    resp = eval_env.client.get(f"/real-api/evals/{shared_id}")

    assert resp.status_code == 200
    assert resp.json() == sf_record
    assert sf_calls == [shared_id]


def test_评测详情_sf未命中pf命中时优先返回pf(eval_env, monkeypatch):
    """find_eval_sf 返回 None 且 find_eval_pf 命中时优先返回 pf 结果"""
    shared_id = "ev-shared-2"
    pf_record = {"id": shared_id, "source": "pf"}
    eval_env.custom_state["evals"] = [{"id": shared_id, "source": "custom"}]
    eval_env.state["evals"] = [{"id": shared_id, "source": "catdog"}]
    eval_env.dehaze_state["evals"] = [{"id": shared_id, "source": "dehaze"}]

    monkeypatch.setattr(server_fault_api, "find_eval_sf", lambda eval_id: None)
    monkeypatch.setattr(power_forecast_api, "find_eval_pf", lambda eval_id: pf_record)

    resp = eval_env.client.get(f"/real-api/evals/{shared_id}")

    assert resp.status_code == 200
    assert resp.json() == pf_record


def test_评测详情_sf与pf未命中时优先返回custom(eval_env, monkeypatch):
    """sf 与 pf 均未命中时，按 custom -> cat-dog -> dehaze 优先返回 custom"""
    shared_id = "ev-shared-3"
    custom_record = {"id": shared_id, "source": "custom"}
    eval_env.custom_state["evals"] = [custom_record]
    eval_env.state["evals"] = [{"id": shared_id, "source": "catdog"}]
    eval_env.dehaze_state["evals"] = [{"id": shared_id, "source": "dehaze"}]

    monkeypatch.setattr(server_fault_api, "find_eval_sf", lambda eval_id: None)
    monkeypatch.setattr(power_forecast_api, "find_eval_pf", lambda eval_id: None)

    resp = eval_env.client.get(f"/real-api/evals/{shared_id}")

    assert resp.status_code == 200
    assert resp.json() == custom_record


def test_评测详情_猫狗状态命中时优先于去雾状态(eval_env, monkeypatch):
    """sf、pf、custom 均未命中时，cat-dog state 命中优先于 dehaze state"""
    shared_id = "ev-shared-4"
    catdog_record = {"id": shared_id, "source": "catdog"}
    eval_env.state["evals"] = [catdog_record]
    eval_env.dehaze_state["evals"] = [{"id": shared_id, "source": "dehaze"}]

    monkeypatch.setattr(server_fault_api, "find_eval_sf", lambda eval_id: None)
    monkeypatch.setattr(power_forecast_api, "find_eval_pf", lambda eval_id: None)

    resp = eval_env.client.get(f"/real-api/evals/{shared_id}")

    assert resp.status_code == 200
    assert resp.json() == catdog_record


def test_评测详情_前序未命中时回退返回去雾记录(eval_env, monkeypatch):
    """仅 dehaze state 存在目标 id 时返回去雾评测记录"""
    target_id = "ev-dehaze-only"
    dehaze_record = {"id": target_id, "source": "dehaze"}
    eval_env.dehaze_state["evals"] = [dehaze_record]

    monkeypatch.setattr(server_fault_api, "find_eval_sf", lambda eval_id: None)
    monkeypatch.setattr(power_forecast_api, "find_eval_pf", lambda eval_id: None)

    resp = eval_env.client.get(f"/real-api/evals/{target_id}")

    assert resp.status_code == 200
    assert resp.json() == dehaze_record


@pytest.mark.parametrize(
    "dehaze_state",
    [
        {"algorithms": {}, "evals": [{"id": "ev-other"}]},
        None,
    ],
)
def test_评测详情_全部未命中返回404(eval_env, monkeypatch, dehaze_state):
    """所有来源均未命中（含 dehaze state 为 None）时返回 404 与固定错误信息"""
    eval_env.custom_state["evals"] = [{"id": "ev-other-custom"}]
    eval_env.state["evals"] = [{"id": "ev-other-catdog"}]
    eval_env.dehaze_state = dehaze_state

    monkeypatch.setattr(server_fault_api, "find_eval_sf", lambda eval_id: None)
    monkeypatch.setattr(power_forecast_api, "find_eval_pf", lambda eval_id: None)

    resp = eval_env.client.get("/real-api/evals/ev-not-found")

    assert resp.status_code == 404
    assert resp.json()["detail"] == "评测记录不存在"


# ==================== S4：评测器模板下载与工作室批量评测 ====================


def test_评测器模板_返回python文件附件(monkeypatch):
    """模板内容原样返回，content-type 为 text/x-python，文件名固定"""
    monkeypatch.setattr(server, "build_template_evaluator_py", lambda: b"# evaluator template\n")
    resp = TestClient(server.app).get("/real-api/templates/evaluator")
    assert resp.status_code == 200
    assert resp.content == b"# evaluator template\n"
    assert resp.headers["content-type"].startswith("text/x-python")
    assert resp.headers["content-disposition"] == 'attachment; filename="evaluator_template.py"'


def test_工作室批量评测_透传参数与结果(monkeypatch):
    """nodes/edges/sampleCount 原样传给 run_studio_batch_eval，结果原样返回；sampleCount 缺省为 12"""
    calls = []

    def fake_batch_eval(nodes, edges, sample_count):
        calls.append((nodes, edges, sample_count))
        return {"metrics": {"psnr": 20.0}, "samples": []}

    monkeypatch.setattr(server, "run_studio_batch_eval", fake_batch_eval)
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

    monkeypatch.setattr(server, "run_studio_batch_eval", boom)
    resp = TestClient(server.app).post("/real-api/studio/run-eval", json={"nodes": [], "edges": []})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "流程图缺少输出节点"


# ==================== 启动行为：矩阵评测只在服务启动（lifespan）时触发 ====================


def test_仅导入server不会启动矩阵评测而服务启动时会(monkeypatch):
    """import server 不触发矩阵评测；TestClient 以上下文方式启动应用时才调用 SF/PF 的矩阵补齐"""
    calls = []
    monkeypatch.setattr(server, "ensure_matrix_evals_sf", lambda: calls.append("sf"))
    monkeypatch.setattr(server, "ensure_matrix_evals_pf", lambda: calls.append("pf"))

    TestClient(server.app)  # 不进入上下文：不触发 lifespan
    assert calls == []

    with TestClient(server.app):
        assert calls == ["sf", "pf"]
