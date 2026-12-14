"""
新能源短期功率预测算法（Admin/power-lgbm-autoreg）—— 忠实复现压缩包 province_45_power_forecast.py 的自回归滚动 LightGBM

  - 核心机制：维护尾部滞后队列 tail，按 lag_steps = [1, 2, 3, 6, 12, 24] 逐步自回归滚动预测未来 24 小时
  - 模型：风电 / 光伏双 LightGBM GBDT 单步回归器（与原脚本相同的逐步推进结构）
  - 改进：消除原脚本历史风速由功率反推的目标泄露，按时间严格切分验证集并早停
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
    device_label,
    discover_train_dirs,
    load_cached_models,
    save_weights_and_state,
    time_split_indices,
    train_kind_models,
)

STATE_PATH = MODEL_DIR.parent / "metadata" / "training.json"
WEIGHT_PATH = MODEL_DIR / "v1.0.0_power_lgbm_autoreg.lgb.json"


ALGO_ID = "Admin/power-lgbm-autoreg"
LAG_STEPS = (1, 2, 3, 6, 12, 24)
LGB_PARAMS = dict(BASE_LGB_PARAMS)
NUM_BOOST_ROUND = 300


_MODEL_CACHE: dict[str, dict[str, lgb.Booster]] = {}


def _step_features(raw: np.ndarray, tail: np.ndarray, h: int) -> np.ndarray:
    """构造第 h 步（0..23）的单步特征 [N, F]"""
    hour = raw[:, h, 0]
    nwp_w, nwp_i = raw[:, h, 6], raw[:, h, 7]
    feats = [
        hour,
        np.sin(2 * math.pi * hour / 24.0),
        np.cos(2 * math.pi * hour / 24.0),
        np.sin(4 * math.pi * hour / 24.0),
        np.cos(4 * math.pi * hour / 24.0),
        nwp_w,
        nwp_w ** 2,
        nwp_i,
        raw[:, h, 1],
        raw[:, h, 2],
        raw[:, :, 3].mean(axis=1),
        raw[:, :, 4].mean(axis=1),
        raw[:, :, 5].mean(axis=1),
        *(tail[:, -s] for s in LAG_STEPS),
    ]
    return np.stack(feats, axis=-1).astype(np.float32)


def _build_supervised(raw: np.ndarray, y_norm: np.ndarray, cap: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """用 teacher-forcing 沿 24h 轨迹构造单步监督样本（仅使用严格早于当前步的滞后）"""
    full_seq = np.concatenate([raw[:, :, 8] / cap, y_norm], axis=1)
    xs = [_step_features(raw, full_seq[:, : 24 + h], h) for h in range(pstd.HORIZON)]
    ys = [y_norm[:, h] for h in range(pstd.HORIZON)]
    return np.concatenate(xs, axis=0), np.concatenate(ys, axis=0)


def _rollout_predict(booster: lgb.Booster, raw: np.ndarray, cap: np.ndarray) -> np.ndarray:
    """自回归滚动 24 步：每步将预测结果追加至 tail，完全不访问未来真值"""
    tail = (raw[:, :, 8] / cap).astype(np.float32)
    preds = []
    for h in range(pstd.HORIZON):
        p = np.clip(booster.predict(_step_features(raw, tail, h), num_iteration=booster.best_iteration), 0.0, 1.0).astype(np.float32)
        preds.append(p)
        tail = np.concatenate([tail, p[:, None]], axis=1)
    return np.stack(preds, axis=1)


def train(data_dirs: list[Path] | None = None) -> dict:
    dirs = data_dirs or discover_train_dirs()
    if not dirs:
        raise RuntimeError("未发现任何符合 power-forecast 标准的训练数据集")

    raw_tr_l, y_tr_l, cap_tr_l, k_tr_l = [], [], [], []
    raw_va_l, y_va_l, cap_va_l, k_va_l, m_va_l = [], [], [], [], []
    for d in dirs:
        raw, y_mw, metas, specs = pstd.load_split(d, "train")
        cap = np.array([s["capacity_mw"] for s in specs], dtype=np.float32)[:, None]
        Y = (y_mw / cap).astype(np.float32)
        kinds = np.array([s["kind"] for s in specs])
        mask = pstd.eval_mask(raw, specs)
        tr_idx, val_idx = time_split_indices(metas)
        raw_tr_l.append(raw[tr_idx]); y_tr_l.append(Y[tr_idx]); cap_tr_l.append(cap[tr_idx]); k_tr_l.append(kinds[tr_idx])
        raw_va_l.append(raw[val_idx]); y_va_l.append(Y[val_idx]); cap_va_l.append(cap[val_idx]); k_va_l.append(kinds[val_idx]); m_va_l.append(mask[val_idx])

    raw_tr, y_tr, cap_tr, k_tr = map(np.concatenate, (raw_tr_l, y_tr_l, cap_tr_l, k_tr_l))
    raw_va, y_va, cap_va, k_va, m_va = map(np.concatenate, (raw_va_l, y_va_l, cap_va_l, k_va_l, m_va_l))

    t_start = time.perf_counter()
    models, best_iters, history = train_kind_models(
        LGB_PARAMS,
        NUM_BOOST_ROUND,
        30,
        lambda kind: (
            *_build_supervised(raw_tr[k_tr == kind], y_tr[k_tr == kind], cap_tr[k_tr == kind]),
            *_build_supervised(raw_va[k_va == kind], y_va[k_va == kind], cap_va[k_va == kind]),
        ),
    )

    vp = np.zeros_like(y_va)
    for kind in pstd.KINDS:
        sel = k_va == kind
        if sel.any():
            vp[sel] = _rollout_predict(models[kind], raw_va[sel], cap_va[sel])
    val_acc = round(max(0.0, (1.0 - float(np.sqrt(np.mean((vp - y_va)[m_va] ** 2)))) * 100.0), 2)

    _MODEL_CACHE[str(WEIGHT_PATH)] = models
    state = save_weights_and_state(
        algo_id=ALGO_ID,
        weight_path=WEIGHT_PATH,
        state_path=STATE_PATH,
        models=models,
        best_iters=best_iters,
        extra_payload={"lag_steps": list(LAG_STEPS)},
        dirs=dirs,
        t_start=t_start,
        tr_wins=len(raw_tr),
        va_wins=len(raw_va),
        val_acc=val_acc,
        history=history,
    )
    print(f"[power-lgbm-autoreg] 训练完成：训练 {len(raw_tr)} / 验证 {len(raw_va)} 窗口，滚动验证准确率 {val_acc:.2f}%，迭代 {best_iters}，用时 {state['train_seconds']}s")
    return state


def predict_batch(raw: np.ndarray, specs: list[dict]) -> np.ndarray:
    models = load_cached_models(WEIGHT_PATH, _MODEL_CACHE)
    raw = np.asarray(raw, dtype=np.float32)
    cap = np.array([s["capacity_mw"] for s in specs], dtype=np.float32)[:, None]
    kinds = np.array([s["kind"] for s in specs])
    out = np.zeros((len(raw), pstd.HORIZON), dtype=np.float32)
    for kind in pstd.KINDS:
        sel = kinds == kind
        if sel.any():
            out[sel] = _rollout_predict(models[kind], raw[sel], cap[sel])
    return out * cap


if __name__ == "__main__":
    train()
