"""评测任务路由分发、基准/算法版本查找与后台线程启动。"""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from fastapi import HTTPException

import app_state
import builtin_catalog
import custom_registry
import dehaze_registry
import model_registry
import power_forecast_api
import server_fault_api
from evals import constants, records, runners

if TYPE_CHECKING:
    from evals.api import EvalRequest


def trigger_eval(req: EvalRequest):
    run_sf = server_fault_api.trigger_eval_sf(req.algorithmId, req.algoVersion, req.benchmarkId, req.submittedBy)  # 服务器故障检测标准
    if run_sf is not None:
        return run_sf
    run_pf = power_forecast_api.trigger_eval_pf(req.algorithmId, req.algoVersion, req.benchmarkId, req.submittedBy)  # 功率预测标准
    if run_pf is not None:
        return run_pf
    if req.algorithmId in dehaze_registry.DEHAZE_ALGOS and req.benchmarkId == constants.DEHAZE_BENCH_ID:
        with app_state._STATE_LOCK:
            dst = app_state.load_dehaze_state()
            if not dst:
                raise HTTPException(status_code=503, detail="去雾模型尚未初始化")
            versions = dst.get("algorithms", {}).get(req.algorithmId, [])
            vrec = next((v for v in versions if v["version"] == req.algoVersion), None)
            if not vrec:
                raise HTTPException(status_code=404, detail="版本不存在")
            spec = dehaze_registry.DEHAZE_ALGOS[req.algorithmId]
            eval_id = records._next_eval_id(constants.EVAL_ID_PREFIX_DEHAZE, dst["evals"])
            first_log = (
                f"[scheduler] 真实去雾评测任务 {eval_id} 已入队，"
                f"目标 {req.algorithmId} {req.algoVersion}（{spec.title}）"
            )
            run = records._new_queued_eval_run(
                eval_id=eval_id,
                req=req,
                image_digest=vrec["imageDigest"],
                weights_hash=vrec["weightsHash"],
                evaluator_version="v1.0.0",
                params={"tile_size": 0, "amp_fp16": spec.arch != "dcp"},
                hardware="CPU (NumPy + Pillow)" if spec.arch == "dcp" else model_registry.hardware_label(),
                first_log=first_log,
            )
            dst["evals"].insert(0, run)
            app_state.save_dehaze_state(dst)
        threading.Thread(target=runners._run_dehaze_eval_bg, args=(eval_id, req.algorithmId), daemon=True).start()
        return run

    if req.algorithmId in (constants.CAT_DOG_ALGO_ID, constants.RANDOM_ALGO_ID) and req.benchmarkId == constants.CAT_DOG_BENCH_ID:
        with app_state._STATE_LOCK:
            st = app_state.load_state()
            if req.algorithmId == constants.RANDOM_ALGO_ID:
                vrec = {
                    "imageDigest": constants.RANDOM_IMAGE_DIGEST,
                    "weightsHash": constants.RANDOM_WEIGHTS_HASH,
                }
                params = {"mode": "uniform_random"}
                hw = "CPU · Python random"
            else:
                if req.algoVersion not in model_registry.VERSION_SPECS:
                    raise HTTPException(status_code=400, detail=f"未知版本：{req.algoVersion}")
                vrec = next((v for v in st["versions"] if v["version"] == req.algoVersion), None)
                if not vrec:
                    raise HTTPException(status_code=404, detail="版本不存在")
                params = {
                    "input_size": model_registry.VERSION_SPECS[req.algoVersion].input_size,
                    "batch_size": 64,
                    "fp16": True,
                }
                hw = model_registry.hardware_label()

            eval_id = records._next_eval_id(constants.EVAL_ID_PREFIX_CAT_DOG, st["evals"])
            run = records._new_queued_eval_run(
                eval_id=eval_id,
                req=req,
                image_digest=vrec["imageDigest"],
                weights_hash=vrec["weightsHash"],
                evaluator_version="v1.2.0",
                params=params,
                hardware=hw,
                first_log=f"[scheduler] 真实评测任务 {eval_id} 已入队，目标 {req.algorithmId} {req.algoVersion}",
            )
            st["evals"].insert(0, run)
            app_state.save_state(st)

        threading.Thread(target=runners._run_eval_bg, args=(eval_id, req.algorithmId, req.algoVersion), daemon=True).start()
        return run

    # 统一真实评测通道：支持任意内置/用户上传算法 × 任意内置/用户创建评测基准
    return _trigger_unified_eval(req)


def _find_any_benchmark(bench_id: str) -> dict | None:
    if bench_id == constants.CAT_DOG_BENCH_ID:
        return builtin_catalog.build_real_benchmark(app_state.load_dataset_meta())
    if bench_id == constants.DEHAZE_BENCH_ID:
        dm = app_state.load_dehaze_meta()
        return builtin_catalog.build_dehaze_benchmark(dm) if dm else None
    with custom_registry._CUSTOM_LOCK:
        cst = custom_registry.load_custom_state()
    return next((b for b in cst["benchmarks"] if b["id"] == bench_id), None)


def _find_any_algo_version(algo_id: str, version: str) -> tuple[dict | None, dict | None]:
    if algo_id == constants.CAT_DOG_ALGO_ID:
        st = app_state.load_state()
        return (
            {"id": algo_id, "task": "image-classification"},
            next((v for v in st["versions"] if v["version"] == version), None),
        )
    if algo_id == constants.RANDOM_ALGO_ID:
        return {"id": algo_id, "task": "custom"}, {
            "version": version,
            "imageDigest": constants.RANDOM_IMAGE_DIGEST,
            "weightsHash": constants.RANDOM_WEIGHTS_HASH,
        }
    if algo_id in dehaze_registry.DEHAZE_ALGOS:
        dst = app_state.load_dehaze_state()
        vers = (dst or {}).get("algorithms", {}).get(algo_id, [])
        return {"id": algo_id, "task": "image-dehazing"}, next((v for v in vers if v["version"] == version), None)
    with custom_registry._CUSTOM_LOCK:
        cst = custom_registry.load_custom_state()
    algo = next((a for a in cst["algorithms"] if a["id"] == algo_id), None)
    if not algo:
        return None, None
    return algo, next((v for v in algo["versions"] if v["version"] == version), None)


def _trigger_unified_eval(req: EvalRequest) -> dict:
    bench = _find_any_benchmark(req.benchmarkId)
    if not bench:
        raise HTTPException(status_code=404, detail=f"真实评测基准不存在：{req.benchmarkId}")
    algo, vrec = _find_any_algo_version(req.algorithmId, req.algoVersion)
    if not algo or not vrec:
        raise HTTPException(status_code=404, detail=f"真实算法或版本不存在：{req.algorithmId}@{req.algoVersion}")

    with custom_registry._CUSTOM_LOCK:
        cst = custom_registry.load_custom_state()
        eval_id = records._next_eval_id(constants.EVAL_ID_PREFIX_CUSTOM, cst["evals"])
        first_log = (
            f"[scheduler] 标准化真实评测任务 {eval_id} 已入队："
            f"{req.algorithmId} {req.algoVersion} × {req.benchmarkId}"
        )
        run = records._new_queued_eval_run(
            eval_id=eval_id,
            req=req,
            image_digest=vrec.get("imageDigest", ""),
            weights_hash=vrec.get("weightsHash", ""),
            evaluator_version=bench.get("evaluatorVersion", "v1.0.0"),
            params={},
            hardware=model_registry.hardware_label(),
            first_log=first_log,
        )
        cst["evals"].insert(0, run)
        custom_registry.save_custom_state(cst)

    threading.Thread(
        target=runners._run_unified_eval_bg,
        args=(eval_id, req.algorithmId, req.algoVersion, bench, {}),
        daemon=True,
    ).start()
    return run
