"""风/光双 LightGBM 功率预测算法共享基础设施（数据切分、训练、早停曲线、权重缓存与夜间置零）。"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

import lightgbm as lgb
import numpy as np

import power_forecast_std as pstd

ROOT = Path(__file__).resolve().parent
DATA_ROOT = ROOT / "data"
MODEL_DIR = ROOT / "models" / "power-forecast"
VAL_DAYS = 20
PURGE_DAYS = 2

BASE_LGB_PARAMS = {
    "objective": "regression",
    "metric": "rmse",
    "boosting_type": "gbdt",
    "num_leaves": 31,
    "learning_rate": 0.05,
    "feature_fraction": 0.9,
    "bagging_fraction": 0.8,
    "bagging_freq": 5,
    "min_data_in_leaf": 20,
    "verbose": -1,
    "seed": 2025,
    "n_jobs": 4,
}


def device_label() -> str:
    return "CPU (LightGBM 4.x)"


def load_json_state(path: Path) -> dict | None:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def discover_train_dirs() -> list[Path]:
    if not DATA_ROOT.exists():
        return []
    return [d for d in sorted(DATA_ROOT.iterdir()) if d.is_dir() and pstd.read_meta(d) is not None]


def apply_solar_night_mask(pred_norm: np.ndarray, raw: np.ndarray, kinds: np.ndarray) -> np.ndarray:
    """光伏：考核时段之外且 NWP 辐照度 ≈ 0 的夜间时刻出力置零（只依赖输入，不看真值）"""
    hours = np.rint(raw[:, :, 0]).astype(int) % 24
    night = (kinds == "solar")[:, None] & ~np.isin(hours, list(pstd.SOLAR_EVAL_HOURS)) & (raw[:, :, 7] <= 2.0)
    out = pred_norm.copy()
    out[night] = 0.0
    return out


def time_split_indices(metas: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    t0 = np.array([int(m["t0"]) for m in metas])
    val_start = t0.max() - (VAL_DAYS - 1) * 24
    return np.where(t0 < val_start - PURGE_DAYS * 24)[0], np.where(t0 >= val_start)[0]


def train_kind_models(
    params: dict,
    num_boost_round: int,
    early_stopping_rounds: int,
    make_datasets: Callable[[str], tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
) -> tuple[dict[str, lgb.Booster], dict[str, int], list[dict]]:
    models: dict[str, lgb.Booster] = {}
    evals_res: dict[str, dict] = {}
    best_iters: dict[str, int] = {}
    for kind in pstd.KINDS:
        X_t, y_t, X_v, y_v = make_datasets(kind)
        dtrain = lgb.Dataset(X_t, label=y_t)
        dval = lgb.Dataset(X_v, label=y_v, reference=dtrain)
        rec: dict = {}
        booster = lgb.train(
            dict(params),
            dtrain,
            num_boost_round=num_boost_round,
            valid_sets=[dtrain, dval],
            valid_names=["train", "val"],
            callbacks=[lgb.early_stopping(early_stopping_rounds, verbose=False), lgb.record_evaluation(rec)],
        )
        models[kind] = booster
        evals_res[kind] = rec
        best_iters[kind] = int(booster.best_iteration or num_boost_round)

    max_len = max(len(evals_res[k]["val"]["rmse"]) for k in pstd.KINDS)
    history: list[dict] = []
    for step in range(0, max_len, max(1, max_len // 40)):
        tr_vals = [evals_res[k]["train"]["rmse"][min(step, len(evals_res[k]["train"]["rmse"]) - 1)] for k in pstd.KINDS]
        va_vals = [evals_res[k]["val"]["rmse"][min(step, len(evals_res[k]["val"]["rmse"]) - 1)] for k in pstd.KINDS]
        v_rmse = float(np.mean(va_vals))
        history.append({
            "epoch": step + 1,
            "train_loss": round(float(np.mean(tr_vals)), 5),
            "val_loss": round(v_rmse, 5),
            "val_acc": round(max(0.0, (1.0 - v_rmse) * 100.0), 2),
        })
    return models, best_iters, history


def save_weights_and_state(
    *,
    algo_id: str,
    weight_path: Path,
    state_path: Path,
    models: dict[str, lgb.Booster],
    best_iters: dict[str, int],
    extra_payload: dict,
    dirs: list[Path],
    t_start: float,
    tr_wins: int,
    va_wins: int,
    val_acc: float,
    history: list[dict],
) -> dict:
    payload = {
        "algorithm_id": algo_id,
        "version": "v1.0.0",
        **extra_payload,
        "best_iterations": best_iters,
        "models": {k: models[k].model_to_string() for k in pstd.KINDS},
    }
    weight_path.parent.mkdir(parents=True, exist_ok=True)
    weight_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    state = {
        "algorithm_id": algo_id,
        "version": "v1.0.0",
        "weight_file": weight_path.name,
        "weight_bytes": weight_path.stat().st_size,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "train_seconds": round(time.perf_counter() - t_start, 2),
        "device": device_label(),
        "train_datasets": [d.name for d in dirs],
        "best_epoch": int(round(np.mean(list(best_iters.values())))),
        "best_iterations": best_iters,
        "val_acc": val_acc,
        "split": {"train_windows": int(tr_wins), "val_windows": int(va_wins), "val_days": VAL_DAYS, "purge_days": PURGE_DAYS},
        "history": history,
    }
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def load_cached_models(weight_path: Path, cache: dict[str, dict[str, lgb.Booster]], train_fn: Callable[[], dict]) -> dict[str, lgb.Booster]:
    key = str(weight_path)
    if key not in cache:
        if not weight_path.exists():
            train_fn()
        if key not in cache:
            payload = json.loads(weight_path.read_text(encoding="utf-8"))
            cache[key] = {k: lgb.Booster(model_str=payload["models"][k]) for k in pstd.KINDS}
    return cache[key]
