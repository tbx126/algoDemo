"""评测记录跨通道聚合查询与按 ID 详情查找。"""
from __future__ import annotations

from fastapi import HTTPException

import app_state
import custom_registry
import power_forecast_api
import server_fault_api


def list_evals():
    with app_state._STATE_LOCK:
        evals = list(app_state.load_state()["evals"])
        dst = app_state.load_dehaze_state()
        if dst:
            evals.extend(dst["evals"])
    evals.extend(power_forecast_api.list_evals_pf())  # 功率预测标准
    evals.extend(server_fault_api.list_evals_sf())  # 服务器故障检测标准
    with custom_registry._CUSTOM_LOCK:
        evals = list(custom_registry.load_custom_state()["evals"]) + evals
    return evals


def get_eval(eval_id: str):
    run_sf = server_fault_api.find_eval_sf(eval_id)  # 服务器故障检测标准
    if run_sf is not None:
        return run_sf
    run_pf = power_forecast_api.find_eval_pf(eval_id)  # 功率预测标准
    if run_pf is not None:
        return run_pf
    with custom_registry._CUSTOM_LOCK:
        cst = custom_registry.load_custom_state()
    run = next((r for r in cst["evals"] if r["id"] == eval_id), None)
    if run:
        return run
    with app_state._STATE_LOCK:
        st = app_state.load_state()
        dst = app_state.load_dehaze_state()
    run = next((r for r in st["evals"] if r["id"] == eval_id), None)
    if not run and dst:
        run = next((r for r in dst["evals"] if r["id"] == eval_id), None)
    if not run:
        raise HTTPException(status_code=404, detail="评测记录不存在")
    return run
