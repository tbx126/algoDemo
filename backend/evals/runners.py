"""猫狗分类、图像去雾与统一通道的后台评测执行函数。"""
from __future__ import annotations

import custom_registry
import dehaze_registry
import eval_lock
import model_registry
from evals import constants, records
from standards.validation import validate_metrics


def _validate_result(res: dict, task: str, *, custom_script: bool = False) -> list[str]:
    """按评测标准校验评测器输出的指标（就地替换为校验后的指标），返回警告日志。不合格时抛异常，评测判为 failed。"""
    res["metrics"], warnings = validate_metrics(task, res["metrics"], custom_script=custom_script)
    return warnings


def _run_eval_bg(eval_id: str, algorithm_id: str, version: str):
    on_progress = records._make_progress_callback(records._CAT_DOG_EVAL_STORE, eval_id)

    try:
        hw = "CPU · Python random" if algorithm_id == constants.RANDOM_ALGO_ID else model_registry.hardware_label()
        start_log = f"[scheduler] 开始在 {hw} 上执行真实评测"
        with eval_lock.EVAL_LOCK:  # 与所有通道的评测串行执行；排队期间记录保持 queued
            records._update_eval_run(
                records._CAT_DOG_EVAL_STORE,
                eval_id,
                lambda run, _st: records._mark_eval_running(run, start_log),
            )
            res = (
                model_registry.evaluate_random_on_test(on_progress=on_progress)
                if algorithm_id == constants.RANDOM_ALGO_ID
                else model_registry.evaluate_version_on_test(version, on_progress=on_progress)
            )
        warnings = _validate_result(res, "image-classification")

        records._update_eval_run(
            records._CAT_DOG_EVAL_STORE,
            eval_id,
            lambda run, st: records._mark_eval_succeeded(
                run,
                st,
                res,
                done_log=(
                    f"[done] 真实评测完成：{res['correctSamples']}/{res['totalSamples']} 正确，"
                    f"平均单图 {res['latencyMs']} ms，已更新排行榜"
                ),
                touch_updated_at=True,
                extra_logs=warnings,
            ),
        )
    except Exception as exc:
        records._update_eval_run(
            records._CAT_DOG_EVAL_STORE,
            eval_id,
            lambda run, _st: records._mark_eval_failed(run, exc),
        )


def _run_dehaze_eval_bg(eval_id: str, algo_id: str):
    on_progress = records._make_progress_callback(records._DEHAZE_EVAL_STORE, eval_id)

    try:
        spec = dehaze_registry.DEHAZE_ALGOS[algo_id]
        hw = "CPU (NumPy + Pillow)" if spec.arch == "dcp" else model_registry.hardware_label()
        start_log = f"[scheduler] 开始在 {hw} 上执行真实去雾评测（{spec.title}）"
        with eval_lock.EVAL_LOCK:  # 与所有通道的评测串行执行；排队期间记录保持 queued
            records._update_eval_run(
                records._DEHAZE_EVAL_STORE,
                eval_id,
                lambda run, _st: records._mark_eval_running(run, start_log),
            )
            res = dehaze_registry.evaluate_dehaze_on_test(algo_id, on_progress=on_progress)
        warnings = _validate_result(res, "image-dehazing")

        records._update_eval_run(
            records._DEHAZE_EVAL_STORE,
            eval_id,
            lambda run, st: records._mark_eval_succeeded(
                run,
                st,
                res,
                done_log=(
                    f"[done] 真实评测完成：PSNR={res['metrics']['psnr']:.2f} dB，"
                    f"SSIM={res['metrics']['ssim']:.4f}，平均单图 {res['latencyMs']} ms，已更新排行榜"
                ),
                set_hardware=False,
                extra_logs=warnings,
            ),
        )
    except Exception as exc:
        records._update_eval_run(
            records._DEHAZE_EVAL_STORE,
            eval_id,
            lambda run, _st: records._mark_eval_failed(run, exc),
        )


def _run_unified_eval_bg(eval_id: str, algorithm_id: str, version: str, bench: dict, params: dict):
    on_progress = records._make_progress_callback(records._UNIFIED_EVAL_STORE, eval_id)

    try:
        start_log = f"[scheduler] 开始在 {model_registry.hardware_label()} 上执行标准化真实评测"
        with eval_lock.EVAL_LOCK:  # 与所有通道的评测串行执行；排队期间记录保持 queued
            records._update_eval_run(
                records._UNIFIED_EVAL_STORE,
                eval_id,
                lambda run, _cst: records._mark_eval_running(run, start_log),
            )
            res = custom_registry.run_unified_evaluation(
                algorithm_id, version, bench, params, on_progress=on_progress
            )
        warnings = _validate_result(res, bench.get("task", ""), custom_script=bool(bench.get("hasCustomScript")))

        def _finish(run: dict, cst: dict) -> None:
            records._mark_eval_succeeded(
                run,
                cst,
                res,
                done_log=f"[done] 真实评测完成（{res['totalSamples']} 条样本，均耗 {res['latencyMs']} ms），已更新排行榜",
                extra_logs=warnings,
            )
            # 更新自定义算法 evalCount
            ca = next((a for a in cst["algorithms"] if a["id"] == algorithm_id), None)
            if ca:
                ca["evalCount"] = len([
                    e for e in cst["evals"]
                    if e["algorithmId"] == algorithm_id and e["status"] == constants.EVAL_STATUS_SUCCEEDED
                ])

        records._update_eval_run(records._UNIFIED_EVAL_STORE, eval_id, _finish)
    except Exception as exc:
        records._update_eval_run(
            records._UNIFIED_EVAL_STORE,
            eval_id,
            lambda run, _cst: records._mark_eval_failed(run, exc),
        )
