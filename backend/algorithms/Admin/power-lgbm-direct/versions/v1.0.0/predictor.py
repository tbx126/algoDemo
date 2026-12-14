"""
新能源短期功率预测算法（Admin/power-lgbm-direct）—— 源自压缩包 province_45_power_forecast.py 的 LightGBM 分时直推架构

  - 模型：风电 / 光伏双 LightGBM GBDT 回归模型（model_to_string UTF-8 落盘，兼容 Windows 任意路径）
  - 特征：周期时间正余弦编码 + 次日 NWP 气象（含相邻时段上下文与风速三次方代理）+ 历史实测滞后与统计特征
  - 改进：修复原脚本历史风速由功率反推导致的数据泄露问题，严格按时间切分训练/验证集（隔离 2 天）
  - 接口：实现 power_forecast_std 标准 predict_batch(raw [N, 24, 9], specs) -> [N, 24] MW
"""
from __future__ import annotations

import math
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np

from standards import power_forecast as pstd
from training import (
    BASE_LGB_PARAMS,
    MODEL_DIR,
    apply_solar_night_mask,
    device_label,
    discover_train_dirs,
    load_cached_models,
    save_weights_and_state,
    time_split_indices,
    train_kind_models,
)

STATE_PATH = MODEL_DIR.parent / "metadata" / "training.json"
WEIGHT_PATH = MODEL_DIR / "v1.0.0_power_lgbm_direct.lgb.json"


ALGO_ID = "Admin/power-lgbm-direct"
LGB_PARAMS = dict(BASE_LGB_PARAMS)
NUM_BOOST_ROUND = 300


_MODEL_CACHE: dict[str, dict[str, lgb.Booster]] = {}


def _build_features(raw: np.ndarray, specs: list[dict]) -> np.ndarray:
    """[N, 24, 9] -> [N, 24, F] 表格特征（全为预测发布时刻可得的合法特征）"""
    raw = np.asarray(raw, dtype=np.float32)
    N, H, _ = raw.shape
    cap = np.array([s["capacity_mw"] for s in specs], dtype=np.float32)[:, None]

    hour, w_hist, i_hist, temp, hum, pres, nwp_w, nwp_i = (raw[:, :, k] for k in range(8))
    pwr = raw[:, :, 8] / cap
    nwp_w_prev = np.concatenate([nwp_w[:, :1], nwp_w[:, :-1]], axis=1)
    nwp_w_next = np.concatenate([nwp_w[:, 1:], nwp_w[:, -1:]], axis=1)
    nwp_i_prev = np.concatenate([nwp_i[:, :1], nwp_i[:, :-1]], axis=1)
    nwp_i_next = np.concatenate([nwp_i[:, 1:], nwp_i[:, -1:]], axis=1)
    bcast = lambda a: np.broadcast_to(a, (N, H))

    feats = [
        hour,
        np.sin(2 * math.pi * hour / 24.0),
        np.cos(2 * math.pi * hour / 24.0),
        np.sin(4 * math.pi * hour / 24.0),
        np.cos(4 * math.pi * hour / 24.0),
        nwp_w, nwp_w ** 2, nwp_w ** 3, nwp_w_prev, nwp_w_next, nwp_w - nwp_w_prev, bcast(nwp_w.mean(axis=1, keepdims=True)),
        nwp_i, nwp_i_prev, nwp_i_next, nwp_i - nwp_i_prev, bcast(nwp_i.max(axis=1, keepdims=True)),
        w_hist, i_hist, temp, hum, pres, pwr,
        bcast(pwr[:, 23:24]), bcast(pwr[:, 22:23]), bcast(pwr[:, 21:22]),
        bcast(pwr.mean(axis=1, keepdims=True)), bcast(pwr.std(axis=1, keepdims=True)), bcast(pwr.max(axis=1, keepdims=True)),
    ]
    return np.stack(feats, axis=-1).astype(np.float32)


def train(data_dirs: list[Path] | None = None) -> dict:
    dirs = data_dirs or discover_train_dirs()
    if not dirs:
        raise RuntimeError("未发现任何符合 power-forecast 标准的训练数据集")

    X_tr_l, y_tr_l, k_tr_l = [], [], []
    X_va_l, y_va_l, k_va_l, m_va_l, raw_va_l = [], [], [], [], []
    for d in dirs:
        raw, y_mw, metas, specs = pstd.load_split(d, "train")
        X = _build_features(raw, specs)
        cap = np.array([s["capacity_mw"] for s in specs], dtype=np.float32)[:, None]
        Y = (y_mw / cap).astype(np.float32)
        kinds = np.array([s["kind"] for s in specs])
        mask = pstd.eval_mask(raw, specs)
        tr_idx, val_idx = time_split_indices(metas)
        X_tr_l.append(X[tr_idx]); y_tr_l.append(Y[tr_idx]); k_tr_l.append(kinds[tr_idx])
        X_va_l.append(X[val_idx]); y_va_l.append(Y[val_idx]); k_va_l.append(kinds[val_idx]); m_va_l.append(mask[val_idx]); raw_va_l.append(raw[val_idx])

    X_tr, y_tr, k_tr = map(np.concatenate, (X_tr_l, y_tr_l, k_tr_l))
    X_va, y_va, k_va, m_va, raw_va = map(np.concatenate, (X_va_l, y_va_l, k_va_l, m_va_l, raw_va_l))

    t_start = time.perf_counter()
    models, best_iters, history = train_kind_models(
        LGB_PARAMS,
        NUM_BOOST_ROUND,
        30,
        lambda kind: (
            X_tr[k_tr == kind].reshape(-1, X_tr.shape[-1]),
            y_tr[k_tr == kind].reshape(-1),
            X_va[k_va == kind].reshape(-1, X_va.shape[-1]),
            y_va[k_va == kind].reshape(-1),
        ),
    )

    vp = np.zeros_like(y_va)
    for kind in pstd.KINDS:
        sel = k_va == kind
        if sel.any():
            p = models[kind].predict(X_va[sel].reshape(-1, X_va.shape[-1]), num_iteration=models[kind].best_iteration)
            vp[sel] = np.clip(p.reshape(-1, pstd.HORIZON), 0.0, 1.0)
    vp = apply_solar_night_mask(vp, raw_va, k_va)
    val_acc = round(max(0.0, (1.0 - float(np.sqrt(np.mean((vp - y_va)[m_va] ** 2)))) * 100.0), 2)

    _MODEL_CACHE[str(WEIGHT_PATH)] = models
    state = save_weights_and_state(
        algo_id=ALGO_ID,
        weight_path=WEIGHT_PATH,
        state_path=STATE_PATH,
        models=models,
        best_iters=best_iters,
        extra_payload={"num_features": int(X_tr.shape[-1])},
        dirs=dirs,
        t_start=t_start,
        tr_wins=len(X_tr),
        va_wins=len(X_va),
        val_acc=val_acc,
        history=history,
    )
    print(f"[power-lgbm-direct] 训练完成：训练 {len(X_tr)} / 验证 {len(X_va)} 窗口，验证准确率 {val_acc:.2f}%，迭代 {best_iters}，用时 {state['train_seconds']}s")
    return state


def predict_batch(raw: np.ndarray, specs: list[dict]) -> np.ndarray:
    models = load_cached_models(WEIGHT_PATH, _MODEL_CACHE)
    X = _build_features(raw, specs)
    cap = np.array([s["capacity_mw"] for s in specs], dtype=np.float32)[:, None]
    kinds = np.array([s["kind"] for s in specs])
    out = np.zeros((len(raw), pstd.HORIZON), dtype=np.float32)
    for kind in pstd.KINDS:
        sel = kinds == kind
        if sel.any():
            p = models[kind].predict(X[sel].reshape(-1, X.shape[-1]))
            out[sel] = np.clip(p.reshape(-1, pstd.HORIZON), 0.0, 1.0)
    return apply_solar_night_mask(out, np.asarray(raw, dtype=np.float32), kinds) * cap


if __name__ == "__main__":
    train()
