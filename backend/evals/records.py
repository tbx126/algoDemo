"""评测记录的通道存储抽象、ID 生成与生命周期状态更新。"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import app_state
import custom_registry
from evals import constants

if TYPE_CHECKING:
    from evals.api import EvalRequest


def _next_eval_id(prefix: str, existing: list) -> str:
    """按当前通道已有评测数量生成顺序评测 ID。"""
    return f"{prefix}{1001 + len(existing)}"


@dataclass(frozen=True)
class _EvalStateStore:
    """一个评测通道的状态存储：用哪把锁、如何读写 state。

    load/save 用 lambda 包一层，调用时才查找模块全局函数，便于测试 monkeypatch。
    """

    lock: Any
    load: Callable[[], dict | None]
    save: Callable[[dict], None]


_CAT_DOG_EVAL_STORE = _EvalStateStore(
    lock=app_state._STATE_LOCK,
    load=lambda: app_state.load_state(),
    save=lambda state: app_state.save_state(state),
)
_DEHAZE_EVAL_STORE = _EvalStateStore(
    lock=app_state._STATE_LOCK,
    load=lambda: app_state.load_dehaze_state(),
    save=lambda state: app_state.save_dehaze_state(state),
)
_UNIFIED_EVAL_STORE = _EvalStateStore(
    lock=custom_registry._CUSTOM_LOCK,
    load=lambda: custom_registry.load_custom_state(),
    save=lambda state: custom_registry.save_custom_state(state),
)


def _update_eval_run(
    store: _EvalStateStore,
    eval_id: str,
    mutate: Callable[[dict, dict], None],
) -> None:
    """加锁读取评测状态，定位目标记录并应用变更后保存；状态或记录缺失时静默返回。"""
    with store.lock:
        state = store.load()
        if not state:
            return
        run = next((r for r in state["evals"] if r["id"] == eval_id), None)
        if not run:
            return
        mutate(run, state)
        store.save(state)


def _make_progress_callback(store: _EvalStateStore, eval_id: str) -> Callable[[int, str | None], None]:
    """构造进度回调函数，按通道存储安全更新评测进度与运行日志。"""
    def on_progress(pct: int, msg: str | None) -> None:
        def _apply(run: dict, _state: dict) -> None:
            run["progress"] = pct
            if msg:
                run["logs"].append(msg)

        _update_eval_run(store, eval_id, _apply)

    return on_progress


def _new_queued_eval_run(
    *,
    eval_id: str,
    req: EvalRequest,
    image_digest: str,
    weights_hash: str,
    evaluator_version: str,
    params: dict[str, Any],
    hardware: str,
    first_log: str,
) -> dict[str, Any]:
    """构造一条刚入队的评测记录（status=queued、progress=0、isLatestValid=False）。"""
    return {
        "id": eval_id,
        "algorithmId": req.algorithmId,
        "algoVersion": req.algoVersion,
        "benchmarkId": req.benchmarkId,
        "status": constants.EVAL_STATUS_QUEUED,
        "progress": 0,
        "submittedBy": req.submittedBy,
        "submittedAt": app_state.iso_now(),
        "metrics": {},
        "imageDigest": image_digest,
        "weightsHash": weights_hash,
        "evaluatorVersion": evaluator_version,
        "params": params,
        "hardware": hardware,
        "isLatestValid": False,
        "logs": [first_log],
    }


def _mark_eval_running(run: dict, start_log: str) -> None:
    """将评测记录标记为 running，写入开始时间并追加启动日志。"""
    run["status"] = constants.EVAL_STATUS_RUNNING
    run["startedAt"] = app_state.iso_now()
    run["logs"].append(start_log)


def _mark_eval_succeeded(
    run: dict,
    state: dict,
    res: dict,
    *,
    done_log: str,
    set_hardware: bool = True,
    touch_updated_at: bool = False,
    extra_logs: list[str] | tuple[str, ...] = (),
) -> None:
    """写入评测成功结果，并将同算法版本与基准的旧记录 isLatestValid 置为 False。

    extra_logs（如结果校验的警告）写在完成日志之前。
    """
    # 同一算法版本×Benchmark 只有最新有效结果上榜
    for other in state["evals"]:
        if (
            other["id"] != run["id"]
            and other["algorithmId"] == run["algorithmId"]
            and other["algoVersion"] == run["algoVersion"]
            and other["benchmarkId"] == run["benchmarkId"]
        ):
            other["isLatestValid"] = False
    run["status"] = constants.EVAL_STATUS_SUCCEEDED
    run["progress"] = 100
    run["finishedAt"] = app_state.iso_now()
    run["metrics"] = res["metrics"]
    run["durationSec"] = res["durationSec"]
    run["peakGpuMemGB"] = res["peakGpuMemGB"]
    run["latencyMs"] = res["latencyMs"]
    if set_hardware:
        run["hardware"] = res["hardware"]
    run["isLatestValid"] = True
    run["perClass"] = res["perClass"]
    run["errorSamples"] = res["errorSamples"]
    if res.get("panels"):
        run["panels"] = res["panels"]
    run["logs"].extend(extra_logs)
    run["logs"].append(done_log)
    if touch_updated_at:
        state["updatedAt"] = app_state.iso_now()


def _mark_eval_failed(run: dict, exc: Exception) -> None:
    """将评测记录标记为 failed，写入结束时间、错误详情与失败日志。"""
    run["status"] = constants.EVAL_STATUS_FAILED
    run["finishedAt"] = app_state.iso_now()
    run["error"] = str(exc)
    run["logs"].append(f"[error] 评测失败：{exc}")
