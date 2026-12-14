"""
新能源场站短期功率预测标准（task = "power-forecast"）

一、数据集标准（backend/data/<name>/）
  meta.json                  task = "power-forecast"，stations（场站 -> kind / capacity_mw）
  {train,test}/series/*.csv  24 行，第 h 行 = 前一天 h 时实测 + 次日 h 时 NWP 预报：
      hour, wind_speed_ms, irradiance_wm2, temp_c, humidity_pct, pressure_hpa, nwp_wind_ms, nwp_irr_wm2, power_mw
  {train,test}/labels.csv    file_name, value, station, kind, weather, peak_mw, t0, target_24h

二、算法接口
  predict_batch(raw: [N, 24, 9] 原始单位（CHANNELS 顺序）, specs: [{"kind": "wind"|"solar", "capacity_mw": float}] * N)
      -> [N, 24] 次日逐小时功率（MW）
  算法只拿到输入与场站规格，拿不到真值。
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

from standards import series_io
from standards.series_io import pack_zip, read_labels

TASK = "power-forecast"
LOOKBACK = 24
HORIZON = 24
DEFAULT_CAPACITY_MW = 100.0
SOLAR_EVAL_HOURS = range(6, 20)  # 光伏考核时段 6:00–19:00

CHANNELS = ["hour", "wind_speed_ms", "irradiance_wm2", "temp_c", "humidity_pct", "pressure_hpa", "nwp_wind_ms", "nwp_irr_wm2", "power_mw"]
CHANNEL_DIGITS = [0, 2, 1, 1, 1, 1, 2, 1, 2]
LABEL_COLUMNS = ["file_name", "value", "station", "kind", "weather", "peak_mw", "t0", "target_24h"]
KINDS = ("wind", "solar")


def write_series_csv(path: Path, rows: list[dict]) -> None:
    if len(rows) != LOOKBACK:
        raise ValueError(f"{path.name}: 需要 {LOOKBACK} 行，实际 {len(rows)} 行")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(CHANNELS)
        for r in rows:
            w.writerow([int(r["hour"]) if c == "hour" else round(float(r[c]), k) for c, k in zip(CHANNELS, CHANNEL_DIGITS)])


def write_labels(path: Path, records: list[dict]) -> None:
    series_io.write_labels(path, records, LABEL_COLUMNS)


def write_meta(data_dir: Path, info: dict, records: dict[str, list[dict]], counts: dict[str, dict[str, int]]) -> dict:
    for name, sp in (info.get("stations") or {}).items():
        if sp.get("kind") not in KINDS or not sp.get("capacity_mw"):
            raise ValueError(f"场站 {name} 缺少 kind（wind / solar）或 capacity_mw")
    meta = {**info, "task": TASK, "lookback_hours": LOOKBACK, "horizon_hours": HORIZON, "channels": CHANNELS}
    for split in ("train", "test"):
        write_labels(data_dir / split / "labels.csv", records[split])
        size, sha = pack_zip(data_dir, split)
        meta[split] = {"files": len(records[split]), "rows": len(records[split]), "sizeBytes": size, "contentHash": sha, "classCounts": counts[split]}
    (data_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def read_meta(data_dir: Path) -> dict | None:
    return series_io.read_meta(data_dir, TASK)


def parse_series_rows(rows: list[dict], source: str = "") -> np.ndarray:
    """标准 CSV 行 -> [24, 9]；缺列、行数不足或含非数值时直接报错（不做静默补值）"""
    if not rows:
        raise ValueError(f"{source} 为空")
    missing = [c for c in CHANNELS if c not in rows[0]]
    if missing:
        raise ValueError(f"{source} 不符合功率预测标准，缺少列：{', '.join(missing)}（需要：{', '.join(CHANNELS)}）")
    if len(rows) < LOOKBACK:
        raise ValueError(f"{source} 需要 {LOOKBACK} 行（前一天 24h 实测 + 次日 24h NWP），实际 {len(rows)} 行")
    try:
        arr = np.asarray([[float(r[c]) for c in CHANNELS] for r in rows[-LOOKBACK:]], dtype=np.float32)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{source} 含空值或非数值：{exc}") from exc
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{source} 含非有限数值")
    return arr


def read_series(path: Path) -> np.ndarray:
    with path.open("r", encoding="utf-8-sig") as f:
        return parse_series_rows(list(csv.DictReader(f)), path.name)


def station_spec(meta: dict | None, station: str, kind: str | None = None) -> dict:
    sp = (meta or {}).get("stations", {}).get(station) if isinstance((meta or {}).get("stations"), dict) else None
    if sp:
        return {"kind": sp["kind"], "capacity_mw": float(sp["capacity_mw"])}
    return {"kind": kind if kind in KINDS else "wind", "capacity_mw": DEFAULT_CAPACITY_MW}


def load_split(data_dir: Path, split: str) -> tuple[np.ndarray, np.ndarray, list[dict], list[dict]]:
    """返回 (输入 [N, 24, 9], 真值 [N, 24] MW, 元数据, 场站规格)"""
    meta = read_meta(data_dir)
    xs, ys, metas, specs = [], [], [], []
    for row in read_labels(data_dir, split):
        xs.append(read_series(data_dir / split / row["file_name"]))
        ys.append(json.loads(row["target_24h"]))
        metas.append(row)
        specs.append(station_spec(meta, row["station"], row.get("kind")))
    return np.stack(xs), np.asarray(ys, dtype=np.float32), metas, specs


# ================================================================== 基线
def nominal_power(raw: np.ndarray, specs: list[dict]) -> np.ndarray:
    """NWP + 名义功率曲线（通用风机功率曲线 / 光伏 1000 W/m² 标准条件 × 0.9 系统效率），不训练、不看历史功率"""
    out = np.zeros(raw.shape[:2], dtype=np.float32)
    for i, sp in enumerate(specs):
        cap = sp["capacity_mw"]
        if sp["kind"] == "wind":
            v = raw[i, :, 6]
            p = np.where((v < 3) | (v > 25), 0.0, np.where(v >= 12, 1.0, ((np.clip(v, 3, 12) - 3) / 9.0) ** 3))
        else:
            p = np.clip(raw[i, :, 7] / 1000.0 * 0.9, 0, 1)
        out[i] = cap * p
    return out


def eval_mask(raw: np.ndarray, specs: list[dict]) -> np.ndarray:
    """[N, 24] 考核时段：风电全天，光伏 6:00–19:00（第 h 行的 hour 即预测时刻）"""
    hours = np.rint(raw[:, :, 0]).astype(int) % 24
    solar = np.array([sp["kind"] == "solar" for sp in specs])[:, None]
    return ~solar | np.isin(hours, list(SOLAR_EVAL_HOURS))


def _scores(pred: np.ndarray, y: np.ndarray, cap: np.ndarray, mask: np.ndarray) -> tuple[float, float]:
    d = ((pred - y) / cap)[mask]
    return float(np.sqrt(np.mean(d ** 2))), float(np.mean(np.abs(d)))


def _acc(nrmse: float) -> float:
    return round(max(0.0, (1.0 - nrmse) * 100.0), 2)


def build_case_payload(raw: np.ndarray, spec: dict, meta: dict, gt: np.ndarray | None, pred: np.ndarray | None) -> dict:
    cap = spec["capacity_mw"]
    nominal = nominal_power(raw[None], [spec])[0]
    out: dict = {
        "file": Path(meta.get("file_name", "sample.csv")).name,
        "station": meta.get("station", "自定义场站"),
        "kind": spec["kind"],
        "capacityMw": cap,
        "weather": meta.get("weather", ""),
        "startHour": int(round(float(raw[0, 0]))),
        "history": [round(float(v), 2) for v in raw[:, 8]],
        "channels": {c: [round(float(v), 2) for v in raw[:, k]] for k, c in enumerate(CHANNELS) if c not in ("hour", "power_mw")},
        "gt": [round(float(v), 2) for v in gt] if gt is not None else None,
        "pred": [round(float(v), 2) for v in pred] if pred is not None else None,
        "nominal": [round(float(v), 2) for v in nominal],
    }
    if gt is not None and pred is not None:
        m = eval_mask(raw[None], [spec])[0]
        nr, na = _scores(pred[None], gt[None], np.float32(cap), m[None])
        out.update({"accuracy": _acc(nr), "nrmse": round(nr * 100, 2), "nmae": round(na * 100, 2), "peakErrMw": round(abs(float(pred.max()) - float(gt.max())), 2)})
    return out
