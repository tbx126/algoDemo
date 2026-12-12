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

import power_forecast_std as pstd
from power_lgbm_common import (
    BASE_LGB_PARAMS,
    MODEL_DIR,
    ROOT,
    apply_solar_night_mask,
    device_label,
    discover_train_dirs,
    load_cached_models,
    load_json_state,
    save_weights_and_state,
    time_split_indices,
    train_kind_models,
)

STATE_PATH = ROOT / "state" / "power_lgbm_direct_state.json"
WEIGHT_PATH = MODEL_DIR / "v1.0.0_power_lgbm_direct.lgb.json"
CODE_PATH = Path(__file__).resolve()

ALGO_ID = "Admin/power-lgbm-direct"
LGB_PARAMS = dict(BASE_LGB_PARAMS)
NUM_BOOST_ROUND = 300

CARD = {
    "name": "power-lgbm-direct",
    "displayName": "新能源功率预测（LightGBM 分时直推）",
    "framework": "LightGBM",
    "runtime": "Python 3.12 · LightGBM 4.x · NumPy",
    "gpuMem": 0.0,
    "summary": "基于中电建 LightGBM 方案改造的风/光双模型分时直推算法：周期时间编码 + NWP 气象上下文 + 历史功率滞后特征。",
    "tags": ["LightGBM", "新能源场站", "NWP气象", "实时推理"],
    "business": "production",
    "codeFile": "power_lgbm_direct.py",
    "likes": 11,
    "downloads": 28,
    "changelog": "基于 province_45_power_forecast.py 的 LightGBM 回归与周期时间编码改造，修复目标泄露，适配平台 power-forecast 标准接口并在双数据集训练集上联合训练。",
    "readme": """# power-lgbm-direct（新能源功率预测 · LightGBM 分时直推）

源自压缩包 `province_45_power_forecast.py` 的 LightGBM 梯度提升树方案，针对平台**新能源短期功率预测标准**（24h 日前逐小时）进行无泄露改造与分时直推封装。

## 特征与模型设计

- **风电 / 光伏双模型**：遵循原脚本 `lgb_wind_model` / `lgb_solar_model` 分离建模思路，分别拟合风电非线性功率曲线与光伏昼夜辐射响应。
- **周期时间编码**：保留原脚本的 `sin/cos` 周期编码（1 倍频 + 2 倍频小时相位），刻画日内出力节律。
- **NWP 气象与物理代理**：使用次日目标时刻 `h` 及相邻 `h-1 / h+1` 的 NWP 风速、辐照度、风速三次方 `v³` 与全天 NWP 均值/峰值。
- **历史滞后与实况背景**：融合前一天同时刻功率（`t-24h`）、发布前最近 3 小时功率、历史日均值/标准差以及前一日温湿压实况。

## 相对原脚本的修复

1. 移除「由历史真实功率反推风速」的训练目标泄露；
2. 严格按时间切分验证集（尾部 20 天，隔离 2 天），以验证集 RMSE 早停选优；
3. 光伏夜间（考核时段外且 NWP 辐照度 ≈ 0）出力置零；
4. 权重通过 `model_to_string()` 统一保存为 UTF-8 JSON，实现秒级加载与纯 CPU 毫秒级批量推理。
""",
}

_MODEL_CACHE: dict[str, dict[str, lgb.Booster]] = {}


def load_state() -> dict | None:
    return load_json_state(STATE_PATH)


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
    models = load_cached_models(WEIGHT_PATH, _MODEL_CACHE, train)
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
